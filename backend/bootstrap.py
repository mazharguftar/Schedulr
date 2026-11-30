"""Train on chronological folds, select on validation and score paired test windows."""
import json
import csv
from threading import Event
import numpy as np
from lab.data import records, splits, TRACE, STATE
from lab.predict import Predictor
from lab.config import Learn, Hardware
from lab.fleet import HOSTS, typed
from lab.agent import train, load_policy, execute
from lab.environment import Environment, ALGORITHMS


def benchmark(folds, model, cfg):
    policies = {mode: load_policy(mode) for mode in ("DQN", "DQN-P")}
    test = folds[-1]
    windows = []
    for start in range(0, len(test), 32):
        rows = test[start:start + 32]
        predictions = model.predict(rows)
        scores = {}
        for algorithm in ALGORITHMS:
            net = policies[algorithm][0] if algorithm in policies else None
            scores[algorithm] = execute(Environment(rows, predictions, cfg, algorithm, False), net)["metrics"]
        windows.append(dict(offset=start, tasks=[t["id"] for t in rows], results=scores))
    metrics = ("fragmentation_task_seconds", "gpu_pct", "cpu_pct", "completed", "failed")
    with (STATE / "paired-windows.csv").open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["offset", "size", "algorithm", *metrics])
        for w in windows:
            for a, m in w["results"].items():
                writer.writerow([w["offset"], len(w["tasks"]), a, *[m[k] for k in metrics]])
    reference = np.median([r["observed"] for r in folds[0]])
    report = dict(folds=list(map(len, folds)), hardware=cfg, predictor=model.meta["version"],
                  policies={k:v[1] for k,v in policies.items()}, windows=windows,
                  prediction=model.meta["metrics"]["all"]["test"],
                  median_reference_mae=np.mean([abs(t["observed"]-reference) for t in test]))
    (STATE / "evaluation.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    folds = [typed(f) for f in splits(records(TRACE.read_bytes())[0])]
    model = Predictor()
    for leaves, minimum in [(7, 48), (15, 16), (31, 12)]:
        model.train(folds, {"num_leaves": leaves, "min_data_in_leaf": minimum})
    for mode in ("DQN", "DQN-P"):
        args = Learn(mode=mode, hardware=Hardware(hosts=HOSTS), episodes=48,
                     learning_rate=0.0005, gamma=0.98, resume=False).model_dump()
        cfg = args.pop("hardware")
        train(folds, model, cfg, args, lambda h: print(mode, len(h), flush=True), Event())
    benchmark(folds, model, cfg)
