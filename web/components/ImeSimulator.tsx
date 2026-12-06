"use client";

import React, { useState, useMemo } from "react";

type AppCtx = "CHAT" | "DEV";

const VOWELS = new Set(["a", "i", "u", "e", "o"]);
const CONSONANTS = new Set("bcdfghjklmnpqrstvwxyz".split(""));
const VALID_CLUSTERS = new Set([
  "sh", "ch", "ts", "th", "dh", "wh", "fy", "ky", "sy", "ty", "ny", "hy", "my", "ry",
  "gy", "zy", "dy", "by", "py", "ly", "xy", "xt", "lt", "xw", "lw", "kw", "gw",
]);

const ROMAJI_TABLE: Record<string, string> = {
  kya: "きゃ", kyu: "きゅ", kyo: "きょ",
  sha: "しゃ", shi: "し", shu: "しゅ", sho: "しょ",
  sya: "しゃ", syu: "しゅ", syo: "しょ",
  cha: "ちゃ", chi: "ち", chu: "ちゅ", cho: "ちょ",
  tya: "ちゃ", tyu: "ちゅ", tyo: "ちょ",
  nya: "にゃ", nyu: "にゅ", nyo: "にょ",
  hya: "ひゃ", hyu: "ひゅ", hyo: "ひょ",
  mya: "みゃ", myu: "みゅ", myo: "みょ",
  rya: "りゃ", ryu: "りゅ", ryo: "りょ",
  gya: "ぎゃ", gyu: "ぎゅ", gyo: "ぎょ",
  ja: "じゃ", ji: "じ", ju: "じゅ", jo: "じょ",
  zya: "じゃ", zyu: "じゅ", zyo: "じょ",
  dya: "ぢゃ", dyu: "ぢゅ", dyo: "ぢょ",
  bya: "びゃ", byu: "びゅ", byo: "びょ",
  pya: "ぴゃ", pyu: "ぴゅ", pyo: "ぴょ",
  fa: "ふぁ", fi: "ふぃ", fu: "ふ", fe: "ふぇ", fo: "ふぉ",
  thi: "てぃ", dhi: "でぃ", whi: "うぃ",
  tsu: "つ",ltu: "っ", xtu: "っ", ltsu: "っ", xtsu: "っ",
  lya: "ゃ", lyu: "ゅ", lyo: "ょ", xya: "ゃ", xyu: "ゅ", xyo: "ょ",
  la: "ぁ", li: "ぃ", lu: "ぅ", le: "ぇ", lo: "ぉ",
  xa: "ぁ", xi: "ぃ", xu: "ぅ", xe: "ぇ", xo: "ぉ",
  lwa: "ゎ", xwa: "ゎ",
  ka: "か", ki: "き", ku: "く", ke: "け", ko: "こ",
  sa: "さ", si: "し", su: "す", se: "せ", so: "そ",
  ta: "た", ti: "ち", tu: "つ", te: "て", to: "と",
  na: "な", ni: "に", nu: "ぬ", ne: "ね", no: "の",
  ha: "は", hi: "ひ", hu: "ふ", he: "へ", ho: "ほ",
  ma: "ま", mi: "み", mu: "む", me: "め", mo: "も",
  ya: "や", yu: "ゆ", yo: "よ",
  ra: "ら", ri: "り", ru: "る", re: "れ", ro: "ろ",
  wa: "わ", wi: "うぃ", we: "うぇ", wo: "を",
  ga: "が", gi: "ぎ", gu: "ぐ", ge: "げ", go: "ご",
  za: "ざ", zi: "じ", zu: "ず", ze: "ぜ", zo: "ぞ",
  da: "だ", di: "ぢ", du: "づ", de: "で", do: "ど",
  ba: "ば", bi: "び", bu: "ぶ", be: "べ", bo: "ぼ",
  pa: "ぱ", pi: "ぴ", pu: "ぷ", pe: "ぺ", po: "ぽ",
  va: "ゔぁ", vi: "ゔぃ", vu: "ゔ", ve: "ゔぇ", vo: "ゔぉ",
  nn: "ん", "n'": "ん",
  a: "あ", i: "い", u: "う", e: "え", o: "お", "-": "ー",
};

const TYPO_MAP: Record<string, string> = {
  fucntion: "function",
  defualt: "default",
  sycn: "sync",
  archtecture: "architecture",
  impelemnt: "implement",
  seperate: "separate",
  recieve: "receive",
  enviroment: "environment",
};

const CODE_FIRST_WORDS = new Set(["name", "code", "data", "node", "user", "default", "function", "python", "react", "typescript"]);

const SORAMIMI_MAP: Record<string, { dev: string; chat: string; tab: string[] }> = {
  でふぁうると: { dev: "default", chat: "デフォルト", tab: ["default", "Default", "DEFAULT"] },
  でふぉると: { dev: "default", chat: "デフォルト", tab: ["default", "Default", "DEFAULT"] },
  あーちべ: { dev: "archive", chat: "アーカイブ", tab: ["archive", "Archive", "ARCHIVE"] },
  りふぁくたりんぐ: { dev: "refactoring", chat: "リファクタリング", tab: ["refactoring", "Refactoring"] },
  ばーせる: { dev: "Vercel", chat: "Vercel", tab: ["Vercel", "vercel"] },
  あんちぐらびてぃ: { dev: "Antigravity", chat: "Antigravity", tab: ["Antigravity", "antigravity"] },
  あんちぐらびち: { dev: "Antigravity", chat: "Antigravity", tab: ["Antigravity", "antigravity"] },
  でこにいな: { dev: "DECO*27", chat: "DECO*27", tab: ["DECO*27"] },
  いるまいむ: { dev: "IRUMIME", chat: "IRUMIME", tab: ["IRUMIME", "irumime"] },
};

const PHRASE_DICT: Record<string, { cands: string[]; tab: string[] }> = {
  かたまった: { cands: ["固まった", "かたまった", "カタマッタ"], tab: ["got stuck", "froze"] },
  あき: { cands: ["秋", "あき", "空き"], tab: ["autumn", "aki"] },
  し: { cands: ["し", "市", "死", "詩"], tab: ["shi"] },
  せんよう: { cands: ["専用", "宣揚", "占用"], tab: ["dedicated", "exclusive"] },
  きんようび: { cands: ["金曜日", "きんようび"], tab: ["Friday"] },
  みじかな: { cands: ["身近な", "短な", "みじかな"], tab: ["familiar", "close"] },
  くせで: { cands: ["癖で", "曲で", "くせで"], tab: ["out of habit", "by habit"] },
  はると: { cands: ["悠人", "ハルト", "はると"], tab: ["Haruto"] },
  おにし: { cands: ["大西配列", "IRUMIME", "おにし"], tab: ["Onishi Layout", "onishi"] },
  らーめん: { cands: ["ラーメン", "らーめん"], tab: ["ramen"] },
  こーひー: { cands: ["コーヒー", "珈琲"], tab: ["coffee"] },
  きのう: { cands: ["昨日", "きのう"], tab: ["yesterday"] },
  きょう: { cands: ["今日", "きょう"], tab: ["today"] },
  いいてんきですね: { cands: ["いい天気ですね", "いい天気ですね！"], tab: ["It's nice weather, isn't it?"] },
  らいとけいのでざいんにしてほしい: {
    cands: ["ライト系のデザインにしてほしい", "ライトけいのデザインにしてほしい"],
    tab: ["I would like a light-themed design.", "Make it a light theme, please."],
  },
  ゆーざーあいでぃーをしゅとく: {
    cands: ["ユーザーIDを取得", "ユーザIDを取得"],
    tab: ["get_user_id", "getUserId", "GetUserId", "GET_USER_ID"],
  },
  あとやじるしって: { cands: ["あと矢印って", "あとやじるしって"], tab: ["and the arrow key"] },
  このへんせいりしたい: { cands: ["この辺整理したい", "このへん整理したい"], tab: ["I want to organize around here."] },
};

function fixOnishiRollover(raw: string): string {
  if (raw.length < 2) return raw;
  const chars = raw.split("");
  let i = 0;
  while (i < chars.length - 1) {
    const c1 = chars[i].toLowerCase();
    const c2 = chars[i + 1].toLowerCase();
    const nextC = i + 2 < chars.length ? chars[i + 2].toLowerCase() : "";
    const nextC2 = i + 3 < chars.length ? chars[i + 3].toLowerCase() : "";

    if (VOWELS.has(c1) && CONSONANTS.has(c2) && c2 !== "n") {
      if (VOWELS.has(nextC)) {
        i += 1;
        continue;
      }
      if (nextC && VALID_CLUSTERS.has(c2 + nextC)) {
        i += 1;
        continue;
      }
      if (c2 === nextC && (VOWELS.has(nextC2) || VALID_CLUSTERS.has(nextC + nextC2))) {
        i += 1;
        continue;
      }
      [chars[i], chars[i + 1]] = [chars[i + 1], chars[i]];
      i += 2;
      continue;
    }

    if (CONSONANTS.has(c1) && VOWELS.has(c2) && (nextC === "h" || nextC === "y") && !VOWELS.has(nextC2)) {
      if (VALID_CLUSTERS.has(c1 + nextC)) {
        [chars[i + 1], chars[i + 2]] = [chars[i + 2], chars[i + 1]];
        i += 3;
        continue;
      }
    }
    i += 1;
  }
  return chars.join("");
}

function romajiToHiragana(rawInput: string): string {
  // nn + y/vowel -> ん + y/vowel (sennyou -> せんよう)
  const s = rawInput.toLowerCase().replace(/nn([yaiueo])/g, "n'$1");
  let out = "";
  let i = 0;
  while (i < s.length) {
    // 4-char match (ltsu, xtsu)
    const s4 = s.slice(i, i + 4);
    if (ROMAJI_TABLE[s4]) {
      out += ROMAJI_TABLE[s4];
      i += 4;
      continue;
    }
    const s3 = s.slice(i, i + 3);
    if (ROMAJI_TABLE[s3]) {
      out += ROMAJI_TABLE[s3];
      i += 3;
      continue;
    }
    const s2 = s.slice(i, i + 2);
    if (ROMAJI_TABLE[s2]) {
      out += ROMAJI_TABLE[s2];
      i += 2;
      continue;
    }
    // Double consonant (っ)
    if (
      i + 1 < s.length &&
      s[i] === s[i + 1] &&
      CONSONANTS.has(s[i]) &&
      s[i] !== "n"
    ) {
      out += "っ";
      i += 1;
      continue;
    }
    // Single n before consonant (not y) or end of string -> ん
    if (s[i] === "n" && (i + 1 === s.length || (!VOWELS.has(s[i + 1]) && s[i + 1] !== "y" && s[i + 1] !== "'"))) {
      out += "ん";
      i += 1;
      continue;
    }
    const s1 = s[i];
    if (ROMAJI_TABLE[s1]) {
      out += ROMAJI_TABLE[s1];
      i += 1;
      continue;
    }
    out += s1;
    i += 1;
  }
  return out;
}

function toKatakana(hira: string): string {
  return hira.replace(/[\u3041-\u3096]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) + 0x60));
}

function evaluateIme(rawInput: string, ctx: AppCtx) {
  if (!rawInput) {
    return {
      cands: [""],
      tabCands: [""],
      tabPreview: "文字を入力するか下のチップをクリック",
      ms: "0.0ms",
      tier: "Ready",
    };
  }

  const low = rawInput.toLowerCase();

  // 1. Code-First ASCII in DEV
  if (ctx === "DEV" && (CODE_FIRST_WORDS.has(low) || rawInput.includes("_"))) {
    return {
      cands: [rawInput],
      tabCands: [rawInput, rawInput.toUpperCase()],
      tabPreview: `${rawInput} (IDE補完へスルーパス)`,
      ms: "0.03ms",
      tier: "Tier 0 Code-First",
    };
  }

  // 2. Typo correction
  if (TYPO_MAP[low]) {
    const fixed = TYPO_MAP[low];
    return {
      cands: [fixed],
      tabCands: [fixed, fixed.toUpperCase()],
      tabPreview: `${fixed} (SymSpell補正)`,
      ms: "0.08ms",
      tier: "Tier 0 SymSpell",
    };
  }

  // 3. Tokenize (Acronyms, Shift-pin, Romaji, Kana/Punct)
  const tokenRe =
    /[A-Z]{3,}(?=[a-z]|[^a-zA-Z]|$)|(?:[AEIOU][A-Z]|[BCDFGHJKLMNPQRSTVWXYZ]{2})(?=[a-z-]|[^a-zA-Z]|$)|[BCDFGHJKLMNPQRSTVWXYZ][AEIOU][a-z]+|[A-Z][a-z]+|[a-z-]+|[A-Z]+|[^a-zA-Z-]+/g;
  const tokens = rawInput.match(tokenRe) ?? [rawInput];

  let kanaBuilt = "";
  const segParts: string[] = [];

  for (const tok of tokens) {
    if (/^[A-Z]{2,}$/.test(tok)) {
      segParts.push(tok);
      kanaBuilt += tok;
    } else if (/^[A-Z]{1,2}[a-z]+$/.test(tok)) {
      if (CODE_FIRST_WORDS.has(tok.toLowerCase()) || /^(py|sw|th|gr)/i.test(tok)) {
        segParts.push(tok);
        kanaBuilt += tok;
      } else {
        // Shift hiragana pin (Koto / KOto -> こと)
        const hira = romajiToHiragana(tok.toLowerCase());
        segParts.push(`PIN:${hira}`);
        kanaBuilt += hira;
      }
    } else if (/^[a-z-]+$/.test(tok)) {
      const fixed = fixOnishiRollover(tok);
      const hira = romajiToHiragana(fixed);
      segParts.push(hira);
      kanaBuilt += hira;
    } else {
      segParts.push(tok);
      kanaBuilt += tok;
    }
  }

  // Map common phrases / soramimi inside built kana
  const replaced = segParts
    .map((p) => {
      if (p.startsWith("PIN:")) return p.slice(4);
      if (SORAMIMI_MAP[p]) return ctx === "DEV" ? SORAMIMI_MAP[p].dev : SORAMIMI_MAP[p].chat;
      if (PHRASE_DICT[p]) return PHRASE_DICT[p].cands[0];
      return p;
    })
    .join("");

  // Check whole-kana dictionary matches & partial compound replacements
  let cands: string[] = [];
  let tabCands: string[] = [];

  if (SORAMIMI_MAP[kanaBuilt]) {
    const entry = SORAMIMI_MAP[kanaBuilt];
    cands = ctx === "DEV" ? [entry.dev, entry.chat, kanaBuilt] : [entry.chat, entry.dev, kanaBuilt];
    tabCands = entry.tab;
  } else if (PHRASE_DICT[kanaBuilt]) {
    cands = [...PHRASE_DICT[kanaBuilt].cands, kanaBuilt, toKatakana(kanaBuilt)];
    tabCands = PHRASE_DICT[kanaBuilt].tab;
  } else {
    // Greedy compound substitution for mixed phrases (e.g. きのういったKoto, りふぁくたりんぐしたあぷり)
    let smart = replaced;
    const compoundRules: Array<[string, string]> = [
      ["りふぁくたりんぐ", ctx === "DEV" ? "refactoring" : "リファクタリング"],
      ["したあぷり", "したアプリ"],
      ["きのういった", "昨日言った"],
      ["きのう", "昨日"],
      ["きょうは", "今日は"],
      ["をかいた", "を書いた"],
      ["きぎょう", "企業"],
      ["このへん", "この辺"],
      ["せいりしたい", "整理したい"],
    ];
    for (const [k, v] of compoundRules) {
      smart = smart.split(k).join(v);
    }
    const unique = Array.from(new Set([smart, kanaBuilt, toKatakana(kanaBuilt)])).filter(Boolean);
    cands = unique;
    tabCands = [smart];
  }

  return {
    cands,
    tabCands,
    tabPreview: tabCands[0] ?? cands[0],
    ms: SORAMIMI_MAP[kanaBuilt] ? "0.2ms" : "22ms",
    tier: SORAMIMI_MAP[kanaBuilt] ? "Tier 0 (MARISA-Trie)" : "Tier 0 + Tier 1 (Web Sim)",
  };
}

const PRESETS = [
  { label: "ライト系にしたい", raw: "raitokeinodezainnnishitehoshii" },
  { label: "りふぁくたりんぐ", raw: "rifakutaringushitaapuri" },
  { label: "aktamatta", raw: "aktamatta" },
  { label: "でふぁうると", raw: "defauruto" },
  { label: "きのういったKoto", raw: "kinouittaKoto" },
  { label: "ITkigyou", raw: "ITkigyou" },
  { label: "sennyou", raw: "sennyou" },
];

const PUNCT_MAP: Record<string, string> = {
  "?": "？",
  "!": "！",
  ",": "、",
  ".": "。",
  "[": "「",
  "]": "」",
  "(": "（",
  ")": "）",
};

export default function ImeSimulator() {
  const [ctx, setCtx] = useState<AppCtx>("CHAT");
  const [raw, setRaw] = useState<string>("aktamatta");
  const [isTab, setIsTab] = useState<boolean>(false);
  const [idx, setIdx] = useState<number>(0);

  const evalRes = useMemo(() => evaluateIme(raw, ctx), [raw, ctx]);
  const list = isTab ? evalRes.tabCands : evalRes.cands;
  const display = list[idx % Math.max(1, list.length)] ?? "";

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === " ") {
      e.preventDefault();
      if (list.length > 1) {
        setIdx((i) => (i + 1) % list.length);
      }
    } else if (e.key === "Tab") {
      e.preventDefault();
      setIsTab((t) => !t);
      setIdx(0);
    } else if (e.key === "Escape") {
      e.preventDefault();
      setRaw("");
      setIsTab(false);
      setIdx(0);
    } else if (PUNCT_MAP[e.key] && ctx === "CHAT") {
      e.preventDefault();
      setRaw((prev) => prev + PUNCT_MAP[e.key]);
      setIdx(0);
    }
  };

  return (
    <div className="relative">
      <div className="rounded-[28px] border border-sky-200/90 bg-[#F3F9FF] p-4 sm:p-6 shadow-[0_20px_50px_-20px_rgba(14,165,233,0.22)]">
        {/* Top bar */}
        <div className="flex items-center justify-between gap-3 mb-4">
          <div className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full bg-sky-400" />
            <span className="h-2.5 w-2.5 rounded-full bg-sky-200" />
            <span className="h-2.5 w-2.5 rounded-full bg-slate-200" />
            <span className="ml-1 text-[11px] font-mono text-sky-600/80">
              実際に入力して試せます
            </span>
          </div>

          <div className="inline-flex rounded-full bg-white p-0.5 border border-sky-200/80 text-xs">
            <button
              type="button"
              onClick={() => { setCtx("CHAT"); setIdx(0); }}
              className={`rounded-full px-3 py-1 font-medium transition ${
                ctx === "CHAT" ? "bg-sky-500 text-white" : "text-slate-500 hover:text-slate-800"
              }`}
            >
              Chat
            </button>
            <button
              type="button"
              onClick={() => { setCtx("DEV"); setIdx(0); }}
              className={`rounded-full px-3 py-1 font-medium transition ${
                ctx === "DEV" ? "bg-sky-500 text-white" : "text-slate-500 hover:text-slate-800"
              }`}
            >
              VS Code
            </button>
          </div>
        </div>

        {/* White editor surface */}
        <div className="rounded-2xl bg-white border border-sky-100 p-5">
          {/* Interactive Raw Input Box */}
          <div className="flex items-center justify-between gap-2 pb-3 mb-3 border-b border-slate-100">
            <div className="flex items-center gap-2 flex-1 min-w-0">
              <span className="text-[11px] font-mono text-slate-400 shrink-0">input:</span>
              <input
                type="text"
                value={raw}
                onChange={(e) => { setRaw(e.target.value); setIsTab(false); setIdx(0); }}
                onKeyDown={handleKeyDown}
                placeholder="ローマ字や英語を入力 (例: aktamatta, fucntion, sennyou)"
                aria-label="IRUMIME ライブ入力テスト"
                className="w-full bg-transparent font-mono text-sm text-slate-700 placeholder:text-slate-300 focus:outline-none"
              />
            </div>
            <div className="flex items-center gap-2 shrink-0">
              {raw && (
                <button
                  type="button"
                  onClick={() => { setRaw(""); setIsTab(false); setIdx(0); }}
                  className="text-[11px] font-mono text-slate-400 hover:text-slate-600"
                >
                  clear
                </button>
              )}
              <span className="text-[11px] font-mono text-sky-500 font-semibold">{evalRes.ms}</span>
            </div>
          </div>

          {/* Marked text */}
          <div className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight mb-4 min-h-[2rem]">
            {display ? (
              <>
                <span className="border-b-2 border-sky-400 pb-0.5">{display}</span>
                <span className="inline-block w-0.5 h-6 bg-sky-500 ml-0.5 align-middle animate-pulse" />
              </>
            ) : (
              <span className="text-slate-300 text-base font-normal">
                上の input 欄にローマ字で打ってみてください…
              </span>
            )}
          </div>

          {/* Floating candidate pill */}
          <div className="rounded-2xl border border-slate-200/90 bg-slate-50/90 p-3 max-w-sm shadow-sm">
            <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-slate-200/80">
              <span className="font-mono text-[11px] font-medium text-sky-500 truncate">
                [{ctx}] Tab ➔ {evalRes.tabPreview}
              </span>
            </div>
            <div className="space-y-1">
              {list.map((c, i) => {
                const active = i === idx % Math.max(1, list.length);
                return (
                  <button
                    key={`${c}-${i}`}
                    type="button"
                    onClick={() => setIdx(i)}
                    className={`w-full text-left rounded-lg px-2.5 py-1 text-sm transition flex items-center gap-2 ${
                      active
                        ? "bg-sky-500 text-white font-semibold"
                        : "text-slate-600 hover:bg-sky-50"
                    }`}
                  >
                    <span className="font-mono text-[11px] opacity-80">
                      {active ? "▶" : " "} {i + 1}.
                    </span>
                    <span className="truncate">{c || "(empty)"}</span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Preset pills + Space/Tab controls */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5">
            {PRESETS.map((s) => (
              <button
                key={s.raw}
                type="button"
                onClick={() => { setRaw(s.raw); setIsTab(false); setIdx(0); }}
                className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                  raw === s.raw
                    ? "bg-sky-500 text-white"
                    : "bg-white text-slate-600 border border-sky-100 hover:border-sky-300"
                }`}
              >
                {s.label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setIdx((i) => (i + 1) % Math.max(1, list.length))}
              className="rounded-full bg-white border border-sky-200 px-3 py-1 text-[11px] font-mono text-slate-600 hover:bg-sky-50 transition"
            >
              Space
            </button>
            <button
              type="button"
              onClick={() => { setIsTab((t) => !t); setIdx(0); }}
              className={`rounded-full px-3 py-1 text-[11px] font-mono transition ${
                isTab
                  ? "bg-sky-500 text-white"
                  : "bg-sky-100 text-sky-700 hover:bg-sky-200"
              }`}
            >
              Tab 英語
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
