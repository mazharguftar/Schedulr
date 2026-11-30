import os
import shutil
import tempfile
import unittest
from pathlib import Path

state = tempfile.TemporaryDirectory()
os.environ["SCHEDULR_STATE"] = state.name
for file in (Path(__file__).resolve().parents[2] / "data/checkpoints").glob("*"):
    if file.suffix in (".json", ".pt"):
        shutil.copy(file, state.name)
from fastapi.testclient import TestClient
from main import app, status
from lab.environment import Environment
from lab.config import Hardware
from lab.data import records
from lab.predict import Predictor


class Pipeline(unittest.TestCase):
    c = TestClient(app)

    def test_routes(self):
        for path in [
            "health",
            "algorithms",
            "nodes",
            "workloads",
            "workloads/default",
            "workloads/alibaba-test/tasks",
            "dqn/status",
            "prediction/models",
            "reports",
        ]:
            self.assertEqual(self.c.get("/api/" + path).status_code, 200, path)
        csv = b"name,cpu_milli,num_gpu,gpu_milli,creation_time,scheduled_time,deletion_time\na,1000,1,600,0,2,12\nb,1000,1,600,0,2,12\nc,1000,1,500,0,2,14\noops,x,0,0,0,0,1\n"
        up = self.c.post(
            "/api/workloads/upload", files={"file": ("lab.csv", csv)}
        ).json()
        self.assertEqual((up["valid"], up["invalid"]), (3, 1))
        key = up["workload_id"]
        p = self.c.post("/api/prediction", json={"workload_id": key}).json()
        self.assertEqual(p["rows"][0]["observed_seconds"], 10)
        self.assertGreater(p["rows"][0]["predicted_seconds"], 0)
        self.assertEqual(Predictor().meta["version"], p["version"])
        res = self.c.post(
            "/api/simulations/compare",
            json={
                "workload_id": key,
                "algorithms": [
                    "DQN",
                    "DQN-P",
                    "MLFQ",
                    "LOOKAHEAD",
                    "SRTF",
                    "FCFS",
                    "RR",
                    "SJF",
                    "PRIORITY",
                ],
            },
        )
        self.assertEqual(res.status_code, 200, res.text[:200])
        d = res.json()
        for r in d["results"]:
            self.assertEqual(r["metrics"]["completed"], 3)
            for f in r["frames"]:
                self.assertTrue(all(0 <= v <= 1000 for v in f["gpu_free"]))
        self.assertEqual(self.c.get("/api/reports/" + d["id"]).json()["id"], d["id"])
        with self.c.websocket_connect("/api/live/" + d["id"] + "/DQN") as ws:
            self.assertEqual(ws.receive_json()["index"], 0)
            ws.send_json({"command": "step"})
            self.assertEqual(ws.receive_json()["index"], 1)

    def test_arrival_preemption_retains_service(self):
        rows, _ = records(b"name,cpu_milli,num_gpu,gpu_milli,creation_time,duration_seconds\na,1000,1,1000,0,10\nb,1000,1,1000,2,3")
        cfg = Hardware(devices=["T4"]).model_dump()
        for mode in ("DQN-P", "DQN"):
            env = Environment(rows, [8, 5], cfg, mode)
            env.step((0, (0,)), 0.5)
            env.step((-1, ()))
            if mode == "DQN-P":
                self.assertEqual(env.tasks[0]["remaining"], 8)
                env.step((1, (0,)), 0.7)
            else:
                self.assertEqual(env.tasks[0]["state"], "running")
            while not env.done:
                env.step(env.baseline(env.options()))
            self.assertEqual([t["served"] for t in env.tasks], [10, 3])
            self.assertEqual(env.time, 13)

    def test_strict_order_and_backfill(self):
        rows, _ = records(b"name,cpu_milli,num_gpu,gpu_milli,duration_seconds\na,1000,1,600,10\nb,1000,1,800,3\nc,1000,1,200,2")
        for strict, expected in ((True, -1), (False, 2)):
            cfg = Hardware(devices=["T4"], strict_order=strict).model_dump()
            env = Environment(rows, [8,5,2], cfg, "FCFS")
            env.step(env.baseline(env.options()))
            self.assertEqual(env.baseline(env.options())[0], expected)

    def test_invalid(self):
        for name, content in [
            ("x.csv", b""),
            ("x.csv", b"\xff"),
            ("x.csv", b"name,cpu\na,1"),
            ("x.txt", b"hello"),
        ]:
            self.assertGreaterEqual(
                self.c.post(
                    "/api/workloads/upload", files={"file": (name, content)}
                ).status_code,
                400,
            )
        self.assertEqual(
            self.c.post(
                "/api/simulations/run", json={"algorithm": "wrong"}
            ).status_code,
            422,
        )
        self.assertEqual(
            self.c.post("/api/prediction", json={"workload_id": "missing"}).status_code,
            404,
        )
        raw = records(b"name,cpu_milli,num_gpu,gpu_milli\na,2000,1,700")[0]
        env = Environment(raw, [3], Hardware().model_dump(), "DQN")
        with self.assertRaises(ValueError):
            env.step((0, (9,)))

    def test_train_resume(self):
        import time

        for _ in range(2):
            resp = self.c.post("/api/dqn/train", json={"episodes": 1, "window": 5})
            self.assertEqual(resp.status_code, 200)
            for _ in range(300):
                if status()["state"] != "training":
                    break
                time.sleep(0.05)
            self.assertEqual(status()["state"], "finished", status().get("error"))
        self.assertEqual(len(status()["history"]), 2)
        self.assertEqual(self.c.post("/api/dqn/stop").status_code, 200)
        self.assertEqual(self.c.post("/api/prediction/train", json={}).status_code, 200)
