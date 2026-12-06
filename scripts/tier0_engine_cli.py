#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI (Step 3)
Tier 0 エンジンプロトタイプ & 5,197個のローカル自作識別子統合スクリプト
- Code-First ガード (VS Codeでの name/code/自作変数名の保護)
- 大西配列 音節破綻ロールオーバー補正 (aki は保護、akt/sih の孤立子音のみ逆転)
- 3段階 Shift ひらがなピン留め (Python/Tokyo は英語保護、Koto/KOto は「こと」固定)
- SymSpell 英語スペルミス超高速補正 (fucntion -> function, VideoAnlyzerTool -> VideoAnalyzerTool)
"""

import json
import os
import time
import re
from collections import defaultdict
import jaconv
try:
    import marisa_trie
except ImportError:
    marisa_trie = None

from scale_up_and_build_train import scan_local_git_identifiers
from build_dictionaries import CODE_FIRST_PROTECTED_WORDS, CORE_TECH_AND_DAILY_WORDS

VOWELS = set("aiueo")
CONSONANTS = set("bcdfghjklmnpqrstvwxyz")
VALID_CLUSTERS = {
    "sh", "ch", "ts", "th", "dh", "wh", "fy", "ky", "sy", "ty", "ny", "hy", "my", "ry",
    "gy", "zy", "dy", "by", "py", "ly", "xy", "xt", "lt", "xw", "lw", "kw", "gw"
}

SMALL_L_VOWEL_RE = re.compile(r'l([aiueo])', re.IGNORECASE)
NNN_VOWEL_RE = re.compile(r'n{3,}([aiueo])', re.IGNORECASE)
N_APOSTROPHE_RE = re.compile(r"n{1,2}'([aiueoy])", re.IGNORECASE)
NN_VOWEL_RE = re.compile(r'(?<!n)nn([aiueo])', re.IGNORECASE)
NN_Y_RE = re.compile(r'nny', re.IGNORECASE)


def romaji_to_kana(romaji: str, nn_as_na: bool = True) -> str:
    """jaconv の la->ら / nn+母音 / nnn+母音 / n'+母音 / nn+y 問題を防ぐ正規化をしてからかな変換"""
    normalized = SMALL_L_VOWEL_RE.sub(r'x\1', romaji)
    # ten'in -> てんいん, kon'yaku -> こんやく (明示的な ' で ん を確定)
    normalized = N_APOSTROPHE_RE.sub(r'ん\1', normalized)
    # onnna -> おんな, zennnou -> ぜんのう, tennnin -> てんにん (3連以上の n は ん+な行)
    normalized = NNN_VOWEL_RE.sub(r'んn\1', normalized)
    if nn_as_na:
        # zennou -> ぜんのう, onna -> おんな, konnichiwa -> こんにちは
        normalized = NN_VOWEL_RE.sub(r'んn\1', normalized)
    else:
        # tennin -> てんいん, gennin -> げんいん, rennai -> れんあい
        normalized = NN_VOWEL_RE.sub(r'ん\1', normalized)
    # sennyou -> せんよう, kinnyoubi -> きんようび
    normalized = NN_Y_RE.sub('んy', normalized)
    return jaconv.alphabet2kana(normalized)
# 日本語ローマ字では絶対に成立しない英語特有の子音クラスタ (途中入力の語末子音 donat 等は誤爆させない)
NON_ROMAJI_PATTERNS = re.compile(
    r'(?:'
    r'c(?![hia])|'                                  # ch, ci, ca 以外の c (fucntion, code等)
    r'[bcdfghjklmnpqrstvwxz]{2}(?![aiueoyh])|'      # 3連続子音
    r'(?:py|sw|th|gr|fr|fl|pl|pr|br|bl|cr|cl|dr|tr|st|sp|sk|sc|sm|sn|sl|tw|dw|qu|kw|gw|cn|ct|lt|rt|ft|pt|bt|gt|dt|mt|nt|ph|gh|wh)'
    r')',
    re.IGNORECASE
)

ROLLOVER_WEIGHTS_PATH = "data/dicts/onishi_rollover_weights.json"
MILLION_MARISA_PATH = "data/dicts/onishi_million.marisa"

class Tier0Engine:
    def __init__(self):
        self.code_first_set = set()
        self.canonical_case_map = {}  # lower -> 本来のケース (例: videoanalyzertool -> VideoAnalyzerTool)
        self.symspell_index = defaultdict(list)
        self.reading_to_en = {}
        self.en_typo_to_correct = {}
        self.million_trie = None
        self.adjacency_weights = {}
        self.protected_vcv = set()
        self.protected_sokuon = set()
        self._build_and_load_dicts()

    def _build_and_load_dicts(self):
        print("⚙️ [Tier 0] ローカル識別子 (IRUMI_Lab等) と辞書を統合ビルド中...")
        local_idents = scan_local_git_identifiers(max_files=500)

        # 1. Code-First 辞書 & 大文字小文字マップの構築
        all_en_words = set(CODE_FIRST_PROTECTED_WORDS) | set(w.strip() for w in CORE_TECH_AND_DAILY_WORDS.keys())
        for w in all_en_words:
            self.code_first_set.add(w.lower())
            self.canonical_case_map[w.lower()] = w

        for ident in local_idents:
            low = ident.lower()
            self.code_first_set.add(low)
            # キャメルケース等を優先保存
            if low not in self.canonical_case_map or any(c.isupper() for c in ident):
                self.canonical_case_map[low] = ident

        # 2. SymSpell 削除インデックス (編集距離1の高速ルックアップ)
        for low_w, orig_w in self.canonical_case_map.items():
            if len(low_w) < 4:
                continue
            for i in range(len(low_w)):
                deleted = low_w[:i] + low_w[i+1:]
                if orig_w not in self.symspell_index[deleted]:
                    self.symspell_index[deleted].append(orig_w)

        # 3. 複数カタカナ読み辞書の読み込み
        with open("data/dicts/en_multi_readings.json", "r", encoding="utf-8") as f:
            data = json.load(f)
            self.reading_to_en = data.get("reading_to_en", {})
            self.en_typo_to_correct = data.get("en_typo_to_correct", {})

        # 4. 数百万語スケール C++ MARISA-Trie の mmap ロード (< 1ms)
        if marisa_trie is not None and os.path.exists(MILLION_MARISA_PATH):
            trie = marisa_trie.Trie()
            trie.mmap(MILLION_MARISA_PATH)
            self.million_trie = trie
            print(f"✅ [Tier 0] MARISA-Trie (数百万語辞書) を mmap ロード完了: {len(self.million_trie):,d} キー ({MILLION_MARISA_PATH})")

        # 5. Colab 算出の大西配列物理隣接重み・音節保護テーブルの読み込み
        if os.path.exists(ROLLOVER_WEIGHTS_PATH):
            try:
                with open(ROLLOVER_WEIGHTS_PATH, "r", encoding="utf-8") as f:
                    rw = json.load(f)
                self.adjacency_weights = rw.get("adjacency_weights", {})
                self.protected_vcv = set(rw.get("top_protected_vcv", {}).keys())
                self.protected_sokuon = set(rw.get("top_protected_sokuon", {}).keys())
                print(f"✅ [Tier 0] 大西配列重みテーブル読込完了 (隣接キー:{len(self.adjacency_weights)} / VCV:{len(self.protected_vcv)} / 促音:{len(self.protected_sokuon)})")
            except Exception as e:
                print(f"⚠️ 大西配列重みテーブル読込スキップ: {e}")

        print(f"✅ [Tier 0] 準備完了: 保護識別子 {len(self.code_first_set)} 語 / SymSpellキー {len(self.symspell_index)} 件")

    def marisa_query_values(self, prefix: str, limit: int = 5) -> list:
        """MARISA-Trie から prefix に一致する値部分を抽出 (J: プレフィックスはMozcコスト昇順でソート)"""
        if self.million_trie is None:
            return []
        if prefix.startswith("J:"):
            scored = []
            seen = set()
            for i, k in enumerate(self.million_trie.iterkeys(prefix)):
                parts = k.split("\t")
                if len(parts) >= 3:
                    try:
                        cost = int(parts[1])
                    except ValueError:
                        cost = 99999
                    v = parts[2]
                elif len(parts) == 2:
                    cost, v = 99999, parts[1]
                else:
                    continue
                if v not in seen:
                    seen.add(v)
                    scored.append((cost, v))
                if i >= 80:
                    break
            scored.sort(key=lambda x: x[0])
            return [v for _, v in scored[:limit]]

        vals = []
        for k in self.million_trie.iterkeys(prefix):
            tab = k.rfind("\t")
            if tab != -1:
                v = k[tab + 1:]
                if v not in vals:
                    vals.append(v)
                    if len(vals) >= limit:
                        break
        return vals

    def symspell_lookup(self, token: str) -> list:
        """0.05ms で英語のスペルミス(1文字抜け・1文字余計・大西ロールオーバー逆転)を補正"""
        low = token.lower()
        candidates = []

        # 完全一致
        if low in self.canonical_case_map:
            candidates.append(self.canonical_case_map[low])

        # 事前計算タイポ辞書に一致
        if low in self.en_typo_to_correct:
            for c in self.en_typo_to_correct[low]:
                if c not in candidates:
                    candidates.append(c)

        # 1. 入力の方が1文字少ない場合 (例: archtecture -> architecture, VideoAnlyzerTool)
        if low in self.symspell_index:
            for c in self.symspell_index[low]:
                if c not in candidates:
                    candidates.append(c)

        # 2. 入力の1文字削除 または 隣接2文字入れ替え(ロールオーバー: fucntion -> function)
        for i in range(len(low)):
            d = low[:i] + low[i+1:]
            if d in self.canonical_case_map:
                orig = self.canonical_case_map[d]
                if orig not in candidates:
                    candidates.append(orig)
            if d in self.symspell_index:
                for c in self.symspell_index[d]:
                    if abs(len(c) - len(low)) <= 1 and c not in candidates:
                        candidates.append(c)

        # 隣接スワップ (ロールオーバー逆転)
        for i in range(len(low) - 1):
            swapped = low[:i] + low[i+1] + low[i] + low[i+2:]
            if swapped in self.canonical_case_map:
                orig = self.canonical_case_map[swapped]
                if orig not in candidates:
                    candidates.append(orig)

        # 数百万語 MARISA-Trie によるタイポ補正 (T:) & 英語完全一致/前方一致 (E:) [4文字以上限定で akt/sih 等を保護]
        if self.million_trie is not None and len(low) >= 4 and low.isalpha():
            for c in self.marisa_query_values(f"T:{low}\t", limit=3):
                if c not in candidates:
                    candidates.append(c)
            for c in self.marisa_query_values(f"E:{low}\t", limit=2):
                if c not in candidates:
                    candidates.append(c)

        # 大西配列・隣接キー1文字置換の救済 (onishi_rollover_weights.json の重み順)
        if self.adjacency_weights and 4 <= len(low) <= 14 and low.isalpha():
            adj_scored = []
            for i in range(len(low)):
                for nb, weight in self.adjacency_weights.get(low[i], {}).items():
                    cand_w = low[:i] + nb + low[i+1:]
                    if cand_w in self.canonical_case_map:
                        adj_scored.append((weight, self.canonical_case_map[cand_w]))
                    elif self.million_trie is not None:
                        for c in self.marisa_query_values(f"E:{cand_w}\t", limit=1):
                            adj_scored.append((weight, c))
            for _, c in sorted(adj_scored, key=lambda x: x[0], reverse=True):
                if c not in candidates:
                    candidates.append(c)

        # 前方一致オートコンプリート (4文字以上打った時: implem -> implementation, VideoAna -> VideoAnalyzerTool)
        if len(low) >= 4:
            for k, orig in self.canonical_case_map.items():
                if k.startswith(low) and orig not in candidates:
                    candidates.append(orig)
                    if len(candidates) >= 5:
                        break
            if len(candidates) < 5 and self.million_trie is not None and low.isalpha():
                for c in self.marisa_query_values(f"E:{low}", limit=5):
                    if c not in candidates:
                        candidates.append(c)
                        if len(candidates) >= 5:
                            break

        return candidates[:5]

    def fix_onishi_rollover(self, raw_romaji: str, fast_rollover: bool = True) -> str:
        """
        大西配列の音節破綻ロールオーバー補正:
        - 正常な V1 + C + V2 (例: aki -> あき, aka -> あか) は絶対に壊さない！
        - 孤立子音が生じる V + C1 + C2 (例: akt -> kat, sih -> shi) や語末の孤立子音のみ逆転させる
        """
        if not fast_rollover or len(raw_romaji) < 2:
            return raw_romaji

        chars = list(raw_romaji)
        i = 0
        while i < len(chars) - 1:
            c1, c2 = chars[i].lower(), chars[i+1].lower()
            next_c = chars[i+2].lower() if i + 2 < len(chars) else ""
            next_c2 = chars[i+3].lower() if i + 3 < len(chars) else ""

            # パターン1: 母音(左手) + 子音(右手) の逆転 (例: akt -> kat)
            if c1 in VOWELS and c2 in CONSONANTS and c2 != 'n':
                # もし次の文字が母音なら (aki = V + C + V)、正常な音節なので絶対に逆転させない！
                if next_c in VOWELS:
                    i += 1
                    continue
                # 次の文字と合わせて有効な子音クラスタ(sh, ch, ts, ky等)を作る場合も保護 (例: ashi = a + sh + i)
                if next_c and (c2 + next_c) in VALID_CLUSTERS:
                    i += 1
                    continue
                # 【Trap #4 保護】促音 (atta, matta, ikka, appa): c2 == next_c かつその次が母音/有効クラスタなら保護！
                if c2 == next_c and (next_c2 in VOWELS or (next_c + next_c2) in VALID_CLUSTERS):
                    i += 1
                    continue
                # ここまで来たら c2 は「孤立子音 (akt の k 等)」なので、c1 と c2 を逆転救済！
                chars[i], chars[i+1] = chars[i+1], chars[i]
                i += 2
                continue

            # パターン2: 子音 + 母音 + 孤立h/y (例: sih -> shi, tyu の逆転 tuy -> tyu)
            # ただし次が母音 (toya, koyu, hayo 等) なら正常な「や行」音節なので絶対に保護！
            if c1 in CONSONANTS and c2 in VOWELS and next_c in ('h', 'y') and next_c2 not in VOWELS:
                if (c1 + next_c) in VALID_CLUSTERS:
                    # sih -> shi に並べ替え
                    chars[i+1], chars[i+2] = chars[i+2], chars[i+1]
                    i += 3
                    continue

            i += 1
        return "".join(chars)

    def _kana_dp_cost(self, kana: str) -> int:
        """MARISA-Trie のMozc単語コストでかな文字列全体の自然さ(低いほど自然)を評価"""
        n = len(kana)
        if n == 0 or self.million_trie is None:
            return 10**9
        INF = 10**9
        dp = [INF] * (n + 1)
        dp[0] = 0
        particles = {"は", "が", "を", "に", "へ", "と", "で", "も", "の", "や", "か", "ね", "よ"}
        for i in range(n):
            if dp[i] >= INF:
                continue
            if kana[i] in particles:
                dp[i + 1] = min(dp[i + 1], dp[i] + 2500)
            max_l = min(10, n - i)
            for l in range(1, max_l + 1):
                sub = kana[i:i + l]
                best_wcost = None
                for k in self.million_trie.iterkeys(f"J:{sub}\t"):
                    parts = k.split("\t")
                    if len(parts) >= 3:
                        try:
                            wc = int(parts[1])
                        except ValueError:
                            wc = 8000
                        if best_wcost is None or wc < best_wcost:
                            best_wcost = wc
                if best_wcost is not None:
                    score = dp[i] + best_wcost + 5000 - (l * 600)
                    if score < dp[i + l]:
                        dp[i + l] = score
            dp[i + 1] = min(dp[i + 1], dp[i] + 15000)
        return dp[n]

    def _disambiguate_nn_kana(self, fixed_romaji: str) -> str:
        """nn+母音 (tennin=てんいん vs zennou=ぜんのう) を箇所ごとに MARISA-Trie コストで自動判別する"""
        matches = list(NN_VOWEL_RE.finditer(fixed_romaji))
        if not matches or self.million_trie is None:
            return romaji_to_kana(fixed_romaji, nn_as_na=True)
        # 箇所が多い場合でも計算爆発しないよう先頭3箇所まで全通り展開
        active_matches = matches[:3]
        best_kana = None
        best_score = None
        n_m = len(active_matches)
        for mask in range(1 << n_m):
            parts = []
            last_end = 0
            n_vowel_count = 0
            for idx, m in enumerate(active_matches):
                parts.append(fixed_romaji[last_end:m.start()])
                use_vowel = bool((mask >> idx) & 1)
                if use_vowel:
                    parts.append("ん" + m.group(1))
                    n_vowel_count += 1
                else:
                    parts.append("んn" + m.group(1))
                last_end = m.end()
            parts.append(fixed_romaji[last_end:])
            candidate_romaji = "".join(parts)
            kana = romaji_to_kana(candidate_romaji, nn_as_na=True)
            # 同点時は nn+な行 (きんにく/ぜんのう) を優先するよう ん+母音 にわずかなタイブレーク(+200)
            score = self._kana_dp_cost(kana) + (n_vowel_count * 200)
            if best_score is None or score < best_score:
                best_score = score
                best_kana = kana
        return best_kana if best_kana is not None else romaji_to_kana(fixed_romaji, nn_as_na=True)

    def process_input(self, raw_input: str, app_tag: str = "DEV:VSCODE") -> dict:
        """
        Tier 0 メイン処理 (目標 < 0.5ms)
        入力文字列を解析し、Code-First保護 / 英語スペル補正 / Shiftピン留め / ロールオーバーかな変換を実行
        """
        t0 = time.perf_counter()

        # 1. Code-First ガード判定 (VS Code等で name, code, VideoAnalyzerTool 等を打っている時)
        is_dev = "DEV" in app_tag or "VSCODE" in app_tag
        low_input = raw_input.lower()

        if is_dev:
            # 完全一致または前方一致(3文字以上)、あるいは camelCase / snake_case
            is_camel_or_snake = ("_" in raw_input) or (any(c.isupper() for c in raw_input[1:]) and raw_input.isascii())
            is_protected_word = (low_input in self.code_first_set)
            if is_protected_word or is_camel_or_snake:
                en_cands = self.symspell_lookup(raw_input)
                elapsed_ms = (time.perf_counter() - t0) * 1000
                return {
                    "mode": "CODE_FIRST_ASCII (TabはIDEへ100%スルーパス)",
                    "resolved_text": self.canonical_case_map.get(low_input, raw_input),
                    "en_suggestions": en_cands,
                    "latency_ms": round(elapsed_ms, 3)
                }

        # 2. 全大文字略語判定 (API, UUID, TODO, PR)
        if raw_input.isupper() and raw_input.isascii() and len(raw_input) >= 2:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            return {
                "mode": "ALL_CAPS_ACRONYM (英語略語保護)",
                "resolved_text": raw_input,
                "en_suggestions": [raw_input],
                "latency_ms": round(elapsed_ms, 3)
            }

        # 3. 英語スペルミス / 非ローマ字クラスタ検知 (fucntion, defualt, archtecture, Python)
        # 3文字以下の日本語ロールオーバー (akt, sih等) や伸ばし棒付きローマ字 (ra-men等) を誤爆させない
        en_cands = self.symspell_lookup(raw_input)
        if len(raw_input) >= 4 and "-" not in raw_input and NON_ROMAJI_PATTERNS.search(raw_input) and en_cands:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            return {
                "mode": "ENGLISH_SPELL_CORRECTION (SymSpell英語スペル補正)",
                "resolved_text": en_cands[0],
                "en_suggestions": en_cands,
                "latency_ms": round(elapsed_ms, 3)
            }

        # 4. 3段階 Shift ひらがなピン留め判定 (例: きのういったKoto / きのういったKOto vs きのうPythonをかいた / ITkigyou)
        # 2文字以上の大文字略語 (IT, AI, DB, PR, API等) が後ろの小文字ローマ字とくっついた場合は略語として分離する。
        # ただし「子音1文字(大文字)+母音1文字(大文字)+小文字」(KOto, TOki等) のみ2文字Shiftロールオーバーとして許容。
        token_pattern = (
            r'[A-Z]{3,}(?=[a-z]|[^a-zA-Z]|$)'               # 3文字以上の大文字略語 (API, URL等)
            r'|(?:[AEIOU][A-Z]|[BCDFGHJKLMNPQRSTVWXYZ]{2})(?=[a-z\-]|[^a-zA-Z]|$)'  # IT, AI, UI, OS, ID, DB, PR等
            r'|[BCDFGHJKLMNPQRSTVWXYZ][AEIOU][a-z]+'        # 2文字Shiftロールオーバー (KOto, TOki等)
            r'|[A-Z][a-z]+'                                 # 先頭1文字Shift (Koto, Python等)
            r'|[a-z\-]+'                                    # 通常ローマ字 (+伸ばし棒)
            r'|[A-Z]+'                                      # その他大文字
            r'|[^a-zA-Z\-]+'                                # 日本語・記号
        )
        tokens = re.findall(token_pattern, raw_input)
        resolved_segments = []
        pinned_hiragana = []

        for tok in tokens:
            # 2文字以上の全大文字略語 (IT, AI, API, DB等) はそのまま英語略語として保護
            if tok.isupper() and tok.isascii() and len(tok) >= 2:
                resolved_segments.append(tok)
            # 先頭1〜2文字が大文字 + 後半小文字 (Koto / KOto / Python)
            elif re.match(r'^[A-Z]{1,2}[a-z]+$', tok):
                # Step 1: 非ローマ字音節 (Py-, Sw-, -ft 等) または Code-First登録英単語なら英語保護
                if NON_ROMAJI_PATTERNS.search(tok) or tok.lower() in self.code_first_set:
                    en_match = self.canonical_case_map.get(tok.lower(), tok)
                    resolved_segments.append(en_match)
                else:
                    # Step 3: 日本語一般語の先頭Shift -> ひらがな強制ピン留め！
                    hira = romaji_to_kana(tok.lower())
                    resolved_segments.append(f"【ピン留め:{hira}】")
                    pinned_hiragana.append(hira)
            elif tok == "-":
                resolved_segments.append("ー")
            elif tok.replace("-", "").isascii() and tok.replace("-", "").isalpha():
                # 通常の小文字ローマ字 -> 大西配列の音節破綻ロールオーバー補正をかけてからかな化
                fixed_romaji = self.fix_onishi_rollover(tok, fast_rollover=True)
                kana = self._disambiguate_nn_kana(fixed_romaji)
                resolved_segments.append(kana)
            else:
                resolved_segments.append(tok)

        resolved_kana = "".join(resolved_segments)
        # カタカナ読み・空耳読みから英単語候補を即座に引く (ローカル辞書 + 数百万語 MARISA-Trie)
        pure_kana = re.sub(r'【ピン留め:(.+?)】', r'\1', resolved_kana)
        if pure_kana in self.reading_to_en:
            for en_w in self.reading_to_en[pure_kana]:
                if en_w not in en_cands:
                    en_cands.insert(0, en_w)
        if self.million_trie is not None and len(pure_kana) >= 2:
            for en_w in self.marisa_query_values(f"R:{pure_kana}\t", limit=5):
                if en_w not in en_cands:
                    en_cands.append(en_w)

        elapsed_ms = (time.perf_counter() - t0) * 1000
        return {
            "mode": "JAPANESE_KANA_LATTICE (Tier 1 zenz へ渡すかな列)",
            "resolved_text": resolved_kana,
            "en_suggestions": en_cands[:5],
            "latency_ms": round(elapsed_ms, 3)
        }


def run_benchmark_tests():
    engine = Tier0Engine()
    test_cases = [
        # (入力, アプリタグ, テストの意図)
        ("name", "DEV:VSCODE", "VS Codeで合法ローマ字 name(なめ) が化けずにASCII維持されるか"),
        ("code", "DEV:VSCODE", "VS Codeで合法ローマ字 code(こで) が化けずにASCII維持されるか"),
        ("VideoAnlyzerTool", "DEV:VSCODE", "IRUMI_Lab内の自作クラス名のスペルミス(a抜け)が一発補正されるか"),
        ("fucntion", "DEV:VSCODE", "大西配列の英語スペルミス(cn逆転)が function に補正されるか"),
        ("defualt", "CHAT:SLACK", "英語スペルミス(ua逆転)が default に補正されるか"),
        ("でふぁうると", "DEV:VSCODE", "スペル無理やりローマ字読み(空耳)から default が引けるか"),
        ("あーちべ", "DEV:VSCODE", "archive の空耳読みから archive が引けるか"),
        ("aki", "CHAT:SLACK", "大西配列の高速打鍵で正常な aki(あき) が壊れないか"),
        ("akt", "CHAT:SLACK", "大西配列の孤立子音ロールオーバー akt が「かt(kat)」に逆転救済されるか"),
        ("sih", "CHAT:SLACK", "大西配列のロールオーバー sih が「し(shi)」に逆転救済されるか"),
        ("きのういったKoto", "CHAT:SLACK", "先頭Shift (Koto) が漢字化ブロックで「こと」にピン留めされるか"),
        ("きのういったKOto", "CHAT:SLACK", "高速ロールオーバーで2文字Shift (KOto) になっても「こと」にピン留めされるか"),
        ("きのうPythonをかいた", "CHAT:SLACK", "文中の Python がひらがな化せず英語固有名詞として保護されるか"),
        ("API", "CHAT:SLACK", "全大文字 API がカタカナ誤爆せず英語略語として保護されるか"),
    ]

    print("\n" + "="*85)
    print("🧪 Tier 0 超高速エンジン 14項目ストレステスト (目標レイテンシ: < 0.500 ms)")
    print("="*85)
    for raw_in, app, desc in test_cases:
        res = engine.process_input(raw_in, app_tag=app)
        print(f"🔹 入力: `{raw_in:18s}` [{app:10s}] ({res['latency_ms']:.3f} ms)")
        print(f"   意図: {desc}")
        print(f"   結果: {res['resolved_text']}  | 英語/Tab候補: {res['en_suggestions']}  [{res['mode']}]\n")

if __name__ == "__main__":
    run_benchmark_tests()
