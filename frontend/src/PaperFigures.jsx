import React,{useState} from "react";
import {fmt} from "./common";
const names=["Entropy and soft update","Lyapunov weight","Scheduling methods","GPU idle rate, memory, offloading and delay","Robustness","1,000-device scalability"];
export function PaperFigures(){
 const [n,set]=useState(9);
 return <section><div className="controls"><h2>Published figures</h2><label>He et al. · IEEE TMC<select value={n} onChange={e=>set(+e.target.value)}>{names.map((s,i)=><option key={s} value={i+4}>Fig. {i+4} · {s}</option>)}</select></label></div>
 <a href={"/paper/fig"+n+".png"} target="_blank" rel="noreferrer"><img className="paperFigure" alt={"Original paper, figure "+n+": "+names[n-4]} src={"/paper/fig"+n+".png"}/></a>
 {n===9&&<p>Published ultra-scale experiment · MA-LHTO 315.51 s total completion time and 82.9% offloaded · MA3MCO 346.23 s and 60.7%.</p>}
 </section>;
}
const measures={mean_dispatch_fragmentation_pct:"Mean dispatch fragmentation (%)",edge_gpu_allocation_pct:"Edge GPU allocation (%)",unsatisfied_deadlines:"Unsatisfied deadlines (requests)",mean_latency:"Mean latency (slots)",makespan_slots:"Makespan (slots)",offload_pct:"Offloaded / submitted (%)"};
export function LocalEffects({modes}){
 const [metric,set]=useState("mean_dispatch_fragmentation_pct");
 const value=m=>metric==="offload_pct"?100*m.offloaded/m.requests:m[metric];
 const ref=value(modes[0]),max=Math.max(...modes.map(value).filter(Number.isFinite),1);
 return <div className="paperChart"><h3>Local comparison · same requests and checkpoint</h3><label>Outcome<select value={metric} onChange={e=>set(e.target.value)}>{Object.entries(measures).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
 <table><thead><tr><th>Policy</th><th>{measures[metric]}</th><th>Difference from reconstruction</th></tr></thead><tbody>{modes.map(m=><tr key={m.mode}><td>{m.mode==="Paper"?"MA-LHTO reconstruction":m.mode}</td><td>{fmt(value(m))}<div className="metricbar" style={{width:100*value(m)/max+"%"}}/></td><td>{value(m)==null||ref==null?"—":fmt(value(m)-ref)}</td></tr>)}</tbody></table>
 <small>Published Fig. 9 uses 180,198 requests. Local deltas use the reconstruction on this window. A zero bar means zero measured on this run.</small></div>;
}
