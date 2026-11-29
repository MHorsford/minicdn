"""Figuras do ensaio WAN. Execute offline com Matplotlib."""
from pathlib import Path
import csv
import json
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

source, dest = map(Path, sys.argv[1:])
dest.mkdir()
table = list(csv.DictReader((source/"requests.csv").open()))
summary = json.loads((source/"summary.json").read_text())
conditions = ("A","B-legacy","B","C","D")
labels = ("Origin direto","Edge anterior\nsem cache","Edge atual\nsem cache","Edge atual\nMISS","Edge atual\nHIT")
colors = ("#4a5060","#ac6e43","#2d7995","#a83b55","#288564")
plt.rcParams.update({"font.family":"DejaVu Sans", "font.size":10,"axes.spines.top":False,
                     "axes.spines.right":False,"pdf.fonttype":42,"svg.fonttype":"none"})
fig, axes=plt.subplots(1,2,figsize=(11,4.2),layout="constrained")
for ax,field,title in zip(axes,("first_byte_ms","total_ms"),("Primeiro byte do corpo","Resposta completa")):
    samples=[]
    for i,(name,color) in enumerate(zip(conditions,colors)):
        group=[r for r in table if r["transport_lane"]==name and r["status"]=="200" and r[field]]
        vals=[float(r[field]) for r in group]
        samples.append(len(vals))
        if not group:
            continue
        for j,value in enumerate(vals):
            ax.scatter(i+(j-(len(vals)-1)/2)*.065,value,color=color,alpha=.8,zorder=3)
        center=sorted(vals)
        middle=(center[(len(vals)-1)//2]+center[len(vals)//2])/2
        ax.plot([i-.20,i+.20],[middle,middle],color="#161616",lw=2)
    ax.set_title(title,loc="left",fontweight="bold")
    ax.set_ylabel("Tempo (ms)")
    ax.set_xticks(range(len(labels)),[f"{label}\n(n={n})" for label,n in zip(labels,samples)])
    ax.grid(axis="y",color="#e4e8ec")
    ax.set_ylim(bottom=0)
fig.suptitle("Mini-CDN · Origin WAN e Edges locais · pontos por segmento")
for fmt in ("png","pdf","svg"):
    path=dest/("wan-tempos."+fmt)
    fig.savefig(path,bbox_inches="tight",dpi=180)
    if fmt=="svg":
        path.write_text("\n".join(line.rstrip() for line in path.read_text(encoding="utf-8").splitlines())+"\n",
                        encoding="utf-8",newline="\n")
plt.close(fig)

pairs=[row for row in summary["pair_details"] if row["condition"] in ("B-legacy","B","C")]
if pairs:
    fig,ax=plt.subplots(figsize=(8.9,4.2),layout="constrained")
    ticks=[]
    for i,row in enumerate(pairs):
        ticks.append(f'{row["block"]} · {row["condition"]}')
        for field,label,color,offset in (("first_upstream_connect_s","Primeiro GET","#4e7293",-.16),
                                         ("second_upstream_connect_s","Segundo GET","#d3783c",.16)):
            value=row.get(field)
            if value is None or value=="-":
                continue
            ms=float(value)*1000
            ax.scatter(i+offset,ms,color=color,label=label if i==0 else None,s=34)
            if ms:
                ax.vlines(i+offset,0,ms,color=color,lw=2,alpha=.8)
    ax.set_title("Conexão upstream no log do Nginx",loc="left",fontweight="bold")
    ax.set_ylabel("Tempo até conectar (ms)")
    ax.set_xticks(range(len(ticks)),ticks,rotation=30,ha="right")
    ax.legend()
    ax.grid(axis="y",color="#e4e8ec")
    for fmt in ("png","pdf","svg"):
        path=dest/("wan-conexoes."+fmt)
        fig.savefig(path,bbox_inches="tight",dpi=180)
        if fmt=="svg":
            path.write_text("\n".join(line.rstrip() for line in path.read_text(encoding="utf-8").splitlines())+"\n",
                            encoding="utf-8",newline="\n")
    plt.close(fig)
