import React from "react";
import {fmt} from "./common";

export function BlockingDetail({frame, waiting, devices}) {
  const blocked = frame.blocked || [];
  const duration = frame.end - frame.time;
  return <div className={"blocking "+(blocked.length?"hasBlock":"")}>
    <div className="blockHeading"><h3>GPU share fragmentation</h3>
      <span>{blocked.length ? blocked.length+" blocked" : "Clear"}</span></div>
    {blocked.length ? <>
      <p>{blocked.length} of {waiting} waiting requests cannot fit on one eligible GPU during {fmt(frame.time)}–{fmt(frame.end)} s.</p>
      <details open={blocked.length===1}><summary>Inspect {blocked.length} blocked request(s)</summary>{blocked.map(b=><div className="blockRequest" key={b.task}>
        <b>{b.task}</b><small>{b.type} GPU · 1,000m = one GPU</small>
        <dl>{[["Request",b.need],["Free across eligible GPUs",b.total_free],["Largest on one GPU",b.largest_free]].map(([l,v])=><div key={l}><dt>{l}</dt><dd>{fmt(v)}m</dd></div>)}</dl>
        {b.eligible_gpus?.length>0 && <div className="eligibleShares">{b.eligible_gpus.map(j=><div key={j}><small>{devices[j]} #{j+1}</small><div className="shareTrack" title={"Request threshold "+b.need+"m"}><i style={{width:frame.gpu_free[j]/10+"%"}}/><em style={{left:b.need/10+"%"}}/></div><b>{fmt(frame.gpu_free[j])}m free</b></div>)}</div>}
        <p>Largest device is short by <strong>{fmt(b.need-b.largest_free)}m</strong>.</p>
      </div>)}</details>
      <small>This interval adds {fmt(blocked.length)} × {fmt(duration)} s = {fmt(blocked.length*duration)} blocked task-seconds.</small>
    </> : <p>{waiting ? "No waiting request is blocked by scattered GPU shares in this interval." : "The ready queue is empty in this interval."}</p>}
  </div>;
}

export function FragmentRank({rows}) {
  const ranked=[...rows].sort((a,b)=>a.metrics.fragmentation_task_seconds-b.metrics.fragmentation_task_seconds);
  const best=ranked[0].metrics.fragmentation_task_seconds;
  const leaders=ranked.filter(r=>r.metrics.fragmentation_task_seconds===best);
  return <div className="fragRank"><h2>Fragmentation by algorithm</h2>
    <p>{leaders.map(r=>r.algorithm).join(" · ")} {leaders.length===1?"has":"share"} the lowest blocked time at <strong>{fmt(best)} task-seconds</strong>.</p>
    <div className="scroll"><table><thead><tr>{["Algorithm","Blocked task-seconds ↓","Tasks affected","Elapsed seconds with blocking","Mean blocked queue %","GPU allocated %"].map(v=><th key={v}>{v}</th>)}</tr></thead>
    <tbody>{ranked.map(({algorithm,metrics:m,frames})=><tr key={algorithm}><th scope="row">{algorithm}</th><td><strong>{fmt(m.fragmentation_task_seconds)}</strong></td><td>{fmt(m.fragmentation_blocked_tasks)}</td><td>{fmt(frames.filter(f=>f.blocked?.length).reduce((sum,f)=>sum+f.end-f.time,0))}</td><td>{fmt(m.fragmentation_pct)}</td><td>{fmt(m.gpu_pct)}</td></tr>)}</tbody></table></div></div>;
}
