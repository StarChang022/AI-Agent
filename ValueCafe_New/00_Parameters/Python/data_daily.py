#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
每日交易數據更新程式 (data_daily.py)
──────────────────────────────────────────────────────────────────────────────────
用途說明：
  1. 讀取「🟢 股票名單」Google Sheet，檢查 [F欄] daily 是否為 TRUE。
     - A欄：stock_id（股票代號，含 TAIEX 加權指數、TPEx 櫃買指數）
     - B欄：stock_name（股票名稱）
     - C欄：google_sheet_daily（每日交易數據 Google Sheet 連結）
     - F欄：daily（TRUE 時才執行更新）
  2. 透過 FinMind API (https://finmind.github.io/) 抓取最新每日交易數據：
     - 個股：股價、三大法人買賣超、融資融券、本益比
       (TaiwanStockPrice / TaiwanStockInstitutionalInvestorsBuySell /
        TaiwanStockMarginPurchaseShortSale / TaiwanStockPER)
     - TAIEX 加權指數：指數價量、三大法人、融資融券
       (TaiwanStockPrice / TaiwanStockTotalInstitutionalInvestors /
        TaiwanStockTotalMarginPurchaseShortSale)
     - TPEx 櫃買指數：指數價量 (TaiwanStockPrice)
  3. 優先參考本地快取決定增量抓取起始日期（最新日期所在月份月初；
     若無既有資料則從 2020-01-01 開始；可透過環境變數 FORCE_START_DATE 覆蓋），
     合併新舊資料、去除重複日期、依日期新到舊排序。
  4. 填入移動平均線與平均成交量（或成交金額）的 Google Sheet 公式，
     從第 2 列開始覆寫至 C 欄指定的試算表並套用數字格式（保留第 1 列標題）。
  5. 本地快取檔案存放於本程式目錄下的 `.cache/` 資料夾。

執行方式：
  python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/data_daily.py"
──────────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import asyncio
import os
import time
import urllib.parse
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import aiohttp
import gspread
import numpy as np
import pandas as pd


# ═══════════════════════════════════════════════════
# 路徑與常數設定
# ═══════════════════════════════════════════════════
SCRIPT_DIR      = Path(__file__).resolve().parent
VALUECAFE_DIR   = SCRIPT_DIR.parents[1]
CREDENTIAL_PATH = SCRIPT_DIR / "rosy-zoo-447904-j1-a600c9e990ca.json"
CACHE_DIR       = SCRIPT_DIR / ".cache"
STOCKS_CSV_DIR  = VALUECAFE_DIR / "00_Storage" / "stocks"

# 🟢 股票名單 Google Sheet
WATCHLIST_URL = "https://docs.google.com/spreadsheets/d/1MuJgPwiJpjyU8LXevCxUKsbsLPpMT7H9J2wnPcVqIpE/edit?gid=1951214900#gid=1951214900"

# FinMind API 端點
BASE_URL = "https://api.finmindtrade.com/api/v4/data"

# 固定欄位索引（避免標題列重複名稱導致 dict 覆蓋）
COL_STOCK_ID     = 0  # A欄: stock_id
COL_STOCK_NAME   = 1  # B欄: stock_name
COL_SHEET_DAILY  = 2  # C欄: google_sheet_daily
COL_FLAG_DAILY   = 5  # F欄: daily

INDEX_IDS = {"TAIEX", "TPEx"}
DEFAULT_START_DATE = "2020-01-01"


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
        print(f"✗ 無法解析網址 {url}: {e}")
        return None, None


def is_true(val) -> bool:
    """判斷儲存格是否為 TRUE。"""
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.strip().upper() == "TRUE"
    return False


def clean_formula(formula: str) -> str:
    return formula.replace("\n", "").replace("\t", "").strip()


def safe_value(val):
    """將 NA / NaN / inf 轉為空字串，並將含千分位的數字字串轉回 int/float。"""
    if val is None:
        return ""
    try:
        if pd.isna(val):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(val, (np.integer, int)) and not isinstance(val, bool):
        return int(val)
    if isinstance(val, (np.floating, float)):
        if np.isnan(val) or np.isinf(val):
            return ""
        return float(val)
    if isinstance(val, str):
        val_clean = val.replace(",", "").strip()
        if val_clean == "":
            return ""
        try:
            f = float(val_clean)
            if np.isnan(f) or np.isinf(f):
                return ""
            return int(f) if f.is_integer() else f
        except (ValueError, OverflowError):
            return val
    return val


def get_ma_formulas(row_index: int) -> List[str]:
    """
    產生第 row_index 列的 9 個移動平均公式：
      - 前 6 欄：收盤 ($E) 均線，讀取儀表板 $A$4~$A$9
      - 後 3 欄：成交量/成交金額 ($G) 均線，讀取儀表板 $B$4~$B$6
    （個股對應 P~X；TAIEX 對應 O~W；TPEx 對應 H~P）
    """
    ri = row_index
    a_refs = ["$A$4", "$A$5", "$A$6", "$A$7", "$A$8", "$A$9"]
    b_refs = ["$B$4", "$B$5", "$B$6"]

    close_formulas = [
        clean_formula(
            f"""=IF(COUNTA($D{ri}:$G{ri}) = 0, "", LET(N, '儀表板'!{ref}, range, OFFSET($E{ri}, 0, 0, N, 1), IF(OR(NOT(ISNUMBER($E{ri})), COUNT(range) < N), "-", AVERAGE(range))))"""
        )
        for ref in a_refs
    ]
    vol_formulas = [
        clean_formula(
            f"""=IF(COUNTA($D{ri}:$G{ri}) = 0, "", LET(N, '儀表板'!{ref}, range, OFFSET($G{ri}, 0, 0, N, 1), IF(OR(NOT(ISNUMBER($G{ri})), COUNT(range) < N), "-", AVERAGE(range))))"""
        )
        for ref in b_refs
    ]
    return close_formulas + vol_formulas


async def fetch_api(
    session: aiohttp.ClientSession,
    dataset: str,
    stock_id: str,
    start_date: str,
) -> Tuple[str, List[dict]]:
    """呼叫 FinMind API，回傳 (dataset, data_list)。"""
    url = f"{BASE_URL}?dataset={dataset}&data_id={stock_id}&start_date={start_date}"
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=60)) as response:
            if response.status == 200:
                data = await response.json()
                return dataset, data.get("data", [])
            print(f"  ✗ 無法取得 {dataset} ({stock_id})，狀態碼：{response.status}")
            return dataset, []
    except Exception as e:
        print(f"  ✗ 呼叫 {dataset} ({stock_id}) 發生例外：{e}")
        return dataset, []


def load_existing_data(
    gc: gspread.Client,
    stock_id: str,
    sheet_url: str,
    prefer_local_csv: bool = True,
) -> Tuple[str, pd.DataFrame, Optional[gspread.Worksheet]]:
    """
    開啟目標 Google Sheet 並取得既有資料與建議 start_date。
    - 個股優先讀取本地快取（.cache/{id}_daily.csv），其次讀取 00_Storage/stocks/{id}_daily.csv，
      皆無資料時才呼叫 worksheet.get_all_values()，以節省 Google Sheets API 配額。
    - 指數（TAIEX / TPEx）直接讀取 Google Sheet 以確保完整歷史一致。
    """
    start_date = DEFAULT_START_DATE
    df_old = pd.DataFrame()
    worksheet = None

    doc_id, gid = parse_gsheet_url(sheet_url)
    if not doc_id:
        print(f"  ✗ 無法解析 {stock_id} 的 google_sheet_daily 網址：{sheet_url}")
        return start_date, df_old, None

    if prefer_local_csv:
        for candidate in (CACHE_DIR / f"{stock_id}_daily.csv", STOCKS_CSV_DIR / f"{stock_id}_daily.csv"):
            if candidate.exists():
                try:
                    tmp = pd.read_csv(candidate)
                    if not tmp.empty and len(tmp.columns) > 0:
                        date_col = "日期" if "日期" in tmp.columns else tmp.columns[0]
                        dates = pd.to_datetime(tmp[date_col], errors="coerce")
                        if not dates.isna().all():
                            df_old = tmp
                            max_date = dates.max()
                            start_date = max_date.replace(day=1).strftime("%Y-%m-%d")
                            print(f"  本地 CSV ({candidate.name}) 最新日期：{max_date.strftime('%Y-%m-%d')}，自 {start_date} 抓取")
                            break
                except Exception as e:
                    print(f"  ⚠ 讀取本地 CSV {candidate} 失敗：{e}")

    try:
        sh = gc.open_by_key(doc_id)
        worksheet = sh.get_worksheet_by_id(int(gid)) if gid else sh.sheet1
        if df_old.empty:
            all_values = worksheet.get_all_values()
            if len(all_values) > 1:
                df_old = pd.DataFrame(all_values[1:], columns=all_values[0])
                date_col = "日期" if "日期" in df_old.columns else df_old.columns[0]
                dates = pd.to_datetime(df_old[date_col], errors="coerce")
                if not dates.isna().all():
                    max_date = dates.max()
                    start_date = max_date.replace(day=1).strftime("%Y-%m-%d")
                    print(f"  Google Sheet 最新日期：{max_date.strftime('%Y-%m-%d')}，自 {start_date} 抓取")
    except Exception as e:
        print(f"  ✗ 讀取 Google Sheet ({stock_id}) 失敗：{e}")

    force_start = os.environ.get("FORCE_START_DATE")
    if force_start:
        start_date = force_start
        print(f"  [環境變數] FORCE_START_DATE 覆蓋起始日期為：{start_date}")

    return start_date, df_old, worksheet


def update_sheet_with_retry(
    worksheet: gspread.Worksheet,
    clear_range: str,
    rows: List[list],
    formats: List[Tuple[str, str]],
    stock_id: str,
    max_retries: int = 4,
) -> bool:
    """清除舊範圍、寫入資料（USER_ENTERED）並套用數字格式；遇到 429 自動 backoff 重試。"""
    for attempt in range(1, max_retries + 1):
        try:
            worksheet.batch_clear([clear_range])
            if rows:
                worksheet.update(values=rows, range_name="A2", value_input_option="USER_ENTERED")
                for cell_range, pattern in formats:
                    worksheet.format(cell_range, {
                        "numberFormat": {"type": "NUMBER", "pattern": pattern}
                    })
            print(f"  ✅ {stock_id} 更新完成，共寫入 {len(rows)} 筆資料")
            return True
        except Exception as e:
            err_str = str(e)
            if ("429" in err_str or "Quota exceeded" in err_str) and attempt < max_retries:
                wait_sec = min(15 * (2 ** (attempt - 1)), 120)
                print(f"  ⚠ {stock_id} 觸發 Rate Limit，等待 {wait_sec}s 後重試 ({attempt}/{max_retries})...")
                time.sleep(wait_sec)
            else:
                print(f"  ✗ 寫入 Google Sheet ({stock_id}) 失敗：{e}")
                return False
    return False


def _header_formulas() -> List[str]:
    return [
        "='儀表板'!$A$4&'儀表板'!$A$3",
        "='儀表板'!$A$5&'儀表板'!$A$3",
        "='儀表板'!$A$6&'儀表板'!$A$3",
        "='儀表板'!$A$7&'儀表板'!$A$3",
        "='儀表板'!$A$8&'儀表板'!$A$3",
        "='儀表板'!$A$9&'儀表板'!$A$3",
        "='儀表板'!$B$4&'儀表板'!$B$3",
        "='儀表板'!$B$5&'儀表板'!$B$3",
        "='儀表板'!$B$6&'儀表板'!$B$3",
    ]


# ═══════════════════════════════════════════════════
# 1. 個股每日交易數據更新
# ═══════════════════════════════════════════════════
async def process_stock(
    session: aiohttp.ClientSession,
    gc: gspread.Client,
    stock_id: str,
    stock_name: str,
    sheet_url: str,
) -> bool:
    print(f"\n▶ [個股] 處理 {stock_id} {stock_name} ...")
    start_date, df_old, worksheet = load_existing_data(gc, stock_id, sheet_url, prefer_local_csv=True)
    if worksheet is None:
        return False

    datasets = [
        "TaiwanStockPrice",
        "TaiwanStockInstitutionalInvestorsBuySell",
        "TaiwanStockMarginPurchaseShortSale",
        "TaiwanStockPER",
    ]
    results = await asyncio.gather(*(fetch_api(session, ds, stock_id, start_date) for ds in datasets))
    data_dict = {ds: data for ds, data in results}

    df_price = pd.DataFrame(data_dict["TaiwanStockPrice"])
    if df_price.empty and df_old.empty:
        print(f"  ⚠ {stock_id} 無股價資料，略過")
        return False

    # 三大法人買賣超（轉張數）
    df_inst = pd.DataFrame(data_dict["TaiwanStockInstitutionalInvestorsBuySell"])
    if not df_inst.empty:
        df_inst["net_buy"] = df_inst["buy"] - df_inst["sell"]
        df_inst_pivot = (
            df_inst.pivot_table(index="date", columns="name", values="net_buy", aggfunc="sum")
            .reset_index()
        )
    else:
        df_inst_pivot = pd.DataFrame(columns=["date"])

    for col in ("Foreign_Investor", "Foreign_Dealer_Self", "Investment_Trust", "Dealer_self", "Dealer_Hedging"):
        if col not in df_inst_pivot.columns:
            df_inst_pivot[col] = 0.0
    df_inst_pivot.fillna(0, inplace=True)

    df_inst_pivot["H"] = ((df_inst_pivot["Foreign_Investor"] + df_inst_pivot["Foreign_Dealer_Self"]) / 1000).round()
    df_inst_pivot["I"] = (df_inst_pivot["Investment_Trust"] / 1000).round()
    df_inst_pivot["J"] = ((df_inst_pivot["Dealer_self"] + df_inst_pivot["Dealer_Hedging"]) / 1000).round()
    df_inst_pivot["K"] = df_inst_pivot["H"] + df_inst_pivot["I"] + df_inst_pivot["J"]

    # 融資融券
    df_margin = pd.DataFrame(data_dict["TaiwanStockMarginPurchaseShortSale"])
    if df_margin.empty:
        df_margin = pd.DataFrame(columns=["date", "MarginPurchaseTodayBalance", "ShortSaleTodayBalance"])

    # 本益比
    df_per = pd.DataFrame(data_dict["TaiwanStockPER"])
    if df_per.empty:
        df_per = pd.DataFrame(columns=["date", "PER"])

    # 合併新資料
    if not df_price.empty:
        df_new = pd.merge(
            df_price[["date", "open", "max", "min", "close", "spread", "Trading_Volume"]],
            df_inst_pivot[["date", "H", "I", "J", "K"]],
            on="date", how="left",
        )
        df_new = pd.merge(
            df_new,
            df_margin[["date", "MarginPurchaseTodayBalance", "ShortSaleTodayBalance"]],
            on="date", how="left",
        )
        df_new = pd.merge(df_new, df_per[["date", "PER"]], on="date", how="left")

        df_new["date"] = df_new["date"].str.replace("-", "/", regex=False)
        df_new["Trading_Volume"] = (df_new["Trading_Volume"] / 1000).round()
        df_new["MarginPurchaseTodayBalance"] = df_new["MarginPurchaseTodayBalance"].fillna(0)
        df_new["ShortSaleTodayBalance"] = df_new["ShortSaleTodayBalance"].fillna(0)
        df_new["N"] = np.where(
            df_new["MarginPurchaseTodayBalance"] > 0,
            (df_new["ShortSaleTodayBalance"] / df_new["MarginPurchaseTodayBalance"]) * 100,
            0.0,
        )
        df_new = df_new.fillna("")
    else:
        df_new = pd.DataFrame()

    # 合併舊資料（新資料優先）
    if not df_old.empty:
        col_map = {
            "交易日期": "date", "日期": "date", "開盤": "open", "最高": "max", "最低": "min",
            "收盤": "close", "漲跌": "spread", "成交股數": "Trading_Volume", "成交量": "Trading_Volume",
            "外資": "H", "投信": "I", "自營": "J", "法人合計": "K",
            "融資餘額": "MarginPurchaseTodayBalance", "融券餘額": "ShortSaleTodayBalance",
            "券資比%": "N", "本益比": "PER",
        }
        df_old_int = df_old.rename(columns=col_map)
        df_old_int = df_old_int.loc[:, ~df_old_int.columns.duplicated()]
        target_cols = list(dict.fromkeys(col_map.values()))
        df_old_int = df_old_int[[c for c in target_cols if c in df_old_int.columns]]
        if "date" in df_old_int.columns:
            df_old_int["date"] = df_old_int["date"].astype(str).str.replace("-", "/", regex=False)
        df = pd.concat([df_new, df_old_int], ignore_index=True).drop_duplicates(subset=["date"])
    else:
        df = df_new

    df["_date_dt"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["_date_dt"]).sort_values("_date_dt", ascending=False).drop(columns=["_date_dt"]).reset_index(drop=True)

    headers = [
        "日期", "開盤", "最高", "最低", "收盤", "漲跌", "成交股數",
        "外資", "投信", "自營", "法人合計", "融資餘額", "融券餘額", "券資比%", "本益比",
    ] + _header_formulas()

    rows: List[list] = []
    for i, r in df.iterrows():
        row_idx = i + 2
        row_data = [
            r.get("date", ""),
            safe_value(r.get("open", "")),
            safe_value(r.get("max", "")),
            safe_value(r.get("min", "")),
            safe_value(r.get("close", "")),
            safe_value(r.get("spread", "")),
            safe_value(r.get("Trading_Volume", "")),
            safe_value(r.get("H", "")),
            safe_value(r.get("I", "")),
            safe_value(r.get("J", "")),
            safe_value(r.get("K", "")),
            safe_value(r.get("MarginPurchaseTodayBalance", "")),
            safe_value(r.get("ShortSaleTodayBalance", "")),
            safe_value(r.get("N", "")),
            safe_value(r.get("PER", "")),
        ]
        row_data.extend(get_ma_formulas(row_idx))
        rows.append(row_data)

    # 儲存本地快取
    cache_csv = CACHE_DIR / f"{stock_id}_daily.csv"
    pd.DataFrame(rows, columns=headers).to_csv(cache_csv, index=False, encoding="utf-8-sig")

    return update_sheet_with_retry(
        worksheet=worksheet,
        clear_range="A2:X9999",
        rows=rows,
        formats=[("B2:F9999", "#,##0.00"), ("G2:K9999", "#,##0")],
        stock_id=stock_id,
    )


# ═══════════════════════════════════════════════════
# 2. 加權指數 (TAIEX) 每日交易數據更新
# ═══════════════════════════════════════════════════
async def process_taiex(
    session: aiohttp.ClientSession,
    gc: gspread.Client,
    sheet_url: str,
) -> bool:
    stock_id = "TAIEX"
    print(f"\n▶ [加權指數] 處理 {stock_id} ...")
    start_date, df_old, worksheet = load_existing_data(gc, stock_id, sheet_url, prefer_local_csv=False)
    if worksheet is None:
        return False

    datasets = [
        "TaiwanStockPrice",
        "TaiwanStockTotalInstitutionalInvestors",
        "TaiwanStockTotalMarginPurchaseShortSale",
    ]
    results = await asyncio.gather(*(fetch_api(session, ds, stock_id, start_date) for ds in datasets))
    data_dict = {ds: data for ds, data in results}

    df_price = pd.DataFrame(data_dict["TaiwanStockPrice"])
    if df_price.empty:
        print("  ✗ FinMind API 未回傳 TAIEX 交易資訊，略過")
        return False

    money_col = (
        "Trading_money" if "Trading_money" in df_price.columns
        else ("Trading_Amount" if "Trading_Amount" in df_price.columns else None)
    )
    df_price["Trading_money_fmt"] = (df_price[money_col] / 1e8).round(0).astype("Int64") if money_col else 0

    df_inst_raw = pd.DataFrame(data_dict["TaiwanStockTotalInstitutionalInvestors"])
    if not df_inst_raw.empty:
        df_inst_raw["net_buy"] = df_inst_raw["buy"] - df_inst_raw["sell"]
        df_inst_pivot = (
            df_inst_raw.pivot_table(index="date", columns="name", values="net_buy", aggfunc="sum")
            .reset_index()
        )
    else:
        df_inst_pivot = pd.DataFrame(columns=["date"])

    for col in ("Foreign_Investor", "Foreign_Dealer_Self", "Investment_Trust", "Dealer_self", "Dealer_Hedging"):
        if col not in df_inst_pivot.columns:
            df_inst_pivot[col] = 0.0
    df_inst_pivot.fillna(0, inplace=True)

    df_inst_pivot["H"] = ((df_inst_pivot["Foreign_Investor"] + df_inst_pivot["Foreign_Dealer_Self"]) / 1000).round(0).astype("Int64")
    df_inst_pivot["I"] = (df_inst_pivot["Investment_Trust"] / 1000).round(0).astype("Int64")
    df_inst_pivot["J"] = ((df_inst_pivot["Dealer_self"] + df_inst_pivot["Dealer_Hedging"]) / 1000).round(0).astype("Int64")
    df_inst_pivot["K"] = df_inst_pivot["H"] + df_inst_pivot["I"] + df_inst_pivot["J"]

    df_margin_raw = pd.DataFrame(data_dict["TaiwanStockTotalMarginPurchaseShortSale"])
    if not df_margin_raw.empty:
        df_margin_pivot = (
            df_margin_raw.pivot_table(index="date", columns="name", values="TodayBalance", aggfunc="sum")
            .reset_index()
        )
    else:
        df_margin_pivot = pd.DataFrame(columns=["date"])

    for col in ("MarginPurchase", "ShortSale"):
        if col not in df_margin_pivot.columns:
            df_margin_pivot[col] = 0

    df_new = pd.merge(
        df_price[["date", "open", "max", "min", "close", "spread", "Trading_money_fmt"]],
        df_inst_pivot[["date", "H", "I", "J", "K"]],
        on="date", how="left",
    )
    df_new = pd.merge(df_new, df_margin_pivot[["date", "MarginPurchase", "ShortSale"]], on="date", how="left")
    df_new["MarginPurchase"] = df_new["MarginPurchase"].fillna(0).astype("Int64")
    df_new["ShortSale"] = df_new["ShortSale"].fillna(0).astype("Int64")
    df_new["N"] = np.where(
        df_new["MarginPurchase"] > 0,
        (df_new["ShortSale"] / df_new["MarginPurchase"]) * 100,
        0.0,
    )
    df_new["date"] = df_new["date"].str.replace("-", "/", regex=False)

    if not df_old.empty:
        col_map = {
            "交易日期": "date", "日期": "date", "開盤": "open", "最高": "max", "最低": "min",
            "收盤": "close", "漲跌": "spread", "成交金額": "Trading_money_fmt", "成交量": "Trading_money_fmt",
            "外資": "H", "投信": "I", "自營": "J", "法人合計": "K",
            "融資餘額": "MarginPurchase", "融券餘額": "ShortSale", "券資比%": "N",
        }
        df_old_int = df_old.rename(columns=col_map)
        df_old_int = df_old_int.loc[:, ~df_old_int.columns.duplicated()]
        target_cols = list(dict.fromkeys(col_map.values()))
        df_old_int = df_old_int[[c for c in target_cols if c in df_old_int.columns]]
        if "date" in df_old_int.columns:
            df_old_int["date"] = df_old_int["date"].astype(str).str.replace("-", "/", regex=False)
        df = pd.concat([df_new, df_old_int], ignore_index=True).drop_duplicates(subset=["date"])
    else:
        df = df_new

    df["_date_dt"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["_date_dt"]).sort_values("_date_dt", ascending=False).drop(columns=["_date_dt"]).reset_index(drop=True)

    headers = [
        "日期", "開盤", "最高", "最低", "收盤", "漲跌", "成交金額",
        "外資", "投信", "自營", "法人合計", "融資餘額", "融券餘額", "券資比%",
    ] + _header_formulas()

    rows: List[list] = []
    for i, r in df.iterrows():
        row_idx = i + 2
        row_data = [
            r.get("date", ""),
            safe_value(r.get("open", "")),
            safe_value(r.get("max", "")),
            safe_value(r.get("min", "")),
            safe_value(r.get("close", "")),
            safe_value(r.get("spread", "")),
            safe_value(r.get("Trading_money_fmt", "")),
            safe_value(r.get("H", "")),
            safe_value(r.get("I", "")),
            safe_value(r.get("J", "")),
            safe_value(r.get("K", "")),
            safe_value(r.get("MarginPurchase", "")),
            safe_value(r.get("ShortSale", "")),
            safe_value(r.get("N", "")),
        ]
        row_data.extend(get_ma_formulas(row_idx))
        rows.append(row_data)

    cache_csv = CACHE_DIR / "TAIEX_daily.csv"
    pd.DataFrame(rows, columns=headers).to_csv(cache_csv, index=False, encoding="utf-8-sig")

    return update_sheet_with_retry(
        worksheet=worksheet,
        clear_range="A2:W9999",
        rows=rows,
        formats=[("B2:F9999", "#,##0.00"), ("G2:G9999", "#,##0"), ("H2:K9999", "#,##0")],
        stock_id=stock_id,
    )


# ═══════════════════════════════════════════════════
# 3. 櫃買指數 (TPEx) 每日交易數據更新
# ═══════════════════════════════════════════════════
async def process_tpex(
    session: aiohttp.ClientSession,
    gc: gspread.Client,
    sheet_url: str,
) -> bool:
    stock_id = "TPEx"
    print(f"\n▶ [櫃買指數] 處理 {stock_id} ...")
    start_date, df_old, worksheet = load_existing_data(gc, stock_id, sheet_url, prefer_local_csv=False)
    if worksheet is None:
        return False

    _, raw_data = await fetch_api(session, "TaiwanStockPrice", stock_id, start_date)
    df_price = pd.DataFrame(raw_data)
    if df_price.empty:
        print("  ✗ FinMind API 未回傳 TPEx 交易資訊，略過")
        return False

    money_col = (
        "Trading_money" if "Trading_money" in df_price.columns
        else ("Trading_Amount" if "Trading_Amount" in df_price.columns else None)
    )
    df_price["Trading_money_fmt"] = (df_price[money_col] / 1e8).round(0).astype("Int64") if money_col else 0
    df_price["date"] = df_price["date"].str.replace("-", "/", regex=False)
    df_new = df_price[["date", "open", "max", "min", "close", "spread", "Trading_money_fmt"]].copy()

    if not df_old.empty:
        col_map = {
            "交易日期": "date", "日期": "date", "開盤": "open", "最高": "max", "最低": "min",
            "收盤": "close", "漲跌": "spread", "成交金額": "Trading_money_fmt", "成交量": "Trading_money_fmt",
        }
        df_old_int = df_old.rename(columns=col_map)
        df_old_int = df_old_int.loc[:, ~df_old_int.columns.duplicated()]
        target_cols = list(dict.fromkeys(col_map.values()))
        df_old_int = df_old_int[[c for c in target_cols if c in df_old_int.columns]]
        if "date" in df_old_int.columns:
            df_old_int["date"] = df_old_int["date"].astype(str).str.replace("-", "/", regex=False)
        df = pd.concat([df_new, df_old_int], ignore_index=True).drop_duplicates(subset=["date"])
    else:
        df = df_new

    df["_date_dt"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["_date_dt"]).sort_values("_date_dt", ascending=False).drop(columns=["_date_dt"]).reset_index(drop=True)

    headers = ["日期", "開盤", "最高", "最低", "收盤", "漲跌", "成交金額"] + _header_formulas()

    rows: List[list] = []
    for i, r in df.iterrows():
        row_idx = i + 2
        row_data = [
            r.get("date", ""),
            safe_value(r.get("open", "")),
            safe_value(r.get("max", "")),
            safe_value(r.get("min", "")),
            safe_value(r.get("close", "")),
            safe_value(r.get("spread", "")),
            safe_value(r.get("Trading_money_fmt", "")),
        ]
        row_data.extend(get_ma_formulas(row_idx))
        rows.append(row_data)

    cache_csv = CACHE_DIR / "TPEx_daily.csv"
    pd.DataFrame(rows, columns=headers).to_csv(cache_csv, index=False, encoding="utf-8-sig")

    return update_sheet_with_retry(
        worksheet=worksheet,
        clear_range="A2:P9999",
        rows=rows,
        formats=[("B2:F9999", "#,##0.00"), ("G2:G9999", "#,##0")],
        stock_id=stock_id,
    )


# ═══════════════════════════════════════════════════
# 主程式
# ═══════════════════════════════════════════════════
async def main():
    start_all = time.time()
    print("=" * 60)
    print(f"🚀 開始執行每日交易數據更新  {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    gc = gspread.service_account(filename=str(CREDENTIAL_PATH))

    wl_doc_id, wl_gid = parse_gsheet_url(WATCHLIST_URL)
    if not wl_doc_id:
        print(f"✗ 無法解析股票名單網址：{WATCHLIST_URL}")
        return

    wl_sh = gc.open_by_key(wl_doc_id)
    wl_ws = wl_sh.get_worksheet_by_id(int(wl_gid)) if wl_gid else wl_sh.sheet1
    wl_values = wl_ws.get_all_values()
    if len(wl_values) < 2:
        print("✗ 股票名單無資料，結束。")
        return

    targets: List[Tuple[str, str, str]] = []
    for row in wl_values[1:]:
        while len(row) <= COL_FLAG_DAILY:
            row.append("")
        stock_id = row[COL_STOCK_ID].strip()
        stock_name = row[COL_STOCK_NAME].strip()
        sheet_url = row[COL_SHEET_DAILY].strip()
        enabled = is_true(row[COL_FLAG_DAILY])

        if not stock_id:
            continue
        if not enabled:
            print(f"  💡 略過 {stock_id} {stock_name}（F欄 daily 非 TRUE）")
            continue
        if not sheet_url.startswith("https://"):
            print(f"  ⚠ 略過 {stock_id} {stock_name}（C欄 google_sheet_daily 網址無效）")
            continue
        targets.append((stock_id, stock_name, sheet_url))

    if not targets:
        print("\n💡 沒有需要更新每日交易數據的標的，結束。")
        return

    print(f"\n📋 共 {len(targets)} 檔標的待更新")

    ok_count = 0
    fail_list: List[str] = []
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=10)) as session:
        for stock_id, stock_name, sheet_url in targets:
            if stock_id == "TAIEX":
                ok = await process_taiex(session, gc, sheet_url)
            elif stock_id == "TPEx":
                ok = await process_tpex(session, gc, sheet_url)
            else:
                ok = await process_stock(session, gc, stock_id, stock_name, sheet_url)

            if ok:
                ok_count += 1
            else:
                fail_list.append(stock_id)

    elapsed = time.time() - start_all
    print("\n" + "=" * 60)
    print(f"🎉 每日交易數據更新完成！成功：{ok_count}，失敗：{len(fail_list)}")
    if fail_list:
        print(f"   失敗標的：{', '.join(fail_list)}")
    print(f"⏱️ 總耗時：{elapsed:.2f} 秒")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
