
"""Contrato comum da CLI e da API."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Name = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")]
Hex = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
Dest = Literal["origin", "edge-01", "edge-02", "automatic"]
DESTS = ("origin", "edge-01", "edge-02")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Cap(Model):
    clients: int = Field(default=10, ge=1, le=20)
    connections: int = Field(default=5, ge=1, le=12)
    rps: float = Field(default=20, ge=1, le=80)
    mib: int = Field(default=32, ge=1, le=128)
    duration_s: float = Field(default=35, ge=.2, le=180)


class DestinationCap(Cap):
    timeout_s: float | None = Field(default=None, ge=.1, le=15)
    retries: int | None = Field(default=None, ge=0, le=2)


class Asset(Model):
    media_id: Hex
    version: Hex
    profile: Literal["fixed", "360p", "480p", "720p"]


class Group(Model):
    id: Name
    clients: int = Field(ge=1, le=20)
    destination: Dest
    workload: Literal["paced", "saturation", "burst", "mixed", "directed"]
    pacing: Literal["paced", "saturation", "burst"] = "paced"
    assets: list[Asset] = Field(min_length=1, max_length=8)
    arrival: Literal["simultaneous", "gradual", "random"] = "simultaneous"
    offset_s: float = Field(default=0, ge=0, le=180)
    spread_s: float = Field(default=0, ge=0, le=60)
    duration_s: float = Field(default=18, ge=.2, le=180)
    prefetch_s: float = Field(default=1, ge=0, le=6)
    interval_s: float = Field(default=1, gt=0, le=20)
    popularity: Literal["uniform", "zipf"] = "uniform"
    zipf_alpha: float = Field(default=1, gt=0, le=3)
    loop: bool = False
    max_requests: int = Field(default=25, ge=3, le=80)

    @model_validator(mode="after")
    def semantics(self):
        if self.destination == "automatic":
            raise ValueError("Destino automático reservado ao Controller.")
        if self.workload != "mixed" and len(self.assets) != 1:
            raise ValueError("Múltiplas mídias exigem workload mixed.")
        if self.arrival != "simultaneous" and self.spread_s <= 0:
            raise ValueError("A programação de entrada exige spread_s positivo.")
        return self


class Scenario(Model):
    schema_version: Literal[1]
    name: Name
    seed: int = Field(ge=0, le=2**53-1)
    mode: Literal["frozen", "exploratory"] = "frozen"
    global_limits: Cap = Field(default_factory=Cap)
    destinations: dict[Literal["origin", "edge-01", "edge-02"], DestinationCap] = Field(default_factory=dict)
    groups: list[Group] = Field(min_length=1, max_length=10)
    timeout_s: float = Field(default=4, ge=.1, le=15)
    retries: int = Field(default=0, ge=0, le=2)
    retry_delay_s: float = Field(default=.25, ge=.05, le=3)

    def cap(self, destination):
        return self.destinations.get(destination, self.global_limits)

    def request_limits(self, destination):
        cap = self.destinations.get(destination)
        timeout = self.timeout_s
        retries = self.retries
        if cap is not None:
            if cap.timeout_s is not None:
                timeout = min(timeout, cap.timeout_s)
            if cap.retries is not None:
                retries = min(retries, cap.retries)
        return timeout, retries

    def check_capacity(self, groups):
        if sum(n for dest, n in groups) > self.global_limits.clients:
            raise ValueError("Limite global de clientes excedido.")
        for dest in DESTS:
            if sum(n for point, n in groups if point == dest) > self.cap(dest).clients:
                raise ValueError("Limite de clientes do destino excedido.")

    @model_validator(mode="after")
    def semantics(self):
        if len({group.id for group in self.groups}) != len(self.groups):
            raise ValueError("IDs de grupo duplicados.")
        self.check_capacity([(g.destination, g.clients) for g in self.groups])
        return self
