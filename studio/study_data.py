"""Build the public experiment subset from scored rows. No PDF text or private logs."""
from pathlib import Path
import csv,json
root=Path(__file__).resolve().parent.parent
read=lambda name:list(csv.DictReader((root/f"docs/reuse-{name}.csv").open(encoding="utf8")))
sources=json.loads((root/"guard/reuse_sources.json").read_text("utf8"))
rows=read("results")
arms=["direct","open","desk"]
examples=[]
for key,field in [("ORI",1),("OMR2",5),("ORI",4)]:
    selected=[r for r in rows if r["product"]==key and r["field"]==str(field) and r["batch"]=="1"]
    assert [r["arm"] for r in selected]==arms
    r=selected[0]
    src=sources[key]
    examples.append(dict(claim=r["claim"],gold=r["gold"],number=r["target"],
        link=src["url"]+"#page="+str(src.get("offset",0)+1),
        results=[dict(label=x["label"],value=x["number"]) for x in selected]))
stats=[]
for key in ["ALL","NEW","OLD"]:
    group=[]
    for arm in arms:
        result=[]
        batch=[b for b in read("batches") if b["arm"]==arm and (key=="ALL" or (b["product"] in ("MW2","ORI"))==(key=="OLD"))]
        for stop in range(1,11):
            items=[b for b in batch if int(b["batch"])<=stop]
            count=lambda field:sum(int(b[field]) for b in items)
            result.append(dict(n=count("n"),ok=count("correct"),bad=count("false_pass"),review=count("review"),
                seconds=round(sum(float(b["ms"])+float(b["setup_ms"]) for b in items)/1000,3)))
        group.append(result)
    stats.append(group)
data=json.dumps(dict(examples=examples,stats=stats),ensure_ascii=False,indent=2)+"\n"
(root/"studio/study.json").write_text(data,encoding="utf8",newline="\n")
