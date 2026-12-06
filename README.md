# IRUMIME

**英数 / かな切替をなくす、大西配列 × 3層ローカルAI 次世代モードレス macOS IME**

🌐 **公式サイト・ライブシミュレーター:** [https://irumime.vercel.app/](https://irumime.vercel.app/)

IRUMIME は、大西配列の高速打鍵を救済する **Tier 0（368万語 `MARISA-Trie` + ロールオーバー補正）**、Apple Silicon Metal GPU 上で動作する **Tier 1（`zenz` 95M 文字単位ニューラル変換）**、オンデマンドで変数名生成・日本語→英語SVO翻訳を行う **Tier 2（`Qwen2.5-1.5B`）** を統合した macOS `InputMethodKit` ベースのオープンソース AI IME です。

---

## 主な特徴

- **完全モードレス（英数 / かな切替不要）**
  - 英語タイポ（`fucntion` → `function`、`defualt` → `default`）やカタカナ空耳（`でふぁうると` → `default`、`あーちべ` → `archive`）を自動判別。
- **大西配列 音節破綻ロールオーバー補正**
  - 正常な `aki` や促音 `atta`（`aktamatta` → `固まった`）を保護しつつ、孤立子音（`akt` / `sih`）のみ自動救済。
- **60種以上のアプリ別コンテキスト自動判定（0.00ms キャッシュ）**
  - VS Code / Cursor / Antigravity / Ghostty 等（`DEV`）では英単語・自作変数名を保護し、`Tab` を IDE 補完へスルーパス。
  - Slack / ブラウザ等（`CHAT`）では自然な日本語・カタカナを優先（メニューバーから手動で `自動 / 通常(CHAT)固定 / 開発(DEV)固定` の切替も可能）。
- **3段階 Shift ひらがなピン留め & 英語略語保護**
  - `きのういったKoto`（`KOto`）でひらがな固定しつつ、`Python` や `ITkigyou`（`IT企業`）は英語・略語として保護。
- **`Tab` 1キー英語軸 & 250ms プレビュー**
  - 入力停止 250ms で候補ウィンドウ最上部に英語/変数名プレビューを表示。`Tab` で `snake_case` / `camelCase` や日本語(SOV)→英語(SVO)翻訳へ切替。
- **即時オンライン学習 + 深夜 00:00 自律睡眠学習**
  - 確定時の即時選好学習に加え、毎晩 00:00（`IOHIDSystem` 無操作15分以上確認）にローカル教師 LLM で文脈増殖し、2万件リプレイバッファ混合 SFT → GGUF 化 → `SIGHUP` 無停止ホットスワップを実行。
- **プライバシー保護**
  - `IsSecureEventInputEnabled()` およびシャノン・エントロピーフィルタにより、パスワード欄や API キーは推論・ログ保存から自動遮断。

---

## 3層アーキテクチャ

| Tier | コンポーネント | レイテンシ | 役割 |
| :--- | :--- | :--- | :--- |
| **Client** | Swift `InputMethodKit` (`IRUMIME.app`) | `0.08 ms` (IPC) | カスタム候補ウィンドウ、ユーザー辞書登録UI、全角記号/半角数字制御 |
| **Tier 0** | `MARISA-Trie` (368万キー / 32.3MB) + SymSpell | `0.01 〜 0.3 ms` | Mozc 108万語(コスト順) + dwyl 37万語 + CMUdict 13.5万語 + 異体字 + 自作コード保護 |
| **Tier 1** | `zenz-v3.1-small` (95M, Metal GPU `Q8_0`/`Q5_K_M`) | `20 〜 52 ms` | 文字/バイト単位 GPT-2 による日英モードレスかな漢字変換 |
| **Tier 2** | `Qwen2.5-1.5B-Instruct` (`Q4_K_M`) | `87 〜 175 ms` | 250ms デバウンス & `Tab` 押下時のみ起動する変数名生成・SVO英訳 |

---

## クイックスタート (macOS / Apple Silicon)

### 1. リポジトリのクローン & Python 環境構築
```bash
git clone https://github.com/IRUMI163/IRUMIME.git
cd IRUMIME
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. モデルの配置
`models/` ディレクトリに以下を配置（または `colab/run_ultimate_onishi_pipeline.py` で自前ビルド）してください：
- Tier 1: `models/zenz-onishi-Q8_0.gguf`（または `models/ggml-model-Q5_K_M.gguf`）
- Tier 2: `models/qwen2.5-1.5b-instruct-q4_k_m.gguf`

### 3. 368万語 `MARISA-Trie` 辞書 & `IRUMIME.app` のビルド
```bash
# 368万キーの圧縮辞書 (data/dicts/onishi_million.marisa) をビルド
python3 scripts/build_million_marisa_trie.py

# Swift InputMethodKit アプリをビルド & ~/Library/Input Methods/IRUMIME.app へインストール
bash scripts/build_macos_ime_app.sh
```

### 4. バックグラウンド推論デーモンの起動（LaunchAgent 常駐）
```bash
python3 scripts/onishi_ime_daemon.py --install-launchagent
launchctl load ~/Library/LaunchAgents/com.irumi.onishi-ai.daemon.plist
```

### 5. macOS の入力ソースに追加
**システム設定 ＞ キーボード ＞ 入力ソース ＞ 編集… ＞「＋」** から **日本語 ＞ `IRUMIME`** を追加して切り替えます。

---

## ユーザー辞書

メニューバーの **IRUMIME ＞ ユーザー辞書を登録 / 編集...** から GUI で登録できるほか、CLI からも即時反映できます：
```bash
cp data/dicts/user_dictionary.example.json data/dicts/user_dictionary.json
python3 scripts/user_dict.py add おにし 大西配列
```

---

## Web サイト（`web/`）

`web/` に Vercel デプロイ前提の Next.js（App Router + Tailwind CSS v4）紹介サイト＆ライブシミュレーターを同梱しています：
```bash
cd web && npm install && npm run dev
```

---

## ライセンス・権利表記

- 本リポジトリのソースコードは **MIT License**（[LICENSE](LICENSE)）の下で公開されています。
- 依存モデル・辞書・ライブラリのライセンスについては [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) をご参照ください。

---

Developed by [IRUMI](https://irumi.irumination.com/)
