"""Parâmetros versionados e fronteiras fixas do laboratório."""
import os
from pathlib import Path
import json

from pydantic import BaseModel, ConfigDict, Field, model_validator

NODES = {
    "edge-01": {"internal": "http://10.229.44.3", "browser": "http://127.0.0.1:47181"},
    "edge-02": {"internal": "http://10.229.44.4", "browser": "http://127.0.0.1:47182"},
}
BROWSER_HOST = "127.0.0.1:8090"
GENERATOR_HOST = "10.229.44.7:8000"
GENERATOR_PEER = "10.229.44.6"
INGRESS_PEER = "10.229.44.8"
CATALOG = ("http://10.229.44.2/api/v1/catalog" if os.getenv("EXPERIMENT_WAN") == "1"
           else "http://10.229.44.5:8000/api/v1/catalog")
DIAGNOSTIC = "/_diag/media"
PROBE_BODY = b"mini-cdn-diagnostic-v1\n"


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    schema_version: int = Field(default=1, ge=1, le=1)
    interval_s: float = Field(default=2, ge=.2, le=10)
    window_s: float = Field(default=10, ge=1, le=60)
    failures: int = Field(default=3, ge=1, le=10)
    successes: int = Field(default=2, ge=1, le=10)
    heartbeat_s: float = Field(default=5, ge=.2, le=10)
    expiry_s: float = Field(default=20, ge=1, le=60)
    capacity: int = Field(default=12, ge=1, le=30)
    latency_reference_ms: float = Field(default=100, gt=0, le=10000)
    throughput_reference_bps: float = Field(default=10_000_000, gt=0, le=1e10)
    min_flow_samples: int = Field(default=3, ge=1, le=20)
    weights: dict[str, float] = Field(default_factory=lambda: {"L": .4, "C": .3, "T": .2, "E": .1})

    @model_validator(mode="after")
    def check_intervals_and_weights(self):
        if self.window_s < 2 * self.interval_s or self.expiry_s < 2 * self.heartbeat_s:
            raise ValueError("Janela e expiração devem comportar pelo menos dois ciclos.")
        if self.weights.keys() != {"L", "C", "T", "E"} or any(
            not 0 <= weight <= 1 for weight in self.weights.values()
        ) or abs(sum(self.weights.values()) - 1) > 1e-9 or self.weights["C"] == 0:
            raise ValueError("Pesos devem somar 1 e incluir custo de carga positivo.")
        return self

    @classmethod
    def load(cls, filename):
        return cls.model_validate(json.loads(Path(filename).read_text())) if filename else cls()
