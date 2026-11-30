import unittest
from fastapi.testclient import TestClient
from main import app
from lab.paper import first_block, Scenario, run, trace


class PaperIntegration(unittest.TestCase):
    def test_allocator(self):
        self.assertIsNone(first_block([(2, 4), (6, 8)], 3, 8))
        self.assertEqual(first_block([(2, 4), (6, 8)], 2, 8), 0)

    def test_paper_fallback(self):
        t = next(t for t in trace() if t["arrival"] == 260 and t["gpu"])
        result = run(
            Scenario(
                slot=260,
                count=24,
                memory_requests={t["id"]: 20000},
                cpu_alternatives={t["id"]: 3},
            )
        )
        modes = {r["mode"]: r for r in result["modes"]}

        def task(mode):
            return next(r for r in modes[mode]["decisions"] if r["task"] == t["id"])

        self.assertNotEqual(task("Paper")["status"], "Completed")
        self.assertTrue(task("Deadline + memory")["cpu_fallback"])
        self.assertAlmostEqual(task("Deadline + memory")["service_slots"], 3)

    def test_queue_explanation(self):
        c = TestClient(app)
        csv = b"name,cpu_milli,num_gpu,gpu_milli,duration_seconds,deadline_seconds\na,1000,0,0,3,30\nb,1000,0,0,2,5"
        wid = c.post(
            "/api/workloads/upload", files={"file": ("tasks.csv", csv)}
        ).json()["workload_id"]
        res = c.post(
            "/api/simulations/run", json={"workload_id": wid, "algorithm": "EDF"}
        ).json()["results"][0]
        dispatch = next(e for e in res["events"] if e["kind"] == "dispatch")
        self.assertEqual(dispatch["task"], "b")
        self.assertEqual({r["id"] for r in dispatch["queue_before"]}, {"a", "b"})
        self.assertEqual(res["metrics"]["deadlines_scored"], 2)

    def test_edf_actor_orders_one_arrival_batch(self):
        rows = [t for t in trace(True) if t["arrival"] == 260][:3]
        urgent = rows[2]["id"]
        modes = run(Scenario(full_test=True, slot=260, count=3, deadlines={urgent:1}))["modes"]
        decisions = next(m["decisions"] for m in modes if m["mode"]=="EDF + MA-LHTO")
        self.assertEqual(decisions[0]["task"], urgent)
        self.assertEqual([d["ready_in_batch"] for d in decisions], [3,2,1])
