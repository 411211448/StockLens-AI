"""Return a narrow, presentation-safe snapshot of a successful report tool call.

Never parse assistant-generated output as evidence. Only use structured
intermediateSteps from the existing authenticated n8n execution.
If an observation is in an unfamiliar format, omit the optional card.
"""
from datetime import date
from decimal import Decimal, InvalidOperation
import json
import re

_LABELS = {"month": "本月", "previous": "上個月", "quarter": "近三個月"}
_MONEY = re.compile(r"-?[0-9]{1,30}(?:\.[0-9]{1,6})?")


def _objects(value, depth=0):
    if depth > 5:
        return
    if isinstance(value, str):
        if len(value) > 200000:
            return
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            return
    if isinstance(value, list):
        for item in value[:50]:
            yield from _objects(item, depth+1)
    elif isinstance(value, dict):
        if value.get("status") == "error" or value.get("error"):
            return
        if value.get("status") == "ok" and isinstance(value.get("data"), dict):
            yield value["data"]
            return
        for key in ("response", "output", "body", "json"):
            if key in value:
                yield from _objects(value[key], depth+1)


def _money(value, *, nonnegative=False):
    if not isinstance(value, str) or not _MONEY.fullmatch(value):
        raise ValueError("unexpected money schema")
    amount = Decimal(value)
    if not amount.is_finite() or (nonnegative and amount < 0):
        raise ValueError("unexpected money value")
    # Keep the original decimal string intact. Never round via binary float.
    return value


def _snapshot(data):
    period = data["period"]
    summary = data["summary"]
    key = period["key"]
    if key not in _LABELS:
        raise ValueError("unexpected period")
    start, end = period["start"], period["end"]
    lo, hi = date.fromisoformat(start), date.fromisoformat(end)
    if lo.isoformat() != start or hi.isoformat() != end or lo > hi or (hi-lo).days > 366:
        raise ValueError("unexpected dates")
    total, buys, sells = (summary[n] for n in ("total", "buy_count", "sell_count"))
    if any(type(n) is not int or not 0 <= n <= 1_000_000_000 for n in (total, buys, sells)):
        raise ValueError("unexpected count")
    if total != buys + sells:
        raise ValueError("inconsistent counts")
    state = summary["profit_state"]
    if state not in ("positive", "negative", "zero", "unavailable"):
        raise ValueError("unexpected profit state")
    if state == "unavailable":
        if summary["realized_profit"] is not None or summary["ending_cost"] is not None:
            raise ValueError("inconsistent unknown cost")
        profit, cost = None, None
    else:
        profit = _money(summary["realized_profit"])
        cost = _money(summary["ending_cost"], nonnegative=True)
        # The report state refers to the unrounded decimal. A value displayed
        # as zero after rounding may legitimately carry a positive/negative state.
        p = Decimal(profit)
        if (state == "positive" and p < 0) or (state == "negative" and p > 0) or (state == "zero" and p != 0):
            raise ValueError("inconsistent profit")
    return {
        "period": {"key": key, "label": _LABELS[key], "start": start, "end": end},
        "total": total, "buy_count": buys, "sell_count": sells,
        "realized_profit": profit, "ending_cost": cost, "profit_state": state,
    }


def extract_learning_snapshot(result, tool_calls):
    """Only one report call and one valid observation may produce a card."""
    try:
        if not isinstance(result, dict) or not isinstance(tool_calls, list):
            return None
        report_calls = [row for row in tool_calls if isinstance(row, dict) and row.get("tool") == "get_learning_report"]
        if len(report_calls) != 1 or report_calls[0].get("status") != "success":
            return None
        steps = result.get("intermediateSteps")
        if not isinstance(steps, list) or len(steps) > 100:
            return None
        reports = []
        for step in steps:
            if not isinstance(step, dict):
                continue
            action = step.get("action")
            if not isinstance(action, dict) or not isinstance(action.get("tool"), str):
                continue
            name = re.sub(r"[^a-zA-Z0-9_]+", "_", action["tool"]).strip("_").lower()
            if name == "get_learning_report":
                reports.append(step.get("observation"))
        if len(reports) != 1:
            return None
        data = list(_objects(reports[0]))
        if len(data) != 1:
            return None
        return _snapshot(data[0])
    except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError, RecursionError):
        return None
