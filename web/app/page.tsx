import ImeSimulator from "@/components/ImeSimulator";
import { Github, ArrowUpRight } from "lucide-react";

const GITHUB_URL = "https://github.com/IRUMI163/IRUMIME";

export default function Home() {
  return (
    <div className="min-h-screen bg-white text-slate-900">
      {/* Minimal Header */}
      <header className="sticky top-0 z-20 bg-white/85 backdrop-blur-md border-b border-slate-100">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-9 items-center justify-center rounded-lg bg-sky-500 font-mono text-xs font-black text-white">
              IR
            </div>
            <span className="text-base font-bold tracking-tight">IRUMIME</span>
            <span className="hidden sm:inline-block rounded-full bg-sky-50 border border-sky-200/70 px-2 py-0.5 font-mono text-[10px] font-semibold text-sky-600">
              OSS · macOS
            </span>
          </div>
          <nav className="flex items-center gap-5 text-xs sm:text-sm font-medium text-slate-500">
            <a href="#bento" className="hover:text-sky-600 transition hidden sm:inline">できること</a>
            <a href="#pipeline" className="hover:text-sky-600 transition hidden sm:inline">仕組み</a>
            <a href="#install" className="hover:text-sky-600 transition">導入手順</a>
            <a
              href={GITHUB_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-sky-600 transition"
            >
              <Github className="w-3.5 h-3.5" />
              GitHub
            </a>
          </nav>
        </div>
      </header>

      <main>
        {/* Asymmetric Split Hero */}
        <section className="mx-auto max-w-6xl px-6 pt-14 pb-20 lg:pt-20 lg:pb-24">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 items-center">
            <div className="lg:col-span-5 space-y-6">
              <div className="inline-flex items-center gap-2 rounded-full bg-sky-50 border border-sky-200/80 px-3 py-1 text-xs font-medium text-sky-700">
                <span className="h-1.5 w-1.5 rounded-full bg-sky-500" />
                Open Source · macOS · Apple Silicon
              </div>

              <h1 className="text-4xl sm:text-5xl font-black tracking-tight text-slate-900 leading-[1.15]">
                英数とかなの
                <br />
                切り替えを、
                <span className="text-sky-500">なくす。</span>
              </h1>

              <p className="text-base text-slate-600 leading-relaxed">
                大西配列のための、軽やかで賢いローカルAI IME。
                <br />
                日本語も、英単語も、コードの変数名も、
                同じモードのまま指を止めずに打てます。
              </p>

              {/* GitHub & Quick Start CTA */}
              <div className="flex flex-wrap items-center gap-3 pt-1">
                <a
                  href={GITHUB_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-2 rounded-full bg-sky-500 px-5 py-2.5 text-sm font-semibold text-white shadow-md shadow-sky-200 hover:bg-sky-600 transition"
                >
                  <Github className="w-4 h-4" />
                  GitHub で見る
                </a>
                <a
                  href="#install"
                  className="inline-flex items-center gap-1.5 rounded-full border border-sky-200 bg-white px-5 py-2.5 text-sm font-semibold text-slate-700 hover:border-sky-400 hover:text-sky-700 transition"
                >
                  セットアップ
                </a>
              </div>

              {/* Cute minimal keycap row */}
              <div className="pt-2">
                <div className="text-[11px] font-mono text-slate-400 mb-2">
                  LEFT VOWELS · RIGHT CONSONANTS
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {["e", "i", "a", "o", "-"].map((k) => (
                    <span
                      key={k}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-sky-200 bg-sky-50 font-mono text-xs font-bold text-sky-700 shadow-[0_2px_0_0_#bae6fd]"
                    >
                      {k}
                    </span>
                  ))}
                  <span className="mx-1 text-slate-300">/</span>
                  {["k", "t", "n", "s", "h"].map((k) => (
                    <span
                      key={k}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white font-mono text-xs font-bold text-slate-700 shadow-[0_2px_0_0_#e2e8f0]"
                    >
                      {k}
                    </span>
                  ))}
                </div>
              </div>
            </div>

            <div className="lg:col-span-7">
              <ImeSimulator />
            </div>
          </div>
        </section>

        {/* Clean Visual Bento Grid */}
        <section id="bento" className="bg-[#F8FBFF] border-y border-sky-100/80 py-20">
          <div className="mx-auto max-w-6xl px-6">
            <div className="mb-12">
              <p className="font-mono text-xs text-sky-600 mb-2">FEATURES</p>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight">
                毎日のタイピングが、ちょっと気持ちよくなる工夫。
              </h2>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-6 gap-5">
              {/* Card 1 */}
              <div className="md:col-span-4 rounded-3xl bg-white border border-sky-100 p-7 flex flex-col justify-between">
                <div>
                  <span className="text-xs font-mono text-sky-600 bg-sky-50 px-2.5 py-1 rounded-full">
                    01 · Context Aware (60+ Apps)
                  </span>
                  <h3 className="mt-4 text-xl font-bold">開いているアプリで、言葉づかいが変わる。</h3>
                  <p className="mt-2 text-sm text-slate-600 leading-relaxed">
                    VS Code や Ghostty など 60 種以上の開発・チャットアプリを自動判別。同じ入力でも開発中は英字、チャットではカタカナに。
                  </p>
                </div>
                <div className="mt-6 grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="rounded-2xl bg-slate-50 border border-slate-200/70 p-4">
                    <div className="text-[11px] font-mono text-slate-400 mb-1">VS Code / Cursor / Terminal</div>
                    <div className="font-bold text-slate-900">refactoringしたアプリ</div>
                  </div>
                  <div className="rounded-2xl bg-sky-50/70 border border-sky-200/70 p-4">
                    <div className="text-[11px] font-mono text-sky-600 mb-1">Slack / Discord / Browser</div>
                    <div className="font-bold text-slate-900">リファクタリングしたアプリ</div>
                  </div>
                </div>
              </div>

              {/* Card 2 */}
              <div className="md:col-span-2 rounded-3xl bg-white border border-sky-100 p-7 flex flex-col justify-between">
                <div>
                  <span className="text-xs font-mono text-sky-600 bg-sky-50 px-2.5 py-1 rounded-full">
                    02 · Onishi Rollover
                  </span>
                  <h3 className="mt-4 text-xl font-bold">逆転タイポをそっと救済。</h3>
                  <p className="mt-2 text-sm text-slate-600 leading-relaxed">
                    正常な <code className="font-mono text-sky-600">aki</code> や促音 <code className="font-mono text-sky-600">atta</code> は壊さず、孤立子音だけ直します。
                  </p>
                </div>
                <div className="mt-6 rounded-2xl bg-[#F3F9FF] border border-sky-100 p-4 font-mono text-xs space-y-2">
                  <div className="flex justify-between">
                    <span className="text-slate-400">aktamatta</span>
                    <span className="font-bold text-sky-700">➔ 固まった</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-400">sih</span>
                    <span className="font-bold text-sky-700">➔ し</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-400">aki</span>
                    <span className="font-bold text-slate-700">➔ あき (保護)</span>
                  </div>
                </div>
              </div>

              {/* Card 3 */}
              <div className="md:col-span-3 rounded-3xl bg-white border border-sky-100 p-7 flex flex-col justify-between">
                <div>
                  <span className="text-xs font-mono text-sky-600 bg-sky-50 px-2.5 py-1 rounded-full">
                    03 · Tab English Axis
                  </span>
                  <h3 className="mt-4 text-xl font-bold">250ms 待つと英語が浮かぶ。Tab で確定。</h3>
                  <p className="mt-2 text-sm text-slate-600 leading-relaxed">
                    変数名の命名も、チャットの英文翻訳も、コピー＆ペーストなしでそのまま入力欄へ。
                  </p>
                </div>
                <div className="mt-6 rounded-2xl border border-sky-200 bg-sky-50/50 p-4 space-y-2">
                  <div className="flex items-center justify-between text-xs font-mono">
                    <span className="text-slate-500">ゆーざーあいでぃーをしゅとく</span>
                    <span className="rounded bg-white px-2 py-0.5 text-sky-600 border border-sky-200">Tab</span>
                  </div>
                  <div className="font-mono text-sm font-bold text-sky-700">
                    get_user_id / getUserId
                  </div>
                </div>
              </div>

              {/* Card 4 */}
              <div className="md:col-span-3 rounded-3xl bg-white border border-sky-100 p-7 flex flex-col justify-between">
                <div>
                  <span className="text-xs font-mono text-sky-600 bg-sky-50 px-2.5 py-1 rounded-full">
                    04 · Shift Pin & Privacy
                  </span>
                  <h3 className="mt-4 text-xl font-bold">Shift ひとつでひらがな固定。</h3>
                  <p className="mt-2 text-sm text-slate-600 leading-relaxed">
                    <code className="font-mono text-sky-600">Koto</code> は「こと」、<code className="font-mono text-sky-600">Python</code> や <code className="font-mono text-sky-600">ITkigyou</code> は英語のまま。APIキーやパスワード欄は自動で学習対象から除外します。
                  </p>
                </div>
                <div className="mt-6 flex flex-wrap gap-2 text-xs font-mono">
                  <span className="rounded-full bg-slate-100 px-3 py-1.5 text-slate-700">Koto ➔ こと</span>
                  <span className="rounded-full bg-sky-50 px-3 py-1.5 text-sky-700 border border-sky-200">ITkigyou ➔ IT企業</span>
                  <span className="rounded-full bg-emerald-50 px-3 py-1.5 text-emerald-700 border border-emerald-200">Secure Input 遮断</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Clean Horizontal Pipeline */}
        <section id="pipeline" className="mx-auto max-w-6xl px-6 py-20">
          <div className="mb-12">
            <p className="font-mono text-xs text-sky-600 mb-2">ARCHITECTURE</p>
            <h2 className="text-2xl sm:text-3xl font-bold tracking-tight">
              昼は 3層で速く、夜は眠っている間に賢くなる。
            </h2>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {[
              { tag: "Tier 0", ms: "0.01 ms", title: "368万語辞書", desc: "MARISA-Trie + SymSpell + 異体字 + 頻度コスト順" },
              { tag: "Tier 1", ms: "20 ms", title: "zenz 95M (Q8_0)", desc: "Metal GPU ライブ変換 + 18.7万件 SFT 学習済み" },
              { tag: "Tier 2", ms: "130 ms", title: "Qwen2.5-1.5B", desc: "250ms 停止時 & Tab 押下時のみ起動する英訳・変数名AI" },
              { tag: "00:00", ms: "Sleep", title: "自律睡眠学習", desc: "無操作15分で教師LLMが増殖し、翌朝モデルを自動更新" },
            ].map((item, i) => (
              <div key={item.tag} className="rounded-3xl border border-slate-200/80 bg-white p-6">
                <div className="flex items-center justify-between text-xs font-mono mb-4">
                  <span className="text-sky-600 font-bold">{item.tag}</span>
                  <span className="text-slate-400">{item.ms}</span>
                </div>
                <div className="text-xs font-mono text-slate-300 mb-1">0{i + 1}</div>
                <h3 className="text-base font-bold text-slate-900 mb-2">{item.title}</h3>
                <p className="text-xs text-slate-600 leading-relaxed">{item.desc}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Quick Start (GitHub OSS) */}
        <section id="install" className="border-t border-slate-100 bg-[#F8FBFF] py-20">
          <div className="mx-auto max-w-6xl px-6 grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
            <div className="lg:col-span-5 space-y-3">
              <p className="font-mono text-xs text-sky-600">QUICK START</p>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight">
                3コマンドで、あなたの Mac に。
              </h2>
              <p className="text-sm text-slate-600 leading-relaxed">
                リポジトリをクローンして辞書・IMEアプリをビルドし、入力ソースから「IRUMIME」を選ぶだけです。
              </p>
            </div>

            <div className="lg:col-span-7 rounded-3xl border border-sky-200/80 bg-white p-6 shadow-sm">
              <pre className="overflow-x-auto font-mono text-xs sm:text-sm text-slate-700 leading-relaxed">
{`# 1. Clone & setup Python env
git clone https://github.com/IRUMI163/IRUMIME.git && cd IRUMIME
python3 -m venv .venv && source .venv/bin/activate

# 2. Build 3.68M-key MARISA-Trie & macOS InputMethodKit app
python3 scripts/build_million_marisa_trie.py
bash scripts/build_macos_ime_app.sh

# 3. Start background Metal GPU daemon (LaunchAgent)
python3 scripts/onishi_ime_daemon.py --install-launchagent`}
              </pre>
            </div>
          </div>
        </section>

        {/* Minimal Numbers Strip */}
        <section className="border-t border-sky-100 bg-white py-14">
          <div className="mx-auto max-w-6xl px-6 grid grid-cols-2 md:grid-cols-4 gap-8">
            {[
              { n: "3,702,676", l: "統合辞書エントリ" },
              { n: "32.3 MB", l: "圧縮済みトライ木サイズ" },
              { n: "187,380", l: "Colab GPU SFT データ" },
              { n: "20,000", l: "忘却防止リプレイバッファ" },
            ].map((s) => (
              <div key={s.l}>
                <div className="font-mono text-2xl sm:text-3xl font-black text-slate-900 tabular-nums">
                  {s.n}
                </div>
                <div className="mt-1 text-xs text-slate-500">{s.l}</div>
              </div>
            ))}
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-100 bg-[#F8FBFF] py-10">
        <div className="mx-auto max-w-6xl px-6 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-slate-500">
          <div className="flex items-center gap-2">
            <span className="inline-flex h-5 w-6 items-center justify-center rounded bg-sky-500 font-mono text-[10px] font-black text-white">
              IR
            </span>
            <span>IRUMIME — Open Source AI IME for macOS</span>
          </div>

          <a
            href="https://irumi.irumination.com/"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 font-medium text-slate-600 hover:text-sky-600 transition"
          >
            Developed by <span className="font-bold text-sky-600">IRUMI</span>
            <ArrowUpRight className="w-3.5 h-3.5" />
          </a>
        </div>
      </footer>
    </div>
  );
}
