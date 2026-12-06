#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI (Task 18 - Nightly Teacher LLM Data Augmentation)
深夜00:00 32GBメモリ解放時にローカル大型教師LLM (MLX 14B/32B または llama.cpp GGUF) を起動し、
SQLite の `is_ai_mistake = 1` ログから文脈バリエーション例文を自動増殖して
夜間 SFT データセット (`data/train/nightly_replay_mixed_sft.jsonl`) へ統合する。
"""

import argparse
import gc
import json
import os
import re
import sqlite3
import time
import jaconv

DEFAULT_MLX_MODEL = os.environ.get("ONISHI_TEACHER_MLX_MODEL", "mlx-community/Qwen2.5-14B-Instruct-4bit")
GGUF_CANDIDATES = [
    os.environ.get("ONISHI_TEACHER_GGUF", ""),
    "models/qwen2.5-32b-instruct-q4_k_m.gguf",
    "models/qwen2.5-14b-instruct-q4_k_m.gguf",
    "models/qwen2.5-7b-instruct-q4_k_m.gguf",
    "models/qwen2.5-1.5b-instruct-q4_k_m.gguf",
]


class LocalTeacherBackend:
    """MLX (Apple Silicon 32GB最適) を優先し、未導入時は llama.cpp Metal GPU へ自動フォールバック"""

    def __init__(self, mlx_model: str = DEFAULT_MLX_MODEL, prefer_mlx: bool = True):
        self.backend_name = None
        self.mlx_model = None
        self.mlx_tokenizer = None
        self.llama = None

        if prefer_mlx:
            try:
                import mlx_lm  # noqa: F401
                from mlx_lm import load
                print(f"🧠 [Teacher LLM] MLX バックエンドを起動中: {mlx_model}")
                self.mlx_model, self.mlx_tokenizer = load(mlx_model)
                self.backend_name = f"MLX ({mlx_model})"
                return
            except Exception as e:
                print(f"ℹ️ [Teacher LLM] MLX 未導入またはロード不可 ({e}) -> llama.cpp Metal GPU へフォールバックします。")

        from llama_cpp import Llama
        gguf_path = next((p for p in GGUF_CANDIDATES if p and os.path.exists(p)), None)
        if not gguf_path:
            raise FileNotFoundError("教師LLM用の GGUF モデルが見つかりません。")
        print(f"🧠 [Teacher LLM] llama.cpp Metal GPU バックエンドを起動中: {gguf_path}")
        self.llama = Llama(model_path=gguf_path, n_gpu_layers=-1, n_ctx=2048, verbose=False)
        self.backend_name = f"llama.cpp ({os.path.basename(gguf_path)})"

    def generate(self, system_prompt: str, user_prompt: str, max_tokens: int = 512) -> str:
        if self.mlx_model is not None:
            from mlx_lm import generate
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
            prompt = self.mlx_tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            return generate(self.mlx_model, self.mlx_tokenizer, prompt=prompt, max_tokens=max_tokens, verbose=False)

        res = self.llama.create_chat_completion(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=max_tokens,
            temperature=0.6,
        )
        return res["choices"][0]["message"]["content"]

    def close(self):
        self.mlx_model = None
        self.mlx_tokenizer = None
        self.llama = None
        gc.collect()


def _extract_json_array(text: str) -> list:
    """LLM出力から JSON 配列を安全に抽出"""
    m = re.search(r"\[[\s\S]*\]", text)
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
        return arr if isinstance(arr, list) else []
    except Exception:
        return []


def _rule_based_context_variants(app_prefix: str, resolved_kana: str, target_output: str) -> list:
    """LLM出力が少ない場合の決定論的コンテキスト補完 (必ず品質を担保)"""
    contexts = {
        "DEV": [
            ("きのう", "をじっそうした", "を実装した"),
            ("ここで", "をつかう", "を使う"),
            ("つぎに", "をかくにんする", "を確認する"),
            ("まず", "をよぶ", "を呼ぶ"),
        ],
        "CHAT": [
            ("さっき", "をみてみた", "を見てみた"),
            ("とりあえず", "でためす", "で試す"),
            ("あとで", "をおくるね", "を送るね"),
        ],
        "MAIL": [
            ("いつもお世話になっております。", "のけん", "の件"),
            ("ご確認ありがとうございます。", "について", "について"),
        ],
    }
    rows = []
    for ctx, suf_kana, suf_out in contexts.get(app_prefix, contexts["CHAT"]):
        full_kana = resolved_kana + suf_kana
        full_out = target_output + suf_out
        kata = jaconv.hira2kata(full_kana)
        rows.append({
            "app_tag": app_prefix,
            "input_kana": full_kana,
            "output_text": full_out,
            "source": "rule_context",
            "zenz_prompt": f"\uEE04{app_prefix}\uEE02{ctx}\uEE00{kata}\uEE01{full_out}",
        })
    return rows


def augment_mistakes_with_teacher_llm(
    db_path: str = "logs/input_logs.sqlite3",
    nightly_sft_path: str = "data/train/nightly_replay_mixed_sft.jsonl",
    augmented_out_path: str = "data/train/teacher_augmented_sft.jsonl",
    samples_per_word: int = 8,
    max_mistakes: int = 20,
    prefer_mlx: bool = True,
) -> int:
    if not os.path.exists(db_path):
        print(f"⚠️ SQLite DB が見つかりません: {db_path}")
        return 0

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("""
        SELECT DISTINCT app_tag, resolved_kana, user_final_committed
        FROM input_logs
        WHERE is_ai_mistake = 1
          AND resolved_kana IS NOT NULL AND resolved_kana != ''
          AND user_final_committed IS NOT NULL AND user_final_committed != ''
        ORDER BY id DESC
        LIMIT ?
    """, (max_mistakes,))
    mistakes = cur.fetchall()
    conn.close()

    if not mistakes:
        print("ℹ️ 増殖対象の AI 負けログ (is_ai_mistake=1) がありません。スキップします。")
        return 0

    t0 = time.perf_counter()
    teacher = LocalTeacherBackend(prefer_mlx=prefer_mlx)
    print(f"✨ [Teacher LLM] {teacher.backend_name} で {len(mistakes)} 件の負けログから文脈バリエーションを増殖中...")

    sys_prompt = (
        "あなたは日本語・英語混在IMEの教師データ生成AIです。\n"
        "与えられた「アプリ種別」「入力かな」「正解出力」を含む自然な短い日本語例文を複数生成してください。\n"
        "必ず次のJSON配列形式のみを出力し、余計な説明は書かないでください:\n"
        '[{"context": "直前の文脈(5〜12文字)", "kana": "変換対象のひらがな読み", "output": "正解出力を含む変換結果"}]'
    )

    augmented = []
    for app_tag, resolved_kana, user_final in mistakes:
        app_prefix = (app_tag or "CHAT").split(":")[0]
        user_prompt = (
            f"アプリ種別: {app_prefix}\n"
            f"入力かな: {resolved_kana}\n"
            f"正解出力: {user_final}\n"
            f"条件: 「{user_final}」をそのまま含み、kana は必ずひらがなのみで {samples_per_word} 件生成してください。"
        )
        try:
            raw_out = teacher.generate(sys_prompt, user_prompt, max_tokens=512)
            items = _extract_json_array(raw_out)
        except Exception as e:
            print(f"   ⚠️ 生成スキップ ({resolved_kana}): {e}")
            items = []

        valid_count = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            ctx = str(item.get("context", "")).strip()
            kana = str(item.get("kana", "")).strip()
            out = str(item.get("output", "")).strip()
            # 品質ガード: 正解出力を含み、kanaが長すぎず日本語かなで構成されていること
            if not kana or not out or user_final not in out:
                continue
            if len(kana) > 60 or len(out) > 80:
                continue
            kata = jaconv.hira2kata(kana)
            prompt_str = (
                f"\uEE04{app_prefix}\uEE02{ctx}\uEE00{kata}\uEE01{out}"
                if ctx else f"\uEE04{app_prefix}\uEE00{kata}\uEE01{out}"
            )
            augmented.append({
                "app_tag": app_prefix,
                "input_kana": kana,
                "output_text": out,
                "source": teacher.backend_name,
                "zenz_prompt": prompt_str,
            })
            valid_count += 1

        # 決定論的コンテキストバリエーションも必ず補完
        rule_vars = _rule_based_context_variants(app_prefix, resolved_kana, user_final)
        augmented.extend(rule_vars)
        print(f"   ・[{app_prefix}] `{resolved_kana}` -> `{user_final}`: LLM生成 {valid_count}件 + 文脈補完 {len(rule_vars)}件")

    teacher.close()

    os.makedirs(os.path.dirname(augmented_out_path), exist_ok=True)
    with open(augmented_out_path, "w", encoding="utf-8") as f:
        for row in augmented:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    # 夜間 SFT データセットへ追記統合
    if os.path.exists(nightly_sft_path):
        with open(nightly_sft_path, "a", encoding="utf-8") as f:
            for row in augmented:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    elapsed = time.perf_counter() - t0
    print(f"✅ [Teacher LLM] 合計 {len(augmented)} 件の文脈バリエーションを増殖し `{nightly_sft_path}` に統合完了 ({elapsed:.1f}s)")
    return len(augmented)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="logs/input_logs.sqlite3")
    parser.add_argument("--samples-per-word", type=int, default=6)
    parser.add_argument("--no-mlx", action="store_true")
    args = parser.parse_args()
    augment_mistakes_with_teacher_llm(
        db_path=args.db,
        samples_per_word=args.samples_per_word,
        prefer_mlx=not args.no_mlx,
    )
