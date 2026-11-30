import React, { useEffect, useRef, useState } from "react";
import { base, exportFile } from "./api";
import { fmt, Table, Line } from "./common";
import Dispatch from "./Dispatch";
import QueueTimeline from "./QueueTimeline";
import FleetFrame from "./FleetFrame";
export default function Replay({ run, name, monitor = false, onStart, autoStart, onStarted }) {
  const [snap, S] = useState(null),
    [online, O] = useState(false),
    socket = useRef(null),
    cursor = useRef(0);
  const pendingPlay = useRef(false);
  const r = run?.results.find((r) => r.algorithm === name) || run?.results[0];
  useEffect(() => {
    if (!r) return;
    let active = true,
      timer;
    pendingPlay.current = autoStart;
    cursor.current = 0;
    S(null);
    const connect = () => {
      const u = new URL(
        base + "/live/" + run.id + "/" + r.algorithm,
        location.href,
      );
      u.protocol = u.protocol === "https:" ? "wss:" : "ws:";
      u.searchParams.set("cursor", cursor.current);
      const ws = new WebSocket(u);
      socket.current = ws;
      ws.onopen = () => active && O(true);
      ws.onmessage = (e) => {
        if (active) {
          const s = JSON.parse(e.data);
          cursor.current = s.index;
          S(s);
          if(pendingPlay.current){pendingPlay.current=false; ws.send(JSON.stringify({command:"play"})); onStarted();}
        }
      };
      ws.onclose = () => {
        if (active) {
          O(false);
          timer = setTimeout(connect, 1200);
        }
      };
    };
    connect();
    return () => {
      active = false;
      clearTimeout(timer);
      socket.current?.close();
    };
  }, [run?.id, r?.algorithm]);
  if (!r) return <section><h2>{name} timeline</h2><button onClick={onStart}>Play</button></section>;
  const command = (command, more = {}) => {
    if (socket.current?.readyState === 1)
      socket.current.send(JSON.stringify({ command, ...more }));
  };
  const f = snap?.frame,
    hw = run.config.hardware;
  if (!r.frames.length)
    return (
      <section>
        <h2>No dispatchable tasks</h2>
        <Table rows={r.events} />
      </section>
    );
  return (
    <>
      <section>
        <h2>{r.algorithm} timeline</h2>
        <p>
          {online ? "Connected" : "Reconnecting"} · {fmt(f?.time)} simulation
          seconds · frame {(snap?.index ?? -1) + 1} of {r.frames.length}
        </p>
        <div className="controls replayControls"><div className="transport">
          {["play", "pause", "step", "reset"].map((x) => (
            <button key={x} disabled={!online} onClick={() => command(x)}>
              {x[0].toUpperCase()+x.slice(1)}
            </button>
          ))}
          <button disabled={!r.frames.some(x=>x.blocked?.length)} onClick={()=>command('seek',{index:r.frames.findIndex(x=>x.blocked?.length)})}>First fragmentation event</button></div>
          <label>
            Speed
            <select
              defaultValue="1"
              onChange={(e) => command("speed", { speed: +e.target.value })}
            >
              {[0.5, 1, 2, 5, 10].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
          <input
            aria-label="Timeline frame"
            type="range"
            min="0"
            max={r.frames.length - 1}
            value={snap?.index ?? 0}
            onChange={(e) => command("seek", { index: +e.target.value })}
          />
        </div>
        {r.metrics.peak_gpu_pct!=null && <p>Peak allocation · CPU {fmt(r.metrics.peak_cpu_pct)}% · GPU {fmt(r.metrics.peak_gpu_pct)}% · RAM {fmt(r.metrics.peak_ram_pct)}% · peak waiting after dispatch {fmt(r.metrics.peak_waiting_after_dispatch)}</p>}
        {f && <FleetFrame f={f} hw={hw} r={r} run={run}/>}
        {f && <QueueTimeline result={r} index={snap.index} devices={hw.devices} seek={index=>command("seek",{index})}/>}
        {f && <Dispatch frame={f} run={run} result={r}/>}
      </section>
      {monitor ? (
        <section>
          <h2>Resource history</h2>
          <div className="charts">
            <Line
              percentage times={r.frames.map(f=>f.time)} endTime={r.frames.at(-1).end}
              label="CPU allocation"
              values={r.frames.map((f) => 100 * (1 - f.cpu_free / hw.cpu))}
            />
            <Line
              percentage times={r.frames.map(f=>f.time)} endTime={r.frames.at(-1).end} color="#c7a7ff"
              label="GPU allocation"
              values={r.frames.map((f) =>
                hw.devices.length
                  ? 100 *
                    (1 -
                      f.gpu_free.reduce((a, b) => a + b, 0) /
                        (1000 * hw.devices.length))
                  : 0,
              )}
            />
            <Line
              percentage times={r.frames.map(f=>f.time)} endTime={r.frames.at(-1).end} color="#ffaf79"
              label="Queue blocked by fragmentation"
              values={r.frames.map((f) => 100 * f.fragmentation)}
            />
          </div>
        </section>
      ) : null}

    </>
  );
}
