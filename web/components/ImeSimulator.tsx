"use client";

import React, { useState, useMemo, useEffect } from "react";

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
  tsu: "つ", ltu: "っ", xtu: "っ", ltsu: "っ", xtsu: "っ",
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
      if (VOWELS.has(nextC)) { i += 1; continue; }
      if (nextC && VALID_CLUSTERS.has(c2 + nextC)) { i += 1; continue; }
      if (c2 === nextC && (VOWELS.has(nextC2) || VALID_CLUSTERS.has(nextC + nextC2))) { i += 1; continue; }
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
  const s = rawInput.toLowerCase().replace(/nn([yaiueo])/g, "n'$1");
  let out = "";
  let i = 0;
  while (i < s.length) {
    const s4 = s.slice(i, i + 4);
    if (ROMAJI_TABLE[s4]) { out += ROMAJI_TABLE[s4]; i += 4; continue; }
    const s3 = s.slice(i, i + 3);
    if (ROMAJI_TABLE[s3]) { out += ROMAJI_TABLE[s3]; i += 3; continue; }
    const s2 = s.slice(i, i + 2);
    if (ROMAJI_TABLE[s2]) { out += ROMAJI_TABLE[s2]; i += 2; continue; }
    if (i + 1 < s.length && s[i] === s[i + 1] && CONSONANTS.has(s[i]) && s[i] !== "n") {
      out += "っ"; i += 1; continue;
    }
    if (s[i] === "n" && (i + 1 === s.length || (!VOWELS.has(s[i + 1]) && s[i + 1] !== "y" && s[i + 1] !== "'"))) {
      out += "ん"; i += 1; continue;
    }
    const s1 = s[i];
    if (ROMAJI_TABLE[s1]) { out += ROMAJI_TABLE[s1]; i += 1; continue; }
    out += s1; i += 1;
  }
  return out;
}

function toKatakana(hira: string): string {
  return hira.replace(/[\u3041-\u3096]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) + 0x60));
}

interface Tier0Seg {
  kind: "PIN" | "ASCII" | "KANA";
  text: string;
}

function runTier0(rawInput: string, ctx: AppCtx) {
  if (!rawInput) {
    return { directCands: null as string[] | null, segs: [] as Tier0Seg[], kanaFull: "", tabHint: "英字(ABC)のまま打つとリアルタイム変換されます", ms: "0.0ms" };
  }
  const low = rawInput.toLowerCase();
  if (ctx === "DEV" && (CODE_FIRST_WORDS.has(low) || rawInput.includes("_"))) {
    return { directCands: [rawInput], segs: [], kanaFull: rawInput, tabHint: `${rawInput} (IDE補完へスルーパス)`, ms: "0.03ms" };
  }
  if (TYPO_MAP[low]) {
    const fixed = TYPO_MAP[low];
    return { directCands: [fixed, fixed.toUpperCase()], segs: [], kanaFull: fixed, tabHint: `${fixed} (SymSpell補正)`, ms: "0.08ms" };
  }

  const tokenRe =
    /[A-Z]{3,}(?=[a-z]|[^a-zA-Z]|$)|(?:[AEIOU][A-Z]|[BCDFGHJKLMNPQRSTVWXYZ]{2})(?=[a-z-]|[^a-zA-Z]|$)|[BCDFGHJKLMNPQRSTVWXYZ][AEIOU][a-z]+|[A-Z][a-z]+|[a-z-]+|[A-Z]+|[^a-zA-Z-]+/g;
  const tokens = rawInput.match(tokenRe) ?? [rawInput];

  const segs: Tier0Seg[] = [];
  let kanaFull = "";

  for (const tok of tokens) {
    if (/^[A-Z]{2,}$/.test(tok)) {
      segs.push({ kind: "ASCII", text: tok });
      kanaFull += tok;
    } else if (/^[A-Z]{1,2}[a-z]+$/.test(tok)) {
      if (CODE_FIRST_WORDS.has(tok.toLowerCase()) || /^(py|sw|th|gr)/i.test(tok)) {
        segs.push({ kind: "ASCII", text: tok });
        kanaFull += tok;
      } else {
        const hira = romajiToHiragana(tok.toLowerCase());
        segs.push({ kind: "PIN", text: hira });
        kanaFull += hira;
      }
    } else if (/^[a-z-]+$/.test(tok)) {
      const fixed = fixOnishiRollover(tok);
      const hira = romajiToHiragana(fixed);
      segs.push({ kind: "KANA", text: hira });
      kanaFull += hira;
    } else {
      segs.push({ kind: "KANA", text: tok });
      kanaFull += tok;
    }
  }

  if (SORAMIMI_MAP[kanaFull]) {
    const e = SORAMIMI_MAP[kanaFull];
    return {
      directCands: ctx === "DEV" ? [e.dev, e.chat, kanaFull] : [e.chat, e.dev, kanaFull],
      segs,
      kanaFull,
      tabHint: e.tab[0] ?? e.dev,
      ms: "0.2ms",
    };
  }

  return { directCands: null, segs, kanaFull, tabHint: "Spaceで候補送り · 漢字変換デモ", ms: "18ms" };
}

const PUNCT_MAP: Record<string, string> = {
  "?": "？", "!": "！", ",": "、", ".": "。", "[": "「", "]": "」", "(": "（", ")": "）",
};

export default function ImeSimulator() {
  const [ctx, setCtx] = useState<AppCtx>("CHAT");
  const [raw, setRaw] = useState<string>("");
  const [idx, setIdx] = useState<number>(0);
  const [apiCands, setApiCands] = useState<string[]>([]);

  const tier0 = useMemo(() => runTier0(raw, ctx), [raw, ctx]);

  useEffect(() => {
    if (!raw || tier0.directCands) {
      setApiCands([]);
      return;
    }

    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        // Convert only KANA segments via /api/convert while keeping PIN/ASCII/DEV-soramimi intact
        const parts = await Promise.all(
          tier0.segs.map(async (seg) => {
            if (seg.kind !== "KANA") return [seg.text];
            let s = seg.text;
            for (const [k, v] of Object.entries(SORAMIMI_MAP)) {
              if (s.includes(k)) {
                s = s.split(k).join(ctx === "DEV" ? v.dev : v.chat);
              }
            }
            if (!/[\u3041-\u3096]/.test(s)) return [s];
            const res = await fetch(`/api/convert?text=${encodeURIComponent(s)}`, { signal: controller.signal });
            if (!res.ok) return [s];
            const data = (await res.json()) as { candidates?: string[] };
            return data.candidates && data.candidates.length > 0 ? data.candidates : [s];
          })
        );

        const top1 = parts.map((p) => p[0]).join("");
        const cands = new Set<string>([top1]);
        for (let i = 0; i < parts.length; i++) {
          for (let j = 1; j < parts[i].length; j++) {
            cands.add(parts.map((p, k) => (k === i ? p[j] : p[0])).join(""));
          }
        }
        cands.add(tier0.kanaFull);
        cands.add(toKatakana(tier0.kanaFull));
        setApiCands(Array.from(cands).filter(Boolean).slice(0, 6));
      } catch {
        // ignore abort
      }
    }, 120);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [raw, ctx, tier0]);

  const list = tier0.directCands ?? (apiCands.length > 0 ? apiCands : [tier0.kanaFull || ""]);
  const display = list[idx % Math.max(1, list.length)] ?? "";

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === " ") {
      e.preventDefault();
      if (list.length > 1) setIdx((i) => (i + 1) % list.length);
    } else if (e.key === "Escape") {
      e.preventDefault();
      setRaw("");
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
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
          <div className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full bg-sky-400" />
            <span className="h-2.5 w-2.5 rounded-full bg-sky-200" />
            <span className="h-2.5 w-2.5 rounded-full bg-slate-200" />
            <span className="ml-1 text-[11px] font-medium text-sky-700">
              ※英字（ABC）入力のまま打ってください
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
          <div className="flex items-center justify-between gap-2 rounded-xl border border-sky-200 bg-sky-50/40 px-3.5 py-2.5 mb-4 focus-within:border-sky-400 focus-within:bg-white transition">
            <div className="flex items-center gap-2.5 flex-1 min-w-0">
              <span className="text-xs font-bold text-sky-600 shrink-0">入力</span>
              <input
                type="text"
                value={raw}
                onChange={(e) => { setRaw(e.target.value); setIdx(0); }}
                onKeyDown={handleKeyDown}
                spellCheck={false}
                autoComplete="off"
                autoCorrect="off"
                autoCapitalize="off"
                placeholder="英字(ABC)のままローマ字を入力 (例: kyouhadou?)"
                aria-label="IRUMIME ライブ入力テスト"
                className="w-full bg-transparent font-mono text-sm text-slate-800 placeholder:text-slate-400 focus:outline-none"
              />
            </div>
            <div className="flex items-center gap-2 shrink-0">
              {raw && (
                <button
                  type="button"
                  onClick={() => { setRaw(""); setIdx(0); }}
                  className="text-[11px] font-mono text-slate-400 hover:text-slate-600"
                >
                  クリア
                </button>
              )}
              <span className="text-[11px] font-mono text-sky-500 font-semibold">{tier0.ms}</span>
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
                ここに変換結果がリアルタイムで表示されます
              </span>
            )}
          </div>

          {/* Floating candidate pill */}
          <div className="rounded-2xl border border-slate-200/90 bg-slate-50/90 p-3 max-w-sm shadow-sm">
            <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-slate-200/80">
              <span className="font-mono text-[11px] font-medium text-sky-500 truncate">
                [{ctx}] {tier0.tabHint}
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

        {/* Bottom controls */}
        <div className="mt-4 space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-mono text-slate-400">
              Web体験版（Tier 0ロジック再現）
            </span>
            <button
              type="button"
              onClick={() => setIdx((i) => (i + 1) % Math.max(1, list.length))}
              className="rounded-full bg-white border border-sky-200 px-3.5 py-1 text-[11px] font-mono text-slate-600 hover:bg-sky-50 transition"
            >
              Space（次の候補）
            </button>
          </div>
          <p className="text-[11px] text-slate-400 leading-relaxed">
            ※Web上の簡易デモのため、実際のローカルAI（368万語MARISA-Trie / zenz 95M / Qwen2.5-1.5B英訳）とは変換精度や挙動が一部異なります。
          </p>
        </div>
      </div>
    </div>
  );
}
