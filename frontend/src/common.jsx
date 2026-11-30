import React, {useId} from "react";
export const fmt = (x) =>
  x == null
    ? "—"
    : typeof x === "number"
      ? x.toLocaleString("en-US", { maximumFractionDigits: 2 })
      : String(x);
export function Table({ rows, cols }) {
  if (!rows?.length) return <p className="muted">No records in this view.</p>;
  const fields = cols || Object.keys(rows[0]);
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {fields.map((x) => (
              <th key={x}>{x.replaceAll("_", " ")}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {fields.map((x) => (
                <td key={x}>{fmt(r[x])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Numeric({ name, value, change, ...rest }) {
  return (
    <label>
      {name}
      <input
        type="number"
        value={value}
        onChange={(e) =>
          change(e.target.value === "" ? "" : Number(e.target.value))
        }
        {...rest}
      />
    </label>
  );
}
export function Line({values,label,times,endTime,color="#87dfbb",percentage=false}) {
  const id=useId();
  if (!values.length) return null;
  const last=values.length-1;
  const low=percentage?0:Math.min(...values);
  const high=percentage?100:Math.max(...values);
  const first=times?.[0]??0;
  const end=endTime??times?.[last]??last;
  const x=t=>8+344*(t-first)/(end-first||1);
  const y=v=>80-65*(v-low)/(high-low||1);
  let path="M "+x(first)+" "+y(values[0]);
  values.slice(1).forEach((v,i)=>{const xx=x(times?.[i+1]??i+1);path+=times?" H "+xx+" V "+y(v):" L "+xx+" "+y(v);});
  if(times) path+=" H "+x(end);
  return <figure className="trend" style={{"--meter-color":color}}>
    <figcaption>{label}</figcaption>
    <svg viewBox="0 0 360 92" role="img" aria-label={label+" from "+fmt(values[0])+" to "+fmt(values[last])}>
      <defs><linearGradient id={id} x2="0" y2="1"><stop stopColor={color} stopOpacity=".32"/><stop offset="1" stopColor={color} stopOpacity=".025"/></linearGradient></defs>
      {[15,47.5,80].map(v=><path key={v} d={"M8 "+v+" H352"} stroke="#344149" strokeDasharray="3 5"/>)}
      <path d={path+" L "+x(end)+" 80 H8 Z"} fill={`url(#${id})`}/>
      <path d={path} fill="none" stroke={color} strokeWidth="2"/>
      <circle cx={x(end)} cy={y(values[last])} r="3" fill={color}/>
    </svg><small>{fmt(first)}–{fmt(end)} {times?"simulated s":"sample index"} · range {fmt(Math.min(...values))}–{fmt(Math.max(...values))}{percentage?"%":""}</small>
  </figure>;
}
