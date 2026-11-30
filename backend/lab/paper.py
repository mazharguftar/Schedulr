"""Trace-driven, event-calendar reconstruction of MA-LHTO for the local lab."""

import gzip
import csv
import math
import random
from collections import deque
from copy import deepcopy
from functools import lru_cache
from itertools import groupby
import hashlib

import torch
from torch import nn
from torch.nn import functional as F
from pydantic import BaseModel, Field
from .data import ROOT, STATE

DATA = ROOT / "data/paper"
CHECKPOINT = STATE / "ma-lhto.pt"
TYPES = ("CPU", "V100M16", "T4")
STATIONS = ((0, 100), (50, 8), (0, 14), (50, 16), (0, 25))
MODES = (
    "Paper",
    "Deadline",
    "Memory",
    "Deadline + memory",
    "FCFS",
    "EDF",
    "Memory best fit",
    "EDF + MA-LHTO",
)


class Scenario(BaseModel):
    full_test: bool = False
    slot: int = Field(260, ge=240, le=299)
    count: int = Field(48, ge=1, le=160)
    budget: float = Field(12, gt=0, le=100000)
    vram: int = Field(2048, ge=1, le=131072)
    deadlines: dict[str, float] = Field(default_factory=dict, max_length=160)
    memory_requests: dict[str, int] = Field(default_factory=dict, max_length=160)
    # Explicit CPU alternative for named GPU requests, expressed in simulation slots.
    cpu_alternatives: dict[str, float] = Field(default_factory=dict, max_length=160)


@lru_cache(maxsize=2)
def trace(full_test=False):
    stream = gzip.open(DATA / "full-test.csv.gz","rt") if full_test else (DATA / "requests.csv").open()
    with stream as f:
        return [
            dict(
                id=r["name"] + "@" + r["row"],
                name=r["name"],
                arrival=int(r["time"]),
                origin=int(r["from"]),
                cpu=float(r["cpu_milli"]),
                gpu=float(r["gpu_milli"]),
                spec=int(r["gpu_spec"]),
                ram=float(r["memory_mib"]),
            )
            for r in csv.DictReader(f)
        ]


@lru_cache(maxsize=1)
def node_specs():
    with (DATA / "nodes.csv").open() as f:
        return [
            (int(r["cpu_milli"]), int(r["memory_mib"]), int(r["gpu"]))
            for r in csv.DictReader(f)
        ]


def first_block(occupied, size, capacity):
    cursor = 0
    for left, right in sorted(occupied):
        if left - cursor >= size:
            return cursor
        cursor = max(cursor, right)
    return cursor if capacity - cursor >= size else None


class Actors(nn.Module):
    def __init__(self):
        super().__init__()

        def head(output):
            return nn.Sequential(
                nn.Linear(9, 32),
                nn.ReLU(),
                nn.Linear(32, 24),
                nn.ReLU(),
                nn.Linear(24, output),
            )

        self.route = head(1)
        self.allocate = head(2)
        self.gpu_type = head(3)

    def logits(self, x):
        kinds = (2 * x[..., 4]).round().long().unsqueeze(-1)
        return self.route(x) + self.gpu_type(x).gather(-1, kinds)


def routes(t, fallback):
    types = [0] if not t["gpu"] else [1, 2] if t["spec"] == -2 else [t["spec"] + 1]
    # The authors model a local CPU/GPU endpoint for every device.
    for station in [-1, *range(len(STATIONS))]:
        for kind in types:
            if station >= 0 or kind in (0, 1):
                yield station, kind, False
        if t["gpu"] and fallback:
            yield station, 0, True


def capacity(station, kind):
    if station == -1:
        return 48000, 393216, 2 if kind else 0
    if kind == 0:
        return 96000, 393216, 0
    return node_specs()[kind - 1]


def transfer(t, station):
    if station < 0:
        return 0
    rng = random.Random(t["origin"])
    x, y = rng.randint(0, 50), rng.randint(0, 6000)
    dist = max(1, math.dist((x, y), STATIONS[station]))
    # Seeded geometry, free-space 915 MHz link, 5 MHz bandwidth, 1.5 W.
    gain = (3e8 / (4 * math.pi * 915e6 * dist)) ** 2
    noise = 10 ** ((-174 - 30) / 10) * 5e6
    return t["ram"] * 2**20 * 8 / (5e6 * math.log2(1 + 1.5 * gain / noise))


def propose(t, station, kind, fallback, calendar, actor, now, cfg, training, rng):
    key = (station if station >= 0 else -1 - t["origin"], kind if station >= 0 else -1)
    cpu, ram, n = capacity(station, kind)
    demand = 0 if fallback else t["gpu"]
    devices = math.ceil(demand)
    if devices > n or t["ram"] > ram:
        return None
    upload = transfer(t, station)
    arrival = now + upload
    prior = [r for r in calendar.get(key, []) if r["end"] > now]
    queued = sum(r["ram"] for r in prior if r["start"] > now)
    state = [
        t["cpu"] / 96000,
        min(2, t["gpu"] / 4),
        t["ram"] / 393216,
        float(station < 0),
        kind / 2,
        min(4, upload / 60),
        min(3, queued / ram),
        min(2, sum(r["cpu"] for r in prior if r["start"] <= now) / cpu),
        float(fallback),
    ]
    x = torch.tensor(state, dtype=torch.float)
    with torch.no_grad():
        rates = actor.allocate(x).sigmoid().tolist()
        logit = actor.logits(x).item()
    if training:
        rates = [min(1, max(0.02, v + rng.uniform(-0.3, 0.3))) for v in rates]
    cores = max(1, cpu * (0.25 + 0.75 * rates[0]))
    share = min(demand, 1) * (0.25 + 0.75 * rates[1]) if devices == 1 else 1
    duration = (
        cfg.cpu_alternatives[t["id"]]
        if fallback
        else max(t["cpu"] / cores, demand / (share * devices) if devices else 0, 0.001)
    )
    return dict(
        key=key,
        station=station,
        kind=kind,
        state=state,
        rates=rates,
        logit=logit,
        cpu=cores,
        ram=t["ram"],
        devices=devices,
        share=share,
        duration=duration,
        earliest=arrival,
        queued=queued,
        fallback=fallback,
    )


def place(plan, calendar, now, cfg, enforce):
    cpu, ram, n = capacity(plan["station"], plan["kind"])
    reservations = [r for r in calendar.get(plan["key"], []) if r["end"] > now]
    start = plan["earliest"]
    for at in sorted({start, *[r["end"] for r in reservations if r["end"] > start]}):
        end = at + plan["duration"]
        active = [r for r in reservations if r["start"] < end and r["end"] > at]
        # Check every occupancy change in the proposed service interval.
        ticks = {at, *[r["start"] for r in active if r["start"] >= at]}
        if any(
            sum(r["cpu"] for r in active if r["start"] <= s < r["end"]) + plan["cpu"]
            > cpu + 1e-8
            or sum(r["ram"] for r in active if r["start"] <= s < r["end"]) + plan["ram"]
            > ram
            for s in ticks
        ):
            continue
        blocks = {}
        residual = []
        for j in range(n):
            peak = max(
                sum(
                    r["share"]
                    for r in active
                    if j in r["blocks"] and r["start"] <= s < r["end"]
                )
                for s in ticks
            )
            if peak + plan["share"] > 1 + 1e-8:
                continue
            addr = first_block(
                [r["blocks"][j] for r in active if j in r["blocks"]], cfg.vram, 16384
            )
            if enforce and addr is None:
                continue
            blocks[j] = (addr, addr + cfg.vram) if addr is not None else None
            residual.append(max(0, 1 - peak - plan["share"]))
            if len(blocks) >= plan["devices"]:
                break
        if not plan["devices"]:
            blocks = {}
            residual = []
        if len(blocks) != plan["devices"]:
            continue
        failure = any(v is None for v in blocks.values())
        free = [
            max(
                0,
                1
                - sum(
                    r["share"]
                    for r in active
                    if j in r["blocks"] and r["start"] <= at < r["end"]
                )
                - (plan["share"] if j in blocks else 0),
            )
            for j in range(n)
        ]
        waiting = [r for r in reservations if r["start"] > at]
        available_cpu = (
            cpu
            - plan["cpu"]
            - sum(r["cpu"] for r in active if r["start"] <= at < r["end"])
        )
        frag = 0.0
        for req in waiting:
            need = req["share"] if req["devices"] else 0
            available = sum(int(v >= 1) for v in free) + max(
                (v for v in free if v < 1), default=0
            )
            fits = (
                available_cpu + 1e-8 >= req["cpu"]
                and sum(v + 1e-8 >= need for v in free) >= req["devices"]
            )
            frag += sum(v for v in free if v < need) if fits else available
        frag /= max(1, len(waiting) * n)
        drift = ((plan["queued"] + plan["ram"]) / ram - 0.8) ** 2 - (
            plan["queued"] / ram - 0.8
        ) ** 2
        utility = 1 / (1 + math.exp(-plan["ram"] / 1024 / max(0.001, end - now)))
        score = 30 * (0.7 * utility - 0.3 * frag) - (
            0.5 * drift if plan["station"] >= 0 else 0
        )
        return dict(
            plan,
            start=at,
            end=end,
            blocks=blocks,
            score=score,
            fragment=frag,
            failure=failure,
        )
    return None


def simulate(tasks, actor, cfg, mode, training=False, rng=None, replay=None):
    rng = rng or random.Random(0)
    novelty_mem = mode in ("Memory", "Deadline + memory", "Memory best fit")
    deadline = mode in ("Deadline", "Deadline + memory")
    calendar = {}
    records = []
    origin = tasks[0]["arrival"]

    # Relative SLA budget is an explicit experiment parameter. Service prediction
    # uses submitted work and nominal rates, without completion timestamps.
    def rank(t):
        estimate = max(t["cpu"] / 48000, t["gpu"] / 2)
        budget = cfg.deadlines.get(t["id"], cfg.budget)
        return (
            t["arrival"],
            budget - estimate if deadline else budget if mode in ("EDF","EDF + MA-LHTO") else 0,
            int(t["id"].split("@")[-1]),
        )

    def reserve_task(t, calendar, records, examples):
        now = t["arrival"] - origin
        budget = cfg.deadlines.get(t["id"], cfg.budget)
        scenario = cfg.model_copy(
            update={"vram": cfg.memory_requests.get(t["id"], cfg.vram)}
        )
        candidates = []
        for st, k, fb in routes(t, novelty_mem and t["id"] in cfg.cpu_alternatives):
            proposal = propose(t, st, k, fb, calendar, actor, now, cfg, training, rng)
            if proposal:
                candidate = place(proposal, calendar, now, scenario, novelty_mem)
                if candidate:
                    candidates.append(candidate)
        if not candidates:
            records.append(
                dict(task=t["id"], arrival=now, status="No feasible placement")
            )
            return -30
        ordered = sorted(candidates, key=lambda c: c["logit"], reverse=True)
        if training:
            proposals = rng.sample(ordered, min(3, len(ordered)))
        else:
            proposals = ordered[:3]

        def objective(c):
            return c["score"] - (max(0, c["end"] - now - budget) if deadline else 0)

        if mode in ("FCFS", "EDF"):
            pick = min(candidates, key=lambda c: (c["start"], c["end"]))
        elif mode == "Memory best fit":
            pick = min(candidates, key=lambda c: (c["start"], c["fragment"], c["end"]))
        else:
            pick = max(proposals, key=objective)
        if training:
            examples.append(
                ([c["state"] for c in ordered], ordered.index(pick), pick["rates"])
            )
        if pick["failure"]:
            records.append(
                dict(task=t["id"], arrival=now, status="VRAM admission failed")
            )
            return -30
        calendar.setdefault(pick["key"], []).append(pick)
        records.append(
            dict(
                task=t["id"],
                arrival=now,
                device=t["origin"],
                route="Local"
                if pick["station"] == -1
                else "BS " + str(pick["station"] + 1),
                processor=TYPES[pick["kind"]],
                start=pick["start"],
                end=pick["end"],
                deadline=now + budget,
                feasible_actions=len(candidates),
                actor_logit=pick["logit"],
                placement_objective=objective(pick),
                requested_cpu_milli=t["cpu"],
                requested_gpu=t["gpu"],
                host_ram_mib=t["ram"],
                required_type={-2: "Any GPU", -1: "CPU", 0: "V100M16", 1: "T4"}[
                    t["spec"]
                ],
                allocated_cpu_milli=pick["cpu"],
                allocated_gpu_share=pick["devices"] * pick["share"],
                service_slots=pick["duration"],
                transfer_slots=pick["earliest"] - now,
                fragmentation_rate=pick["fragment"],
                vram_mib=scenario.vram if pick["devices"] else 0,
                laxity_at_arrival=budget - max(t["cpu"] / 48000, t["gpu"] / 2),
                cpu_fallback=pick["fallback"],
                gpu_blocks=pick["blocks"],
                status="Completed",
            )
        )
        return objective(pick)

    for arrival, slot_tasks in groupby(
        sorted(tasks, key=rank), key=lambda row: row["arrival"]
    ):
        batch = list(slot_tasks)
        best = None
        for _ in range(3 if training else 1):
            # Branch at the slot boundary. Every joint proposal starts from identical reservations.
            trial = {k: list(v) for k, v in calendar.items()}
            events = []
            examples = []
            team_reward = sum(reserve_task(t, trial, events, examples) for t in batch)
            if best is None or team_reward > best[0]:
                best = team_reward, trial, events, examples
        _, calendar, events, examples = best
        for i, event in enumerate(events):
            event["dispatch_order"] = i + 1
            event["ready_in_batch"] = len(batch) - i
        records.extend(events)
        if replay is not None:
            replay.extend(examples)
    completed = [r for r in records if r["status"] == "Completed"]
    span = max((r["end"] for r in completed), default=0)
    edge_gpu_slots = sum(
        (r["end"] - r["start"]) * r["allocated_gpu_share"]
        for r in completed
        if r["route"] != "Local"
    )
    edge_capacity = len(STATIONS) * sum(n[2] for n in node_specs())
    return dict(
        mode=mode,
        edge_gpu_allocation_pct=100 * edge_gpu_slots / (edge_capacity * span)
        if span
        else None,
        makespan_slots=span,
        requests=len(tasks),
        completed=len(completed),
        rejected=len(tasks) - len(completed),
        unsatisfied_deadlines=len(tasks)
        - len(completed)
        + sum(r["end"] > r["deadline"] for r in completed),
        deadline_misses=sum(r["end"] > r["deadline"] for r in completed),
        mean_dispatch_fragmentation_pct=100
        * sum(r["fragmentation_rate"] for r in completed)
        / len(completed)
        if completed
        else None,
        offloaded=sum(r["route"] != "Local" for r in completed),
        mean_latency=sum(r["end"] - r["arrival"] for r in completed) / len(completed)
        if completed
        else None,
        decisions=records,
    )


def train():
    rng = random.Random(42)
    torch.manual_seed(42)
    torch.set_num_threads(1)
    actor = Actors()
    target = deepcopy(actor)
    opt = torch.optim.Adam(actor.parameters(), lr=0.001)
    replay = deque(maxlen=1500)
    training = [r for r in trace() if r["arrival"] < 200]
    validation = [r for r in trace() if 200 <= r["arrival"] < 240]
    best = math.inf
    cfg = Scenario()
    for epoch in range(48):
        start = rng.randrange(len(training) - 48)
        simulate(training[start : start + 48], target, cfg, "Paper", True, rng, replay)
        for _ in range(4):
            losses = []
            for states, k, rates in rng.sample(list(replay), 16):
                x = torch.tensor(states)
                logits = actor.logits(x).flatten()
                logp = logits.log_softmax(0)
                losses.append(
                    -logp[k]
                    + 0.02 * (logp.exp() * logp).sum()
                    + F.smooth_l1_loss(
                        actor.allocate(x[k]).sigmoid(), torch.tensor(rates)
                    )
                )
            opt.zero_grad()
            torch.stack(losses).mean().backward()
            opt.step()
            with torch.no_grad():
                for a, b in zip(target.parameters(), actor.parameters()):
                    a.lerp_(b, 0.01)
        if (epoch + 1) % 4 == 0:
            runs = [
                simulate(validation[i : i + 48], actor, cfg, "Paper")
                for i in (0, 240, 480, 720)
            ]
            objective = sum(
                (r["mean_latency"] or 0) + 100 * r["rejected"] for r in runs
            )
            if objective < best:
                best = objective
                torch.save(
                    dict(weights=actor.state_dict(), epoch=epoch + 1, validation=best),
                    CHECKPOINT,
                )
        if (epoch + 1) % 16 == 0:
            with torch.no_grad():
                for net in (actor.route, actor.gpu_type, actor.allocate):
                    nn.init.normal_(net[2].weight, std=0.05)
                    net[2].bias.zero_()


def run(cfg):
    if not CHECKPOINT.exists():
        raise ValueError(
            "Paper checkpoint missing. Run python -m lab.paper in backend."
        )
    rows = [r for r in trace(cfg.full_test) if r["arrival"] >= cfg.slot][: cfg.count]
    for mapping in (cfg.deadlines, cfg.memory_requests):
        if any(
            k not in {t["id"] for t in rows} or not math.isfinite(v) or v <= 0
            for k, v in mapping.items()
        ):
            raise ValueError(
                "Overrides require a task ID in this window and positive finite values."
            )
    if any(
        k not in {t["id"] for t in rows} or not math.isfinite(v) or v <= 0
        for k, v in cfg.cpu_alternatives.items()
    ):
        raise ValueError(
            "CPU alternatives require a task ID in this window and a positive service duration."
        )
    actor = Actors()
    ck = torch.load(CHECKPOINT, weights_only=True, map_location="cpu")
    actor.load_state_dict(ck["weights"])
    actor.eval()
    return dict(
        checkpoint_epoch=ck["epoch"],
        scenario=cfg.model_dump(),
        checkpoint_sha256=hashlib.sha256(CHECKPOINT.read_bytes()).hexdigest(),
        requests_sha256=hashlib.sha256(
            (DATA / ("full-test.csv.gz" if cfg.full_test else "requests.csv")).read_bytes()
        ).hexdigest(),
        modes=[simulate(rows, actor, cfg, m) for m in MODES],
    )


if __name__ == "__main__":
    train()
