import React,{useEffect,useState} from "react";
import Gauge from "./Gauge";
import {api,exportFile} from "./api";

const published=[
 ["MA-LHTO",315.508,82.9],["DJTCRA",324.832,82.6],["JCOHRA",328.976,74.7],["MA3MCO",346.231,60.7]
];
const colors=["#81c4ff","#edab77","#a8d69c","#caabef"];
const fmt=(n)=>n.toLocaleString(undefined,{maximumFractionDigits:2});
function Plot({title,unit,lines,xfield,yfield,limit,axis,labels=[]}){
 const [hover,H]=useState(null);
 const xmax=Math.max(1,...lines.map(v=>v.at(-1)[xfield]));
 const ymax=Math.max(.01,...lines.flatMap(v=>v.map(q=>q[yfield])));
 const x=n=>58+n/xmax*440,y=n=>155-n/ymax*123;
 const points=hover===null?[]:lines.map(line=>line.reduce((best,q)=>(!best||Math.abs(q[xfield]-hover)<Math.abs(best[xfield]-hover))?q:best,null));
 function inspect(e){
   const svg=e.currentTarget,point=svg.createSVGPoint();point.x=e.clientX;point.y=e.clientY;
   const local=point.matrixTransform(svg.getScreenCTM().inverse());
   H(Math.max(0,Math.min(xmax,(local.x-58)/440*xmax)));
 }
 return <article className="scalePlot"><h3>{title}</h3><svg onPointerMove={inspect} onPointerLeave={()=>H(null)} tabIndex={0} onFocus={()=>H(Math.min(limit,xmax))} onBlur={()=>H(null)} onKeyDown={e=>{if(["ArrowLeft","ArrowRight"].includes(e.key)){e.preventDefault();const v=lines[0].findIndex(q=>q[xfield]>=hover);H(lines[0][Math.min(lines[0].length-1,Math.max(0,v+(e.key==="ArrowLeft"?-1:1)))][xfield])}}} viewBox="0 0 520 198" role="img" aria-label={title+" in "+unit}>
 {[0,.5,1].map(t=><g key={t}><line x1="58" x2="498" y1={y(ymax*t)} y2={y(ymax*t)} stroke="#465250"/><text x="51" y={y(ymax*t)+4} textAnchor="end">{fmt(ymax*t)}</text></g>)}
 {lines.map((line,i)=><polyline key={i} points={line.map(v=>x(v[xfield])+","+y(v[yfield])).join(" ")} fill="none" stroke={colors[i]} strokeWidth="2.6" strokeDasharray={i?"7 3":undefined}/>)}
 {Number.isFinite(limit)&&<line x1={x(Math.min(limit,xmax))} x2={x(Math.min(limit,xmax))} y1="32" y2="155" stroke="#8ee3d1"/>}
 {points[0]&&<line x1={x(points[0][xfield])} x2={x(points[0][xfield])} y1="32" y2="155" stroke="#cdd6d3" strokeDasharray="2 3"/>}
 {points.map((q,i)=>q&&<circle key={i} cx={x(q[xfield])} cy={y(q[yfield])} r="4" fill={colors[i]}/>)}
 <text x="6" y="18">{unit}</text><text x="58" y="176">0</text><text x="278" y="193" textAnchor="middle">{axis}</text><text x="498" y="176" textAnchor="end">{fmt(xmax)}</text></svg>
 {points[0]&&<div className="curveReadout" role="status"><b>{axis} · {fmt(points[0][xfield])}</b>{points.map((q,i)=>q&&<div key={i}><strong style={{color:colors[i]}}>{labels[i]||"Series "+(i+1)}</strong> · {fmt(q[yfield])} {unit}
 {yfield==="paper_fragment"&&<small>{q.paper_pools.length?q.paper_pools.map(p=>"BS "+(Math.floor(p.pool/3)+1)+" / "+["CPU","V100M16","T4"][p.pool%3]+" GPU "+p.gpus+" · "+fmt(100*p.per_gpu)+"% mismatch per GPU · "+fmt(p.cpu_free_cores)+" CPU cores free · "+p.cpu_blocked+"/"+p.waiting+" waiting requests CPU-limited").join(" | "):"No measured CPU/GPU mismatch at this sample."}</small>}
 {yfield==="fragment"&&<small>{q.evidence?.length?q.evidence.map(([pool,j,f])=>"BS "+(Math.floor(pool/3)+1)+" / "+["CPU","V100M16","T4"][pool%3]+" #"+(j+1)+" · "+fmt(100*f)+"% stranded").join(" | "):"No stranded fractional GPU share at this sample."}</small>}</div>)}</div>}
 </article>
}
function Archive({size}){
 const [logs,L]=useState(null),[run,S]=useState(0),[error,E]=useState("");
 useEffect(()=>{let active=true;L(null);E("");fetch("/paper/author-frag-"+size+".json").then(r=>{if(!r.ok)throw Error("Author log unavailable");return r.json()}).then(d=>active&&L(d)).catch(e=>active&&E(e.message));return()=>{active=false}},[size]);
 return <details><summary>Archived author runs · four baseline traces</summary>
 {error&&<p role="alert">{error}</p>}{logs&&<><div className="controls"><label>Recorded series<select value={run} onChange={e=>S(+e.target.value)}><option value={0}>Series 1</option><option value={1}>Series 2</option></select></label><a download href={"/paper/author-frag-"+size+".json"}>Download all 1,300 samples per series</a></div>
 <p>First 300 logged indices from the authors’ Comp-User/User{size} directories. Values preserve the raw _Frag.csv scale. The release omits the normalization needed to convert these logs into the paper’s plotted rate.</p><div className="controls">{Object.keys(logs).map((key,i)=><b key={key} style={{color:colors[i]}}>{key}</b>)}</div>
 <Plot title="Author-recorded fragmentation" unit="Raw log units" axis="Logged index" xfield="index" yfield="value" limit={Infinity} lines={Object.values(logs).map(series=>series[run].slice(0,300).map((value,index)=>({index,value})))}/></>}</details>
}
export default function ScaleReplay({replayOnly=false}){
 const [policy,selectPolicy]=useState(0);
 const [measure,selectMeasure]=useState("makespan");
 const [size,S]=useState(1000),[r,R]=useState(null),[t,T]=useState(1),[play,P]=useState(false),[busy,B]=useState(false),[error,E]=useState("");
 useEffect(()=>{let active=true;R(null);P(false);T(1);E("");api("/paper/scale/"+size).then(d=>active&&R(d)).catch(e=>active&&E(e.message));return()=>{active=false}},[size]);
 const last=Math.max(300,...(r?.modes.map(m=>m.timeline.length)||[]));
 useEffect(()=>{if(!play)return;if(t>=last){P(false);return}const id=setTimeout(()=>T(t+1),100);return()=>clearTimeout(id)},[play,t,last]);
 async function rerun(){B(true);P(false);E("");try{const d=await api("/paper/scale/"+size,{});R(d);T(1)}catch(e){E(e.message)}finally{B(false)}}
 const modes=r?.modes||[], histories=modes.map(m=>m.timeline);
 const active=modes[policy], current=active?.timeline[Math.min(t,active.timeline.length)-1];
 const dispatch=active?.dispatches?.find(d=>d.slot===t-1);
 const bars=[...(size===1000?published.map(([name,time,off])=>({name,source:"Fig. 9a",v:measure==="makespan"?time:off})):[]),...modes.map(m=>({name:m.mode,source:"Local",v:m[measure]}))];
 const top=Math.max(...bars.map(b=>b.v),1);
 const avgFrag=m=>m.timeline.slice(0,300).reduce((s,t)=>s+t.paper_fragment,0)/300;
 return <section className="scalePanel"><h2>{replayOnly?"Paper scheduling simulation":"Paper replication bench"}</h2>
 <div className="controls"><label>Full arrival trace<select value={size} disabled={busy} onChange={e=>S(+e.target.value)}>{[20,25,30,1000].map(n=><option key={n} value={n}>{fmt(n)} devices · 300 seconds</option>)}</select></label><button disabled={busy||!r} onClick={rerun}>{busy?"Running both policies…":"Recompute both policies"}</button>{r&&<button onClick={()=>exportFile("paper-trace-"+size+".json",r)}>Export measurements</button>}</div>
 {error&&<p role="alert">{error}</p>}{!r&&!error&&<p>Loading measured run…</p>}
 {r&&<><p>{fmt(r.requests)} submitted requests · 5 base stations · geometry seed {r.seed}. Deadline mode uses scenario budgets of 4, 8, 16 or 32 seconds by QoS code.</p>
 {!replayOnly&&<><div className="controls"><h3>Scale comparison</h3><label>Measure<select value={measure} onChange={e=>selectMeasure(e.target.value)}><option value="makespan">Time to last completion (s)</option><option value="offload">Offloaded requests (%)</option></select></label></div>
 <div className="scaleBars">{bars.map(b=><div key={b.name+b.source}><small>{b.source}</small><b>{b.name}</b><span><i style={{width:(100*b.v/top)+"%",background:b.source==="Local"?"#efad7c":"#81b9d0"}}/></span><strong>{fmt(b.v)} {measure==="makespan"?"s":"%"}</strong></div>)}</div>
 <p>Deadline extension on identical inputs · mean paper fragmentation over 300 arrival slots {fmt(avgFrag(modes[0]))}% → {fmt(avgFrag(modes[1]))}% · late completions {fmt(modes[0].missed)} → {fmt(modes[1].missed)}.</p>
 <div className="scroll"><table><caption>Completion and offloading · published and simulated</caption><thead><tr>{["Source","Algorithm","Time to last completion (s)","Offloaded (%)","Completed","Rejected","Late completions"].map(s=><th key={s}>{s}</th>)}</tr></thead><tbody>
 {size===1000&&published.map(([name,time,off])=><tr key={name}><td>Published · Fig. 9a</td><th>{name}</th><td>{time.toFixed(3)}</td><td>{off}</td><td colSpan="3">Unreported in this panel</td></tr>)}
 {modes.map(m=><tr key={m.mode}><td>Local simulation</td><th>{m.mode}</th><td>{fmt(m.makespan)}</td><td>{fmt(m.offload)}</td><td>{fmt(m.completed)}</td><td>{fmt(m.rejected)}</td><td>{fmt(m.missed)}</td></tr>)}</tbody></table></div>
 {size===1000&&<p>Fig. 9 reports 180,198 requests. The released CSV contains 180,197 data rows. Published numbers are references. Local runs share the same trace, hardware, actor and geometry.</p>}
 </>}
 <div className="controls scaleLegend">{modes.map((m,i)=><strong key={m.mode} style={{color:colors[i]}}>{i?"┄":"━"} {m.mode}</strong>)}</div>
 <h3>Scheduling replay</h3><div className="controls"><label>Policy<select aria-label="Policy" value={policy} onChange={e=>selectPolicy(+e.target.value)}>{modes.map((m,i)=><option key={m.mode} value={i}>{m.mode}</option>)}</select></label>
 <button onClick={()=>{if(!play&&t>=last)T(1);P(!play)}}>{play?"Pause":"Play"}</button><button disabled={t>=last} onClick={()=>{P(false);T(t+1)}}>Step</button><button onClick={()=>{P(false);T(1)}}>Reset</button><button disabled={!active.timeline.some(f=>f.paper_fragment>0)} onClick={()=>{P(false);T(active.timeline.find(f=>f.paper_fragment>0).second)}}>First fragmentation event</button><label>Second {t} / {last}<input type="range" min="1" max={last} value={t} onChange={e=>{T(+e.target.value);P(false)}}/></label></div>
 <div className="meters scaleMeters">{[["CPU reserved","cpu_allocation","#87dfbb"],["GPU reserved","gpu_allocation","#c7a7ff"],["RAM reserved","ram_allocation","#88c7ff"],["Paper fragmentation","paper_fragment","#ffaf79"]].map(([label,key,color])=><Gauge key={key} label={label} color={color} value={current[key]} detail={"Edge pools · second "+current.second}/>)}</div>
 <div className="slotDecision"><small>{current.waiting} waiting at edge pools at end of slot</small>
 {dispatch?<><h3>{dispatch.task}</h3><p>Dispatched at {fmt(dispatch.time)} s to {dispatch.host} · {dispatch.pool}. {dispatch.ready_before} in destination queue before selection.</p>
 <p>{fmt(dispatch.cpu/1000)} CPU cores · {fmt(dispatch.ram)} MiB RAM · {dispatch.gpus.length?dispatch.gpus.map(j=>"GPU #"+(j+1)).join(", ")+" at "+fmt(dispatch.share*100)+"% each":"CPU only"} · deadline {fmt(dispatch.deadline)} s.</p>
 <small>{policy?"Earliest deadline among eligible edge requests.":"Edge GPU queues prefer a feasible task with the least stranded share."} Sample shows the busiest dispatch queue observed in this slot.{dispatch.next_tasks.length>0&&" Still waiting: "+dispatch.next_tasks.join(", ")}</small></>:<p>No new dispatch during this second.</p>}</div>
 <div className="scalePlots">{[["GPU fragmentation · Eq. 10–11","% of edge GPU capacity","paper_fragment"],["Pending memory pressure","% of edge RAM capacity","queued_memory"],["Offloaded requests","% of submissions","offload"]].map(([title,unit,field])=><Plot key={field} title={title} unit={unit} labels={modes.map(m=>m.mode)} lines={histories} xfield={field==="offload"?"submitted":"second"} yfield={field} axis={field==="offload"?"Submitted requests":"Simulation time (s)"} limit={field==="offload"?histories[0][Math.min(t,histories[0].length)-1].submitted:t}/>)}
 <Plot title="Mean delay through completion" unit="Seconds" labels={modes.map(m=>m.mode)} lines={modes.map(m=>m.completion_curve)} xfield="completed" yfield="delay" axis="Completed requests · includes drain" limit={Infinity}/></div>
 {size!==1000&&<Archive size={size}/>}
 <details><summary>Measurement definitions and reproduction limits</summary><p>At each slot boundary we apply paper equations 10–11 to waiting requests in each edge pool and capacity-weight the results. Insufficient CPU or GPU can leave GPU capacity unusable by a request. Hover to inspect contributing pools and device IDs. The export also retains the narrower stranded fractional-share metric. Queue memory sums waiting data sizes. Values above 100% indicate waiting demand beyond physical capacity. Running allocations obey CPU, RAM and GPU constraints. Offloading counts assigned edge routes over all submissions. Delay averages arrival-to-completion time in completion order and includes the drain after second 300.</p><p>These are single-seed reconstructions using the bundled learned actor. The authors released partial learning code. Their four published baselines and uncertainty bands can be inspected under Published figures. The packaged comparisons have no multi-seed confidence band.</p></details></>}
 </section>
}
