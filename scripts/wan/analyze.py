"""Correlaciona HTTP, logs do Edge e tráfego TCP. As medianas descrevem o ensaio curto."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
from statistics import median


def rows(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.startswith("{")]


def csv_file(path, data):
    if not data:
        return
    keys = list(dict.fromkeys(key for row in data for key in row))
    with path.open("w",newline="") as file:
        writer=csv.DictWriter(file,fieldnames=keys,lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)


def analyze(source, output):
    output.mkdir()
    edges = {}
    packets = {}
    for label in ("b","b-legacy","c"):
        for row in rows(source/(label+"-edge.jsonl")):
            edges[row["request_id"]] = label,row
        packets[label] = rows(source/(label+"-tcp.jsonl"))
    http = rows(source/"requests.jsonl")
    flat=[]
    blocks=defaultdict(dict)
    for row in http:
        label=row["label"]
        headers=row.get("headers",{})
        pair=edges.get(headers.get("x-request-id"))
        sample={key:value for key,value in row.items() if key!="headers"}
        sample["transport_lane"]=label.split("-",1)[1] if label[0].isdigit() else None
        sample["cache_status"]=headers.get("x-cache-status")
        sample["request_id"]=headers.get("x-request-id")
        sample["cache_control"]=headers.get("cache-control")
        sample["tao"]=headers.get("timing-allow-origin")
        if pair:
            edge,record=pair
            sample.update({key:record.get(key) for key in ("upstream_connect_time_s","upstream_header_time_s",
                          "upstream_response_time_s","upstream_status","request_time_s","upstream_response_length")})
            sample["tcp_capture_available"]=any("flow" in event for event in packets[edge])
            captured=[event for event in packets[edge] if "flow" in event and
                      row["utc_start_ns"]-20_000_000<=event["utc_ns"]<=row["utc_end_ns"]+40_000_000]
            tx=[event for event in captured if event["direction"]=="tx"]
            rx=[event for event in captured if event["direction"]=="rx"]
            sample["tcp_tx_flows"]=",".join(map(str,sorted({event["flow"] for event in tx if event["tcp_data_bytes"]})))
            sample["tcp_rx_flows"]=",".join(map(str,sorted({event["flow"] for event in rx if event["tcp_data_bytes"]})))
            sample["tcp_syn"]=sum(event["syn"] for event in tx) if sample["tcp_capture_available"] else None
            sample["tcp_payload_tx_bytes"]=(sum(event["tcp_data_bytes"] for event in tx)
                                            if sample["tcp_capture_available"] else None)
            sample["tcp_payload_rx_bytes"]=(sum(event["tcp_data_bytes"] for event in rx)
                                            if sample["tcp_capture_available"] else None)
        flat.append(sample)
        if label[0].isdigit() and row.get("status")==200:
            blocks[label[0]][sample["transport_lane"]]=blocks[label[0]].get(sample["transport_lane"],[])+[sample]
    med = lambda data,field: median([r[field] for r in data if r.get(field) is not None]) if any(
        r.get(field) is not None for r in data) else None
    grouped=[]
    details=[]
    for name in ("A","B","B-legacy","C","D"):
        data=[r for r in flat if r["transport_lane"]==name]
        grouped.append(dict(condition=name,n=len(data),median_first_byte_ms=med(data,"first_byte_ms"),
                            median_total_ms=med(data,"total_ms"),median_goodput_mbps=med(data,"goodput_mbps"),
                            tcp_syn=sum((r.get("tcp_syn") or 0) for r in data)
                            if name!="A" and any(r.get("tcp_capture_available") for r in data) else None))
        for block,conditions in blocks.items():
            seq=conditions.get(name,[])
            if len(seq)!=2:
                continue
            first,second=seq
            reuse=(bool(first.get("tcp_tx_flows")) and first.get("tcp_tx_flows")==first.get("tcp_rx_flows")
                   ==second.get("tcp_tx_flows")==second.get("tcp_rx_flows") and "," not in first["tcp_tx_flows"]
                   and first.get("tcp_syn")==1 and second.get("tcp_syn")==0)
            details.append(dict(block=block,condition=name,first_total_ms=first["total_ms"],
                                second_total_ms=second["total_ms"],first_upstream_connect_s=first.get("upstream_connect_time_s"),
                                second_upstream_connect_s=second.get("upstream_connect_time_s"),
                                first_tls_flow=first.get("tcp_tx_flows"),second_tls_flow=second.get("tcp_tx_flows"),
                                same_connection_observed=reuse if name not in ("A","D") and
                                   all(row.get("tcp_capture_available") for row in seq) else None))
    csv_file(output/"requests.csv",flat)
    csv_file(output/"paired.csv",details)
    csv_file(output/"summary.csv",grouped)
    (output/"summary.json").write_text(json.dumps({"conditions":grouped,"pair_details":details},indent=2)+"\n")
    print(json.dumps(grouped,indent=2))


if __name__=="__main__":
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument("source",type=Path)
    args.add_argument("output",type=Path)
    a=args.parse_args()
    analyze(a.source,a.output)
