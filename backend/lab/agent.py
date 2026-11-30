"""Variable-action DQN. The network scores only currently feasible task/placement pairs."""

import math
import hashlib
import json
import random
from collections import deque
from pathlib import Path
import time
import numpy as np
import torch
from torch import nn
from .data import STATE
from .environment import Environment, WIDTH

torch.set_num_threads(1)


def network():
    return nn.Sequential(
        nn.Linear(WIDTH, 48), nn.ReLU(), nn.Linear(48, 32), nn.ReLU(), nn.Linear(32, 1)
    )


def tensor(x):
    return torch.as_tensor(np.asarray(x), dtype=torch.float32)


def choices(net, states):
    with torch.no_grad():
        return net(tensor(states)).flatten().tolist()


def dispatch_scores(opts, states, values, strength):
    """Combine relative learned Q with a placement cost from observable state."""
    if not strength or len(opts) == 1:
        return values
    span = max(max(values) - min(values), 1e-8)
    scores = []
    for (task, devices), state, q in zip(opts, states, values):
        residual = state[15]
        blocked_fraction = state[17]
        resumed = state[18]
        # Pack the residual on one device, leave whole devices available and
        # avoid interrupting a task unless there is a better feasible placement.
        cost = (4 * blocked_fraction + residual
                - 0.5 * state[11] * bool(devices) - 0.5 * resumed)
        scores.append((q - min(values)) / span - strength * cost)
    return scores


def execute(env, net=None):
    tasks_by_id = {task["id"]: task for task in env.tasks}
    decisions = 0
    cost = 0.0
    while not env.done:
        opts = env.options()
        q = None
        scores = None
        if net is not None:
            start = time.perf_counter()
            states = env.encoded(opts)
            values = choices(net, states)
            scores = dispatch_scores(opts, states, values, getattr(net, "strength", 0))
            i = int(np.argmax(scores))
            action = opts[i]
            q = values[i]
            cost += time.perf_counter() - start
        else:
            action = env.baseline(opts)
        if env.record and action[0] >= 0:
            feasible = {i for i, _ in opts}
            best_scores = {}
            for op, value in zip(opts, scores or []):
                best_scores[op[0]] = max(value, best_scores.get(op[0], -math.inf))
            queue = [dict(id=t["id"], feasible=i in feasible, level=t["level"], order=t["order"],
                          remaining=max(0,t["predicted"]-t["served"]),score=best_scores.get(i),sort_burst=env.burst(t))
                     for i,t in enumerate(env.tasks) if t["state"]=="ready"]
            queue.sort(key=lambda r: (-r["score"] if r["score"] is not None else math.inf) if scores is not None else env.queue_key(tasks_by_id[r["id"]]))
        env.step(action, q)
        if env.record and action[0] >= 0:
            env.events[-1]["queue_before"] = queue
        decisions += 1
        if decisions > 40000:
            raise ValueError(
                "Too many scheduling events. Increase quantum or reduce workload size."
            )
    result = env.result()
    result["inference_ms"] = 1000 * cost / max(1, decisions)
    return result


def save(obj, path):
    tmp = path.with_suffix(".tmp")
    torch.save(obj, tmp)
    tmp.replace(path)


def policy_path(mode):
    return STATE / ("policy-preemptive.pt" if mode == "DQN-P" else "policy.pt")


def load_policy(mode="DQN"):
    path = policy_path(mode)
    if not path.exists():
        raise ValueError("Train a DQN policy first")
    obj = torch.load(path, weights_only=True, map_location="cpu")
    net = network()
    net.load_state_dict(obj["net"])
    net.strength = obj.get("strength", 0)
    net.eval()
    return net, obj["version"], obj["predictor"]


def train(folds, predictor, cfg, p, progress, stop):
    mode = p.get("mode", "DQN")
    seed = p["seed"]
    rng = random.Random(seed)
    torch.manual_seed(seed)
    net = network()
    target = network()
    target.load_state_dict(net.state_dict())
    optimizer = torch.optim.AdamW(net.parameters(), lr=p["learning_rate"])
    replay = deque(maxlen=p["buffer"])
    steps = 0
    history = []
    best = -float("inf")
    key = hashlib.sha256(
        json.dumps(
            [
                predictor.meta["version"],
                "fragmentation-v3", mode, cfg,
                {k: v for k, v in p.items() if k not in ("episodes", "resume")},
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()[:16]
    resume = STATE / f"resume-{key}.pt"
    if p["resume"] and resume.exists():
        ck = torch.load(resume, weights_only=True, map_location="cpu")
        net.load_state_dict(ck["net"])
        target.load_state_dict(ck["target"])
        optimizer.load_state_dict(ck["optimizer"])
        steps = ck["steps"]
        history = ck["history"]
        best = ck["best"]
        replay.extend(ck["replay"])
        rng.setstate(ck["rng"])
    old_policy = policy_path(mode)

    def episode(rows, training, epsilon):
        nonlocal steps
        env = Environment(rows, predictor.predict(rows), cfg, mode, False)
        total = 0.0
        losses = []
        qs = []
        while not env.done:
            opts = env.options()
            states = env.encoded(opts)
            values = choices(net, states)
            pick = (
                rng.randrange(len(opts))
                if training and rng.random() < epsilon
                else int(np.argmax(values))
            )
            reward = env.step(opts[pick])
            total += reward
            qs.append(values[pick])
            if not training:
                continue
            nxt = [] if env.done else env.encoded(env.options())
            replay.append((states[pick], reward, nxt))
            steps += 1
            if len(replay) >= p["batch"] and steps % 4 == 0:
                batch = rng.sample(list(replay), p["batch"])
                flat = [s for _, _, nexts in batch for s in nexts]
                nextvals = choices(target, flat) if flat else []
                online = choices(net, flat) if flat else []
                offset = 0
                targets = []
                for _, r, nexts in batch:
                    bestq = nextvals[offset + int(np.argmax(online[offset:offset + len(nexts)]))] if nexts else 0
                    offset += len(nexts)
                    targets.append(r + p["gamma"] * bestq)
                loss = nn.functional.smooth_l1_loss(
                    net(tensor([x[0] for x in batch])).flatten(), tensor(targets)
                )
                optimizer.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(net.parameters(), 2.0)
                optimizer.step()
                losses.append(loss.item())
            if steps % p["target_update"] == 0:
                target.load_state_dict(net.state_dict())
        return (
            total if training else -(env.block_seconds + 0.02 * sum(t["finish"]-t["arrival"] for t in env.subset("completed")) + 0.1 * env.time) / 600,
            float(np.mean(losses)) if losses else None,
            float(np.mean(qs or [0])),
        )

    size = p["window"]
    trainset = folds[2]
    validset = folds[3]
    val_windows = [
        validset[i : i + size] for i in np.linspace(0, max(0, len(validset)-size), 4, dtype=int)
    ]
    # Re-evaluate incumbent under exactly the same validation windows and hardware.
    if old_policy.exists() and torch.load(old_policy, weights_only=True)["net"]["0.weight"].shape[1] == WIDTH:
        inc, _, version = load_policy(mode)
        if version == predictor.meta["version"]:
            current = net.state_dict()
            saved = {k: v.clone() for k, v in current.items()}
            net.load_state_dict(inc.state_dict())
            best = np.mean([episode(w, False, 0)[0] for w in val_windows]).item()
            net.load_state_dict(saved)
    offset = len(history)
    for epoch in range(offset, offset + p["episodes"]):
        if stop.is_set():
            break
        start = time.perf_counter()
        i = rng.randint(0, len(trainset) - size)
        eps = max(p["epsilon_end"], p["epsilon_start"] * p["decay"] ** epoch)
        reward, loss, q = episode(trainset[i : i + size], True, eps)
        validation = float(np.mean([episode(w, False, 0)[0] for w in val_windows]))
        entry = dict(
            episode=epoch + 1,
            reward=reward,
            validation_reward=validation,
            td_loss=loss,
            q=q,
            epsilon=eps,
            replay_size=len(replay),
            seconds=time.perf_counter() - start,
        )
        history.append(entry)
        if validation > best or not old_policy.exists():
            best = validation
            save(
                dict(
                    net=net.state_dict(),
                    version=str(time.time_ns()),
                    predictor=predictor.meta["version"],
                ),
                old_policy,
            )
        save(
            dict(
                net=net.state_dict(),
                target=target.state_dict(),
                optimizer=optimizer.state_dict(),
                replay=list(replay),
                rng=rng.getstate(),
                history=history,
                steps=steps,
                best=best,
            ),
            resume,
        )
        path = STATE / ("training-preemptive.json" if mode == "DQN-P" else "training.json")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(history=history, parameters=p, config=cfg)))
        tmp.replace(path)
        progress(list(history))
    if history and not stop.is_set():
        calibrate(mode, validset, predictor, cfg)
    return history


def calibrate(mode, validset, predictor, cfg):
    """Choose the inference packing weight using only complete validation windows."""
    path = policy_path(mode)
    policy = torch.load(path, weights_only=True)
    net, _, _ = load_policy(mode)
    windows = [validset[i:i+32] for i in range(0,len(validset)-31,32)]
    cache = [(w,predictor.predict(w)) for w in windows]
    candidates = []
    for strength in (0, 0.5, 2, 8, 32):
        net.strength = strength
        metrics = [execute(Environment(w, pred, cfg, mode, False), net)["metrics"] for w,pred in cache]
        blocked = sum(m["fragmentation_task_seconds"] for m in metrics)
        gpu = float(np.mean([m["gpu_pct"] for m in metrics]))
        candidates.append(dict(strength=strength, blocked=blocked, gpu=gpu))
    base = candidates[0]
    # First retain policies within one absolute GPU allocation point of pure DQN.
    eligible = [c for c in candidates if c["gpu"] >= base["gpu"]-1]
    chosen = min(eligible, key=lambda c: (c["blocked"], -c["gpu"]))
    policy.update(strength=chosen["strength"], validation_grid=candidates, version=str(time.time_ns()))
    save(policy, path)
