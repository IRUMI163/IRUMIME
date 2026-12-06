#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI (Step 10 - Backend Daemon v3.1)
Unix Domain Socket (/tmp/onishi_ai_ime.sock) 超低遅延IME推論サーバー
macOS InputMethodKit (OnishiAIIME.app) から 0.08ms でリクエストを受け取り、
Tier 0 (368万語 MARISA-Trie) + Tier 1 (学習済みzenz GGUF) + Tier 2 (Qwen2.5-1.5B) + SQLite Logger を駆動する。
- CONVERT : 毎打鍵ライブ変換 + Tier 0 即時英語プレビュー + Mozc/MARISA候補補完
- PREVIEW : 250msデバウンス後に非同期で呼ばれる Tier 2 英語SVO翻訳 / 変数名プレビュー
- TAB     : 英語軸変換 (英単語ケース切替 / snake_case・camelCase / 全文SVO英訳)
- SPACE   : 日本語軸変換 (通常 ⇔ ビジネス敬語 ⇔ ひらがな ⇔ カタカナ)
- CTRL_J / CTRL_K : 事後ひらがな/カタカナ強制変換
- COMMIT  : Enter確定時のSQLiteログ記録
"""

import argparse
import json
import os
import re
import signal
import socket
import sys
import threading
import traceback
import jaconv

from onishi_full_3tier_cli import OnishiFull3TierEngine
from nightly_sleep_learning import fixed_onishi_rollover

SOCKET_PATH = "/tmp/onishi_ai_ime.sock"
PID_PATH = "/tmp/onishi_ai_ime.pid"


class OnishiIMESocketServer:
    def __init__(self):
        self.engine = OnishiFull3TierEngine()
        self.engine.tier0.fix_onishi_rollover = lambda raw, fast_rollover=True: fixed_onishi_rollover(raw, fast_rollover)
        self._llm_lock = threading.Lock()
        self._db_lock = threading.Lock()

        # キャメルケースタイポ自動補正パッチ
        orig_process = self.engine.tier0.process_input
        def patched_process(raw_input: str, app_tag: str = "DEV:VSCODE") -> dict:
            res = orig_process(raw_input, app_tag=app_tag)
            if res["mode"].startswith("CODE_FIRST_ASCII"):
                low = raw_input.lower()
                if low not in self.engine.tier0.canonical_case_map and res["en_suggestions"]:
                    res["resolved_text"] = res["en_suggestions"][0]
            return res
        self.engine.tier0.process_input = patched_process

        self.prefs_path = "data/dicts/user_learned_preferences.json"
        self.learned_prefs = self._load_prefs()
        self.user_dict_path = "data/dicts/user_dictionary.json"
        self.user_dict_mtime = 0.0
        self.user_dict = {}
        self._refresh_user_dict_if_needed()
        signal.signal(signal.SIGHUP, self._handle_sighup)

    def _refresh_user_dict_if_needed(self):
        if os.path.exists(self.user_dict_path):
            try:
                mt = os.path.getmtime(self.user_dict_path)
                if mt != self.user_dict_mtime:
                    with open(self.user_dict_path, "r", encoding="utf-8") as f:
                        self.user_dict = json.load(f)
                    self.user_dict_mtime = mt
            except Exception:
                pass

    def _lookup_user_dict(self, pure_kana: str) -> tuple:
        """ユーザー辞書から (完全一致リスト, 前方一致予測リスト) を返す"""
        self._refresh_user_dict_if_needed()
        exact = list(self.user_dict.get(pure_kana, []))
        prefix_hits = []
        if len(pure_kana) >= 2:
            for k, words in self.user_dict.items():
                if k != pure_kana and k.startswith(pure_kana):
                    for w in words:
                        if w not in exact and w not in prefix_hits:
                            prefix_hits.append(w)
        return exact, prefix_hits[:4]

    def _handle_sighup(self, signum, frame):
        print("\n🔄 [ONISHI-AI Daemon] SIGHUP 受信: ユーザー辞書・学習済み選好をリロード中...")
        with self._llm_lock:
            self.learned_prefs = self._load_prefs()
            self.user_dict_mtime = 0.0
            self._refresh_user_dict_if_needed()
            from llama_cpp import Llama
            model_path = "models/zenz-onishi-Q8_0.gguf" if os.path.exists("models/zenz-onishi-Q8_0.gguf") else "models/ggml-model-Q5_K_M.gguf"
            self.engine.llm = Llama(model_path=model_path, n_gpu_layers=-1, n_ctx=512, verbose=False)
        print(f"✅ [ONISHI-AI Daemon] ホットリロード完了 ({model_path})")

    def _load_prefs(self) -> dict:
        if os.path.exists(self.prefs_path):
            try:
                with open(self.prefs_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def _clause_candidates(self, kana: str, app_tag: str = "CHAT:GENERAL") -> list:
        """1文節のかな文字列に対する変換候補リストを頻度順で返す"""
        if not kana:
            return []
        u_exact, _ = self._lookup_user_dict(kana)
        cands = list(u_exact)
        if hasattr(self.engine.tier0, "marisa_query_values") and not kana.isascii():
            for surf in self.engine.tier0.marisa_query_values(f"J:{kana}\t", limit=10):
                if surf not in cands:
                    cands.append(surf)
            alt_k = kana.replace("にゃ", "んや").replace("にゅ", "んゆ").replace("にょ", "んよ")
            if alt_k != kana:
                for surf in self.engine.tier0.marisa_query_values(f"J:{alt_k}\t", limit=6):
                    if surf not in cands:
                        cands.append(surf)
            for suf_len in (1, 2, 3):
                if len(kana) > suf_len + 1:
                    st, sf = kana[:-suf_len], kana[-suf_len:]
                    for surf in self.engine.tier0.marisa_query_values(f"J:{st}\t", limit=6):
                        combo = surf + sf
                        if combo not in cands:
                            cands.append(combo)
        hira = jaconv.kata2hira(kana)
        kata = jaconv.hira2kata(hira)
        for base in (hira, kata):
            if base not in cands:
                cands.append(base)
        return cands[:12]

    def _segment_into_clauses(self, pure_kana: str) -> list:
        """MARISA-Trie のMozcコストを使ってかな列を自然な文節(単語)リストに分割する"""
        n = len(pure_kana)
        if n <= 2 or pure_kana.isascii():
            return [pure_kana]

        particles = {"は", "が", "を", "に", "へ", "と", "で", "も", "の", "や", "か", "ね", "よ"}
        puncts = set("、。？！「」（）・〜ー")

        # DP: dp[i] = (best_cost, prev_idx)
        INF = 10**9
        dp = [(INF, -1)] * (n + 1)
        dp[0] = (0, -1)

        for i in range(n):
            if dp[i][0] >= INF:
                continue
            # 1文字の記号や助詞
            ch = pure_kana[i]
            if ch in puncts:
                c = dp[i][0] + 500
                if c < dp[i + 1][0]:
                    dp[i + 1] = (c, i)
                continue
            if ch in particles:
                c = dp[i][0] + 6200
                if c < dp[i + 1][0]:
                    dp[i + 1] = (c, i)

            # MARISA-Trie による単語マッチ (1〜10文字)
            max_l = min(10, n - i)
            for l in range(1, max_l + 1):
                sub = pure_kana[i:i + l]
                if hasattr(self.engine.tier0, "million_trie") and self.engine.tier0.million_trie is not None:
                    best_word_cost = None
                    for k in self.engine.tier0.million_trie.iterkeys(f"J:{sub}\t"):
                        parts = k.split("\t")
                        if len(parts) >= 3:
                            try:
                                wcost = int(parts[1])
                            except ValueError:
                                wcost = 8000
                            if best_word_cost is None or wcost < best_word_cost:
                                best_word_cost = wcost
                    if best_word_cost is not None:
                        # 長い語彙を優遇して1〜2文字の細切れを防ぐ
                        score = dp[i][0] + best_word_cost + 3500 - (l * 450)
                        if score < dp[i + l][0]:
                            dp[i + l] = (score, i)
                        # 直後に助詞1文字が付く文節 (例: このへん + は, すわ + れる) も考慮
                        if i + l < n and pure_kana[i + l] in particles:
                            p_score = score + 2200
                            if p_score < dp[i + l + 1][0]:
                                dp[i + l + 1] = (p_score, i)

            # フォールバック (未知語 1文字進む)
            fb_cost = dp[i][0] + 15000
            if fb_cost < dp[i + 1][0]:
                dp[i + 1] = (fb_cost, i)

        # バックトラック
        clauses = []
        cur = n
        while cur > 0:
            prev = dp[cur][1]
            if prev < 0:
                clauses.append(pure_kana[:cur])
                break
            clauses.append(pure_kana[prev:cur])
            cur = prev
        clauses.reverse()

        # 1文字の助詞が連続で細切れになるのを防ぎ、前の名詞にくっつけるか単独にするかを整える
        merged = []
        for cl in clauses:
            if merged and len(cl) == 1 and cl in ("て", "た", "だ", "る", "い", "な", "の", "を", "に", "が", "は", "で", "と", "も") and len(merged[-1]) <= 6:
                # もし結合した文字列にも辞書/活用候補があれば1文節にまとめる
                joined = merged[-1] + cl
                if len(self.engine.tier0.marisa_query_values(f"J:{merged[-1]}\t", limit=1)) > 0:
                    merged[-1] = joined
                    continue
            merged.append(cl)
        return merged if merged else [pure_kana]

    def _enrich_candidates(self, primary: str, resolved_kana: str, tab_english: list, max_cands: int = 10) -> list:
        cands = [primary]
        # 数百万語 MARISA-Trie (Mozc日本語辞書) から古典候補＆語幹＋付属語候補を0.01msで補完
        pure_kana = re.sub(r"【ピン留め:(.+?)】", r"\1", resolved_kana)
        if hasattr(self.engine.tier0, "marisa_query_values") and pure_kana and not pure_kana.isascii():
            # 1. 完全一致 (UTF-8辞書順で後ろにある漢字「癖」等を拾うため limit=15)
            for surf in self.engine.tier0.marisa_query_values(f"J:{pure_kana}\t", limit=15):
                if surf not in cands:
                    cands.append(surf)
            # 1b. 単一nの「にゃ/にゅ/にょ」->「んや/んゆ/んよ」フォールバック (senyou -> せんよう -> 専用, kinyoubi -> きんようび -> 金曜日)
            alt_kana = pure_kana.replace("にゃ", "んや").replace("にゅ", "んゆ").replace("にょ", "んよ")
            if alt_kana != pure_kana:
                for surf in self.engine.tier0.marisa_query_values(f"J:{alt_kana}\t", limit=10):
                    if surf not in cands:
                        cands.append(surf)
            # 2. 語幹 + 助詞/語尾(1〜2文字) 分割一致 (例: くせ+で -> 癖で, みじか+な -> 身近な)
            for suf_len in (1, 2):
                if len(pure_kana) > suf_len + 1:
                    stem, suffix = pure_kana[:-suf_len], pure_kana[-suf_len:]
                    for surf in self.engine.tier0.marisa_query_values(f"J:{stem}\t", limit=12):
                        combo = surf + suffix
                        if combo not in cands:
                            cands.append(combo)
            # 2b. 先頭助詞 (は/が/を/に/へ/と/で/も/の) を分離した文節変換 (例: に+すわれる -> に座れる / に吸われる)
            if len(pure_kana) >= 4 and pure_kana[0] in ("は", "が", "を", "に", "へ", "と", "で", "も", "の"):
                head_p, tail_k = pure_kana[0], pure_kana[1:]
                for surf in self.engine.tier0.marisa_query_values(f"J:{tail_k}\t", limit=6):
                    combo = head_p + surf
                    if combo not in cands:
                        cands.append(combo)
                for suf_len in (1, 2):
                    if len(tail_k) > suf_len + 1:
                        t_stem, t_suf = tail_k[:-suf_len], tail_k[-suf_len:]
                        for surf in self.engine.tier0.marisa_query_values(f"J:{t_stem}\t", limit=6):
                            combo = head_p + surf + t_suf
                            if combo not in cands:
                                cands.append(combo)
            # 3. 予測変換 (前方一致: 候補が少ないときのみ補完)
            if len(cands) < 6 and len(pure_kana) >= 2:
                for surf in self.engine.tier0.marisa_query_values(f"J:{pure_kana}", limit=5):
                    if surf not in cands:
                        cands.append(surf)
            # 4. 長文の2文節分割候補 (例: このへんせいりしたい -> この辺 + 整理したい)
            if len(pure_kana) >= 6:
                for split_pos in range(2, min(len(pure_kana) - 2, 7)):
                    left_k, right_k = pure_kana[:split_pos], pure_kana[split_pos:]
                    l_hits = self.engine.tier0.marisa_query_values(f"J:{left_k}\t", limit=2)
                    if not l_hits:
                        continue
                    r_hits = self.engine.tier0.marisa_query_values(f"J:{right_k}\t", limit=2)
                    if not r_hits and len(right_k) >= 4:
                        for suf_len in (2, 3):
                            if len(right_k) > suf_len + 1:
                                st, sf = right_k[:-suf_len], right_k[-suf_len:]
                                r_hits = [s + sf for s in self.engine.tier0.marisa_query_values(f"J:{st}\t", limit=2)]
                                if r_hits:
                                    break
                    if l_hits and r_hits:
                        combo = l_hits[0] + r_hits[0]
                        if combo not in cands:
                            cands.append(combo)
        # 英語候補は日本語漢字候補の後ろに配置 (kues/fuse等が日本語候補を押し出さないようにする)
        for c in tab_english:
            if c and c not in cands:
                cands.append(c)
        return cands[:max_cands]

    def _prepare_jp_for_translation(self, jp_text: str, pure_kana: str) -> str:
        """人名+敬称 (矢島氏/田中さん等) の漢字をかな読みからローマ字化し、Qwen2.5の漢字誤読を防ぐ"""
        if not jp_text or not pure_kana or not hasattr(self.engine.tier0, "marisa_query_values"):
            return jp_text
        honorifics = {
            "氏": "し", "さん": "さん", "くん": "くん", "君": "くん",
            "ちゃん": "ちゃん", "様": "さま", "先生": "せんせい"
        }
        pattern = re.compile(r'([一-龥々ヶ]{1,4})(氏|さん|くん|君|ちゃん|様|先生)')
        result = jp_text
        for m in pattern.finditer(jp_text):
            name_kanji = m.group(1)
            hon = m.group(2)
            hon_kana = honorifics.get(hon, "")
            matched_kana = None
            # pure_kana の中から hon_kana の直前、または MARISA-Trie で name_kanji に一致する読みを探す
            for l in range(1, min(9, len(pure_kana)) + 1):
                for start in range(0, len(pure_kana) - l + 1):
                    sub = pure_kana[start:start + l]
                    if hon_kana and not pure_kana[start + l:].startswith(hon_kana):
                        continue
                    cands = self.engine.tier0.marisa_query_values(f"J:{sub}\t", limit=8)
                    if name_kanji in cands:
                        matched_kana = sub
                        break
                if matched_kana:
                    break
            if matched_kana:
                rom = jaconv.kana2alphabet(jaconv.kata2hira(matched_kana)).capitalize()
                if rom and rom.isascii():
                    result = result.replace(name_kanji + hon, rom + hon, 1)
        return result

    def handle_request(self, req: dict) -> dict:
        cmd = req.get("cmd", "CONVERT")
        raw_input = req.get("raw", "")
        app_tag = req.get("app_tag", "CHAT:SLACK")
        left_context = req.get("left_context", "")

        if not raw_input and cmd != "CLAUSE_CANDS":
            return {
                "status": "EMPTY", "text": "", "is_code_first": False,
                "candidates": [], "tab_preview": ""
            }

        # 1. 通常ライブ変換 (毎打鍵)
        if cmd == "CONVERT":
            with self._llm_lock:
                res = self.engine.convert(raw_input, left_context=left_context, app_tag=app_tag)

            pure_kana = re.sub(r"【ピン留め:(.+?)】", r"\1", res["tier0_resolved"])
            u_exact, u_prefix = self._lookup_user_dict(pure_kana)

            pref_key = f"{app_tag}::{raw_input}"
            kana_pref_key = f"{app_tag}::{res['tier0_resolved']}"
            pref = self.learned_prefs.get(pref_key) or self.learned_prefs.get(kana_pref_key)

            if u_exact:
                primary = u_exact[0]
            elif pref:
                primary = pref["preferred_output"]
            else:
                primary = res["final_top1"]

            is_cf = res["tier0_mode"].startswith("CODE_FIRST_ASCII")
            tab_en = res.get("tab_english", [])
            tab_preview = tab_en[0] if tab_en and tab_en[0] != primary else ""
            cands = self._enrich_candidates(primary, res["tier0_resolved"], tab_en)
            for extra in u_exact + u_prefix + ([res["final_top1"]] if res["final_top1"] != primary else []):
                if extra and extra not in cands:
                    cands.insert(1, extra)
            return {
                "status": "OK",
                "text": primary,
                "resolved_kana": res["tier0_resolved"],
                "is_code_first": is_cf,
                "candidates": cands[:10],
                "tab_preview": tab_preview
            }

        # 2. 250msデバウンス後の Tier 2 英語/変数名プレビュー (候補ウィンドウヘッダー表示用)
        elif cmd == "PREVIEW":
            with self._llm_lock:
                base_res = self.engine.convert(raw_input, left_context=left_context, app_tag=app_tag)
                if base_res["tier0_mode"].startswith("CODE_FIRST_ASCII"):
                    return {"status": "OK", "tab_preview": "", "source": "CODE_FIRST"}
                if base_res.get("tab_english"):
                    return {
                        "status": "OK",
                        "tab_preview": base_res["tab_english"][0],
                        "source": "TIER0"
                    }
                jp_draft = base_res["final_top1"]
                is_sentence = any(jp_draft.endswith(s) for s in ("ました", "ます", "です", "だ", "た", "る", "ない", "。")) or len(jp_draft) > 14
                if "DEV" in app_tag and not is_sentence:
                    t_res = self.engine.press_tab_english_axis(raw_input, app_tag=app_tag)
                    cands = t_res.get("tab_candidates", [])
                    preview = " / ".join(cands[:2]) if cands else ""
                else:
                    pure_kana = re.sub(r"【ピン留め:(.+?)】", r"\1", base_res["tier0_resolved"])
                    jp_for_tr = self._prepare_jp_for_translation(jp_draft, pure_kana)
                    sys_p = "Translate the following Japanese sentence into natural, concise English (SVO word order). Output ONLY the translated English sentence."
                    preview, _ = self.engine._run_tier2_prompt(sys_p, jp_for_tr, max_tokens=48)
            return {
                "status": "OK",
                "tab_preview": preview.strip(),
                "source": "TIER2"
            }

        # 3. Tabキー押下 (英語スペル / snake_case・camelCase / 全文SVO英訳)
        elif cmd == "TAB":
            custom_jp = req.get("jp_text", "")
            with self._llm_lock:
                base_res = self.engine.convert(raw_input, left_context=left_context, app_tag=app_tag)
                jp_draft = custom_jp if custom_jp else base_res["final_top1"]
                is_sentence = any(jp_draft.endswith(s) for s in ("ました", "ます", "です", "だ", "た", "る", "ない", "。")) or len(jp_draft) > 15

                if base_res["tab_english"] and not custom_jp:
                    w = base_res["tab_english"][0]
                    cands = list(dict.fromkeys([w, w.capitalize(), w.upper()]))
                elif "DEV" in app_tag and not is_sentence:
                    t_res = self.engine.press_tab_english_axis(raw_input, app_tag=app_tag)
                    cands = t_res["tab_candidates"]
                else:
                    pure_kana = re.sub(r"【ピン留め:(.+?)】", r"\1", base_res["tier0_resolved"])
                    jp_for_tr = self._prepare_jp_for_translation(jp_draft, pure_kana)
                    sys_p = "Translate the following Japanese sentence into natural, concise English (SVO word order). Output ONLY the translated English sentence."
                    en_svo, _ = self.engine._run_tier2_prompt(sys_p, jp_for_tr, max_tokens=64)
                    cands = [en_svo]

            return {
                "status": "OK",
                "text": cands[0] if cands else jp_draft,
                "resolved_kana": base_res["tier0_resolved"],
                "is_code_first": False,
                "candidates": cands,
                "tab_preview": cands[0] if cands else ""
            }

        # 4. Spaceキー押下 (通常の変換候補リスト: ユーザー辞書 + AI第1候補 + MARISA/Mozc頻度順候補 + ひらがな + カタカナ)
        elif cmd == "SPACE":
            with self._llm_lock:
                base_res = self.engine.convert(raw_input, left_context=left_context, app_tag=app_tag)
            pure_kana = re.sub(r"【ピン留め:(.+?)】", r"\1", base_res["tier0_resolved"])
            u_exact, u_prefix = self._lookup_user_dict(pure_kana)
            pref = self.learned_prefs.get(f"{app_tag}::{raw_input}") or self.learned_prefs.get(f"{app_tag}::{base_res['tier0_resolved']}")
            casual_jp = u_exact[0] if u_exact else (pref["preferred_output"] if pref else base_res["final_top1"])
            hira_only = jaconv.kata2hira(pure_kana)
            kata_only = jaconv.hira2kata(hira_only)
            enriched = self._enrich_candidates(casual_jp, base_res["tier0_resolved"], base_res.get("tab_english", []), max_cands=12)
            for extra in reversed(u_exact + u_prefix + ([base_res["final_top1"]] if base_res["final_top1"] != casual_jp else [])):
                if extra and extra not in enriched:
                    enriched.insert(1, extra)
            cands = list(dict.fromkeys(enriched + [hira_only, kata_only]))[:12]
            return {
                "status": "OK",
                "text": cands[0],
                "resolved_kana": base_res["tier0_resolved"],
                "is_code_first": False,
                "candidates": cands,
                "tab_preview": ""
            }

        # 5. Ctrl+J (ひらがな強制) / Ctrl+K (カタカナ強制)
        elif cmd in ("CTRL_J", "CTRL_K"):
            t0_res = self.engine.tier0.process_input(raw_input, app_tag=app_tag)
            clean_kana = t0_res["resolved_text"].replace("【ピン留め:", "").replace("】", "")
            hira = jaconv.alphabet2kana(clean_kana.lower()) if clean_kana.isascii() else jaconv.kata2hira(clean_kana)
            out = hira if cmd == "CTRL_J" else jaconv.hira2kata(hira)
            return {
                "status": "OK",
                "text": out,
                "resolved_kana": hira,
                "is_code_first": False,
                "candidates": [out],
                "tab_preview": ""
            }

        # 5b. 文節分割 (←/→ で単語・文節ごとに候補を選べる Google日本語入力風モード)
        elif cmd == "CLAUSES":
            with self._llm_lock:
                t0_res = self.engine.tier0.process_input(raw_input, app_tag=app_tag)
            pure_kana = re.sub(r"【ピン留め:(.+?)】", r"\1", t0_res["resolved_text"])
            parts = self._segment_into_clauses(pure_kana)
            clause_objs = []
            for p in parts:
                cands = self._clause_candidates(p, app_tag=app_tag)
                clause_objs.append({"kana": p, "candidates": cands})
            return {"status": "OK", "clauses": clause_objs, "resolved_kana": t0_res["resolved_text"]}

        # 5c. 単一文節の境界調整後の再変換 (Shift+← / Shift+→)
        elif cmd == "CLAUSE_CANDS":
            kana = req.get("kana", "")
            cands = self._clause_candidates(kana, app_tag=app_tag)
            return {"status": "OK", "candidates": cands}

        # 6. Enter確定時のSQLiteログ記録 ＋ 即時オンライン学習 (次回から第1候補へ即昇格)
        elif cmd == "COMMIT":
            ai_top1 = req.get("ai_top1", "")
            user_final = req.get("user_final", "")
            action = req.get("action", "ENTER")
            resolved_kana = req.get("resolved_kana", raw_input)
            with self._db_lock:
                self.engine.logger.log_commit(
                    app_tag=app_tag, context_before=left_context,
                    raw_input=raw_input, resolved_kana=resolved_kana,
                    ai_top1=ai_top1, user_final=user_final, action=action
                )
                # 機密文字列でなく、ユーザーが明示的に別候補を選んで確定した場合は即座に記憶
                if (
                    user_final and ai_top1 and user_final != ai_top1
                    and not self.engine.logger.is_sensitive(user_final, app_tag)
                    and len(raw_input) >= 2
                ):
                    entry = {
                        "app_tag": app_tag,
                        "input_kana": resolved_kana,
                        "preferred_output": user_final,
                        "learned_from_action": action,
                        "confidence": 0.99,
                    }
                    self.learned_prefs[f"{app_tag}::{raw_input}"] = entry
                    if resolved_kana and resolved_kana != raw_input:
                        self.learned_prefs[f"{app_tag}::{resolved_kana}"] = entry
                    try:
                        os.makedirs(os.path.dirname(self.prefs_path), exist_ok=True)
                        with open(self.prefs_path, "w", encoding="utf-8") as pf:
                            json.dump(self.learned_prefs, pf, ensure_ascii=False, indent=2)
                    except Exception:
                        pass
            return {"status": "LOGGED"}

        return {"status": "UNKNOWN_CMD"}

    def _handle_client(self, conn: socket.socket):
        try:
            data = conn.recv(16384)
            if data:
                req = json.loads(data.decode("utf-8"))
                resp = self.handle_request(req)
                conn.sendall(json.dumps(resp, ensure_ascii=False).encode("utf-8"))
        except Exception as e:
            traceback.print_exc()
            try:
                conn.sendall(json.dumps({"status": "ERROR", "error": str(e)}).encode("utf-8"))
            except Exception:
                pass
        finally:
            conn.close()

    def serve_forever(self):
        if os.path.exists(SOCKET_PATH):
            os.remove(SOCKET_PATH)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(SOCKET_PATH)
        os.chmod(SOCKET_PATH, 0o600)
        server.listen(32)
        with open(PID_PATH, "w", encoding="utf-8") as pf:
            pf.write(str(os.getpid()))
        print(f"\n🟢 [ONISHI-AI Daemon v3.1] Unixドメインソケット `{SOCKET_PATH}` で超低遅延待機開始！ (PID={os.getpid()})")

        while True:
            conn, _ = server.accept()
            t = threading.Thread(target=self._handle_client, args=(conn,), daemon=True)
            t.start()


def install_daemon_launchagent():
    project_dir = os.path.abspath(os.getcwd())
    python_bin = sys.executable
    script_path = os.path.join(project_dir, "scripts", "onishi_ime_daemon.py")
    log_path = os.path.join(project_dir, "logs", "onishi_ime_daemon.log")
    os.makedirs(os.path.join(project_dir, "logs"), exist_ok=True)
    plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.irumi.onishi-ai.daemon</string>
    <key>ProgramArguments</key>
    <array>
        <string>{python_bin}</string>
        <string>{script_path}</string>
    </array>
    <key>WorkingDirectory</key>
    <string>{project_dir}</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>{log_path}</string>
    <key>StandardErrorPath</key>
    <string>{log_path}</string>
</dict>
</plist>
"""
    local_plist = os.path.join(project_dir, "com.irumi.onishi-ai.daemon.plist")
    with open(local_plist, "w", encoding="utf-8") as f:
        f.write(plist_content)
    agent_dir = os.path.expanduser("~/Library/LaunchAgents")
    os.makedirs(agent_dir, exist_ok=True)
    dst_plist = os.path.join(agent_dir, "com.irumi.onishi-ai.daemon.plist")
    with open(dst_plist, "w", encoding="utf-8") as f:
        f.write(plist_content)
    print(f"✅ LaunchAgent plist を生成・配置しました: {dst_plist}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--install-launchagent", action="store_true")
    args = parser.parse_args()
    if args.install_launchagent:
        install_daemon_launchagent()
    else:
        OnishiIMESocketServer().serve_forever()
