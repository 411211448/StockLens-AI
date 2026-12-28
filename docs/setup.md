# Windows 本機環境與 n8n 設定

實際開發環境（2026-12-28）：Python 3.12.4、Node.js 24.12.0、n8n 2.50.9；Flask 開發服務 127.0.0.1:5003，n8n 127.0.0.1:5678。僅限本機研究展示，未建立公開部署。完整工作流程需要具備 Gemini API 憑證及可取得外部市場資料的網路環境。

## 首次設定

請先依根目錄 README 安裝 Python 套件。若已經有可使用的 `.env`，保留原檔，不要重建。首次設定可用下列 PowerShell 指令在本機產生三個不同隨機值，**不顯示金鑰**；若檔案已經存在則停止：

```powershell
.\.venv\Scripts\python.exe -c "import secrets; from pathlib import Path; p=Path('.env'); f=p.open('x',encoding='utf-8'); f.write(''.join(k+'='+secrets.token_hex(32)+'\n' for k in ('SECRET_KEY','TOOL_API_KEY','AGENT_WEBHOOK_KEY'))+'AGENT_WEBHOOK_URL=http://127.0.0.1:5678/webhook/stocklens-agent\n'); f.close(); print('Local .env created')"
```

- `SECRET_KEY`：Flask 會話與短效帳號授權。替換原設定可能讓舊會話失效；不會依此命令刪除資料庫。
- `AGENT_WEBHOOK_KEY`：n8n Webhook 使用的 Header Auth，名稱 `X-Agent-Key`。
- `TOOL_API_KEY`：n8n 呼叫 Flask 工具時的 Header Auth，名稱 `X-Tool-Key`。

匯入 [去敏工作流程](../workflows/StockLens-AI-Agent-Web.json)，依 [節點憑證配置](../workflows/README.md) 設定自己的 Gemini 憑證與兩組 Header Auth。Web 端呼叫 production 路徑 `/webhook/stocklens-agent`，不是測試用 `/webhook-test/`。工具 URL 為本機 `http://127.0.0.1:5003/api/tools/...`。保留匯入的工具參數、提示詞、動態帳號授權表達式及模型設定。若模型已不可用，記錄替換版本。不同 n8n 安裝模式（例如容器）可能需要調整主機位址，不要直接暴露本機端口。

## 獨立啟動

終端 A：若尚未安裝 n8n，可參考 [n8n 官方 npm 安裝教學](https://docs.n8n.io/hosting/installation/npm/)，使用與本機測試相同的版本：

```powershell
npm install -g n8n@2.50.9
n8n
```

已運作的既有環境不必重新安裝。在 `http://localhost:5678` 的本機編輯器匯入、配置憑證，確認沒有其他已發布流程使用相同 webhook 路徑，再發布預期使用的流程。不要發布去敏檢查副本。

終端 B（專案根目錄）：

```powershell
.\.venv\Scripts\python.exe -c "from dotenv import load_dotenv; load_dotenv('.env', override=True); from app import create_app; create_app().run(host='127.0.0.1', port=5003)"
```

終端 C 可用於測試及 Git，不要停止前兩個服務。

瀏覽器開啟 `http://127.0.0.1:5003`。先註冊獨立測試帳號；健康檢查 `/api/health` 不代表 Agent 或所有工具可用。進入 AI 研究助理後，先使用人工試算「100 股，平均成本 50 元，指定價格 60 元」，預期成本 5,000、市值 6,000、損益 +1,000、報酬率 +20%，展開工具紀錄核對工具成功。若失敗，分別確認 Flask、n8n、憑證對應和 Gemini API 狀態。不要截圖或分享憑證值、帳號 token、私人投資紀錄或 n8n 執行 payload。
