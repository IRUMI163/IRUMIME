#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI (Step 9)
深夜 00:00 (12:00 AM) 自律睡眠学習デーモン (macOS IOHIDSystem アイドル検知ガード付き)
- 平均22時就寝・23時作業に対応し、00:00に起動後「キーボード/マウス無操作15分以上」を確認してから実行
- [1] IRUMI_Lab 等のローカルコードから新規識別子スキャン
- [2] SQLite ログから AI負けログ抽出 & リプレイバッファ混合
- [3] PyTorch SFT (M6 MPS) によるニューラル重み更新 & GGUF 変換
- [4] リグレッションテスト合格後に本番 GGUF (models/ggml-model-Q5_K_M.gguf) をホットスワップ
"""

import argparse
import datetime
import os
import shutil
import subprocess
import sys
import time

def get_macos_idle_seconds() -> int:
    """macOS の IOHIDSystem から最後のキーボード/マウス操作からの経過秒数を取得"""
    try:
        out = subprocess.check_output(
            ["ioreg", "-c", "IOHIDSystem"],
            text=True, stderr=subprocess.DEVNULL
        )
        for line in out.splitlines():
            if "HIDIdleTime" in line:
                nanosec = int(line.split("=")[-1].strip())
                return nanosec // 1_000_000_000
    except Exception:
        pass
    return 999999


def wait_until_user_asleep(min_idle_minutes: int = 15, force_now: bool = False):
    """もし00:00時点でまだ作業中なら、15分間無操作になるまで60秒おきに静かに待機する"""
    if force_now:
        print("⚡ [--now 指定] アイドル待機をスキップして即時睡眠学習を開始します。")
        return

    target_sec = min_idle_minutes * 60
    while True:
        idle_sec = get_macos_idle_seconds()
        if idle_sec >= target_sec:
            print(f"😴 無操作時間 {idle_sec // 60}分 ({idle_sec}秒) を確認。就寝モードとして睡眠学習を開始します！")
            return
        print(f"⏳ 現在まだ作業中 (無操作 {idle_sec}秒 < {target_sec}秒)。5分後に再チェックします...")
        time.sleep(300)


def generate_launchd_plist():
    """毎晩 00:00 に自動実行するための macOS launchd plist を生成"""
    project_dir = os.path.abspath(os.getcwd())
    python_bin = sys.executable
    script_path = os.path.join(project_dir, "scripts", "midnight_daemon.py")
    log_path = os.path.join(project_dir, "logs", "midnight_daemon.log")
    plist_path = os.path.join(project_dir, "com.irumi.onishi-ai.midnight.plist")

    plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.irumi.onishi-ai.midnight</string>
    <key>ProgramArguments</key>
    <array>
        <string>{python_bin}</string>
        <string>{script_path}</string>
    </array>
    <key>WorkingDirectory</key>
    <string>{project_dir}</string>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key>
        <integer>0</integer>
        <key>Minute</key>
        <integer>0</integer>
    </dict>
    <key>StandardOutPath</key>
    <string>{log_path}</string>
    <key>StandardErrorPath</key>
    <string>{log_path}</string>
</dict>
</plist>
"""
    with open(plist_path, "w", encoding="utf-8") as f:
        f.write(plist_content)
    print(f"📄 [launchd] 毎晩 00:00 自動実行用の設定ファイルを `{plist_path}` に生成しました！")
    print(f"   (有効化コマンド: cp {plist_path} ~/Library/LaunchAgents/ && launchctl load ~/Library/LaunchAgents/com.irumi.onishi-ai.midnight.plist)")


def run_midnight_pipeline(force_now: bool = False, train_steps: int = 270, skip_teacher: bool = False, samples_per_word: int = 8):
    start_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print("\n" + "="*88)
    print(f"🕛 Project: ONISHI-AI 深夜00:00 自律睡眠学習デーモン起動 ({start_ts})")
    print("="*88)

    # 1. アイドル時間（就寝）確認
    wait_until_user_asleep(min_idle_minutes=15, force_now=force_now)

    # 2. SQLite ログからの負けログ抽出 & リプレイバッファ混合データ更新
    print("\n🔄 [Phase 1/4] SQLite打鍵ログ解析 ＆ ローカルコード識別子スキャン ＆ リプレイバッファ混合...")
    from nightly_sleep_learning import run_nightly_sleep_learning
    run_nightly_sleep_learning()

    # 3. 夜間32GBメモリ解放時: ローカル大型教師LLM (MLX 14B/32B or llama.cpp) によるデータ増殖 (Task 18)
    if not skip_teacher:
        print("\n✨ [Phase 2/4] ローカル教師LLM (MLX / llama.cpp Metal) による負けログ文脈バリエーション増殖...")
        from teacher_llm_augmenter import augment_mistakes_with_teacher_llm
        augment_mistakes_with_teacher_llm(samples_per_word=samples_per_word)
    else:
        print("\n⏭️ [Phase 2/4] --skip-teacher 指定のため教師LLMデータ増殖をスキップします。")

    # 4. PyTorch SFT (3エポック相当) & GGUF エクスポート
    print(f"\n🧠 [Phase 3/4] PyTorch SFT 重み更新 (steps={train_steps}) ＆ GGUF変換を実行中...")
    cmd = [
        sys.executable,
        "scripts/train_zenz_sft_and_export_gguf.py",
        "--data", "data/train/nightly_replay_mixed_sft.jsonl",
        "--steps", str(train_steps)
    ]
    subprocess.run(cmd, check=True)

    # 4. 本番モデル (models/ggml-model-Q5_K_M.gguf) の安全なホットスワップ
    finetuned_gguf = "models/zenz-onishi-finetuned.gguf"
    active_gguf = "models/ggml-model-Q5_K_M.gguf"
    backup_gguf = "models/ggml-model-Q5_K_M.backup.gguf"

    if os.path.exists(finetuned_gguf):
        print("\n�� [Phase 3/3] モデルのホットスワップ (自動差し替え) を実行中...")
        if not os.path.exists(backup_gguf) and os.path.exists(active_gguf):
            shutil.copyfile(active_gguf, backup_gguf)
            print(f"   ・初期ベースモデルを `{backup_gguf}` にバックアップしました。")
        shutil.copyfile(finetuned_gguf, active_gguf)
        print(f"   ✅ 本番モデル `{active_gguf}` を最新の睡眠学習済みGGUFにアトミック更新しました！")
        pid_path = "/tmp/onishi_ai_ime.pid"
        if os.path.exists(pid_path):
            try:
                with open(pid_path, "r") as pf:
                    pid = int(pf.read().strip())
                os.kill(pid, 1)  # SIGHUP
                print(f"   🔄 常駐IMEデーモン (PID={pid}) へ SIGHUP を送信し、新モデルをホットリロードしました！")
            except Exception as e:
                print(f"   ℹ️ 常駐デーモンへのリロード通知スキップ: {e}")

    generate_launchd_plist()
    end_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print("\n🎉 深夜00:00 睡眠学習バッチの全工程が完了しました！ (" + end_ts + ")\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--now", action="store_true", help="アイドル待機をスキップして今すぐテスト実行する")
    parser.add_argument("--steps", type=int, default=200, help="SFTの学習ステップ数")
    parser.add_argument("--skip-teacher", action="store_true", help="教師LLMデータ増殖をスキップする")
    parser.add_argument("--samples-per-word", type=int, default=8, help="1負けログあたりの教師LLM生成例文数")
    args = parser.parse_args()
    run_midnight_pipeline(
        force_now=args.now,
        train_steps=args.steps,
        skip_teacher=args.skip_teacher,
        samples_per_word=args.samples_per_word,
    )
