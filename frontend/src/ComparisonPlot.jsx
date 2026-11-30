import React, {useRef,useState} from "react";
import {fmt} from "./common";

const colors={"FGD-local":"#ec93ad",FCFS:"#80c9ff",SJF:"#ffd281",SRTF:"#ffa08d",PRIORITY:"#eaa5d2",RR:"#a1d984",MLFQ:"#e8ad77",LOOKAHEAD:"#7ed8dc",DQN:"#7adcbc","DQN-P":"#ba9df4"};
const measures={
  fragmentation_task_seconds:["Blocked time","task-seconds"],
  fragmentation_blocked_tasks:["Affected tasks","tasks"],
  fragmentation_pct:["Time-weighted blocked queue","%"],
  waiting:["Mean waiting time","s"],
  throughput_per_hour:["Throughput","tasks/hour"],
  turnaround:["Mean turnaround","s"]
};
export default function ComparisonPlot({run}){
  const [metric,setMetric]=useState("fragmentation_task_seconds");
  const svg=useRef(null), rows=run.results;
  const width=Math.max(470,rows.length*86+72), step=(width-72)/rows.length;
  const maximum=Math.max(1,...rows.map(r=>r.metrics[metric]??0));
  function download(){
    const blob=new Blob([new XMLSerializer().serializeToString(svg.current)],{type:"image/svg+xml"});
    const href=URL.createObjectURL(blob), a=document.createElement("a");
    a.href=href; a.download=metric+".svg"; a.click(); setTimeout(()=>URL.revokeObjectURL(href),500);
  }
  function grid(top,cap){
    return [0,.5,1].map(f=><g key={f}><path d={`M55 ${top+105-f*105} H${width-12}`} stroke="#344047" strokeDasharray="3 5"/><text x="50" y={top+109-f*105} textAnchor="end">{fmt(f*cap)}</text></g>);
  }
  return <div className="plot"><div className="controls"><label>Comparison metric<select value={metric} onChange={e=>setMetric(e.target.value)}>{Object.entries(measures).map(([k,[label]])=><option value={k} key={k}>{label}</option>)}</select></label><button onClick={download}>Download SVG</button></div>
  <div className="chartscroll"><svg ref={svg} role="img" aria-label="Policy comparison and allocated capacity" xmlns="http://www.w3.org/2000/svg" viewBox={`0 0 ${width} 415`} fontFamily="system-ui,sans-serif" fontSize="11" fill="#e1e9ed">
    <rect width="100%" height="100%" rx="12" fill="#181e23"/><text x="18" y="27" fontSize="15" fontWeight="650">{measures[metric].join(" · ")}</text>{grid(58,maximum)}
    {rows.map((r,i)=>{const x=55+(i+.5)*step,v=r.metrics[metric],h=v==null?0:105*v/maximum;return <g key={r.algorithm}><rect x={x-15} y={163-h} width="30" height={h} rx="3" fill={colors[r.algorithm] || "#c0cad2"}/><text x={x} y={155-h} textAnchor="middle">{v==null?"N/A":fmt(v)}</text><text x={x} y="184" textAnchor="middle">{r.algorithm}</text></g>})}
    <text x="18" y="230" fontSize="15" fontWeight="650">Allocated capacity · %</text><text x="18" y="250" fill="#7adcbc">■ CPU</text><text x="74" y="250" fill="#ba9df4">■ GPU</text>{grid(272,100)}
    {rows.map((r,i)=>{const x=55+(i+.5)*step;return <g key={r.algorithm}>{["cpu_pct","gpu_pct"].map((k,j)=><rect key={k} x={x-16+j*17} y={377-1.05*r.metrics[k]} width="15" height={1.05*r.metrics[k]} rx="2" fill={j?"#ba9df4":"#7adcbc"}><title>{r.algorithm} · {k} · {fmt(r.metrics[k])}%</title></rect>)}<text x={x} y="398" textAnchor="middle">{r.algorithm}</text></g>})}
  </svg></div></div>;
}
