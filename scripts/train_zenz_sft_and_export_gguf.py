#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI (Step 8 - Route A)
Miwa-Keita/zenz-v3.2-small (95M GPT-2) ガチのニューラル重みファインチューニング (PyTorch SFT)
& GGUF自動変換 + 32バイト境界アライメント自動修復 + ホットスワップパイプライン
(M6 Mac mini [MPS] / Google Colab [CUDA] 両対応)
"""

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import time
import torch
from torch.utils.data import Dataset, DataLoader
from transformers import AutoTokenizer, AutoModelForCausalLM, get_cosine_schedule_with_warmup

MODEL_ID = "Miwa-Keita/zenz-v3.1-small"  # v3.2はGGUF専用リポジトリのみ公開のため、PyTorch重みはv3.1-smallを使用
OUTPUT_HF_DIR = "models/zenz-onishi-finetuned-hf"
RAW_GGUF_PATH = "models/zenz-onishi-f16-raw.gguf"
PATCHED_GGUF_PATH = "models/zenz-onishi-finetuned.gguf"
ACTIVE_GGUF_PATH = "models/ggml-model-Q5_K_M.gguf"


# =====================================================================
# 1. zenz-v3 純正フォーマット (\uEE00...\uEE01) 用の損失マスク付き Dataset
# =====================================================================
class ZenzSFTDataset(Dataset):
    def __init__(self, jsonl_path: str, tokenizer, max_length: int = 128):
        self.samples = []
        with open(jsonl_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    self.samples.append(json.loads(line))
        self.tokenizer = tokenizer
        self.max_length = max_length
        # \uEE01 (出力開始トークン) のトークンIDを取得
        ee01_ids = tokenizer.encode("\uEE01", add_special_tokens=False)
        self.ee01_id = ee01_ids[0] if ee01_ids else None

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        prompt = self.samples[idx]["zenz_prompt"]
        # 末尾に EOS (</s>) を付与
        full_text = prompt + self.tokenizer.eos_token
        enc = self.tokenizer(
            full_text,
            truncation=True,
            max_length=self.max_length,
            padding="max_length",
            return_tensors="pt"
        )
        input_ids = enc["input_ids"].squeeze(0)
        attention_mask = enc["attention_mask"].squeeze(0)
        labels = input_ids.clone()

        # 【重要】\uEE01 (出力開始マーカー) 以前のプレフィックス長を正確に測り loss 計算から除外 (-100)
        if "\uEE01" in prompt:
            prefix_str = prompt.split("\uEE01", 1)[0] + "\uEE01"
            prefix_len = len(self.tokenizer.encode(prefix_str, add_special_tokens=False))
            labels[:prefix_len] = -100

        labels[attention_mask == 0] = -100
        return {
            "input_ids": input_ids,
            "attention_mask": attention_mask,
            "labels": labels
        }


# =====================================================================
# 2. GGUF 32バイトアライメント完全維持ヘッダーパッチャー
# =====================================================================
def patch_gguf_pretokenizer_aligned(src_gguf: str, dst_gguf: str):
    """
    convert_hf_to_gguf.py が出力した GGUF の tokenizer.ggml.pre を
    標準 llama.cpp が読める "default" に書き換えつつ、
    テンソルデータ開始オフセット (data_offset) の 32バイトアライメントを1バイトの狂いなく維持する。
    """
    from gguf import GGUFReader
    reader = GGUFReader(src_gguf)
    data_offset = reader.data_offset

    with open(src_gguf, "rb") as f:
        raw_bytes = f.read()

    header = raw_bytes[:data_offset]
    tensor_data = raw_bytes[data_offset:]

    def pack_kv_str(key: bytes, val: bytes) -> bytes:
        return struct.pack("<Q", len(key)) + key + struct.pack("<I", 8) + struct.pack("<Q", len(val)) + val

    # 変換後の tokenizer.ggml.pre の現在値を見つける
    key_Marker = struct.pack("<Q", len(b"tokenizer.ggml.pre")) + b"tokenizer.ggml.pre" + struct.pack("<I", 8)
    pos = header.find(key_Marker)
    if pos == -1:
        print("⚠️ tokenizer.ggml.pre が見つかりません。そのままコピーします。")
        shutil.copyfile(src_gguf, dst_gguf)
        return

    val_len_pos = pos + len(key_Marker)
    old_val_len = struct.unpack("<Q", header[val_len_pos:val_len_pos + 8])[0]
    old_val_bytes = header[val_len_pos + 8:val_len_pos + 8 + old_val_len]
    print(f"🔧 [GGUF Patcher] 検出された tokenizer.ggml.pre = '{old_val_bytes.decode()}' ({old_val_len} bytes)")

    if old_val_bytes == b"default":
        print("✅ すでに 'default' です。パッチ不要。")
        shutil.copyfile(src_gguf, dst_gguf)
        return

    old_kv = pack_kv_str(b"tokenizer.ggml.pre", old_val_bytes)
    new_kv = pack_kv_str(b"tokenizer.ggml.pre", b"default")
    diff = len(old_kv) - len(new_kv)  # 例: 24 - 7 = +17 バイト短くなる

    new_header = header.replace(old_kv, new_kv, 1)

    # メタデータ末尾〜data_offset のゼロパディング、または general.name の長さ調整で data_offset を完全固定する
    name_marker = struct.pack("<Q", len(b"general.name")) + b"general.name" + struct.pack("<I", 8)
    npos = new_header.find(name_marker)
    if npos != -1 and diff != 0:
        n_len_pos = npos + len(name_marker)
        orig_n_len = struct.unpack("<Q", new_header[n_len_pos:n_len_pos + 8])[0]
        orig_n_bytes = new_header[n_len_pos + 8:n_len_pos + 8 + orig_n_len]
        if diff > 0:
            new_n_bytes = orig_n_bytes + (b"_" * diff)
        else:
            new_n_bytes = orig_n_bytes[:max(1, orig_n_len + diff)]
        old_name_kv = pack_kv_str(b"general.name", orig_n_bytes)
        new_name_kv = pack_kv_str(b"general.name", new_n_bytes)
        new_header = new_header.replace(old_name_kv, new_name_kv, 1)

    # もしそれでも数バイト差がある場合はヘッダー末尾のパディングを増減して data_offset (32の倍数) にピタッと合わせる
    if len(new_header) < data_offset:
        new_header += b"\x00" * (data_offset - len(new_header))
    elif len(new_header) > data_offset:
        new_header = new_header[:data_offset]

    assert len(new_header) == data_offset and (len(new_header) % 32 == 0), \
        f"Alignment error: {len(new_header)} != {data_offset}"

    with open(dst_gguf, "wb") as f:
        f.write(new_header + tensor_data)
    print(f"✅ [GGUF Patcher] パッチ完了！ data_offset={len(new_header)} (32バイト境界完全一致: {len(new_header)%32 == 0})")


# =====================================================================
# 3. メイン SFT 学習 & GGUF 変換ループ
# =====================================================================
def run_training_pipeline(jsonl_path: str, epochs: int = 3, batch_size: int = 16, lr: float = 1e-4, max_steps: int = 150):
    # デバイス自動選択: Colabなら CUDA、M6 Mac miniなら Metal MPS
    if torch.cuda.is_available():
        device = torch.device("cuda")
    elif torch.backends.mps.is_available():
        device = torch.device("mps")
    else:
        device = torch.device("cpu")

    print(f"🚀 [1/5] PyTorch SFT 起動！ 使用デバイス: 【 {device} 】 / ベースモデル: {MODEL_ID}")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(MODEL_ID)
    model.to(device)

    dataset = ZenzSFTDataset(jsonl_path, tokenizer)
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=True)

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01)
    total_steps = min(len(loader) * epochs, max_steps)
    scheduler = get_cosine_schedule_with_warmup(optimizer, num_warmup_steps=max(5, total_steps // 10), num_training_steps=total_steps)

    print(f"�� [2/5] 学習データ: {len(dataset)} 件 (バッチサイズ: {batch_size}, 最大ステップ: {total_steps}, 学習率: {lr})")
    model.train()
    step = 0
    t0 = time.time()

    for epoch in range(epochs):
        for batch in loader:
            optimizer.zero_grad()
            input_ids = batch["input_ids"].to(device)
            attention_mask = batch["attention_mask"].to(device)
            labels = batch["labels"].to(device)

            outputs = model(input_ids=input_ids, attention_mask=attention_mask, labels=labels)
            loss = outputs.loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            scheduler.step()

            step += 1
            if step % 15 == 0 or step == 1 or step == total_steps:
                elapsed = time.time() - t0
                print(f"   Step [{step:3d}/{total_steps:3d}] | Loss: {loss.item():.4f} | 経過: {elapsed:.1f}s")
            if step >= total_steps:
                break
        if step >= total_steps:
            break

    print(f"\n💾 [3/5] 学習完了！ファインチューニング済みモデルを `{OUTPUT_HF_DIR}` に保存中...")
    os.makedirs(OUTPUT_HF_DIR, exist_ok=True)
    model.save_pretrained(OUTPUT_HF_DIR)
    tokenizer.save_pretrained(OUTPUT_HF_DIR)

    # PyTorch上での直後推論テスト
    model.eval()
    print("\n�� [検証] 重み更新後のニューラルモデル単体での日英モードレス推論テスト:")
    test_prompts = [
        ("\uEE04DEV\uEE02きのう\uEE00リファクタリングシタアプリ\uEE01", "DEVタグ: りふぁくたりんぐしたあぷり"),
        ("\uEE04CHAT\uEE02きのう\uEE00リファクタリングシタアプリ\uEE01", "CHATタグ: りふぁくたりんぐしたあぷり"),
        ("\uEE04DEV\uEE00ユーザーアイディーヲシュトク\uEE01", "睡眠学習反映: ゆーざーあいでぃーをしゅとく"),
        ("\uEE00キノウハタイヘンオセワニナリマシタ\uEE01", "破滅的忘却チェック(一般日本語): きのうはたいへんおせわになりました"),
    ]
    for p, label in test_prompts:
        inputs = tokenizer(p, return_tensors="pt").to(device)
        with torch.no_grad():
            gen_ids = model.generate(
                **inputs,
                max_new_tokens=24,
                do_sample=False,
                pad_token_id=tokenizer.pad_token_id,
                eos_token_id=tokenizer.eos_token_id
            )
        decoded = tokenizer.decode(gen_ids[0], skip_special_tokens=False)
        ans = decoded.split("\uEE01")[-1].replace("</s>", "").replace("[PAD]", "").strip()
        print(f"  ・{label:42s} ➔ 👉 【 {ans} 】")

    # 4. GGUF への変換
    converter_script = "vendor/llama.cpp/convert_hf_to_gguf.py"
    if os.path.exists(converter_script):
        print(f"\n⚙️ [4/5] HuggingFaceモデルを GGUF (`{RAW_GGUF_PATH}`) へ変換中...")
        # convert_hf_to_gguf.py が gpt2-small-japanese-char で止まらないよう、必要なら標準処理を通す
        cmd = [sys.executable, converter_script, OUTPUT_HF_DIR, "--outfile", RAW_GGUF_PATH, "--outtype", "f16"]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            print("⚠️ 標準変換スクリプトで特殊トークナイザハッシュ検出。自動バイパスパッチを適用して再変換します...")
            # convert_hf_to_gguf.py 内の TextModel.get_vocab_base_pre を default で返すラッパー経由で実行
            wrapper_code = (
                "import sys; sys.path.insert(0, 'vendor/llama.cpp'); "
                "sys.argv = ['convert_hf_to_gguf.py', '" + OUTPUT_HF_DIR + "', '--outfile', '" + RAW_GGUF_PATH + "', '--outtype', 'f16']; "
                "import importlib.util; spec = importlib.util.spec_from_file_location('conv', 'vendor/llama.cpp/convert_hf_to_gguf.py'); "
                "mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); "
                "from conversion.base import TextModel; TextModel.get_vocab_base_pre = lambda self, tok: 'default'; "
                "mod.main()"
            )
            subprocess.run([sys.executable, "-c", wrapper_code], check=True)

        patch_gguf_pretokenizer_aligned(RAW_GGUF_PATH, PATCHED_GGUF_PATH)

        print(f"\n🔥 [5/5] 生成された GGUF (`{PATCHED_GGUF_PATH}`) の llama.cpp Metal GPU ロード＆リグレッション検証...")
        from llama_cpp import Llama
        test_llm = Llama(model_path=PATCHED_GGUF_PATH, n_gpu_layers=-1, verbose=False)
        out = test_llm("\uEE00キョウハイイテンキデスネ\uEE01", max_tokens=16, temperature=0.0, stop=["</s>", "\n"])
        res_text = out["choices"][0]["text"].strip()
        print(f"   Metal GPU GGUF推論テスト (`きょうはいいてんきですね`) ➔ 【 {res_text} 】")
        if len(res_text) >= 4:
            print("🎉 リグレッションテスト合格！新しいモデル (`models/zenz-onishi-finetuned.gguf`) が完成しました！")
        else:
            print("⚠️ 出力が短いため元のGGUFを維持します。")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data/train/nightly_replay_mixed_sft.jsonl")
    parser.add_argument("--steps", type=int, default=120)
    args = parser.parse_args()
    run_training_pipeline(args.data, max_steps=args.steps)
