import React,{useState} from "react";
import {fmt} from "./common";
export default function QueueTimeline({result,index,seek,devices}){
 const [hover,H]=useState(null);
 const frames=result.frames, f=frames[index];if(!f)return null;
 const shown=frames[Math.min(hover??index,frames.length-1)];
 const point=(e)=>{const b=e.currentTarget.getBoundingClientRect();return Math.max(0,Math.min(frames.length-1,Math.round((e.clientX-b.left)/b.width*(frames.length-1))))};
 const x=i=>600*i/Math.max(1,frames.length-1);
 const headroom=v=>v.gpu_free.reduce((sum,g)=>sum+(g>0&&g<1000?g:0),0)/(10*Math.max(1,v.gpu_free.length));
 const path=fn=>frames.map((v,i)=>(i?"L":"M")+x(i)+","+(62-fn(v)*.55)).join(" ");
 const waiting=f.waiting||f.queues.flat();
 const same=result.events.filter(e=>e.time===f.time);
 const released=same.filter(e=>e.kind==="requeue");
 const assigned=same.filter(e=>e.kind==="dispatch");
 const ids=a=>a?.length?a.map(j=>devices[j]+" #"+(j+1)).join(", "):"CPU only";
 const tasks=new Map(result.tasks.map(t=>[t.id,t]));
 return <div className="queueTrace"><div className="blockHeading"><h3>GPU fragmentation over replay</h3><small>{f.blocked?.length||0} blocked · {waiting.length} waiting</small></div>
 <svg role="img" aria-label="GPU fragmentation and partial headroom" viewBox="0 0 600 68" preserveAspectRatio="none" onPointerMove={e=>H(point(e))} onPointerLeave={()=>H(null)} onClick={e=>seek(point(e))}>
 <rect width="600" height="68" fill="#182022"/>{[7,34.5,62].map(v=><path key={v} d={`M0 ${v} H600`} stroke="#384442"/>)}
 <path d={path(headroom)} fill="none" stroke="#88c7ff" strokeWidth="1.6" strokeDasharray="4 2"/>
 <path d={path(v=>100*v.fragmentation)} fill="none" stroke="#ffa578" strokeWidth="2"/>
 <path d={`M${x(index)} 0 V68`} stroke="#8ee3d1"/>{hover!=null&&<path d={`M${x(hover)} 0 V68`} stroke="white" strokeDasharray="2 2"/>}</svg>
 <small>Orange · fragmentation-blocked % of waiting tasks. Blue · free shares on partially allocated GPUs as % of fleet capacity. Range 0–100% · one point per frame.</small>
 <div className="frameReadout"><b>{fmt(shown.time)} s</b> · {fmt(100*shown.fragmentation)}% blocked · {fmt(headroom(shown))}% partial headroom
 {shown.blocked?.length?shown.blocked.map(b=><small key={b.task}>{b.task} needs {fmt(b.need)}m · {b.eligible_gpus.map(j=>(result.device_hosts?.[j]||"GPU")+" / "+devices[j]+" #"+(j+1)+": "+fmt(shown.gpu_free[j])+"m free").join(" · ")}</small>):<small>{shown.gpu_free.length&&shown.gpu_free.every(v=>v===0)?"All GPU shares reserved. No free GPU capacity to fragment.":"No waiting task blocked by scattered GPU shares at this frame."}</small>}</div>
 {released.length>0&&<div><h3>Resource changes at {fmt(f.time)} s</h3><div className="handoffs">{released.map(e=><p key={e.seq}><b>Released</b> {e.task} · {e.host} · {fmt((e.cpu??tasks.get(e.task)?.cpu)/1000)} cores · {ids(e.gpus)}</p>)}{assigned.map(e=><p key={e.seq}><b>{released.some(x=>x.task===e.task)?"Resumed":"Allocated"}</b> {e.task} · {e.host} · {fmt(tasks.get(e.task)?.cpu/1000)} cores · {ids(e.gpus)}</p>)}</div></div>}
 <details><summary>Waiting after dispatch · {waiting.length} tasks</summary><div className="scroll"><table><thead><tr><th>Position</th><th>Task</th><th>QoS</th><th>Deadline (s)</th></tr></thead><tbody>{waiting.map((id,i)=><tr key={id}><td>{i+1}</td><td>{id}</td><td>{tasks.get(id)?.qos}</td><td>{fmt(tasks.get(id)?.deadline)}</td></tr>)}</tbody></table></div></details>
 </div>
}
