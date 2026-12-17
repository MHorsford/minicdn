"""Figuras vetoriais e raster offline a partir das planilhas calculadas."""
from collections import defaultdict
import csv
from pathlib import Path
import statistics
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

COLORS = dict(A="#434950", B="#287a99", C="#c1762a", D="#1a865d", ABR="#7a56a3")
EDGES = ("#337da1", "#d17932")
NODES = ("Origin", "Edge sem cache", "Frio", "Aquecido")
POLICY_LABEL = dict(random="Random", **{"round-robin":"Round Robin","least-latency":"Least Latency",
                    "least-load":"Least Load","adaptive":"Adaptive"})
plt.rcParams.update({"font.size":10, "axes.spines.top": False, "axes.spines.right":False,
                     "axes.labelcolor":"#222222", "font.family":"DejaVu Sans", "svg.fonttype":"none", "pdf.fonttype":42})


def read(directory, name):
    path=directory/(name+".csv")
    with path.open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))


def vals(rows,field, scale=1):
    return [float(row[field])/scale for row in rows if row.get(field)]


def save(fig,dest,name):
    for fmt in ("svg","pdf","png"):
        path=dest/(name+"."+fmt)
        fig.savefig(path,bbox_inches="tight",dpi=180)
        if fmt=="svg":
            lines=path.read_text(encoding="utf-8").splitlines()
            path.write_text("\n".join(line.rstrip() for line in lines)+"\n",encoding="utf-8",newline="\n")
    plt.close(fig)


def setup(axis,title,label):
    axis.set_title(title,loc="left",fontweight="bold")
    axis.set_ylabel(label)
    axis.grid(axis="y",color="#e0e5e8",linewidth=.7)
    axis.set_axisbelow(True)


def points(axis, datasets, field, scale=1, labels=NODES):
    for i,(color,rows) in enumerate(datasets):
        ys=vals(rows,field,scale)
        for j,v in enumerate(ys):
            axis.scatter(i+(j-(len(ys)-1)/2)*.055,v,color=color,s=27,alpha=.83,zorder=3)
        if ys:
            center=statistics.median(ys)
            axis.plot([i-.18,i+.18],[center,center],color="#171717",lw=2,zorder=4)
    axis.set_xticks(range(len(labels)), [f"{label}\n(n={len(vals(datasets[i][1],field,scale))})"
                                        for i,label in enumerate(labels)])


def matrices(directory,dest):
    table=read(directory,"runs")
    groups=read(directory,"grouped")
    requests=read(directory,"requests")
    marks=[(COLORS[letter],[r for r in table if r["condition"]==letter and r["clients"]=="10" and r["state"]=="completed"])
           for letter in "ABCD"]
    if not any(rows for _,rows in marks):
        return
    fig,axes=plt.subplots(2,2,figsize=(11,6.8),layout="constrained")
    for ax,field,title,unit,scale in [
        (axes[0,0],"total_ms_median","Tempo total por execução","Mediana (ms)",1),
        (axes[0,1],"total_ms_p95","Cauda por execução","p95 (ms)",1),
        (axes[1,0],"first_body_ms_median","Primeiro byte do corpo","Mediana (ms)",1),
        (axes[1,1],"body_bps_median","Vazão útil por objeto","Mediana (Mb/s)",1e6)]:
        setup(ax,title,unit)
        points(ax,marks,field,scale)
    fig.suptitle("Entrega HTTP com 10 clientes · pontos por execução")
    save(fig,dest,"http-latencia-resultados")
    fig,ax=plt.subplots(figsize=(7.8,4.6),layout="constrained")
    valid={r["run_id"] for _,rows in marks for r in rows}
    for letter,color in ((letter,COLORS[letter]) for letter in "ABCD"):
        rows=[r for r in requests if r["run_id"] in valid and r["condition"]==letter and r["phase"]=="demand"
              and r["status"]=="200" and not r["error"]]
        t=sorted(vals(rows,"total_ms"))
        if t:
            ax.step(t,[i/len(t) for i in range(1,len(t)+1)],where="post",color=color,
                    linewidth=2,label=f"{letter} · {len(t)} GETs")
    ax.set_xlabel("Tempo total (ms)")
    setup(ax,"Distribuição descritiva com 10 clientes","Fração acumulada")
    ax.legend(title="Requisições agrupadas")
    save(fig,dest,"http-distribuicao")
    fig,axes=plt.subplots(1,2,figsize=(11,4.5),layout="constrained")
    for axis,field,title,y,scale in [
        (axes[0],"aggregate_bps","Vazão na janela efetiva","Mediana por condição (Mb/s)",1e6),
        (axes[1],"requests_per_second","Taxa na janela efetiva","Mediana por condição (requisições/s)",1)]:
        setup(axis,title,y)
        for letter in "ABCD":
            selected=sorted((row for row in groups if row["condition"]==letter and row.get(field+"_median")),
                            key=lambda row:int(row["clients"]))
            if selected:
                x=[int(row["clients"]) for row in selected]
                yy=[float(row[field+"_median"])/scale for row in selected]
                axis.plot(x,yy,"o-",c=COLORS[letter],label=letter)
                for a,b,row in zip(x,yy,selected):
                    axis.annotate("n="+row["completed_runs"],(a,b),xytext=(4,3),textcoords="offset points",fontsize=8)
        axis.set_xticks([1,5,10])
        axis.set_xlabel("Clientes")
        axis.legend()
    save(fig,dest,"http-vazao")
    fig,axes=plt.subplots(2,2,figsize=(11.2,7),layout="constrained")
    for ax,field,title,label,scale in [
        (axes[0,0],"hit_pct","HIT por requisição","% elegível",1),
        (axes[0,1],"byte_hit_pct","HIT por bytes","% elegível",1),
        (axes[1,0],"origin_demand_requests","Origin na demanda","Requisições",1),
        (axes[1,1],"origin_demand_bytes","Origin na demanda","MiB do corpo",1024**2)]:
        setup(ax,title,label)
        points(ax,marks,field,scale)
    fig.suptitle("Cache e tráfego reconciliado no Origin · 10 clientes")
    save(fig,dest,"http-cache-origin")
    fig,axes=plt.subplots(1,2,figsize=(11,4.5),layout="constrained")
    for axis,kind,unit,scale in ((axes[0],"requests","Requisições",1),(axes[1],"bytes","MiB do corpo",1024**2)):
        d=[statistics.median(vals(rows,"origin_demand_"+kind,scale)) if vals(rows,"origin_demand_"+kind) else float("nan") for _,rows in marks]
        w=[statistics.median(vals(rows,"origin_warm_"+kind,scale)) if vals(rows,"origin_warm_"+kind) else float("nan") for _,rows in marks]
        axis.bar(range(4),d,color="#327e9c",label="Demanda")
        axis.bar(range(4),w,bottom=d,color="#e7a745",label="Aquecimento")
        axis.set_xticks(range(4),[f"{c} · n={len(rows)}" for c,(_,rows) in zip("ABCD",marks)])
        axis.legend()
        setup(axis,"Custo observado no Origin",unit)
    save(fig,dest,"http-custo-aquecimento")
    resources=read(directory,"containers")
    fig,axes=plt.subplots(2,2,figsize=(11,7.4),layout="constrained")
    for ax,field,title,y,scale in [
        (axes[0,0],"cpu_percent_of_quota","CPU · máximo da rodada","% da cota",1),
        (axes[0,1],"memory_bytes","Memória · máximo da rodada","MiB",1024**2),
        (axes[1,0],"successful","Requisições bem-sucedidas","Tentativas HTTP",1),
        (axes[1,1],"errors","Tentativas com erro","Tentativas HTTP",1)]:
        setup(ax,title,y)
        if field in ("cpu_percent_of_quota","memory_bytes"):
            for i,service in enumerate(("origin","edge1","edge2","generator")):
                by_condition=defaultdict(dict)
                for r in resources:
                    if r["service"]==service and r["condition"] in "ABCD" and r["clients"]=="10" and r.get(field):
                        group=by_condition[r["condition"]]
                        group[r["run_id"]]=max(group.get(r["run_id"],0),float(r[field])/scale)
                show=[statistics.median(by_condition[c].values()) if by_condition[c] else float("nan") for c in "ABCD"]
                ax.bar([j+(i-1.5)*.18 for j in range(4)],show,.17,label=service)
            ax.set_xticks(range(4),[f"{c} · n={len(rows)}" for c,(_,rows) in zip("ABCD",marks)])
            ax.legend()
        else:
            points(ax,[(COLORS[c],[r for r in table if r["condition"]==c and r["clients"]=="10"]) for c in "ABCD"],field)
    save(fig,dest,"http-recursos-e-erros")
    routing=[r for r in table if r["condition"]=="R"]
    if routing:
        fig,(a,b)=plt.subplots(1,2,figsize=(12,4.8),layout="constrained")
        data=[]
        for name in POLICY_LABEL:
            valid=[r for r in routing if r["policy"]==name and r.get("routing_plan_complete")=="True"]
            data.append(valid)
        labels=[f"{label}\n(n={len(rows)})" for label,rows in zip(POLICY_LABEL.values(),data)]
        left=[sum(vals(rows,"automatic_edge_01")) for rows in data]
        right=[sum(vals(rows,"automatic_edge_02")) for rows in data]
        a.bar(range(5),left,color=EDGES[0],label="Edge 01")
        a.bar(range(5),right,bottom=left,color=EDGES[1],label="Edge 02")
        a.set_xticks(range(5),labels,rotation=22)
        setup(a,"Atribuições automáticas","Sessões")
        a.legend()
        setup(b,"Tempo HTTP dos clientes automáticos","Mediana por execução (ms)")
        points(b,[("#287a99",r) for r in data],"automatic_total_ms_median",labels=list(POLICY_LABEL.values()))
        b.tick_params(axis="x",rotation=22)
        save(fig,dest,"roteamento")


def player(directory,dest):
    rows=read(directory,"browser")
    if not rows:
        return
    fig,axes=plt.subplots(1,2,figsize=(10,4.2),layout="constrained")
    marks=[(COLORS[c],[r for r in rows if r["condition"]==c and r["exit"]=="0"]) for c in "ABCD"]
    setup(axes[0],"Início de reprodução","Startup (ms)")
    points(axes[0],marks,"startup_ms")
    setup(axes[1],"Interrupções confirmadas","Duração total (s)")
    points(axes[1],marks,"stall_seconds")
    save(fig,dest,"qoe-startup-stall")
    timeline=read(directory,"browser-timeline")
    chosen=next((r for r in rows if r["condition"]=="ABR" and r["exit"]=="0"),None)
    if not chosen:
        return
    values=[r for r in timeline if r["session_id"]==chosen["session_id"]]
    fig,axes=plt.subplots(3,1,figsize=(8,6.8),sharex=True,layout="constrained")
    for axis,field,title,y,scale in [
        (axes[0],"buffer_s","Ocupação do buffer","Segundos",1),
        (axes[1],"bitrate_bps","Bitrate da representação efetiva","Mb/s",1e6),
        (axes[2],"throughput_bps","Vazão no corpo do segmento","Mb/s",1e6)]:
        setup(axis,title,y)
        xs=[float(r["offset_ms"])/1000 for r in values if r.get(field)]
        ys=vals(values,field,scale)
        if field=="throughput_bps":
            axis.scatter(xs,ys,color=COLORS["ABR"])
        else:
            axis.plot(xs,ys,".-",color=COLORS["ABR"])
    axes[-1].set_xlabel("Segundos desde a ação de reprodução")
    fig.suptitle("Validação funcional em ABR · uma sessão no Chrome")
    save(fig,dest,"qoe-abr-temporal")


if __name__=="__main__":
    tab,dest=map(Path,sys.argv[1:])
    dest.mkdir(exist_ok=True)
    matrices(tab,dest)
    player(tab,dest)
