"""Decisões sobre uma amostra comum a cada classe de cliente."""
from hashlib import sha256

from .settings import NODES


def clip(value):
    return min(1, max(0, value))


def compare(settings, raw):
    common_keys = set.intersection(*(set(row["flows"]) for row in raw.values()))
    bucket = max(common_keys, key=lambda key: (min(row["flows"][key][1] for row in raw.values()), key),
                 default=None)
    normalized = {}
    for edge, row in raw.items():
        normalized[edge] = {
            "L": None if row["latency_ms"] is None else clip(row["latency_ms"] / settings.latency_reference_ms),
            "C": clip(row["sessions"] / settings.capacity),
            "T": None if bucket is None else 1 - clip(row["flows"][bucket][0] / settings.throughput_reference_bps),
            "E": row["failure_ratio"],
        }
    common = [key for key in settings.weights if all(row[key] is not None for row in normalized.values())]
    weight = sum(settings.weights[key] for key in common)
    weights = {key: settings.weights[key] / weight for key in common}
    scores = {edge: round(sum(cost[key] * weights[key] for key in weights), 6)
              for edge, cost in normalized.items()}
    return normalized, weights, scores, bucket


def pick(policy, raw, settings, cursor, seed, seed_ordinal):
    eligible = sorted(raw)
    costs, weights, scores, bucket = compare(settings, raw)
    order = sorted(eligible, key=lambda edge: (list(NODES).index(edge) - cursor) % len(NODES))
    if policy == "random":
        random_key = sha256(f"{seed}/{seed_ordinal}".encode()).digest()
        edge = eligible[int.from_bytes(random_key[:8], "big") % len(eligible)]
        reason = "Sorteio com seed e ordinal"
    elif policy == "least-latency" and all(row["latency_ms"] is not None for row in raw.values()):
        edge = min(order, key=lambda key: raw[key]["latency_ms"])
        reason = "Menor mediana de latência da sonda da classe"
    elif policy == "least-load":
        edge = min(order, key=lambda key: raw[key]["sessions"])
        reason = "Menor proporção de sessões por capacidade"
    elif policy == "adaptive":
        edge = min(order, key=scores.get)
        reason = "Menor custo adaptativo com métricas comuns"
    else:
        edge = order[0]
        reason = {"least-latency": "Round Robin por falta de sondas comparáveis",
                  "manual": "Destino manual explícito"}.get(policy, "Round Robin entre nós elegíveis")
    return edge, {
        "reason": reason, "eligible": eligible, "tie_order": order,
        "costs": costs, "weights_applied": weights, "scores": scores, "flow_bucket": bucket,
    }
