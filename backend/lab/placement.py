"""FIFO backfill with a local, workload-weighted GPU fragmentation gradient."""
from functools import lru_cache
from collections import Counter
from .data import TRACE, records, splits
from .fleet import typed


@lru_cache(maxsize=1)
def demand_profile():
    training = [t for t in typed(splits(records(TRACE.read_bytes())[0])[0]) if t["ng"]]
    # Fixed systematic sample of historical GPU requests; no replay-window labels.
    size = min(64, len(training))
    sample = [training[i*len(training)//size] for i in range(size)]
    return Counter((t["cpu"], t["mem"], t["ng"], t["share"], t["spec"]) for t in sample)


def expected_stranded(model, free, cpu, mem):
    total = sum(free)
    cost = 0
    for (cores, ram, count, share, spec), frequency in demand_profile().items():
        if spec and model not in spec.split("|"):
            continue
        fitting = [v for v in free if v >= share]
        unusable = total if cores > cpu or ram > mem or len(fitting) < count else total-sum(fitting)
        cost += frequency*unusable
    return cost


def placement(env, options):
    feasible = [o for o in options if o[0] >= 0]
    if not feasible:
        return (-1, ())
    idx = min((i for i, _ in feasible), key=lambda i: env.tasks[i]["order"])
    task = env.tasks[idx]
    capacity, free = env.capacity(), env.resources()[2]
    candidates = [op for op in feasible if op[0]==idx]
    if len(candidates)==1:
        return candidates[0]

    def gradient(op):
        devices = op[1]
        node = next(n for n in env.nodes if devices[0] in n["gpu"])
        # Custom configurations can contain multiple device types on one host.
        cpu, mem = capacity[node["id"]]
        change = 0
        for model in {env.cfg["devices"][j] for j in node["gpu"]}:
            group = [j for j in node["gpu"] if env.cfg["devices"][j]==model]
            before = [free[j] for j in group]
            after = [free[j]-(task["share"] if j in devices else 0) for j in group]
            change += expected_stranded(model, after, cpu-task["cpu"], mem-task["mem"])-expected_stranded(model,before,cpu,mem)
        return change, devices
    return min(candidates, key=gradient)
