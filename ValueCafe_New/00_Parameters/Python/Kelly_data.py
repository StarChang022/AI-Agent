#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
台股雙層式修正凱利計算引擎 (Kelly_data.py)
──────────────────────────────────────────────────────────────────────────────────
依據：
  ValueCafe_New/00_Resoureces/John-Larry-Kelly/Kelly-Criterion.md

功能說明：
  1. 讀取大盤指數、個股交易／營收／財報、跨資產市場情緒、目前持股與歷史交易明細。
  2. 嚴格執行除權息平盤參考價還原、融資缺值回溯、季報順延、台股 6 級 Tick 取整。
  3. 從 stocks.csv 與 trading_detail.csv 精算帳戶即時淨值 W_t、歷史回撤 DD_t、
     連續停損次數 L_streak、斷路器乘數 κ_dd、既有持股未實現 R_t、P0～P5 出場觸發、
     在險資金熱度 H_open、單檔/族群集中度違規及總體水位主動降載建議。
  4. 嚴格執行第一層整體資金比例（F_total）與第二層指定名單個股比例（f_final）
     雙層聯動收斂，並同步輸出「情境 A (e4 = 0.0)」與「情境 B (e4 = -0.5)」至 Kelly_data.md。

數據來源清單：
  - 目前持股                 : ValueCafe_New/00_Storage/stocks/stocks.csv
  - 歷史交易明細             : ValueCafe_New/00_Storage/stocks/trading_detail.csv
  - 加權指數交易數據(價量籌碼): ValueCafe_New/00_Storage/stocks/TAIEX_daily.csv
  - 櫃買指數交易數據(價量籌碼): ValueCafe_New/00_Storage/stocks/TPEx_daily.csv
  - 個股每日交易數據         : ValueCafe_New/00_Storage/stocks/{stock_id}_daily.csv
  - 個股每月營收             : ValueCafe_New/00_Storage/stocks/{stock_id}_monthly.csv
  - 個股每季財報數據         : ValueCafe_New/00_Storage/stocks/{stock_id}_quarterly.csv
  - 大盤今日情報             : ValueCafe_New/00_Storage/Intelligence.md
  - 短期交易指定名單         : ValueCafe_New/00_Prompt/00_Setting.md（# 短期交易指定名單）
  - 費城半導體               : ValueCafe_New/00_Storage/data/Indices/SOX.json
  - 美股 VIX 恐慌指數        : ValueCafe_New/00_Storage/data/Trends/VIX.json
  - 台指期外資淨空單         : ValueCafe_New/00_Storage/data/Trends/Net-Short.json
  - 新台幣匯率               : ValueCafe_New/00_Storage/data/Trends/USD-TWD.json
  - 美國 10 年期公債殖利率   : ValueCafe_New/00_Storage/data/Trends/US-10yr-bond.json

執行方式：
  python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/Kelly_data.py"
  可選參數：
    --capital 500000     覆寫總資金（台幣元）；未填時自動採用 stocks.csv 即時淨值 W_t
    --exclude 3529,2409  排除特定代號（如處置股或突發 P0 利空）
    --dd-mult 1.0        手動覆寫帳戶回撤斷路器乘數 κ_dd（未填時自動由交易明細推算）
──────────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ═══════════════════════════════════════════════════
# 路徑與常數設定
# ═══════════════════════════════════════════════════
SCRIPT_DIR = Path(__file__).resolve().parent
BASE_DIR = SCRIPT_DIR.parents[1]
STORAGE_DIR = BASE_DIR / "00_Storage"
STOCKS_DIR = STORAGE_DIR / "stocks"
INDICES_DIR = STORAGE_DIR / "data" / "Indices"
TRENDS_DIR = STORAGE_DIR / "data" / "Trends"
SETTING_PATH = BASE_DIR / "00_Prompt" / "00_Setting.md"
HOLDINGS_PATH = STOCKS_DIR / "stocks.csv"
TRADING_DETAIL_PATH = STOCKS_DIR / "trading_detail.csv"
OUTPUT_PATH = STORAGE_DIR / "Kelly_data.md"

FRICTION_STOCK = 0.00585
FRICTION_ETF = 0.00385
FRICTION_BUY = 0.001425

# 常見台股核心族群預設對照表（若 00_Setting.md 未標註括號族群時作為參考歸類）
DEFAULT_SECTOR_MAP: Dict[str, str] = {
    "0050": "指數ETF",
    "1476": "紡織製衣",
    "1802": "玻纖與建材",
    "2303": "晶圓代工",
    "2308": "電源與散熱",
    "2317": "AI伺服器組裝",
    "2345": "AI網通交換器",
    "2357": "PC與AI伺服器",
    "2409": "面板顯示",
    "2887": "金融保險",
    "3017": "AI散熱",
    "3030": "半導體設備",
    "3037": "ABF載板與PCB",
    "3081": "光通訊CPO",
    "3443": "AI ASIC/半導體",
    "3529": "矽智財IP/半導體",
    "3532": "半導體矽晶圓",
    "3533": "AI連接器",
    "3661": "AI ASIC/半導體",
    "4960": "光電材料",
    "4991": "光通訊CPO",
    "6446": "生技新藥",
}

SETUP_CONFIG = {
    "Setup D": {"p0": 0.650, "p_min": 0.500, "p_max": 0.780, "f_max": 0.250},
    "Setup C": {"p0": 0.450, "p_min": 0.300, "p_max": 0.620, "f_max": 0.150},
    "Setup A": {"p0": 0.430, "p_min": 0.280, "p_max": 0.600, "f_max": 0.220},
    "Setup B": {"p0": 0.500, "p_min": 0.350, "p_max": 0.650, "f_max": 0.250},
    "Setup N": {"p0": 0.350, "p_min": 0.200, "p_max": 0.480, "f_max": 0.000},
}


# ═══════════════════════════════════════════════════
# 基礎數值與台股 Tick 工具函式
# ═══════════════════════════════════════════════════
def clip(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


def parse_num(raw: Optional[str]) -> Optional[float]:
    if raw is None:
        return None
    s = str(raw).strip().replace(",", "")
    if s in ("", "-", "--", "N/A", "nan", "None"):
        return None
    if s.endswith("%"):
        s = s[:-1].strip()
    try:
        return float(s)
    except ValueError:
        return None


def norm_date(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    s = raw.strip()
    if s in ("-", "--", ""):
        return None
    return s.replace("/", "-")


def get_tick(price: float) -> Decimal:
    """台股法定 6 級最小跳動單位。"""
    if price < 10:
        return Decimal("0.01")
    if price < 50:
        return Decimal("0.05")
    if price < 100:
        return Decimal("0.10")
    if price < 500:
        return Decimal("0.50")
    if price < 1000:
        return Decimal("1.00")
    return Decimal("5.00")


def round_tick_down(price: float) -> float:
    if price <= 0:
        return 0.01
    tick = get_tick(price)
    d = Decimal(str(round(price, 6)))
    return float((d / tick).to_integral_value(rounding=ROUND_FLOOR) * tick)


def round_tick_up(price: float) -> float:
    if price <= 0:
        return 0.01
    tick = get_tick(price)
    d = Decimal(str(round(price, 6)))
    return float((d / tick).to_integral_value(rounding=ROUND_CEILING) * tick)


def round_step(val: float, step: float) -> float:
    """將比例四捨五入至指定步階（例如 0.001 = 0.1%）。"""
    return round(val / step) * step


# ═══════════════════════════════════════════════════
# 檔案讀取函式
# ═══════════════════════════════════════════════════
@dataclass
class StockTarget:
    stock_id: str
    name: str
    sector: str


@dataclass
class HoldingItem:
    stock_id: str
    name: str
    sector: str
    avg_cost: float
    shares: int
    snapshot_mv: float
    snapshot_pnl: float


def load_watchlist(path: Path) -> List[StockTarget]:
    """解析 00_Setting.md 中的 `# 短期交易指定名單` 清單。"""
    if not path.exists():
        raise FileNotFoundError(f"找不到名單檔案: {path}")
    targets: List[StockTarget] = []
    pattern = re.compile(r"^\s*-\s*([A-Za-z0-9]+)\s+([^\s(（]+)(?:\s*[(（]([^)）]+)[)）])?")
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            m = pattern.match(line)
            if m:
                sid = m.group(1).strip()
                name = m.group(2).strip()
                sector = (m.group(3) or DEFAULT_SECTOR_MAP.get(sid, "未分類")).strip()
                targets.append(StockTarget(stock_id=sid, name=name, sector=sector))
    return targets


def load_holdings(path: Path) -> Tuple[float, float, List[HoldingItem]]:
    """讀取 stocks.csv 的現金、總計與各持股成本／股數。"""
    if not path.exists():
        return 0.0, 0.0, []
    with open(path, "r", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    if len(rows) < 2:
        return 0.0, 0.0, []

    snapshot_total = 0.0
    cash = 0.0
    items: List[HoldingItem] = []
    for row in rows[1:]:
        if not row or not row[0].strip():
            continue
        label = row[0].strip()
        sid = row[1].strip() if len(row) > 1 else ""
        if label == "總計":
            snapshot_total = parse_num(row[4] if len(row) > 4 else None) or 0.0
        elif label == "現金":
            cash = parse_num(row[4] if len(row) > 4 else None) or 0.0
        elif sid and sid != "-":
            avg_cost = parse_num(row[2] if len(row) > 2 else None) or 0.0
            shares = int(round(parse_num(row[3] if len(row) > 3 else None) or 0))
            mv = parse_num(row[4] if len(row) > 4 else None) or 0.0
            pnl = parse_num(row[5] if len(row) > 5 else None) or 0.0
            if shares > 0:
                items.append(HoldingItem(
                    stock_id=sid,
                    name=label,
                    sector=DEFAULT_SECTOR_MAP.get(sid, "未分類"),
                    avg_cost=avg_cost,
                    shares=shares,
                    snapshot_mv=mv,
                    snapshot_pnl=pnl,
                ))
    return snapshot_total, cash, items


def load_trading_detail(path: Path) -> List[dict]:
    """讀取 trading_detail.csv（預設由新到舊排序）。"""
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    parsed = []
    for r in rows:
        dt = norm_date(r.get("交易日期"))
        if not dt:
            continue
        parsed.append({
            "date": dt,
            "action": (r.get("買賣") or "").strip(),
            "name": (r.get("股票名稱") or "").strip(),
            "stock_id": (r.get("股票代號") or "").strip(),
            "price": parse_num(r.get("成交價")),
            "shares": parse_num(r.get("股數")),
            "cash_flow": parse_num(r.get("現金異動")) or 0.0,
            "pnl": parse_num(r.get("價差")),
        })
    return parsed


def load_json_series(path: Path) -> Tuple[str, List[dict]]:
    with open(path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    data = doc.get("data", [])
    updated_at = doc.get("updatedAt") or (data[-1]["date"] if data else "")
    return updated_at, data


def load_daily_csv(path: Path) -> List[dict]:
    """讀取日 K CSV，並反轉為由舊到新排序（最後一筆 [-1] 為最新交易日 t）。"""
    with open(path, "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    parsed = []
    for r in rows:
        dt = norm_date(r.get("日期"))
        close = parse_num(r.get("收盤"))
        if not dt or close is None:
            continue
        parsed.append({
            "date": dt,
            "open": parse_num(r.get("開盤")) or close,
            "high": parse_num(r.get("最高")) or close,
            "low": parse_num(r.get("最低")) or close,
            "close": close,
            "change": parse_num(r.get("漲跌")) or 0.0,
            "vol": parse_num(r.get("成交股數")) if "成交股數" in r else (parse_num(r.get("成交金額")) or 0.0),
            "foreign": parse_num(r.get("外資")) or 0.0,
            "trust": parse_num(r.get("投信")) or 0.0,
            "dealer": parse_num(r.get("自營")) or 0.0,
            "inst_total": parse_num(r.get("法人合計")) or 0.0,
            "margin": parse_num(r.get("融資餘額")),
            "short_ratio": parse_num(r.get("券資比%")),
            "pe": parse_num(r.get("本益比")),
            "ma5": parse_num(r.get("5日均線")),
            "ma10": parse_num(r.get("10日均線")),
            "ma20": parse_num(r.get("20日均線")),
            "ma60": parse_num(r.get("60日均線")),
            "ma120": parse_num(r.get("120日均線")),
            "ma240": parse_num(r.get("240日均線")),
            "mv20": parse_num(r.get("20日平均成交量")),
        })
    parsed.sort(key=lambda x: x["date"])
    return parsed


def load_monthly_csv(path: Path) -> List[dict]:
    """讀取月營收 CSV（由舊到新排序）。"""
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    parsed = []
    for r in rows:
        dt = norm_date(r.get("代表日"))
        yoy = parse_num(r.get("年增率%"))
        if dt and yoy is not None:
            parsed.append({
                "date": dt,
                "year": r.get("年份"),
                "month": r.get("月份"),
                "rev": parse_num(r.get("營收億")),
                "yoy": yoy,
            })
    parsed.sort(key=lambda x: x["date"])
    return parsed


def load_quarterly_csv(path: Path) -> dict:
    """解析橫向季財報表，回傳季度列表、指標矩陣及除權息日期對應表。"""
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    if not rows:
        return {}
    quarters = rows[0][1:]
    metrics: Dict[str, List[Optional[str]]] = {}
    for row in rows[1:]:
        if row and row[0]:
            metrics[row[0].strip()] = row[1:]

    ex_events: Dict[str, Tuple[float, float]] = {}
    cash_divs = metrics.get("現金股利", [])
    stock_divs = metrics.get("股票股利", [])
    ex_cash_dates = metrics.get("除息日", [])
    ex_stock_dates = metrics.get("除權日", [])

    for idx in range(len(quarters)):
        c_dt = norm_date(ex_cash_dates[idx] if idx < len(ex_cash_dates) else None)
        s_dt = norm_date(ex_stock_dates[idx] if idx < len(ex_stock_dates) else None)
        c_val = parse_num(cash_divs[idx] if idx < len(cash_divs) else None) or 0.0
        s_val = parse_num(stock_divs[idx] if idx < len(stock_divs) else None) or 0.0
        if c_dt and c_val > 0:
            prev_c, prev_s = ex_events.get(c_dt, (0.0, 0.0))
            ex_events[c_dt] = (prev_c + c_val, prev_s)
        if s_dt and s_val > 0:
            prev_c, prev_s = ex_events.get(s_dt, (0.0, 0.0))
            ex_events[s_dt] = (prev_c, prev_s + s_val / 10.0)

    return {"quarters": quarters, "metrics": metrics, "ex_events": ex_events}


def compute_true_ranges(
    rows: List[dict], ex_events: Optional[Dict[str, Tuple[float, float]]] = None
) -> List[float]:
    """計算每日真實波幅 TR，支援除權息平盤參考價校正。"""
    trs: List[float] = []
    ex_events = ex_events or {}
    for i, r in enumerate(rows):
        h, l = r["high"], r["low"]
        if i == 0:
            trs.append(h - l)
            continue
        prev_c = rows[i - 1]["close"]
        if r["date"] in ex_events:
            d_cash, r_stock = ex_events[r["date"]]
            prev_c = (prev_c - d_cash) / (1.0 + r_stock)
        tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
        trs.append(tr)
    return trs


# ═══════════════════════════════════════════════════
# 帳戶歷史回撤與連續停損計算 (trading_detail.csv)
# ═══════════════════════════════════════════════════
@dataclass
class AccountStats:
    w_live: float
    cash: float
    mv_live: float
    w_peak: float
    w_peak_date: str
    dd_pct: float
    l_streak: int
    last_closed_str: str
    kappa_dd: float


def compute_account_stats(
    trading_rows: List[dict],
    cash: float,
    live_mv: float,
    dd_mult_override: Optional[float],
) -> AccountStats:
    w_live = cash + live_mv

    # 1. 計算最近連續停損次數 L_streak（從最新一筆已平倉賣出往回數）
    l_streak = 0
    last_closed_str = "無紀錄"
    for r in trading_rows:
        if ("賣出" in r["action"] or r["action"] == "融券買進") and r["pnl"] is not None:
            if last_closed_str == "無紀錄":
                last_closed_str = f"{r['date']} {r['stock_id']} {r['name']} ({r['pnl']:+,.0f}元)"
            if r["pnl"] < 0:
                l_streak += 1
            else:
                break

    # 2. 從最後一次現金增減資後追蹤已實現權益曲線峰值，並與即時淨值取大者作為 W_peak
    last_cap_idx = 0
    chron = list(reversed(trading_rows))
    for i, r in enumerate(chron):
        if r["action"] == "現金" and ("增資" in r["name"] or "減資" in r["name"] or "轉移" in r["name"]):
            last_cap_idx = i

    eq = 0.0
    w_peak = w_live
    w_peak_date = "即時淨值"
    for i, r in enumerate(chron):
        if r["action"] in ("現金", "股利"):
            eq += r["cash_flow"]
        elif r["pnl"] is not None:
            eq += r["pnl"]
        if i >= last_cap_idx and eq > w_peak:
            w_peak = eq
            w_peak_date = r["date"]

    dd_pct = max(0.0, (w_peak - w_live) / w_peak) if w_peak > 0 else 0.0

    if dd_mult_override is not None:
        kappa_dd = dd_mult_override
    elif dd_pct >= 0.12 or l_streak >= 3:
        kappa_dd = 0.00
    elif dd_pct >= 0.08 or l_streak == 2:
        kappa_dd = 0.50
    else:
        kappa_dd = 1.00

    return AccountStats(
        w_live=w_live,
        cash=cash,
        mv_live=live_mv,
        w_peak=w_peak,
        w_peak_date=w_peak_date,
        dd_pct=dd_pct,
        l_streak=l_streak,
        last_closed_str=last_closed_str,
        kappa_dd=kappa_dd,
    )


def find_holding_entry_date(trading_rows: List[dict], stock_id: str, shares_held: int) -> Optional[str]:
    """從最新交易往回推算當前庫存最早買進日（用於計算持有天數與期間最高 R）。"""
    acc = 0
    first_buy_date: Optional[str] = None
    for r in trading_rows:
        if r["stock_id"] != stock_id or not r["shares"]:
            continue
        if "買進" in r["action"]:
            acc += int(round(r["shares"]))
            first_buy_date = r["date"]
            if acc >= shares_held:
                break
        elif "賣出" in r["action"]:
            acc -= int(round(r["shares"]))
    return first_buy_date


# ═══════════════════════════════════════════════════
# 第一層：總體局勢與整體資金使用比例 (F_total)
# ═══════════════════════════════════════════════════
@dataclass
class MacroResult:
    taiex_date: str
    taiex_close: float
    taiex_chg_pct: float
    tpex_close: float
    tpex_chg_pct: float
    m1: int
    m2: int
    m3: int
    m4: int
    s_tech: int
    e1: float
    e2: float
    e3: float
    s_macro_no_event: float
    atr5: float
    atr60: float
    nu_mkt: float
    kappa_atr: float
    kappa_shock: float
    kappa_vol: float
    kappa_dd: float
    foreign_1d_100m: float
    inst_3d_100m: float
    json_dates: Dict[str, str]
    stale_warnings: List[str]
    details: Dict[str, str] = field(default_factory=dict)

    def evaluate_scenario(self, e4: float) -> dict:
        s_macro = self.s_macro_no_event + e4
        s_total = self.s_tech + s_macro
        if s_total < -2.5:
            f_base = 0.0
            regime_raw = "🔴 系統避險期"
        elif s_total < 0.0:
            f_base = 0.15 + 0.08 * (s_total + 2.5)
            regime_raw = "🟠 逆風防禦期"
        elif s_total < 3.0:
            f_base = 0.35 + 0.10 * s_total
            regime_raw = "🟡 震盪選股期"
        else:
            f_base = min(0.90, 0.65 + 0.0625 * (s_total - 3.0))
            regime_raw = "🟢 順風攻擊期" if s_total < 5.5 else "🟢 全面順風期"

        f_total = round_step(f_base * self.kappa_vol * self.kappa_dd, 0.001)
        f_cash_min = max(0.0, round(1.0 - f_total, 4))
        h_max = round(0.075 * (f_total / 0.90), 4)
        kappa_regime = clip(f_total / 0.70, 0.0, 1.0)
        shock_downgrade = s_total >= 3.0 and self.kappa_vol < 1.0
        regime_label = "🟡 高波降載警戒" if shock_downgrade else regime_raw
        return {
            "e4": e4,
            "s_macro": round(s_macro, 2),
            "s_total": round(s_total, 2),
            "f_base": round(f_base, 4),
            "f_total": f_total,
            "f_cash_min": f_cash_min,
            "h_max": h_max,
            "kappa_regime": round(kappa_regime, 4),
            "regime_label": regime_label,
        }


def compute_macro(kappa_dd: float) -> MacroResult:
    taiex_rows = load_daily_csv(STOCKS_DIR / "TAIEX_daily.csv")
    tpex_rows = load_daily_csv(STOCKS_DIR / "TPEx_daily.csv")
    t, t_prev = taiex_rows[-1], taiex_rows[-2]
    tp, tp_prev = tpex_rows[-1], tpex_rows[-2]

    taiex_chg_pct = (t["close"] - t_prev["close"]) / t_prev["close"] * 100.0
    tpex_chg_pct = (tp["close"] - tp_prev["close"]) / tp_prev["close"] * 100.0

    # 3.1 S_tech
    if t["close"] > t["ma20"] and t["close"] > t["ma60"]:
        m1 = 2
    elif t["close"] < t["ma20"] and t["close"] < t["ma60"]:
        m1 = -2
    else:
        m1 = 0

    ma20_up = t["ma20"] >= t_prev["ma20"]
    ma60_up = t["ma60"] >= t_prev["ma60"]
    m2 = int(ma20_up) + int(ma60_up) - int((not ma20_up) and (not ma60_up))
    m3 = 1 if t["close"] > t["ma240"] else -1

    inst_3d = sum(r["inst_total"] for r in taiex_rows[-3:])
    m4 = int(inst_3d > 0) + int(tp["close"] > tp["ma20"]) - 1
    s_tech = m1 + m2 + m3 + m4

    # 3.2 S_macro (讀取 5 個關鍵 JSON)
    sox_upd, sox_data = load_json_series(INDICES_DIR / "SOX.json")
    vix_upd, vix_data = load_json_series(TRENDS_DIR / "VIX.json")
    ns_upd, ns_data = load_json_series(TRENDS_DIR / "Net-Short.json")
    fx_upd, fx_data = load_json_series(TRENDS_DIR / "USD-TWD.json")
    y10_upd, y10_data = load_json_series(TRENDS_DIR / "US-10yr-bond.json")

    vix_val = float(vix_data[-1]["close"])
    sox_pct = float(sox_data[-1]["changePct"])
    if vix_val >= 28.0:
        e1 = -1.5
    elif (22.0 <= vix_val < 28.0) or (vix_val < 22.0 and sox_pct <= -3.5):
        e1 = -0.5
    elif vix_val < 18.0 and sox_pct > -1.5:
        e1 = 0.5
    else:
        e1 = 0.0

    ns_now = float(ns_data[-1]["close"])
    ns_3ago = float(ns_data[-4]["close"]) if len(ns_data) >= 4 else float(ns_data[0]["close"])
    dn3 = ns_now - ns_3ago
    if ns_now < 20000:
        e2_base = 0.5
    elif ns_now < 45000:
        e2_base = 0.0
    elif ns_now < 75000:
        e2_base = -0.5
    else:
        e2_base = -1.0
    e2 = min(0.5, e2_base + (0.5 if (ns_now >= 45000 and dn3 <= -5000) else 0.0))

    fx_now = float(fx_data[-1]["close"])
    fx_5ago = float(fx_data[-6]["close"]) if len(fx_data) >= 6 else float(fx_data[0]["close"])
    dfx5 = (fx_now - fx_5ago) / fx_5ago

    y10_now = float(y10_data[-1]["close"])
    y10_10ago = float(y10_data[-11]["close"]) if len(y10_data) >= 11 else float(y10_data[0]["close"])
    dy10_bps = (y10_now - y10_10ago) * 100.0

    if dfx5 >= 0.006 and dy10_bps >= 20.0:
        e3 = -1.0
    elif dfx5 >= 0.004 or (y10_now >= 4.50 and dy10_bps >= 15.0):
        e3 = -0.5
    elif dfx5 <= -0.003 and dy10_bps <= 5.0:
        e3 = 0.5
    else:
        e3 = 0.0

    s_macro_no_event = e1 + e2 + e3

    # 3.3 波動率膨脹與單日暴跌煞車
    trs = compute_true_ranges(taiex_rows[-70:])
    atr5 = sum(trs[-5:]) / 5.0
    atr60 = sum(trs[-60:]) / 60.0
    nu_mkt = atr5 / atr60 if atr60 > 0 else 1.0
    kappa_atr = clip((1.15 / nu_mkt) ** 1.5, 0.45, 1.00)

    cond_a = (taiex_chg_pct <= -2.0 and t["close"] < t["ma5"]) or (
        tpex_chg_pct <= -2.0 and tp["close"] < tp["ma5"]
    )
    cond_b = t["foreign"] <= -35_000_000.0
    if cond_a and cond_b:
        kappa_shock = 0.60
    elif cond_a or cond_b:
        kappa_shock = 0.75
    else:
        kappa_shock = 1.00
    kappa_vol = min(kappa_atr, kappa_shock)

    json_dates = {
        "SOX": sox_upd,
        "VIX": vix_upd,
        "Net-Short": ns_upd,
        "USD-TWD": fx_upd,
        "US-10yr-bond": y10_upd,
    }
    stale_warnings: List[str] = []
    taiex_dt = datetime.date.fromisoformat(t["date"])
    for k, dt_str in json_dates.items():
        if dt_str:
            lag = (taiex_dt - datetime.date.fromisoformat(dt_str)).days
            if lag > 3:
                stale_warnings.append(f"`{k}.json` 最新日期為 `{dt_str}`（落後大盤 `{t['date']}` 達 {lag} 天，請先執行 Indices-Trends.py 同步）")

    details = {
        "vix": f"{vix_val:.2f}",
        "sox_pct": f"{sox_pct:+.2f}%",
        "net_short": f"{int(round(ns_now)):,} 口 (3日 {dn3:+,.0f})",
        "fx": f"{fx_now:.3f} (5日 {dfx5*100:+.2f}%)",
        "us10y": f"{y10_now:.2f}% (10日 {dy10_bps:+.0f} bps)",
        "cond_a": "觸發" if cond_a else "未觸發",
        "cond_b": "觸發" if cond_b else "未觸發",
    }

    return MacroResult(
        taiex_date=t["date"],
        taiex_close=t["close"],
        taiex_chg_pct=taiex_chg_pct,
        tpex_close=tp["close"],
        tpex_chg_pct=tpex_chg_pct,
        m1=m1,
        m2=m2,
        m3=m3,
        m4=m4,
        s_tech=s_tech,
        e1=e1,
        e2=e2,
        e3=e3,
        s_macro_no_event=s_macro_no_event,
        atr5=atr5,
        atr60=atr60,
        nu_mkt=nu_mkt,
        kappa_atr=kappa_atr,
        kappa_shock=kappa_shock,
        kappa_vol=kappa_vol,
        kappa_dd=kappa_dd,
        foreign_1d_100m=t["foreign"] / 100_000.0,
        inst_3d_100m=inst_3d / 100_000.0,
        json_dates=json_dates,
        stale_warnings=stale_warnings,
        details=details,
    )


# ═══════════════════════════════════════════════════
# 第二層：個股評分、定價與既有持股動態風控
# ═══════════════════════════════════════════════════
def extract_latest_valid_quarter(q_data: dict) -> Optional[dict]:
    """自動順延選取第一筆有效已公告季度與去年同季 (q-4) 及前一季 (q-1)。"""
    if not q_data:
        return None
    quarters = q_data["quarters"]
    metrics = q_data["metrics"]

    def get_val(key: str, idx: int) -> Optional[float]:
        arr = metrics.get(key)
        if not arr or idx >= len(arr):
            return None
        return parse_num(arr[idx])

    q_idx = None
    for idx in range(len(quarters)):
        if get_val("EPS", idx) is not None:
            q_idx = idx
            break
    if q_idx is None:
        return None

    return {
        "q_name": quarters[q_idx],
        "eps_q": get_val("EPS", q_idx),
        "eps_q1": get_val("EPS", q_idx + 1),
        "eps_q4": get_val("EPS", q_idx + 4),
        "roe_q": get_val("ROE", q_idx),
        "opm_q": get_val("營業利益率", q_idx),
        "opm_q4": get_val("營業利益率", q_idx + 4),
        "debt_q": get_val("負債率", q_idx),
        "ar_q": get_val("應收帳款淨額", q_idx),
        "inv_q": get_val("存貨", q_idx),
        "ca_q": get_val("流動資產", q_idx),
        "ocf_q": get_val("營業活動現金", q_idx),
        "ocf_q1": get_val("營業活動現金", q_idx + 1),
    }


def evaluate_stock_static(target: StockTarget, is_excluded: bool) -> dict:
    """計算個股與大盤情境無關之靜態指標、四維分數、防雷閘門與結構價位。"""
    sid = target.stock_id
    daily_rows = load_daily_csv(STOCKS_DIR / f"{sid}_daily.csv")
    monthly_rows = load_monthly_csv(STOCKS_DIR / f"{sid}_monthly.csv")
    q_raw = load_quarterly_csv(STOCKS_DIR / f"{sid}_quarterly.csv")
    is_etf = sid.startswith("00") and not monthly_rows and not q_raw
    c_fric = FRICTION_ETF if is_etf else FRICTION_STOCK

    t = daily_rows[-1]
    t_prev = daily_rows[-2]
    c_t = t["close"]
    chg_pct = (c_t - t_prev["close"]) / t_prev["close"] * 100.0
    ex_events = q_raw.get("ex_events", {}) if q_raw else {}

    trs = compute_true_ranges(daily_rows[-30:], ex_events=ex_events)
    atr14 = sum(trs[-14:]) / 14.0

    # 區間極值
    h5 = max(r["high"] for r in daily_rows[-5:])
    l5 = min(r["low"] for r in daily_rows[-5:])
    l10 = min(r["low"] for r in daily_rows[-10:])
    h20 = max(r["high"] for r in daily_rows[-20:])
    l20 = min(r["low"] for r in daily_rows[-20:])
    h240 = max(r["high"] for r in daily_rows[-240:])

    h5_prev = max(r["high"] for r in daily_rows[-6:-1])
    l5_prev = min(r["low"] for r in daily_rows[-6:-1])
    h10_prev = max(r["high"] for r in daily_rows[-11:-1])
    h20_prev = max(r["high"] for r in daily_rows[-21:-1])
    l20_prev = min(r["low"] for r in daily_rows[-21:-1])

    mv20 = t["mv20"] or (sum(r["vol"] for r in daily_rows[-20:]) / 20.0)
    vol_ratio = t["vol"] / mv20 if mv20 > 0 else 0.0

    # 籌碼與融資時差回溯
    f5 = sum(r["inst_total"] for r in daily_rows[-5:])
    f_trust3 = sum(r["trust"] for r in daily_rows[-3:])
    f_for3 = sum(r["foreign"] for r in daily_rows[-3:])

    valid_margin_idx = None
    for idx in range(len(daily_rows) - 1, max(-1, len(daily_rows) - 10), -1):
        m_val = daily_rows[idx]["margin"]
        if m_val is not None and m_val > 0:
            valid_margin_idx = idx
            break
    if valid_margin_idx is not None and valid_margin_idx >= 5 and daily_rows[valid_margin_idx - 5]["margin"] is not None:
        dm5 = daily_rows[valid_margin_idx]["margin"] - daily_rows[valid_margin_idx - 5]["margin"]
        sr_val = daily_rows[valid_margin_idx]["short_ratio"] or 0.0
        margin_note = f"{daily_rows[valid_margin_idx]['date']} 資 {dm5:+,.0f} 張"
    else:
        dm5 = 0.0
        sr_val = t["short_ratio"] or 0.0
        margin_note = "無有效融資紀錄"

    # 4.1 Survival Gate
    reject_liq = (
        (mv20 < 500 and mv20 * 1000 * c_t < 5e7)
        or (t["high"] == t["low"] and chg_pct <= -9.5)
        or is_excluded
    )
    is_limit_up = t["high"] == t["low"] and chg_pct >= 9.5

    q_info = extract_latest_valid_quarter(q_raw)
    reject_fraud = False
    caution_notes: List[str] = []
    if is_excluded:
        caution_notes.append("手動排除(處置/外生風險)")
    if is_limit_up:
        caution_notes.append("一字鎖漲停無法買進")

    is_fin = sid.startswith("28")
    if q_info and not is_etf:
        eps_q = q_info["eps_q"]
        eps_q1 = q_info["eps_q1"]
        ocf_q = q_info["ocf_q"]
        ocf_q1 = q_info["ocf_q1"]
        debt_q = q_info["debt_q"]
        if is_fin:
            if eps_q is not None and eps_q1 is not None and eps_q < 0 and eps_q1 < 0:
                reject_fraud = True
        else:
            ar_q = q_info["ar_q"] or 0.0
            inv_q = q_info["inv_q"] or 0.0
            ca_q = q_info["ca_q"] or 0.0
            ar_inv_ratio = (ar_q + inv_q) / ca_q if ca_q > 0 else 0.0
            cond_cf = ocf_q is not None and ocf_q1 is not None and ocf_q < 0 and ocf_q1 < 0 and ar_inv_ratio >= 0.75
            cond_loss = eps_q is not None and eps_q1 is not None and eps_q < 0 and eps_q1 < 0 and debt_q is not None and debt_q >= 70.0
            reject_fraud = cond_cf or cond_loss
            if ocf_q is not None and ocf_q1 is not None and ocf_q < 0 and ocf_q1 < 0 and not cond_cf:
                caution_notes.append(f"連2季OCF為負(AR+INV/CA={ar_inv_ratio:.2f}<0.75)")

    micro_drop_candle = (
        t["vol"] >= 2.5 * mv20
        and ((t["open"] - c_t) / t_prev["close"]) >= 0.05
        and c_t < (t["ma20"] or 0.0)
    )
    if micro_drop_candle:
        caution_notes.append("爆2.5x量長黑破月線(AI須覆核是否屬重大利多出貨P0)")

    high_vol_climax = (
        ((c_t - (t["ma60"] or c_t)) / t["ma60"] >= 0.40 if (t["ma60"] or 0) > 0 else False)
        or (t["vol"] >= 3.0 * mv20 and c_t < t["open"] and not is_limit_up)
    )

    # 4.2 四維 100 分結構評分
    ma10, ma20, ma60, ma240 = t["ma10"] or 0.0, t["ma20"] or 0.0, t["ma60"] or 0.0, t["ma240"] or 0.0
    ma10_prev, ma20_prev = t_prev["ma10"] or 0.0, t_prev["ma20"] or 0.0
    s_t1 = 10 * int(c_t > ma20 and ma20 > ma60) + 5 * int(c_t > ma20 and ma20 <= ma60 and c_t > ma60)
    s_t2 = 6 * int(c_t > ma240 and ma60 > ma240) + 3 * int(c_t > ma240 and ma60 <= ma240)
    s_t3 = 3 * int(ma10 >= ma10_prev) + 3 * int(ma20 >= ma20_prev)
    bias60 = (c_t - ma60) / ma60 if ma60 > 0 else 0.0
    bias20 = (c_t - ma20) / ma20 if ma20 > 0 else 0.0
    s_t4 = 6 * int(c_t >= 0.75 * h240 and 0.0 <= bias60 <= 0.30)
    s_trend = s_t1 + s_t2 + s_t3 + s_t4

    is_breakout_day = c_t > h10_prev and t["vol"] >= 1.30 * mv20
    if is_breakout_day:
        rho_range = (h5_prev - l5_prev) / (h20_prev - l20_prev + 1e-6)
    else:
        rho_range = (h5 - l5) / (h20 - l20 + 1e-6)

    if rho_range <= 0.45:
        s_v1 = 14
    elif rho_range <= 0.65:
        s_v1 = 10
    elif rho_range <= 0.80:
        s_v1 = 5
    else:
        s_v1 = 0

    candle_pos = (c_t - t["low"]) / (t["high"] - t["low"] + 1e-6)
    lower_body_pos = (min(t["open"], c_t) - t["low"]) / (t["high"] - t["low"] + 1e-6)
    price_down_vol_up = c_t < t_prev["close"] and t["vol"] > 1.20 * mv20
    if is_breakout_day and candle_pos >= 0.60:
        s_v2 = 10
    elif t["vol"] <= 0.65 * mv20 and c_t >= ma20 and (c_t >= t["open"] or lower_body_pos >= 0.50):
        s_v2 = 10
    elif c_t >= ma20 and not price_down_vol_up:
        s_v2 = 5
    else:
        s_v2 = 0
    s_vol = s_v1 + s_v2

    s_c1 = 7 * int(f5 > 0) + 4 * int(f_trust3 > 0) + 3 * int(f_for3 > 0)
    if dm5 <= 0 and f5 > 0:
        s_c2 = 8
    elif dm5 <= 0 and f5 <= 0:
        s_c2 = 6
    elif dm5 > 0 and f5 > 0:
        s_c2 = 4
    else:
        s_c2 = 0
    s_c3 = 2 * int(c_t > ma20 and f5 > 0 and sr_val >= 15.0)
    s_chip = s_c1 + s_c2 + s_c3

    s_f1 = s_f2 = s_f3 = s_f4 = 0
    rev_yoy_t = monthly_rows[-1]["yoy"] if monthly_rows else None
    rev_yoy_prev = monthly_rows[-2]["yoy"] if len(monthly_rows) >= 2 else None
    if is_etf:
        s_fund = 14
    else:
        if rev_yoy_t is not None:
            s_f1 += 5 * int(rev_yoy_t >= 15.0)
            if rev_yoy_prev is not None:
                s_f1 += 3 * int((rev_yoy_t - rev_yoy_prev >= 5.0) or (rev_yoy_t > 0 and rev_yoy_prev < 0))
        if q_info and q_info["eps_q"] is not None:
            eps_q, eps_q1, eps_q4 = q_info["eps_q"], q_info["eps_q1"], q_info["eps_q4"]
            yoy_eps = ((eps_q - eps_q4) / (abs(eps_q4) + 1e-6)) if eps_q4 is not None else 0.0
            if eps_q > 0 and (eps_q4 is None or yoy_eps >= 0.15 or eps_q4 <= 0):
                s_f2 = 6
            elif eps_q > 0 and eps_q4 is not None and eps_q4 > 0 and 0.0 <= yoy_eps < 0.15:
                s_f2 = 3

            opm_q, opm_q4 = q_info["opm_q"], q_info["opm_q4"]
            if opm_q is not None and not is_fin:
                if opm_q4 is not None and opm_q > opm_q4 and opm_q > 0:
                    s_f3 = 6
                elif (opm_q4 is None or opm_q <= opm_q4) and opm_q >= 10.0:
                    s_f3 = 3
            else:
                if eps_q1 is not None and eps_q >= eps_q1 and eps_q > 0:
                    s_f3 = 6
                elif eps_q1 is not None and 0 < eps_q < eps_q1:
                    s_f3 = 3

            roe_q = q_info["roe_q"]
            pe_t = t["pe"]
            s_f4 += 2 * int(roe_q is not None and roe_q >= 3.0)
            if pe_t is not None and pe_t > 0:
                peg_ok = yoy_eps >= 0.35 and (pe_t / (100.0 * yoy_eps)) <= 1.20
                if pe_t <= 35.0 or (pe_t > 35.0 and peg_ok):
                    s_f4 += 2
        s_fund = s_f1 + s_f2 + s_f3 + s_f4

    s_stock = s_trend + s_vol + s_chip + s_fund

    # 4.3 Setup 判定樹 (C -> A -> B -> N)
    gap_up = t["low"] > t_prev["high"]
    cond_c = (gap_up or chg_pct >= 4.0) and (t["vol"] >= 1.50 * mv20) and (s_f1 >= 5 or s_f2 == 6)
    cond_a = (c_t > ma20 and c_t > ma60) and (c_t >= h10_prev or ((h20 - c_t) / h20 <= 0.03))
    cond_b = (c_t > ma60) and (c_t < 0.97 * h20)

    if cond_c:
        setup = "Setup C"
    elif cond_a:
        setup = "Setup A"
    elif cond_b:
        setup = "Setup B"
    else:
        setup = "Setup N"

    # 4.4 結構支撐與停損價
    p_entry = c_t
    if setup == "Setup A":
        p_sup = max(l5, ma20) if max(l5, ma20) < p_entry else min(l5, ma20)
    elif setup == "Setup B":
        below_mas = [m for m in (ma20, ma60) if 0 < m < c_t]
        nearest_ma = max(below_mas) if below_mas else ma60
        p_sup = min(l5, nearest_ma)
    elif setup == "Setup C":
        p_sup = t["low"]
    else:
        p_sup = l10

    p_stop_raw = round_tick_down(p_sup - float(get_tick(p_sup)))
    d_raw = max(0.0, p_entry - p_stop_raw)
    p_stop = round_tick_down(p_entry - max(1.0 * atr14, d_raw))
    a_nom = (p_entry - p_stop) / p_entry + c_fric
    a_eff = max(0.045, a_nom + 0.25 * (atr14 / p_entry))

    if a_nom <= 0.085:
        psi_wide = 1.00
    elif a_nom <= 0.125 and s_stock >= 65:
        psi_wide = (0.085 / a_nom) ** 2
    else:
        psi_wide = 0.00

    recent_ex = [f"{dt}(息{v[0]}/權{v[1]*10:.2f})" for dt, v in sorted(ex_events.items()) if dt >= daily_rows[-20]["date"]]

    return {
        "stock_id": sid,
        "name": target.name,
        "sector": target.sector,
        "date": t["date"],
        "open": t["open"],
        "close": c_t,
        "chg_pct": chg_pct,
        "vol": t["vol"],
        "mv20": mv20,
        "vol_ratio": vol_ratio,
        "ma10": ma10,
        "ma20": ma20,
        "ma20_prev": ma20_prev,
        "ma60": ma60,
        "ma240": ma240,
        "bias20": bias20,
        "bias60": bias60,
        "atr14": atr14,
        "h20": h20,
        "l20": l20,
        "l5": l5,
        "l10": l10,
        "rho_range": rho_range,
        "f5": f5,
        "f_trust3": f_trust3,
        "f_for3": f_for3,
        "dm5": dm5,
        "margin_note": margin_note,
        "sr_val": sr_val,
        "pe": t["pe"],
        "rev_yoy_t": rev_yoy_t,
        "q_info": q_info,
        "recent_ex": recent_ex,
        "ex_events": ex_events,
        "c_fric": c_fric,
        "is_limit_up": is_limit_up,
        "reject_liq": reject_liq,
        "reject_fraud": reject_fraud,
        "micro_drop_candle": micro_drop_candle,
        "high_vol_climax": high_vol_climax,
        "caution_notes": caution_notes,
        "s_trend": s_trend,
        "s_vol": s_vol,
        "s_chip": s_chip,
        "s_fund": s_fund,
        "s_stock": s_stock,
        "setup": setup,
        "p_entry": p_entry,
        "p_limit_up_cap": round_tick_down(p_entry * 1.03),
        "p_stop": p_stop,
        "a_nom": a_nom,
        "a_eff": a_eff,
        "psi_wide": psi_wide,
        "daily_rows": daily_rows,
    }


def evaluate_holding_dynamic(
    h_item: HoldingItem,
    st: dict,
    trading_rows: List[dict],
    w_live: float,
    macro_scen: dict,
    acct_stats: AccountStats,
) -> dict:
    """依據第 5 章規範計算既有持股的未實現 R、保本上移、在險資金、P0~P5 防線與加減碼建議。"""
    p_cost = h_item.avg_cost
    n_held = h_item.shares
    c_t = st["close"]
    atr14 = st["atr14"]
    c_fric = st["c_fric"]
    mv_live = n_held * c_t
    f_held = mv_live / w_live if w_live > 0 else 0.0
    pnl_live = mv_live - n_held * p_cost
    pnl_pct = (c_t - p_cost) / p_cost * 100.0 if p_cost > 0 else 0.0

    # 初始停損價 P_stop,0 (沿用建倉基準波動定錨)
    p_stop_0 = round_tick_down(p_cost - min(max(1.2 * atr14, 0.05 * p_cost), 0.07 * p_cost))
    a_0 = (p_cost - p_stop_0) / p_cost + c_fric if p_cost > 0 else 0.06
    r_t = (((c_t - p_cost) / p_cost) - c_fric) / a_0 if (p_cost > 0 and a_0 > 0) else 0.0
    p_stop_be = round_tick_up(p_cost * (1.0 + c_fric))

    # 計算持有天數與期間最高 R_t (供 P2 時間停損判斷)
    entry_dt = find_holding_entry_date(trading_rows, h_item.stock_id, n_held)
    since_rows = [r for r in st["daily_rows"] if entry_dt and r["date"] >= entry_dt]
    hold_days = len(since_rows) if since_rows else 0
    max_high = max((r["high"] for r in since_rows), default=c_t)
    max_r = (((max_high - p_cost) / p_cost) - c_fric) / a_0 if (p_cost > 0 and a_0 > 0) else r_t

    # 動態有效防守價 P_stop, active 與軌道
    if r_t >= 2.50 or st["bias20"] >= 0.12:
        trail_mode = "強動能軌(10MA)"
        floor_px = p_stop_be if r_t >= 1.50 else p_stop_0
        p_stop_active = round_tick_down(max(floor_px, st["ma10"]))
    elif r_t >= 1.50:
        trail_mode = "保本上移軌"
        p_stop_active = round_tick_down(max(p_stop_be, min(st["l5"], st["ma20"])))
    else:
        trail_mode = "初始結構防守軌"
        p_stop_active = max(p_stop_0, st["p_stop"])

    # 在險資金 r_open
    if r_t >= 1.50 and p_stop_active >= p_stop_be:
        r_open = 0.0
    else:
        r_open = max(0.0, n_held * (p_cost * (1.0 + c_fric) - p_stop_active) / w_live) if w_live > 0 else 0.0

    # P0 ~ P5 出場防線與鐵律檢核
    tc = (st["s_stock"] - 50.0) / 10.0 + 0.40 * macro_scen["s_total"]
    cfg = SETUP_CONFIG[st["setup"]]
    p_i = clip(cfg["p0"] + 0.025 * tc, cfg["p_min"], cfg["p_max"])
    lam = clip(1.00 + 0.08 * tc, 0.85, 1.45)
    dh20 = st["h20"] - st["l20"]
    if st["close"] > st["ma60"] and st["setup"] != "Setup N":
        dp_up = min(0.35 * st["p_entry"], lam * max(3.0 * atr14, 0.85 * dh20))
        p_target = round_tick_up(st["p_entry"] + dp_up)
    else:
        p_target = round_tick_up(min(st["ma60"] if st["ma60"] > 0 else c_t, c_t + 2.0 * atr14))

    triggers: List[str] = []
    action_label = "⚪ 續抱"
    sell_shares = 0

    if st["reject_fraud"] or st["micro_drop_candle"]:
        triggers.append("P0外生異常警戒")
    if c_t <= p_stop_active:
        triggers.append(f"P1硬停損(現{c_t:,.2f}<=守{p_stop_active:,.2f})")
        action_label = "🔴 撤資出清"
        sell_shares = n_held
    elif hold_days >= 6 and max_r < 0.50 and abs(r_t) <= 0.30 and tc < 1.0:
        triggers.append(f"P2時間停損(持{hold_days}日最高{max_r:+.2f}R)")
        action_label = "🔴 撤資換股"
        sell_shares = n_held
    elif r_t >= 2.50 or c_t >= p_target:
        triggers.append(f"P3達標鎖利({r_t:+.2f}R)")
        action_label = "🟠 減碼停利"
        sell_shares = math.floor(0.5 * n_held)
    elif st["high_vol_climax"]:
        triggers.append("P4末升段高潮減碼")
        action_label = "🟠 減碼控波"
        sell_shares = math.floor(0.5 * n_held)
    elif (r_t >= 2.50 or st["bias20"] >= 0.12) and c_t < st["ma10"]:
        triggers.append(f"P5破強動能10MA({st['ma10']:,.2f})")
        action_label = "🔴 移動停利清倉"
        sell_shares = n_held
    elif c_t < st["ma20"] and st["ma20"] < st["ma20_prev"] and r_t > 0:
        triggers.append(f"P5破下彎20MA({st['ma20']:,.2f})")
        action_label = "🔴 移動停利清倉"
        sell_shares = n_held

    # 鐵律三：單檔 > 25% 超標強制壓回 20% 內（若未全部清倉）
    if f_held > 0.25 and sell_shares < n_held:
        triggers.append(f"違反鐵律三(佔比{f_held*100:.1f}%>25%)")
        target_shares = math.floor((w_live * 0.20) / c_t)
        trim_needed = max(0, n_held - target_shares)
        if trim_needed > sell_shares:
            sell_shares = trim_needed
            action_label = "🟠 超標減碼"

    # P3 +2.50R 目標觸發價 & 金字塔加碼評估
    p3_trigger_px = round_tick_up(p_cost * (1.0 + c_fric + 2.50 * a_0))
    add_shares = 0
    add_note = "無"
    if sell_shares == 0 and r_t >= 1.50 and macro_scen["f_total"] >= 0.50 and tc >= 2.0 and f_held < cfg["f_max"]:
        pullback_ma10 = st["vol"] <= 0.65 * st["mv20"] and c_t >= st["ma10"] and c_t <= st["ma10"] * 1.03
        if pullback_ma10:
            p_stop_add = round_tick_down(min(st["l5"], st["ma10"]) - float(get_tick(c_t)))
            a_eff_add = max(0.045, ((c_t - p_stop_add) / c_t + c_fric) + 0.25 * (atr14 / c_t))
            r_star_h = max(0.0, p_i - (1.0 - p_i) / (max(0.1, ((p_target - c_t) / c_t - c_fric) / st["a_nom"])))
            r_kelly_h = min(0.015, 0.045 * min(r_star_h, 0.20) + 0.020 * max(0.0, r_star_h - 0.20))
            r_add = 0.50 * macro_scen["kappa_regime"] * acct_stats.kappa_dd * st["psi_wide"] * r_kelly_h
            f_add = min(r_add / a_eff_add, max(0.0, cfg["f_max"] - f_held))
            add_shares = math.floor((w_live * f_add) / (c_t * (1.0 + FRICTION_BUY)))
            if add_shares > 0:
                add_note = f"可順勢加碼 {add_shares} 股 (回測10MA縮量)"

    # 計算總體層級主動降載優先順序分數（僅在 F_held > F_total 時排序用）
    # 順位1: R_t < 0 (優先給虧損且 TC 最低者); 順位2: 佔比 > 20%; 順位3: 其餘
    if r_t < 0:
        derisk_rank = (1, tc)
    elif f_held > 0.20:
        derisk_rank = (2, -f_held)
    else:
        derisk_rank = (3, -st["atr14"] / c_t)

    post_shares = n_held - sell_shares
    post_mv = post_shares * c_t
    post_heat = 0.0 if post_shares == 0 else (r_open * (post_shares / n_held))

    return {
        "stock_id": h_item.stock_id,
        "name": h_item.name,
        "sector": st["sector"],
        "avg_cost": p_cost,
        "n_held": n_held,
        "close": c_t,
        "mv_live": mv_live,
        "f_held": f_held,
        "pnl_live": pnl_live,
        "pnl_pct": pnl_pct,
        "p_stop_0": p_stop_0,
        "a_0": a_0,
        "r_t": r_t,
        "p_stop_be": p_stop_be,
        "p_stop_active": p_stop_active,
        "trail_mode": trail_mode,
        "r_open": r_open,
        "hold_days": hold_days,
        "entry_dt": entry_dt or "未知",
        "max_r": max_r,
        "tc": tc,
        "s_stock": st["s_stock"],
        "p3_trigger_px": p3_trigger_px,
        "ma10": st["ma10"],
        "ma20": st["ma20"],
        "triggers": triggers,
        "action_label": action_label,
        "sell_shares": sell_shares,
        "add_shares": add_shares,
        "add_note": add_note,
        "post_shares": post_shares,
        "post_mv": post_mv,
        "post_heat": post_heat,
        "derisk_rank": derisk_rank,
        "atr_pct": atr14 / c_t * 100.0,
    }


def solve_portfolio_for_scenario(
    watchlist_static: List[dict],
    holdings_items: List[HoldingItem],
    holdings_static_map: Dict[str, dict],
    trading_rows: List[dict],
    macro_scen: dict,
    acct_stats: AccountStats,
    capital_override: Optional[float],
) -> Tuple[dict, List[dict], List[dict], List[str]]:
    """給定總體情境，聯動計算「既有持股動態調整」與「指定名單新開倉配置」。"""
    w_eval = capital_override if capital_override is not None else acct_stats.w_live
    f_total = macro_scen["f_total"]
    h_max = macro_scen["h_max"]
    s_total = macro_scen["s_total"]
    kappa_regime = macro_scen["kappa_regime"]
    f_sector_max = min(0.40, 0.65 * f_total)

    # 1. 先算既有持股處置與處置後佔用額度
    held_evals: List[dict] = []
    for h in holdings_items:
        st = holdings_static_map.get(h.stock_id)
        if st:
            held_evals.append(evaluate_holding_dynamic(h, st, trading_rows, w_eval, macro_scen, acct_stats))

    f_held_before = sum(x["mv_live"] for x in held_evals) / w_eval if w_eval > 0 else 0.0
    h_open_before = sum(x["r_open"] for x in held_evals)
    f_held_post = sum(x["post_mv"] for x in held_evals) / w_eval if w_eval > 0 else 0.0
    h_open_post = sum(x["post_heat"] for x in held_evals)
    cash_post = acct_stats.cash + sum(x["sell_shares"] * x["close"] for x in held_evals)

    sector_held_post: Dict[str, float] = {}
    for x in held_evals:
        sector_held_post[x["sector"]] = sector_held_post.get(x["sector"], 0.0) + (x["post_mv"] / w_eval if w_eval > 0 else 0.0)

    # 2. 檢查總體層級主動降載（Macro De-risking Override）
    derisk_notes: List[str] = []
    if f_held_post > f_total + 0.05 and w_eval > 0:
        excess_pct = f_held_post - f_total
        excess_amt = excess_pct * w_eval
        derisk_notes.append(
            f"觸發總體主動降載：既有持股處置後佔比仍達 `{f_held_post*100:.1f}%`，高於總上限 `{f_total*100:.1f}%`（超標 `{excess_pct*100:.1f}%` / 約 `{excess_amt:,.0f} 元`）。"
        )
        candidates = [x for x in held_evals if x["post_shares"] > 0]
        candidates.sort(key=lambda x: x["derisk_rank"])
        rem_amt = excess_amt
        for c in candidates:
            if rem_amt <= 0:
                break
            max_trim_amt = c["post_mv"]
            trim_amt = min(rem_amt, max_trim_amt)
            trim_sh = min(c["post_shares"], math.ceil(trim_amt / c["close"]))
            if trim_sh > 0:
                derisk_notes.append(
                    f"降載順位 `{c['stock_id']} {c['name']}`（R={c['r_t']:+.2f}R, TC={c['tc']:+.2f}, 佔比={c['post_mv']/w_eval*100:.1f}%）：建議額外減碼 `{trim_sh} 股`（回收約 `{trim_sh*c['close']:,.0f} 元`）。"
                )
                rem_amt -= trim_sh * c["close"]

    # 3. 計算指定名單新開倉（同步計算「含持股約束實際可用額度」與「純單筆獨立理論比例」）
    f_avail_port = max(0.0, f_total - f_held_post)
    r_avail_heat = max(0.0, h_max - h_open_post)
    f_avail_cash = (cash_post / (w_eval * (1.0 + FRICTION_BUY))) if w_eval > 0 else 1.0

    rows: List[dict] = []
    for st in watchlist_static:
        s_stock = st["s_stock"]
        tc = (s_stock - 50.0) / 10.0 + 0.40 * s_total
        cfg = SETUP_CONFIG[st["setup"]]
        p_i = clip(cfg["p0"] + 0.025 * tc, cfg["p_min"], cfg["p_max"])
        q_i = 1.0 - p_i

        lam = clip(1.00 + 0.08 * tc, 0.85, 1.45)
        dh20 = st["h20"] - st["l20"]
        if st["close"] > st["ma60"] and st["setup"] != "Setup N":
            dp_up = min(0.35 * st["p_entry"], lam * max(3.0 * st["atr14"], 0.85 * dh20))
            p_target = round_tick_up(st["p_entry"] + dp_up)
        else:
            p_target = round_tick_up(min(st["ma60"] if st["ma60"] > 0 else st["p_entry"], st["p_entry"] + 2.0 * st["atr14"]))

        b_i = max(0.0, (p_target - st["p_entry"]) / st["p_entry"] - st["c_fric"])
        B_i = b_i / st["a_nom"] if st["a_nom"] > 0 else 0.0
        exp_r = p_i * B_i - q_i

        gate_reasons: List[str] = []
        if st["reject_liq"]:
            gate_reasons.append("流動性/排除否決")
        if st["reject_fraud"]:
            gate_reasons.append("財報現金流/負債地雷")
        if st["is_limit_up"]:
            gate_reasons.append("一字鎖漲停不追高")
        if st["setup"] == "Setup N":
            gate_reasons.append("季線下Setup N禁買")
        if st["psi_wide"] == 0.0:
            gate_reasons.append(f"停損過寬({st['a_nom']*100:.1f}%)或體質<65分")
        if B_i < 1.80:
            gate_reasons.append(f"盈虧比{B_i:.2f}<1.80")
        if exp_r < 0.25:
            gate_reasons.append(f"期望值{exp_r:+.2f}R<+0.25R")

        eligible = (len(gate_reasons) == 0) and (f_total > 0)
        if eligible:
            r_star = max(0.0, p_i - q_i / B_i)
            r_kelly = min(0.015, 0.045 * min(r_star, 0.20) + 0.020 * max(0.0, r_star - 0.20))
            r_actual = kappa_regime * acct_stats.kappa_dd * st["psi_wide"] * r_kelly
            f_cap = cfg["f_max"] * max(0.50, kappa_regime)
            f_raw = min(r_actual / st["a_eff"], f_cap)
        else:
            r_star = 0.0
            r_actual = 0.0
            f_raw = 0.0

        rows.append({
            **st,
            "tc": tc,
            "p_i": p_i,
            "p_target": p_target,
            "b_i": b_i,
            "B_i": B_i,
            "exp_r": exp_r,
            "r_star": r_star,
            "r_actual": r_actual,
            "f_raw": f_raw,
            "f_sec": f_raw,
            "f_final": 0.0,
            "eligible": eligible,
            "gate_reasons": gate_reasons,
        })

    # 4.6 階段一：同族群上限收斂（扣除既有持股同族群已佔用額度）
    by_sector: Dict[str, List[dict]] = {}
    for row in rows:
        if row["f_raw"] > 0:
            by_sector.setdefault(row["sector"], []).append(row)

    for sec, grp in by_sector.items():
        grp.sort(key=lambda x: x["tc"], reverse=True)
        for drop_row in grp[3:]:
            drop_row["f_sec"] = 0.0
            drop_row["gate_reasons"].append(f"同族群({sec})限前3名汰弱")
        kept = grp[:3]
        sec_room = max(0.0, f_sector_max - sector_held_post.get(sec, 0.0))
        sec_sum = sum(x["f_sec"] for x in kept)
        if sec_sum > sec_room and sec_sum > 0:
            scale = sec_room / sec_sum
            for x in kept:
                x["f_sec"] = x["f_sec"] * scale

    # 4.6 階段二：剩餘整體資金水位、剩餘在險額度與可用現金全域收斂
    sum_f_sec = sum(x["f_sec"] for x in rows)
    sum_r_sec = sum(x["f_sec"] * x["a_nom"] for x in rows)
    if sum_f_sec > 0:
        cap_f = min(f_avail_port, f_avail_cash)
        eta_port = min(
            1.0,
            cap_f / (sum_f_sec + 1e-9),
            r_avail_heat / (sum_r_sec + 1e-9) if sum_r_sec > 0 else 1.0,
        )
    else:
        eta_port = 1.0

    for x in rows:
        x["f_final"] = round_step(eta_port * x["f_sec"], 0.001) if x["f_sec"] > 0 else 0.0
        if x["eligible"] and x["f_final"] == 0.0 and "持股水位已滿" not in x["gate_reasons"]:
            if f_avail_port <= 0:
                x["gate_reasons"].append("既有持股已佔滿總體水位上限")
            elif r_avail_heat <= 0:
                x["gate_reasons"].append("總在險熱度額度已滿")

    rows.sort(key=lambda x: (x["f_final"] > 0, x["f_final"], x["s_stock"]), reverse=True)

    meta = {
        **macro_scen,
        "w_eval": w_eval,
        "f_held_before": round(f_held_before, 4),
        "h_open_before": round(h_open_before, 4),
        "f_held_post": round(f_held_post, 4),
        "h_open_post": round(h_open_post, 4),
        "cash_post": round(cash_post, 0),
        "f_avail_port": round(f_avail_port, 4),
        "r_avail_heat": round(r_avail_heat, 4),
        "f_sector_max": round(f_sector_max, 4),
        "eta_port": round(eta_port, 4),
        "new_allocated": round(sum(x["f_final"] for x in rows), 4),
        "new_heat_nom": round(sum(x["f_final"] * x["a_nom"] for x in rows), 4),
    }
    return meta, held_evals, rows, derisk_notes


# ═══════════════════════════════════════════════════
# Markdown 報告組裝 (Kelly_data.md)
# ═══════════════════════════════════════════════════
def render_markdown(
    macro: MacroResult,
    acct: AccountStats,
    scen_a: Tuple[dict, List[dict], List[dict], List[str]],
    scen_b: Tuple[dict, List[dict], List[dict], List[str]],
    excluded: List[str],
    missing_stocks: List[str],
    snapshot_total: float,
) -> str:
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    meta_a, held_a, rows_a, derisk_a = scen_a
    meta_b, held_b, rows_b, derisk_b = scen_b

    lines: List[str] = []
    lines.append("# 凱利公式後台量化底稿（Kelly_data）")
    lines.append("")
    lines.append(f"- **運算時間** : `{now_str}` ｜ **最新台股交易日** : `{macro.taiex_date}`")
    lines.append(
        f"- **帳戶即時淨值 ($W_t$)** : `{acct.w_live:,.0f} 元`（現金 `{acct.cash:,.0f} 元` `{acct.cash/acct.w_live*100:.1f}%` ＋ 股票即時市值 `{acct.mv_live:,.0f} 元` `{acct.mv_live/acct.w_live*100:.1f}%`；`stocks.csv` 快照總計 `{snapshot_total:,.0f} 元`）"
    )
    lines.append(
        f"- **回撤斷路器 ($\\kappa_{{dd}}$)** : 峰值 `{acct.w_peak:,.0f} 元` ({acct.w_peak_date})｜當前回撤 **`{acct.dd_pct*100:.2f}%`**｜連敗次數 `L_streak = {acct.l_streak}`（最近平倉：`{acct.last_closed_str}`）$\implies$ **`κ_dd = {acct.kappa_dd:.2f}`**"
    )
    if excluded:
        lines.append(f"- **手動排除標的** : `{', '.join(excluded)}`")
    if missing_stocks:
        lines.append("")
        lines.append("> [!WARNING]")
        lines.append("> **缺漏個股 CSV 資料（已略過未納入計算）**")
        for ms in missing_stocks:
            lines.append(f"> - {ms}")
    if macro.stale_warnings:
        lines.append("")
        lines.append("> [!WARNING]")
        lines.append("> **跨資產數據日期落差提醒（請優先確認）**")
        for w in macro.stale_warnings:
            lines.append(f"> - {w}")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 1. 第一層：總體局勢與整體資金比例基準")
    lines.append("")
    lines.append("### 1.1 總體輸入數據快照與子分數明細")
    lines.append("")
    lines.append("| 指標項目 | 最新數據快照 | 子分數 | 備註 |")
    lines.append("| :--- | :--- | :---: | :--- |")
    lines.append(f"| **加權指數 (TAIEX)** | `{macro.taiex_close:,.2f}` ({macro.taiex_chg_pct:+.2f}%) | `m1={macro.m1:+d}, m2={macro.m2:+d}, m3={macro.m3:+d}` | 單日外資現貨 `{macro.foreign_1d_100m:+.1f} 億` / 3日法人 `{macro.inst_3d_100m:+.1f} 億` |")
    lines.append(f"| **櫃買指數 (TPEx)** | `{macro.tpex_close:,.2f}` ({macro.tpex_chg_pct:+.2f}%) | `m4={macro.m4:+d}` | **台股技術總分 $S_{{tech}} = {macro.s_tech:+d}$** |")
    lines.append(f"| **美股 VIX / 費半 SOX** | VIX `{macro.details['vix']}` / SOX `{macro.details['sox_pct']}` | `e1={macro.e1:+.1f}` | 日期：VIX `{macro.json_dates['VIX']}` / SOX `{macro.json_dates['SOX']}` |")
    lines.append(f"| **台指期外資淨空單** | `{macro.details['net_short']}` | `e2={macro.e2:+.1f}` | 日期：`{macro.json_dates['Net-Short']}` |")
    lines.append(f"| **新台幣匯率 / 美10Y債** | `{macro.details['fx']}` / `{macro.details['us10y']}` | `e3={macro.e3:+.1f}` | 日期：FX `{macro.json_dates['USD-TWD']}` / 10Y `{macro.json_dates['US-10yr-bond']}` |")
    lines.append(f"| **波動與暴跌即時煞車** | ATR5/ATR60 = `{macro.atr5:.1f}/{macro.atr60:.1f}` (比值 `{macro.nu_mkt:.2f}`) | **`κ_vol={macro.kappa_vol:.2f}`** | $\\kappa_{{atr}}={macro.kappa_atr:.2f}$, $\\kappa_{{shock}}={macro.kappa_shock:.2f}$ (A:{macro.details['cond_a']}, B:{macro.details['cond_b']}) |")
    lines.append("")
    lines.append("### 1.2 總體雙情境對照表（供 AI 依 `Intelligence.md` 行事曆決定是否扣減 `e4`）")
    lines.append("")
    lines.append("| 情境（事件緩衝 $e_4$） | 綜合總分 $S_{\\text{total}}$ | 氣候燈號 | 基準水位 $F_{\\text{base}}$ | 波動/回撤乗數 | **整體資金上限 $F_{\\text{total}}$** | **最低保留現金** | 總在險上限 $H_{\\max}$ | 環境乘數 $\\kappa_{\\text{regime}}$ |")
    lines.append("| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for label, m in [("情境 A：無重大事件 ($e_4=0.0$)", meta_a), ("情境 B：2日內有重大事件 ($e_4=-0.5$)", meta_b)]:
        lines.append(
            f"| **{label}** | `{m['s_total']:+.1f}` | {m['regime_label']} | `{m['f_base']*100:.1f}%` | `{macro.kappa_vol:.2f} / {macro.kappa_dd:.2f}` | **`{m['f_total']*100:.1f}%`** | **`{m['f_cash_min']*100:.1f}%`** | `{m['h_max']*100:.2f}%` | `{m['kappa_regime']:.2f}` |"
        )
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 2. 既有持股動態風控檢核（來自 `stocks.csv` 與 `trading_detail.csv`）")
    lines.append("")
    lines.extend(_render_holdings_table(held_a, meta_a, derisk_a))
    if derisk_b and derisk_b != derisk_a:
        lines.append("")
        lines.append("**情境 B（重大事件 $e_4=-0.5$）總體主動降載補充**：")
        for dn in derisk_b:
            lines.append(f"- {dn}")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 3. 第二層：`00_Setting.md` 指定名單量化評分與資金配置")
    lines.append("")
    lines.append("### 3.1 情境 A（無重大事件 $e_4 = 0.0$）指定名單配置總表")
    lines.append("")
    lines.extend(_render_stock_table(rows_a, meta_a["w_eval"]))
    lines.append(
        f"\n> **情境 A 雙軌額度彙整**：既有持股處置後佔 `{meta_a['f_held_post']*100:.1f}%`（在險熱度 `{meta_a['h_open_post']*100:.2f}%`）｜剩餘可買額度 **`{meta_a['f_avail_port']*100:.1f}%`**（剩餘熱度 `{meta_a['r_avail_heat']*100:.2f}%`）｜新開倉投入 **`{meta_a['new_allocated']*100:.1f}%`**｜處置與開倉後現金 `{meta_a['cash_post']:,.0f} 元`（總上限 `{meta_a['f_total']*100:.1f}%`）。"
    )
    lines.append("")
    lines.append("### 3.2 情境 B（未來 2 日有重大事件 $e_4 = -0.5$）指定名單配置總表")
    lines.append("")
    lines.extend(_render_stock_table(rows_b, meta_b["w_eval"]))
    lines.append(
        f"\n> **情境 B 雙軌額度彙整**：既有持股處置後佔 `{meta_b['f_held_post']*100:.1f}%`（在險熱度 `{meta_b['h_open_post']*100:.2f}%`）｜剩餘可買額度 **`{meta_b['f_avail_port']*100:.1f}%`**（剩餘熱度 `{meta_b['r_avail_heat']*100:.2f}%`）｜新開倉投入 **`{meta_b['new_allocated']*100:.1f}%`**｜處置與開倉後現金 `{meta_b['cash_post']:,.0f} 元`（總上限 `{meta_b['f_total']*100:.1f}%`）。"
    )
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 4. 個股四維明細與財務防雷底稿（供 AI 覆核理由與寫白話報告）")
    lines.append("")
    return "\n".join(lines)


def _render_holdings_table(held_rows: List[dict], meta: dict, derisk_notes: List[str]) -> List[str]:
    out = [
        f"> **處置前現況**：持股合計 `{meta['f_held_before']*100:.1f}%`｜在險熱度 `{meta['h_open_before']*100:.2f}%`（情境 A 上限 `{meta['h_max']*100:.2f}%`）。",
        "",
        "| 代號名稱 | 庫存 / 成本 | 現價 / 即時市值 (佔比) | 損益 / 未實現 $R_t$ | 初始停損 $P_0$ / 有效防守線 | 在險熱度 $r_{\\text{open}}$ | P3 目標價 ($+2.5R$) | 建議動作與觸發檢核 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for h in held_rows:
        trig = "、".join(h["triggers"]) if h["triggers"] else f"守穩防守線({h['trail_mode']})"
        act_str = f"{h['action_label']}"
        if h["sell_shares"] > 0:
            act_str += f" **賣 `{h['sell_shares']} 股`**"
        elif h["add_shares"] > 0:
            act_str += f"（{h['add_note']}）"
        out.append(
            f"| **{h['stock_id']} {h['name']}** | `{h['n_held']} 股` / `{h['avg_cost']:,.2f}` | `{h['close']:,.2f}` / `{h['mv_live']:,.0f}` (**`{h['f_held']*100:.1f}%`**) | `{h['pnl_live']:+,.0f}` (**`{h['r_t']:+.2f}R`**) | `{h['p_stop_0']:,.2f}` / **`{h['p_stop_active']:,.2f}`** | `{h['r_open']*100:.2f}%` | `{h['p3_trigger_px']:,.2f}` | {act_str}｜{trig}（持{h['hold_days']}日, 最高{h['max_r']:+.2f}R） |"
        )
    if derisk_notes:
        out.append("")
        out.append("> [!WARNING]")
        out.append("> **總體層級主動降載警示（情境 A 基準）**")
        for dn in derisk_notes:
            out.append(f"> - {dn}")
    return out


def _render_stock_table(rows: List[dict], w_eval: float) -> List[str]:
    out = [
        "| 代號名稱 | 族群 | 收盤價 | 體質分 / TC | 型態 / 勝率 | 停損價 (名目% / 緩衝%) | 目標價 / 盈虧比 | 期望值 | **最終資金比例** | 參考股數(金額) | 狀態與未入選原因 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for r in rows:
        status = "✅ 建議配置" if r["f_final"] > 0 else f"⚪ 觀望 ({'、'.join(r['gate_reasons'])})"
        if r["f_final"] > 0 and w_eval > 0:
            shares = math.floor((w_eval * r["f_final"]) / (r["p_entry"] * (1.0 + FRICTION_BUY)))
            amt = shares * r["p_entry"]
            cap_cell = f"`{shares:,}股` (`{amt:,.0f}元`)"
        else:
            cap_cell = "`0`"
        out.append(
            f"| **{r['stock_id']} {r['name']}** | {r['sector']} | `{r['close']:,.2f}` | `{r['s_stock']}` / `{r['tc']:+.2f}` | {r['setup']} / `{r['p_i']*100:.1f}%` | `{r['p_stop']:,.2f}` (`{r['a_nom']*100:.1f}%` / `{r['a_eff']*100:.1f}%`) | `{r['p_target']:,.2f}` / `{r['B_i']:.2f}` | `{r['exp_r']:+.2f}R` | **`{r['f_final']*100:.1f}%`** | {cap_cell} | {status} |"
        )
    return out


def append_detail_cards(lines: List[str], cards: List[dict]) -> List[str]:
    for st in cards:
        q = st["q_info"]
        if q and q["ocf_q"] is not None:
            opm_str = f"{q['opm_q']}%" if q["opm_q"] is not None else "N/A"
            roe_str = f"{q['roe_q']}%" if q["roe_q"] is not None else "N/A"
            q_str = f"{q['q_name']} EPS `{q['eps_q']}` (前季 `{q['eps_q1']}`, 去年 `{q['eps_q4']}`), OPM `{opm_str}`, ROE `{roe_str}`, OCF `{q['ocf_q']:,.0f}`"
        elif q:
            q_str = f"{q['q_name']} EPS `{q['eps_q']}`"
        else:
            q_str = "ETF 無財報"
        ex_str = "、".join(st["recent_ex"]) if st["recent_ex"] else "近20日無除權息"
        caut_str = "；".join(st["caution_notes"]) if st["caution_notes"] else "無特殊異常"
        lines.append(f"### {st['stock_id']} {st['name']}（{st['sector']}）")
        lines.append(
            f"- **市況與均線** : 收 `{st['close']:,.2f}` ({st['chg_pct']:+.2f}%)｜量能比 `{st['vol_ratio']:.2f}x`｜MA10 `{st['ma10']:,.2f}` / MA20 `{st['ma20']:,.2f}` / MA60 `{st['ma60']:,.2f}` / MA240 `{st['ma240']:,.2f}`｜ATR14 `{st['atr14']:.2f}`"
        )
        lines.append(
            f"- **四維評分 ({st['s_stock']}/100)** : 趨勢 `{st['s_trend']}/28` ＋ 量價 `{st['s_vol']}/24` ($\\rho={st['rho_range']:.2f}$) ＋ 籌碼 `{st['s_chip']}/24` (5日法人 `{st['f5']:+,.0f}`, {st['margin_note']}, 券資比 `{st['sr_val']:.1f}%`) ＋ 基本面 `{st['s_fund']}/24` (PE `{st['pe']}`, 營收YoY `{st['rev_yoy_t']}%`)"
        )
        lines.append(f"- **季財報與除權息** : {q_str}｜除權息：`{ex_str}`")
        lines.append(f"- **風控覆核備註** : {caut_str}")
        lines.append("")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description="執行台股雙層修正凱利與持股動態風控計算並匯出至 Kelly_data.md")
    parser.add_argument("--capital", type=float, default=None, help="選填：覆寫總資金（台幣元）；預設採用 stocks.csv 即時淨值")
    parser.add_argument("--exclude", type=str, default="", help="選填：逗號分隔排除之股票代號（例如處置股 3532,2409）")
    parser.add_argument("--dd-mult", type=float, default=None, help="選填：手動覆寫帳戶回撤斷路器乘數 κ_dd")
    parser.add_argument("--output", type=str, default=str(OUTPUT_PATH), help="輸出 Markdown 路徑")
    args = parser.parse_args()

    excluded = [x.strip() for x in args.exclude.split(",") if x.strip()]
    targets = load_watchlist(SETTING_PATH)
    if not targets:
        print(f"✗ 名單為空: {SETTING_PATH}")
        return 1

    snapshot_total, cash, holdings_items = load_holdings(HOLDINGS_PATH)
    trading_rows = load_trading_detail(TRADING_DETAIL_PATH)

    # 評估指定名單與持股之靜態數據（共用快取避免重複讀檔）
    static_cache: Dict[str, dict] = {}
    missing_stocks: List[str] = []
    watchlist_static: List[dict] = []

    for t in targets:
        daily_path = STOCKS_DIR / f"{t.stock_id}_daily.csv"
        if not daily_path.exists():
            missing_stocks.append(f"`{t.stock_id} {t.name}`（找不到 `{daily_path.name}`）")
            continue
        st = evaluate_stock_static(t, t.stock_id in excluded)
        static_cache[t.stock_id] = st
        watchlist_static.append(st)

    for h in holdings_items:
        if h.stock_id not in static_cache:
            daily_path = STOCKS_DIR / f"{h.stock_id}_daily.csv"
            if not daily_path.exists():
                missing_stocks.append(f"`{h.stock_id} {h.name}`（持股缺少 `{daily_path.name}`）")
                continue
            ht = StockTarget(stock_id=h.stock_id, name=h.name, sector=h.sector)
            static_cache[h.stock_id] = evaluate_stock_static(ht, h.stock_id in excluded)

    if not watchlist_static and not holdings_items:
        print("✗ 名單與持股皆缺少 daily.csv，無法運算")
        return 1

    live_mv = sum(
        h.shares * static_cache[h.stock_id]["close"]
        for h in holdings_items
        if h.stock_id in static_cache
    )
    acct_stats = compute_account_stats(trading_rows, cash, live_mv, args.dd_mult)
    macro = compute_macro(kappa_dd=acct_stats.kappa_dd)

    scen_a = solve_portfolio_for_scenario(
        watchlist_static, holdings_items, static_cache, trading_rows, macro.evaluate_scenario(e4=0.0), acct_stats, args.capital
    )
    scen_b = solve_portfolio_for_scenario(
        watchlist_static, holdings_items, static_cache, trading_rows, macro.evaluate_scenario(e4=-0.5), acct_stats, args.capital
    )

    md_text = render_markdown(macro, acct_stats, scen_a, scen_b, excluded, missing_stocks, snapshot_total)
    # 補上所有關聯個股明細（指定名單 ＋ 既有持股去重）
    detail_cards = []
    seen = set()
    for r in scen_a[2]:
        if r["stock_id"] not in seen:
            seen.add(r["stock_id"])
            detail_cards.append(r)
    for h in holdings_items:
        if h.stock_id in static_cache and h.stock_id not in seen:
            seen.add(h.stock_id)
            detail_cards.append(static_cache[h.stock_id])
    full_lines = md_text.splitlines()
    append_detail_cards(full_lines, detail_cards)
    md_text = "\n".join(full_lines) + "\n"

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".md.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(md_text)
    os.replace(tmp_path, out_path)

    print(f"✓ 已匯出凱利量化底稿至: {out_path}")
    print(f"  帳戶即時淨值: {acct_stats.w_live:,.0f} 元 | 回撤 DD={acct_stats.dd_pct*100:.2f}% | 連敗 L={acct_stats.l_streak} | κ_dd={acct_stats.kappa_dd:.2f}")
    print(f"  情境 A (e4= 0.0): F_total={scen_a[0]['f_total']*100:.1f}%, 持股處置後={scen_a[0]['f_held_post']*100:.1f}%, 新開倉={scen_a[0]['new_allocated']*100:.1f}%")
    print(f"  情境 B (e4=-0.5): F_total={scen_b[0]['f_total']*100:.1f}%, 持股處置後={scen_b[0]['f_held_post']*100:.1f}%, 新開倉={scen_b[0]['new_allocated']*100:.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
