# Schedulr

Built by [Mazhar Guftar](https://github.com/mazharguftar).

Schedulr is a local research simulator for scheduling CPU and GPU workloads. It answers two questions: which waiting task should run next, and where can it run without stranding GPU capacity? A React dashboard shows the decisions made by a Python event simulator. LightGBM supplies runtime estimates for fleet scheduling, and PyTorch supplies the learned policies.

## Run locally

Install **64-bit Python 3.10, 3.11 or 3.12**. From a checkout or fully extracted release, use the command for your operating system.

| Platform | Command from the project root |
| --- | --- |
| Windows | Double-click `start_windows.bat`, or run `py -3.12 launch.py` in PowerShell. |
| Linux or macOS | Run `python3 launch.py`. |

The launcher creates `.venv`, installs dependencies and serves the included frontend and checkpoints. The first launch needs internet access. A CPU is sufficient. Open **http://127.0.0.1:8000** once the server starts. Keep the terminal open during use and press **Ctrl+C** to stop. If the browser reports a refused connection, run the launcher from a terminal and check its startup output.

## Try an experiment

1. **Trace a fleet decision.** In **Overview**, choose a workload, scheduler and task count. Run the simulation, then use **Simulation → Step** to inspect the waiting queue immediately before dispatch. The highlighted row shows the selected task, requested GPU type and share, CPU, RAM and estimated service time.
2. **Compare fleet policies.** In **Comparison**, select two or more algorithms. Each receives the same arrivals, hardware and service estimates. Compare blocked task-seconds, utilization, completions and failures. In a preemptive run, the replay records released resources and the next dispatch.
3. **Run the paper experiment.** Open **Paper experiment**, choose a device count and select **Run live simulation**. The backend executes the baseline and deadline extension sequentially. Each completed simulated second adds a measured point to the dashboard. After both policies finish, use the replay controls or export the measurements as JSON. Start with 20 devices for a shorter run.
4. **Test sensitivity to the scheduling weight.** Expand **Lyapunov weight sensitivity** and select **Run V sweep**. The backend reruns the baseline at each of 14 weights. Each completed experiment adds its mean selected utility and mean reserved edge RAM to the charts. These are local reconstruction metrics.

## Scheduling methods

| Component | What it does |
| --- | --- |
| LightGBM predictor | Estimates elapsed pod lifetime from submission-time information such as CPU, RAM, GPU demand and QoS. A positive observed label is `deletion_time - scheduled_time`, in seconds. This interval may include idle time. |
| Fleet baselines | FCFS orders by arrival, SJF by estimated service time, SRTF by estimated remaining service, priority by QoS, and EDF by deadline. Round robin and MLFQ use time slices. The comparison also includes lookahead, least laxity and a local fragmentation-aware placement baseline. |
| DQN and preemptive DQN | Two learned policies score feasible task and placement pairs. The preemptive policy can reconsider running work on arrivals. The simulator preserves service already received and assumes zero migration and context-switch cost. |
| MA-LHTO reconstruction | Models local execution or offloading to five edge stations. A learned actor proposes routes and resource rates. The simulator enforces CPU, RAM, GPU type and GPU-share constraints. |
| Deadline + MA-LHTO | Extends the baseline with a tardiness penalty during route selection and earliest-deadline ordering among eligible edge requests. QoS-based deadlines of 4, 8, 16 and 32 seconds are experimental inputs. |

The **Prediction** page reports model error by cohort. The bundled all-task predictor has a held-out mean absolute error of 1,483.11 seconds on 726 tasks. A constant training-median estimate scored 1,388.27 seconds on that split. The **DQN training** page supports local retraining and validation.

## Data

| Source | Contents and use |
| --- | --- |
| Alibaba cluster trace, GPU v2023 | Public pod requests and node profiles describe host CPU, memory, GPU model and fractional GPU demand. The bundled base pod table contains 8,152 rows. Chronological splits support predictor training and fleet evaluation. |
| MA-LHTO authors’ release | The four scale traces represent 20, 25, 30 and 1,000 devices over 300 arrival slots. They contain 9,667, 11,856, 14,283 and 180,197 requests respectively. Jobs still running after slot 300 are allowed to finish. |
| Fleet burst replay | Combines the authors’ arrival slots with matching Alibaba pod records and observed lifetimes. Select the chronological Alibaba workload to retain the original arrival spacing. |
| Custom workload | **Workloads** accepts CSV files with `cpu_milli`, `num_gpu` and `gpu_milli`. Optional fields include `name`, `creation_time`, `scheduled_time`, `deletion_time`, `duration_seconds`, `memory_mib`, `gpu_spec`, `qos` and `deadline_seconds`. See the [example CSV](data/example_workload.csv). |

Data sources: [Alibaba GPU cluster trace](https://github.com/alibaba/clusterdata/tree/master/cluster-trace-gpu-v2023) · [MA-LHTO authors’ repository](https://github.com/HE-xiao4333/MA-LHTO).

## Paper and reference results

He et al. studied real-time CPU/GPU scheduling and offloading in a heterogeneous IoT system. Their scalability experiment compared four algorithms on 1,000 devices over 300 arrival slots. Figure 9a reports the first four rows below. The final two rows are archived runs from this project's scale simulator using the released trace, the bundled actor and geometry seed 42. [Original paper in IEEE Transactions on Mobile Computing](https://doi.org/10.1109/TMC.2025.3593250).

| Source | Policy | Last completion (s) | Offloaded requests | Mean GPU fragmentation¹ | Late completions |
| --- | --- | ---: | ---: | ---: | ---: |
| Published | MA-LHTO | 315.508 | 82.9% | — | — |
| Published | DJTCRA | 324.832 | 82.6% | — | — |
| Published | JCOHRA | 328.976 | 74.7% | — | — |
| Published | MA3MCO | 346.231 | 60.7% | — | — |
| Local | MA-LHTO reconstruction | 319.471 | 73.11% | 6.71% | 8,385 |
| Local | Deadline + MA-LHTO | 313.640 | 75.97% | 10.43% | 8,468 |

¹ The local mean covers the first 300 seconds using the reconstruction of Equations 10–11. A dash indicates that Figure 9a does not report that value.

Both local policies completed all 180,197 released requests. The article reports 180,198. The local baseline finished 3.96 seconds later than the published baseline and offloaded 9.79 percentage points fewer requests. The deadline extension shortened the local run by 5.83 seconds while increasing fragmentation and late completions. The authors’ release contains partial learning code. These single-seed results characterize this reconstruction; the full trace also overlaps the actor's training interval.

### Final experiment: Deadline + DQN + MA-LHTO

The final project report compares three policies on the same 180,197 requests from 1,000 devices across five edge stations (300 arrival slots, geometry seed 42). All three rows below use the same NumPy inference path. The hybrid keeps the deadline policy’s decision about which requests to offload. For each edge assignment, it has a 50% chance to review the destination using a frozen DQN score and station load.

| Metric | MA-LHTO reconstruction | Deadline + MA-LHTO | Deadline + DQN + MA-LHTO |
| --- | ---: | ---: | ---: |
| Mean edge GPU fragmentation | 6.73% | 11.29% | **6.07%** |
| Mean edge GPU allocation | 11.08% | 12.07% | 10.40% |
| Requests offloaded | 73.92% | 76.51% | 76.51% |
| Mean arrival-to-completion delay | 1.54 s | 1.66 s | 1.10 s |
| Late completions | 8,537 | 8,130 | 2,665 |
| Last completion | 315.03 s | 317.37 s | 309.19 s |
| Completed requests | 180,197 | 180,197 | 180,197 |

**What changed:** With the same requests offloaded, the hybrid reduced mean fragmentation from **11.29% to 6.07%** and recorded **5,465 fewer late completions** than Deadline + MA-LHTO. Mean edge GPU allocation also fell, from 12.07% to 10.40%. The 50% review setting gave the lowest fragmentation among the settings tested on this trace. The workload overlaps the actor’s training interval, and the experiment measures the combined effect of DQN scoring and load-aware placement. Performance on new traces and the separate contribution of each component remain open questions.

## Reading the charts

- **Paper GPU fragmentation** measures how much available GPU capacity is unusable for pending requests under their CPU and GPU requirements. The simulator averages over requests in each edge pool and weights pools by installed GPU capacity. Hover over a point for the base station, GPU IDs and CPU constraint.
- **Pending memory pressure** divides queued data size by edge RAM capacity. Waiting demand can exceed 100%. The reservation gauges show resources allocated to executing tasks.
- **Offloading and delay** show the share assigned to edge stations and the cumulative mean arrival-to-completion delay. Delay updates when tasks finish, including during the final drain.
- **Fleet fragmentation** counts a waiting single-GPU request when compatible devices collectively have enough free share but no individual device can fit it. One task blocked for ten seconds contributes ten blocked task-seconds. Gauge values describe simulated reservations; physical hardware telemetry would require a separate measurement.

## Reproduce and develop

The launcher serves the checked-in frontend build. To rebuild it after editing React components, run `npm ci` and `npm run build` in `frontend/` with a Node.js version supported by Vite. For frontend development, start the backend with the launcher and run `npm run dev` in `frontend/`.

After the first launch, run the tests and offline experiments from the project root as shown below. In Windows PowerShell, use `..\.venv\Scripts\python.exe` in place of `../.venv/bin/python` after entering the backend directory.

```bash
cd backend
../.venv/bin/python -m unittest discover -s tests
../.venv/bin/python paper_benchmark.py
../.venv/bin/python paper_scale.py
```

| Directory | Contents |
| --- | --- |
| `backend/lab/` | Trace parsing, predictor, fleet environment, learned policies and paper model |
| `backend/main.py`, `backend/paper_scale.py` | Local API, live measurement stream and scalability experiment |
| `frontend/src/` | React dashboard, live charts and decision replay |
| `data/` | Public traces, model checkpoints and reference measurements |
| `backend/tests/` | API, scheduling, allocation and reproduction checks |

The scale export records the input hash, checkpoint hash and seed. The packaged reference measurements support offline verification. Uploaded workloads and saved reports are stored in a local SQLite database and excluded from Git.
