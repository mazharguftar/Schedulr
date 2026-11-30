import React, {useId} from "react";
import {fmt} from "./common";

function point(fraction, radius) {
  const angle = (155 + 230 * fraction) * Math.PI / 180;
  return [100 + radius * Math.cos(angle), 84 + radius * Math.sin(angle)];
}
function arc(start, end, radius) {
  return `M ${point(start,radius)} A ${radius} ${radius} 0 ${end-start>180/230?1:0} 1 ${point(end,radius)}`;
}

export default function Gauge({label,value,color,detail}) {
  const gradient = useId();
  const fraction = Math.min(1, Math.max(0, value / 100));
  const [x,y] = point(fraction,64);
  return <figure className="meter" style={{"--meter-color":color}}>
    <figcaption>{label}</figcaption>
    <svg viewBox="0 0 200 121" role="img" aria-label={label+" "+(value==null?"unavailable":fmt(value)+"%")}>
      <defs><linearGradient id={gradient} x1="0" x2="1" y1="1" y2="0" gradientUnits="objectBoundingBox"><stop stopColor={color} stopOpacity=".55"/><stop offset="1" stopColor={color}/></linearGradient></defs>
      <path d={arc(0,1,64)} fill="none" stroke="#30383e" strokeWidth="9" strokeLinecap="round"/>
      {[[0,.64,"#78d7a4"],[.65,.84,"#f7c26d"],[.85,1,"#fa8b91"]].map(([a,b,c])=><path key={a} d={arc(a,b,74)} fill="none" stroke={c} strokeWidth="1.7"/>)}
      {Array.from({length:11},(_,i)=><line key={i} x1={point(i/10,52)[0]} y1={point(i/10,52)[1]} x2={point(i/10,55)[0]} y2={point(i/10,55)[1]} stroke="#657176"/>)}
      {fraction>0 && <path d={arc(0,fraction,64)} fill="none" stroke={`url(#${gradient})`} strokeWidth="9" strokeLinecap="round"/>}
      {value!=null && <circle cx={x} cy={y} r="3.4" fill={color}/>}
      <text x="100" y="88" textAnchor="middle" fill="#f5f7f6" fontSize="27" fontWeight="650">{value==null?"N/A":fmt(value)+"%"}</text>
      <text x="34" y="119" textAnchor="middle">0</text><text x="166" y="119" textAnchor="middle">100</text>
    </svg><small>{detail}</small>
  </figure>;
}
