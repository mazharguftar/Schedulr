"""Repeat the frozen scheduling protocol with two additional training seeds."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Event

from bootstrap import benchmark
from lab.agent import train
from lab.config import Learn, Hardware
from lab.data import STATE, TRACE, records, splits
from lab.fleet import HOSTS, typed
from lab.predict import Predictor


def replicate(seed):
    folds = [typed(f) for f in splits(records(TRACE.read_bytes())[0])]
    model = Predictor()
    for mode in ("DQN", "DQN-P"):
        params = Learn(mode=mode, hardware=Hardware(hosts=HOSTS), episodes=48, seed=seed,
                       learning_rate=0.0005, gamma=0.98, resume=False).model_dump()
        hardware = params.pop("hardware")
        train(folds, model, hardware, params, lambda history: None, Event())
    benchmark(folds, model, hardware)


def summarize(path):
    report = json.loads(path.read_text())
    summary = {}
    for mode in ("FCFS", "RR", "DQN", "DQN-P"):
        results = [window["results"][mode] for window in report["windows"]]
        summary[mode] = dict(blocked_task_seconds=sum(m["fragmentation_task_seconds"] for m in results),
                             mean_gpu_pct=sum(m["gpu_pct"] for m in results)/len(results))
    return summary


if __name__ == "__main__":
    if len(sys.argv) > 1:
        replicate(int(sys.argv[1]))
    else:
        primary = json.loads((STATE / "training.json").read_text())["parameters"]["seed"]
        summary = {primary: summarize(STATE / "evaluation.json")}
        with tempfile.TemporaryDirectory() as temporary:
            workers = []
            for seed in (17, 73):
                path = Path(temporary) / str(seed)
                path.mkdir()
                shutil.copy(STATE / "lightgbm.json", path)
                proc = subprocess.Popen([sys.executable, __file__, str(seed)],
                                        env=dict(os.environ, SCHEDULR_STATE=str(path)))
                workers.append((seed, path, proc))
            for seed, path, proc in workers:
                if proc.wait():
                    raise RuntimeError(f"Training seed {seed} failed")
                summary[seed] = summarize(path / "evaluation.json")
        (STATE / "seed-study.json").write_text(json.dumps(summary, indent=2))
