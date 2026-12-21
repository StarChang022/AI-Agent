#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
每月營收更新程式 (data_monthly.py)
──────────────────────────────────────────────────────────────────────────────────
用途說明：
  1. 讀取「🟢 股票名單」Google Sheet，檢查 [G欄] monthly 是否為 TRUE，
     排除指數（TAIEX、TPEx），取得 [D欄] google_sheet_monthly 試算表連結。
  2. 透過 FinMind API (https://finmind.github.io/) 的 TaiwanStockMonthRevenue
     非同步並行抓取各標的每月營收（優先依本地快取決定起始日期，無快取則從
     2020-01-01 開始抓取）。
  3. 合併並去重後暫存至本程式目錄下的 `.cache/monthly_{stock_id}.json`。
  4. 依年份、月份由新到舊排序，填入月增率%（E欄）與年增率%（F欄）公式，
     從第 2 列開始覆寫至各標的對應的 Google Sheet（保留第 1 列標題）。

執行方式：
  python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/data_monthly.py"
──────────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

import aiohttp
import gspread
from google.oauth2.service_account import Credentials


# ═══════════════════════════════════════════════════
# 路徑與常數設定
# ═══════════════════════════════════════════════════
SCRIPT_DIR = Path(__file__).resolve().parent
GCP_JSON   = SCRIPT_DIR / "rosy-zoo-447904-j1-a600c9e990ca.json"
CACHE_DIR  = SCRIPT_DIR / ".cache"

# 🟢 股票名單 Google Sheet
WATCHLIST_URL = "https://docs.google.com/spreadsheets/d/1MuJgPwiJpjyU8LXevCxUKsbsLPpMT7H9J2wnPcVqIpE/edit?gid=1951214900#gid=1951214900"

# FinMind API 端點
FINMIND_URL = (
    "https://api.finmindtrade.com/api/v4/data"
    "?dataset=TaiwanStockMonthRevenue"
    "&data_id={stock_id}"
    "&start_date={start_date}"
)

# 固定欄位索引（避免標題列重複名稱導致 dict 覆蓋）
COL_STOCK_ID      = 0  # A欄: stock_id
COL_STOCK_NAME    = 1  # B欄: stock_name
COL_SHEET_MONTHLY = 3  # D欄: google_sheet_monthly
COL_FLAG_MONTHLY  = 6  # G欄: monthly

EXCLUDED_IDS = {"TAIEX", "TPEx"}
DEFAULT_START_DATE = "2020-01-01"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


# ═══════════════════════════════════════════════════
# Google Sheets 授權與網址解析
# ═══════════════════════════════════════════════════
def get_gspread_client() -> gspread.Client:
    creds = Credentials.from_service_account_file(str(GCP_JSON), scopes=SCOPES)
    return gspread.authorize(creds)


def parse_sheet_url(url: str) -> Tuple[str, str]:
    """回傳 (spreadsheet_id, gid)。"""
    m_id = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", url)
    m_gid = re.search(r"gid=(\d+)", url)
    if not m_id:
        raise ValueError(f"無法解析 Google Sheet URL: {url}")
    return m_id.group(1), (m_gid.group(1) if m_gid else "")


def is_true(val) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.strip().upper() == "TRUE"
    return False


# ═══════════════════════════════════════════════════
# 讀取股票名單
# ═══════════════════════════════════════════════════
def load_stocks(gc: gspread.Client) -> List[Dict[str, str]]:
    """僅回傳個股（排除 TAIEX / TPEx）、G欄為 TRUE 且 D欄網址有效的項目。"""
    wl_doc_id, wl_gid = parse_sheet_url(WATCHLIST_URL)
    wl_sh = gc.open_by_key(wl_doc_id)
    wl_ws = wl_sh.get_worksheet_by_id(int(wl_gid)) if wl_gid else wl_sh.sheet1

    wl_values = wl_ws.get_all_values()
    if len(wl_values) < 2:
        print("✗ 股票名單 Google Sheet 無資料")
        return []

    stocks: List[Dict[str, str]] = []
    for row in wl_values[1:]:
        while len(row) <= COL_FLAG_MONTHLY:
            row.append("")

        sid = row[COL_STOCK_ID].strip()
        sname = row[COL_STOCK_NAME].strip()
        monthly_url = row[COL_SHEET_MONTHLY].strip()
        enabled = is_true(row[COL_FLAG_MONTHLY])

        if not sid or sid in EXCLUDED_IDS:
            continue
        if not enabled:
            continue
        if not monthly_url.startswith("https://"):
            print(f"  ⚠ 略過 {sid} {sname}（D欄 google_sheet_monthly 網址無效）")
            continue

        stocks.append({
            "stock_id": sid,
            "stock_name": sname,
            "google_sheet_monthly": monthly_url,
        })
    return stocks


# ═══════════════════════════════════════════════════
# FinMind 非同步抓取與本地快取
# ═══════════════════════════════════════════════════
async def fetch_revenue(session: aiohttp.ClientSession, stock_id: str, start_date: str) -> List[dict]:
    url = FINMIND_URL.format(stock_id=stock_id, start_date=start_date)
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
        resp.raise_for_status()
        data = await resp.json()
    return data.get("data", [])


def save_cache(stock_id: str, new_records: List[dict]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"monthly_{stock_id}.json"
    existing: List[dict] = []
    if path.exists():
        try:
            with open(path, encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            existing = []

    combined = {r["date"]: r for r in existing if r.get("date")}
    for r in new_records:
        if r.get("date"):
            combined[r["date"]] = r

    with open(path, "w", encoding="utf-8") as f:
        json.dump(list(combined.values()), f, ensure_ascii=False, indent=2)


def load_cache(stock_id: str) -> List[dict]:
    path = CACHE_DIR / f"monthly_{stock_id}.json"
    if path.exists():
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []


async def fetch_all(stocks: List[Dict[str, str]]) -> Dict[str, List[dict]]:
    results: Dict[str, List[dict]] = {}
    start_dates: Dict[str, str] = {}

    for stock in stocks:
        sid = stock["stock_id"]
        cache_latest = DEFAULT_START_DATE
        cache_records = load_cache(sid)
        if cache_records:
            dates = [r["date"] for r in cache_records if r.get("date")]
            if dates:
                dates.sort(reverse=True)
                cache_latest = dates[0]
        start_dates[sid] = cache_latest
        print(f"  [{sid}] 起始日期 (本地快取): {cache_latest}")

    connector = aiohttp.TCPConnector(limit=10)
    async with aiohttp.ClientSession(connector=connector) as session:
        ids = [s["stock_id"] for s in stocks]
        coros = [fetch_revenue(session, sid, start_dates[sid]) for sid in ids]
        fetched = await asyncio.gather(*coros, return_exceptions=True)

    for sid, result in zip(ids, fetched):
        if isinstance(result, Exception):
            print(f"  [{sid}] ⚠ 抓取失敗: {result}")
            results[sid] = []
        else:
            print(f"  [{sid}] 抓取 {len(result)} 筆")
            save_cache(sid, result)
            results[sid] = load_cache(sid)

    return results


# ═══════════════════════════════════════════════════
# 格式化與寫入 Google Sheet
# ═══════════════════════════════════════════════════
def fmt_revenue(raw: float) -> str:
    val_rounded = round(raw / 1e8, 2)
    return f"{val_rounded:,.2f}"


def formula_e(row: int) -> str:
    """月增率%（D欄與下一列D欄比較）"""
    return (
        f'=IF(COUNTA($D{row}) = 0, "", '
        f'IF(OR(NOT(ISNUMBER($D{row+1})), $D{row+1} = 0), "-", '
        f'($D{row} - $D{row+1}) / $D{row+1}))'
    )


def formula_f(row: int) -> str:
    """年增率%（D欄與往後第12列D欄比較）"""
    return (
        f'=IF(COUNTA($D{row}) = 0, "", '
        f'IF(OR(NOT(ISNUMBER($D{row+12})), $D{row+12} = 0), "-", '
        f'($D{row} - $D{row+12}) / $D{row+12}))'
    )


def write_to_sheet(worksheet: gspread.Worksheet, records: List[dict], max_retries: int = 4) -> bool:
    if not records:
        print("    ⚠ 無資料可寫入")
        return False

    records_sorted = sorted(
        records,
        key=lambda r: (int(r["revenue_year"]), int(r["revenue_month"])),
        reverse=True,
    )

    rows = []
    for i, r in enumerate(records_sorted):
        sheet_row = i + 2
        rev_val = r.get("revenue")
        revenue_str = fmt_revenue(float(rev_val)) if rev_val not in (None, "") else ""
        rows.append([
            r["date"].replace("-", "/"),   # A: 代表日期 (YYYY/MM/DD)
            int(r["revenue_year"]),        # B: 年份
            int(r["revenue_month"]),       # C: 月份
            revenue_str,                   # D: 營收億
            formula_e(sheet_row),          # E: 月增率%
            formula_f(sheet_row),          # F: 年增率%
        ])

    clear_range = f"A2:F{len(rows) + 51}"
    for attempt in range(1, max_retries + 1):
        try:
            worksheet.batch_clear([clear_range])
            worksheet.update(range_name="A2", values=rows, value_input_option="USER_ENTERED")
            print(f"    ✅ 寫入 {len(rows)} 筆資料")
            return True
        except Exception as e:
            err_str = str(e)
            if ("429" in err_str or "Quota exceeded" in err_str) and attempt < max_retries:
                wait_sec = min(15 * (2 ** (attempt - 1)), 120)
                print(f"    ⚠ 觸發 Rate Limit，等待 {wait_sec}s 後重試 ({attempt}/{max_retries})...")
                time.sleep(wait_sec)
            else:
                print(f"    ⛔ 寫入失敗: {e}")
                return False
    return False


# ═══════════════════════════════════════════════════
# 主程式
# ═══════════════════════════════════════════════════
def main():
    start_all = time.time()
    print("=" * 55)
    print(f"🚀 開始更新每月營收  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 55)

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    gc = get_gspread_client()

    stocks = load_stocks(gc)
    if not stocks:
        print("\n💡 沒有需要更新每月營收的標的，結束。")
        return

    print(f"\n📋 共 {len(stocks)} 支股票待處理\n")

    print("── Step 1：從 FinMind 抓取資料 ──")
    all_records = asyncio.run(fetch_all(stocks))

    print("\n── Step 2：寫入 Google Sheet ──")
    ok_count = 0
    fail_list: List[str] = []

    for stock in stocks:
        sid = stock["stock_id"]
        sname = stock["stock_name"]
        url = stock["google_sheet_monthly"]
        records = all_records.get(sid, [])

        print(f"\n  [{sid}] {sname}")
        if not records:
            records = load_cache(sid)
            if records:
                print(f"    ⚠ 使用本地快取（{len(records)} 筆）")
            else:
                print("    ⛔ 無資料可寫入，略過")
                fail_list.append(sid)
                continue

        try:
            ss_id, gid = parse_sheet_url(url)
            ss = gc.open_by_key(ss_id)
            ws = ss.get_worksheet_by_id(int(gid)) if gid else ss.sheet1
            if write_to_sheet(ws, records):
                ok_count += 1
            else:
                fail_list.append(sid)
        except Exception as e:
            print(f"    ⛔ 寫入失敗: {e}")
            fail_list.append(sid)

    elapsed = time.time() - start_all
    print("\n" + "=" * 55)
    print(f"✅ 全部完成！成功：{ok_count}，失敗：{len(fail_list)}｜耗時 {elapsed:.2f} 秒")
    if fail_list:
        print(f"   失敗標的：{', '.join(fail_list)}")
    print("=" * 55 + "\n")


if __name__ == "__main__":
    main()
