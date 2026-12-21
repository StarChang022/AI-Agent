#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
全數據更新 + 匯出 CSV 整合程式 (multiple_daily_monthly_quaterly_export.py)
──────────────────────────────────────────────────────────────────────────────────
用途說明：
  依序執行以下 4 個任務（綜合 data_daily.py、data_monthly.py、data_quaterly.py、export.py）：
    1. data_daily.py    ：更新 [F欄] daily 為 TRUE 的每日交易數據（個股、TAIEX、TPEx）
    2. data_monthly.py  ：更新 [G欄] monthly 為 TRUE 的每月營收數據
    3. data_quaterly.py ：更新 [H欄] quarterly 為 TRUE 的每季財報數據
    4. export.py        ：每次固定匯出 stocks.csv 與 trading_detail.csv，並將
                          [F]/[G]/[H] 勾選為 TRUE 的對應資料表匯出並覆蓋至
                          ValueCafe_New/00_Storage/stocks/。

執行方式：
  python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/multiple_daily_monthly_quaterly_export.py"
──────────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import List, Tuple


TASKS: List[Tuple[str, str]] = [
    ("data_daily.py",    "每日交易數據更新 (Daily)"),
    ("data_monthly.py",  "每月營收更新 (Monthly)"),
    ("data_quaterly.py", "每季財報更新 (Quarterly)"),
    ("export.py",        "匯出數據 CSV (Export)"),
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
    print("  🌟 全數據更新 (Daily + Monthly + Quarterly) + CSV 匯出 整合程序")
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
        print(f"  [{idx}/{total_steps}] {desc:<28}：{status}（耗時 {elapsed:.2f}s）")
    print("─" * 65)
    print(f"⏱️ 總執行耗時：{total_elapsed:.2f} 秒")
    if all_ok:
        print("🎉 所有數據更新與 CSV 匯出任務皆已圓滿完成！")
    else:
        print("⚠️ 部分階段執行失敗，請檢查上方相關日誌輸出。")
    print("═" * 65 + "\n")

    if not all_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
