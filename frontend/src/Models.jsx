import React, { useEffect, useState } from "react";
import { api, exportFile } from "./api";
import { Table, Numeric, Line, fmt } from "./common";
export function Models({ wid, hw, action, mode, refresh }) {
  const [meta, M] = useState({}),
    [job, J] = useState({}),
    [params, P] = useState({
      mode: "DQN",
      episodes: 24,
      window: 24,
      learning_rate: 0.001,
      gamma: 0.95,
      epsilon_start: 0.8,
      epsilon_end: 0.05,
      decay: 0.94,
      batch: 24,
      buffer: 1500,
      target_update: 80,
      seed: 42,
      resume: true,
    }),
    [boost, B] = useState({
      learning_rate: 0.045,
      num_leaves: 15,
      min_data_in_leaf: 24,
      lambda_l2: 2,
    }),
    [cohort, C] = useState("all"),
    [pred, R] = useState(null),
    [pg, G] = useState(0);
  useEffect(() => {
    let on = true;
    async function load() {
      try {
        const [m, j] = await Promise.all([
          api("/prediction/models"),
          api("/dqn/status?mode="+params.mode),
        ]);
        if (on) {
          M(m);
          J(j);
        }
      } catch (e) {
        if (on) J({ error: e.message });
      }
    }
    load();
    const id = setInterval(load, 2200);
    return () => {
      on = false;
      clearInterval(id);
    };
  }, [params.mode]);
  useEffect(() => {
    R(null);
    G(0);
  }, [wid, cohort]);
  const hist = job.history || [];
  if (mode === "Prediction")
    return (
      <>
        <section>
          <h2>Runtime prediction</h2>
          <p>
            One output per task, in seconds from scheduling to deletion. Choose
            the cohort that matches the incoming workload.
          </p>
          <div className="controls">
            <label>
              Workload cohort
              <select value={cohort} onChange={(e) => C(e.target.value)}>
                {(meta.cohorts || ["all"]).map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            </label>
            <button
              onClick={() =>
                action(async () => {
                  R(await api("/prediction", { workload_id: wid, cohort }));
                  G(0);
                })
              }
            >
              Predict workload
            </button>
            {pred && (
              <button onClick={() => exportFile("predictions.csv", pred.rows)}>
                Export CSV
              </button>
            )}
          </div>
          {pred && (
            <>
              <p>
                {pred.rows.length} predictions · {pred.skipped} outside cohort ·{" "}
                {fmt(pred.seconds)} s
              </p>
              <Table rows={pred.rows.slice(pg, pg + 40)} />
              <button disabled={!pg} onClick={() => G(pg - 40)}>
                Previous
              </button>
              <button
                disabled={pg + 40 >= pred.rows.length}
                onClick={() => G(pg + 40)}
              >
                Next
              </button>
            </>
          )}
        </section>
        <section>
          <h2>LightGBM evaluation</h2>
          <p>Chronological splits · error in seconds · model {meta.version}</p>
          {meta.metrics?.all && <p>All-task MAE · Train {fmt(meta.metrics.all.train.mae)} s · Validation {fmt(meta.metrics.all.validation.mae)} s · Test {fmt(meta.metrics.all.test.mae)} s</p>}
          <Table
            rows={Object.entries(meta.metrics || {}).flatMap(([model, m]) =>
              ["train", "validation", "test"].map((split) => ({
                model,
                split,
                ...m[split],
              })),
            )}
          />
          <details>
            <summary>Training configuration</summary>
            <div className="controls">
              {Object.keys(boost).map((k) => (
                <Numeric
                  key={k}
                  name={k}
                  value={boost[k]}
                  step="any"
                  change={(v) => B({ ...boost, [k]: v })}
                />
              ))}
            </div>
            <button
              onClick={() =>
                action(async () => {
                  M(await api("/prediction/train", boost));
                  refresh();
                })
              }
            >
              Train on bundled trace
            </button>
          </details>
        </section>
      </>
    );
  return (
    <>
      <section>
        <h2>DQN training</h2>
        <p>
          State: {job.state || "loading"} ·{" "}
          {job.ready ? "Saved policy available" : "Awaiting checkpoint"} ·{" "}
          {hist.length} recorded episodes
        </p>
        {job.error && <p role="alert">{job.error}</p>}
        <div className="controls">
          <label>Scheduling mode<select value={params.mode} onChange={e=>P({...params,mode:e.target.value})}><option value="DQN">Non-preemptive DQN</option><option value="DQN-P">Preemptive DQN</option></select></label>
          {Object.entries(params)
            .filter(([k]) => k !== "resume" && k !== "mode")
            .map(([k, v]) => (
              <Numeric
                name={k}
                key={k}
                value={v}
                step="any"
                change={(n) => P({ ...params, [k]: n })}
              />
            ))}
        </div>
        <label>
          <input
            type="checkbox"
            checked={params.resume}
            onChange={(e) => P({ ...params, resume: e.target.checked })}
          />{" "}
          Resume matching checkpoint
        </label>
        <div className="controls">
          <button
            disabled={job.busy}
            onClick={() =>
              action(async () => {
                await api("/dqn/train", { ...params, hardware: hw });
                J(await api("/dqn/status?mode="+params.mode));
              })
            }
          >
            Train DQN
          </button>
          <button
            disabled={job.state !== "training"}
            onClick={() => action(() => api("/dqn/stop", {}))}
          >
            Stop after episode
          </button>
        </div>
      </section>
      <section>
        <h2>Learning progress</h2>
        <div className="charts">
          {["reward", "validation_reward", "td_loss", "q"].map((k) => (
            <Line
              key={k}
              label={k}
              values={hist.map((x) => x[k]).filter((x) => x != null)}
            />
          ))}
        </div>
        <Table rows={hist.slice(-15).reverse()} />
      </section>
    </>
  );
}
