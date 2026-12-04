import json,sys,collections
import numpy as np
R=json.load(open(sys.argv[1]))
key=sys.argv[2].split(",") if len(sys.argv)>2 else ["dist"]
g=collections.defaultdict(list)
for r in R: g[(r["variant"],)+tuple(r[k] for k in key)].append(r)
vs=sorted({r["variant"] for r in R}, key=lambda v:[r["variant"] for r in R].index(v))
ks=sorted({tuple(r[k] for k in key) for r in R})
print("%-22s"%",".join(key)+"".join("%22s"%v for v in vs))
for k in ks:
    row="%-22s"%str(k)
    for v in vs:
        L=g[(v,)+k]
        if not L: row+="%22s"%"-";continue
        det=np.mean([x["detected"] for x in L]); avg=np.mean([x["avg"] for x in L])
        sw=np.mean([x["n_switch"]>0 for x in L]); ok=np.mean([x["sel_end"]==x["ideal"] for x in L])
        row+="%22s"%("%3.0f%% p%.2f sw%3.0f%% ok%3.0f%%"%(100*det,avg,100*sw,100*ok))
    print(row)
tot="%-22s"%"ALL"
for v in vs:
    L=[r for r in R if r["variant"]==v]
    tot+="%22s"%("%3.0f%% p%.2f n=%d"%(100*np.mean([x["detected"] for x in L]),np.mean([x["avg"] for x in L]),len(L)))
print(tot)
