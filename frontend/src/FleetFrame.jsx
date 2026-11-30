import React from 'react'
import {BlockingDetail} from "./Fragmentation"
import Gauge from "./Gauge"
import {fmt,Table} from './common'
export default function FleetFrame({f,hw,r,run}){
 const byId=new Map(r.tasks.map(t=>[t.id,t]))
 const waiting=f.queues.flat().length
 const total=hw.devices.length*1000
 const cpu=100*(1-f.cpu_free/hw.cpu)
 const gpu=total?100*(1-f.gpu_free.reduce((a,b)=>a+b,0)/total):0
 return <div className="fleet"><div className="meters">
 <Gauge label="CPU allocation" value={cpu} color="#87dfbb" detail={fmt((hw.cpu-f.cpu_free)/1000)+" / "+fmt(hw.cpu/1000)+" cores"}/>
 <Gauge label="Host memory" value={100*(1-f.mem_free/hw.memory)} color="#88c7ff" detail={fmt((hw.memory-f.mem_free)/1024)+" / "+fmt(hw.memory/1024)+" GiB"}/>
 <Gauge label="GPU allocation" value={total?gpu:null} color="#c7a7ff" detail={total?hw.devices.length+" devices · allocated share":"No GPU configured"}/>
 <Gauge label="Fragmentation" value={100*f.fragmentation} color="#ffaf79" detail={(f.blocked?.length||0)+" of "+waiting+" waiting tasks blocked"}/>
 </div>
 <BlockingDetail devices={hw.devices} frame={f} waiting={waiting}/>
 <details><summary>Hosts, devices and running tasks</summary><h3>Compute hosts</h3><div className="hostgrid">{Object.entries(f.hosts||{}).map(([id,[cpu,mem]])=><article key={id}><b>{id}</b><p>{fmt(cpu)}m CPU free</p><small>{fmt(mem)} MiB RAM free · {f.running.filter(t=>t.host===id).length} active</small></article>)}</div>
 <h3>GPU allocation</h3><div className="devicegrid">{f.gpu_free.map((free,i)=>{const jobs=f.running.filter(t=>t.gpus.includes(i));return <article key={i}><small>GPU {i+1}</small><h4>{hw.devices[i]}</h4><div className="allocbar">{jobs.map((j,k)=><i key={j.task} title={j.task} style={{width:byId.get(j.task).share/10+'%',background:['#62c6ae','#9e8bd3','#ffb46d'][k%3]}}/>)}</div><b>{free} / 1000 milli free</b>{jobs.map(j=><small key={j.task}>{j.task} · {byId.get(j.task).share}m</small>)}</article>})}</div>
 <h3>Executing requests</h3><Table rows={f.running.map(j=>{const t=byId.get(j.task);return {task:j.task,host:j.host,requested_type:t.spec||(t.ng?'Any GPU':'CPU only'),assigned:j.gpus.map(i=>hw.devices[i]+' #'+(i+1)).join(', ')||'CPU',predicted_seconds:t.predicted,progress:fmt(100*j.progress)+'%'}})}/>
 </details></div>
}
