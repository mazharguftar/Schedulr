"""Named nodes and documented GPU type constraints from the uploaded Alibaba trace."""
import csv
from .data import NODE_FILE,ROOT

with NODE_FILE.open() as f:
    inventory={n['sn']:n for n in csv.DictReader(f)}
HOSTS=[next(k for k,v in inventory.items() if v['model']==model and int(v['gpu'])==count)
       for model,count in [('V100M16',1),('A10',1),('P100',1),('T4',2)]]

def topology(ids):
    nodes=[];devices=[]
    for key in ids:
        n=inventory[key]; start=len(devices);devices.extend([n['model']]*int(n['gpu']))
        nodes.append(dict(id=key,cpu=int(n['cpu_milli']),memory=int(n['memory_mib']),gpu=list(range(start,len(devices)))))
    return nodes,devices

def typed(rows):
    with (ROOT/'data/openb_pod_list_gpuspec33.csv').open() as f:
        specs={row['name']:row['gpu_spec'] for row in csv.DictReader(f)}
    return [dict(t,spec=specs[t['id']]) for t in rows if t['id'] in specs]
