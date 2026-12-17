# 更新「主要指數」與「市場情緒」

## 日常手動執行（預設重刷近 7 天並補齊最新已收盤交易日）
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Indices-Trends.py"

## 自訂重刷最近 N 天（例如重刷近 14 天）
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Indices-Trends.py" --days 14

## 指定起始日期全量回補（例如從 2026-01-01 起重算）
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Indices-Trends.py" --from 2026-01-01

## 只更新特定檔案（以檔名關鍵字過濾）
python3 "/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Indices-Trends.py" --only TWSE

<!-- ---------- 分隔線 ---------- -->