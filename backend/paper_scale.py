"""Full 300-slot trace evaluation. Run from backend with python paper_scale.py."""
from bisect import bisect_left
from itertools import accumulate, groupby
import csv
import gzip
import hashlib
import heapq
import json
import math
import random
from collections import defaultdict

import numpy as np
import torch
from lab.paper import Actors, CHECKPOINT, DATA, STATIONS, capacity

MODES = ("MA-LHTO reconstruction", "Deadline + MA-LHTO")
# Explicit experimental SLAs in seconds, indexed by the trace's integer QoS code.
BUDGET = (4, 8, 16, 32)

class Node:
    def __init__(self, cpu, ram, gpus):
        self.cpu = self.free_cpu = cpu
        self.ram = self.free_ram = ram
        self.gpu = [1.] * gpus
        self.queue = []
        self.backlog = 0.

    def fit(self, job):
        _, _, cpu, ram, count, share, _ = job
        if cpu > self.free_cpu + 1e-7 or ram > self.free_ram:
            return None
        if not count:
            return []
        devices = sorted((i for i,v in enumerate(self.gpu) if v + 1e-9 >= share),key=self.gpu.__getitem__)[:count]
        return devices if len(devices) == count else None

def read_trace(size):
    with gzip.open(DATA/'scale'/f'{size}.csv.gz','rt') as stream:
        return np.array([[float(r[k]) for k in ('time','from','cpu_milli','memory_mib','gpu_milli','gpu_spec','qos')] for r in csv.DictReader(stream)])

def evaluate(rows, size, actor, deadline):
    nodes = [Node(*capacity(-1,1)) for _ in range(size)]
    # gloable_variation.py initializes three resource banks per station/type.
    # Each bank has 12 times the CPU profile and 50 addressable GPU slots.
    for station in range(5):
        for kind in range(3):
            cpu,ram,_=capacity(station,kind)
            nodes.append(Node(36*cpu,3*ram,150 if kind else 0))
    edge_nodes=nodes[size:]
    edge_cpu=sum(node.cpu for node in edge_nodes)
    edge_gpu=sum(len(node.gpu) for node in edge_nodes)
    edge_ram=sum(node.ram for node in edge_nodes)
    selected={}
    def task_name(i):
        return f"row {i+1} · device {int(rows[i,1])}"

    arrivals = rows[:,0]
    budget = np.take(BUDGET, rows[:,6].astype(int))
    n = len(rows)
    ends = np.full(n,np.nan)
    edges = np.zeros(n,dtype=bool)
    rejected = 0
    events, history = [], []
    rng = random.Random(42)
    positions = np.array([(rng.randint(0,50),rng.randint(0,6000)) for _ in range(size)])
    distance = np.maximum(1,np.linalg.norm(positions[:,None,:]-np.array(STATIONS),axis=2))
    # Preserve the authors' numeric transfer convention, memory_mib / velocity.
    velocity = 5e6*np.log2(1+3*(3e8/(4*np.pi*915e6*distance))**3*1.5/(10**((-174-30)/10)))
    def dispatch(node_id, now):
        node = nodes[node_id]
        while node.queue:
            ordered=sorted(node.gpu)
            prefix=[0.,*accumulate(ordered)]
            def candidate(entry):
                priority, ident, job=entry
                gpu_count,share=job[4:6]
                if (job[2]>node.free_cpu+1e-7 or job[3]>node.free_ram or
                    (gpu_count and ordered[-gpu_count]+1e-9<share)):
                    return (math.inf,math.inf,ident)
                residual=prefix[bisect_left(ordered,share)] if gpu_count else 0.
                return (priority if deadline or node_id<size or not gpu_count else residual,priority,ident)
            # The MES selects feasible work by fragmentation. On a device use
            # queue order; EDF replaces the primary key in the deadline policy.
            index=0
            if node_id>=size and len(node.queue)>1:
                index=min(range(len(node.queue)),key=lambda i:candidate(node.queue[i]))
            _, ident, job=node.queue[index]
            devices=node.fit(job)
            if devices is None: break
            node.queue[index]=node.queue[-1]
            node.queue.pop()
            if index<len(node.queue): heapq.heapify(node.queue)
            _, _, cpu, ram, _, share, duration = job
            node.backlog -= duration
            node.free_cpu -= cpu
            node.free_ram -= ram
            for d in devices: node.gpu[d] -= share
            tick=math.floor(now)
            if tick not in selected or len(node.queue)+1>selected[tick]["ready_before"]:
                selected[tick]=dict(slot=tick,time=now,task=task_name(ident),arrival=arrivals[ident],
                                     deadline=arrivals[ident]+budget[ident],ready_before=len(node.queue)+1,
                                     host=("Device "+str(node_id) if node_id<size else "BS "+str((node_id-size)//3+1)),
                                     pool=("Local" if node_id<size else ("CPU","V100M16","T4")[(node_id-size)%3]),
                                     cpu=cpu,ram=ram,gpus=devices,share=share,duration=duration,
                                     next_tasks=[task_name(q[1]) for q in heapq.nsmallest(3,node.queue)])
            end = now+duration
            ends[ident] = end
            heapq.heappush(events,(end,0,ident,node_id,(cpu,ram,devices,share)))
    def advance(until):
        while events and events[0][0] <= until:
            now = events[0][0]
            changed = set()
            while events and events[0][0] == now:
                _, kind, ident, node_id, payload = heapq.heappop(events)
                node = nodes[node_id]
                if kind == 0:
                    cpu,ram,devices,share = payload
                    node.free_cpu += cpu
                    node.free_ram += ram
                    for d in devices: node.gpu[d] += share
                else:
                    priority = arrivals[ident]+budget[ident] if deadline else now
                    heapq.heappush(node.queue,(priority,ident,payload))
                    node.backlog += payload[-1]
                changed.add(node_id)
            for node_id in changed: dispatch(node_id,now)

    def paper_fragment(node, ni):
        # Eq. 10 averages mismatch over the node's pending requests. For an
        # infeasible CPU/GPU pair use available whole GPUs plus the largest
        # free fractional component. Eq. 11 normalizes by installed capacity.
        jobs=[entry[2] for entry in node.queue]
        if not jobs or not node.gpu: return 0., []
        free=np.clip(node.gpu,0,1)
        whole=np.isclose(free,1,rtol=0,atol=1e-9)
        available=whole.astype(float)
        parts=np.where(whole,0,free)
        if parts.max()>0: available[parts.argmax()]=parts.max()
        available_sum=available.sum()
        feasible=[j for j in jobs if j[2]<=node.free_cpu+1e-7 and j[4]*j[5]<=available_sum+1e-9]
        contribution=available*(len(jobs)-len(feasible))
        for j in feasible:
            contribution+=np.where(free+1e-9<min(1,j[4]*j[5]),free,0)
        contribution/=len(jobs)
        cpu_block=sum(j[2]>node.free_cpu+1e-7 for j in jobs)
        groups=[]
        for value in np.unique(contribution[contribution>1e-9]):
            indices=np.flatnonzero(contribution==value).tolist()
            ranges=[]
            for _,group in groupby(enumerate(indices),lambda pair:pair[1]-pair[0]):
                ids=[v+1 for _,v in group]
                ranges.append(str(ids[0]) if len(ids)==1 else f"{ids[0]}–{ids[-1]}")
            groups.append(dict(pool=ni,gpus=", ".join(ranges),gpu_count=len(indices),per_gpu=float(value),
                               cpu_free_cores=node.free_cpu/1000,cpu_blocked=cpu_block,waiting=len(jobs)))
        return float(contribution.sum()),groups

    def sample(tick,stop):
        stranded=queued_ram=0.
        evidence=[]
        paper_value=0.
        paper_pools=[]
        for ni,node in enumerate(edge_nodes):
            queued_ram+=sum(item[2][3] for item in node.queue)
            value,groups=paper_fragment(node,ni)
            paper_value+=value
            paper_pools.extend(groups)
            if not node.queue: continue
            requirements=[item[2] for item in node.queue if item[2][4]]
            for device,free in enumerate(node.gpu):
                if 1e-9<free<1-1e-9 and requirements and not any(
                    job[2]<=node.free_cpu+1e-7 and job[3]<=node.free_ram and job[5]<=free+1e-9
                    and sum(v+1e-9>=job[5] for v in node.gpu)>=job[4] for job in requirements):
                    stranded+=free
                    evidence.append([ni,device,round(free,8)])


        history.append(dict(second=tick+1,fragment=100*stranded/edge_gpu,
                            gpu_allocation=100*(1-sum(sum(nd.gpu) for nd in edge_nodes)/edge_gpu),
                            cpu_allocation=100*(1-sum(nd.free_cpu for nd in edge_nodes)/edge_cpu),
                            ram_allocation=100*(1-sum(nd.free_ram for nd in edge_nodes)/edge_ram),
                            paper_fragment=100*paper_value/edge_gpu,paper_pools=paper_pools,
                            evidence=evidence, waiting=sum(len(nd.queue) for nd in edge_nodes),
                            queued_memory=100*queued_ram/edge_ram,
                            offload=100*int(edges[:stop].sum())/max(1,stop),submitted=int(stop)))

    for tick in range(300):
        advance(tick)
        start, stop = np.searchsorted(arrivals,[tick,tick+1])
        batch = rows[start:stop]
        # Candidate routes use an identical start-of-slot snapshot. Each queue
        # then reserves CPU, RAM and GPU shares at the actual dispatch event.
        candidates, features = [], []
        for j,row in enumerate(batch):
            _, origin,cpu,ram,gpu,spec,_ = row
            origin=int(origin)
            kinds=[0] if gpu==0 else [1,2] if spec==-2 else [int(spec)+1]
            for station in range(-1,5):
                for k in kinds:
                    if station==-1 and k==2: continue
                    node_id=origin if station==-1 else size+3*station+k
                    node=nodes[node_id]
                    if ram>node.ram or (gpu and not node.gpu): continue
                    upload=0 if station==-1 else ram/velocity[origin,station]
                    features.append([cpu/96000,min(2,gpu/4),ram/393216,float(station<0),k/2,min(4,upload/60),min(3,len(node.queue)*ram/node.ram),1-node.free_cpu/node.cpu,0])
                    candidates.append((j,node_id,upload))
        proposals=defaultdict(list)
        if features:
            x=torch.tensor(features,dtype=torch.float32)
            with torch.inference_mode():
                logits=actor.logits(x).flatten().numpy()
                rates=actor.allocate(x).sigmoid().numpy()
            for i,(j,node_id,upload) in enumerate(candidates):
                proposals[j].append((float(logits[i]),i,node_id,upload))
        order=sorted(range(len(batch)),key=lambda j:budget[start+j]) if deadline else range(len(batch))
        for j in order:
            ident=start+j
            if not proposals[j]:
                rejected+=1
                continue
            _,_,work,ram,gpu,_,_=batch[j]
            options=[]
            for _,i,node_id,upload in sorted(proposals[j],key=lambda e:-e[0])[:3]:
                node=nodes[node_id]
                # Source per-task rate: mes_cpu = actor * F_es / 12.
                cores=max(1,round(float(rates[i,0])*node.cpu/12)) if node_id>=size else node.cpu
                allocation=4*float(rates[i,1]) if node_id>=size else 2.
                allocated=(round(allocation) if allocation>1 else allocation) if gpu else 0.
                count=math.ceil(allocated)
                share=allocated/count if count else 0.
                duration=max(.001,work/cores,gpu/(share*count) if count else 0)
                latency=upload+node.backlog+duration
                residual=sum(v for v in node.gpu if 0<v<share)/max(1,len(node.gpu)) if count else 0
                pressure=1-node.free_ram/node.ram
                drift=((pressure+ram/node.ram-.8)**2-(pressure-.8)**2) if node_id>=size else 0
                utility=1/(1+math.exp(-ram/1024/max(.001,latency)))
                score=30*(.7*utility-.3*residual)-.5*drift
                if deadline: score-=max(0,latency-budget[ident])
                options.append((score,node_id,upload,(ident,node_id,cores,ram,count,share,duration)))
            _,node_id,upload,job=max(options,key=lambda e:e[0])
            edges[ident]=node_id>=size
            heapq.heappush(events,(tick+upload,1,ident,node_id,job))
        advance(np.nextafter(float(tick+1),-np.inf))
        sample(tick,stop)
    tick=300
    while events:
        advance(np.nextafter(float(tick+1),-np.inf))
        sample(tick,n)
        tick+=1
    done=np.flatnonzero(np.isfinite(ends))
    assert len(done)+rejected==n
    completed=done[np.argsort(ends[done],kind='stable')]
    delay=np.cumsum(ends[completed]-arrivals[completed])
    curve=[dict(completed=int(k),delay=float(delay[k-1]/k)) for k in sorted(set(np.linspace(1,len(done),min(300,len(done)),dtype=int)))]
    return dict(mode=MODES[int(deadline)],completed=len(done),rejected=rejected,makespan=float(max(ends[done])),offload=float(100*edges.sum()/n),
                missed=int(np.sum(ends[done]>arrivals[done]+budget[done])),mean_delay=float(delay[-1]/len(done)),timeline=history,dispatches=list(selected.values()),completion_curve=curve)

def experiment(size):
    torch.set_num_threads(1)
    actor=Actors()
    actor.load_state_dict(torch.load(CHECKPOINT,map_location='cpu',weights_only=True)['weights'])
    actor.eval()
    rows=read_trace(size)
    assert (np.diff(rows[:,0])>=0).all()
    outputs=[evaluate(rows,size,actor,d) for d in (False,True)]
    return dict(devices=size,requests=len(rows),slots=300,seed=42,
                checkpoint=hashlib.sha256(CHECKPOINT.read_bytes()).hexdigest(),
                trace_sha256=hashlib.sha256(gzip.decompress((DATA/'scale'/f'{size}.csv.gz').read_bytes())).hexdigest(),
                modes=outputs)

if __name__=='__main__':
    for size in (20,25,30,1000):
        report=experiment(size)
        (DATA/'scale'/f'{size}.json').write_text(json.dumps(report,separators=(',',':'),allow_nan=False))
        print(size,[(m['makespan'],m['offload']) for m in report['modes']],flush=True)
