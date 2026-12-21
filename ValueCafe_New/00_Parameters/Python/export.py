#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
匯出數據 CSV 程式 (export.py)
──────────────────────────────────────────────────────────────────────────────────
用途說明：
  1. 無論勾選哪些標的，每次固定匯出以下 2 個檔案（若已存在直接覆蓋）：
     - stocks.csv         （資產組合）
     - trading_detail.csv （交易明細）
  2. 讀取「🟢 股票名單」Google Sheet（單次 API 呼叫取得整張表）。
  3. 檢查以下勾選欄位，若為 TRUE 則匯出對應的資料表為 CSV：
     - [F欄] daily     → 匯出 [C欄] google_sheet_daily     為 {stock_id}_daily.csv
     - [G欄] monthly   → 匯出 [D欄] google_sheet_monthly   為 {stock_id}_monthly.csv
     - [H欄] quarterly → 匯出 [E欄] google_sheet_quarterly 為 {stock_id}_quarterly.csv
  4. 匯出檔案存放於：
     /Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/stocks
     若同名檔案已存在，直接覆蓋（不清空資料夾，保留其他既有檔案）。
  5. 採用多執行緒平行下載，並搭配全域速率限制（45 req/min）、試算表快取
     與 429 配額錯誤指數退避重試機制。

執行方式：
  python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/export.py"
──────────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import csv
import os
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from threading import Lock
from typing import Dict, List, Optional, Tuple

import gspread


# ═══════════════════════════════════════════════════
# 路徑與常數設定
# ═══════════════════════════════════════════════════
SCRIPT_DIR      = Path(__file__).resolve().parent
VALUECAFE_DIR   = SCRIPT_DIR.parents[1]
CREDENTIAL_PATH = SCRIPT_DIR / "rosy-zoo-447904-j1-a600c9e990ca.json"
OUTPUT_DIR      = VALUECAFE_DIR / "00_Storage" / "stocks"

# 🟢 股票名單 Google Sheet
WATCHLIST_URL = "https://docs.google.com/spreadsheets/d/1MuJgPwiJpjyU8LXevCxUKsbsLPpMT7H9J2wnPcVqIpE/edit?gid=1951214900#gid=1951214900"

# 每次固定匯出的 Google Sheet（不受勾選條件影響）
PORTFOLIO_URL = "https://docs.google.com/spreadsheets/d/1YecgMfK1i4hnsiledS5dYwwyBsMCTUPc6H6mfj0G1_0/edit?gid=0#gid=0"
DETAIL_URL    = "https://docs.google.com/spreadsheets/d/1YecgMfK1i4hnsiledS5dYwwyBsMCTUPc6H6mfj0G1_0/edit?gid=1617655567#gid=1617655567"

# 固定欄位索引（避免標題列重複名稱導致錯位）
COL_STOCK_ID        = 0  # A欄: stock_id
COL_SHEET_DAILY     = 2  # C欄: google_sheet_daily
COL_SHEET_MONTHLY   = 3  # D欄: google_sheet_monthly
COL_SHEET_QUARTERLY = 4  # E欄: google_sheet_quarterly
COL_FLAG_DAILY      = 5  # F欄: daily
COL_FLAG_MONTHLY    = 6  # G欄: monthly
COL_FLAG_QUARTERLY  = 7  # H欄: quarterly

# 平行下載與速率限制設定
MAX_WORKERS         = 3
REQUESTS_PER_MINUTE = 45   # Google Sheets API 預設 60 req/min，保留 25% 餘裕
MAX_RETRIES         = 5


# ═══════════════════════════════════════════════════
# 共用工具函式
# ═══════════════════════════════════════════════════
def parse_gsheet_url(url: str) -> Tuple[Optional[str], Optional[str]]:
    """從 Google Sheet URL 解析出 (doc_id, gid)。"""
    if not url or not url.startswith("https://"):
        return None, None
    try:
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        gid = qs.get("gid", [None])[0]
        if gid is None and parsed.fragment and parsed.fragment.startswith("gid="):
            gid = parsed.fragment.split("=")[1]
        parts = parsed.path.split("/")
        doc_id = parts[3] if len(parts) > 3 else None
        return doc_id, gid
    except Exception as e:
        print(f"✗ 解析網址失敗 {url}: {e}")
        return None, None


def is_true(val) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.strip().upper() == "TRUE"
    return False


def _permission_hint() -> None:
    print("💡 提示：請確認該試算表已共用給服務帳戶：")
    print("   trading-agent@rosy-zoo-447904-j1.iam.gserviceaccount.com")


class RateLimiter:
    """執行緒安全的全域固定間隔速率限制器。"""

    def __init__(self, requests_per_minute: float):
        self._interval = 60.0 / requests_per_minute
        self._lock = Lock()
        self._next_allowed = 0.0

    def acquire(self) -> None:
        with self._lock:
            now = time.monotonic()
            wait = self._next_allowed - now
            if wait > 0:
                time.sleep(wait)
            self._next_allowed = time.monotonic() + self._interval


class SheetCache:
    """執行緒安全的 Spreadsheet 物件快取，避免重複呼叫 open_by_key。"""

    def __init__(self, gc: gspread.Client):
        self._gc = gc
        self._cache: Dict[str, gspread.Spreadsheet] = {}
        self._lock = Lock()

    def get_spreadsheet(self, doc_id: str) -> gspread.Spreadsheet:
        with self._lock:
            if doc_id not in self._cache:
                self._cache[doc_id] = self._gc.open_by_key(doc_id)
            return self._cache[doc_id]


# ═══════════════════════════════════════════════════
# 下載與匯出邏輯
# ═══════════════════════════════════════════════════
def download_sheet_as_csv(
    rate_limiter: RateLimiter,
    cache: SheetCache,
    url: str,
    file_path: Path,
    label: str = "",
    max_retries: int = MAX_RETRIES,
) -> bool:
    """將指定 Google Sheet 工作表匯出為 CSV（若檔案已存在則直接覆蓋）。"""
    doc_id, gid = parse_gsheet_url(url)
    if not doc_id:
        print(f"[錯誤] 無法解析網址{' (' + label + ')' if label else ''}: {url}")
        return False

    for attempt in range(1, max_retries + 1):
        try:
            rate_limiter.acquire()
            sh = cache.get_spreadsheet(doc_id)
            if gid:
                worksheet = sh.get_worksheet_by_id(int(gid))
                if worksheet is None:
                    print(f"  ⚠ 找不到 GID={gid}，改用第一個工作表 ({label})")
                    worksheet = sh.sheet1
            else:
                worksheet = sh.sheet1

            rows = worksheet.get_all_values()
            file_path.parent.mkdir(parents=True, exist_ok=True)
            with open(file_path, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerows(rows)

            print(f"[成功] {label or file_path.name} → {file_path}")
            return True
        except Exception as e:
            err_str = str(e)
            is_rate_limit = "429" in err_str or "Quota exceeded" in err_str
            if is_rate_limit and attempt < max_retries:
                wait_sec = min(15 * (2 ** (attempt - 1)), 120)
                print(f"[警告] Rate Limit ({label})，等待 {wait_sec}s 後重試（{attempt}/{max_retries}）...")
                time.sleep(wait_sec)
            else:
                print(f"[錯誤] 匯出失敗 ({label}, doc={doc_id}, gid={gid}): {e}")
                if "403" in err_str or "PERMISSION_DENIED" in err_str:
                    _permission_hint()
                return False
    return False


def build_download_tasks(rows: List[List[str]]) -> List[Dict[str, object]]:
    """依固定欄位索引掃描所有資料列，收集 F→C、G→D、H→E 為 TRUE 的匯出任務。"""
    task_defs = [
        (COL_FLAG_DAILY,     COL_SHEET_DAILY,     "daily",     "F→C (每日交易)"),
        (COL_FLAG_MONTHLY,   COL_SHEET_MONTHLY,   "monthly",   "G→D (每月營收)"),
        (COL_FLAG_QUARTERLY, COL_SHEET_QUARTERLY, "quarterly", "H→E (每季財報)"),
    ]

    tasks: List[Dict[str, object]] = []
    for row_idx, row in enumerate(rows, start=2):
        while len(row) <= COL_FLAG_QUARTERLY:
            row.append("")

        stock_id = row[COL_STOCK_ID].strip()
        if not stock_id:
            continue

        for check_col, url_col, suffix, task_name in task_defs:
            if is_true(row[check_col]):
                url_val = row[url_col].strip()
                if not url_val.startswith("https://"):
                    print(f"[跳過] 第 {row_idx} 列 [{stock_id}] {task_name}：URL 為空或格式無效")
                    continue
                file_path = OUTPUT_DIR / f"{stock_id}_{suffix}.csv"
                label = f"第 {row_idx} 列 [{stock_id}] - {task_name}"
                tasks.append({"url": url_val, "file_path": file_path, "label": label})

    return tasks


def main() -> None:
    print("=" * 60)
    print(f"📦 開始匯出股票數據 CSV  {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"📂 輸出目錄：{OUTPUT_DIR}")
    print("=" * 60)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    try:
        gc = gspread.service_account(filename=str(CREDENTIAL_PATH))
    except Exception as e:
        print(f"[錯誤] 初始化 Google API 服務失敗：{e}")
        sys.exit(1)

    rate_limiter = RateLimiter(REQUESTS_PER_MINUTE)
    cache = SheetCache(gc)

    t_start = time.perf_counter()
    ok_count = 0
    failed_files: List[str] = []

    # ── Step 1: 每次固定匯出 stocks.csv 與 trading_detail.csv ───────────
    print("\n── Step 1：固定匯出資產組合與交易明細 ──")
    fixed_exports = [
        (PORTFOLIO_URL, OUTPUT_DIR / "stocks.csv",         "固定匯出 - 資產組合 (stocks.csv)"),
        (DETAIL_URL,    OUTPUT_DIR / "trading_detail.csv", "固定匯出 - 交易明細 (trading_detail.csv)"),
    ]
    for url, fpath, label in fixed_exports:
        if download_sheet_as_csv(rate_limiter, cache, url, fpath, label=label):
            ok_count += 1
        else:
            failed_files.append(fpath.name)

    # ── Step 2: 讀取股票名單並匯出勾選為 TRUE 的項目 ────────────────────
    print("\n── Step 2：讀取股票名單並匯出勾選項目 ──")
    doc_id, gid = parse_gsheet_url(WATCHLIST_URL)
    if not doc_id:
        print(f"[錯誤] 無法解析股票名單網址：{WATCHLIST_URL}")
        sys.exit(1)

    try:
        sh = cache.get_spreadsheet(doc_id)
        ws = sh.get_worksheet_by_id(int(gid)) if gid else sh.sheet1
        values = ws.get_all_values()
    except Exception as e:
        print(f"[錯誤] 無法讀取股票名單：{e}")
        if "403" in str(e) or "PERMISSION_DENIED" in str(e):
            _permission_hint()
        sys.exit(1)

    tasks: List[Dict[str, object]] = []
    if len(values) < 2:
        print("💡 股票名單無資料，僅完成固定匯出檔案。")
    else:
        tasks = build_download_tasks(values[1:])
        if not tasks:
            print("💡 沒有勾選 TRUE 的標的項目，僅完成固定匯出檔案。")
        else:
            est_min = len(tasks) / REQUESTS_PER_MINUTE
            print(f"\n📋 共 {len(tasks)} 個標的匯出任務（{MAX_WORKERS} 執行緒平行，限速 {REQUESTS_PER_MINUTE} req/min，預估約 {est_min:.1f} 分鐘）\n")

            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                futures = {
                    executor.submit(
                        download_sheet_as_csv,
                        rate_limiter,
                        cache,
                        str(t["url"]),
                        t["file_path"],  # type: ignore[arg-type]
                        str(t["label"]),
                    ): t
                    for t in tasks
                }
                for future in as_completed(futures):
                    task = futures[future]
                    fpath: Path = task["file_path"]  # type: ignore[assignment]
                    try:
                        ok = future.result()
                    except Exception as exc:
                        print(f"[例外] {task['label']}: {exc}")
                        ok = False
                    if ok:
                        ok_count += 1
                    else:
                        failed_files.append(fpath.name)

    elapsed = time.perf_counter() - t_start
    print("\n" + "─" * 60)
    print(f"匯出處理完畢｜耗時 {elapsed:.1f} 秒")
    print(f"  ✅ 成功：{ok_count} 個")
    if failed_files:
        print(f"  ❌ 失敗：{len(failed_files)} 個")
        for fname in sorted(failed_files):
            print(f"     • {fname}")
        print("─" * 60 + "\n")
        sys.exit(1)
    else:
        print("  🎉 所有檔案均已成功匯出（已直接覆蓋同名舊檔）！")
        print("─" * 60 + "\n")


if __name__ == "__main__":
    main()
