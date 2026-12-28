# n8n 工作流程與憑證設定

[StockLens-AI-Agent-Web.json](StockLens-AI-Agent-Web.json) 是實際開發 workflow 的去敏副本。2026-12-28 使用 n8n 2.50.9 匯入另一個未發布流程，畫面確認 14 個原始節點和連線，原本正式工作流程仍保持 Published。此驗證是結構匯入測試；未重新配置副本中的憑證或執行其任務，亦未在第三方乾淨環境完整重現。

## 14 個節點的設定

建立自己的三種憑證。勿共用或公開真實金鑰：

| 節點 | 驗證方式 | 設定值來源 |
|---|---|---|
| Webhook | Header Auth，Name = `X-Agent-Key` | 本機 `.env` 的 `AGENT_WEBHOOK_KEY` |
| Google Gemini Chat Model | Google Gemini API credential | 使用者自行取得的 Gemini API key |
| 下列 10 個 HTTP Request Tool | Header Auth，Name = `X-Tool-Key` | 本機 `.env` 的 `TOOL_API_KEY` |
| AI Agent、Calculator | 保留匯入設定 | 不需上述外部憑證 |

10 個 HTTP Request Tool 節點：

| 節點 | Flask API |
|---|---|
| `HTTP Request1` | `/api/tools/calculate-position` |
| `get_stock_quote` | `/api/tools/stock-quote` |
| `get_fundamentals` | `/api/tools/fundamentals` |
| `get_technical_analysis` | `/api/tools/technical-analysis` |
| `get_portfolio_summary` | `/api/tools/portfolio-summary` |
| `get_stock_comparison` | `/api/tools/stock-comparison` |
| `search_stocks` | `/api/tools/stock-search` |
| `get_learning_report` | `/api/tools/learning-report` |
| `get_radar_summary` | `/api/tools/radar-summary` |
| `verify_investment_condition` | `/api/tools/decision-check` |

後端使用 `http://127.0.0.1:5003`。若可設定 HTTP credential 的允許網域，將該工具憑證限於本機 `127.0.0.1`。個人摘要工具使用 Flask 提供的短效 `X-Account-Token`，保留 JSON 中的動態表達式，不硬編碼權杖。Webhook 的 Path 保留 `stocklens-agent`，POST，最後節點完成時回應；檢查 AI Agent 回應及中間工具紀錄設定。若有其他已發布的同路徑流程，勿同時啟用另一份。

## 匯入與驗收

1. 在本機 n8n 建立空白流程，從 Workflow 選單選擇 Import from File / Import JSON。載入本 JSON，不要覆蓋既有正式流程。
2. 確認 14 個節點；缺少憑證的提示是去敏副本的預期狀態。為 Webhook、Gemini 與 10 個 HTTP 工具逐一選擇各自的憑證。
3. 檢查工具 URL、參數、提示詞、模型及回應型態。保持 Flask 和 n8n 在本機運作。設定完成且不與原有 webhook 衝突時，發布預期使用的流程。
4. 使用空白測試帳號，測試人工持股 100 股、成本每股 50 元、現價 60 元（成本 5,000、市值 6,000、損益 +1,000、報酬率 +20%），確認工具紀錄；再驗收多輪追問及市場資料來源。

匯入的 JSON 已去掉 credential refs、pinned data、實例與執行資料；保留必要參數和節點結構。去敏篩檢不是全面安全證明。勿提交真實憑證、帳號權杖、私人資料庫或執行紀錄。原始匯出及驗證紀錄只保留在本機。

詳細啟動方式：[本機設定](../docs/setup.md)。
