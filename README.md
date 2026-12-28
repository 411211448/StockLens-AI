# StockLens AI｜智慧投資研究助理

**結合大型語言模型與工具型智慧代理人的個人化臺股／ETF 投資研究系統**

StockLens AI 延伸自大學團隊畢業專題「股票投資學習日誌系統平台」，將自然語言研究介面、金融運算、行情查詢、投資紀錄與條件驗證整合為一個可追蹤、可驗證的研究流程。專案聚焦於 LLM 如何可靠地取得外部資料、接續上下文，以及在資料不足時適當拒答，而非預測股價或自動交易。

`Python 3.12.4` · `Flask` · `SQLite` · `n8n 2.50.9` · `Gemini` · `ECharts`

## 專案起源｜Project Origin

本作品延伸自本人參與開發之靜宜大學資訊工程學系
團體畢業專題「股票投資學習日誌系統平台」。

在原有的金融資訊整合與投資學習架構基礎上，
進一步導入 LLM Agent、n8n 工具調用、多輪對話、
金融資料驗證及量化研究實驗，作為個人延伸研究成果。

- [原始畢業專題 GitHub](https://github.com/411211448/Stock-Investment-Journal)
- [原始畢業專題介紹影片](https://youtu.be/r60zYjAJhT0)

## 系統成果展示｜System Demo

### 投資總覽
![投資總覽](docs/screenshots/dashboard.jpg)

### 股票與 ETF 探索
![股票探索](docs/screenshots/market.jpg)
![股票技術分析](docs/screenshots/market1.jpg)

### 投資決策日誌
![投資決策日誌](docs/screenshots/journal.jpg)

### AI 研究助理
![AI 研究助理](docs/screenshots/agent.jpg)

### 投資雷達
![投資雷達](docs/screenshots/radar.jpg)

### 投資學習報告
![投資學習報告](docs/screenshots/report.jpg)

### n8n AI Agent 工作流程架構
![Agent 工作流程](docs/screenshots/workflow.jpg)


## 研究問題與技術特色

- **工具調用與可核對運算**：由 n8n 編排 Gemini 與 Flask 工具 API，持股成本、未實現損益等數值由專用程式計算，模型負責理解問題與呈現結果。介面顯示工具執行狀態與端到端處理時間。
- **多輪上下文**：從同帳號、同對話的近期成功問答建立上下文，支援代號、數值、比較對象及條件的接續；新對話不繼承其他對話的資訊。
- **行情完整性**：查核歷史資料缺漏，經 TWSE 日成交資料比對及價格口徑確認後補齊；無法核對時回報異常，不以零或虛構價格填補未知值。
- **可追溯與權限設計**：保留來源、日期、工具紀錄，區分價格報酬與還原報酬；設有工具 API 驗證、會員隔離、CSRF 與短效帳號授權。

## 系統架構

```mermaid
flowchart LR
    U[使用者／Web UI] --> F[Flask 會員與研究 API]
    F <--> D[(SQLite 對話、交易、雷達)]
    F -->|本輪問題與近期問答| N[n8n AI Agent]
    N <--> G[Gemini LLM]
    N -->|結構化工具參數| T[Flask 工具 API]
    T --> P[金融計算與資料驗證]
    P --> Y[Yahoo Finance]
    P --> W[TWSE]
    T -->|經授權的個人摘要| D
    T -->|數值、來源、錯誤狀態| N
    N -->|回答與工具紀錄| F
    F --> U
```

## 系統功能

| 模組 | 主要內容 |
|---|---|
| 投資總覽 | 個人投資研究及持股摘要 |
| 股票與 ETF 探索 | 標的搜尋、收盤行情、基本面、歷史資料與技術指標 |
| 投資決策日誌 | 交易紀錄、決策理由與後續回顧 |
| AI 研究助理 | 多輪研究、專用金融計算、兩標的量化比較、工具紀錄 |
| 投資雷達 | 儲存條件與條件驗證，不等同自動交易或全天候監控 |
| 投資學習報告 | 根據個人交易資料產生摘要與學習回顧 |

## 實驗結果

下表為 2026-12-27 至 12-28 的本機研究紀錄；原始 V5 測試分批執行，中間有程式修改，並非 V6.1 的完整同版本評估。

| 評估項目 | 結果 | 意義與限制 |
|---|---:|---|
| 初版 HTTP 請求成功 | 30/30 | 服務可回應，不代表答案正確 |
| 初版必要工具確認 | 11/11 | 指定工具案例被辨識為成功，不保證所有參數或金融值 |
| 初版人工核對 | 26 通過／3 失敗／1 未驗證 | 已驗證 26/29＝89.7%，覆蓋 29/30＝96.7% |
| 有前文的七個追問 | 7/7 | 固定情境的任務完成率 |
| 無前文的新對話對照 | 0/7 | 合理澄清仍不算完成依賴前文的任務；小樣本 |
| 既有 pytest 回歸 | 52/52 | V6.1 安裝後；一項依賴套件棄用警告 |
| 歷史完整性離線驗收 | 12/12 | 模擬資料與網路；與 pytest 分開統計，不代表 64 個相異測例 |

### 案例：歷史交易日缺漏修正

同一 0050 與日期窗口（2026-09-24～2026-12-24），比對修正前後：

| 指標 | 修正前 | 修正後 |
|---|---:|---:|
| 交易日數 | 61 | 62 |
| MA5 | 89.34 | 89.98 |
| MA10 | 88.25 | 88.455 |
| MA20 | 91.4425 | 91.4575 |
| 資料來源 | Yahoo Finance | Yahoo Finance + TWSE |

修補 12/21 缺漏資料後重新計算均線；最近五日成交量若來源混合，不計算平均量。上述歷史範例不是即時行情，也不能推廣為所有標的的絕對正確性。

詳細方法、失敗分析、複測與限制：[研究實驗紀錄](docs/experiment.md)。

## 本機啟動

已運作的 Windows 開發環境：Python **3.12.4**、Node.js **24.12.0**、n8n **2.50.9**。本機既有環境執行 `pip check` 未發現相依套件衝突；尚未證明第三方乾淨安裝成功。套件依 [requirements.txt](requirements.txt)；另外用 [constraints-tested.txt](constraints-tested.txt) 固定已觀察到的 pandas、yfinance、exchange-calendars 版本，非完整傳遞依賴鎖檔。

1. 在已取得的專案根目錄開啟 PowerShell，使用已安裝的 Python 3.12 建立環境：

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt -c constraints-tested.txt
   .\.venv\Scripts\python.exe -m pip check
   ```

   若沒有 Windows Python Launcher，使用已確認為 Python 3.12 的 `python -m venv .venv`。

2. 僅首次設定：複製 `.env.example` 為 `.env`，在本機填入三個不同的隨機金鑰（可用 Python 的 `secrets.token_hex(32)` 產生），不可上傳真實 `.env`。既有使用者不要覆蓋原設定。完整說明請見 [n8n 與本機設定](docs/setup.md)。

3. 使用相容版本的本機 n8n 與有效 Gemini API 憑證，設定工作流程與兩種 Header Auth，工具 URL 對應 Flask。匯入 [去敏 n8n 工作流程](workflows/StockLens-AI-Agent-Web.json)，依 [工作流程目錄說明](workflows/README.md) 重新設定自己的憑證。2026-12-28 已在 n8n 2.50.9 的獨立未發布流程匯入並確認 14 個節點與畫布連線；尚未以新的憑證完整執行或於第三方乾淨環境驗證。

4. 在專案根目錄啟動 Flask：

   ```powershell
   .\.venv\Scripts\python.exe -c "from dotenv import load_dotenv; load_dotenv('.env', override=True); from app import create_app; create_app().run(host='127.0.0.1', port=5003)"
   ```

5. 瀏覽 `http://127.0.0.1:5003`，註冊空白測試帳號。AI 功能另需 n8n（本機 5678）與 Gemini 可用。

## 測試與研究重現

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe evaluation\verify_history.py --project .
.\.venv\Scripts\python.exe evaluation\run_eval.py --limit 4
```

最後一行預設乾跑，不連網、不消耗模型額度。完整 AI 評估需先設定本機服務，使用獨立測試帳號，經 `--run` 與互動確認才執行。詳見 [評估操作](evaluation/README.md)。

## 開發範圍與限制

- 本專案是本機開發與研究展示，不提供公開部署服務；Flask 開發伺服器不應直接公開對外。
- 日成交資料可能受休市、停牌、延遲、資料商差異及企業行動影響；缺值不等於零。圖片、回答、行情日期及來源應核對。
- ETF 比較的共同交易日重疊率不等同官方交易日完整率；價格報酬不含股息，還原報酬依資料商調整價。股息未知應保留未知。
- 工具成功不代表答案已獨立驗證。LLM 可能有解讀錯誤、服務限制與延遲。上下文只使用近期有限的成功問答，不是永久精確記憶。
- 不進行自動下單，也不承諾投資績效。資料僅供研究與學習。
- Gemini、n8n 與函式庫是第三方技術，不是自行訓練模型。原團隊成果與個人延伸設計、整合、除錯及 AI 輔助開發需清楚區分。

## 延伸閱讀

- [研究實驗與錯誤分析](docs/experiment.md)
- [開發貢獻與研究範圍](docs/contribution.md)
- [本機設定](docs/setup.md)
- [展示影片腳本](docs/demo-script.md)

正式操作影片及去敏截圖尚未附上。第三方套件與資產授權依各原始授權文件；保留 ECharts 的 LICENSE／NOTICE。


