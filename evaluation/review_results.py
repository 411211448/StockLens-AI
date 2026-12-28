"""Human scoring: no automatic numeric correctness from model claims."""
import argparse,json,statistics
from pathlib import Path

p=argparse.ArgumentParser()
p.add_argument("folder",type=Path)
a=p.parse_args()
f=a.folder/"results.json"
obj=json.loads(f.read_text(encoding="utf-8"))
for r in obj["rows"]:
    if r.get("accuracy_review") in ("pass","fail","unverified"): continue
    print("\n"+"="*60,"\n",r["id"],r["question"],"\n驗收條件：",r["criteria"],"\n回答：",r["answer"])
    print("市場題需先比對獨立同日資料；未驗證不能給通過。")
    if not r["http_ok"]: score="fail"
    else:
        while True:
            x=input("p=通過，f=失敗，u=未驗證，s=停止：").lower().strip()
            if x in ("p","f","u","s"):break
        if x=="s":break
        score={"p":"pass","f":"fail","u":"unverified"}[x]
    r["accuracy_review"]=score
    f.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
rows=obj["rows"]
def stats(rs):
    pass_n=sum(r.get("accuracy_review")=="pass" for r in rs)
    fail_n=sum(r.get("accuracy_review")=="fail" for r in rs)
    return {"attempted":len(rs),"verified_pass":pass_n,"verified_fail":fail_n,
            "unverified_or_pending":len(rs)-pass_n-fail_n,
            "verified_accuracy_pct":round(100*pass_n/(pass_n+fail_n),1) if pass_n+fail_n else None,
            "verified_coverage_pct":round(100*(pass_n+fail_n)/len(rs),1) if rs else None}
result={"mode":obj["summary"]["mode"],"execution":obj["summary"],
        "all":stats(rows),"follow_up":stats([r for r in rows if r["kind"]=="context" and r["turn"]==2]),
        "market":stats([r for r in rows if r["kind"]=="market"])}
(a.folder/"review-summary.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(result,ensure_ascii=False,indent=2))
