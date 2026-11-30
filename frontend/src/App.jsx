import ScaleReplay from "./ScaleReplay";
import React, { useEffect, useState } from "react";
import {
  Activity,
  Database,
  Layers3,
  Sliders,
  Play,
  Cpu,
  ChartColumn,
  Brain,
  CircuitBoard,
  Archive,
  Settings,
} from "lucide-react";
import { api, exportFile } from "./api";
import { Table, Numeric, fmt } from "./common";
import { Models } from "./Models";
import Replay from "./Replay";
import {FragmentRank} from "./Fragmentation";
import Paper from "./Paper";
import ComparisonPlot from "./ComparisonPlot";
const pages = {
  Overview: Activity,
  "Paper experiment": Brain,
  Workloads: Database,
  "Task explorer": Layers3,
  Configuration: Sliders,
  Simulation: Play,
  Resources: Cpu,
  Comparison: ChartColumn,
  "DQN training": Brain,
  Prediction: CircuitBoard,
  Reports: Archive,
  Settings: Settings,
};
import fleet from "./fleet.json";
const defaultHW = {
  cpu: 64000,
  memory: 262144,
  ...fleet,balanced:true,strict_order:true,known_service:false,
  quantum: 600,
  aging: 3600,
  lookahead: 600,
  reward: [1, 0.01, 0.2],
};
const explanations = {
  EDF:"Earliest declared deadline first. Upload deadline_seconds for measured deadline outcomes.",
  LLF:"Prioritize the smallest estimated deadline margin in the ready queue.",
  LOOKAHEAD:
    "Reserve GPU share if backfilling would delay a higher-priority request at a predicted release.",
  DQN: "Score each feasible task and placement using the trained policy.",
  "DQN-P": "Reconsider running and waiting tasks together at each arrival, retaining completed service.",
  "FGD-local": "FIFO backfill with workload-weighted fragmentation-gradient placement.",
  SRTF: "Reconsider predicted remaining time when tasks arrive.",
  MLFQ: "Three queues with increasing time slices and aging.",
  FCFS: "Choose the oldest feasible request.",
  RR: "Rotate ready tasks after a fixed slice.",
  PRIORITY: "Dispatch by QoS priority.",
  SJF: "Prefer the shortest predicted runtime.",
};
export default function App() {
  const [engine,setEngine]=useState("fleet");
  const [page, P] = useState("Overview"),
    [theme, T] = useState(localStorage.theme || "dark"),
    [compact, K] = useState(false);
  const [lists, L] = useState([]),
    [algs, A] = useState([]),
    [wid, W] = useState("paper-burst"),
    [hw, H] = useState(defaultHW),
    [name, N] = useState("SJF"),
    [sel, C] = useState(["FCFS", "RR", "FGD-local", "DQN", "DQN-P"]),
    [limit, M] = useState(96),
    [offset, F] = useState(0);
  const [run, R] = useState(null),
    [playRun, setPlayRun] = useState(null),
    [err, E] = useState(""),
    [busy, B] = useState(false),
    [health, Q] = useState(false),
    [models, V] = useState({}),
    [policy, D] = useState(false),
    [reports, J] = useState([]),
    [benchmark, setBenchmark] = useState(null),
    [nodes, Z] = useState([]),
    [stats, U] = useState(null);
  const [search, S] = useState(""),
    [resource, Y] = useState("all"),
    [pg, G] = useState(0),
    [table, I] = useState({ rows: [], total: 0 });
  async function refresh() {
    const [l, a, m, d, j] = await Promise.all(
      [
        "/workloads",
        "/algorithms",
        "/prediction/models",
        "/dqn/status",
        "/reports",
      ].map((x) => api(x)),
    );
    L(l);
    A(a.algorithms);
    V(m);
    D(d.ready);
    J(j);
  }
  async function action(fn) {
    B(true);
    E("");
    try {
      return await fn();
    } catch (e) {
      E(e.message);
    } finally {
      B(false);
    }
  }
  useEffect(() => {
    action(async () => {
      await refresh();
      Z(await api("/nodes"));
      Q(true);
    });
    let on = true;
    const id = setInterval(
      () =>
        api("/health")
          .then(() => on && Q(true))
          .catch(() => on && Q(false)),
      5000,
    );
    return () => {
      on = false;
      clearInterval(id);
    };
  }, []);
  useEffect(() => {
    let on = true;
    api(
      "/workloads/" +
        wid +
        "/tasks?" +
        new URLSearchParams({ offset: pg, search, resource }),
    )
      .then((d) => on && I(d))
      .catch((e) => on && E(e.message));
    return () => {
      on = false;
    };
  }, [wid, pg, search, resource]);
  useEffect(() => {
    localStorage.theme = theme;
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  useEffect(()=>{
    if(page==="Reports" && !benchmark) api("/benchmark").then(setBenchmark).catch(e=>E(e.message));
  },[page,benchmark]);
  const workload = lists.find((l) => l.id === wid),
    active = run?.results.find((r) => r.algorithm === name) || run?.results[0];
  function choose(v) {
    W(v);
    G(0);
    F(0);
  }
  function simulate(compare, autoplay=false) {
    action(async () => {
      let data = await api("/simulations/" + (compare ? "compare" : "run"), {
        workload_id: wid,
        algorithm: name,
        algorithms: sel,
        hardware: hw,
        task_limit: limit,
        offset,
      });
      setPlayRun(autoplay ? data.id : null);
      R(data);
      setEngine("fleet");
      P(compare ? "Comparison" : "Simulation");
      await refresh();
    });
  }
  function upload(file) {
    if (!file) return;
    action(async () => {
      const body = new FormData();
      body.append("file", file);
      const d = await api("/workloads/upload", body);
      U(d);
      await refresh();
      choose(d.workload_id);
    });
  }
  const policyOptions=<div className="controls"><label>Queue admission<select value={hw.strict_order?"strict":"backfill"} onChange={e=>H({...hw,strict_order:e.target.value==="strict"})}><option value="strict">Strict head of queue</option><option value="backfill">First feasible in policy order</option></select></label><label>SJF / SRTF / LLF duration<select value={hw.known_service?"known":"estimated"} onChange={e=>H({...hw,known_service:e.target.value==="known"})}><option value="estimated">LightGBM estimate</option><option value="known">Known replay service · oracle</option></select></label><label>Placement tie-break<select value={hw.balanced?"balanced":"pack"} onChange={e=>H({...hw,balanced:e.target.value==="balanced"})}><option value="balanced">Balance eligible hosts</option><option value="pack">Pack compatible shares</option></select></label></div>;
  const labSelect = (
    <label>
      Active workload
      <select value={wid} onChange={(e) => choose(e.target.value)}>
        {lists.map((l) => (
          <option value={l.id} key={l.id}>
            {l.name} ({fmt(l.count)})
          </option>
        ))}
      </select>
    </label>
  );
  const summary = (
    <div className="tiles">
      {[
        ["Workload tasks", fmt(workload?.count)],
        ["Predictor", models.version ? "LightGBM ready" : "Needs training"],
        ["Scheduling policy", policy ? "DQN ready" : "Needs training"],
        [
          "Last run",
          active
            ? active.algorithm + " · " + active.metrics.completed + " completed"
            : "No experiment yet",
        ],
      ].map(([k, v]) => (
        <article key={k}>
          <small>{k}</small>
          <strong>{v}</strong>
        </article>
      ))}
    </div>
  );
  return (
    <div className="labShell">
      <header className="labHeader">
        <button className="labBrand" onClick={()=>P("Overview")} aria-label="Schedulr overview"><Layers3/><strong>Schedulr</strong></button>
        <nav aria-label="Workspace">
          {["Overview","Simulation","Comparison","Paper experiment"].map(p=><button key={p} aria-current={page===p?"page":undefined} onClick={()=>P(p)}>{p}</button>)}
          <select aria-label="More workspace pages" value={["Overview","Simulation","Comparison","Paper experiment"].includes(page)?"":page} onChange={e=>P(e.target.value)}>
            <option value="" disabled>Workspace ▾</option>
            {Object.keys(pages).filter(p=>!["Overview","Simulation","Comparison","Paper experiment"].includes(p)).map(p=><option key={p}>{p}</option>)}
          </select>
        </nav><small className="connection">{health?"● Connected":"○ Connecting"}</small>
      </header>
      <main>
        <div className="body">
          <h1>{page}</h1>
          {err && (
            <p className="error" role="alert">
              {err} <button onClick={() => E("")}>Dismiss</button>
            </p>
          )}
          {busy && <p role="status">Processing request…</p>}
          <fieldset disabled={busy}>
            {page==="Paper experiment" && <Paper action={action}/>}
            {page === "Overview" && (
              <>
                {summary}
                <section>
                  <h2>Run a scheduling experiment</h2>
                  <div className="controls">
                    {labSelect}
                    <label>
                      Scheduler
                      <select aria-label="Scheduler" value={name} onChange={(e) => N(e.target.value)}>
                        {algs.map((k) => (
                          <option key={k} value={k}>{k==="DQN"?"DQN · Non-preemptive":k==="DQN-P"?"DQN · Preemptive":k}</option>
                        ))}
                      </select>
                    </label>
                    <Numeric
                      name="Task count"
                      min="1"
                      max="250"
                      value={limit}
                      change={M}
                    />
                    <button onClick={() => simulate(false)}>
                      Run simulation
                    </button>
                  </div>
                  {policyOptions}<p>{explanations[name]}</p>
                </section>
                <section>
                  <h2>Experiment setup</h2>
                  <p>
                    {fmt(hw.cpu)} milli CPU · {hw.devices.length} GPUs ·{" "}
                    {fmt(hw.memory)} MiB RAM · {fmt(hw.quantum)} s base quantum
                  </p>
                  <button onClick={() => P("Configuration")}>
                    Change configuration
                  </button>
                </section>
              </>
            )}
            {page === "Workloads" && (
              <section
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  upload(e.dataTransfer.files[0]);
                }}
              >
                <h2>Import a workload</h2>
                <p>
                  Drop a UTF-8 CSV here or choose a file. Include cpu_milli,
                  num_gpu and gpu_milli. Timestamps and duration_seconds are
                  optional for prediction.
                </p>
                <input
                  aria-label="Upload CSV"
                  type="file"
                  accept=".csv"
                  onChange={(e) => upload(e.target.files[0])}
                />
                {stats && (
                  <>
                    <p>
                      {stats.valid} accepted · {stats.invalid} invalid ·{" "}
                      {stats.missing_runtime} without observed service duration
                    </p>
                    <p>
                      {stats.cpu_only} CPU-only · {stats.gpu} GPU ·{" "}
                      {stats.sharing} GPU-sharing
                    </p>
                    <details>
                      <summary>Detected columns and missing values</summary>
                      <Table
                        rows={stats.columns.map((column) => ({
                          column,
                          missing: stats.missing_values[column] || 0,
                        }))}
                      />
                    </details>
                    <Table rows={stats.errors} />
                  </>
                )}
                <h2>Available datasets</h2>
                {labSelect}
                <button onClick={() => P("Task explorer")}>
                  Inspect tasks
                </button>
              </section>
            )}
            {page === "Task explorer" && (
              <section>
                <div className="controls">
                  {labSelect}
                  <label>
                    Search task ID
                    <input
                      value={search}
                      onChange={(e) => {
                        S(e.target.value);
                        G(0);
                      }}
                    />
                  </label>
                  <label>
                    Resource
                    <select
                      value={resource}
                      onChange={(e) => {
                        Y(e.target.value);
                        G(0);
                      }}
                    >
                      {["all", "cpu", "gpu", "sharing", "combined"].map((x) => (
                        <option key={x}>{x}</option>
                      ))}
                    </select>
                  </label>
                </div>
                <p>
                  {fmt(table.total)} matching tasks · offset {pg}
                </p>
                <Table
                  rows={table.rows}
                  cols={[
                    "id",
                    "cpu",
                    "mem",
                    "ng",
                    "spec",
                    "share",
                    "qos",
                    "arrival",
                    "scheduled",
                    "deletion",
                    "observed",
                  ]}
                />
                <button disabled={pg === 0} onClick={() => G(pg - 50)}>
                  Previous
                </button>
                <button
                  disabled={pg + 50 >= table.total}
                  onClick={() => G(pg + 50)}
                >
                  Next
                </button>
              </section>
            )}
            {page === "Configuration" && (
              <section>
                <h2>Workload and resources</h2><button onClick={()=>H({...hw,...fleet})}>Use four trace hosts · five GPUs</button><p>{hw.hosts?.length?hw.hosts.join(" · "):"Custom single host"}</p>
                <div className="controls">
                  {labSelect}
                  <Numeric name="Task count (1–250)" value={limit} change={M} />
                  <Numeric name="First row offset" value={offset} change={F} />
                  <label>
                    Single-node preset
                    <select
                      defaultValue=""
                      onChange={(e) => {
                        const n = nodes[e.target.value];
                        if (n)
                          H({
                            ...hw,hosts:[],
                            cpu: +n.cpu_milli,
                            memory: +n.memory_mib,
                            devices: Array(+n.gpu).fill(n.model),
                          });
                      }}
                    >
                      <option value="">Custom hardware</option>
                      {nodes.map((n, i) => (
                        <option key={n.sn} value={i}>
                          {n.sn} · {n.gpu} × {n.model || "CPU only"}
                        </option>
                      ))}
                    </select>
                  </label>
                  {Object.keys(hw)
                    .filter((k) => !["devices", "reward","hosts","balanced","strict_order","known_service"].includes(k))
                    .map((k) => (
                      <Numeric
                        key={k}
                        name={
                          k +
                          ({ cpu: " (milli)", memory: " (MiB)" }[k] || " (s)")
                        }
                        value={hw[k]}
                        change={(v) => H({ ...hw, ...(k==="cpu"||k==="memory"?{hosts:[]}:{}), [k]: v })}
                      />
                    ))}
                  <label>
                    GPU models, one per device
                    <input
                      value={hw.devices.join(",")}
                      onChange={(e) =>
                        H({
                          ...hw,
                          hosts:[],devices: e.target.value
                            ? e.target.value.split(",")
                            : [],
                        })
                      }
                    />
                  </label>
                </div>
                <details>
                  <summary>DQN reward weights</summary>
                  <div className="controls">
                    {["Completion", "Priority waiting", "Fragmentation"].map(
                      (l, i) => (
                        <Numeric
                          key={l}
                          name={l}
                          step="any"
                          value={hw.reward[i]}
                          change={(v) =>
                            H({
                              ...hw,
                              reward: hw.reward.map((x, j) =>
                                j === i ? v : x,
                              ),
                            })
                          }
                        />
                      ),
                    )}
                  </div>
                </details>
                <h2>Scheduling policy</h2>
                <select aria-label="Scheduler" value={name} onChange={(e) => N(e.target.value)}>
                  {algs.map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
                {policyOptions}<p>{explanations[name]}</p>
                <button onClick={() => simulate(false)}>Run simulation</button>
              </section>
            )}
            {["Simulation", "Resources"].includes(page) && (
              <>
                <div className="controls">

                  {page==="Simulation" && <label>Replay engine<select value={engine} onChange={e=>setEngine(e.target.value)}><option value="fleet">Fleet scheduling</option><option value="paper">MA-LHTO and Deadline + MA-LHTO</option></select></label>}
                  {(page==="Resources"||engine==="fleet") && run?.results.length > 1 && (
                    <select
                      value={active.algorithm}
                      onChange={(e) => N(e.target.value)}
                    >
                      {run.algorithms.map((x) => (
                        <option key={x}>{x}</option>
                      ))}
                    </select>
                  )}
                </div>
                {page==="Simulation"&&engine==="paper"?<ScaleReplay replayOnly/>:<Replay onStart={()=>simulate(false,true)} autoStart={playRun===run?.id} onStarted={()=>setPlayRun(null)} run={run} name={name} monitor={page === "Resources"} />}
              </>
            )}
            {page === "Comparison" && (
              <>
                <section>
                  <h2>Compare on one workload</h2>
                  {labSelect}
                  <div className="controls"><Numeric name="Task count" value={limit} change={M} min="1" max="250"/><Numeric name="Trace offset" value={offset} change={F} min="0"/></div>
                  {policyOptions}
                  <div className="choices">
                    {algs.map((x) => (
                      <button key={x} aria-pressed={sel.includes(x)} onClick={()=>C(sel.includes(x)?sel.filter(a=>a!==x):[...sel,x])}>
                        <span aria-hidden="true">{sel.includes(x)?"✓":"+"}</span> {x==="DQN"?"DQN · Non-preemptive":x==="DQN-P"?"DQN · Preemptive":x}
                      </button>
                    ))}
                  </div>
                  <button
                    disabled={sel.length < 2}
                    onClick={() => simulate(true)}
                  >
                    Run comparison
                  </button>
                </section>
                {run?.results.length > 1 && (
                  <section>
                    <FragmentRank rows={run.results}/><h2>Experiment results</h2><p>LightGBM runtime MAE: {fmt(run.prediction_audit?.mae_seconds)} seconds across {fmt(run.prediction_audit?.scored)} observed tasks. All schedulers receive the same estimates.</p>
                    <p>Same arrivals and resources for every policy. Utilization is simulated allocated capacity. Fragmentation is measured across compatible GPU shares.</p><ComparisonPlot run={run} />
                    <button
                      onClick={() =>
                        exportFile(
                          "comparison.csv",
                          run.results.map((r) => ({
                            algorithm: r.algorithm,
                            ...r.metrics,
                          })),
                        )
                      }
                    >
                      Export comparison
                    </button>
                  </section>
                )}
              </>
            )}
            {["Prediction", "DQN training"].includes(page) && (
              <>
                <div className="controls">
                  {page === "Prediction" && labSelect}
                </div>
                <Models
                  mode={page}
                  wid={wid}
                  hw={hw}
                  action={action}
                  refresh={refresh}
                />
              </>
            )}
            {page === "Reports" && (
              <section>
                {benchmark?.windows && <>
                  <h2>Held-out benchmark</h2>
                  <p>{benchmark.folds.at(-1)} requests · {benchmark.windows.length} non-overlapping replays · packaged seed 42. Allocation percentages are averaged across windows.</p>
                  <Table rows={Object.keys(benchmark.windows[0].results).map(algorithm=>{
                    const rows=benchmark.windows.map(w=>w.results[algorithm]);
                    const total=k=>rows.reduce((n,r)=>n+r[k],0);
                    return {algorithm,blocked_task_seconds:total("fragmentation_task_seconds"),mean_GPU_pct:total("gpu_pct")/rows.length,mean_CPU_pct:total("cpu_pct")/rows.length,completed:total("completed"),failed:total("failed")};
                  })}/>
                  {benchmark.seed_study && <details><summary>Training seed sensitivity</summary><Table rows={Object.entries(benchmark.seed_study).flatMap(([seed,results])=>Object.entries(results).map(([algorithm,metrics])=>({seed,algorithm,...metrics})))}/></details>}
                  <button onClick={()=>exportFile("held-out-benchmark.json",benchmark)}>Download benchmark</button>
                </>}
                <h2>Experiment history</h2>
                {!reports.length && (
                  <p>Completed experiments will appear here.</p>
                )}
                {reports.map((j) => (
                  <div className="report" key={j.id}>
                    <span>
                      {new Date(j.created * 1000).toLocaleString()} ·{" "}
                      {j.algorithms.join(", ")}
                    </span>
                    <button
                      onClick={() =>
                        action(async () => {
                          const d = await api("/reports/" + j.id);
                          R(d);
                          N(d.algorithms[0]);
                          P("Simulation");
                        })
                      }
                    >
                      Open replay
                    </button>
                    <button
                      onClick={() =>
                        action(async () =>
                          exportFile(
                            "experiment-" + j.id + ".json",
                            await api("/reports/" + j.id),
                          ),
                        )
                      }
                    >
                      Download report
                    </button>
                  </div>
                ))}
              </section>
            )}
            {page === "Settings" && (
              <section>
                <h2>Appearance</h2>
                <label>
                  Theme
                  <select value={theme} onChange={(e) => T(e.target.value)}>
                    <option>dark</option>
                    <option>light</option>
                  </select>
                </label>
                <p>
                  Model checkpoints and completed experiments are stored on this
                  computer.
                </p>
              </section>
            )}
          </fieldset>
        </div>
      </main>
    </div>
  );
}
