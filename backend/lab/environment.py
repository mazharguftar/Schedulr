"""Event-driven simultaneous CPU, host RAM and per-device GPU-share allocation."""

from .fleet import topology
import math
from collections import Counter

ALGORITHMS = ["FCFS", "SJF", "SRTF", "PRIORITY", "RR", "MLFQ", "LOOKAHEAD", "FGD-local", "DQN", "DQN-P", "EDF", "LLF"]
WIDTH = 20


class Environment:
    def __init__(self, rows, predictions, cfg, algorithm, record=True):
        self.cfg = cfg
        self.algorithm = algorithm
        self.time = 0.0
        self.record = record
        self.nodes = topology(cfg['hosts'])[0] if cfg.get('hosts') else [dict(id='custom',cpu=cfg['cpu'],memory=cfg['memory'],gpu=list(range(len(cfg['devices']))))]
        self.block_seconds=0.;self.block_ids=set()
        self.peak_cpu = self.peak_gpu = self.peak_ram = 0.0
        self.peak_queue = 0
        self.events = []
        self.frames = []
        self.segments = []
        self.cpu_area = self.gpu_area = self.frag_area = 0.0
        self.tasks = []
        self.serial = 0
        origin = min(t["arrival"] for t in rows)
        for t, p in zip(rows, predictions, strict=True):
            service = t["service"] if t["service"] is not None else p
            level = {"LS": 0, "Burstable": 1, "BE": 2}.get(t["qos"], 1)
            self.tasks.append(
                dict(
                    t,
                    arrival=t["arrival"] - origin,
                    deadline=(t["arrival"]-origin+t["deadline_after"]) if t.get("deadline_after") is not None else None,
                    predicted=p,
                    remaining=service,
                    service=service,
                    source="prediction scenario"
                    if t["service"] is None
                    else "trace / provided duration",
                    served=0.0,
                    level=level,
                    priority=level,
                    state="pending",
                    first=None,
                    finish=None,
                    ready_since=0.0,
                    order=0,
                    devices=[],
                    slice_left=0.0,
                    start=None,
                )
            )
        self.arrive()

    def log(self, kind, t=None, **more):
        if self.record:
            self.events.append(
                dict(
                    seq=len(self.events),
                    time=self.time,
                    kind=kind,
                    task=t["id"] if t else None,
                    **more,
                )
            )

    def subset(self, state):
        return [t for t in self.tasks if t["state"] == state]

    def ready(self, t):
        self.serial += 1
        t.update(state="ready", ready_since=self.time, order=self.serial)

    def compatible(self, t):
        return [
            i
            for i, m in enumerate(self.cfg["devices"])
            if not t["spec"] or m in t["spec"].split("|")
        ]

    def capacity(self):
        return {n['id']:[n['cpu']-sum(t['cpu'] for t in self.subset('running') if t['host']==n['id']),n['memory']-sum(t['mem'] for t in self.subset('running') if t['host']==n['id'])] for n in self.nodes}

    def placements(self,t,free,capacity):
        nodes=self.nodes
        if self.cfg.get("balanced"):
            def load(n):
                c,m=capacity[n["id"]]
                return max(1-(c-t["cpu"])/n["cpu"],1-(m-t["mem"])/n["memory"],
                           1-(sum(free[j] for j in n["gpu"])-t["ng"]*t["share"])/(1000*len(n["gpu"])) if n["gpu"] else 0)
            nodes=sorted(nodes,key=load)
        for n in nodes:
            cpu,mem=capacity[n['id']]
            if cpu<t['cpu'] or mem<t['mem']:continue
            devices=[j for j in n['gpu'] if j in self.compatible(t) and free[j]>=t['share']]
            if self.cfg.get('balanced'):devices.sort(key=lambda j:-free[j])
            if t['ng']==0:yield n['id'],()
            elif t['ng']==1:
                for j in devices:yield n['id'],(j,)
            elif len(devices)>=t['ng']:yield n['id'],tuple(devices[:t['ng']])

    def arrive(self):
        for t in self.subset("pending"):
            if t["arrival"] > self.time:
                continue
            self.log("arrival", t, prediction=t["predicted"])
            empty={n['id']:[n['cpu'],n['memory']] for n in self.nodes}
            if not any(self.placements(t,[1000]*len(self.cfg['devices']),empty)):
                t["state"] = "failed"
                self.log("capacity failure", t)
            else:
                self.ready(t)

    def resources(self):
        free = [1000] * len(self.cfg["devices"])
        cpu = self.cfg["cpu"]
        mem = self.cfg["memory"]
        for t in self.subset("running"):
            cpu -= t["cpu"]
            mem -= t["mem"]
            for i in t["devices"]:
                free[i] -= t["share"]
        return cpu, mem, free

    def options(self):
        cpu, mem, free = self.resources()
        capacity=self.capacity()
        opts = []
        for i, t in enumerate(self.tasks):
            if t["state"] != "ready" or t["cpu"] > cpu or t["mem"] > mem:
                continue
            opts.extend((i,dev) for dev in dict.fromkeys(dev for host,dev in self.placements(t,free,capacity)))
        if not opts or (self.algorithm not in ("DQN","DQN-P") and self.subset("running")):
            opts.append((-1, ()))
        return opts

    def encoded(self, opts):
        cpu, mem, free = self.resources()
        ready = self.subset("ready")
        running = self.subset("running")
        levels = Counter(t["level"] for t in ready)
        n = len(self.tasks)
        ctx = [
            cpu / self.cfg["cpu"],
            mem / self.cfg["memory"],
            sum(free) / max(1, 1000 * len(free)),
            max(free, default=0) / 1000,
            *[levels[i] / n for i in range(3)],
            len(running) / n,
        ]
        # Estimate placement impact using only current free capacity and visible requests.
        capacity = self.capacity()
        compatibility = {t["id"]: self.compatible(t) for t in ready if t["ng"] == 1}
        states = []
        for idx, device in opts:
            if idx < 0:
                states.append(ctx + [0.0] * 11 + [1.0])
                continue
            t = self.tasks[idx]
            released = min(
                (
                    max(0, r["predicted"] - r["served"])
                    for r in running
                    if set(r["devices"]).intersection(device)
                ),
                default=0.0,
            )
            host = next(h for h, d in self.placements(t, free, capacity) if d == device)
            after = [v - (t["share"] if j in device else 0) for j,v in enumerate(free)]
            blocked = 0
            for request in ready:
                if request is t or request["ng"] != 1:
                    continue
                eligible = [after[j] for n in self.nodes
                            if capacity[n["id"]][0] - (t["cpu"] if n["id"] == host else 0) >= request["cpu"]
                            and capacity[n["id"]][1] - (t["mem"] if n["id"] == host else 0) >= request["mem"]
                            for j in n["gpu"] if j in compatibility[request["id"]]]
                if max(eligible, default=0) < request["share"] <= sum(eligible):
                    blocked += 1
            states.append(
                ctx
                + [
                    t["cpu"] / self.cfg["cpu"],
                    t["mem"] / self.cfg["memory"],
                    t["ng"] / max(1, len(free)),
                    t["share"] / 1000,
                    t["level"] / 2,
                    math.log1p(max(0, t["predicted"] - t["served"])) / 16,
                    math.log1p(self.time - t["ready_since"]) / 16,
                    min((free[j] - t["share"] for j in device), default=0) / 1000,
                    math.log1p(released) / 16,
                    blocked / max(1, len(ready)-1),
                    int(t["served"] > 0),
                    0.0,
                ]
            )
        return states

    def reserve(self, t, dev):
        """Allow backfill unless it delays a higher-priority single-device request at a predicted release."""
        if len(dev) != 1:
            return False
        j = dev[0]
        free = self.resources()[2][j]
        releases = sorted(
            (max(0, r["predicted"] - r["served"]), r["share"])
            for r in self.subset("running")
            if j in r["devices"]
        )
        for eta, amount in releases:
            before = free
            free += amount
            if eta >= t["predicted"] or eta > self.cfg["lookahead"]:
                break
            if any(
                h["level"] < t["level"]
                and h["ng"] == 1
                and j in self.compatible(h)
                and before < h["share"] <= free
                and free - t["share"] < h["share"]
                for h in self.subset("ready")
            ):
                return True
        return False

    def burst(self,t):
        estimated=t["service"] if self.cfg.get("known_service") else t["predicted"]
        return max(0,estimated-t["served"])

    def queue_key(self,t):
        rank=t["order"]
        if self.algorithm in ("SJF","SRTF"):rank=self.burst(t)
        if self.algorithm in ("MLFQ","LOOKAHEAD","PRIORITY"):rank=t["level"]
        if self.algorithm in ("EDF","LLF"):
            rank=t["deadline"] if t["deadline"] is not None else math.inf
            if self.algorithm=="LLF":rank-=self.time+self.burst(t)
        return rank,t["order"]

    def baseline(self, opts):
        if self.algorithm == "FGD-local":
            from .placement import placement
            return placement(self, opts)
        _, _, free = self.resources()

        def key(op):
            i, dev = op
            t = self.tasks[i]
            # Placements already have a stable load-aware order in balanced mode.
            pack = 0 if self.cfg.get("balanced") else sum(free[j]-t["share"] for j in dev)
            return self.queue_key(t), pack

        if self.cfg.get("strict_order") and self.algorithm in ("FCFS","SJF","SRTF","EDF","PRIORITY","LLF"):
            head=min(self.subset("ready"),key=self.queue_key,default=None)
            if head:
                opts=[o for o in opts if o[0]>=0 and self.tasks[o[0]] is head]
        picks = [
            o
            for o in opts
            if o[0] >= 0
            and not (
                self.algorithm == "LOOKAHEAD" and self.reserve(self.tasks[o[0]], o[1])
            )
        ]
        return min(picks, key=key) if picks else (-1, ())

    def release(self, t):
        if self.record and self.time > t["start"]:
            self.segments.append(
                dict(
                    task=t["id"],
                    start=t["start"],
                    end=self.time,
                    gpus=t["devices"],
                    cpu=t["cpu"],
                )
            )
        t["devices"] = []

    @property
    def done(self):
        return all(t["state"] in ("failed", "completed") for t in self.tasks)

    def step(self, op, score=None):
        if op not in self.options():
            raise ValueError("Infeasible action")
        i, dev = op
        if i >= 0:
            t = self.tasks[i]
            host=next(h for h,d in self.placements(t,self.resources()[2],self.capacity()) if d==dev)
            t['host']=host
            t.update(state="running", devices=list(dev), start=self.time)
            if t["first"] is None:
                t["first"] = self.time
            q = self.cfg["quantum"] * (
                2 ** t["level"] if self.algorithm == "MLFQ" else 1
            )
            t["slice_left"] = q if self.algorithm in ("RR", "MLFQ") else math.inf
            self.log("dispatch", t, host=host, gpus=list(dev), prediction=t["predicted"], q_value=score)
            return 0.0
        if self.done:
            return 0.0
        if score is not None:
            self.log("wait", q_value=score)
        ready = self.subset("ready")
        run = self.subset("running")
        pending = self.subset("pending")
        # With no future arrivals or waiting competitors, all residents can finish
        # on their current resources without emitting redundant quantum events.
        if not ready and not pending and self.algorithm in ("RR", "MLFQ"):
            for resident in run:
                resident["slice_left"] = math.inf
        delays = [t["arrival"] - self.time for t in pending] + [
            min(t["remaining"], t["slice_left"]) for t in run
        ]
        dt = min(delays)
        cpu, mem, free = self.resources()
        blocked=[]
        cap=self.capacity()
        for t in ready:
            if t['ng']!=1:continue
            eligible=[j for n in self.nodes if cap[n['id']][0]>=t['cpu'] and cap[n['id']][1]>=t['mem'] for j in n['gpu'] if j in self.compatible(t)]
            total=sum(free[j] for j in eligible);largest=max((free[j] for j in eligible),default=0)
            if largest<t['share']<=total:
                blocked.append(dict(task=t['id'],type=t['spec'] or 'any',need=t['share'],total_free=total,largest_free=largest, eligible_gpus=eligible))
        stranded=len(blocked)
        self.block_seconds+=dt*stranded;self.block_ids.update(x['task'] for x in blocked)
        frac = stranded / max(1, len(ready))
        self.frag_area += dt * frac
        self.cpu_area += dt * (1 - cpu / self.cfg["cpu"])
        self.gpu_area += dt * (1 - sum(free) / (1000 * len(free)) if free else 0)
        self.peak_cpu = max(self.peak_cpu, 100 * (1 - cpu / self.cfg["cpu"]))
        self.peak_ram = max(self.peak_ram, 100 * (1 - mem / self.cfg["memory"]))
        if free:
            self.peak_gpu = max(self.peak_gpu, 100 * (1 - sum(free) / (1000 * len(free))))
        self.peak_queue = max(self.peak_queue, len(ready))
        if self.record:
            self.frames.append(
                dict(
                    time=self.time,
                    end=self.time + dt,
                    cpu_free=cpu,
                    mem_free=mem,
                    gpu_free=free,blocked=blocked,hosts=cap,
                    waiting=[t["id"] for t in sorted(ready,key=self.queue_key)],
                    queues=[
                        [
                            t["id"]
                            for t in sorted(ready, key=lambda t: t["order"])
                            if t["level"] == l
                        ]
                        for l in range(3)
                    ],
                    running=[
                        dict(
                            task=t["id"],host=t.get("host"),
                            gpus=t["devices"],
                            progress=t["served"] / t["service"],
                        )
                        for t in run
                    ],
                    fragmentation=frac,
                )
            )
        self.time += dt
        completed = 0
        for t in run:
            t["remaining"] -= dt
            t["served"] += dt
            t["slice_left"] -= dt
            if t["remaining"] <= 1e-8:
                self.release(t)
                t.update(state="completed", finish=self.time)
                completed += 1
                self.log("complete", t)
            elif t["slice_left"] <= 1e-8 or (
                self.algorithm in ("SRTF", "DQN-P")
                and any(p["arrival"] <= self.time for p in pending)
            ):
                released=dict(host=t["host"],gpus=list(t["devices"]),cpu=t["cpu"],ram=t["mem"],remaining=t["remaining"])
                self.release(t)
                if self.algorithm == "MLFQ":
                    t["level"] = min(2, t["level"] + 1)
                self.ready(t)
                self.log("requeue", t, level=t["level"], **released)
        for t in ready:
            if (
                self.algorithm in ("DQN", "DQN-P", "MLFQ", "LOOKAHEAD")
                and self.time - t["ready_since"] >= self.cfg["aging"]
            ):
                t["level"] = 0
        self.arrive()
        weights = self.cfg.get("reward", [1, 0.01, 0.2])
        return (
            weights[0] * completed
            - weights[1] * sum(3 - t["level"] for t in ready) * math.log1p(dt)
            - weights[2] * stranded * dt / 600
            - 0.05 * dt / 600 * bool(ready) * (cpu / self.cfg["cpu"] + sum(free) / max(1, 1000 * len(free)))
        )

    def result(self):
        done = self.subset("completed")
        n = len(done)
        span = max(1, self.time)

        def avg(f):
            return sum(f(t) for t in done) / n if n else None

        metrics = dict(
            deadlines_scored=sum(t["deadline"] is not None for t in done),
            deadline_misses=sum(t["finish"]>t["deadline"] for t in done if t["deadline"] is not None),
            completed=n,fragmentation_blocked_tasks=len(self.block_ids),fragmentation_task_seconds=self.block_seconds,
            failed=len(self.subset("failed")),
            completion_rate=n / len(self.tasks),
            waiting=avg(lambda t: t["finish"] - t["arrival"] - t["service"]),
            response=avg(lambda t: t["first"] - t["arrival"]),
            turnaround=avg(lambda t: t["finish"] - t["arrival"]),
            peak_cpu_pct=self.peak_cpu, peak_ram_pct=self.peak_ram, peak_gpu_pct=self.peak_gpu,
            peak_waiting_after_dispatch=self.peak_queue,
            cpu_pct=100 * self.cpu_area / span,
            gpu_pct=100 * self.gpu_area / span,
            fragmentation_pct=100 * self.frag_area / span,
            throughput_per_hour=3600 * n / span,
            starvation=sum(
                t["finish"] - t["arrival"] - t["service"] > self.cfg["aging"]
                for t in done
            ),
        )
        public_tasks = [
            {
                k: v
                for k, v in t.items()
                if k not in ("slice_left", "order", "ready_since")
            }
            for t in self.tasks
        ]
        frames=self.frames
        if self.record and frames and self.done:
            cpu,mem,gpu=self.resources()
            frames=[*frames,dict(time=self.time,end=self.time,cpu_free=cpu,mem_free=mem,
                                 gpu_free=gpu,blocked=[],hosts=self.capacity(),waiting=[],
                                 queues=[[],[],[]],running=[],fragmentation=0)]
        return dict(
            device_hosts={j:n["id"] for n in self.nodes for j in n["gpu"]},
            algorithm=self.algorithm,
            metrics=metrics,
            tasks=public_tasks,
            events=self.events,
            frames=frames,
            segments=self.segments,
        )
