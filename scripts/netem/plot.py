"""Gera tabelas e figuras a partir do summary.json de calibração."""
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt


def finish(fig, output):
    for extension in ("svg", "png"):
        fig.savefig(output.with_suffix("."+extension), dpi=180, bbox_inches="tight")
    plt.close(fig)


def main(source, output):
    summary = json.loads(source.read_text())
    output.mkdir()
    routes = {
        "generator-edge1":"Cliente → Edge 01",
        "generator-edge2":"Cliente → Edge 02",
        "generator-origin":"Cliente → Origin",
        "edge1-origin":"Edge 01 → Origin",
        "edge2-origin":"Edge 02 → Origin",
        "generator-portal":"Cliente → Controller",
    }
    cases = {"client-edge-01":"Cliente–Edge 01", "edge-01-origin":"Edge 01–Origin", "restored":"Após reset"}
    with (output/"rtt.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream,lineterminator="\n")
        writer.writerow(("perfil", "trajeto", "rtt_adicional_mediano_ms"))
        for case, rows in summary["rtt_median_delta_ms"].items():
            writer.writerows((case, path, value) for path,value in rows.items())
    fig, axes = plt.subplots(figsize=(9,4),layout="constrained")
    for index,(case,label) in enumerate(cases.items()):
        rows = summary["rtt_median_delta_ms"][case]
        axes.barh([i+(.23*(index-1)) for i in range(len(routes))],
                  [rows[path] for path in routes],height=.18,label=label,
                  color=("#227082","#b0522e","#6c7075")[index])
    axes.set_yticks(range(len(routes)),routes.values())
    axes.invert_yaxis()
    axes.set_xlabel("Diferença de RTT mediano em relação ao baseline (ms)")
    axes.set_title("Calibração e isolamento dos enlaces · 9 sondas por condição e caminho")
    axes.grid(axis="x",alpha=.22)
    axes.legend(loc="lower right")
    finish(fig,output/"delta-rtt")

    rows = [
        ("Vazão TCP (Mb/s)", summary["tcp_rate_mbps"], 5, (4,5.3)),
        ("Desvio-padrão do atraso UDP (ms)", summary["jitter"]["one_way_std_ms"], 10, (5,15)),
        ("Perda UDP (%)", summary["loss"]["loss_pct"], 1, (.35,1.65)),
    ]
    with (output/"transport.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream,lineterminator="\n")
        writer.writerow(("metrica","observado","nominal","limite_inferior","limite_superior"))
        writer.writerows((label, value, expected, *bounds) for label,value,expected,bounds in rows)
    fig, axes = plt.subplots(3,1,figsize=(7,5),layout="constrained")
    for axis,(label,value,expected,(low,high)) in zip(axes,rows):
        axis.axvspan(low,high,color="#227082",alpha=.16,label="Faixa de aceitação")
        axis.axvline(expected,color="#b0522e",ls="--",label="Alvo")
        axis.scatter(value,0,color="#227082",s=70,zorder=5,label="Medido")
        axis.annotate(f"{value:.2f}",(value,0),xytext=(8,7),textcoords="offset points")
        axis.set_xlim(0,max(value, high)*1.25)
        axis.set_yticks([])
        axis.set_xlabel(label)
    axes[0].legend(loc="upper left", ncol=3,fontsize=8)
    finish(fig,output/"transporte")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    main(args.summary,args.output)
