import json
import unittest
from fastapi.testclient import TestClient
from main import app
from lab.paper import DATA

class ScaleExperiment(unittest.TestCase):
    def test_archived_results(self):
        for size in (20,25,30,1000):
            result=TestClient(app).get(f'/api/paper/scale/{size}').json()
            for mode in result['modes']:
                self.assertEqual(mode['completed']+mode['rejected'],result['requests'])
                self.assertGreaterEqual(len(mode['timeline']),300)
                self.assertGreaterEqual(mode['timeline'][-1]['second'],mode['makespan'])
                for field in ('gpu_allocation','cpu_allocation','ram_allocation','paper_fragment'):
                    self.assertAlmostEqual(mode['timeline'][-1][field],0,places=6)
                for sample in mode['timeline']:
                    total=sum(p['gpu_count']*p['per_gpu'] for p in sample['paper_pools'])
                    self.assertAlmostEqual(sample['paper_fragment'],100*total/1500)
                    for field in ('gpu_allocation','cpu_allocation','ram_allocation','paper_fragment'):
                        self.assertTrue(-1e-7<=sample[field]<=100+1e-7)
                self.assertTrue(all(d['ready_before']>=1 for d in mode['dispatches']))
                self.assertEqual(mode['timeline'][-1]['submitted'],result['requests'])
                self.assertEqual(mode['completion_curve'][-1]['completed'],mode['completed'])
                self.assertAlmostEqual(mode['completion_curve'][-1]['delay'],mode['mean_delay'])
                self.assertTrue(all(0<=s['fragment']<=100 for s in mode['timeline']))

    def test_repeat_released_trace(self):
        response=TestClient(app).post('/api/paper/scale/20')
        self.assertEqual(response.status_code,200)
        actual=response.json()
        expected=json.loads((DATA/'scale/20.json').read_text())
        self.assertEqual(actual,expected)
