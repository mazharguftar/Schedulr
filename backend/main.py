"""Single-process local research application. REST owns experiments, WebSocket streams replay cursors."""

import asyncio
import csv
import math
import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from fastapi import (
    FastAPI,
    File,
    UploadFile,
    HTTPException,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from lab.data import records, splits, TRACE, STATE, NODE_FILE, ROOT
from lab.predict import Predictor, COHORTS
from lab.config import Run, Predict, Learn, Boost
from lab.environment import Environment, ALGORITHMS
from lab.agent import execute, train, load_policy

app = FastAPI(title="Schedulr", version="2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
rows, summary = records(TRACE.read_bytes())
folds = splits(rows)
from lab.fleet import typed,HOSTS,topology
folds=[typed(f) for f in folds]
typed_test=folds[-1]
from lab.paper import trace as paper_trace
source_pods={r["id"]:r for r in rows if r["observed"] is not None}
paper_burst=[]
for request in paper_trace(True):
    original=source_pods.get(request["name"])
    if original is None:continue
    # Preserve paper arrival order and original observed pod lifetime.
    paper_burst.append(dict(original,id=request["id"],arrival=request["arrival"],cpu=request["cpu"],
        mem=request["ram"],ng=math.ceil(request["gpu"]),share=1000*min(1,request["gpu"]),
        spec={0:"V100M16",1:"T4"}.get(request["spec"],""),
        deadline_after={"LS":300,"Burstable":900}.get(original["qos"],3600)))

mix=[]
for accept in (lambda t:t['ng']==0,lambda t:t['ng']>0 and not t['spec'],lambda t:t['ng']>0 and t['spec']):
    mix.extend([t for t in typed_test if accept(t)][:4])
mix.sort(key=lambda t:t['arrival'])
model = Predictor()
dbfile = STATE / "experiments.sqlite"


def db(query, args=(), read=False):
    with sqlite3.connect(dbfile, timeout=30) as conn:
        cur = conn.execute(query, args)
        if read:
            return cur.fetchall()


db(
    "CREATE TABLE IF NOT EXISTS workloads(id TEXT PRIMARY KEY,name TEXT,data TEXT,summary TEXT)"
)
db("CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,created REAL,data TEXT)")
guard = threading.Lock()
stop = threading.Event()
job = {"state": "idle", "history": []}
if (STATE / "training.json").exists():
    job.update(json.loads((STATE / "training.json").read_text()))


def dataset(key):
    if key=="paper-burst":return paper_burst
    if key=="trace-mix":return mix
    if key=="alibaba-typed":return typed_test
    if key == "alibaba-test":
        return folds[-1]
    if key == "alibaba-default":
        return rows
    result = db("SELECT data FROM workloads WHERE id=?", (key,), True)
    if not result:
        raise HTTPException(404, "Unknown workload")
    return json.loads(result[0][0])


@app.exception_handler(ValueError)
async def invalid(req, exc):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/api/health")
def health():
    return dict(status="ok", version="2.0")


@app.get("/api/algorithms")
def algorithms():
    return {"algorithms": ALGORITHMS}


@app.get("/api/nodes")
def nodes():
    with NODE_FILE.open() as f:
        return list(csv.DictReader(f))


@app.get("/api/workloads")
def workloads():
    return [
        dict(id="paper-burst",name="Paper arrivals · observed pod lifetimes · scenario SLAs",count=len(paper_burst)),
        dict(id="trace-mix",name="Trace subset · 4 CPU / 4 generic GPU / 4 typed GPU",count=len(mix)),
        dict(id="alibaba-typed",name="Alibaba · held-out GPU type requests (gpuspec33)",count=len(typed_test)),
        dict(id="alibaba-test", name="Alibaba · held-out test", count=len(folds[-1])),
        dict(id="alibaba-default", name="Alibaba · full trace", count=len(rows)),
    ] + [
        dict(id=k, name=n, count=json.loads(s)["valid"])
        for k, n, s in db("SELECT id,name,summary FROM workloads", read=True)
    ]


@app.get("/api/workloads/default")
def default():
    return dict(**summary, preview=rows[:20], workload_id="alibaba-default")


@app.get("/api/workloads/{key}/tasks")
def tasks(key: str, offset: int = 0, search: str = "", resource: str = "all"):
    selected = [
        t
        for t in dataset(key)
        if search.lower() in t["id"].lower()
        and COHORTS.get(resource, COHORTS["all"])(t)
    ]
    return dict(
        total=len(selected), rows=selected[max(0, offset) : max(0, offset) + 50]
    )


@app.post("/api/workloads/upload")
async def upload(file: UploadFile = File(...)):
    content = await file.read(12 * 1024**2 + 1)
    if len(content) > 12 * 1024**2:
        raise HTTPException(413, "File limit is 12 MiB")
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(415, "Choose a CSV file")
    try:
        items, stats = records(content)
    except (UnicodeError, csv.Error) as exc:
        raise HTTPException(422, str(exc))
    key = uuid.uuid4().hex
    db(
        "INSERT INTO workloads VALUES(?,?,?,?)",
        (key, file.filename, json.dumps(items), json.dumps(stats)),
    )
    return dict(workload_id=key, **stats)


@app.get("/api/prediction/models")
def models():
    return dict(
        **model.meta, cohorts=list(model.models), fold_sizes=list(map(len, folds))
    )


@app.post("/api/prediction/train")
def train_model(p: Boost):
    if not guard.acquire(False):
        raise HTTPException(409, "A training job is already running")
    try:
        return model.train(folds, p.model_dump())
    finally:
        guard.release()


@app.post("/api/prediction/upload")
@app.post("/api/prediction")
def predict(p: Predict):
    start = time.perf_counter()
    items = dataset(p.workload_id)
    eligible = [t for t in items if COHORTS[p.cohort](t)]
    pred = model.predict(eligible, p.cohort) if eligible else []
    return dict(
        version=model.meta.get("version"),
        skipped=len(items) - len(eligible),
        seconds=time.perf_counter() - start,
        rows=[
            dict(task=t["id"], gpu_count=t["ng"], gpu_type=t["spec"] or ("Any GPU" if t["ng"] else "CPU only"), predicted_seconds=y, observed_seconds=t["observed"])
            for t, y in zip(eligible, pred)
        ],
    )


@app.get("/api/dqn/status")
def status(mode: str = "DQN"):
    if mode not in ("DQN", "DQN-P"):
        raise ValueError("Unknown DQN mode")
    from lab.agent import policy_path
    saved = policy_path(mode)
    ready = saved.exists() and load_policy(mode)[2] == model.meta.get("version")
    snapshot = dict(job)
    if snapshot.get("parameters", {}).get("mode", "DQN") != mode:
        path = STATE / ("training-preemptive.json" if mode == "DQN-P" else "training.json")
        snapshot = json.loads(path.read_text()) if path.exists() else {}
        snapshot["state"] = "idle"
    return dict(snapshot, ready=ready, busy=guard.locked())


@app.post("/api/dqn/train")
def start_training(p: Learn):
    if not model.models:
        raise HTTPException(409, "Train LightGBM first")
    if not guard.acquire(False):
        raise HTTPException(409, "A training job is already running")
    args = p.model_dump()
    cfg = args.pop("hardware")
    job.update(state="training", error=None, parameters=args, history=[])
    stop.clear()

    def work():
        try:
            train(folds, model, cfg, args, lambda h: job.update(history=h), stop)
            job.update(state="stopped" if stop.is_set() else "finished")
        except Exception as exc:
            job.update(state="error", error=str(exc))
        finally:
            guard.release()

    threading.Thread(target=work, daemon=True).start()
    return {"state": "training"}


@app.post("/api/dqn/stop")
def stop_train():
    stop.set()
    return {"state": "stop requested"}


def experiment(p, algos):
    start = time.time()
    items = dataset(p.workload_id)[p.offset : p.offset + p.task_limit]
    if not items:
        raise ValueError("Workload window is empty")
    algos = list(dict.fromkeys(algos))
    if not algos or set(algos) - set(ALGORITHMS):
        raise ValueError("Select a supported algorithm")
    cfg = p.hardware.model_dump()
    from lab.predict import LOCK

    with LOCK:
        predictions = model.predict(items)
        version = model.meta["version"]
    networks, policy = {}, {}
    for mode in ("DQN", "DQN-P"):
        if mode in algos:
            networks[mode], policy[mode], linked = load_policy(mode)
            if linked != version:
                raise ValueError(f"Retrain {mode} for the new predictor version")
    output = [
        execute(Environment(items, predictions, cfg, a), networks.get(a))
        for a in algos
    ]
    best = sorted(
        output,
        key=lambda r: (
            -r["metrics"]["completed"],
            r["metrics"]["waiting"]
            if r["metrics"]["waiting"] is not None
            else float("inf"),
            r["metrics"]["fragmentation_pct"],
        ),
    )
    target = best[0]["metrics"]
    winners = [
        r["algorithm"]
        for r in best
        if all(
            r["metrics"][k] == target[k]
            for k in ["completed", "waiting", "fragmentation_pct"]
        )
    ]
    result = dict(
        id=uuid.uuid4().hex,
        created=start,
        finished=time.time(),
        config=p.model_dump(),
        algorithms=algos,
        model=version,
        policy=policy,
        results=output,
        recommended=winners,
        prediction_audit=dict(scored=sum(t['observed'] is not None for t in items),
            mae_seconds=(sum(abs(y-t['observed']) for t,y in zip(items,predictions) if t['observed'] is not None)/sum(t['observed'] is not None for t in items)) if any(t['observed'] is not None for t in items) else None),
    )
    db(
        "INSERT INTO runs VALUES(?,?,?)",
        (result["id"], start, json.dumps(result, allow_nan=False)),
    )
    return result


@app.post("/api/simulations/run")
def run(p: Run):
    return experiment(p, [p.algorithm])


@app.post("/api/simulations/compare")
def compare(p: Run):
    return experiment(p, p.algorithms)


@app.get("/api/reports")
def reports():
    return [
        dict(id=k, created=d, algorithms=json.loads(a))
        for k, d, a in db(
            "SELECT id,created,json_extract(data,'$.algorithms') FROM runs ORDER BY created DESC LIMIT 100",
            read=True,
        )
    ]


@app.get("/api/benchmark")
def benchmark_report():
    path = STATE / "evaluation.json"
    if not path.exists():
        return {}
    report = json.loads(path.read_text())
    study = STATE / "seed-study.json"
    if study.exists():
        report["seed_study"] = json.loads(study.read_text())
    return report


@app.get("/api/reports/{key}")
def report(key: str):
    result = db("SELECT data FROM runs WHERE id=?", (key,), True)
    if not result:
        raise HTTPException(404, "Unknown experiment")
    return json.loads(result[0][0])


@app.websocket("/api/live/{key}/{algorithm}")
async def live(ws: WebSocket, key: str, algorithm: str):
    await ws.accept()
    try:
        data = report(key)
        r = next(x for x in data["results"] if x["algorithm"] == algorithm)
        frames = r["frames"]
        if not frames:
            await ws.send_json(dict(done=True, index=-1))
            return
        idx = max(0, min(len(frames) - 1, int(ws.query_params.get("cursor", 0))))
        speed = 1.0
        playing = False
        while True:
            await ws.send_json(
                dict(index=idx, total=len(frames), frame=frames[idx], playing=playing)
            )
            try:
                msg = await asyncio.wait_for(
                    ws.receive_json(), timeout=0.7 / speed if playing else None
                )
                command = msg.get("command")
                if command == "play":
                    if idx == len(frames) - 1:
                        idx = 0
                    playing = idx < len(frames) - 1
                if command == "pause":
                    playing = False
                if command in ("reset", "stop"):
                    idx = 0
                    playing = False
                if command == "step":
                    idx = min(len(frames) - 1, idx + 1)
                    playing = False
                if command == "seek":
                    idx = min(len(frames) - 1, max(0, int(msg["index"])))
                    playing = False
                if command == "speed":
                    speed = min(10, max(0.5, float(msg["speed"])))
            except asyncio.TimeoutError:
                idx = min(len(frames) - 1, idx + 1)
                playing = idx < len(frames) - 1
    except (WebSocketDisconnect, RuntimeError):
        pass
    except (ValueError, KeyError, StopIteration, HTTPException):
        await ws.close(code=1008)
    finally:
        try:
            await ws.close()
        except RuntimeError:
            pass


from lab.paper import DATA as PAPER_DATA, Scenario, run as run_paper
from fastapi.responses import FileResponse


@app.get("/api/paper/benchmark.csv")
def paper_benchmark():
    path = PAPER_DATA / "heldout.csv"
    if not path.exists():
        raise HTTPException(404, "Run paper_benchmark.py to generate the benchmark")
    return FileResponse(path, media_type="text/csv", filename="ma-lhto-heldout.csv")


@app.post("/api/paper/run")
def paper_experiment(p: Scenario):
    return run_paper(p)


def scale_size(devices):
    if devices not in (20,25,30,1000):
        raise HTTPException(422,"Choose 20, 25, 30 or 1,000 devices.")
    return devices

@app.get("/api/paper/scale/{devices}")
def scale_result(devices:int):
    return FileResponse(PAPER_DATA/"scale"/f"{scale_size(devices)}.json",media_type="application/json")

scale_lock=threading.Lock()

@app.post("/api/paper/scale/{devices}")
def repeat_scale(devices:int):
    from paper_scale import experiment
    size=scale_size(devices)
    if not scale_lock.acquire(blocking=False):
        raise HTTPException(409,"A scale experiment is already running.")
    try:
        return experiment(size)
    finally:
        scale_lock.release()


dist = ROOT / "frontend/dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
