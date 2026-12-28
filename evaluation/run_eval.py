"""Run against the user's own localhost StockLens. Default is dry run; no API call."""
import argparse
from datetime import datetime
from getpass import getpass
from html.parser import HTMLParser
import json
from pathlib import Path
import statistics
import time
from uuid import uuid4

ROOT=Path(__file__).resolve().parent
BASE="http://127.0.0.1:5003"

class CSRF(HTMLParser):
    def __init__(self):
        super().__init__(); self.value=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="input" and a.get("name")=="csrf_token": self.value=a.get("value")
        if tag=="form" and a.get("id")=="chatForm": self.value=a.get("data-csrf-token")

def token(html):
    parser=CSRF(); parser.feed(html)
    if not parser.value: raise RuntimeError("找不到 CSRF 欄位，請確認 Flask 版本與登入頁。")
    return parser.value

def assess_tools(case,data):
    if not data.get("tool_trace_available"):
        return "unavailable"
    required=case["required_tools"]
    if not required: return "not_applicable"
    success={x.get("tool") for x in data.get("tool_calls",[]) if isinstance(x,dict) and x.get("status")=="success"}
    return "pass" if all(set(item.split("|"))&success for item in required) else "not_confirmed"

def select_cases(cases,mode,limit):
    if mode=="context-baseline":
        cases=[c for c in cases if c["kind"]=="context" and c["turn"]==2]
    return cases[:limit] if limit else cases

def report(items,mode,complete):
    times=[r["elapsed_ms"] for r in items if r["http_ok"]]
    required=[r for r in items if r["tool_check"]!="not_applicable" and r["required_tools"]]
    return {"mode":mode,"complete":complete,"attempted":len(items),
            "http_ok":sum(r["http_ok"] for r in items),
            "tool_required_cases":len(required),
            "tool_confirmed_cases":sum(r["tool_check"]=="pass" for r in required),
            "successful_http_latency_median_ms":round(statistics.median(times),1) if times else None,
            "answer_accuracy":"pending_manual_review"}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--mode",choices=["v5","context-baseline"],default="v5")
    p.add_argument("--run",action="store_true",help="actually calls local Flask/Gemini; creates chat records")
    p.add_argument("--limit", type=int)
    p.add_argument("--offset", type=int, default=0)
    p.add_argument(
        "--output",
        type=Path,
        default=Path.home() / "Desktop" / "StockLens-eval-private"
    )
    args = p.parse_args()

    if args.limit is not None and args.limit < 1:
        p.error("--limit must be positive")

    if args.offset < 0:
        p.error("--offset must be non-negative")

    all_cases = select_cases(
        json.loads(
            (ROOT / "cases.json").read_text(encoding="utf-8")
        ),
        args.mode,
        None
    )

    start = args.offset

    if start >= len(all_cases):
        p.error("--offset exceeds available cases")

    end = (
        len(all_cases)
        if args.limit is None
        else min(start + args.limit, len(all_cases))
    )

    if start > 0:
        if all_cases[start]["group"] == all_cases[start - 1]["group"]:
            p.error("--offset splits a conversation group")

    if end < len(all_cases):
        if all_cases[end]["group"] == all_cases[end - 1]["group"]:
            p.error("--limit splits a conversation group")

    cases = all_cases[start:end]
    print(f"Mode: {args.mode}; {len(cases)} turns (each may invoke Gemini multiple times).")
    if not args.run:
        for c in cases: print(c["id"],c["question"])
        print("DRY RUN: no network, no API usage, no database writes.")
        return
    print("僅限你建立的空白測試帳號；不要用私人交易帳號。會新增研究對話；會使用 Gemini API 額度。輸出僅存本機。")
    if input("輸入 RUN 確定執行：").strip()!="RUN": return
    import requests
    with requests.Session() as s:
        s.trust_env=False  # local only, do not use an HTTP proxy
        email=input("測試帳號 Email：").strip()
        password=getpass("測試帳號密碼（不顯示、不保存）：")
        login=s.get(BASE+"/login",timeout=10,allow_redirects=False)
        login.raise_for_status()
        auth=s.post(BASE+"/login",data={"email":email,"password":password,"csrf_token":token(login.text)},timeout=10,allow_redirects=False)
        del password
        if auth.status_code!=302: raise RuntimeError("登入失敗，請確認是測試帳號。")
        page=s.get(BASE+"/agent",timeout=10,allow_redirects=False)
        if page.status_code!=200: raise RuntimeError("找不到登入後的 AI 研究頁。")
        csrf=token(page.text)
        headers={"X-CSRF-Token":csrf}
        dest=args.output.expanduser().resolve()/f'{datetime.now():%Y%m%d-%H%M%S}-{args.mode}-{uuid4().hex[:6]}'
        dest.mkdir(parents=True)
        items=[]; ids={}; aborted=False; consecutive_failures=0
        def save(complete=False):
            payload={"summary":report(items,args.mode,complete),"rows":items}
            (dest/"results.json").write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")
            # No raw response text in this first-pass summary.
            (dest/"summary.json").write_text(json.dumps(payload["summary"],ensure_ascii=False,indent=2),encoding="utf-8")
        try:
            for c in cases:
                if args.mode=="context-baseline": cid=str(uuid4())
                else:
                    cid=ids.setdefault(c["group"],str(uuid4()))
                start=time.perf_counter()
                data={}; code=None
                try:
                    r=s.post(BASE+"/api/agent/chat",json={"message":c["question"],"session_id":cid},
                             headers=headers,timeout=(5,110),allow_redirects=False)
                    code=r.status_code
                    if r.headers.get("Content-Type","").startswith("application/json"):
                        obj=r.json()
                        if isinstance(obj,dict): data=obj
                except (requests.RequestException,ValueError):
                    pass
                ok=code==200 and data.get("status")=="ok" and isinstance(data.get("output"),str) and bool(data["output"].strip())
                elapsed=round((time.perf_counter()-start)*1000)
                trace=[{"tool":x.get("tool"),"status":x.get("status")} for x in data.get("tool_calls",[]) if isinstance(x,dict)]
                # Save only public test prompt, answer, and tool name/status; never request/response headers, cookies, session ID or account token.
                row={**c,"http_status":code,"http_ok":ok,"elapsed_ms":elapsed,
                     "tool_trace_available":bool(data.get("tool_trace_available")),
                     "tool_calls":trace,
                     "tool_check":assess_tools(c,data) if ok else "unavailable",
                     "answer":data.get("output","") if ok else "",
                     "accuracy_review":"pending"}
                items.append(row);save()
                print(c["id"],"HTTP",code,"tool",row["tool_check"],"ms",elapsed,flush=True)
                consecutive_failures=0 if ok else consecutive_failures+1
                if code in (401,403,429,503) or consecutive_failures>=2:
                    print("停止：登入、額度、服務異常或連續失敗；不自動重試。"); aborted=True; break
                time.sleep(1.5)
        except KeyboardInterrupt:
            aborted=True; print("已停止，保留已完成案例。")
        finally:
            save(not aborted and len(items)==len(cases))
            print("結果資料夾（本機）：",dest)
            print("回答正確率待人工依 criteria 核對，不等同 HTTP 或工具成功率。")

if __name__=="__main__": main()
