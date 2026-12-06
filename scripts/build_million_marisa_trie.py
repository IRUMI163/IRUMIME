#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI (Step 11)
数百万語スケール「読み・空耳・タイポ・Mozc日本語辞書」ビルド & C++ MARISA-Trie コンパイラ
- dwyl/english-words (37万語)
- CMUdict (13.5万語の発音辞書 -> ARPAbet かな + 表記ゆれ展開)
- Mozc オープンソース辞書 (約150万語)
- ローカルコード識別子 (IRUMI_Lab 等)
これらから 300万〜500万エントリを生成し、data/dicts/onishi_million.marisa に超圧縮コンパイルする。
"""

import argparse
import glob
import os
import re
import time
import urllib.request
import jaconv
import marisa_trie

RAW_DIR = "data/raw/million_corpora"
OUT_MARISA = "data/dicts/onishi_million.marisa"

VOWELS = set("aiueo")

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


def download_file(url: str, dst: str):
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    print(f"⬇️ ダウンロード中: {url} -> {dst}")
    req = urllib.request.Request(url, headers={"User-Agent": "ONISHI-AI-Builder/3.1"})
    with urllib.request.urlopen(req, timeout=30) as resp, open(dst, "wb") as out:
        out.write(resp.read())


def download_all_corpora():
    os.makedirs(RAW_DIR, exist_ok=True)
    download_file(
        "https://raw.githubusercontent.com/dwyl/english-words/master/words_alpha.txt",
        os.path.join(RAW_DIR, "words_alpha.txt"),
    )
    download_file(
        "https://raw.githubusercontent.com/cmusphinx/cmudict/master/cmudict.dict",
        os.path.join(RAW_DIR, "cmudict.dict"),
    )
    for i in range(10):
        download_file(
            f"https://raw.githubusercontent.com/google/mozc/master/src/data/dictionary_oss/dictionary{i:02d}.txt",
            os.path.join(RAW_DIR, f"mozc_dict_{i:02d}.txt"),
        )


def arpabet_to_hiragana(phones: list) -> str:
    cleaned = [STRESS_RE.sub("", p) for p in phones]
    out = []
    i = 0
    n = len(cleaned)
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
    for src, dst in (("ふぇ", "へ"), ("てぃ", "ち"), ("でぃ", "じ"), ("うぃ", "い"), ("えい", "えー"), ("おう", "おー")):
        if src in hira:
            variants.add(hira.replace(src, dst))
    return [v for v in variants if len(v) >= 2]


def force_soramimi(w: str) -> list:
    s = w.lower()
    s = s.replace("ch", "CH").replace("sh", "SH").replace("th", "s").replace("ph", "f")
    s = s.replace("tion", "shon").replace("sion", "shon").replace("ture", "cha")
    s = s.replace("l", "r").replace("v", "b").replace("c", "k").replace("q", "k").replace("x", "kusu")
    s = s.replace("CH", "ch").replace("SH", "sh")
    out = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch in VOWELS or ch == "-":
            out.append(ch)
            i += 1
        elif ch == "n":
            if i + 1 == n or (s[i + 1] not in VOWELS and s[i + 1] != "y"):
                out.append("nn")
            else:
                out.append("n")
            i += 1
        elif s[i:i + 2] in ("ch", "sh", "ts"):
            cl = s[i:i + 2]
            if i + 2 < n and s[i + 2] in VOWELS:
                out.append(cl)
            else:
                out.append(cl + "i")
            i += 2
        else:
            if i + 1 < n and (s[i + 1] in VOWELS or s[i + 1] == ch):
                out.append(ch)
            else:
                out.append(ch + ("o" if ch in ("t", "d") else "u"))
            i += 1
    kana = NON_KANA_RE.sub("", jaconv.alphabet2kana("".join(out)))
    res = [kana] if len(kana) >= 2 else []
    vowel_to_hira = {"a": "あ", "i": "い", "u": "う", "e": "え", "o": "お"}
    for v, vh in vowel_to_hira.items():
        if w.startswith(v + "r") and len(w) > 3 and len(kana) >= 2:
            k2 = NON_KANA_RE.sub("", vh + "ー" + kana[2:])
            if len(k2) >= 2 and k2 not in res:
                res.append(k2)
    return res


def build_million_trie(out_path: str = OUT_MARISA, skip_download: bool = False):
    t0 = time.perf_counter()
    if not skip_download:
        download_all_corpora()

    trie_entries = []

    # 1. CMUdict (13.5万語) 発音展開 + 表記ゆれ + 空耳
    cmu_path = os.path.join(RAW_DIR, "cmudict.dict")
    cmu_words = set()
    print("⚙️ [1/3] CMUdict 13.5万語の発音かな・表記ゆれ・空耳を展開中...")
    with open(cmu_path, "r", encoding="utf-8", errors="ignore") as f:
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

    # 2. dwyl/english-words (37万語) 前方一致 + 空耳 + 大西ロールオーバー逆転タイポ
    words_path = os.path.join(RAW_DIR, "words_alpha.txt")
    print("⚙️ [2/3] dwyl/english-words 37万語の英語・空耳・ロールオーバータイポを展開中...")
    with open(words_path, "r", encoding="utf-8") as f:
        for line in f:
            w = line.strip().lower()
            if len(w) < 3 or len(w) > 22 or not w.isalpha():
                continue
            trie_entries.append(f"E:{w}\t{w}")
            if w not in cmu_words:
                for sora in force_soramimi(w):
                    trie_entries.append(f"R:{sora}\t{w}")
            # 大西配列ロールオーバー逆転 (隣接2文字スワップ)
            if 4 <= len(w) <= 14:
                for i in range(1, min(len(w) - 1, 6)):
                    if w[i] != w[i + 1]:
                        swapped = w[:i] + w[i + 1] + w[i] + w[i + 2:]
                        trie_entries.append(f"T:{swapped}\t{w}")

    # 3. Mozc 辞書 (約150万語) — 最小コスト(頻度順)で重複除去して格納
    print("⚙️ [3/3] Mozc オープンソース辞書 (約150万語・頻度コスト順) を統合中...")
    mozc_min_cost = {}
    for mfile in sorted(glob.glob(os.path.join(RAW_DIR, "mozc_dict_*.txt"))):
        with open(mfile, "r", encoding="utf-8") as f:
            for line in f:
                cols = line.strip().split("\t")
                if len(cols) >= 5 and cols[0] and cols[4]:
                    reading, surface = cols[0], cols[4]
                    try:
                        cost = max(0, min(99999, int(cols[3])))
                    except ValueError:
                        cost = 9999
                    pair = (reading, surface)
                    if pair not in mozc_min_cost or cost < mozc_min_cost[pair]:
                        mozc_min_cost[pair] = cost
    # 3b. 異体字・旧字体・人名/環境依存文字テーブル (𠮷, 髙, 﨑, 栁, 渡邊/渡邉, 齋藤/齊藤 等)
    variant_kanji_entries = [
        # 異体字固有の読み (低コストで最上位に出す)
        ("つちよし", 1000, "𠮷"),
        ("つちきち", 1200, "𠮷"),
        ("はしごだか", 1000, "髙"),
        ("はしごたか", 1000, "髙"),
        ("たつさき", 1000, "﨑"),
        ("たつざき", 1000, "﨑"),
        ("きへんやなぎ", 1000, "栁"),
        # 通常読み・人名/固有名詞での候補統合 (一般表記の直後に出るコスト)
        ("よし", 6200, "𠮷"),
        ("よしだ", 6200, "𠮷田"),
        ("よしのや", 5500, "𠮷野家"),
        ("たか", 6200, "髙"),
        ("たかい", 6200, "髙い"),
        ("たかはし", 6000, "髙橋"),
        ("たかだ", 6200, "髙田"),
        ("たかぎ", 6200, "髙木"),
        ("さき", 6200, "﨑"),
        ("ざき", 6200, "﨑"),
        ("やまざき", 6000, "山﨑"),
        ("みやざき", 6000, "宮﨑"),
        ("かわさき", 6000, "川﨑"),
        ("まつざき", 6200, "松﨑"),
        ("おざき", 6200, "尾﨑"),
        ("やなぎ", 6200, "栁"),
        ("やなぎさわ", 6200, "栁澤"),
        ("わたなべ", 5800, "渡邊"),
        ("わたなべ", 5900, "渡邉"),
        ("さいとう", 5800, "齋藤"),
        ("さいとう", 5900, "齊藤"),
        ("はま", 6200, "濵"),
        ("はま", 6300, "濱"),
        ("よこはま", 6200, "横濱"),
        ("さわ", 6200, "澤"),
        ("さわだ", 6200, "澤田"),
        ("おざわ", 6200, "小澤"),
        ("ひろ", 6200, "廣"),
        ("ひろせ", 6200, "廣瀬"),
        ("さくら", 6200, "櫻"),
        ("さくらだ", 6200, "櫻田"),
        ("くに", 6200, "國"),
        ("とく", 6200, "德"),
        ("とくがわ", 6200, "德川"),
        ("とみ", 6200, "冨"),
        ("とみた", 6200, "冨田"),
        ("つる", 6200, "鶴"),
        ("くろ", 6200, "黑"),
        ("うめ", 6200, "梅"),
        ("せ", 6200, "瀨"),
        ("おく", 6200, "奧"),
        ("しん", 6200, "眞"),
        ("まこと", 6200, "眞"),
        ("めぐみ", 6200, "惠"),
        ("さかえ", 6200, "榮"),
        ("りゅう", 6200, "龍"),
        ("たき", 6200, "瀧"),
        ("しま", 6200, "嶋"),
        ("つか", 6200, "塚"),
        ("はる", 6200, "晴"),
        ("かみ", 6200, "神"),
        ("ふく", 6200, "福"),
        ("よし", 6400, "祥"),
        ("まき", 6200, "槇"),
        ("はるか", 6200, "遙"),
        ("りん", 6200, "凜"),
        ("おうがい", 6200, "鷗外"),
        # 現代の固有名詞・アーティスト・AI/開発ブランド (システム辞書標準搭載)
        ("でこにいな", 2500, "DECO*27"),
        ("でこにーな", 2500, "DECO*27"),
        ("でこ27", 2500, "DECO*27"),
        ("あんちぐらびてぃ", 2500, "Antigravity"),
        ("あんちぐらびてぃー", 2500, "Antigravity"),
        ("あんちぐらびち", 2500, "Antigravity"),
        ("あんてぃぐらびてぃ", 2500, "Antigravity"),
        ("いるまいむ", 2500, "IRUMIME"),
        ("はつねみく", 2500, "初音ミク"),
        ("かさねてと", 2500, "重音テト"),
        ("ぼかろ", 2800, "ボカロ"),
        ("よあそび", 2800, "YOASOBI"),
        ("よねづけんし", 2500, "米津玄師"),
        ("あど", 2800, "Ado"),
        ("ばうんでぃ", 2500, "Vaundy"),
        ("ばうんでぃー", 2500, "Vaundy"),
        ("みせすぐりーんあっぷる", 2500, "Mrs. GREEN APPLE"),
        ("きんぐぬー", 2500, "King Gnu"),
        ("ひげだん", 2800, "Official髭男dism"),
        ("ふじいかぜ", 2500, "藤井風"),
        ("ずっとまよなかでいいのに", 2500, "ずっと真夜中でいいのに。"),
        ("ずとまよ", 2500, "ずとまよ"),
        ("よるしか", 2500, "ヨルシカ"),
        ("あいみょん", 2500, "あいみょん"),
        ("くりーぴーなっつ", 2500, "Creepy Nuts"),
        ("ほしのげん", 2500, "星野源"),
        ("しいなりんご", 2500, "椎名林檎"),
        ("ほろらいぶ", 2500, "ホロライブ"),
        ("にじさんじ", 2500, "にじさんじ"),
        ("ちゃっとじーぴーてぃー", 2500, "ChatGPT"),
        ("くろーど", 2800, "Claude"),
        ("じぇみに", 2800, "Gemini"),
        ("おーぷんえーあい", 2500, "OpenAI"),
        ("あんそろぴっく", 2500, "Anthropic"),
        ("ねくすとじぇいえす", 2500, "Next.js"),
        ("ばーせる", 2500, "Vercel"),
        ("くらうどふれあ", 2500, "Cloudflare"),
        ("すーぱべーす", 2500, "Supabase"),
        ("たいぷすくりぷと", 2500, "TypeScript"),
        ("じゃばすくりぷと", 2500, "JavaScript"),
        ("ぱいそん", 2800, "Python"),
        ("ぱいとーち", 2500, "PyTorch"),
        ("ぎっとはぶ", 2500, "GitHub"),
        ("まっくおーえす", 2500, "macOS"),
        ("あっぷるしりこん", 2500, "Apple Silicon"),
        ("ごーすてぃ", 2500, "Ghostty"),
        ("かーそる", 2800, "Cursor"),
        ("おぶしでぃあん", 2500, "Obsidian"),
        ("のーしょん", 2500, "Notion"),
        ("ふぃぐま", 2500, "Figma"),
        ("でぃすこーど", 2500, "Discord"),
        ("すぽてぃふぁい", 2500, "Spotify"),
        ("ゆーちゅーぶ", 2500, "YouTube"),
    ]
    for reading, cost, surface in variant_kanji_entries:
        pair = (reading, surface)
        if pair not in mozc_min_cost or cost < mozc_min_cost[pair]:
            mozc_min_cost[pair] = cost

    for (reading, surface), cost in mozc_min_cost.items():
        trie_entries.append(f"J:{reading}\t{cost:05d}\t{surface}")
    mozc_count = len(mozc_min_cost)

    print(f"🔥 総生成エントリ数: {len(trie_entries):,d} 件 (約 {len(trie_entries)/1_000_000:.2f}M 語彙 / Mozc: {mozc_count:,d} 件)")
    print(f"⚙️ C++ MARISA-Trie へコンパイル中 -> {out_path}")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    trie = marisa_trie.Trie(trie_entries)
    trie.save(out_path)

    size_mb = os.path.getsize(out_path) / (1024 * 1024)
    elapsed = time.perf_counter() - t0
    print(f"✅ コンパイル完了！ {len(trie):,d} ユニークキー / {size_mb:.2f} MB ({elapsed:.1f}s)")

    # 速度ベンチマーク
    test_queries = ["R:でふぁうると\t", "R:あーちべ\t", "T:fucntion\t", "E:archit", "J:りふぁくたりんぐ\t"]
    print("\n⚡ MARISA-Trie 検索ベンチマーク:")
    for q in test_queries:
        qt0 = time.perf_counter()
        hits = trie.keys(q)[:5]
        qms = (time.perf_counter() - qt0) * 1000
        vals = [h.split("\t", 1)[1] for h in hits if "\t" in h]
        print(f"   query=`{q.strip()}` -> {vals} ({qms:.4f} ms)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=OUT_MARISA)
    parser.add_argument("--skip-download", action="store_true")
    args = parser.parse_args()
    build_million_trie(out_path=args.out, skip_download=args.skip_download)
