"""Evaluate the packaged MA-LHTO policies on disjoint held-out trace windows."""
import csv
from lab.paper import DATA, Scenario, run

def benchmark():
    rows = []
    for slot in range(240, 300, 2):
        report = run(Scenario(slot=slot, count=48))
        for result in report["modes"]:
            rows.append(dict(slot=slot, checkpoint=report["checkpoint_sha256"],
                             **{k:v for k,v in result.items() if k!="decisions"}))
    with (DATA / "heldout.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, rows[0])
        writer.writeheader()
        writer.writerows(rows)

if __name__ == "__main__":
    benchmark()
