"""Score signal records without reading issue text or labels at prediction time. Python >=3.10."""
import csv
import json
from collections import Counter
from pathlib import Path

from diagnose import basic,diagnose,ACTIONS

HERE=Path(__file__).resolve().parent

def read(name):
    return json.loads((HERE/name).read_text())

def save(name,content):
    (HERE/name).write_text(json.dumps(content,indent=2,ensure_ascii=False)+"\n")

def cheap(x):
    """Post-hoc cost sensitivity. Two exact comparisons, same instrumentation as the full system."""
    if x.get("configured_route") != x.get("sent_route") and "configured_route" in x and "sent_route" in x:
        return "route"
    if x.get("provider_metadata") != x.get("imported_metadata") and "provider_metadata" in x and "imported_metadata" in x:
        return "catalog"
    return basic(x)

def predict(signals):
    return {s["key"]:{name:func(s["observed"]) for name,func in
            [("basic",basic),("richer",diagnose),("cheap",cheap)]} for s in signals}

def evaluate():
    inputs=read("signals.json")
    predictions=predict(inputs)
    refs={r["key"]:r for r in read("reference.json")}
    assert len(inputs)==len(predictions)==len(refs)==50
    assert len({g["issue"].lower() for g in refs.values()})==50
    assert set(refs)==set(predictions)
    assert set(Counter(k[0] for k in refs).values())=={10}
    results=[]
    for record in inputs:
        k=record["key"]
        g=refs[k]
        pred=predictions[k]
        assert set(g["accepted"])<=set(ACTIONS)
        assert (not g["accepted"])==(g["grade"]=="uncertain")
        match={n:code in g["accepted"] for n,code in pred.items()}
        result=("Unresolved" if g["grade"]=="uncertain" else
                "Both" if match["basic"] and match["richer"] else
                "Basic only" if match["basic"] else "Richer only" if match["richer"] else "Neither")
        eligible=record["provenance"] in ("wire","paired","message","limited")
        results.append({**record,**g,**pred,"match":match,"result":result,
            "observed_gain":result=="Richer only" and eligible and g["grade"]=="follow-up"})
    return results

def summarize(rows):
    strict=[r for r in rows if r["grade"]=="follow-up"]
    def stats(group):
        return {"cases":len(group),**{k:sum(r["match"][k] for r in group) for k in ("basic","cheap","richer")},
                "outcomes":dict(Counter(r["result"] for r in group))}
    return {
        "issues":len(rows),"repositories":len({r["issue"].split("/issues/")[0] for r in rows}),
        "comments_read":sum(r["comments_seen"] for r in rows),
        "follow_up":stats(strict),
        "opening_evidence_only":stats([r for r in rows if r["grade"]=="direct"]),
        "unresolved":stats([r for r in rows if r["grade"]=="uncertain"]),
        "all":stats(rows),
        "by_search":{"BYOK OpenAI-compatible Azure custom-provider API-key".split()[i-1]:
                     stats([r for r in strict if r["key"].startswith(str(i))]) for i in range(1,6)},
        "incremental_follow_up":[r["key"] for r in strict if r["result"]=="Richer only"],
        "incremental_observed":[r["key"] for r in rows if r["observed_gain"]],
        "observed_still_incremental_over_cheap":[r["key"] for r in rows if r["observed_gain"] and not r["match"]["cheap"]],
        "observed_basic_abstained":[r["key"] for r in rows if r["observed_gain"] and r["basic"]=="unknown"],
        "changed_advice":sum(r["basic"]!=r["richer"] for r in rows),
    }

def export(rows):
    data=[]
    for row in rows:
        r={k:row[k] for k in ["key","issue","opened","closed","reason_closed","symptom","provenance","grade","result","observed_gain"]}
        r["observed"]=json.dumps(row["observed"],ensure_ascii=False)
        for name in ("basic","richer","cheap"):
            r[name]=row[name]
            r[name+"_action"]=ACTIONS[row[name]]
        r["accepted"]=" or ".join(row["accepted"])
        r["review"]=row["reason"]
        r["evidence"]=row["ref"]
        data.append(r)
    with (HERE/"cases.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        w=csv.DictWriter(stream,fieldnames=data[0].keys())
        w.writeheader()
        w.writerows(data)

if __name__=="__main__":
    rows=evaluate()
    summary=summarize(rows)
    export(rows)
    save("summary.json",summary)
    print(json.dumps(summary,indent=2))

