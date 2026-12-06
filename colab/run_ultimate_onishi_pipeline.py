#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI — Ultimate All-in-One 7-Phase Colab GPU Pipeline
Designed to run via `google-colab-cli` (`colab exec -f colab/run_ultimate_onishi_pipeline.py`)
on Google Colab L4 / A100 GPU (Google AI Pro).

Phases:
  [Phase 1] 5M+ Word Dictionary (dwyl 370k + CMUdict 135k + Mozc 1.28M + SymSpell 82k freq
            + Qwen2.5-7B-Instruct batched Soramimi/Katakana expansion + Onishi physical typos)
            -> output_for_mac/onishi_million.marisa
  [Phase 2] Onishi Layout Physical & Syllable-Break Rollover Statistical Weight Table
            -> output_for_mac/onishi_rollover_weights.json
  [Phase 3] Large-Scale Training Data Synthesis (zenz-v2.5-dataset 300k + Qwen2.5-7B distilled
            DEV/CHAT/MAIL modeless JP-EN + Tier 2 Variable/SVO/Keigo dataset + 20k replay buffer)
            -> output_for_mac/replay_buffer_20k.jsonl
  [Phase 4] Tier 1 (Miwa-Keita/zenz-v3.1-small 95M) Full BF16 SFT (Trap #1 & #3 safe)
  [Phase 5] Tier 2 (Qwen/Qwen2.5-1.5B-Instruct) LoRA (r=32) SFT & Merge
  [Phase 6] llama.cpp Build + GGUF Conversion (pre='default', 32-byte aligned) + llama-quantize
            -> output_for_mac/zenz-onishi-Q8_0.gguf
            -> output_for_mac/zenz-onishi-Q5_K_M.gguf
            -> output_for_mac/qwen2.5-1.5b-onishi-Q4_K_M.gguf
  [Phase 7] Verification & Summary Manifest
"""

import argparse
import gc
import glob
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from collections import Counter, defaultdict

os.environ["TOKENIZERS_PARALLELISM"] = "false"

WORK_DIR = os.path.abspath("onishi_colab_work")
RAW_DIR = os.path.join(WORK_DIR, "raw_corpora")
OUT_DIR = os.path.join(WORK_DIR, "output_for_mac")
LLAMA_CPP_DIR = os.path.join(WORK_DIR, "llama.cpp")
os.makedirs(RAW_DIR, exist_ok=True)
os.makedirs(OUT_DIR, exist_ok=True)


def run_cmd(cmd, cwd=None, check=True):
    print(f"$ {' '.join(cmd) if isinstance(cmd, list) else cmd}", flush=True)
    return subprocess.run(cmd, cwd=cwd, check=check)


def ensure_dependencies():
    print("📦 [Setup] Checking & installing required Python packages...", flush=True)
    pkgs = [
        "transformers>=4.46.0",
        "accelerate>=0.34.0",
        "datasets>=3.0.0",
        "peft>=0.13.0",
        "marisa-trie",
        "jaconv",
        "gguf",
        "sentencepiece",
        "tqdm",
    ]
    run_cmd([sys.executable, "-m", "pip", "install", "-q", "--upgrade"] + pkgs)


def download_file(url: str, dst: str):
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return
    print(f"⬇️ Downloading {url} -> {dst}", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "ONISHI-AI-Colab/3.1"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(dst, "wb") as out:
        out.write(resp.read())


def download_corpora():
    download_file(
        "https://raw.githubusercontent.com/dwyl/english-words/master/words_alpha.txt",
        os.path.join(RAW_DIR, "words_alpha.txt"),
    )
    download_file(
        "https://raw.githubusercontent.com/cmusphinx/cmudict/master/cmudict.dict",
        os.path.join(RAW_DIR, "cmudict.dict"),
    )
    download_file(
        "https://raw.githubusercontent.com/wolfgarbe/SymSpell/master/SymSpell/frequency_dictionary_en_82_765.txt",
        os.path.join(RAW_DIR, "freq_en_82k.txt"),
    )
    for i in range(10):
        download_file(
            f"https://raw.githubusercontent.com/google/mozc/master/src/data/dictionary_oss/dictionary{i:02d}.txt",
            os.path.join(RAW_DIR, f"mozc_dict_{i:02d}.txt"),
        )


# =====================================================================
# Shared Onishi Layout & Phonetics Helpers
# =====================================================================
VOWELS = set("aiueo")
CONSONANTS = set("bcdfghjklmnpqrstvwxyz")
VALID_CLUSTERS = {
    "sh", "ch", "ts", "ky", "sy", "ty", "ny", "hy", "my", "ry",
    "gy", "zy", "dy", "by", "py", "xt", "lt", "xw", "lw", "kw", "gw"
}

ONISHI_COORDS = {
    # Left hand (vowels + left punctuation)
    "q": (0, 0), "l": (1, 0), "u": (2, 0), ",": (3, 0), ".": (4, 0),
    "e": (0, 1), "i": (1, 1), "a": (2, 1), "o": (3, 1), "-": (4, 1),
    "z": (0, 2), "x": (1, 2), "c": (2, 2), "v": (3, 2), ";": (4, 2),
    # Right hand (consonants)
    "f": (6, 0), "w": (7, 0), "r": (8, 0), "y": (9, 0), "p": (10, 0),
    "k": (6, 1), "t": (7, 1), "n": (8, 1), "s": (9, 1), "h": (10, 1),
    "g": (6, 2), "d": (7, 2), "m": (8, 2), "j": (9, 2), "b": (10, 2),
}

ARPABET_TO_KANA = {
    "AA": "あ", "AE": "あ", "AH": "あ", "AO": "おー", "AW": "あう", "AY": "あい",
    "B": "ぶ", "CH": "ち", "D": "ど", "DH": "ず", "EH": "え", "ER": "あー",
    "EY": "えい", "F": "ふ", "G": "ぐ", "HH": "は", "IH": "い", "IY": "いー",
    "JH": "じ", "K": "く", "L": "る", "M": "む", "N": "ん", "NG": "んぐ",
    "OW": "おう", "OY": "おい", "P": "ぷ", "R": "る", "S": "す", "SH": "し",
    "T": "と", "TH": "す", "UH": "う", "UW": "うー", "V": "ぶ", "W": "う",
    "Y": "い", "Z": "ず", "ZH": "じ"
}

CV_MERGE = {
    ("B", "あ"): "ば", ("B", "い"): "び", ("B", "う"): "ぶ", ("B", "え"): "べ", ("B", "お"): "ぼ",
    ("D", "あ"): "だ", ("D", "い"): "でぃ", ("D", "う"): "どぅ", ("D", "え"): "で", ("D", "お"): "ど",
    ("F", "あ"): "ふぁ", ("F", "い"): "ふぃ", ("F", "う"): "ふ", ("F", "え"): "ふぇ", ("F", "お"): "ふぉ",
    ("G", "あ"): "が", ("G", "い"): "ぎ", ("G", "う"): "ぐ", ("G", "え"): "げ", ("G", "お"): "ご",
    ("HH", "あ"): "は", ("HH", "い"): "ひ", ("HH", "う"): "ふ", ("HH", "え"): "へ", ("HH", "お"): "ほ",
    ("JH", "あ"): "じゃ", ("JH", "い"): "じ", ("JH", "う"): "じゅ", ("JH", "え"): "じぇ", ("JH", "お"): "じょ",
    ("CH", "あ"): "ちゃ", ("CH", "い"): "ち", ("CH", "う"): "ちゅ", ("CH", "え"): "ちぇ", ("CH", "お"): "ちょ",
    ("K", "あ"): "か", ("K", "い"): "き", ("K", "う"): "く", ("K", "え"): "け", ("K", "お"): "こ",
    ("L", "あ"): "ら", ("L", "い"): "り", ("L", "う"): "る", ("L", "え"): "れ", ("L", "お"): "ろ",
    ("M", "あ"): "ま", ("M", "い"): "み", ("M", "う"): "む", ("M", "え"): "め", ("M", "お"): "も",
    ("N", "あ"): "な", ("N", "い"): "に", ("N", "う"): "ぬ", ("N", "え"): "ね", ("N", "お"): "の",
    ("P", "あ"): "ぱ", ("P", "い"): "ぴ", ("P", "う"): "ぷ", ("P", "え"): "ぺ", ("P", "お"): "ぽ",
    ("R", "あ"): "ら", ("R", "い"): "り", ("R", "う"): "る", ("R", "え"): "れ", ("R", "お"): "ろ",
    ("S", "あ"): "さ", ("S", "い"): "し", ("S", "う"): "す", ("S", "え"): "せ", ("S", "お"): "そ",
    ("SH", "あ"): "しゃ", ("SH", "い"): "し", ("SH", "う"): "しゅ", ("SH", "え"): "しぇ", ("SH", "お"): "しょ",
    ("T", "あ"): "た", ("T", "い"): "てぃ", ("T", "う"): "とぅ", ("T", "え"): "て", ("T", "お"): "と",
    ("V", "あ"): "ば", ("V", "い"): "び", ("V", "う"): "ぶ", ("V", "え"): "べ", ("V", "お"): "ぼ",
    ("W", "あ"): "わ", ("W", "い"): "うぃ", ("W", "う"): "う", ("W", "え"): "うぇ", ("W", "お"): "うぉ",
    ("Z", "あ"): "ざ", ("Z", "い"): "じ", ("Z", "う"): "ず", ("Z", "え"): "ぜ", ("Z", "お"): "ぞ",
}

STRESS_RE = re.compile(r"\d+")
NON_KANA_RE = re.compile(r"[^ぁ-んー]")


def arpabet_to_hiragana(phones: list) -> str:
    cleaned = [STRESS_RE.sub("", p) for p in phones]
    out, i, n = [], 0, len(cleaned)
    while i < n:
        p = cleaned[i]
        if i + 1 < n:
            next_kana = ARPABET_TO_KANA.get(cleaned[i + 1], "")
            if next_kana and next_kana[0] in "あいうえお" and (p, next_kana[0]) in CV_MERGE:
                out.append(CV_MERGE[(p, next_kana[0])] + next_kana[1:])
                i += 2
                continue
        out.append(ARPABET_TO_KANA.get(p, ""))
        i += 1
    return "".join(out)


def expand_kana_variants(hira: str) -> list:
    variants = {hira}
    if "ー" in hira:
        variants.add(hira.replace("ー", ""))
    for src, dst in (("ふぇ", "へ"), ("てぃ", "ち"), ("でぃ", "じ"), ("うぃ", "い"), ("えい", "えー"), ("おう", "おー"), ("ヴ", "ぶ")):
        if src in hira:
            variants.add(hira.replace(src, dst))
    return [v for v in variants if len(v) >= 2]


def force_soramimi(w: str) -> list:
    import jaconv
    s = w.lower()
    s = s.replace("ch", "CH").replace("sh", "SH").replace("th", "s").replace("ph", "f")
    s = s.replace("tion", "shon").replace("sion", "shon").replace("ture", "cha")
    s = s.replace("l", "r").replace("v", "b").replace("c", "k").replace("q", "k").replace("x", "kusu")
    s = s.replace("CH", "ch").replace("SH", "sh")
    out, i, n = [], 0, len(s)
    while i < n:
        ch = s[i]
        if ch in VOWELS or ch == "-":
            out.append(ch)
            i += 1
        elif ch == "n":
            out.append("nn" if (i + 1 == n or (s[i + 1] not in VOWELS and s[i + 1] != "y")) else "n")
            i += 1
        elif s[i:i + 2] in ("ch", "sh", "ts"):
            cl = s[i:i + 2]
            out.append(cl if (i + 2 < n and s[i + 2] in VOWELS) else cl + "i")
            i += 2
        else:
            if i + 1 < n and (s[i + 1] in VOWELS or s[i + 1] == ch):
                out.append(ch)
            else:
                out.append(ch + ("o" if ch in ("t", "d") else "u"))
            i += 1
    kana = NON_KANA_RE.sub("", jaconv.alphabet2kana("".join(out)))
    res = [kana] if len(kana) >= 2 else []
    for v, vh in (("a", "あ"), ("i", "い"), ("u", "う"), ("e", "え"), ("o", "お")):
        if w.startswith(v + "r") and len(w) > 3 and len(kana) >= 2:
            k2 = NON_KANA_RE.sub("", vh + "ー" + kana[2:])
            if len(k2) >= 2 and k2 not in res:
                res.append(k2)
    return res


def get_onishi_adjacent_keys() -> dict:
    adj = defaultdict(list)
    keys = [k for k in ONISHI_COORDS if k.isalpha()]
    for k1 in keys:
        x1, y1 = ONISHI_COORDS[k1]
        for k2 in keys:
            if k1 == k2:
                continue
            x2, y2 = ONISHI_COORDS[k2]
            dist = math.hypot(x1 - x2, y1 - y2)
            if dist <= 1.1:
                adj[k1].append(k2)
    return dict(adj)


# =====================================================================
# Phase 1 & 3A: Qwen2.5-7B-Instruct Batched Teacher Distillation
# =====================================================================
def run_teacher_7b_distillation(top_en_words: list, num_soramimi_words: int = 1500, num_tier2_pairs: int = 3600):
    import torch
    from transformers import AutoTokenizer, AutoModelForCausalLM
    from tqdm.auto import tqdm

    vram_gb = (torch.cuda.get_device_properties(0).total_memory / (1024**3)) if torch.cuda.is_available() else 0
    use_bf16 = torch.cuda.is_available() and (torch.cuda.get_device_capability(0)[0] >= 8)
    dtype = torch.bfloat16 if use_bf16 else torch.float16
    teacher_id = "Qwen/Qwen2.5-7B-Instruct" if vram_gb >= 20 else "Qwen/Qwen2.5-3B-Instruct"
    print(f"\n🔥 [Teacher LLM] VRAM={vram_gb:.1f}GB -> Loading {teacher_id} ({dtype}) for Soramimi + Tier 1/2 Distillation...", flush=True)
    tok = AutoTokenizer.from_pretrained(teacher_id, padding_side="left")
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        teacher_id,
        torch_dtype=dtype,
        device_map="auto",
    )
    model.eval()

    def batch_generate(prompts: list, max_new_tokens: int = 256, batch_size: int = 16) -> list:
        outputs = []
        for i in tqdm(range(0, len(prompts), batch_size), desc="Teacher 7B Batch"):
            batch = prompts[i:i + batch_size]
            enc = tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=512).to(model.device)
            with torch.no_grad():
                gen = model.generate(
                    **enc,
                    max_new_tokens=max_new_tokens,
                    do_sample=True,
                    temperature=0.6,
                    top_p=0.9,
                    pad_token_id=tok.pad_token_id,
                )
            in_len = enc["input_ids"].shape[1]
            for row in gen:
                outputs.append(tok.decode(row[in_len:], skip_special_tokens=True))
            print(f"   [Teacher] Batch {i//batch_size + 1}/{(len(prompts)+batch_size-1)//batch_size} done", flush=True)
        return outputs

    # 1. Batched Soramimi & Katakana readings for high-frequency English words (20 words per prompt)
    llm_soramimi = defaultdict(set)
    selected = [w for w in top_en_words if 4 <= len(w) <= 16][:num_soramimi_words]
    chunk_size = 20
    sora_prompts = []
    for i in range(0, len(selected), chunk_size):
        chunk = selected[i:i + chunk_size]
        msgs = [
            {
                "role": "system",
                "content": (
                    "あなたは日本語IMEの辞書構築AIです。与えられた英単語リストに対し、"
                    "日本人が入力しそうな「一般的なカタカナ読み（ひらがな表記）」と「スペル無理やりローマ字読み（空耳）」を"
                    "各単語につき2〜4個ずつ、必ず `word: 読み1, 読み2, 読み3` の形式で1行ずつ出力してください。"
                ),
            },
            {"role": "user", "content": ", ".join(chunk)},
        ]
        sora_prompts.append(tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True))

    print(f"✨ [Teacher 7B] Generating realistic katakana/soramimi for {len(selected)} top English words...", flush=True)
    sora_outs = batch_generate(sora_prompts, max_new_tokens=384, batch_size=16)
    for txt in sora_outs:
        for line in txt.splitlines():
            if ":" not in line:
                continue
            w, rhs = line.split(":", 1)
            w = re.sub(r"[^a-z]", "", w.lower().strip())
            if len(w) < 3:
                continue
            for r in re.split(r"[,、/・\s]+", rhs):
                r_clean = NON_KANA_RE.sub("", r.strip())
                if 2 <= len(r_clean) <= 18:
                    llm_soramimi[w].add(r_clean)
    print(f"✅ [Teacher 7B] Generated {sum(len(v) for v in llm_soramimi.values()):,d} LLM soramimi/katakana readings!", flush=True)

    # 2. Tier 2 Instruction Distillation (Variable naming + JP->EN SVO + Business Keigo)
    tier2_samples = []
    topics = [
        "認証", "ユーザー情報", "データベース接続", "キャッシュ削除", "ファイル圧縮", "ログ出力",
        "エラー処理", "非同期リクエスト", "画像リサイズ", "検索インデックス", "設定読み込み", "決済処理",
        "デプロイ", "コードレビュー", "会議日程", "納期調整", "バグ修正", "テスト自動化",
        "APIレスポンス", "メモリ最適化", "キーボード入力", "辞書更新", "モデル量子化", "進捗報告",
    ]
    n_var_batches = max(10, num_tier2_pairs // 30)
    t2_prompts = []
    t2_kinds = []
    for idx in range(n_var_batches):
        topic = topics[idx % len(topics)]
        # A: Variable naming (JSON array for high parse yield)
        msgs_v = [
            {"role": "system", "content": '必ずJSON配列のみを出力してください。[{"jp":"日本語フレーズ","snake":"snake_case","camel":"camelCase"}] の形式で8個生成。'},
            {"role": "user", "content": f"テーマ: {topic}（ユニークで実用的な変数名ペアを8個）"},
        ]
        t2_prompts.append(tok.apply_chat_template(msgs_v, tokenize=False, add_generation_prompt=True))
        t2_kinds.append("VAR")

        # B: JP -> EN SVO translation
        msgs_e = [
            {"role": "system", "content": '必ずJSON配列のみを出力してください。[{"jp":"日本語文","en":"English SVO sentence"}] の形式で8個生成。'},
            {"role": "user", "content": f"テーマ: {topic}（開発チャット・ビジネス・日常の自然な文を8個）"},
        ]
        t2_prompts.append(tok.apply_chat_template(msgs_e, tokenize=False, add_generation_prompt=True))
        t2_kinds.append("SVO")

        # C: Casual JP -> Business Keigo
        msgs_k = [
            {"role": "system", "content": '必ずJSON配列のみを出力してください。[{"casual":"ラフ文","keigo":"ビジネス敬語"}] の形式で8個生成。'},
            {"role": "user", "content": f"テーマ: {topic}（「了解」→「承知いたしました」等を含む自然なペアを8個）"},
        ]
        t2_prompts.append(tok.apply_chat_template(msgs_k, tokenize=False, add_generation_prompt=True))
        t2_kinds.append("KEIGO")

    print(f"✨ [Teacher 7B] Distilling Tier 2 dataset ({len(t2_prompts)} prompts)...", flush=True)
    t2_outs = batch_generate(t2_prompts, max_new_tokens=512, batch_size=16)
    for kind, txt in zip(t2_kinds, t2_outs):
        m = re.search(r"\[[\s\S]*\]", txt)
        if m:
            try:
                arr = json.loads(m.group(0))
                if isinstance(arr, list):
                    for item in arr:
                        if not isinstance(item, dict):
                            continue
                        if kind == "VAR" and item.get("jp") and item.get("snake") and item.get("camel"):
                            tier2_samples.append({
                                "system": "日本語のフレーズを最適なプログラム変数名 (snake_case, camelCase) に変換してください。出力は `snake_case / camelCase` のみ。",
                                "user": str(item["jp"]).strip(),
                                "assistant": f"{str(item['snake']).strip()} / {str(item['camel']).strip()}",
                            })
                        elif kind == "SVO" and item.get("jp") and item.get("en"):
                            tier2_samples.append({
                                "system": "Translate the following Japanese sentence into natural, concise English (SVO word order). Output ONLY the translated English sentence.",
                                "user": str(item["jp"]).strip(),
                                "assistant": str(item["en"]).strip(),
                            })
                        elif kind == "KEIGO" and item.get("casual") and item.get("keigo"):
                            tier2_samples.append({
                                "system": "入力されたラフな日本語を、取引先に送る完璧なビジネス敬語に書き換えてください。結果の1文のみ出力してください。",
                                "user": str(item["casual"]).strip(),
                                "assistant": str(item["keigo"]).strip(),
                            })
                    continue
            except Exception:
                pass
        for line in txt.splitlines():
            parts = [p.strip() for p in line.split("\t") if p.strip()]
            if kind == "VAR" and len(parts) >= 3:
                tier2_samples.append({
                    "system": "日本語のフレーズを最適なプログラム変数名 (snake_case, camelCase) に変換してください。出力は `snake_case / camelCase` のみ。",
                    "user": parts[0],
                    "assistant": f"{parts[1]} / {parts[2]}",
                })
            elif kind == "SVO" and len(parts) >= 2:
                tier2_samples.append({
                    "system": "Translate the following Japanese sentence into natural, concise English (SVO word order). Output ONLY the translated English sentence.",
                    "user": parts[0],
                    "assistant": parts[1],
                })
            elif kind == "KEIGO" and len(parts) >= 2:
                tier2_samples.append({
                    "system": "入力されたラフな日本語を、取引先に送る完璧なビジネス敬語に書き換えてください。結果の1文のみ出力してください。",
                    "user": parts[0],
                    "assistant": parts[1],
                })

    print(f"✅ [Teacher 7B] Distilled {len(tier2_samples):,d} Tier 2 instruction pairs!", flush=True)
    del model, tok
    gc.collect()
    torch.cuda.empty_cache()
    return llm_soramimi, tier2_samples


# =====================================================================
# Phase 1: 5M+ Word Ultimate MARISA-Trie Builder
# =====================================================================
def build_ultimate_marisa_trie(llm_soramimi: dict):
    import marisa_trie

    print("\n🚀 [Phase 1] Building 5M+ Word Ultimate MARISA-Trie...", flush=True)
    trie_entries = []
    adj_keys = get_onishi_adjacent_keys()

    # High-frequency English words (82k)
    top_en_words = []
    freq_path = os.path.join(RAW_DIR, "freq_en_82k.txt")
    with open(freq_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            parts = line.strip().split()
            if parts and parts[0].isalpha():
                top_en_words.append(parts[0].lower())
    top_en_set = set(top_en_words[:30000])

    # 1. LLM-distilled Soramimi & Katakana
    for w, readings in llm_soramimi.items():
        for r in readings:
            trie_entries.append(f"R:{r}\t{w}")

    # 2. CMUdict (135k)
    cmu_words = set()
    with open(os.path.join(RAW_DIR, "cmudict.dict"), "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith(";;;"):
                continue
            parts = line.strip().split()
            if len(parts) < 2:
                continue
            word = re.sub(r"\(\d+\)$", "", parts[0]).lower()
            if not word.isalpha() or len(word) < 3:
                continue
            cmu_words.add(word)
            hira = arpabet_to_hiragana(parts[1:])
            if len(hira) >= 2:
                for v in expand_kana_variants(hira):
                    trie_entries.append(f"R:{v}\t{word}")
            for sora in force_soramimi(word):
                trie_entries.append(f"R:{sora}\t{word}")

    # 3. dwyl 370k English words + Onishi rollover swaps + Onishi adjacent typos for top 30k
    with open(os.path.join(RAW_DIR, "words_alpha.txt"), "r", encoding="utf-8") as f:
        for line in f:
            w = line.strip().lower()
            if len(w) < 3 or len(w) > 22 or not w.isalpha():
                continue
            trie_entries.append(f"E:{w}\t{w}")
            if w not in cmu_words:
                for sora in force_soramimi(w):
                    trie_entries.append(f"R:{sora}\t{w}")
            if 4 <= len(w) <= 14:
                for i in range(1, min(len(w) - 1, 6)):
                    if w[i] != w[i + 1]:
                        swapped = w[:i] + w[i + 1] + w[i] + w[i + 2:]
                        trie_entries.append(f"T:{swapped}\t{w}")
            # Onishi physical adjacent typos for top 30k frequent English words
            if w in top_en_set and 5 <= len(w) <= 12:
                for i in range(1, min(len(w) - 1, 5)):
                    for nb in adj_keys.get(w[i], [])[:2]:
                        typo = w[:i] + nb + w[i + 1:]
                        trie_entries.append(f"T:{typo}\t{w}")

    # 4. Mozc 1.28M Japanese Dictionary
    mozc_count = 0
    for mfile in sorted(glob.glob(os.path.join(RAW_DIR, "mozc_dict_*.txt"))):
        with open(mfile, "r", encoding="utf-8") as f:
            for line in f:
                cols = line.strip().split("\t")
                if len(cols) >= 5 and cols[0] and cols[4]:
                    trie_entries.append(f"J:{cols[0]}\t{cols[4]}")
                    mozc_count += 1

    print(f"🔥 Total raw entries: {len(trie_entries):,d} (Mozc: {mozc_count:,d})", flush=True)
    out_marisa = os.path.join(OUT_DIR, "onishi_million.marisa")
    trie = marisa_trie.Trie(trie_entries)
    trie.save(out_marisa)
    mb = os.path.getsize(out_marisa) / (1024 * 1024)
    print(f"✅ [Phase 1] Compiled {len(trie):,d} unique keys into {out_marisa} ({mb:.2f} MB)", flush=True)
    del trie_entries, trie
    gc.collect()
    return top_en_words


# =====================================================================
# Phase 2: Onishi Rollover & Physical Adjacency Statistical Weights
# =====================================================================
def build_onishi_rollover_weights():
    import jaconv

    print("\n⚙️ [Phase 2] Computing Onishi layout rollover & adjacency statistical weights...", flush=True)
    vcv_counts = Counter()
    sokuon_counts = Counter()
    rollover_rescue_pairs = Counter()

    for mfile in sorted(glob.glob(os.path.join(RAW_DIR, "mozc_dict_*.txt")))[:3]:
        with open(mfile, "r", encoding="utf-8") as f:
            for line in f:
                cols = line.strip().split("\t")
                if not cols or len(cols[0]) < 2:
                    continue
                romaji = jaconv.kana2alphabet(cols[0])
                for i in range(len(romaji) - 2):
                    a, b, c = romaji[i], romaji[i + 1], romaji[i + 2]
                    if a in VOWELS and b in CONSONANTS and c in VOWELS:
                        vcv_counts[a + b + c] += 1
                    if i + 3 < len(romaji):
                        d = romaji[i + 3]
                        if a in VOWELS and b in CONSONANTS and b == c and d in VOWELS:
                            sokuon_counts[a + b + c + d] += 1
                    # Simulate C+V -> V+C rollover before another consonant
                    if a in CONSONANTS and b in VOWELS and c in CONSONANTS and a != "n":
                        rollover_rescue_pairs[f"{b}{a}{c}->{a}{b}{c}"] += 1

    adj_weights = {}
    for k1, (x1, y1) in ONISHI_COORDS.items():
        if not k1.isalpha():
            continue
        adj_weights[k1] = {}
        for k2, (x2, y2) in ONISHI_COORDS.items():
            if k1 == k2 or not k2.isalpha():
                continue
            d = math.hypot(x1 - x2, y1 - y2)
            if d <= 1.5:
                adj_weights[k1][k2] = round(math.exp(-d * 1.2), 4)

    out_json = os.path.join(OUT_DIR, "onishi_rollover_weights.json")
    payload = {
        "layout": "onishi_v1",
        "adjacency_weights": adj_weights,
        "top_protected_vcv": dict(vcv_counts.most_common(500)),
        "top_protected_sokuon": dict(sokuon_counts.most_common(300)),
        "top_rollover_rescue": dict(rollover_rescue_pairs.most_common(500)),
    }
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"✅ [Phase 2] Saved Onishi statistical weights -> {out_json}", flush=True)


# =====================================================================
# Phase 3 & 4: Tier 1 (zenz-v3.1-small) Full BF16 SFT
# =====================================================================
def train_tier1_zenz(zenz_limit: int = 250000, epochs: int = 1, batch_size: int = 64):
    import jaconv
    import torch
    from datasets import load_dataset
    from torch.utils.data import Dataset, DataLoader
    from transformers import AutoTokenizer, AutoModelForCausalLM, get_cosine_schedule_with_warmup
    from tqdm.auto import tqdm

    print(f"\n🧠 [Phase 3 & 4] Preparing Tier 1 dataset (target={zenz_limit:,d} zenz-v2.5 + modeless JP/EN)...", flush=True)
    base_replay = []
    try:
        ds = load_dataset("Miwa-Keita/zenz-v2.5-dataset", split="train", streaming=True)
        for row in ds:
            if "text" in row and "\uEE01" in row["text"]:
                base_replay.append(row["text"])
            elif "input" in row and "output" in row:
                inp = jaconv.hira2kata(str(row["input"]))
                out = str(row["output"])
                ctx = str(row.get("left_context", ""))
                base_replay.append(f"\uEE02{ctx}\uEE00{inp}\uEE01{out}" if ctx else f"\uEE00{inp}\uEE01{out}")
            if len(base_replay) >= zenz_limit:
                break
        print(f"✅ Loaded {len(base_replay):,d} samples from Miwa-Keita/zenz-v2.5-dataset", flush=True)
    except Exception as e:
        print(f"⚠️ Fallback to Mozc ({e})", flush=True)
        with open(os.path.join(RAW_DIR, "mozc_dict_00.txt"), "r", encoding="utf-8") as f:
            lines = f.readlines()
        random.shuffle(lines)
        for line in lines[:50000]:
            cols = line.strip().split("\t")
            if len(cols) >= 5 and len(cols[0]) >= 3:
                base_replay.append(f"\uEE00{jaconv.hira2kata(cols[0])}\uEE01{cols[4]}")

    # Save 20,000 replay buffer for Mac midnight sleep learning
    replay_20k = random.sample(base_replay, min(20000, len(base_replay)))
    replay_path = os.path.join(OUT_DIR, "replay_buffer_20k.jsonl")
    with open(replay_path, "w", encoding="utf-8") as rf:
        for p in replay_20k:
            rf.write(json.dumps({"zenz_prompt": p}, ensure_ascii=False) + "\n")
    print(f"💾 Saved 20k replay buffer -> {replay_path}", flush=True)

    # Rich Modeless DEV / CHAT / MAIL synthetic data (including soramimi & spell typos)
    tech_words = [
        ("default", "でふぉると", "デフォルト"), ("default", "でふぁうると", "デフォルト"),
        ("deploy", "でぷろい", "デプロイ"), ("refactoring", "りふぁくたりんぐ", "リファクタリング"),
        ("architecture", "あーきてくちゃ", "アーキテクチャ"), ("interface", "いんたーふぇーす", "インターフェース"),
        ("archive", "あーかいぶ", "アーカイブ"), ("archive", "あーちべ", "アーカイブ"),
        ("function", "ふぁんくしょん", "ファンクション"), ("environment", "えんばいろんめんと", "エンバイロメント"),
        ("initialize", "いにしゃらいず", "イニシャライズ"), ("implementation", "いんぷりめんてーしょん", "インプリメンテーション"),
        ("authentication", "おーせんてぃけーしょん", "オーセンティケーション"), ("repository", "りぽじとり", "リポジトリ"),
        ("configuration", "こんふぃぐ", "コンフィグ"), ("parameter", "ぱらめーたー", "パラメーター"),
        ("database", "でーたべーす", "データベース"), ("directory", "でぃれくとり", "ディレクトリ"),
        ("container", "こんてな", "コンテナ"), ("component", "こんぽーねんと", "コンポーネント"),
        ("asynchronous", "あしんくろなす", "アシンクロナス"), ("middleware", "みどるうぇあ", "ミドルウェア"),
        ("schedule", "すけじゅーる", "スケジュール"), ("cache", "きゃっしゅ", "キャッシュ"),
        ("queue", "きゅー", "キュー"), ("queue", "くえうえ", "キュー"),
        ("endpoint", "えんどぽいんと", "エンドポイント"), ("pipeline", "ぱいぷらいん", "パイプライン"),
        ("latency", "れいてんし", "レイテンシ"), ("benchmark", "べんちまーく", "ベンチマーク"),
    ]
    templates = [
        ("きのう", "{r}をなおした", "{en}を直した", "{kata}を直した"),
        ("あたらしい", "{r}をついかする", "{en}を追加する", "{kata}を追加する"),
        ("本番の", "{r}をかくにんする", "{en}を確認する", "{kata}を確認する"),
        ("この", "{r}のせっていをかえる", "{en}の設定を変える", "{kata}の設定を変える"),
        ("とりあえず", "{r}でためしてみる", "{en}で試してみる", "{kata}で試してみる"),
        ("さっき", "{r}したあぷり", "{en}したアプリ", "{kata}したアプリ"),
        ("つぎに", "{r}をじっそうする", "{en}を実装する", "{kata}を実装する"),
    ]
    dev_chat = []
    for en, hira, kata in tech_words:
        for ctx, k_t, dev_t, chat_t in templates:
            k_in = jaconv.hira2kata(k_t.format(r=hira))
            dev_chat.append(f"\uEE04DEV\uEE02{ctx}\uEE00{k_in}\uEE01{dev_t.format(en=en)}")
            dev_chat.append(f"\uEE04CHAT\uEE02{ctx}\uEE00{k_in}\uEE01{chat_t.format(kata=kata)}")

    repeat = max(30, len(base_replay) // max(1, len(dev_chat) * 4))
    all_prompts = base_replay + (dev_chat * repeat)
    random.shuffle(all_prompts)
    print(f"📚 Tier 1 total training prompts: {len(all_prompts):,d}", flush=True)

    # Trap #1: Always use Miwa-Keita/zenz-v3.1-small for PyTorch SFT!
    model_id = "Miwa-Keita/zenz-v3.1-small"
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_bf16 = torch.cuda.is_available() and (torch.cuda.get_device_capability(0)[0] >= 8)
    amp_dtype = torch.bfloat16 if use_bf16 else torch.float16
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(model_id).to(device)

    class ZenzDataset(Dataset):
        def __init__(self, prompts, tok, max_len=112):
            self.prompts = prompts
            self.tok = tok
            self.max_len = max_len

        def __len__(self):
            return len(self.prompts)

        def __getitem__(self, idx):
            p = self.prompts[idx]
            enc = self.tok(p + self.tok.eos_token, truncation=True, max_length=self.max_len, padding="max_length", return_tensors="pt")
            ids = enc["input_ids"].squeeze(0)
            mask = enc["attention_mask"].squeeze(0)
            labels = ids.clone()
            # Trap #3: String-split on \uEE01 BEFORE tokenizing to avoid UTF-8 prefix byte collision!
            if "\uEE01" in p:
                pref = p.split("\uEE01", 1)[0] + "\uEE01"
                plen = len(self.tok.encode(pref, add_special_tokens=False))
                labels[:plen] = -100
            labels[mask == 0] = -100
            return {"input_ids": ids, "attention_mask": mask, "labels": labels}

    loader = DataLoader(ZenzDataset(all_prompts, tokenizer), batch_size=batch_size, shuffle=True, num_workers=2, pin_memory=True)
    optimizer = torch.optim.AdamW(model.parameters(), lr=5e-5, weight_decay=0.01)
    total_steps = len(loader) * epochs
    scheduler = get_cosine_schedule_with_warmup(optimizer, num_warmup_steps=max(20, total_steps // 20), num_training_steps=total_steps)
    scaler = torch.amp.GradScaler("cuda", enabled=(torch.cuda.is_available() and not use_bf16))

    model.train()
    step = 0
    for ep in range(epochs):
        for batch in tqdm(loader, desc=f"Tier 1 SFT Epoch {ep+1}/{epochs}"):
            optimizer.zero_grad()
            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=torch.cuda.is_available()):
                out = model(
                    input_ids=batch["input_ids"].to(device, non_blocking=True),
                    attention_mask=batch["attention_mask"].to(device, non_blocking=True),
                    labels=batch["labels"].to(device, non_blocking=True),
                )
                loss = out.loss
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()
            step += 1
            if step % 200 == 0 or step == total_steps:
                print(f"   [Tier 1] Step {step}/{total_steps} | Loss: {loss.item():.4f}", flush=True)

    hf_out = os.path.join(WORK_DIR, "zenz_tier1_hf")
    model.save_pretrained(hf_out)
    tokenizer.save_pretrained(hf_out)
    print(f"✅ [Phase 4] Saved fine-tuned Tier 1 HF model -> {hf_out}", flush=True)

    del model, tokenizer, optimizer, scheduler, loader
    gc.collect()
    torch.cuda.empty_cache()
    return hf_out


# =====================================================================
# Phase 5: Tier 2 (Qwen2.5-1.5B-Instruct) LoRA Fine-Tuning & Merge
# =====================================================================
def train_tier2_qwen_lora(tier2_samples: list, epochs: int = 2, batch_size: int = 8):
    import torch
    from peft import LoraConfig, get_peft_model
    from torch.utils.data import Dataset, DataLoader
    from transformers import AutoTokenizer, AutoModelForCausalLM, get_cosine_schedule_with_warmup
    from tqdm.auto import tqdm

    model_id = "Qwen/Qwen2.5-1.5B-Instruct"
    print(f"\n🧠 [Phase 5] Training Tier 2 LoRA ({model_id}) on {len(tier2_samples):,d} samples...", flush=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_bf16 = torch.cuda.is_available() and (torch.cuda.get_device_capability(0)[0] >= 8)
    amp_dtype = torch.bfloat16 if use_bf16 else torch.float16
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    base_model = AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=amp_dtype).to(device)
    base_model.config.use_cache = False
    base_model.gradient_checkpointing_enable()
    lora_cfg = LoraConfig(
        r=32,
        lora_alpha=64,
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )
    model = get_peft_model(base_model, lora_cfg)
    model.enable_input_require_grads()
    model.print_trainable_parameters()

    class Tier2Dataset(Dataset):
        def __init__(self, samples, tok, max_len=192):
            self.samples = samples
            self.tok = tok
            self.max_len = max_len

        def __len__(self):
            return len(self.samples)

        def __getitem__(self, idx):
            s = self.samples[idx]
            prompt_msgs = [
                {"role": "system", "content": s["system"]},
                {"role": "user", "content": s["user"]},
            ]
            full_msgs = prompt_msgs + [{"role": "assistant", "content": s["assistant"]}]
            pref_str = self.tok.apply_chat_template(prompt_msgs, tokenize=False, add_generation_prompt=True)
            full_str = self.tok.apply_chat_template(full_msgs, tokenize=False, add_generation_prompt=False)
            enc = self.tok(full_str, truncation=True, max_length=self.max_len, padding="max_length", return_tensors="pt")
            ids = enc["input_ids"].squeeze(0)
            mask = enc["attention_mask"].squeeze(0)
            labels = ids.clone()
            plen = len(self.tok.encode(pref_str, add_special_tokens=False))
            labels[:min(plen, self.max_len)] = -100
            labels[mask == 0] = -100
            return {"input_ids": ids, "attention_mask": mask, "labels": labels}

    loader = DataLoader(Tier2Dataset(tier2_samples, tokenizer), batch_size=batch_size, shuffle=True, num_workers=2, pin_memory=True)
    optimizer = torch.optim.AdamW(model.parameters(), lr=2e-4, weight_decay=0.01)
    total_steps = len(loader) * epochs
    scheduler = get_cosine_schedule_with_warmup(optimizer, num_warmup_steps=max(10, total_steps // 10), num_training_steps=total_steps)
    scaler = torch.amp.GradScaler("cuda", enabled=(torch.cuda.is_available() and not use_bf16))

    model.train()
    step = 0
    for ep in range(epochs):
        for batch in tqdm(loader, desc=f"Tier 2 LoRA Epoch {ep+1}/{epochs}"):
            optimizer.zero_grad()
            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=torch.cuda.is_available()):
                out = model(
                    input_ids=batch["input_ids"].to(device, non_blocking=True),
                    attention_mask=batch["attention_mask"].to(device, non_blocking=True),
                    labels=batch["labels"].to(device, non_blocking=True),
                )
                loss = out.loss
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()
            step += 1
            if step % 100 == 0 or step == total_steps:
                print(f"   [Tier 2] Step {step}/{total_steps} | Loss: {loss.item():.4f}", flush=True)

    merged = model.merge_and_unload()
    hf_out = os.path.join(WORK_DIR, "qwen25_tier2_merged_hf")
    merged.save_pretrained(hf_out)
    tokenizer.save_pretrained(hf_out)
    print(f"✅ [Phase 5] Merged & saved Tier 2 HF model -> {hf_out}", flush=True)

    del model, base_model, merged, tokenizer, optimizer, scheduler, loader
    gc.collect()
    torch.cuda.empty_cache()
    return hf_out


# =====================================================================
# Phase 6: llama.cpp Build + GGUF Conversion + llama-quantize
# =====================================================================
def convert_and_quantize_all(tier1_hf: str, tier2_hf: str):
    from gguf import GGUFReader

    print("\n⚙️ [Phase 6] Building llama-quantize & exporting production GGUF models...", flush=True)
    if not os.path.exists(LLAMA_CPP_DIR):
        run_cmd(["git", "clone", "--depth", "1", "https://github.com/ggml-org/llama.cpp.git", LLAMA_CPP_DIR])

    quantize_bin = os.path.join(LLAMA_CPP_DIR, "build", "bin", "llama-quantize")
    if not os.path.exists(quantize_bin):
        run_cmd(["cmake", "-B", "build", "-DGGML_CUDA=OFF", "-DLLAMA_BUILD_TESTS=OFF", "-DLLAMA_BUILD_EXAMPLES=OFF"], cwd=LLAMA_CPP_DIR)
        run_cmd(["cmake", "--build", "build", "--target", "llama-quantize", "-j", "2"], cwd=LLAMA_CPP_DIR)

    # 1. Tier 1 (zenz) -> F16 (with Trap #2 pre='default' patch) -> Q8_0 & Q5_K_M
    t1_f16 = os.path.join(WORK_DIR, "zenz-onishi-f16.gguf")
    wrapper = (
        f"import sys; sys.path.insert(0, {LLAMA_CPP_DIR!r}); "
        f"sys.argv = ['convert_hf_to_gguf.py', {tier1_hf!r}, '--outfile', {t1_f16!r}, '--outtype', 'f16']; "
        "import convert_hf_to_gguf as mod; "
        "from conversion.base import TextModel; "
        "TextModel.get_vocab_base_pre = lambda self, tok: 'default'; "
        "mod.main()"
    )
    run_cmd([sys.executable, "-c", wrapper])

    t1_q8 = os.path.join(OUT_DIR, "zenz-onishi-Q8_0.gguf")
    t1_q5 = os.path.join(OUT_DIR, "zenz-onishi-Q5_K_M.gguf")
    run_cmd([quantize_bin, t1_f16, t1_q8, "Q8_0"])
    run_cmd([quantize_bin, t1_f16, t1_q5, "Q5_K_M"])

    for gpath in (t1_q8, t1_q5):
        r = GGUFReader(gpath)
        assert r.data_offset % 32 == 0, f"Alignment error in {gpath}: {r.data_offset}"
        print(f"   ✅ Verified 32-byte alignment: {os.path.basename(gpath)} ({os.path.getsize(gpath)/1e6:.1f} MB)", flush=True)

    # 2. Tier 2 (Qwen2.5-1.5B-ONISHI) -> F16 -> Q4_K_M
    t2_f16 = os.path.join(WORK_DIR, "qwen25-onishi-f16.gguf")
    t2_q4 = os.path.join(OUT_DIR, "qwen2.5-1.5b-onishi-Q4_K_M.gguf")
    run_cmd([
        sys.executable, os.path.join(LLAMA_CPP_DIR, "convert_hf_to_gguf.py"),
        tier2_hf, "--outfile", t2_f16, "--outtype", "f16"
    ])
    run_cmd([quantize_bin, t2_f16, t2_q4, "Q4_K_M"])
    print(f"   ✅ Quantized Tier 2: {os.path.basename(t2_q4)} ({os.path.getsize(t2_q4)/1e6:.1f} MB)", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--zenz-limit", type=int, default=150000)
    parser.add_argument("--soramimi-words", type=int, default=1500)
    parser.add_argument("--tier2-pairs", type=int, default=3600)
    parser.add_argument("--t1-batch", type=int, default=64)
    parser.add_argument("--t1-epochs", type=int, default=1)
    parser.add_argument("--t2-epochs", type=int, default=2)
    args, _ = parser.parse_known_args()

    t_start = time.time()
    ensure_dependencies()
    import torch
    print(f"🔥 GPU: {torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU'}", flush=True)

    download_corpora()

    # Load top English words for Teacher 7B
    top_en = []
    with open(os.path.join(RAW_DIR, "freq_en_82k.txt"), "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            parts = line.strip().split()
            if parts and parts[0].isalpha():
                top_en.append(parts[0].lower())

    llm_soramimi, tier2_samples = run_teacher_7b_distillation(
        top_en, num_soramimi_words=args.soramimi_words, num_tier2_pairs=args.tier2_pairs
    )
    build_ultimate_marisa_trie(llm_soramimi)
    build_onishi_rollover_weights()
    t1_hf = train_tier1_zenz(zenz_limit=args.zenz_limit, epochs=args.t1_epochs, batch_size=args.t1_batch)
    t2_hf = train_tier2_qwen_lora(tier2_samples, epochs=args.t2_epochs)
    convert_and_quantize_all(t1_hf, t2_hf)

    manifest = {
        "completed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed_minutes": round((time.time() - t_start) / 60.0, 2),
        "artifacts": sorted(os.listdir(OUT_DIR)),
    }
    with open(os.path.join(OUT_DIR, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("\n🎉 ALL 7 PHASES COMPLETED!", json.dumps(manifest, indent=2), flush=True)


if __name__ == "__main__":
    main()
