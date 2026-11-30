from pydantic import BaseModel, Field, model_validator
from typing import Literal


from .fleet import HOSTS,inventory,topology

class Hardware(BaseModel):
    balanced: bool = False
    strict_order: bool = False
    known_service: bool = False
    hosts:list[str]=Field(default_factory=list,max_length=32)
    @model_validator(mode="after")
    def resolve_hosts(self):
        if self.hosts:
            if len(set(self.hosts))!=len(self.hosts) or any(h not in inventory for h in self.hosts):raise ValueError("Invalid host selection")
            nodes,self.devices=topology(self.hosts)
            self.cpu=sum(n['cpu'] for n in nodes)
            self.memory=sum(n['memory'] for n in nodes)
        return self
    cpu: int = Field(64000, ge=1, le=2000000)
    memory: int = Field(262144, ge=1, le=16000000)
    devices: list[str] = Field(
        default_factory=lambda: ["V100M32", "V100M32"], max_length=32
    )
    quantum: int = Field(600, ge=1, le=10000000)
    aging: int = Field(3600, ge=1)
    lookahead: int = Field(600, ge=1)
    reward: list[float] = Field(
        default_factory=lambda: [1, 0.01, 0.2], min_length=3, max_length=3
    )


class Learn(BaseModel):
    mode: Literal["DQN", "DQN-P"] = "DQN"
    hardware: Hardware = Field(default_factory=lambda:Hardware(hosts=HOSTS))
    episodes: int = Field(24, ge=1, le=500)
    learning_rate: float = Field(0.001, gt=0, le=0.1)
    gamma: float = Field(0.95, ge=0, lt=1)
    epsilon_start: float = Field(0.8, ge=0, le=1)
    epsilon_end: float = Field(0.05, ge=0, le=1)
    decay: float = Field(0.94, gt=0, le=1)
    batch: int = Field(24, ge=2, le=128)
    buffer: int = Field(1500, ge=64, le=10000)
    target_update: int = Field(80, ge=1)
    window: int = Field(24, ge=4, le=80)
    seed: int = 42
    resume: bool = True

    @model_validator(mode="after")
    def ranges(self):
        if self.batch > self.buffer or self.epsilon_end > self.epsilon_start:
            raise ValueError("Invalid replay or epsilon range")
        return self


class Run(BaseModel):
    workload_id: str = "alibaba-typed"
    algorithm: str = "DQN"
    algorithms: list[str] = Field(
        default_factory=lambda: ["FCFS", "MLFQ", "LOOKAHEAD", "DQN"]
    )
    hardware: Hardware = Field(default_factory=lambda:Hardware(hosts=HOSTS))
    task_limit: int = Field(32, ge=1, le=250)
    offset: int = Field(0, ge=0)


class Predict(BaseModel):
    workload_id: str = "alibaba-typed"
    cohort: Literal["all", "cpu", "gpu", "sharing", "combined"] = "all"


class Boost(BaseModel):
    learning_rate: float = Field(0.045, gt=0, le=0.5)
    num_leaves: int = Field(15, ge=2, le=128)
    min_data_in_leaf: int = Field(24, ge=2, le=256)
    lambda_l2: float = Field(2, ge=0)
