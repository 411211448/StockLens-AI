# 評估操作與資料保護

本目錄的 `cases.json`、`run_eval.py`、`review_results.py` 取自實際本機 Research Kit 的安全檔案清單；`verify_history.py` 取自已使用的 V6.1 離線驗收程式。研究結果與評分方法見 [研究紀錄](../docs/experiment.md)。

在專案根目錄且已安裝依賴後：

```powershell
.\.venv\Scripts\python.exe evaluation\verify_history.py --project .
.\.venv\Scripts\python.exe evaluation\run_eval.py --help
.\.venv\Scripts\python.exe evaluation\run_eval.py --limit 4
```

先 dry-run，只列測題。若需要實際執行，請啟動 Flask 與 n8n，僅使用自己建立且沒有私人投資記錄的測試帳號：

```powershell
.\.venv\Scripts\python.exe evaluation\run_eval.py --run --limit 4
.\.venv\Scripts\python.exe evaluation\run_eval.py --run --mode context-baseline
```

`--run` 和互動確認才會發出請求；會寫入研究對話、使用 Gemini API 額度。若最新 runner 支援 `--offset`，分段時確認不要切開上下文組。完整 30 題需要依 `--help` 設定，避免不必要的重複執行。

執行後以畫面列出的私人結果目錄作為 `review_results.py` 的參數，逐題按 criteria 評分。市場數值未經獨立同日／同口徑原始資料核對時，標示未驗證，不因工具成功給通過。每次結果保留，不覆寫初版失敗案例。只公開無私人資訊的摘要，原始 JSON 不加入 Git。
