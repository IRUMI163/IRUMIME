#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI (Step 4)
Tier 0 (大西配列ラティス・SymSpell・Shiftピン留め) + Tier 1 (zenz-v3.2-small GGUF) 直結パイプライン
"""

import json
import os
import re
import time
import jaconv
from llama_cpp import Llama

from build_dictionaries import CORE_TECH_AND_DAILY_WORDS, expand_katakana_variations, generate_english_typos
from scale_up_and_build_train import generate_soramimi_readings_v2
from tier0_engine_cli import Tier0Engine

# 1. 日本語ローマ字では絶対に成立しない子音並び (途中入力の語末子音 donat 等は誤爆させない)
STRICT_NON_ROMAJI_RE = re.compile(
    r'(?:'
    r'c(?![hia])|'                                  # ch, ci, ca 以外の c (fucntion, code等)
    r'[bcdfghjklmnpqrstvwxz]{2}(?![aiueoyh])|'      # 3連続子音
    r'(?:cn|ct|lt|rt|ft|pt|bt|gt|dt|mt|nt|st|sk|sp|sm|sn|sl|sw|tw|dw|kw|gw|pl|pr|bl|br|fl|fr|gl|gr|cl|cr|dr|tr|th|ph|gh|wh)'
    r')',
    re.IGNORECASE
)

def rebuild_en_multi_readings():
    """修正版空耳 (あーちべ等) を含めて data/dicts/en_multi_readings.json を最新化"""
    en_to_readings = {}
    reading_to_en = {}
    typo_to_en = {}

    for raw_word, base_readings in CORE_TECH_AND_DAILY_WORDS.items():
        word = raw_word.strip()
        all_readings = set()
        for br in base_readings:
            all_readings.update(expand_katakana_variations(br))
        all_readings.update(generate_soramimi_readings_v2(word))

        en_to_readings[word] = sorted(list(all_readings))
        for r in all_readings:
            reading_to_en.setdefault(r, [])
            if word not in reading_to_en[r]:
                reading_to_en[r].append(word)

        for t in generate_english_typos(word):
            typo_to_en.setdefault(t, [])
            if word not in typo_to_en[t]:
                typo_to_en[t].append(word)

    with open("data/dicts/en_multi_readings.json", "w", encoding="utf-8") as f:
        json.dump({
            "en_to_readings": en_to_readings,
            "reading_to_en": reading_to_en,
            "en_typo_to_correct": typo_to_en
        }, f, ensure_ascii=False, indent=2)


class OnishiAIPipeline:
    def __init__(self, model_path=None):
        if model_path is None:
            model_path = "models/zenz-onishi-Q8_0.gguf" if os.path.exists("models/zenz-onishi-Q8_0.gguf") else "models/ggml-model-Q5_K_M.gguf"
        rebuild_en_multi_readings()
        # Tier 0 の非ローマ字正規表現を強化版に差し替え
        import tier0_engine_cli
        tier0_engine_cli.NON_ROMAJI_PATTERNS = STRICT_NON_ROMAJI_RE
        self.tier0 = Tier0Engine()

        print(f"🧠 [Tier 1] zenz-v3.2-small ({model_path}) を M6 Metal GPU にロード中...")
        self.llm = Llama(
            model_path=model_path,
            n_gpu_layers=-1,  # M6 Metal GPU に全レイヤーオフロード
            n_ctx=512,
            verbose=False
        )
        print("✅ [Tier 1] ロード完了！")

    def convert(self, raw_input: str, left_context: str = "", app_tag: str = "DEV:VSCODE") -> dict:
        t0 = time.perf_counter()
        t0_res = self.tier0.process_input(raw_input, app_tag=app_tag)

        # Tier 0 で Code-First ASCII / 英語スペル補正 / 全大文字略語 と確定した場合は Tier 1 不要で即返却
        if not t0_res["mode"].startswith("JAPANESE_KANA_LATTICE"):
            return {
                "raw_input": raw_input,
                "tier0_mode": t0_res["mode"],
                "tier0_resolved": t0_res["resolved_text"],
                "final_top1": t0_res["resolved_text"],
                "tab_english": t0_res["en_suggestions"],
                "tier0_ms": t0_res["latency_ms"],
                "tier1_ms": 0.0
            }

        # DEVアプリで単一の空耳/カタカナ英語単語を打った場合 (例: でふぁうると -> default, あーちべ -> archive)
        resolved_kana = t0_res["resolved_text"]
        if t0_res["en_suggestions"] and ("DEV" in app_tag or "VSCODE" in app_tag):
            top_en = t0_res["en_suggestions"][0]
            return {
                "raw_input": raw_input,
                "tier0_mode": "MODE_LESS_EN_DIRECT (空耳/カタカナ読みから直接英語化)",
                "tier0_resolved": resolved_kana,
                "final_top1": top_en,
                "tab_english": t0_res["en_suggestions"],
                "tier0_ms": t0_res["latency_ms"],
                "tier1_ms": 0.0
            }

        # Tier 1 (zenz-v3.2-small) によるニューラルかな漢字変換 (Shiftピン留め区間のみ保護し、ASCIIは文脈ごと1パスで変換)
        t1_start = time.perf_counter()
        app_prefix = app_tag.split(":")[0] if app_tag else "CHAT"
        segments = re.split(r'(【ピン留め:.+?】)', resolved_kana)
        converted_parts = []
        running_context = left_context

        for seg in segments:
            if not seg:
                continue
            pin_match = re.match(r'^【ピン留め:(.+?)】$', seg)
            if pin_match:
                # Shiftピン留めされた箇所は絶対に漢字化せずひらがなのまま固定！
                hira_fixed = pin_match.group(1)
                converted_parts.append(hira_fixed)
                running_context += hira_fixed
            else:
                # zenz-v3 制御タグ付きプロンプト: \uEE04{APP}\uEE02{左文脈}\uEE00{カタカナ読み}\uEE01
                kata_input = "".join(jaconv.hira2kata(ch) if ("\u3041" <= ch <= "\u3096" or ch == "ー") else ch for ch in seg)
                if running_context:
                    prompt = f"\uEE04{app_prefix}\uEE02{running_context}\uEE00{kata_input}\uEE01"
                else:
                    prompt = f"\uEE04{app_prefix}\uEE00{kata_input}\uEE01"
                out = self.llm(
                    prompt,
                    max_tokens=len(kata_input) * 2 + 4,
                    temperature=0.0,
                    stop=["\n", "</s>", "\uEE00", "\uEE01", "\uEE02", "\uEE04"]
                )
                kanji_out = out["choices"][0]["text"].strip()
                converted_parts.append(kanji_out)
                running_context += kanji_out

        t1_ms = (time.perf_counter() - t1_start) * 1000
        return {
            "raw_input": raw_input,
            "tier0_mode": t0_res["mode"],
            "tier0_resolved": resolved_kana,
            "final_top1": "".join(converted_parts),
            "tab_english": t0_res["en_suggestions"],
            "tier0_ms": t0_res["latency_ms"],
            "tier1_ms": round(t1_ms, 2)
        }


if __name__ == "__main__":
    pipe = OnishiAIPipeline()
    tests = [
        ("fucntion", "DEV:VSCODE"),
        ("VideoAnlyzerTool", "DEV:VSCODE"),
        ("でふぁうると", "DEV:VSCODE"),
        ("あーちべ", "DEV:VSCODE"),
        ("きのういったKotoをわすれた", "CHAT:SLACK"),
        ("きのういったKOtoをわすれた", "CHAT:SLACK"),
        ("きのうPythonをかいた", "CHAT:SLACK"),
        ("きょうはいいtenkiですね", "CHAT:SLACK"),
        ("aktまった", "CHAT:SLACK"),  # 大西ロールオーバー akt (kat) + まった -> かたまった / 決まった
    ]
    print("\n" + "="*85)
    print("🔥 Tier 0 + Tier 1 (zenz-v3.2-small Metal GPU) 統合ライブ変換テスト")
    print("="*85)
    for raw_in, app in tests:
        r = pipe.convert(raw_in, app_tag=app)
        print(f"🔹 入力: `{raw_in:24s}` [{app:10s}]")
        print(f"   Tier 0 ({r['tier0_ms']:.3f}ms): {r['tier0_resolved']} [{r['tier0_mode']}]")
        print(f"   最終変換 (Tier 1 {r['tier1_ms']:.2f}ms): 👉 【 {r['final_top1']} 】 (Tab英語候補: {r['tab_english']})\n")
