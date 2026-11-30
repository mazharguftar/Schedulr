"""LightGBM regressors for observed scheduled-to-deletion time, in seconds."""

import json
import time
from threading import RLock
import lightgbm as lgb
import numpy as np
from .data import STATE, features

COHORTS = {
    "all": lambda t: True,
    "cpu": lambda t: t["ng"] == 0,
    "gpu": lambda t: t["ng"] > 0,
    "sharing": lambda t: t["ng"] == 1 and t["share"] < 1000,
    "combined": lambda t: t["ng"] and t["cpu"] > 0,
}
LOCK = RLock()


def scores(actual, pred):
    a = np.asarray(actual)
    e = np.asarray(pred) - a
    return dict(
        n=len(a),
        mae=float(abs(e).mean()),
        rmse=float(np.sqrt((e**2).mean())),
        r2=float(1 - (e**2).sum() / ((a - a.mean()) ** 2).sum())
        if a.var() > 0
        else None,
    )


class Predictor:
    def __init__(self):
        self.models = {}
        self.meta = {}
        self.load()

    def load(self):
        path = STATE / "lightgbm.json"
        if path.exists():
            blob = json.loads(path.read_text())
            self.models = {
                k: lgb.Booster(model_str=v) for k, v in blob["trees"].items()
            }
            self.meta = blob["meta"]

    def train(self, folds, params=None):
        options = dict(
            objective="regression_l1",
            learning_rate=0.045,
            num_leaves=15,
            min_data_in_leaf=24,
            lambda_l2=2.0,
            verbosity=-1,
            num_threads=1,
            seed=42,
            force_col_wise=True,
        )
        options.update(params or {})
        with LOCK:
            old = self.meta.get("metrics", {})
            trees = {k: v.model_to_string() for k, v in self.models.items()}
            metrics = dict(old)
            changed = False
            for name, accept in COHORTS.items():
                subsets = [
                    [t for t in f if accept(t)] for f in (folds[0], folds[1], folds[4])
                ]
                if min(map(len, subsets)) < 5:
                    continue

                def xy(rows):
                    return np.asarray([features(t) for t in rows]), np.array(
                        [t["observed"] for t in rows]
                    )

                x, y = xy(subsets[0])
                vx, vy = xy(subsets[1])
                train = lgb.Dataset(x, label=np.log1p(y))
                val = lgb.Dataset(vx, label=np.log1p(vy), reference=train)
                model = lgb.train(
                    dict(options, metric="None"),
                    train,
                    300,
                    valid_sets=[val],
                    feval=lambda pred, data: ("seconds_mae", float(np.abs(np.expm1(pred)-np.expm1(data.get_label())).mean()), False),
                    callbacks=[lgb.early_stopping(22, verbose=False)],
                )
                report = {}
                for label, group in zip(["train", "validation", "test"], subsets):
                    X, Y = xy(group)
                    report[label] = scores(
                        Y, np.maximum(1, np.expm1(model.predict(X, num_threads=1)))
                    )
                if (
                    name in old
                    and old[name]["validation"]["mae"] <= report["validation"]["mae"]
                ):
                    continue
                report["iterations"] = model.best_iteration
                metrics[name] = report
                trees[name] = model.model_to_string()
                changed = True
            if changed:
                meta = dict(
                    version=time.time_ns().__str__(),
                    target="deletion_time - scheduled_time (seconds)",
                    metrics=metrics,
                )
                path = STATE / "lightgbm.json"
                temp = path.with_suffix(".tmp")
                temp.write_text(json.dumps(dict(trees=trees, meta=meta)))
                temp.replace(path)
                self.load()
            return self.meta

    def predict(self, rows, cohort="all"):
        with LOCK:
            if cohort not in self.models:
                raise ValueError("Train the requested LightGBM model first")
            if not all(COHORTS[cohort](t) for t in rows):
                raise ValueError("Selected cohort does not cover all supplied tasks")
            return np.maximum(
                1,
                np.expm1(
                    self.models[cohort].predict(
                        np.asarray([features(t)[:self.models[cohort].num_feature()] for t in rows]), num_threads=1
                    )
                ),
            ).tolist()
