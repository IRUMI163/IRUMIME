#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI (Step 2)
1. 空耳ローマ字変換の修正 (ch -> ち/ちゃ/ちゅ/ちょ 保護)
2. ローカルGitリポジトリ/コードからの自作識別子(変数名・関数名)マイニング
3. IPA発音辞書を活用した英単語⇔複数読みの大規模展開
4. zenz-v3.2-small 純正フォーマット (\uEE00...\uEE01) での日英モードレス学習データ生成
"""

import json
import os
import random
import re
from collections import defaultdict
from pathlib import Path
import eng_to_ipa as ipa
import jaconv

VOWELS = set(['a', 'i', 'u', 'e', 'o'])

# =====================================================================
# 1. 修正版：スペル無理やりローマ字読み（空耳）生成器
# =====================================================================
def generate_soramimi_readings_v2(word: str) -> set:
    """
    ch/sh/th/ph などの2文字子音クラスタを壊さずに日本人の空耳ローマ字読みを計算
    archive -> あーちべ / あるちべ, default -> でふぁうると, height -> へいぐと
    """
    w = word.lower().strip()
    results = set()

    def force_romaji_to_kana(s: str) -> str:
        # 2文字クラスタを先にプレースホルダまたはローマ字表現で保護
        s = s.replace("ch", "CH").replace("sh", "SH").replace("th", "s").replace("ph", "f")
        s = s.replace("tion", "shon").replace("sion", "shon").replace("ture", "cha")
        s = s.replace("l", "r").replace("v", "b").replace("c", "k").replace("q", "k").replace("x", "kusu")
        s = s.replace("CH", "ch").replace("SH", "sh")

        out = []
        i = 0
        while i < len(s):
            ch = s[i]
            if ch in VOWELS or ch == '-':
                out.append(ch)
                i += 1
            elif ch == 'n':
                if i + 1 == len(s) or (s[i+1] not in VOWELS and s[i+1] != 'y'):
                    out.append("nn")
                    i += 1
                else:
                    out.append('n')
                    i += 1
            elif s[i:i+2] in ("ch", "sh", "ts"):
                cluster = s[i:i+2]
                if i + 2 < len(s) and s[i+2] in VOWELS:
                    out.append(cluster)
                    i += 2
                else:
                    # 末尾や子音前の ch/sh は chi / shi に補完
                    out.append(cluster + 'i')
                    i += 2
            else:
                if i + 1 < len(s) and s[i+1] in VOWELS:
                    out.append(ch)
                    i += 1
                elif i + 1 < len(s) and s[i+1] in ('y', 'h') and i + 2 < len(s) and s[i+2] in VOWELS:
                    out.append(ch + s[i+1])
                    i += 2
                elif i + 1 < len(s) and s[i+1] == ch:
                    out.append(ch)
                    i += 1
                else:
                    if ch in ('t', 'd'):
                        out.append(ch + 'o')
                    elif ch in ('k', 'g', 's', 'z', 'f', 'p', 'b', 'm', 'r', 'j', 'w'):
                        out.append(ch + 'u')
                    else:
                        out.append(ch)
                    i += 1

        kana = jaconv.alphabet2kana("".join(out))
        kana = re.sub(r'[a-zA-Z]', '', kana)
        return kana

    k_base = force_romaji_to_kana(w)
    if len(k_base) >= 2:
        results.add(k_base)

    # 先頭 ar / er / ir / or / ur を長音「あー」「えー」と読むパターン (archive -> あーちべ)
    for v in VOWELS:
        if w.startswith(v + 'r') and len(w) > 3:
            alt = v + 'ー' + w[2:]
            k_alt = force_romaji_to_kana(alt)
            if len(k_alt) >= 2:
                results.add(k_alt)

    # 末尾のサイレント e を読まないパターンとローマ字読みするパターンの両方
    if w.endswith("e") and len(w) > 4 and w[-2] not in VOWELS:
        k_no_e = force_romaji_to_kana(w[:-1])
        if len(k_no_e) >= 2:
            results.add(k_no_e)

    return results


# =====================================================================
# 2. IPA (発音記号) から日本語ひらがな読みへの自動変換エンジン
# =====================================================================
IPA_TO_KANA_MAP = [
    ("tʃ", "ち"), ("dʒ", "じ"), ("ʃ", "し"), ("ʒ", "じ"),
    ("θ", "す"), ("ð", "ず"), ("ŋ", "んぐ"),
    ("ər", "あー"), ("ɜr", "あー"), ("ɑr", "あー"), ("ɔr", "おー"),
    ("eɪ", "えい"), ("aɪ", "あい"), ("ɔɪ", "おい"), ("aʊ", "あう"), ("oʊ", "おう"),
    ("æ", "あ"), ("ɑ", "あ"), ("ʌ", "あ"), ("ə", "あ"),
    ("ɛ", "え"), ("ɪ", "い"), ("i", "いー"), ("ɔ", "お"), ("ʊ", "う"), ("u", "うー"),
]

def ipa_to_hiragana(word: str) -> set:
    """eng_to_ipa の発音記号からカタカナ/ひらがな読みを推論する"""
    phonetic = ipa.convert(word.lower())
    if "*" in phonetic:
        return set()
    phonetic = phonetic.replace("ˈ", "").replace("ˌ", "")
    # 簡易音節マッピング + 空耳補完
    s = phonetic
    for src, dst in IPA_TO_KANA_MAP:
        s = s.replace(src, dst)
    # 残った子音をローマ字変換に流す
    s = s.replace("l", "r").replace("v", "b")
    kana = jaconv.alphabet2kana(s)
    kana = re.sub(r'[^ぁ-んー]', '', kana)
    return {kana} if len(kana) >= 2 else set()


# =====================================================================
# 3. ローカルコードベースからの自作変数名・関数名マイニング (夜間タスク15)
# =====================================================================
def scan_local_git_identifiers(scan_dirs=None, max_files=500) -> set:
    """
    Mac内のソースコード(.py, .swift, .ts, .js, .rs, .go, .cpp)を走査し、
    ユーザーが使用している識別子(変数名/関数名)を抽出してCode-First辞書に登録する
    """
    if scan_dirs is None:
        home = Path.home()
        candidates = [home / "IRUMI_Lab", home / "Projects", home / "Desktop", home / "Documents", home / "dev", home / "work"]
        scan_dirs = [d for d in candidates if d.exists()]

    exts = {".py", ".swift", ".ts", ".tsx", ".js", ".rs", ".go", ".cpp", ".h", ".c"}
    ident_pattern = re.compile(r'\b(?:def|func|function|let|const|var|class|struct)\s+([a-zA-Z_][a-zA-Z0-9_]{2,30})\b')
    found_identifiers = set()
    files_scanned = 0

    for base_dir in scan_dirs:
        for root, dirs, files in os.walk(base_dir):
            # node_modules や .git, .venv はスキップ
            dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('node_modules', 'build', 'dist', 'venv', 'target')]
            for file in files:
                if Path(file).suffix in exts:
                    fpath = Path(root) / file
                    try:
                        text = fpath.read_text(encoding='utf-8', errors='ignore')
                        for match in ident_pattern.findall(text):
                            if not match.startswith('_'):
                                found_identifiers.add(match)
                        files_scanned += 1
                        if files_scanned >= max_files:
                            return found_identifiers
                    except Exception:
                        pass
    return found_identifiers


# =====================================================================
# 4. zenz-v3.2-small 用 日英モードレス合成教師データの生成 (JSONL出力)
# =====================================================================
# zenz-v3 の特殊制御トークン仕様:
#   \uEE00 : 入力かな開始
#   \uEE01 : 出力テキスト開始
#   \uEE02 : カーソル直前の左文脈 (context_before)
#   \uEE04 : アプリ・トピックタグ (DEV / CHAT / MAIL)
ZENZ_templates = [
    # (文脈, かなテンプレート, DEV時の出力テンプレート, CHAT時の出力テンプレート)
    ("きのう", "{reading}したあぷり", "{en}したアプリ", "{kata}したアプリ"),
    ("とりあえず", "{reading}のせっていをかえる", "{en}の設定を変える", "{kata}の設定を変える"),
    ("本番環境の", "{reading}をなおす", "{en}を直す", "{kata}を直す"),
    ("この", "{reading}をかくにんしてください", "{en}を確認してください", "{kata}を確認してください"),
    ("あたらしい", "{reading}をついかした", "{en}を追加した", "{kata}を追加した"),
    ("急ぎで", "{reading}のしゅうせいをする", "{en}の修正をする", "{kata}の修正をする"),
]

# Shiftひらがなピン留め＆漢字開きテンプレート
HIRAGANA_PIN_PAIRS = [
    ("きのういったKoto", "昨日言ったこと"),
    ("きのういったKOto", "昨日言ったこと"),  # ロールオーバー2文字Shift許容
    ("これOmoshiroiね", "これおもしろいね"),
    ("うまくDekiruかな", "うまくできるかな"),
    ("そのTokiはよろしく", "そのときはよろしく"),
    ("たいおうArigatouございます", "対応ありがとうございます"),
]

def main():
    from build_dictionaries import CORE_TECH_AND_DAILY_WORDS, expand_katakana_variations, generate_english_typos

    print("🔍 [1/4] 修正版空耳ジェネレーターの検証 (archive -> あーちべ チェック)...")
    for test_w in ["archive", "default", "architecture", "height", "asynchronous"]:
        print(f"  ・{test_w:13s} -> {sorted(list(generate_soramimi_readings_v2(test_w)))}")

    print("\n🔍 [2/4] ローカルMac内のコードベースから自作識別子(関数・変数名)をスキャン中...")
    local_idents = scan_local_git_identifiers(max_files=300)
    print(f"  -> {len(local_idents)} 個のローカル識別子を抽出しました (例: {list(local_idents)[:8]})")

    print("\n🚀 [3/4] 語彙辞書の更新 & zenz-v3.2-small 学習用データセット (JSONL) を合成中...")
    os.makedirs("data/train", exist_ok=True)
    train_samples = []

    for raw_word, base_readings in CORE_TECH_AND_DAILY_WORDS.items():
        en_word = raw_word.strip()
        kata_word = jaconv.hira2kata(base_readings[0])

        all_readings = set()
        for br in base_readings:
            all_readings.update(expand_katakana_variations(br))
        all_readings.update(generate_soramimi_readings_v2(en_word))

        for reading in all_readings:
            reading_kata = jaconv.hira2kata(reading)  # zenzは入力かなをカタカナ表現で受ける仕様にも対応
            for ctx, kana_tmpl, dev_out_tmpl, chat_out_tmpl in ZENZ_templates:
                kana_input = kana_tmpl.format(reading=reading)
                dev_output = dev_out_tmpl.format(en=en_word)
                chat_output = chat_out_tmpl.format(kata=kata_word)

                # ① 開発アプリタグ (\uEE04DEV) -> 英語スペル出力
                train_samples.append({
                    "app_tag": "DEV",
                    "left_context": ctx,
                    "input_kana": kana_input,
                    "output_text": dev_output,
                    "zenz_prompt": f"\uEE04DEV\uEE02{ctx}\uEE00{jaconv.hira2kata(kana_input)}\uEE01{dev_output}"
                })

                # ② チャットアプリタグ (\uEE04CHAT) -> カタカナ出力
                train_samples.append({
                    "app_tag": "CHAT",
                    "left_context": ctx,
                    "input_kana": kana_input,
                    "output_text": chat_output,
                    "zenz_prompt": f"\uEE04CHAT\uEE02{ctx}\uEE00{jaconv.hira2kata(kana_input)}\uEE01{chat_output}"
                })

    # Shiftひらがなピン留めサンプルの追加
    for raw_pin, pinned_out in HIRAGANA_PIN_PAIRS:
        train_samples.append({
            "app_tag": "GENERAL",
            "left_context": "",
            "input_kana": raw_pin,
            "output_text": pinned_out,
            "zenz_prompt": f"\uEE00{raw_pin}\uEE01{pinned_out}"
        })

    random.shuffle(train_samples)
    train_path = "data/train/zenz_onishi_train.jsonl"
    with open(train_path, "w", encoding="utf-8") as f:
        for item in train_samples:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    print(f"✅ [4/4] 合成完了！ 合計 {len(train_samples)} 件の学習サンプルを `{train_path}` に出力しました。")
    print("\n📝 生成された zenz-v3.2 学習プロンプトのサンプル (先頭3件):")
    for s in train_samples[:3]:
        print(f"  [{s['app_tag']}] 入力: {s['input_kana']} ➔ 正解: {s['output_text']}")

if __name__ == "__main__":
    main()
