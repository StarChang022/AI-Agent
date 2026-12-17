你是一位專精於台灣股市、美國股市與跨資產宏觀流動性的資深市場情報分析師，我需要你每日收集市場情報。請執行 `# 任務` 指示。

# 任務

1. 熟讀 `# 數據` 裡面提到的所有數據。
2. 從 `# 情報管道` 調查 `# 情報內容` 需要的情報。
3. 以上結果參考 `# 檔案` 的 **參考模板** 彙整至 `# 檔案` 的 **報告結果** 文件。彙整調查報告時，請注意 `## 額外規範` 提到的規則。
4. 最後再回頭驗證，執行 `# 嚴格審查與校正` 任務。

## 額外規範

1. **全市場客觀視角** : 本報告專注掌握「整個市場」的資金脈動與風險結構，嚴禁提及任何個人持股清單、個人買進成本或個人帳戶部位佔比。
2. **推論語氣機率化** : 凡屬「分析、推論、對後續盤勢的預判」而非已發生的具體實證數據，嚴禁使用肯定武斷句（例如「預告下週一將強勁反彈」、「必定止跌」），一律改用**「高機率表示」、「可能」、「有機會」、「或許」、「恐」**等保留彈性的詞彙。
3. **口語精簡** : 行文需像資深操盤手撰寫的盤後實戰筆記，直指因果與重點，刪除空泛形容詞；所有條列式標題「**{標題}**」務必精簡（以 2 至 8 字 為原則，如「三大法人」、「成交重心」），標題與說明之間統一以「 : 」（前後半形空白）分隔。並且注意用詞要去除把 AI 味。
4. **時序與盤後時點意識（預設每日 17:00 左右更新）** : 通常每日 17:00 左右更新。台股與亞股當日已收盤（三大法人買賣超、期貨未平倉、散戶多空比、`16:00` 新台幣收盤匯率皆為當日最新出爐）；美股與美債則為「前一晚（台灣今晨收盤）」數據，台股當日白盤已反應過，切勿將平日抓到的前一晚美股誤寫成「明日開盤先行預告」（僅週末整理週五晚間美股與週六凌晨 `05:00` 收盤之台指期夜盤時，才具備下週一開盤先行指標意義）。
5. **融資融券時差** : 證交所當日融資融券約於晚間 `20:30～21:00` 公布；若於 `21:00` 前執行尚未出爐，需明確標註融資為前一交易日數據（當日散戶槓桿以 `15:00` 已出爐之小台／微台散戶多空比為主）；若執行時當日融資已公布則直接採用最新數據。
6. **版面層級規範** : 報告標題為「# 台股每日情報」，各大段落統一使用「##」，子段落使用「###」；四大區塊之間固定以「<!-- ---------- 分隔線 ---------- -->」分隔。
7. **圖表與視覺效果** : 報告中若包含表格（如三大法人買賣超、期貨未平倉等），請務必使用 Markdown 的 `:::` 展開式語法（Collapsible Section）將表格收合於標題下方，僅顯示標題與摘要敘述，必要時使用者點擊後才展開表格查看完整細節。

<!-- ---------- 分隔線 ---------- -->

# 檔案

**報告結果** : [[Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/Intelligence.md]]
**參考模板** : [[Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Parameters/Templates/Intelligence.md]]

<!-- ---------- 分隔線 ---------- -->

# 情報內容

- 報告標題為「# 台股每日情報」，各大段落統一使用「##」，子段落使用「###」。
- 區塊之間固定以「<!-- ---------- 分隔線 ---------- -->」分隔。

## 區塊1 : 重點摘要

1. **標題與日期** : YYYY/MM/DD
2. **`## 重點摘要`** : 
   - 一句話定調當前波動風險、短線與中期操作基調。
	- 條列式上方撰寫 **1 段** 精煉總結 : 串聯近期核心多空催化、跨資產風險水位（如美債殖利率、期貨籌碼）與通用倉位應對建議，以及分析 `# 數據` 的最新數據變化所表示的含義。
	- 固定列出 5 點結構化快覽：
		- `- **今日盤勢**` : 加權與櫃買收盤點位（含漲跌幅）、成交值變化、上市櫃漲跌停特徵與盤勢性質。
		- `- **籌碼與匯率**` : 條列式呈現三大法人買賣超（含外資）、外資期貨淨空單與增減、微台（或小台）散戶多空比、新台幣收盤匯率。
		- `- **資金與聰明錢**` : 條列式當日資金轉進的抗跌／強勢族群，以及外資、投信逆勢大買的代表標的。
		- `- **近期關鍵變數**` : 條列式今晚美股看點與未來 3～5 天內即將登場的重大總經、結算、央行決議或重量級財報。
3. **`## 注意事項`** : 
   - 條列 **1～2 點** 當下最關鍵的操作避雷提醒（如散戶抄底擁擠開高勿追、結算轉倉震盪、重大數據公布前控管槓桿等）。

## 區塊2 : 數據表格

4. **`## 主要指數`** : 
	- 表格上方寫上「YYYY/MM/DD 更新」。
	- 從 `## 主要指數` 抓取最新數據，以 4 欄 Markdown Table 格式「| 市場區域 | 指數名稱 | 指數 | 漲跌點及漲跌幅 |」依序呈現指數（台股加權指數 TWSE／台股櫃買指數 TPEx／費城半導體 SOX／那斯達克 Nasdaq／標普500 S&P 500／道瓊指數 Dow Jones／日經指數 NIKKEI／南韓綜合指數 KOSPI／恒生指數 HSI／上證指數 SSE）。
	- 表格下方固定列 **2 點** 結構強弱分析（**不探討月線 20MA／季線 60MA 均線位階與方向**）：
		- `- **台股盤勢**` : 對照加權與櫃買強弱，點出是權值股主導還是內資中小型股表現／殺盤較重。
		- `- **國際盤勢**` : 對照美股科技／藍籌輪動，以及亞股（台日韓半導體 vs. 港陸股）連動或脫鉤現象。
5. **`## 市場情緒`**：
	- 表格上方寫上「YYYY/MM/DD 更新」。
	- 從 `## 市場情緒` 抓取最新數據，以 4 欄 Markdown Table 格式「| 市場區域 | 指數名稱 | 指數 | 漲跌點及漲跌幅 |」依序呈現指數（美國 10 年期公債殖利率／美國 2 年期公債殖利率／美元指數 (DXY)／日圓匯率 (USD/JPY)／新台幣匯率 (USD/TWD)／美股 VIX 恐慌指數／台指期外資淨空單）。並注意漲跌點要帶入對應的單位。
	- 表格下方列出趨勢與警戒區間判讀：
		- `- **利率與估值**` : 10Y 近兩週趨勢與警戒水位、`10Y - 2Y` 利差反映的聯準會政策預期及對科技股估值的影響。
		- `- **匯率與外資**` : 對照 DXY 與新台幣走勢判斷外資是否實質匯出，並監測日圓匯率是否逼近干預／套利平倉警戒區。
		- `- **波動與期貨**` : VIX 所處波動門檻（如 `20` 分界）及外資期貨淨空單近兩週增減與結算轉倉觀察。
		- `- **油金與加密貨幣**`（**有顯著異動時才寫**）：當 WTI／Brent 原油、現貨黃金或比特幣出現單日大漲大跌或測試關鍵關卡時，補充其對通膨預期、避險情緒或全球投機流動性的訊號；若走勢平淡無奇則省略此點。

## 區塊3 : 盤面深度分析

6. **`## 重大市場消息`** : 
   - 將利多與利空合併於同一份編號清單（`1.`～`5.` 則），**依對市場影響力由最重要的排在最上方**。
   - 格式：`1. **{精簡標題}（利多／利空）** : {事件核心數據、因果與實戰受惠／受害區辨}`。
7. **`## 市場量價結構`** : 
   - 固定條列 **5 點**（**不寫大盤與櫃買的 20MA／60MA 均線位階方向**）：
     - `- **市場廣度**` : 上市櫃上漲／下跌家數與漲停／跌停家數。
     - `- **量能與比重**` : 集中與櫃買成交值增減、量價配合性質，以及電子成交比重高低與資金分流狀況。
     - `- **成交重心**` : 全市場成交金額前五大個股，點出當日大資金真正搏殺的主戰場。
     - `- **千金股溫度**` : 千金股總檔數增減與高價指標股漲跌停表現，衡量市場對高本益比股的風險偏好。
     - `- **技術防線**` : 關鍵整數大關與前波高低點支撐／壓力測試狀況。
8. **`## 內外資籌碼`** : 
   - 固定條列 **5 點** : 
     - `- **三大法人**` : 外資、投信、自營商現貨買賣超金額、連買連賣天數與主要提款／加碼標的（含大型 ETF）。
     - `- **八大官股**` : 官股行庫逆勢護盤或逢高調節金額與主要鎖定個股。
     - `- **選擇權 P/C Ratio**` : 未平倉與成交量 Put/Call Ratio 水位及莊家支撐壓力判讀。
     - `- **融資與維持率**` : 上市融資餘額增減與整戶維持率區間（留意追繳風險或浮額清洗程度）。
     - `- **散戶多空比**` : 小台與微台散戶多空比數值與淨部位口數，判斷散戶是否過度抄底或追空。
9. **`## 資金流向`**（含子段落 `### 聰明錢潛伏區`）：
   - 先條列 **2～3 點** 當日強勢或抗跌的資金流入族群（格式 `- **{精簡族群名}** : {資金邏輯與法人買超數據}。（指標：{股票名 代號}、...）`）。
   - 接著固定列 **1 點** `- **資金撤出重災區**` : 點出當日跌幅最重、遭法人同步倒貨結帳的弱勢族群與代表股。
   - 子段落 `### 聰明錢潛伏區`：
     - 條列外資、投信在盤勢震盪中逆勢低接或土洋對作的潛伏族群與個股張數。
     - 固定檢查 `- **ETF 換股與處置提醒**` : 點出近期大型 ETF（如 `0050`、`0056`、`00878`、`00919` 等）成分股調整或除息造成的被動買賣超失真個股，以及當日或隔日新進入「處置交易（關禁閉）」的熱門指標股流動性風險（若當期無重大換股或指標處置股，可簡要註明無特殊失真）。
10. **`## 跨市場觀察`** : 
    - 第一點固定為 `- **台積電 ADR**` : 列出最新收盤價與漲跌幅，並以 `(TSM ADR × 美元兌台幣收盤匯率 ÷ 5)` 對比台積電台北現貨（`2330`）精算**溢價率變化**。
    - 其餘 **2～3 點動態跟隨當週美股核心領漲／領跌板塊**（例如客製化 ASIC `AVGO/MRVL`、光通訊 `COHR/LITE`、GPU `NVDA`、記憶體 `MU`、四大雲端 CSP、電動車／機器人 `TSLA` 或蘋果 `AAPL` 等），點出對台股對應供應鏈的連動啟示，切勿全年僵化只看固定產業。

## 區塊4 : 關鍵事件行事曆

11. **`## 未來 2 週行事曆`**：
    - 依日期由近到遠條列未來 14 天內影響台美股的重要事件，格式統一為 `- **MM/DD（週一～五）{精簡事件標題}** : {台灣時間與實戰觀察重點}`。
    - 涵蓋範圍：美國重磅總經數據（CPI、PPI、核心 PCE、非農就業、零售銷售）、重要央行決議（FOMC、台灣央行、日本央行 BOJ）、台指期月結算／美股四巫日／大型 ETF 換股生效日、美股科技巨頭財報、台股每月 10 日營收公告截止日及主要市場休市日。

<!-- ---------- 分隔線 ---------- -->

# 情報管道

- 鉅亨網（頭條／台股／美股／科技） : https://news.cnyes.com/news/cat/headline
- 工商時報 : https://www.ctee.com.tw/
- 經濟日報 : https://money.udn.com/money/index
- Yahoo 股市新聞 : https://tw.stock.yahoo.com/news/
- 臺灣證券交易所（三大法人） : https://www.twse.com.tw/zh/trading/fund/bfi82u.html
- 臺灣證券交易所（融資融券） : https://www.twse.com.tw/zh/trading/margin/mi_marg.html
- 臺灣證券交易所（處置股） : https://www.twse.com.tw/zh/announcement/notice/disposal.html
- 櫃買中心（上櫃盤後統計） : https://www.tpex.org.tw/
- 臺灣期貨交易所（選擇權 P/C Ratio） : https://www.taifex.com.tw/cht/3/pcRatio
- Bloomberg : https://www.bloomberg.com/
- Reuters : https://www.reuters.com/
- CNBC : https://www.cnbc.com/world/
- Investopedia : https://www.investopedia.com/

<!-- ---------- 分隔線 ---------- -->

# 數據

## 主要指數

「交易日（date）／指數（close）／漲跌點（change）／漲跌幅（changePct）」欄位。

- **台股加權指數 TWSE** : [TWSE.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Indices/TWSE.json)
- **台股櫃買指數 TPEx** : [TPEx.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Indices/TPEx.json)
- **費城半導體 SOX** : [SOX.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Indices/SOX.json)
- **那斯達克 Nasdaq** : [Nasdaq.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Indices/Nasdaq.json)
- **標普500 S&P500** : [SP500.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Indices/SP500.json)
- **道瓊指數 DowJones** : [DowJones.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Indices/DowJones.json)
- **日經指數 NIKKEI** : [NIKKEI.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Indices/NIKKEI.json)
- **南韓綜合指數 KOSPI** : [KOSPI.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Indices/KOSPI.json)
- **恒生指數 HSI** : [HSI.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Indices/HSI.json)
- **上證指數 SSE** : [SSE.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Indices/SSE.json)

## 市場情緒

「交易日（date）／指數（close）／漲跌點（change）／漲跌幅（changePct）」欄位。

- **美國 10 年期公債殖利率** : [US-10yr-bond.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Trends/US-10yr-bond.json)
- **美國 2 年期公債殖利率** : [US-2yr-bond.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Trends/US-2yr-bond.json)
- **美元指數 (DXY)** : [USD-Index.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Trends/USD-Index.json)
- **日圓匯率 (USD/JPY)** : [USD-JPY.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Trends/USD-JPY.json)
- **新台幣匯率 (USD/TWD)** : [USD-TWD.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Trends/USD-TWD.json)
- **美股 VIX 恐慌指數** : [VIX.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Trends/VIX.json)
- **台指期外資淨空單** : [Net-Short.json](file;file:///Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/data/Trends/Net-Short.json)

<!-- ---------- 分隔線 ---------- -->

# 嚴格審查與校正

完成初稿寫入後，請切換為「嚴格財經審查員」視角，重新閱讀 [[/Users/starchang/Documents/CloudFolder/GitHub/AI-Agent/ValueCafe_New/00_Storage/Intelligence.md]] 並逐項檢核。

1. **數據正確性** : `## 主要指數` 與 `## 市場情緒` 的 json 檔案內的數據是否正確（與 `# 情報管道` 吻合）。
2. **數據一致性** : 
`## 區塊2 : 數據表格` 表格內的每一個數字、正負號與漲跌幅的數據是否與 `## 主要指數` 及 `## 市場情緒` 最新數據完全吻合。
3. **溢價率** : 台積電 ADR 溢價率公式驗算是否正確？
4. **時序正確性** : 是否符合當下執行時間點（例如平日 17:00 未誤把前一晚已反應過的美股當成明日開盤預告、融資數據日期無誤、行事曆已剔除過期事件）？
5. **規範合規性** : 
	- 是否完全沒有出現任何個人持股庫存資訊？
	- 是否已移除所有大盤／櫃買 20MA、60MA 均線位階描述？
	- 所有推論與預測語句是否皆已改用「可能」、「高機率」、「有機會」、「恐」等非武斷用詞？
	- 條列標題是否精簡（2～8 字）、內文是否自然流暢無 AI 贅字？
6. **直接覆寫修正** : 若審查發現任何錯誤、遺漏或語氣不符，請自行查證後直接覆寫修正於 `Intelligence.md`，**嚴禁在檔案最下方附加任何審查紀錄或修正報告**。
