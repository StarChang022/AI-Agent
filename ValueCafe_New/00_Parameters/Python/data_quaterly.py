#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
每季財報更新程式 (data_quaterly.py)
──────────────────────────────────────────────────────────────────────────────────
用途說明：
  1. 讀取「🟢 股票名單」Google Sheet，檢查 [H欄] quarterly 是否為 TRUE，
     排除指數（TAIEX、TPEx），取得 [E欄] google_sheet_quarterly 試算表連結。
  2. 透過 FinMind API (https://finmind.github.io/) 非同步並行抓取 4 張財報表：
     - 資產負債表 (TaiwanStockBalanceSheet)
     - 損益表 (TaiwanStockFinancialStatements)
     - 現金流量表 (TaiwanStockCashFlowsStatement)
     - 股利政策 (TaiwanStockDividend)
     （優先依本地快取最新日期往前推 90 天抓取，無快取則從 2020-01-01 開始）
  3. 整合為季度資料並暫存至本程式目錄下的 `.cache/quarterly_{stock_id}.json`。
  4. 過濾尚未結算的未來季度，依季度由新到舊（由左至右）寫入 B 欄起，
     保留 A 欄項目名稱，並自動填入 ROE、毛利率、營業利益率、稅後淨利率、負債率公式。

執行方式：
  python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/data_quaterly.py"
──────────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
FINMIND_BASE = "https://api.finmindtrade.com/api/v4/data"

# 固定欄位索引（避免標題列重複名稱導致 dict 覆蓋）
COL_STOCK_ID        = 0  # A欄: stock_id
COL_STOCK_NAME      = 1  # B欄: stock_name
COL_SHEET_QUARTERLY = 4  # E欄: google_sheet_quarterly
COL_FLAG_QUARTERLY  = 7  # H欄: quarterly

EXCLUDED_IDS = {"TAIEX", "TPEx"}
DEFAULT_START_DATE = "2020-01-01"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

APIS = {
    "balance_sheet": {
        "dataset": "TaiwanStockBalanceSheet",
        "fields": [
            "CashAndCashEquivalents",
            "AccountsReceivableNet",
            "Inventories",
            "CurrentAssets",
            "PropertyPlantAndEquipment",
            "NoncurrentAssets",
            "TotalAssets",
            "AccountsPayable",
            "CurrentLiabilities",
            "LongtermBorrowings",
            "BondsPayable",
            "NoncurrentLiabilities",
            "Liabilities",
            "RetainedEarnings",
            "Equity",
        ],
    },
    "income_statement": {
        "dataset": "TaiwanStockFinancialStatements",
        "fields": [
            "Revenue",
            "GrossProfit",
            "OperatingIncome",
            "PreTaxIncome",
            "IncomeAfterTaxes",
            "TotalNonoperatingIncomeAndExpense",
            "EPS",
        ],
    },
    "cash_flow": {
        "dataset": "TaiwanStockCashFlowsStatement",
        "fields": [
            "Depreciation",
            "AmortizationExpense",
            "PropertyAndPlantAndEquipment",
            "ProceedsFromLongTermDebt",
            "RepaymentOfLongTermDebt",
            "RedemptionOfBonds",
            "CashFlowsFromOperatingActivities",
            "CashProvidedByInvestingActivities",
            "CashFlowsProvidedFromFinancingActivities",
        ],
    },
    "dividend": {
        "dataset": "TaiwanStockDividend",
        "fields": [
            "CashEarningsDistribution",
            "StockEarningsDistribution",
            "CashDividendPaymentDate",
            "StockExDividendTradingDate",
        ],
    },
}

ROW_TO_FIELD: Dict[int, Optional[str]] = {
    1:  "date",                               # 季度標籤
    3:  "EPS",
    4:  None,                                 # ROE 公式
    5:  None,                                 # 毛利率 公式
    6:  None,                                 # 營業利益率 公式
    7:  None,                                 # 稅後淨利率 公式
    8:  None,                                 # 負債率 公式
    10: "CashAndCashEquivalents",
    11: "AccountsReceivableNet",
    12: "Inventories",
    13: "CurrentAssets",
    14: "PropertyPlantAndEquipment",
    15: "NoncurrentAssets",
    16: "TotalAssets",
    18: "AccountsPayable",
    19: "CurrentLiabilities",
    20: "LongtermBorrowings",
    21: "BondsPayable",
    22: "NoncurrentLiabilities",
    23: "Liabilities",
    25: "RetainedEarnings",
    26: "Equity",
    28: "Revenue",
    29: "GrossProfit",
    30: "OperatingIncome",
    31: "PreTaxIncome",
    32: "IncomeAfterTaxes",
    33: "TotalNonoperatingIncomeAndExpense",
    35: "Depreciation",
    36: "AmortizationExpense",
    37: "PropertyAndPlantAndEquipment",
    38: "ProceedsFromLongTermDebt",
    39: "RepaymentOfLongTermDebt",
    40: "RedemptionOfBonds",
    41: "CashFlowsFromOperatingActivities",
    42: "CashProvidedByInvestingActivities",
    43: "CashFlowsProvidedFromFinancingActivities",
    45: "CashEarningsDistribution",
    46: "StockEarningsDistribution",
    47: "CashDividendPaymentDate",
    48: "StockExDividendTradingDate",
}
MAX_ROW = 48


# ═══════════════════════════════════════════════════
# 共用工具函式
# ═══════════════════════════════════════════════════
def get_gspread_client() -> gspread.Client:
    creds = Credentials.from_service_account_file(str(GCP_JSON), scopes=SCOPES)
    return gspread.authorize(creds)


def col_letter(n: int) -> str:
    """將 1-based 整數欄號轉為 A1 欄名（1→A, 2→B, 27→AA）。"""
    result = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result = chr(65 + rem) + result
    return result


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


def latest_completed_quarter() -> str:
    """回傳最近一個已結算完畢的季度 key（例如 '2026-Q3'）。"""
    today = date.today()
    current_q = math.ceil(today.month / 3)
    if current_q == 1:
        return f"{today.year - 1}-Q4"
    return f"{today.year}-Q{current_q - 1}"


# ═══════════════════════════════════════════════════
# 讀取股票名單
# ═══════════════════════════════════════════════════
def load_stocks(gc: gspread.Client) -> List[Dict[str, str]]:
    """僅回傳個股（排除 TAIEX / TPEx）、H欄為 TRUE 且 E欄網址有效的項目。"""
    wl_doc_id, wl_gid = parse_sheet_url(WATCHLIST_URL)
    wl_sh = gc.open_by_key(wl_doc_id)
    wl_ws = wl_sh.get_worksheet_by_id(int(wl_gid)) if wl_gid else wl_sh.sheet1

    wl_values = wl_ws.get_all_values()
    if len(wl_values) < 2:
        print("✗ 股票名單 Google Sheet 無資料")
        return []

    stocks: List[Dict[str, str]] = []
    for row in wl_values[1:]:
        while len(row) <= COL_FLAG_QUARTERLY:
            row.append("")

        sid = row[COL_STOCK_ID].strip()
        sname = row[COL_STOCK_NAME].strip()
        q_url = row[COL_SHEET_QUARTERLY].strip()
        enabled = is_true(row[COL_FLAG_QUARTERLY])

        if not sid or sid in EXCLUDED_IDS:
            continue
        if not enabled:
            continue
        if not q_url.startswith("https://"):
            print(f"  ⚠ 略過 {sid} {sname}（E欄 google_sheet_quarterly 網址無效）")
            continue

        stocks.append({
            "stock_id": sid,
            "stock_name": sname,
            "google_sheet_quarterly": q_url,
        })
    return stocks


# ═══════════════════════════════════════════════════
# FinMind 非同步抓取與資料整理
# ═══════════════════════════════════════════════════
async def fetch_api(
    session: aiohttp.ClientSession,
    dataset: str,
    stock_id: str,
    start_date: str,
) -> List[dict]:
    params = {"dataset": dataset, "data_id": stock_id, "start_date": start_date}
    async with session.get(FINMIND_BASE, params=params, timeout=aiohttp.ClientTimeout(total=60)) as resp:
        resp.raise_for_status()
        data = await resp.json()
    return data.get("data", [])


async def fetch_stock_all_apis(
    session: aiohttp.ClientSession,
    stock_id: str,
    start_date: str,
) -> Dict[str, List[dict]]:
    tasks = {
        key: fetch_api(session, info["dataset"], stock_id, start_date)
        for key, info in APIS.items()
    }
    results = await asyncio.gather(*tasks.values(), return_exceptions=True)
    return {
        key: ([] if isinstance(r, Exception) else r)
        for key, r in zip(tasks.keys(), results)
    }


def parse_records(api_data: Dict[str, List[dict]]) -> Dict[str, Dict[str, Any]]:
    merged: Dict[str, Dict[str, Any]] = {}

    def to_quarter_key(date_str: str) -> str:
        try:
            d = datetime.strptime(date_str[:10], "%Y-%m-%d")
            q = math.ceil(d.month / 3)
            return f"{d.year}-Q{q}"
        except ValueError:
            return date_str[:10]

    for api_key in ("balance_sheet", "income_statement", "cash_flow"):
        for r in api_data.get(api_key, []):
            q_key = to_quarter_key(r.get("date", ""))
            field = r.get("type", "")
            value = r.get("value", None)
            if not q_key or not field:
                continue
            if q_key not in merged:
                merged[q_key] = {"_date_raw": r.get("date", "")[:10]}
            merged[q_key][field] = value

    for r in api_data.get("dividend", []):
        div_date = str(r.get("CashDividendPaymentDate", "") or "").strip()
        if not div_date:
            div_date = str(r.get("StockExDividendTradingDate", "") or "").strip()

        if div_date:
            q_key = to_quarter_key(div_date)
            date_raw = div_date[:10]
        else:
            year_str = str(r.get("date", ""))[:4]
            q_key = f"{year_str}-Q4"
            date_raw = f"{year_str}-12-31"

        if q_key not in merged:
            merged[q_key] = {"_date_raw": date_raw}

        for field in APIS["dividend"]["fields"]:
            if field in r:
                merged[q_key][field] = r[field]

    return merged


def save_cache(stock_id: str, quarter_data: Dict[str, dict]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"quarterly_{stock_id}.json"
    existing: Dict[str, dict] = {}
    if path.exists():
        try:
            with open(path, encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            existing = {}

    existing.update(quarter_data)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)


def load_cache(stock_id: str) -> Dict[str, dict]:
    path = CACHE_DIR / f"quarterly_{stock_id}.json"
    if path.exists():
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


async def fetch_all(stocks: List[Dict[str, str]]) -> Dict[str, Dict[str, dict]]:
    results: Dict[str, Dict[str, dict]] = {}
    start_dates: Dict[str, str] = {}

    for stock in stocks:
        sid = stock["stock_id"]
        cache_latest = DEFAULT_START_DATE
        cache_data = load_cache(sid)
        if cache_data:
            dates = [d.get("_date_raw") for d in cache_data.values() if d.get("_date_raw")]
            if dates:
                dates.sort(reverse=True)
                latest_raw = dates[0]
                try:
                    latest_dt = datetime.strptime(latest_raw[:10], "%Y-%m-%d")
                    cache_latest = (latest_dt - timedelta(days=90)).strftime("%Y-%m-%d")
                except ValueError:
                    cache_latest = latest_raw
        start_dates[sid] = cache_latest
        print(f"  [{sid}] 起始日期 (本地快取 -90天): {cache_latest}")

    connector = aiohttp.TCPConnector(limit=20)
    async with aiohttp.ClientSession(connector=connector) as session:
        ids = [s["stock_id"] for s in stocks]
        coros = [fetch_stock_all_apis(session, sid, start_dates[sid]) for sid in ids]
        fetched = await asyncio.gather(*coros, return_exceptions=True)

    for sid, result in zip(ids, fetched):
        if isinstance(result, Exception):
            print(f"  [{sid}] ⚠ 抓取失敗: {result}")
            results[sid] = load_cache(sid)
        else:
            new_data = parse_records(result)
            print(f"  [{sid}] 抓取 {sum(len(v) for v in result.values())} 筆 → {len(new_data)} 季")
            save_cache(sid, new_data)
            results[sid] = load_cache(sid)

    return results


# ═══════════════════════════════════════════════════
# 公式與寫入 Google Sheet
# ═══════════════════════════════════════════════════
def make_formulas(col: int) -> Dict[int, str]:
    c = col_letter(col)
    nc = col_letter(col + 1)
    return {
        # ROE = 稅後淨利(32) / ((本期權益(26) + 上期權益(nc26)) / 2)
        4: f'=IF(COUNT({c}32, {c}26, {nc}26) < 3, "-", {c}32 / (({c}26 + {nc}26) / 2))',
        # 毛利率 = 毛利(29) / 營收(28)
        5: f'=IF(COUNT({c}29, {c}28) < 2, "-", {c}29 / {c}28)',
        # 營業利益率 = 營業利益(30) / 營收(28)
        6: f'=IF(COUNT({c}30, {c}28) < 2, "-", {c}30 / {c}28)',
        # 稅後淨利率 = 稅後淨利(32) / 營收(28)
        7: f'=IF(COUNT({c}32, {c}28) < 2, "-", {c}32 / {c}28)',
        # 負債率 = 負債總額(23) / 資產總額(16)
        8: f'=IF(COUNT({c}23, {c}16) < 2, "-", {c}23 / {c}16)',
    }


def write_to_sheet(
    worksheet: gspread.Worksheet,
    quarter_data: Dict[str, dict],
    max_retries: int = 4,
) -> bool:
    if not quarter_data:
        print("    ⚠ 無資料可寫入")
        return False

    max_q = latest_completed_quarter()
    filtered_data = {k: v for k, v in quarter_data.items() if k <= max_q}
    if len(filtered_data) < len(quarter_data):
        removed = sorted(set(quarter_data.keys()) - set(filtered_data.keys()), reverse=True)
        print(f"    🔍 過濾未結算季度: {', '.join(removed)}（上限: {max_q}）")
        quarter_data = filtered_data

    if not quarter_data:
        print("    ⚠ 過濾後無已結算季度資料可寫入")
        return False

    sorted_quarters = sorted(quarter_data.keys(), reverse=True)
    n_cols = len(sorted_quarters)
    start_col = 2  # B欄起
    all_rows = sorted(ROW_TO_FIELD.keys())

    updates = []
    for col_offset, q_key in enumerate(sorted_quarters):
        col_num = start_col + col_offset
        q_dict = quarter_data[q_key]
        formulas = make_formulas(col_num)

        for row in all_rows:
            field = ROW_TO_FIELD[row]
            if row in formulas:
                value = formulas[row]
            elif field == "date":
                value = q_key
            elif field is not None:
                raw = q_dict.get(field)
                value = "-" if (raw is None or raw == "") else raw
            else:
                value = ""

            updates.append({
                "range": f"{col_letter(col_num)}{row}",
                "values": [[value]],
            })

    needed_cols = start_col + n_cols - 1
    clear_end_col = col_letter(needed_cols + 5)
    clear_range = f"B1:{clear_end_col}{MAX_ROW}"

    for attempt in range(1, max_retries + 1):
        try:
            current_cols = worksheet.col_count
            if needed_cols > current_cols:
                worksheet.resize(rows=worksheet.row_count, cols=needed_cols + 5)
                print(f"    📐 工作表欄數擴充至 {needed_cols + 5} 欄（原 {current_cols} 欄）")

            worksheet.batch_clear([clear_range])
            worksheet.batch_update(updates, value_input_option="USER_ENTERED")
            print(f"    ✅ 已寫入 {n_cols} 季資料（{len(updates)} 個儲存格）")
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
    print(f"🚀 開始更新每季財報  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 55)

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    gc = get_gspread_client()

    stocks = load_stocks(gc)
    if not stocks:
        print("💡 沒有需要更新每季財報的標的，結束。")
        return

    print(f"\n📋 共 {len(stocks)} 支股票待處理")
    for s in stocks:
        print(f"   {s['stock_id']} {s['stock_name']}")

    print("\n" + "─" * 55)
    print("Step 1｜從 FinMind API 並行抓取財報資料")
    print("─" * 55)
    all_data = asyncio.run(fetch_all(stocks))

    print("\n" + "─" * 55)
    print("Step 2｜批次覆寫至 Google Sheet")
    print("─" * 55)
    ok_count = 0
    fail_list: List[str] = []

    for stock in stocks:
        sid = stock["stock_id"]
        sname = stock["stock_name"]
        q_url = stock["google_sheet_quarterly"]
        data = all_data.get(sid, {})

        print(f"\n  [{sid}] {sname}")
        if not data:
            data = load_cache(sid)
            if data:
                print(f"    ⚠ 使用本地快取（{len(data)} 季）")
            else:
                print("    ⛔ 無資料可寫入，略過")
                fail_list.append(sid)
                continue

        try:
            ss_id, gid = parse_sheet_url(q_url)
            ss = gc.open_by_key(ss_id)
            ws = ss.get_worksheet_by_id(int(gid)) if gid else ss.sheet1
            if write_to_sheet(ws, data):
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
