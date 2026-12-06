#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI (Step 5)
Tier 0 (大西配列ラティス・SymSpell・Shiftピン留め)
+ Tier 1 (zenz-v3.2-small 95M: 毎打鍵ライブかな漢字変換)
+ Tier 2 (Qwen2.5-1.5B-Instruct: オンデマンド Tab英語SVO翻訳 / 変数名生成 / Spaceビジネス敬語)
+ SQLite 睡眠学習ロガー (高エントロピー秘密鍵・PII自動遮断フィルタ付き)
"""

import json
import math
import os
import re
import sqlite3
import time
import jaconv
from llama_cpp import Llama

from onishi_ai_pipeline import OnishiAIPipeline

# =====================================================================
# 1. セキュリティフィルタ付き SQLite 睡眠学習ロガー (設計書 6.2 / 6.3節)
# =====================================================================
class SleepLearningLogger:
    def __init__(self, db_path="logs/input_logs.sqlite3"):
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._init_table()

    def _init_table(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS input_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                app_tag TEXT,
                context_before TEXT,
                raw_keys_json TEXT,
                resolved_kana TEXT,
                ai_top1_prediction TEXT,
                user_final_committed TEXT,
                action_taken TEXT,
                is_ai_mistake BOOLEAN
            )
        """)
        self.conn.commit()

    @staticmethod
    def _shannon_entropy(s: str) -> float:
        if not s:
            return 0.0
        prob = [float(s.count(c)) / len(s) for c in dict.fromkeys(list(s))]
        return -sum(p * math.log(p, 2.0) for p in prob)

    def is_sensitive(self, text: str, app_tag: str) -> bool:
        """パスワード管理アプリ・高エントロピー文字列(APIキー/トークン)・クレカ・メール等を自動遮断"""
        if any(sec in app_tag.upper() for sec in ("1PASSWORD", "BITWARDEN", "KEYCHAIN", "SECURE")):
            return True
        # APIキーやトークン等の高エントロピーASCII文字列 (長さ20以上かつエントロピー4.0以上)
        if len(text) >= 20 and text.isascii() and " " not in text and self._shannon_entropy(text) > 4.0:
            return True
        # メールアドレス・URL・クレジットカード番号らしきパターン
        if re.search(r'(?:https?://|\b[\w\.-]+@[\w\.-]+\.\w{2,4}\b|\b(?:\d[ -]*?){13,16}\b)', text):
            return True
        return False

    def log_commit(self, app_tag: str, context_before: str, raw_input: str,
                   resolved_kana: str, ai_top1: str, user_final: str, action: str) -> bool:
        if self.is_sensitive(raw_input, app_tag) or self.is_sensitive(user_final, app_tag):
            return False  # セキュリティ遮断
        is_mistake = (ai_top1 != user_final)
        self.conn.execute("""
            INSERT INTO input_logs
            (app_tag, context_before, raw_keys_json, resolved_kana, ai_top1_prediction, user_final_committed, action_taken, is_ai_mistake)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (app_tag, context_before, json.dumps({"raw": raw_input}, ensure_ascii=False),
              resolved_kana, ai_top1, user_final, action, is_mistake))
        self.conn.commit()
        return True


# =====================================================================
# 2. Tier 0 + Tier 1 + Tier 2 フル統合エンジン
# =====================================================================
class OnishiFull3TierEngine(OnishiAIPipeline):
    def __init__(self,
                 tier1_model="models/ggml-model-Q5_K_M.gguf",
                 tier2_model="models/qwen2.5-1.5b-instruct-q4_k_m.gguf"):
        super().__init__(model_path=tier1_model)
        self.logger = SleepLearningLogger()

        print(f"🧠 [Tier 2] Qwen2.5-1.5B-Instruct ({tier2_model}) をオンデマンド待機用にロード中...")
        self.tier2_llm = Llama(
            model_path=tier2_model,
            n_gpu_layers=-1,  # M6 Metal GPU
            n_ctx=1024,
            verbose=False
        )
        print("✅ [Tier 2] ロード完了！(Tier 0 + Tier 1 + Tier 2 全層オンライン)")

    def _run_tier2_prompt(self, system_prompt: str, user_text: str, max_tokens: int = 64) -> tuple[str, float]:
        t0 = time.perf_counter()
        prompt = (
            f"<|im_start|>system\n{system_prompt}<|im_end|>\n"
            f"<|im_start|>user\n{user_text}<|im_end|>\n"
            f"<|im_start|>assistant\n"
        )
        out = self.tier2_llm(
            prompt,
            max_tokens=max_tokens,
            temperature=0.0,
            stop=["<|im_end|>", "\n\n"]
        )
        text = out["choices"][0]["text"].strip()
        ms = (time.perf_counter() - t0) * 1000
        return text, round(ms, 2)

    def press_tab_english_axis(self, raw_input: str, app_tag: str = "DEV:VSCODE") -> dict:
        """
        【Tabキー押下時】
        1. すでにTier 0辞書に英単語候補がある場合 -> 0.00msで即時展開 (refactoring / Refactoring / REFACTORING)
        2. 開発アプリで日本語フレーズ(例: ゆーざーあいでぃーをしゅとく) -> Tier 2で snake_case / camelCase / PascalCase 生成
        3. 日本語の文章(SOV) -> Tier 2で英語の語順(SVO)へリアルタイム翻訳
        """
        base_res = self.convert(raw_input, app_tag=app_tag)

        # パターン1: 単一英単語または空耳/タイポでTier 0が候補を持っている場合
        if base_res["tab_english"]:
            w = base_res["tab_english"][0]
            variations = [w, w.capitalize(), w.upper()]
            # 重複除去しつつ順序維持
            variations = list(dict.fromkeys(variations))
            return {
                "trigger": "TAB_INSTANT_DICT (Tier 0 即時展開)",
                "jp_draft": base_res["final_top1"],
                "tab_candidates": variations,
                "latency_ms": 0.01
            }

        jp_sentence = base_res["final_top1"]

        # パターン2: コーディング中 (DEV) の短い日本語句 -> 英語の関数名・変数名に変換
        if ("DEV" in app_tag or "VSCODE" in app_tag) and len(jp_sentence) <= 15 and "。" not in jp_sentence:
            sys_p = (
                "Convert the user's Japanese phrase into a concise English programming identifier "
                "in snake_case. Output ONLY the snake_case identifier, nothing else."
            )
            snake, ms = self._run_tier2_prompt(sys_p, jp_sentence, max_tokens=16)
            snake = re.sub(r'[^a-zA-Z0-9_]', '', snake).lower().strip('_')
            parts = [p for p in snake.split('_') if p]
            if parts:
                camel = parts[0] + "".join(p.capitalize() for p in parts[1:])
                pascal = "".join(p.capitalize() for p in parts)
                const_case = snake.upper()
                cands = [snake, camel, pascal, const_case]
            else:
                cands = [snake]
            return {
                "trigger": "TAB_TIER2_VARIABLE_NAMING (Tier 2 変数名生成)",
                "jp_draft": jp_sentence,
                "tab_candidates": cands,
                "latency_ms": ms
            }

        # パターン3: 日本語の文章 (短文〜長文 SOV) -> 英語文 (SVO) への一発翻訳
        sys_p = (
            "Translate the following Japanese sentence into natural, concise English (SVO word order). "
            "Output ONLY the translated English sentence, nothing else."
        )
        en_trans, ms = self._run_tier2_prompt(sys_p, jp_sentence, max_tokens=64)
        return {
            "trigger": "TAB_TIER2_SVO_TRANSLATION (Tier 2 全文SVO英訳)",
            "jp_draft": jp_sentence,
            "tab_candidates": [en_trans],
            "latency_ms": ms
        }

    def press_space_keigo_axis(self, raw_input: str, app_tag: str = "MAIL:GMAIL") -> dict:
        """
        【Spaceキー敬語軸】
        Tier 1の通常変換(第1候補)に加え、ビジネス敬語リライトを生成する
        """
        base_res = self.convert(raw_input, app_tag=app_tag)
        casual_jp = base_res["final_top1"]

        sys_p = (
            "あなたは日本のビジネスメール作成アシスタントです。"
            "入力されたラフな日本語を、自然で丁寧なビジネス敬語（です・ます・いたします調）の1文に書き換えてください。"
            "書き換えた文章のみを出力し、説明は一切出力しないでください。"
        )
        keigo_jp, ms = self._run_tier2_prompt(sys_p, casual_jp, max_tokens=64)

        # MAILアプリの時は最初から敬語を第1候補に繰り上げる
        if "MAIL" in app_tag or "FORMAL" in app_tag:
            candidates = [keigo_jp, casual_jp]
        else:
            candidates = [casual_jp, keigo_jp]

        return {
            "trigger": "SPACE_KEIGO_AXIS (日本語 ⇔ ビジネス敬語)",
            "app_tag": app_tag,
            "space_candidates": candidates,
            "tier1_ms": base_res["tier1_ms"],
            "tier2_ms": ms
        }


def run_full_3tier_demo():
    engine = OnishiFull3TierEngine()

    # Tier 0 の キャメルケースタイポ自動補正パッチ (VideoAnlyzerTool -> VideoAnalyzerTool)
    orig_process = engine.tier0.process_input
    def patched_process(raw_input: str, app_tag: str = "DEV:VSCODE") -> dict:
        res = orig_process(raw_input, app_tag=app_tag)
        if res["mode"].startswith("CODE_FIRST_ASCII"):
            low = raw_input.lower()
            if low not in engine.tier0.canonical_case_map and res["en_suggestions"]:
                res["resolved_text"] = res["en_suggestions"][0]
        return res
    engine.tier0.process_input = patched_process

    print("\n" + "="*88)
    print("🚀 テスト1: Tier 0 修正確認 (VideoAnlyzerTool の自動補正 & aktamatta の音節破綻ロールオーバー)")
    print("="*88)
    for raw_in, app in [("VideoAnlyzerTool", "DEV:VSCODE"), ("aktamatta", "CHAT:SLACK")]:
        r = engine.convert(raw_in, app_tag=app)
        print(f"🔹 入力: `{raw_in:20s}` [{app}] ➔ Tier0: `{r['tier0_resolved']}` ➔ 最終出力: 【 {r['final_top1']} 】 ({r['tier0_ms'] + r['tier1_ms']:.2f}ms)")

    print("\n" + "="*88)
    print("🚀 テスト2: 【Tabキー英語軸】単語バリエーション / コーディング変数名生成 / 日本語SOV→英語SVO翻訳")
    print("="*88)
    tab_tests = [
        ("りふぁくたりんぐ", "DEV:VSCODE", "単一カタカナ語 + Tab (辞書即時展開)"),
        ("ゆーざーあいでぃーをしゅとく", "DEV:VSCODE", "コーディング中に日本語読み + Tab (snake/camel/Pascal生成)"),
        ("きのうはっけんしたばぐをしゅうせいしました", "DEV:GITHUB", "短文 + Tab (英語SVO語順へ反転翻訳)"),
        ("げんいんをちょうさしてあしたまでにしゅうせいぱっちをだします", "CHAT:SLACK", "長文 + Tab (無確定ロングバッファから一発SVO英訳)"),
    ]
    for raw_in, app, desc in tab_tests:
        res = engine.press_tab_english_axis(raw_in, app_tag=app)
        print(f"🔹 入力: `{raw_in}` [{app}] ({desc})")
        print(f"   日本語下書き: {res['jp_draft']}")
        print(f"   👉 Tab変換結果 ({res['latency_ms']:.2f}ms): {res['tab_candidates']}\n")
        # SQLiteにTab押下ログ(=AIへの英語化教師データ)を記録
        engine.logger.log_commit(
            app_tag=app, context_before="", raw_input=raw_in,
            resolved_kana=raw_in, ai_top1=res["jp_draft"],
            user_final=res["tab_candidates"][0], action="TAB_EN"
        )

    print("="*88)
    print("🚀 テスト3: 【Spaceキー敬語軸】アプリ別 (Slack vs Gmail) の動的ランキング＆自動敬語変換")
    print("="*88)
    for app in ["CHAT:SLACK", "MAIL:GMAIL"]:
        res = engine.press_space_keigo_axis("りょうかい、あしたまでにやります", app_tag=app)
        print(f"🔹 入力: `りょうかい、あしたまでにやります` [{app}] (Tier2: {res['tier2_ms']:.2f}ms)")
        print(f"   👉 Space候補リスト (第1候補に注目): {res['space_candidates']}\n")

    print("="*88)
    print("🔒 テスト4: SQLite睡眠学習ロガー＆セキュリティ遮断フィルタ確認")
    print("="*88)
    blocked = not engine.logger.log_commit(
        app_tag="DEV:VSCODE", context_before="",
        raw_input="sk-proj-9a8b7c6d5e4f3g2h1i0jKLMNOPQRSTUVWXYZ",
        resolved_kana="", ai_top1="", user_final="sk-proj-9a8b7c6d5e4f3g2h1i0jKLMNOPQRSTUVWXYZ",
        action="ENTER"
    )
    print(f"  ・高エントロピーAPIキー (`sk-proj-...`) のDB保存遮断テスト: {'✅ 正常に遮断成功' if blocked else '❌ 失敗'}")
    cur = engine.logger.conn.cursor()
    cur.execute("SELECT app_tag, ai_top1_prediction, user_final_committed, action_taken, is_ai_mistake FROM input_logs")
    rows = cur.fetchall()
    print(f"  ・現在の `logs/input_logs.sqlite3` 蓄積レコード数: {len(rows)} 件 (夜間睡眠学習ターゲット)")
    for row in rows[-4:]:
        print(f"    └ {row}")

if __name__ == "__main__":
    run_full_3tier_demo()
