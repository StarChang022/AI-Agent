#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
每日交易數據 + 匯出數據 + 主要指數／市場情緒 + 凱利公式 複合任務程式
(multiple_daily_export_Indices-Trends_Kelly_data.py)
──────────────────────────────────────────────────────────────────────────────────
用途說明：
  依序執行以下 4 個任務：
    1. data_daily.py     ：透過 FinMind API 更新「🟢 股票名單」中 [F欄] daily
                           為 TRUE 的每日交易數據（個股、TAIEX、TPEx）至 Google Sheet。
    2. export.py         ：每次固定匯出 stocks.csv 與 trading_detail.csv，並將
                           「🟢 股票名單」中 [F]/[G]/[H] 勾選為 TRUE 的對應資料表
                           匯出並覆蓋至 ValueCafe_New/00_Storage/stocks/。
    3. Indices-Trends.py ：增量更新 00_Storage/data/Indices 與 Trends 的主要指數、
                           匯率、公債殖利率、VIX 與外資期貨淨空單 JSON 數據。
    4. Kelly_data.py     ：依據最新股票 CSV 與指數／情緒 JSON 執行台股雙層式修正
                           凱利計算引擎，輸出結果至 00_Storage/Kelly_data.md。

執行方式：
  python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/multiple_daily_export_Indices-Trends_Kelly_data.py"
──────────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import List, Tuple


TASKS: List[Tuple[str, str]] = [
    ("data_daily.py",     "每日交易數據更新 (Daily)"),
    ("export.py",         "匯出數據 CSV (Export)"),
    ("Indices-Trends.py", "主要指數／市場情緒更新 (Indices-Trends)"),
    ("Kelly_data.py",     "雙層式修正凱利計算 (Kelly_data)"),
]


def run_script(script_name: str, description: str, step_num: int, total_steps: int) -> Tuple[bool, float, int]:
    """執行指定的 Python 腳本，回傳 (是否成功, 耗時秒數, returncode)。"""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    script_path = os.path.join(base_dir, script_name)

    print("=" * 65)
    print(f"🚀 【第 {step_num}/{total_steps} 階段】正在啟動：{description}")
    print(f"📄 執行腳本：{script_name}")
    print(f"⏰ 開始時間：{time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("-" * 65)

    start_time = time.time()
    if not os.path.exists(script_path):
        print(f"❌ 找不到檔案：{script_path}")
        return False, time.time() - start_time, -1

    try:
        res = subprocess.run([sys.executable, script_path], check=True)
        print("-" * 65)
        print(f"✅ 【第 {step_num}/{total_steps} 階段】{description} 執行成功！")
        success, code = True, res.returncode
    except subprocess.CalledProcessError as e:
        print("-" * 65)
        print(f"❌ 【第 {step_num}/{total_steps} 階段】{description} 執行失敗！錯誤代碼：{e.returncode}")
        success, code = False, e.returncode
    except Exception as e:
        print("-" * 65)
        print(f"❌ 【第 {step_num}/{total_steps} 階段】{description} 發生例外：{e}")
        success, code = False, -1
    finally:
        elapsed = time.time() - start_time
        print(f"⏱️ 階段耗時：{elapsed:.2f} 秒")
        print(f"⏰ 結束時間：{time.strftime('%Y-%m-%d %H:%M:%S')}\n")

    return success, elapsed, code


def main() -> None:
    total_start = time.time()
    total_steps = len(TASKS)

    print("★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★")
    print("  🌟 每日交易數據 + 匯出 + 主要指數／市場情緒 + 凱利公式 複合程序")
    print(f"  ⏰ 開始時間：{time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★★\n")

    summary = []
    for idx, (script, desc) in enumerate(TASKS, start=1):
        ok, elapsed, code = run_script(script, desc, idx, total_steps)
        summary.append((idx, desc, ok, elapsed, code))

    total_elapsed = time.time() - total_start
    all_ok = all(item[2] for item in summary)

    print("═" * 65)
    print("📋 全流程執行摘要報告")
    print("═" * 65)
    for idx, desc, ok, elapsed, code in summary:
        status = "✅ 成功" if ok else f"❌ 失敗 (代碼 {code})"
        print(f"  [{idx}/{total_steps}] {desc:<32}：{status}（耗時 {elapsed:.2f}s）")
    print("─" * 65)
    print(f"⏱️ 總執行耗時：{total_elapsed:.2f} 秒")
    if all_ok:
        print("🎉 所有任務皆已圓滿完成！")
    else:
        print("⚠️ 部分階段執行失敗，請檢查上方相關日誌輸出。")
    print("═" * 65 + "\n")

    if not all_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
