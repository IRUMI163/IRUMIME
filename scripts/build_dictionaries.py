#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI (Step 1)
大西配列物理モデル・複数カタカナ読み/空耳読み・SymSpell英語スペル補正・Code-First辞書生成器
"""

import json
import math
import os
import re
from collections import defaultdict
import eng_to_ipa as ipa
import jaconv

# =====================================================================
# 1. 大西配列 (Onishi Layout) 2次元物理座標 & 指割り当て定義
# =====================================================================
# 左手: 母音 (a, o, e, i, u) と長音(-)、右手: 子音
ONISHI_LAYOUT = {
    # 上段 (row 0)
    'q': (0, 0, 'L4'), 'l': (0, 1, 'L3'), 'u': (0, 2, 'L2'), ',': (0, 3, 'L1'), '.': (0, 4, 'L1'),
    'f': (0, 5, 'R1'), 'w': (0, 6, 'R1'), 'r': (0, 7, 'R2'), 'y': (0, 8, 'R3'), 'p': (0, 9, 'R4'),
    # 中段・ホーム段 (row 1)
    'e': (1, 0, 'L4'), 'i': (1, 1, 'L3'), 'a': (1, 2, 'L2'), 'o': (1, 3, 'L1'), '-': (1, 4, 'L1'),
    'k': (1, 5, 'R1'), 't': (1, 6, 'R1'), 'n': (1, 7, 'R2'), 's': (1, 8, 'R3'), 'h': (1, 9, 'R4'),
    # 下段 (row 2)
    'z': (2, 0, 'L4'), 'x': (2, 1, 'L3'), 'c': (2, 2, 'L2'), 'v': (2, 3, 'L1'), ';': (2, 4, 'L1'),
    'g': (2, 5, 'R1'), 'd': (2, 6, 'R1'), 'm': (2, 7, 'R2'), 'j': (2, 8, 'R3'), 'b': (2, 9, 'R4'),
}

VOWELS = set(['a', 'i', 'u', 'e', 'o'])
CONSONANTS = set('bcdfghjklmnpqrstvwxyz')

def build_onishi_key_matrix():
    """大西配列の隣接キー誤打コストとロールオーバー規則を計算"""
    adjacency = {}
    for k1, (r1, c1, f1) in ONISHI_LAYOUT.items():
        if not k1.isalpha() and k1 != '-':
            continue
        neighbors = {}
        for k2, (r2, c2, f2) in ONISHI_LAYOUT.items():
            if k1 == k2 or (not k2.isalpha() and k2 != '-'):
                continue
            dist = math.hypot(r1 - r2, c1 - c2)
            if dist <= 1.5:
                # 同じ指(縦移動)または隣のキーは誤打確率が高い
                same_hand = (f1[0] == f2[0])
                same_finger = (f1 == f2)
                weight = round(1.0 / (dist + (0.2 if same_finger else 0.5)), 3)
                if same_hand:
                    neighbors[k2] = weight
        adjacency[k1] = dict(sorted(neighbors.items(), key=lambda x: -x[1]))

    # 音節破綻ロールオーバー補正ルール (Tier 0 用)
    rollover_rules = {
        "dt_threshold_ms": 25,
        "protect_valid_vcv": True,  # aki, aka, oka 等 (V1 + C + V2) はペナルティ0で保護
        "rescue_stranded_consonant": True,  # akt -> kat, sih -> shi 等 (孤立子音) のみ逆転
        "valid_clusters": ["sh", "ch", "ts", "ky", "sy", "ty", "ny", "hy", "my", "ry", "gy", "zy", "dy", "by", "py", "xt", "lt", "xw", "lw"]
    }
    return {"adjacency_map": adjacency, "rollover_rules": rollover_rules}


# =====================================================================
# 2. スペル無理やりローマ字読み（空耳読み）＆ 複数カタカナ表記ゆれ生成器
# =====================================================================
def generate_soramimi_readings(word: str) -> set:
    """
    英単語のスペルを日本人が無理やりローマ字読みしたパターン（空耳）を計算
    例: default -> でふぁうると, archive -> あーちべ / あるちべ
    """
    w = word.lower()
    results = set()

    # 代表的な英語綴り→ローマ字空耳変換ルール
    variants = [w]
    replacements = [
        ("au", "au"), ("au", "o"),
        ("ch", "ch"), ("ch", "k"),
        ("th", "s"), ("th", "z"), ("th", "to"), ("th", "su"),
        ("ph", "f"), ("ph", "p"),
        ("sh", "sh"),
        ("tion", "shon"), ("tion", "chion"), ("tion", "tion"),
        ("sion", "shon"), ("sion", "jion"),
        ("ture", "cha"), ("ture", "chure"), ("ture", "ture"),
        ("c", "k"), ("c", "s"),
        ("q", "k"),
        ("x", "kusu"), ("x", "kkusu"),
        ("l", "r"),
        ("v", "b"),
    ]

    # 英語の子音連続（末尾や中間）に母音(u/o/i)を補完して無理やりひらがな化する
    def force_romaji_to_kana(s: str) -> str:
        s = s.replace("l", "r").replace("v", "b").replace("c", "k")
        out = []
        i = 0
        while i < len(s):
            ch = s[i]
            if ch in VOWELS:
                out.append(ch)
                i += 1
            elif ch == 'n':
                # 次が母音・y以外なら「ん(nn)」
                if i + 1 == len(s) or (s[i+1] not in VOWELS and s[i+1] != 'y'):
                    out.append("nn")
                    i += 1
                else:
                    out.append('n')
                    i += 1
            else:
                # 子音の後ろに母音が続く場合
                if i + 1 < len(s) and s[i+1] in VOWELS:
                    out.append(ch)
                    i += 1
                elif i + 1 < len(s) and s[i+1] in ('y', 'h') and i + 2 < len(s) and s[i+2] in VOWELS:
                    out.append(ch + s[i+1])
                    i += 2
                elif i + 1 < len(s) and s[i+1] == ch:
                    # 促音 (pp, tt, kk, ss)
                    out.append(ch)
                    i += 1
                else:
                    # 孤立子音に母音を強制挿入 (t/d -> to/do, その他 -> u)
                    if ch in ('t', 'd'):
                        out.append(ch + 'o')
                    elif ch in ('k', 'g', 's', 'z', 'f', 'p', 'b', 'm', 'r'):
                        out.append(ch + 'u')
                    else:
                        out.append(ch)
                    i += 1
        romaji_str = "".join(out)
        kana = jaconv.alphabet2kana(romaji_str)
        # 変換しきれなかったアルファベットが残っていたら除去
        kana = re.sub(r'[a-zA-Z]', '', kana)
        return kana

    kana_direct = force_romaji_to_kana(w)
    if len(kana_direct) >= 2:
        results.add(kana_direct)

    # 先頭 ar / er / ir / or / ur を長音「あー」「えー」と読む空耳 (archive -> あーちべ)
    for v in VOWELS:
        if w.startswith(v + 'r') and len(w) > 3:
            alt = v + '-' + w[2:]
            k_alt = force_romaji_to_kana(alt)
            if len(k_alt) >= 2:
                results.add(k_alt)

    return results


def expand_katakana_variations(base_hira: str) -> set:
    """
    1つの基本ひらがな読みから、表記ゆれ（長音有無・母音化・促音脱落・フェ/ヘ等）を増殖
    """
    variations = {base_hira}

    # 1. 末尾の長音「ー」の削除 (あーきてくちゃー -> あーきてくちゃ)
    for v in list(variations):
        if v.endswith("ー") and len(v) > 2:
            variations.add(v[:-1])

    # 2. 中間の長音「ー」の削除 & 母音化 (いんたーふぇーす -> いんたふぇーす, いんたーふぇいす)
    for v in list(variations):
        if "ー" in v:
            variations.add(v.replace("ー", "", 1))
            variations.add(v.replace("ふぇー", "ふぇい").replace("えー", "えい").replace("けー", "けい").replace("れー", "れい"))

    # 3. 小文字・外れ音のゆれ (ふぇ->へ, てぃ->ち, でぃ->じ, ヴ->ぶ, っ脱落)
    phonetic_swaps = [
        ("ふぇ", "へ"), ("てぃ", "ち"), ("でぃ", "じ"), ("でぃ", "で"),
        ("うぃ", "い"), ("うぉ", "お"), ("ヴぁ", "ば"), ("ヴぃ", "び"),
        ("ヴ", "ぶ"), ("くぉ", "こ"), ("っ", "")
    ]
    for src, dst in phonetic_swaps:
        for v in list(variations):
            if src in v:
                variations.add(v.replace(src, dst))

    return {x for x in variations if len(x) >= 2}


# =====================================================================
# 3. 英語スペルミス (大西配列タイポ + 脳内スペルミス) & SymSpell 辞書生成
# =====================================================================
def generate_english_typos(word: str) -> set:
    """大西配列のロールオーバー逆転・母音入れ替わり・L/R混同などの英語スペルミスを生成"""
    w = word.lower()
    typos = set()
    if len(w) < 4:
        return typos

    # 1. 隣接する2文字の順序逆転 (大西配列の左右交互ロールオーバー: default -> defualt, function -> fucntion)
    for i in range(1, len(w) - 1):
        if w[i] != w[i+1]:
            typos.add(w[:i] + w[i+1] + w[i] + w[i+2:])

    # 2. 日本人特有のスペルミス (l <-> r, e <-> a, ie <-> ei, 子音1文字抜け)
    if 'l' in w:
        typos.add(w.replace('l', 'r', 1))
    if 'r' in w:
        typos.add(w.replace('r', 'l', 1))
    for i in range(1, len(w) - 1):
        # 1文字抜け (environment -> enviroment, architecture -> archtecture)
        typos.add(w[:i] + w[i+1:])

    typos.discard(w)
    return typos


def build_symspell_index(words_with_freq: dict, max_edit_distance: int = 1) -> dict:
    """
    Tier 0 で 0.05ms でスペルミスを補正するための SymSpell (削除ハッシュインデックス) を計算
    """
    delete_index = defaultdict(list)
    for word in words_with_freq:
        w = word.lower()
        if len(w) < 4:
            continue
        # 距離1の削除パターンをすべて事前計算
        for i in range(len(w)):
            deleted = w[:i] + w[i+1:]
            if word not in delete_index[deleted]:
                delete_index[deleted].append(word)
    return dict(delete_index)


# =====================================================================
# 4. コア語彙マスターデータ（初期シード + 自動増殖テスト）
# =====================================================================
CORE_TECH_AND_DAILY_WORDS = {
    # 単語: [基本の日本語読みリスト]
    "default": ["でふぉると", "でふぉ"],
    "deploy": ["でぷろい"],
    "refactoring": ["りふぁくたりんぐ", "りふぁくた"],
    "architecture": ["あーきてくちゃー", "あーきてくちゃ"],
    "interface": ["いんたーふぇーす", "いんたーふぇいす"],
    "archive": ["あーかいぶ"],
    "asynchronous": ["あしんくろなす", "えいしんくろなす", "非同期"],
    "function": ["ふぁんくしょん"],
    "environment": ["えんばいろんめんと", "えんばいろめんと"],
    "initialize": ["いにしゃらいず"],
    "implementation": ["いんぷりめんてーしょん", "いんぷり"],
    "authentication": ["おーせんてぃけーしょん", "おーす"],
    "repository": ["りぽじとり", "れぽじとり"],
    "configuration": ["こんふぃぎゅれーしょん", "こんふぃぐ"],
    "parameter": ["ぱらめーたー", "ぱらめーた", "ぱらむ"],
    "database": ["でーたべーす"],
    "directory": ["でぃれくとり", "だいれくとり"],
    "width": ["うぃずす", "うぃどす"],
    "height": ["はいと", "へいぐと"],
    "separate": ["せぱれーと"],
    "receive": ["りしーぶ", "れしーぶ"],
    "schedule": ["すけじゅーる"],
    " cache ": ["きゃっしゅ"],
    "commit": ["こみっと"],
    "branch": ["ぶらんち"],
    "merge": ["まーじ"],
    "request": ["りくえすと"],
    "response": ["れすぽんす"],
}

# VS Code等で日本語ローマ字と衝突しやすい Code-First 保護英単語 (Tier 0用)
CODE_FIRST_PROTECTED_WORDS = [
    "name", "data", "make", "node", "code", "home", "time", "use", "user",
    "init", "info", "item", "mode", "type", "date", "file", "line", "list",
    "load", "main", "map", "masa", "memo", "meta", "mime", "mini", "mock",
    "move", "next", "none", "note", "null", "open", "page", "path", "pipe",
    "port", "post", "push", "rate", "read", "repo", "rest", "role", "root",
    "rule", "same", "save", "seed", "self", "send", "site", "size", "sort",
    "spec", "stat", "step", "stop", "sync", "take", "task", "team", "temp",
    "term", "test", "text", "then", "this", "todo", "tool", "tree", "true",
    "unit", "util", "uuid", "view", "void", "wait", "warn", "work", "yaml", "zero"
]


def main():
    os.makedirs("data/dicts", exist_ok=True)
    print("🚀 [1/4] 大西配列の物理座標＆音節破綻ロールオーバー重みテーブルを計算中...")
    onishi_model = build_onishi_key_matrix()
    with open("data/dicts/onishi_physical_model.json", "w", encoding="utf-8") as f:
        json.dump(onishi_model, f, ensure_ascii=False, indent=2)

    print("🚀 [2/4] 英単語 ⇔ 複数カタカナ読み・空耳ローマ字読み・英語スペルミスを計算中...")
    en_to_readings = {}
    reading_to_en = defaultdict(list)
    typo_to_en = defaultdict(list)
    word_freq = {}

    for idx, (raw_word, base_readings) in enumerate(CORE_TECH_AND_DAILY_WORDS.items()):
        word = raw_word.strip()
        word_freq[word] = 10000 - idx * 10
        all_readings = set()

        # ① 基本読みから表記ゆれを増殖
        for br in base_readings:
            all_readings.update(expand_katakana_variations(br))

        # ② スペル無理やりローマ字読み（空耳）を計算して追加
        soramimi = generate_soramimi_readings(word)
        all_readings.update(soramimi)

        # ③ 英語のスペルミス（大西配列ロールオーバー＆うろ覚え）を生成
        en_typos = generate_english_typos(word)
        for t in en_typos:
            if word not in typo_to_en[t]:
                typo_to_en[t].append(word)

        en_to_readings[word] = sorted(list(all_readings))
        for r in all_readings:
            if word not in reading_to_en[r]:
                reading_to_en[r].append(word)

    print("🚀 [3/4] Tier 0 用 SymSpell 英語スペル補正インデックス＆Code-First保護辞書を計算中...")
    # Code-First単語もSymSpell辞書に含める
    for w in CODE_FIRST_PROTECTED_WORDS:
        if w not in word_freq:
            word_freq[w] = 5000

    symspell_index = build_symspell_index(word_freq)

    with open("data/dicts/en_multi_readings.json", "w", encoding="utf-8") as f:
        json.dump({
            "en_to_readings": en_to_readings,
            "reading_to_en": dict(reading_to_en),
            "en_typo_to_correct": dict(typo_to_en)
        }, f, ensure_ascii=False, indent=2)

    with open("data/dicts/tier0_code_first_and_symspell.json", "w", encoding="utf-8") as f:
        json.dump({
            "code_first_protected_ascii": sorted(list(set(CODE_FIRST_PROTECTED_WORDS + list(word_freq.keys())))),
            "symspell_delete_index": symspell_index
        }, f, ensure_ascii=False, indent=2)

    print("\n✅ 計算完了！生成されたデータのサンプルを確認します：")
    for sample_w in ["default", "archive", "interface", "architecture"]:
        print(f"  ・{sample_w:12s} の日本語読み一覧: {en_to_readings[sample_w]}")
        sample_typos = list(generate_english_typos(sample_w))[:5]
        print(f"    └ 英語スペルミス補正対象例 : {sample_typos} -> {sample_w}")

if __name__ == "__main__":
    main()
