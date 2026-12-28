"""Aggregate-only read tools for the authenticated StockLens research agent.

No raw journal notes, account identifiers, tokens, passwords or write operations.
No market refresh in either function: these are fast local SQLite reads.
"""
from app.journal_db import get_db
from app.services.learning_report import get_learning_report

PERIODS = {"month", "previous", "quarter"}
SAFE_STRATEGIES = {"定期投入", "長期持有", "股息投資", "成長型投資", "波段交易", "資產配置", "未填策略"}


def learning_summary(account_id, period):
    if not isinstance(period, str) or period not in PERIODS:
        raise ValueError("不支援的報告期間；可使用 month、previous、quarter")
    report = get_learning_report(account_id, period)
    strategies = []
    other = 0
    for row in report["strategies"]:
        if row["label"] in SAFE_STRATEGIES:
            strategies.append({"label": row["label"], "count": row["count"]})
        else:
            other += row["count"]
    if other:
        strategies.append({"label": "其他自訂策略", "count": other})
    # Deliberately omit raw trades, reasons, notes, individual holdings and
    # free-text strategy names. User-authenticated account aggregates only.
    return {
        "period": report["period"],
        "summary": report["summary"],
        "strategies": strategies,
        "completeness": report["completeness"],
        "observations": report["observations"],
        "method": report["method"],
    }


def radar_summary(account_id):
    rows = get_db().execute("""
        SELECT stock_code, stock_name, metric, operator, threshold, period,
               last_result, last_actual_value, last_data_date, last_source,
               last_checked_at
        FROM radar_rules
        WHERE account_id = ?
        ORDER BY id DESC
    """, (account_id,)).fetchall()
    rules = []
    for row in rows:
        data = dict(row)
        # The existing refresh routine may retain an older value after a
        # failed update. Do not pass it as though it were a valid new result.
        if data["last_result"] not in ("met", "not_met"):
            data["last_actual_value"] = None
        rules.append(data)
    return {
        "count": len(rules),
        "rules": rules,
        "source": "個人投資雷達已儲存的追蹤結果",
        "note": "此工具不重新查詢市場；每筆以 last_data_date 與 last_checked_at 為準。pending、error、unavailable 不得判定為達標或未達標。僅供條件驗證，不是交易建議。",
    }
