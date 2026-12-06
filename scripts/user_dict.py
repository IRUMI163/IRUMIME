#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: ONISHI-AI ユーザー辞書登録 CLI
使い方:
  .venv/bin/python3 scripts/user_dict.py add <読み(ひらがな/ローマ字)> <単語>
  .venv/bin/python3 scripts/user_dict.py list
  .venv/bin/python3 scripts/user_dict.py remove <読み> [単語]
"""

import argparse
import json
import os
import jaconv

DICT_PATH = "data/dicts/user_dictionary.json"
PID_PATH = "/tmp/onishi_ai_ime.pid"


def load_dict() -> dict:
    if os.path.exists(DICT_PATH):
        with open(DICT_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_dict(d: dict):
    os.makedirs(os.path.dirname(DICT_PATH), exist_ok=True)
    with open(DICT_PATH, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    # 常駐デーモンがあれば SIGHUP で即時通知 (mtime 自動検知の保険付き)
    if os.path.exists(PID_PATH):
        try:
            with open(PID_PATH, "r") as pf:
                pid = int(pf.read().strip())
            os.kill(pid, 1)
        except Exception:
            pass


def normalize_reading(reading: str) -> str:
    r = reading.strip()
    if r.isascii():
        r = jaconv.alphabet2kana(r.lower())
    return jaconv.kata2hira(r)


def main():
    parser = argparse.ArgumentParser(description="ONISHI-AI ユーザー辞書管理")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_add = sub.add_parser("add", help="単語をユーザー辞書に登録")
    p_add.add_argument("reading", help="読み (ひらがな or ローマ字)")
    p_add.add_argument("word", help="登録したい固有名詞・単語・定型文")

    sub.add_parser("list", help="登録済みユーザー辞書を一覧表示")

    p_rm = sub.add_parser("remove", help="ユーザー辞書から削除")
    p_rm.add_argument("reading", help="読み")
    p_rm.add_argument("word", nargs="?", default=None, help="省略時はその読みを全削除")

    args = parser.parse_args()
    d = load_dict()

    if args.cmd == "add":
        key = normalize_reading(args.reading)
        words = d.get(key, [])
        if args.word in words:
            words.remove(args.word)
        words.insert(0, args.word)
        d[key] = words
        save_dict(d)
        print(f"✅ 登録完了: `{key}` -> {words} (IMEへ即時反映済み)")

    elif args.cmd == "list":
        if not d:
            print("ℹ️ ユーザー辞書はまだ空です。")
        else:
            print(f"📖 ユーザー辞書 ({len(d)} 読み):")
            for k, v in d.items():
                print(f"  ・{k} : {v}")

    elif args.cmd == "remove":
        key = normalize_reading(args.reading)
        if key not in d:
            print(f"⚠️ `{key}` は登録されていません。")
            return
        if args.word is None:
            del d[key]
            print(f"🗑️ `{key}` を削除しました。")
        else:
            d[key] = [w for w in d[key] if w != args.word]
            if not d[key]:
                del d[key]
            print(f"🗑️ `{key}` から `{args.word}` を削除しました。")
        save_dict(d)


if __name__ == "__main__":
    main()
