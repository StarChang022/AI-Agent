# 多重任務

**每日交易數據 + 匯出數據 + 主要指數／市場情緒 + 凱利公式**
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/multiple_daily_export_Indices-Trends_Kelly_data.py"

**每日交易數據 + 匯出數據**
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/multiple_daily_export.py"

**每日交易數據 + 每月營收 + 每季財報 + 匯出數據**
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/multiple_daily_monthly_quaterly_export.py"

<!-- ---------- 分隔線 ---------- -->

# 股票數據

**每日交易數據**
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/data_daily.py"

**每月營收**
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/data_monthly.py"

**每季財報**
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/data_quaterly.py"

**匯出數據 CSV**
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/export.py"

## 備註說明

- **[A欄]stock_id** : 股票代號。
- **[B欄]stock_name** : 股票名稱。
- **[C欄]google_sheet_daily** : 標的每日交易數據（例如 1476 儒鴻 2026/12/18 的開盤、最高、最低、收盤、漲跌、成交股數等）的資料表連結。
- **[D欄]google_sheet_monthly** : 標的每月營收的資料表連結。
- **[E欄]google_sheet_quarterly** : 標的每季財報（包含EPS、ROE、毛利率等數據）的資料表連結。
- **[F欄]daily** : True 或 False 選項，當執行更新每日交易數據的指令，如果選擇 True 表示此標的需要更新每日交易數據。以及後續匯出時，如果此標的有被選擇 True，則可以匯出此標的的每日交易數據 csv 檔。
- **[G欄]monthly** : True 或 False 選項，當執行更新每月營收的指令，如果選擇 True 表示此標的需要更新每月營收數據。以及後續匯出時，如果此標的有被選擇 True，則可以匯出此標的的每月營收 csv 檔。
- **[H欄]quarterly** : True 或 False 選項，當執行更新每季財報的指令，如果選擇 True 表示此標的需要更新每季財報數據。以及後續匯出時，如果此標的有被選擇 True，則可以匯出此標的的每季財報 csv 檔。

<!-- ---------- 分隔線 ---------- -->

# 主要指數／市場情緒

**日常手動執行** （預設重刷近 7 天並補齊最新已收盤交易日）
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/Indices-Trends.py"

**自訂重刷最近 N 天** （例如重刷近 14 天）
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/Indices-Trends.py" --days 14

**指定起始日期全量回補** （例如從 2026-01-01 起重算）
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/Indices-Trends.py" --from 2026-01-01

<!-- ---------- 分隔線 ---------- -->

# 凱利公式

**日常預設執行** （計算百分比水位）
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Python/Kelly_data.py"