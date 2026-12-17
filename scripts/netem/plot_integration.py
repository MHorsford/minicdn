"""Reconstrói cronologia, QoE e sondas a partir dos artefatos de uma rodada 05.2."""
import argparse
import csv
from datetime import datetime
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt

from plot import finish


def data(path, missing=None):
    return json.loads(path.read_text()) if path.is_file() else missing


def valid(value):
    return float("nan") if value is None else value


def main(run_root, output):
    network = data(run_root/"r1/network.json")
    if not network or not network.get("demand_epoch"):
        raise ValueError("A execução não possui marco de demanda confirmado.")
    observations = data(run_root/"r1/controller.json", [])
    browser = data(run_root/"browser.json", [])
    output.mkdir()
    zero = network["demand_epoch"]["monotonic_s"]
    restored = {event["slot"]: event for event in network["events"] if event["event"]=="restored"}
    periods = []
    previous = None
    for n in network["applied"]:
        stop = restored.get(n["slot"])
        periods.append({"slot":n["slot"],"link":n["profile"]["link"],"direction":n["profile"]["direction"],
                        "planned_s":n["profile"]["offset_s"],
                        "start_s":n["started"]["monotonic_s"]-zero,
                        "confirm_s":n["confirmed"]["monotonic_s"]-zero,
                        "restore_started_s":stop["started"]["monotonic_s"]-zero if stop else None,
                        "restore_confirmed_s":stop["monotonic_s"]-zero if stop else None,
                        "rate_mbps":n["profile"]["rate_mbps"],"delay_ms":n["profile"]["delay_ms"],
                        "administrative_s":n["administrative_s"],
                        "verified_baseline_gap_s":n["started"]["monotonic_s"]-previous if previous is not None else None,
                        "gap_between_confirmations_s":n["confirmed"]["monotonic_s"]-previous if previous is not None else None})
        previous = stop["monotonic_s"] if stop else None
    if periods:
        with (output/"cronologia.csv").open("w",encoding="utf-8",newline="") as stream:
            writer = csv.DictWriter(stream,fieldnames=periods[0],lineterminator="\n")
            writer.writeheader()
            writer.writerows(periods)

    fig, axes = plt.subplots(2,1,figsize=(9,5),sharex=True,layout="constrained")
    axes[0].set_title("Janela das condições confirmadas no kernel")
    palette = ("#1d725f", "#af542e", "#347fa7", "#7464a5")
    for i, p in enumerate(periods):
        start=max(0,p["confirm_s"])
        end=p["restore_started_s"]
        legend = f'{p["rate_mbps"]} Mb/s' if p["rate_mbps"] is not None else (
            f'{p["delay_ms"]} ms/sentido' if p["delay_ms"] else "Baseline")
        if end is not None and end>=start:
            axes[0].barh(0,end-start,left=start,height=.42,color=palette[i%4])
            axes[0].text((start+end)/2,0,legend,ha="center",va="center",color="white",fontsize=9)
    axes[0].set_yticks([])
    axes[1].set_title("Latência HTTP observada · diagnóstico sem cache")
    for edge_id,color in (("edge-01","#185b81"),("edge-02","#b24c39")):
        points = [(row["offset_s"], edge["delivery"]["last"]["latency_ms"])
                  for row in observations if row.get("edges") and "offset_s" in row
                  for edge in row["edges"] if edge["edge_id"]==edge_id and edge["delivery"].get("last")]
        if points:
            x,y=zip(*points)
            axes[1].plot(x,y,marker=".",label=edge_id,color=color)
    if axes[1].lines:
        axes[1].legend()
    axes[1].set_ylabel("Latência (ms)")
    axes[1].set_xlabel("Tempo desde a liberação da demanda (s)")
    for axis in axes:
        axis.grid(axis="x",alpha=.22)
    finish(fig, output/"agenda-e-sondas")

    session = next((row for row in browser if row.get("series") and row.get("started_utc")),None)
    if session:
        start=(datetime.fromisoformat(session["started_utc"])-datetime.fromisoformat(network["demand_epoch"]["utc"])).total_seconds()
        times=[start+row[0]/1000 for row in session["series"]]
        fig, axes = plt.subplots(2,1,figsize=(9,5),sharex=True,layout="constrained")
        axes[0].set_title("Sessão HLS real · buffer, bitrate e entrega")
        axes[0].plot(times,[valid(row[1]) for row in session["series"]],color=palette[0],label="Buffer")
        axes[0].set_ylabel("Buffer (s)")
        for index,label,color in ((2,"Bitrate reproduzido",palette[0]), (3,"Estimativa ABR",palette[3]),
                                  (4,"Goodput do último segmento",palette[2])):
            axes[1].plot(times,[valid(row[index])/1e6 for row in session["series"]],label=label,color=color)
        for offset,duration in session.get("stalls",[]):
            x=start+offset/1000
            axes[0].axvspan(x,x+duration/1000,color="#bd4b32",alpha=.2)
        for row in periods:
            if row["rate_mbps"] is not None:
                axes[1].axvline(max(0,row["confirm_s"]),color="#727580",linestyle="--",alpha=.75)
        axes[1].set_yscale("symlog", linthresh=1)
        axes[1].set_ylim(bottom=0)
        axes[1].set_ylabel("Taxa (Mb/s, escala symlog)")
        axes[1].set_xlabel("Tempo desde a liberação da demanda (s)")
        axes[1].legend(loc="upper right")
        finish(fig,output/"sessao-hls")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_root",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    main(args.run_root,args.output)
