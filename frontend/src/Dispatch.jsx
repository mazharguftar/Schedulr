import React,{useState} from "react";
import {fmt} from "./common";
const rules={
  EDF:"Earliest declared deadline first. Undated requests use queue order after dated requests.",
  LLF:"Lowest deadline minus current time minus predicted remaining service first.",
  FCFS:"Earliest queue entry first.", RR:"Earliest feasible entry in the round-robin queue.",
  SJF:"Shortest predicted service among feasible tasks. Equal estimates use queue order.",
  SRTF:"Shortest predicted remaining service among feasible tasks.",
  PRIORITY:"Highest QoS priority, then earliest queue entry.",
  MLFQ:"Highest eligible feedback queue, then earliest queue entry.",
  LOOKAHEAD:"Highest eligible priority after protecting predicted releases for higher-priority work.",
  "FGD-local":"Earliest feasible request, then lowest workload-weighted placement gradient.",
  DQN:"Highest dispatch score across feasible task–placement pairs.",
  "DQN-P":"Highest dispatch score after reconsidering eligible running and waiting tasks."
};
export default function Dispatch({run,result,frame}){
 const [choice,setChoice]=useState(null);
 const events=result.events.filter(e=>e.kind==="dispatch" && e.time<=frame.time);
 const latest=events.at(-1);
 if(!latest)return <section><h3>Queue decision</h3><p>No dispatch yet at this time.</p></section>;
 const group=events.filter(e=>e.time===latest.time);
 const event=group.find(e=>e.seq===choice)||group[0];
 const tasks=new Map(result.tasks.map(t=>[t.id,t]));
 const selected=tasks.get(event.task);
 const placement=event.gpus?.length?event.gpus.map(i=>run.config.hardware.devices[i]+" #"+(i+1)).join(", "):"CPU";
 const rows=[...(event.queue_before||[])];
 const chosen=rows.find(r=>r.id===event.task);
 const eligible=rows.filter(r=>r.feasible).length;
 return <div className="dispatchView"><div className="blockHeading"><h3>Queue decision</h3><small>{event.time===frame.time?"Dispatch":"Last dispatch"} · {fmt(event.time)} s</small></div>
 {group.length>1&&<label>Dispatch at this time<select value={event.seq} onChange={e=>setChoice(+e.target.value)}>{group.map((e,i)=><option key={e.seq} value={e.seq}>{i+1} · {e.task}</option>)}</select></label>}
 <div className="picked"><small>Selected · {result.algorithm}</small><strong>{event.task}</strong><span>{placement} · {event.host}</span></div>
 <p>{["SJF","SRTF"].includes(result.algorithm)?("Shortest "+(run.config.hardware.known_service?"known replay service (oracle)":"LightGBM estimate")+" first."):rules[result.algorithm]} {run.config.hardware.strict_order && ["FCFS","SJF","SRTF","EDF","LLF","PRIORITY"].includes(result.algorithm)?"Strict queue order.":""} {chosen && <>{eligible} of {rows.length} waiting tasks fit. {["SJF","SRTF"].includes(result.algorithm) && <>Selected ranking time <strong>{fmt(chosen.sort_burst??chosen.remaining)} s</strong>.</>}{result.algorithm.startsWith("DQN") && <>Selected dispatch score <strong>{fmt(chosen.score)}</strong>.</>}</>}</p>
 {rows.length?<div className="scroll"><table><thead><tr>{["Queue before dispatch · "+rows.length,"Fit","CPU cores","GPU request","Host RAM (MiB)","Predicted (s)","Ranking burst (s)","Replay service (s)","Observed lifetime (s)",result.algorithm.startsWith("DQN")?"Best score":result.algorithm==="LLF"?"Laxity (s)":result.algorithm==="EDF"?"Deadline (s)":"Queue / order"].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{rows.map(r=>{const t=tasks.get(r.id);return <tr className={r.id===event.task?"winner":""} key={r.id}><td>{r.id===event.task?"✓ ":""}{r.id}</td><td>{r.feasible?"Fits":"Waiting for capacity"}</td><td>{fmt(t.cpu/1000)}</td><td>{t.ng?t.ng+" × "+t.share+"m · "+(t.spec||"any type"):"CPU only"}</td><td>{fmt(t.mem)}</td><td>{fmt(t.predicted)}</td><td>{fmt(r.sort_burst??r.remaining)}</td><td title={t.source}>{fmt(t.service)}</td><td>{t.observed==null?"Unavailable":fmt(t.observed)}</td><td>{result.algorithm.startsWith("DQN")?fmt(r.score):result.algorithm==="LLF"?fmt(t.deadline==null?null:t.deadline-event.time-r.remaining):result.algorithm==="EDF"?fmt(t.deadline):"Q"+r.level+" / "+r.order}</td></tr>})}</tbody></table></div>:<p>Run a new experiment to capture its pre-dispatch queue.</p>}</div>
}
