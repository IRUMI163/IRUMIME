#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI (Step 7)
対話型ライブIMEテストシェル (CLI Playground)
"""

import json
import os
from onishi_full_3tier_cli import OnishiFull3TierEngine
from nightly_sleep_learning import fixed_onishi_rollover, run_nightly_sleep_learning

def main():
    engine = OnishiFull3TierEngine()
    engine.tier0.fix_onishi_rollover = lambda raw, fast_rollover=True: fixed_onishi_rollover(raw, fast_rollover)

    # キャメルケースタイポ自動補正パッチ
    orig_process = engine.tier0.process_input
    def patched_process(raw_input: str, app_tag: str = "DEV:VSCODE") -> dict:
        res = orig_process(raw_input, app_tag=app_tag)
        if res["mode"].startswith("CODE_FIRST_ASCII"):
            low = raw_input.lower()
            if low not in engine.tier0.canonical_case_map and res["en_suggestions"]:
                res["resolved_text"] = res["en_suggestions"][0]
        return res
    engine.tier0.process_input = patched_process

    prefs_path = "data/dicts/user_learned_preferences.json"
    def load_prefs():
        if os.path.exists(prefs_path):
            with open(prefs_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    learned_prefs = load_prefs()
    current_app = "DEV:VSCODE"
    left_context = ""

    print("\n" + "="*88)
    print("🎹 Project: ONISHI-AI 対話型ライブ変換シェル 起動！")
    print("="*88)
    print("【使い方】")
    print("  ・普通にローマ字/かな/英語を打って Enter ➔ ライブ変換 (Tier 0 + Tier 1)")
    print("  ・末尾に `\\t` (または `/tab`) をつけて Enter ➔ Tab英語軸 (単語/変数名/全文SVO英訳)")
    print("  ・末尾に `/space` をつけて Enter           ➔ Space敬語軸 (ガチビジネス敬語変換)")
    print("  ・`/app vscode` | `/app slack` | `/app mail` ➔ アクティブアプリの切り替え")
    print("  ・`/sleep`                                  ➔ その場で夜間睡眠学習を実行して即反映")
    print("  ・`/clear` (文脈リセット) / `/q` (終了)")
    print("="*88 + "\n")

    while True:
        try:
            user_in = input(f"[{current_app}] (文脈:'{left_context[-15:]}') > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n👋 終了します。")
            break

        if not user_in:
            continue
        if user_in in ("/q", "/quit", "exit"):
            print("👋 終了します。")
            break
        if user_in == "/clear":
            left_context = ""
            print("🧹 左文脈をリセットしました。")
            continue
        if user_in.startswith("/app "):
            tag = user_in.split(" ", 1)[1].upper()
            if "VSCODE" in tag or "DEV" in tag:
                current_app = "DEV:VSCODE"
            elif "MAIL" in tag or "GMAIL" in tag:
                current_app = "MAIL:GMAIL"
            else:
                current_app = "CHAT:SLACK"
            print(f"🔄 アプリコンテキストを `{current_app}` に切り替えました。")
            continue
        if user_in == "/sleep":
            run_nightly_sleep_learning()
            learned_prefs = load_prefs()
            continue

        # Tab英語軸トリガー判定
        if user_in.endswith("/tab") or user_in.endswith("\\t"):
            raw_text = user_in.replace("/tab", "").replace("\\t", "").strip()
            base_res = engine.convert(raw_text, left_context=left_context, app_tag=current_app)
            jp_draft = base_res["final_top1"]

            # 文末が「ました/ます/です/だ/。」等で終わるか15文字超ならSVO全文英訳、それ以外のDEV句なら変数名生成
            is_sentence = any(jp_draft.endswith(suf) for suf in ("ました", "ます", "です", "だ", "た", "る", "ない", "。")) or len(jp_draft) > 15
            if base_res["tab_english"]:
                w = base_res["tab_english"][0]
                cands = list(dict.fromkeys([w, w.capitalize(), w.upper()]))
                ms = 0.01
            elif "DEV" in current_app and not is_sentence:
                res = engine.press_tab_english_axis(raw_text, app_tag=current_app)
                cands, ms = res["tab_candidates"], res["latency_ms"]
            else:
                sys_p = "Translate the following Japanese sentence into natural, concise English (SVO word order). Output ONLY the translated English sentence."
                en_svo, ms = engine._run_tier2_prompt(sys_p, jp_draft, max_tokens=64)
                cands = [en_svo]

            print(f"  🇯🇵 日本語下書き: {jp_draft}")
            print(f"  🇬🇧 Tab英語候補 ({ms:.2f}ms): 👉 【 {cands[0]} 】 (他候補: {cands[1:]})")
            engine.logger.log_commit(current_app, left_context, raw_text, raw_text, jp_draft, cands[0], "TAB_EN")
            left_context += cands[0] + " "
            continue

        # Space敬語軸トリガー判定
        if user_in.endswith("/space"):
            raw_text = user_in.replace("/space", "").strip()
            base_res = engine.convert(raw_text, left_context=left_context, app_tag=current_app)
            casual_jp = base_res["final_top1"]
            sys_p_keigo = (
                "入力されたラフな日本語を、取引先に送る完璧なビジネス敬語に書き換えてください。\n"
                "ルール: 「了解」は必ず「承知いたしました」に変え、「やります」は「対応いたします」に変えてください。結果の1文のみ出力してください。"
            )
            keigo_str, ms = engine._run_tier2_prompt(sys_p_keigo, casual_jp, max_tokens=64)
            print(f"  💬 通常変換: {casual_jp}")
            print(f"  👔 Space敬語 ({ms:.2f}ms): 👉 【 {keigo_str} 】")
            engine.logger.log_commit(current_app, left_context, raw_text, raw_text, casual_jp, keigo_str, "SPACE_KEIGO")
            left_context += keigo_str
            continue

        # 通常打鍵 (まず睡眠学習キャッシュをチェック！)
        pref_key = f"{current_app}::{user_in}"
        if pref_key in learned_prefs:
            auto_out = learned_prefs[pref_key]["preferred_output"]
            print(f"  ⚡ [睡眠学習キャッシュ自動変換 (0.005ms)]: 👉 【 {auto_out} 】")
            left_context += auto_out
            continue

        res = engine.convert(user_in, left_context=left_context, app_tag=current_app)
        print(f"  ⚙️ Tier0 ({res['tier0_ms']:.3f}ms): `{res['tier0_resolved']}` | 🧠 Tier1 ({res['tier1_ms']:.2f}ms)")
        print(f"  👉 確定出力: 【 {res['final_top1']} 】 (Tab候補: {res['tab_english']})")
        engine.logger.log_commit(current_app, left_context, user_in, res['tier0_resolved'], res['final_top1'], res['final_top1'], "ENTER")
        left_context += res['final_top1']

if __name__ == "__main__":
    main()
