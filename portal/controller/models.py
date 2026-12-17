"""Contratos de controle. URLs e caminhos jamais vêm de consumidores."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Hex = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
RunId = Annotated[str, Field(pattern=r"^[a-zA-Z0-9-]{1,64}$")]
Edge = Literal["edge-01", "edge-02"]
Policy = Literal["manual", "random", "round-robin", "least-latency", "least-load", "adaptive"]
Client = Literal["browser", "generator"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class OpenSession(Input):
    media_id: Hex
    version: Hex
    profile: Literal["fixed", "auto", "360p", "480p", "720p"]
    policy: Policy = "adaptive"
    target: Edge | None = None
    allowed_edges: list[Edge] = Field(default_factory=lambda: ["edge-01", "edge-02"], min_length=1, max_length=2)
    seed: int = Field(default=0, ge=0, le=2**53 - 1)
    run_id: RunId
    continuous: bool = False


class DirectPresence(Input):
    session_id: Annotated[str, Field(pattern=r"^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$")]
    source: Literal["origin", "edge-01", "edge-02"]
    state: Literal["starting", "active", "paused", "ended"]
    sequence: int = Field(ge=1, le=1000000)


class Heartbeat(Input):
    state: Literal["starting", "active", "paused"]


class Reassign(Input):
    decision_id: Hex
    failed_request_id: Hex | None = None
    allowed_edges: list[Edge] = Field(default_factory=lambda: ["edge-01", "edge-02"], min_length=1, max_length=2)


class Probe(Input):
    edge: Edge
    ok: bool
    latency_ms: float = Field(ge=0, le=5000)


# A reavaliação recebe duas sondas da própria sessão, não da classe agregada.
class Optimization(Reassign):
    samples: list[Probe] = Field(min_length=2, max_length=2)


class Probes(Input):
    samples: list[Probe] = Field(min_length=1, max_length=2)


class Transfer(Input):
    decision_id: Hex
    request_id: Hex | None = None
    status: int | None = Field(default=None, ge=100, le=599)
    cache: Literal["HIT", "MISS", "EXPIRED", "STALE", "UPDATING", "REVALIDATED", "BYPASS", "DISABLED", "NONE"] | None = None
    bytes: int | None = Field(default=None, ge=0, le=16 * 1024**2)
    ttfb_ms: float | None = Field(default=None, ge=0, le=90000)
    total_ms: float | None = Field(default=None, ge=0, le=90000)
    body_ms: float | None = Field(default=None, ge=0, le=90000)
    segment: bool = False
    profile: Literal["360p", "480p", "720p"] | None = None
    outcome: Literal["ok", "http", "timeout", "network"]


class Metrics(Input):
    samples: list[Transfer] = Field(min_length=1, max_length=12)
