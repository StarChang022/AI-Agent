#!/usr/bin/env python3
"""自動抓取並增量更新 Indices 與 Trends JSON 歷史數據。

支援來源：
1. Yahoo Finance Chart API：美／亞 8 大指數、美元指數 (DXY)、日圓匯率 (USD/JPY)、VIX
2. FinMind API：台股加權指數 (TAIEX)、櫃買指數 (TPEx)、台指期外資淨空單
3. 美國財政部官方殖利率曲線 CSV：美國 10 年期／2 年期公債殖利率
4. 台灣期交所官方外匯 CSV：新台幣兌美元銀行間收盤匯率 (USD/TWD)

預設行為：讀取各 JSON 最新日期，重刷最近 7 天（--days 7）並補齊最新已收盤交易日。
"""

import argparse
import csv
import datetime
import io
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

# ──────────────────────────────────────────────
# 路徑與資料集設定
# ──────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "00_Storage" / "data"
INDICES_DIR = DATA_DIR / "Indices"
TRENDS_DIR = DATA_DIR / "Trends"

FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
UST_CSV_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all"
    "?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv"
)
TAIFEX_FX_URL = "https://www.taifex.com.tw/cht/3/dailyFXRateDown"

# 所有需維護的 17 份 JSON 設定
TARGETS = [
    # ── Indices (10 檔) ──────────────────────────
    {"path": INDICES_DIR / "TWSE.json", "source": "finmind_price", "query_id": "TAIEX", "region": "TW", "name": "台股加權指數 TWSE", "symbol": "^TWII", "decimals": 2},
    {"path": INDICES_DIR / "TPEx.json", "source": "finmind_price", "query_id": "TPEx", "region": "TW", "name": "台股櫃買指數 TPEx", "symbol": "TPEx", "decimals": 2},
    {"path": INDICES_DIR / "SOX.json", "source": "yahoo", "query_id": "^SOX", "region": "US", "name": "費城半導體 SOX", "symbol": "^SOX", "decimals": 2},
    {"path": INDICES_DIR / "Nasdaq.json", "source": "yahoo", "query_id": "^IXIC", "region": "US", "name": "那斯達克 Nasdaq", "symbol": "^IXIC", "decimals": 2},
    {"path": INDICES_DIR / "SP500.json", "source": "yahoo", "query_id": "^GSPC", "region": "US", "name": "標普500 S&P500", "symbol": "^GSPC", "decimals": 2},
    {"path": INDICES_DIR / "DowJones.json", "source": "yahoo", "query_id": "^DJI", "region": "US", "name": "道瓊指數 DowJones", "symbol": "^DJI", "decimals": 2},
    {"path": INDICES_DIR / "NIKKEI.json", "source": "yahoo", "query_id": "^N225", "region": "JP", "name": "日經指數 NIKKEI", "symbol": "^N225", "decimals": 2},
    {"path": INDICES_DIR / "KOSPI.json", "source": "yahoo", "query_id": "^KS11", "region": "KR", "name": "南韓綜合指數 KOSPI", "symbol": "^KS11", "decimals": 2},
    {"path": INDICES_DIR / "HSI.json", "source": "yahoo", "query_id": "^HSI", "region": "HK", "name": "恒生指數 HSI", "symbol": "^HSI", "decimals": 2},
    {"path": INDICES_DIR / "SSE.json", "source": "yahoo", "query_id": "000001.SS", "region": "CN", "name": "上證指數 SSE", "symbol": "000001.SS", "decimals": 2},
    # ── Trends (7 檔) ───────────────────────────
    {"path": TRENDS_DIR / "US-10yr-bond.json", "source": "treasury", "query_id": "10 Yr", "region": "US", "name": "美國 10 年期公債殖利率", "symbol": "DGS10", "unit": "%", "decimals": 2},
    {"path": TRENDS_DIR / "US-2yr-bond.json", "source": "treasury", "query_id": "2 Yr", "region": "US", "name": "美國 2 年期公債殖利率", "symbol": "DGS2", "unit": "%", "decimals": 2},
    {"path": TRENDS_DIR / "USD-Index.json", "source": "yahoo", "query_id": "DX-Y.NYB", "region": "US", "name": "美元指數 (DXY)", "symbol": "DX-Y.NYB", "unit": "pt", "decimals": 2},
    {"path": TRENDS_DIR / "USD-JPY.json", "source": "yahoo", "query_id": "JPY=X", "region": "JP", "name": "日圓匯率 (USD/JPY)", "symbol": "JPY=X", "unit": "JPY", "decimals": 2},
    {"path": TRENDS_DIR / "USD-TWD.json", "source": "taifex_fx", "query_id": "美元／新台幣", "region": "TW", "name": "新台幣匯率 (USD/TWD)", "symbol": "USD/TWD", "unit": "元", "decimals": 3},
    {"path": TRENDS_DIR / "VIX.json", "source": "yahoo", "query_id": "^VIX", "region": "US", "name": "美股 VIX 恐慌指數", "symbol": "^VIX", "unit": "pt", "decimals": 2},
    {"path": TRENDS_DIR / "Net-Short.json", "source": "finmind_fut", "query_id": "TX", "region": "TW", "name": "台指期外資淨空單", "symbol": "TX_FOREIGN_NET_SHORT", "unit": "口", "decimals": 0},
]


def create_session() -> requests.Session:
    """建立共用 HTTP Session。"""
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"})
    return session


# ──────────────────────────────────────────────
# 4 大資料來源抓取函式，統一回傳 Dict[date_str, float]
# ──────────────────────────────────────────────
def fetch_yahoo(session: requests.Session, symbol: str, start_date: datetime.date, end_date: datetime.date) -> Dict[str, float]:
    """從 Yahoo Finance Chart API 抓取已收盤的每日收盤價。"""
    p1 = int(datetime.datetime.combine(start_date, datetime.time.min, tzinfo=datetime.timezone.utc).timestamp())
    p2 = int(datetime.datetime.combine(end_date + datetime.timedelta(days=2), datetime.time.min, tzinfo=datetime.timezone.utc).timestamp())
    url = YAHOO_CHART_URL.format(symbol=requests.utils.quote(symbol, safe=""))
    resp = session.get(url, params={"period1": p1, "period2": p2, "interval": "1d"}, timeout=20)
    resp.raise_for_status()
    payload = resp.json()

    result = (payload.get("chart", {}).get("result") or [None])[0]
    if not result:
        raise ValueError(f"Yahoo 回傳空結果: {payload.get('chart', {}).get('error')}")

    meta = result["meta"]
    tz_off = meta.get("gmtoffset", 0)
    reg = meta.get("currentTradingPeriod", {}).get("regular", {})
    reg_end_ts = reg.get("end", 0)
    now_ts = datetime.datetime.now(datetime.timezone.utc).timestamp()

    reg_date = (
        datetime.datetime.fromtimestamp(reg["start"] + tz_off, tz=datetime.timezone.utc).strftime("%Y-%m-%d")
        if "start" in reg
        else None
    )
    rm_time = meta.get("regularMarketTime")
    rm_date = (
        datetime.datetime.fromtimestamp(rm_time + tz_off, tz=datetime.timezone.utc).strftime("%Y-%m-%d")
        if rm_time
        else None
    )

    timestamps = result.get("timestamp") or []
    closes = result.get("indicators", {}).get("quote", [{}])[0].get("close") or []

    series: Dict[str, float] = {}
    for ts, close in zip(timestamps, closes):
        dt = datetime.datetime.fromtimestamp(ts + tz_off, tz=datetime.timezone.utc).strftime("%Y-%m-%d")
        # 排除尚未收盤的盤中交易日，避免將盤中即時價誤記為收盤價
        if reg_date and (dt > reg_date or (dt == reg_date and now_ts < reg_end_ts)):
            continue
        # 日／韓指數剛收盤時陣列末筆偶為 None，改用已確認收盤的 regularMarketPrice 補齊
        if close is None and dt == rm_date and reg_date and (dt < reg_date or now_ts >= reg_end_ts):
            close = meta.get("regularMarketPrice")
        if close is not None:
            series[dt] = float(close)
    return series


def fetch_finmind_price(session: requests.Session, stock_id: str, start_date: datetime.date) -> Dict[str, float]:
    """從 FinMind TaiwanStockPrice 抓取台股／櫃買指數每日收盤價。"""
    resp = session.get(
        FINMIND_URL,
        params={"dataset": "TaiwanStockPrice", "data_id": stock_id, "start_date": start_date.isoformat()},
        timeout=20,
    )
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("status") != 200:
        raise ValueError(f"FinMind 錯誤: {payload.get('msg')}")
    return {row["date"]: float(row["close"]) for row in payload.get("data", []) if row.get("close") is not None}


def fetch_finmind_tx_net_short(session: requests.Session, start_date: datetime.date) -> Dict[str, float]:
    """從 FinMind TaiwanFuturesInstitutionalInvestors 計算外資台指期未平倉淨空單口數。"""
    resp = session.get(
        FINMIND_URL,
        params={"dataset": "TaiwanFuturesInstitutionalInvestors", "data_id": "TX", "start_date": start_date.isoformat()},
        timeout=20,
    )
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("status") != 200:
        raise ValueError(f"FinMind 錯誤: {payload.get('msg')}")
    return {
        row["date"]: float(row["short_open_interest_balance_volume"] - row["long_open_interest_balance_volume"])
        for row in payload.get("data", [])
        if row.get("institutional_investors") == "外資"
    }


def fetch_treasury_year(session: requests.Session, year: int, cache: Dict[int, List[dict]]) -> List[dict]:
    """快取並下載指定年份之美國財政部每日殖利率曲線 CSV。"""
    if year not in cache:
        resp = session.get(UST_CSV_URL.format(year=year), timeout=25)
        resp.raise_for_status()
        cache[year] = list(csv.DictReader(io.StringIO(resp.text)))
    return cache[year]


def fetch_treasury_series(
    session: requests.Session, col_name: str, start_date: datetime.date, end_date: datetime.date, cache: Dict[int, List[dict]]
) -> Dict[str, float]:
    """解析美國財政部 CSV 取得指定年期（2 Yr / 10 Yr）殖利率序列。"""
    series: Dict[str, float] = {}
    for year in range(start_date.year, end_date.year + 1):
        try:
            rows = fetch_treasury_year(session, year, cache)
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                continue
            raise
        for row in rows:
            raw_date = row.get("Date", "")
            val = row.get(col_name, "")
            if not raw_date or not val:
                continue
            m, d, y = raw_date.split("/")
            iso = f"{y}-{m.zfill(2)}-{d.zfill(2)}"
            if start_date.isoformat() <= iso <= end_date.isoformat():
                series[iso] = float(val)
    return series


def fetch_taifex_fx(
    session: requests.Session, start_date: datetime.date, end_date: datetime.date, cache: Dict[str, Dict[str, float]]
) -> Dict[str, float]:
    """從台灣期交所抓取出爐後之台北外匯市場新台幣收盤匯率（分段處理避免單次區間過長）。"""
    cache_key = f"{start_date.isoformat()}_{end_date.isoformat()}"
    if cache_key in cache:
        return cache[cache_key]

    series: Dict[str, float] = {}
    cur = start_date
    while cur <= end_date:
        chunk_end = min(cur + datetime.timedelta(days=300), end_date)
        resp = session.post(
            TAIFEX_FX_URL,
            data={"queryStartDate": cur.strftime("%Y/%m/%d"), "queryEndDate": chunk_end.strftime("%Y/%m/%d")},
            timeout=25,
        )
        resp.raise_for_status()
        text = resp.content.decode("cp950", errors="replace")
        for row in csv.DictReader(io.StringIO(text)):
            raw_date = (row.get("日期") or "").strip()
            val = (row.get("美元／新台幣") or "").strip()
            if raw_date and val:
                series[raw_date.replace("/", "-")] = float(val)
        cur = chunk_end + datetime.timedelta(days=1)

    cache[cache_key] = series
    return series


# ──────────────────────────────────────────────
# 增量合併、精算漲跌幅與原子寫入
# ──────────────────────────────────────────────
def round_value(value: float, decimals: int):
    return int(round(value)) if decimals == 0 else round(float(value), decimals)


def load_existing(target: dict) -> Tuple[dict, Dict[str, dict]]:
    """讀取既有 JSON 檔與歷史紀錄映射表。"""
    path: Path = target["path"]
    if path.exists() and path.stat().st_size > 0:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        existing_records = {item["date"]: item for item in doc.get("data", [])}
        return doc, existing_records

    doc = {"region": target["region"], "name": target["name"], "symbol": target["symbol"]}
    if "unit" in target:
        doc["unit"] = target["unit"]
    doc["updatedAt"] = ""
    doc["data"] = []
    return doc, {}


def rebuild_records(
    all_closes: Dict[str, float],
    existing_records: Dict[str, dict],
    baseline_closes: Dict[str, float],
    refresh_str: str,
    decimals: int,
) -> List[dict]:
    """依日期排序：refresh_str 之前保留原紀錄，之後重算 change 與 changePct。"""
    records: List[dict] = []
    prev_close: Optional[float] = None
    for dt in sorted(all_closes):
        if dt < refresh_str and dt in existing_records:
            rec = existing_records[dt]
            records.append(rec)
            prev_close = rec["close"]
            continue

        close = round_value(all_closes[dt], decimals)
        if prev_close is None:
            prior_dates = [d for d in baseline_closes if d < dt]
            if prior_dates:
                prev_close = round_value(baseline_closes[max(prior_dates)], decimals)

        if prev_close is None:
            change = round_value(0, decimals)
            change_pct = 0.0
        else:
            change = round_value(close - prev_close, decimals)
            change_pct = round((change / prev_close) * 100, 2) if prev_close != 0 else 0.0
        records.append({"date": dt, "close": close, "change": change, "changePct": change_pct})
        prev_close = close
    return records


def atomic_write_json(path: Path, payload: dict) -> None:
    """先寫暫存檔並驗證為合法 JSON 後再原子替換原檔。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    json.loads(text)
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp_path, path)


def update_target(
    session: requests.Session,
    target: dict,
    days: int,
    from_date: Optional[datetime.date],
    ust_cache: Dict[int, List[dict]],
    fx_cache: Dict[str, Dict[str, float]],
) -> str:
    """更新單一 JSON 檔案並回傳執行摘要文字。"""
    doc, existing_records = load_existing(target)
    today = datetime.date.today()
    decimals = target["decimals"]

    # 決定刷新起點與抓取區間（多抓 14 天緩衝確保有前一日收盤基準）
    if from_date:
        refresh_from = from_date
    elif existing_records:
        last_date = datetime.date.fromisoformat(max(existing_records))
        anchor = min(last_date, today)
        refresh_from = anchor - datetime.timedelta(days=max(days - 1, 0))
    else:
        refresh_from = datetime.date(2026, 1, 1)

    refresh_str = refresh_from.isoformat()
    fetch_start = refresh_from - datetime.timedelta(days=14)
    source = target["source"]
    qid = target["query_id"]

    if source == "yahoo":
        fetched = fetch_yahoo(session, qid, fetch_start, today)
    elif source == "finmind_price":
        fetched = fetch_finmind_price(session, qid, fetch_start)
    elif source == "finmind_fut":
        fetched = fetch_finmind_tx_net_short(session, fetch_start)
    elif source == "treasury":
        fetched = fetch_treasury_series(session, qid, fetch_start, today, ust_cache)
    elif source == "taifex_fx":
        fetched = fetch_taifex_fx(session, fetch_start, today, fx_cache)
    else:
        raise ValueError(f"未知資料來源: {source}")

    if not fetched:
        return f"⚠ {target['path'].name:<18} 無新資料回傳，保留原檔（最新：{doc.get('updatedAt') or '無'}）"

    # 合併：保留 refresh_str 之前的舊歷史，只對 >= refresh_str 的日期套用最新抓取結果
    all_closes: Dict[str, float] = {dt: rec["close"] for dt, rec in existing_records.items()}
    baseline_closes: Dict[str, float] = {}
    added_count = 0
    updated_count = 0

    for dt, val in fetched.items():
        if dt < refresh_str:
            baseline_closes[dt] = val
            continue
        new_val = round_value(val, decimals)
        if dt not in existing_records:
            added_count += 1
        elif existing_records[dt]["close"] != new_val:
            updated_count += 1
        all_closes[dt] = new_val

    new_records = rebuild_records(all_closes, existing_records, baseline_closes, refresh_str, decimals)
    if not new_records:
        return f"⚠ {target['path'].name:<18} 解析後無有效交易日，保留原檔"

    doc["region"] = target["region"]
    doc["name"] = target["name"]
    doc["symbol"] = target["symbol"]
    if "unit" in target:
        doc["unit"] = target["unit"]
    doc["updatedAt"] = new_records[-1]["date"]
    doc["data"] = new_records

    atomic_write_json(target["path"], doc)
    latest = new_records[-1]
    return (
        f"✓ {target['path'].name:<18} 共 {len(new_records):>3} 筆 | "
        f"新增 {added_count:>2} / 修正 {updated_count:>2} | "
        f"最新 {latest['date']}: {latest['close']} ({latest['change']:+}, {latest['changePct']:+}%)"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="抓取並增量更新 Indices 與 Trends 歷史 JSON 數據")
    parser.add_argument("--days", type=int, default=7, help="重刷最近 N 天並補齊最新交易日（預設：7 天）")
    parser.add_argument("--from", dest="from_date", type=str, default=None, help="指定起始補抓日期（YYYY-MM-DD），優先於 --days")
    parser.add_argument("--only", type=str, default=None, help="僅更新檔名包含指定字串的項目（例如 TWSE 或 VIX）")
    args = parser.parse_args()

    from_dt = datetime.date.fromisoformat(args.from_date) if args.from_date else None
    targets = [t for t in TARGETS if not args.only or args.only.lower() in t["path"].name.lower()]
    if not targets:
        print(f"✗ 找不到符合 --only '{args.only}' 的目標檔案")
        return 1

    session = create_session()
    ust_cache: Dict[int, List[dict]] = {}
    fx_cache: Dict[str, Dict[str, float]] = {}
    has_error = False

    print(f"開始更新 {len(targets)} 份市場數據（模式：{'自 ' + args.from_date if from_dt else f'重刷近 {args.days} 天 + 補齊最新'}）")
    print("-" * 92)
    for target in targets:
        try:
            msg = update_target(session, target, args.days, from_dt, ust_cache, fx_cache)
            print(msg)
        except Exception as exc:
            has_error = True
            print(f"✗ {target['path'].name:<18} 更新失敗（已保留原檔）：{exc}")
    print("-" * 92)
    return 1 if has_error else 0


if __name__ == "__main__":
    sys.exit(main())
