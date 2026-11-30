"""Trace import and the label contract used by training, prediction and replay."""

import csv
import io
import math
import os
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = Path(os.environ.get("SCHEDULR_STATE", ROOT / "data" / "checkpoints"))
STATE.mkdir(parents=True, exist_ok=True)
TRACE = ROOT / "data/alibaba_pods.csv"
NODE_FILE = ROOT / "data/alibaba_nodes.csv"


def number(row, key, default=None):
    value = row.get(key)
    if value in ("", None):
        if default is None:
            raise ValueError(f"Missing {key}")
        return default
    x = float(value)
    if not math.isfinite(x) or x < 0:
        raise ValueError(f"Invalid {key}")
    return x


def records(content):
    reader = csv.DictReader(
        io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True
    )
    required = {"cpu_milli", "num_gpu", "gpu_milli"}
    missing = required.difference(reader.fieldnames or ())
    if missing:
        raise ValueError("Missing columns: " + ", ".join(sorted(missing)))
    rows, errors, seen = [], [], set()
    missing_values = Counter()
    for line, row in enumerate(reader, 2):
        missing_values.update(
            [name for name in reader.fieldnames if row.get(name) in ("", None)]
        )
        try:
            if None in row:
                raise ValueError("Extra CSV fields")
            name = row.get("name") or row.get("task_id") or f"row-{line}"
            if name in seen:
                raise ValueError("Duplicate task ID")
            gpu, share = number(row, "num_gpu"), number(row, "gpu_milli")
            if (
                int(gpu) != gpu
                or share > 1000
                or (gpu and share <= 0)
                or (not gpu and share)
            ):
                raise ValueError("Invalid GPU count/share combination")
            task = dict(
                id=name,
                cpu=number(row, "cpu_milli"),
                mem=number(row, "memory_mib", 0),
                ng=int(gpu),
                share=share if gpu == 1 else (1000 if gpu else 0),
                spec=(row.get("gpu_spec") or "").strip(),
                qos=row.get("qos") or "Unknown",
                arrival=number(row, "creation_time", 0),
                deadline_after=number(row,"deadline_seconds") if row.get("deadline_seconds") else None,
                phase=row.get("pod_phase", ""),
                scheduled=None,
                deletion=None,
                observed=None,
            )
            for col, key in [
                ("scheduled_time", "scheduled"),
                ("deletion_time", "deletion"),
            ]:
                if row.get(col) not in ("", None):
                    task[key] = number(row, col)
            if task["scheduled"] is not None and task["deletion"] is not None:
                y = task["deletion"] - task["scheduled"]
                if y > 0 and task["scheduled"] >= task["arrival"]:
                    task["observed"] = y
            task["service"] = (
                number(row, "duration_seconds")
                if row.get("duration_seconds")
                else task["observed"]
            )
            if task["service"] == 0:
                raise ValueError("duration_seconds must be positive")
            rows.append(task)
            seen.add(name)
        except (ValueError, OverflowError) as e:
            errors.append(dict(row=line, reason=str(e)))
    if not rows:
        raise ValueError("No valid tasks. " + str(errors[:2]))
    return sorted(rows, key=lambda t: t["arrival"]), dict(
        valid=len(rows),
        invalid=len(errors),
        errors=errors[:30],
        columns=reader.fieldnames,
        missing_values=dict(missing_values),
        cpu_only=sum(t["ng"] == 0 for t in rows),
        gpu=sum(t["ng"] > 0 for t in rows),
        sharing=sum(t["ng"] == 1 and t["share"] < 1000 for t in rows),
        qos=dict(Counter(t["qos"] for t in rows)),
        missing_runtime=sum(t["service"] is None for t in rows),
    )


def splits(rows):
    """Calendar cutoffs. A training label must have become observable before the next fold."""
    eligible = [t for t in rows if t["observed"] is not None]
    cuts = [
        eligible[int(len(eligible) * p)]["arrival"] for p in (0.50, 0.64, 0.80, 0.9)
    ]
    groups = [[] for _ in range(5)]
    for t in eligible:
        i = sum(t["arrival"] >= c for c in cuts)
        if i == 4 or t["deletion"] < cuts[i]:
            groups[i].append(t)
    return groups


def features(t):
    return [
        t["cpu"],
        t["mem"],
        t["ng"],
        t["share"],
        int(t["qos"] == "LS"),
        int(t["qos"] == "BE"),
        int(t["qos"] == "Burstable"),
        len(t["spec"].split("|")) if t["spec"] else 0,
        t["mem"] / max(1, t["cpu"]),
        math.sin(2 * math.pi * t["arrival"] / 86400),
        math.cos(2 * math.pi * t["arrival"] / 86400),
        *[int(model in t["spec"].split("|")) for model in ("P100","T4","A10","V100M16","V100M32")],
        t["arrival"] / 86400,
    ]
