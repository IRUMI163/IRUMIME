"use client";

import React, { useState } from "react";

type AppCtx = "CHAT" | "DEV";

interface Sample {
  id: string;
  chip: string;
  raw: string;
  devOut: string;
  chatOut: string;
  tabEn: string;
  tabList: string[];
  devList: string[];
  chatList: string[];
  ms: string;
}

const SAMPLES: Sample[] = [
  {
    id: "light",
    chip: "ライト系にしたい",
    raw: "らいとけいのでざいんにしてほしい",
    devOut: "ライト系のデザインにしてほしい",
    chatOut: "ライト系のデザインにしてほしい",
    tabEn: "I would like a light-themed design.",
    tabList: ["I would like a light-themed design.", "Make it a light theme, please."],
    devList: ["ライト系のデザインにしてほしい", "ライトけいのデザインにしてほしい"],
    chatList: ["ライト系のデザインにしてほしい", "ライトけいのデザインにしてほしい"],
    ms: "129ms",
  },
  {
    id: "refactor",
    chip: "りふぁくたりんぐ",
    raw: "りふぁくたりんぐしたあぷり",
    devOut: "refactoringしたアプリ",
    chatOut: "リファクタリングしたアプリ",
    tabEn: "refactored_app / refactoredApp",
    tabList: ["refactored_app", "refactoredApp", "RefactoredApp"],
    devList: ["refactoringしたアプリ", "リファクタリングしたアプリ"],
    chatList: ["リファクタリングしたアプリ", "refactoringしたアプリ"],
    ms: "22ms",
  },
  {
    id: "aktamatta",
    chip: "aktamatta",
    raw: "aktamatta",
    devOut: "固まった",
    chatOut: "固まった",
    tabEn: "got stuck / froze",
    tabList: ["got stuck", "froze", "solidified"],
    devList: ["固まった", "かたまった", "カタマッタ"],
    chatList: ["固まった", "かたまった", "カタマッタ"],
    ms: "41ms",
  },
  {
    id: "default",
    chip: "でふぁうると",
    raw: "でふぁうると",
    devOut: "default",
    chatOut: "デフォルト",
    tabEn: "default / Default / DEFAULT",
    tabList: ["default", "Default", "DEFAULT"],
    devList: ["default", "デフォルト", "でふぁうると"],
    chatList: ["デフォルト", "default", "でふぁうると"],
    ms: "0.2ms",
  },
  {
    id: "koto",
    chip: "きのういったKoto",
    raw: "きのういったKoto",
    devOut: "昨日言ったこと",
    chatOut: "昨日言ったこと",
    tabEn: "what I said yesterday",
    tabList: ["what I said yesterday", "things_said_yesterday"],
    devList: ["昨日言ったこと", "昨日言った事"],
    chatList: ["昨日言ったこと", "昨日言った事"],
    ms: "28ms",
  },
];

export default function ImeSimulator() {
  const [ctx, setCtx] = useState<AppCtx>("CHAT");
  const [id, setId] = useState<string>("light");
  const [isTab, setIsTab] = useState<boolean>(false);
  const [idx, setIdx] = useState<number>(0);

  const cur = SAMPLES.find((s) => s.id === id) ?? SAMPLES[0];
  const list = isTab ? cur.tabList : ctx === "DEV" ? cur.devList : cur.chatList;
  const display = list[idx % list.length] ?? cur.chatOut;

  return (
    <div className="relative">
      {/* Soft sky-blue card frame */}
      <div className="rounded-[28px] border border-sky-200/90 bg-[#F3F9FF] p-4 sm:p-6 shadow-[0_20px_50px_-20px_rgba(14,165,233,0.22)]">
        {/* Top bar */}
        <div className="flex items-center justify-between gap-3 mb-4">
          <div className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-sky-300" />
            <span className="h-2.5 w-2.5 rounded-full bg-sky-200" />
            <span className="h-2.5 w-2.5 rounded-full bg-slate-200" />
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
          <div className="flex items-center justify-between text-[11px] font-mono text-slate-400 mb-3">
            <span>input: {cur.raw}</span>
            <span className="text-sky-500 font-semibold">{cur.ms}</span>
          </div>

          {/* Marked text */}
          <div className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight mb-4">
            <span className="border-b-2 border-sky-400 pb-0.5">{display}</span>
            <span className="inline-block w-0.5 h-6 bg-sky-500 ml-0.5 align-middle animate-pulse" />
          </div>

          {/* Floating candidate pill — inspired directly by user's screenshot */}
          <div className="rounded-2xl border border-slate-200/90 bg-slate-50/90 p-3 max-w-sm shadow-sm">
            <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-slate-200/80">
              <span className="font-mono text-[11px] font-medium text-sky-500 truncate">
                [{ctx}] Tab ➔ {cur.tabEn}
              </span>
            </div>
            <div className="space-y-1">
              {list.map((c, i) => {
                const active = i === idx % list.length;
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
                    <span className="truncate">{c}</span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Preset pills + Space/Tab controls */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5">
            {SAMPLES.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => { setId(s.id); setIsTab(false); setIdx(0); }}
                className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                  s.id === id
                    ? "bg-sky-500 text-white"
                    : "bg-white text-slate-600 border border-sky-100 hover:border-sky-300"
                }`}
              >
                {s.chip}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setIdx((i) => (i + 1) % list.length)}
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
