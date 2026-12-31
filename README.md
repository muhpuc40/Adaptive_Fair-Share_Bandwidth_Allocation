# Adaptive Fair-Share Bandwidth Allocation Using Idle-Bandwidth Borrowing

An SDN thesis project using Ryu (OpenFlow 1.3) and Mininet. Every host is
guaranteed a fair share of a shared bottleneck, and hosts that need more can
borrow bandwidth that other hosts are leaving idle. This repository has
Phases 1–4: the environment and topology, the baseline and static fair-share
controllers, the OpenFlow meter calibration, the adaptive controller with its
staged test, and the repeated experiments (A baseline, B static, C adaptive)
with their analysis.

## Folder layout

```
sdn-thesis/
├── topo.py               # Mininet star topology: h1..h5 + server on one OVS switch (100 Mbps links)
├── config.py             # Shared parameters: managed capacity, number of hosts, meter burst
├── run_phase3a.py        # Phase 3a: Scenario A (baseline) vs Scenario B (static fair share)
├── run_phase3b_test.py   # Phase 3b: staged 60 s test of the adaptive controller, plus diagnostic modes
├── probe.py              # Phase 4: environment probe (is the machine quiet enough to measure?)
├── run_experiments.py    # Phase 4: repeated, interleaved runs of scenarios A, B, C
├── analyze.py            # Phase 4: tables and figures from results/experiments/
├── calibrate.py          # Meter / HTB calibration sweep
├── controllers/
│   ├── baseline.py       # Scenario A: L2 learning switch, no rate limiting
│   ├── static_fair.py    # Scenario B: equal per-host share enforced with OpenFlow meters
│   ├── adaptive.py       # Scenario C: adaptive fair share with idle-bandwidth borrowing
│   ├── static_fixed.py   # Diagnostic: fixed 26 Mbps meters for h1–h3 (mode static26)
│   └── calib_meter.py    # Calibration app used by calibrate.py
├── docs/NOTES.md         # Measured facts behind the design decisions
├── results/              # Thesis data: *.csv, *.txt summaries and controller logs
│   ├── experiments/      # Phase 4 runs: runs.csv and per-run CSVs
│   ├── figures/          # Phase 4 figures (created by analyze.py)
│   ├── diag_archive/     # Archived output of the Phase 3b diagnostic runs
│   ├── phase4_probes/    # Timeline of every probe (created by probe.py)
│   └── raw/              # Raw iperf3 JSON per run (git-ignored)
└── requirements.txt      # pip freeze of the ryu-env virtualenv
```

## Setup (Ubuntu 22.04)

```bash
sudo apt update
sudo apt install -y mininet openvswitch-switch iperf3 python3-venv git

git clone https://github.com/muhpuc40/Adaptive_Fair-Share_Bandwidth_Allocation.git sdn-thesis
cd sdn-thesis

python3 -m venv ryu-env
source ryu-env/bin/activate
pip install --upgrade pip wheel "setuptools==58.2.0"
# Ryu 4.34's setup.py fails under pip's default build isolation:
pip install --no-build-isolation ryu==4.34
pip install -r requirements.txt
```

### Ryu compatibility fixes

Ryu 4.34 is no longer maintained, so it needs these fixes to run on a current system:

- **Ryu 4.34 installed with `--no-build-isolation`**, so that it builds against
  the setuptools in the venv (58.2.0).
- **eventlet 0.33.3**: newer eventlet releases break Ryu.
- **dnspython 2.2.1**: newer releases are incompatible with eventlet 0.33.3.
- **Patch to `ryu/app/wsgi.py`**: eventlet ≥ 0.30.3 removed
  `eventlet.wsgi.ALREADY_HANDLED`, so the import needs a fallback. In
  `ryu-env/lib/python3.10/site-packages/ryu/app/wsgi.py`, class
  `_AlreadyHandledResponse`:

  ```python
  try:
      from eventlet.wsgi import ALREADY_HANDLED
  except ImportError:  # removed in eventlet >= 0.30.3
      ALREADY_HANDLED = []
  ```

## Running

Mininet needs root. The scripts start `ryu-env/bin/ryu-manager` themselves.

```bash
# Topology only (with a controller already listening on 127.0.0.1:6653)
ryu-env/bin/ryu-manager --ofp-tcp-listen-port 6653 controllers/baseline.py   # terminal 1
sudo python3 topo.py              # terminal 2: pingall, then the Mininet CLI
sudo python3 topo.py --no-cli     # pingall, then exit

# Phase 3a: baseline vs static fair share
sudo python3 run_phase3a.py
sudo python3 run_phase3a.py --scenario static_fair --duration 20

# Phase 3b: staged test of the adaptive controller
sudo python3 run_phase3b_test.py

# Phase 4: environment probe (exit code 1 if the machine is too noisy)
sudo python3 probe.py

# Phase 4: full series, 5 repeats of A, B, C (about 2 minutes per run or probe)
sudo python3 run_experiments.py --repeats 5 --probe-every 1
sudo python3 run_experiments.py --repeats 5 --probe-every 1 --resume   # after a crash or noisy probe
sudo python3 run_experiments.py --rerun-suspect --probe-every 1        # repeat runs that are not clean

# Phase 4: tables and figures (no root; needs the venv's matplotlib)
ryu-env/bin/python analyze.py

# Meter calibration (about 40–50 minutes)
sudo python3 calibrate.py
sudo python3 calibrate.py --resume
```

Output goes to `results/` (see the docstring at the top of each script).

## Calibration decision

Calibration results are in `results/calibration_report.txt` and `results/calibration_summary.csv`.

- Measured TCP capacity of the topology is about 86 Mbps, not the nominal 100 Mbps.
- With a burst of 10000 kbit or more, OVS meters keep TCP within ±3 % at
  10–80 Mbps. With a 2000 kbit burst, h1 got only 58 % of a 20 Mbps target.

Values used (`config.py`):

| Parameter | Value |
|---|---|
| Managed capacity C | **80 Mbps**: below 86 Mbps, so the meters set the shares, not the link |
| Static share (C / 5 hosts) | **16 Mbps** |
| Meter burst size | **10000 kbit** |

## Adaptive controller (`controllers/adaptive.py`)

It uses the same switch pipeline and per-host meters as `static_fair.py`, but
changes the meter rates at run time. Once per second it reads the flow byte
counters, which count packets before the meter can drop them, so they show what
each host *tries* to send. It then:

- marks a host active as soon as it offers more than 0.5 Mbps, and idle after 3
  consecutive polls below that;
- gives each idle host a 1 Mbps floor and splits the rest equally among the
  active hosts: 76 Mbps for one, 38.5 each for two, 26 each for three;
- returns every host to the static 16 Mbps share if nobody is active;
- sends a meter update only when a rate changes by more than 5 %.

The parameters are in `config.py`. Each start overwrites
`results/adaptive_log.csv` (one row per poll) and `results/adaptive_events.csv`
(one row per meter change).

`controllers/static_fixed.py` is a diagnostic controller, not a thesis scenario.
Its meters are fixed at 26 Mbps for h1–h3 and 1 Mbps for h4/h5, and are never
modified.

## Phase 3b test (`run_phase3b_test.py`)

One 60 s TCP scenario: h1 sends for 0–60 s, h2 for 15–45 s and h3 for 30–60 s.
This gives four phases: P1 (h1), P2 (h1+h2), P3 (h1+h2+h3) and P4 (h1+h3).
Phase means leave out the first 5 s of each phase (`--settle`).

| `--mode` | Controller | Purpose |
|---|---|---|
| `adaptive` (default) | `adaptive.py` | The actual Phase 3b test |
| `static26` | `static_fixed.py` | Diagnostic: 26 Mbps meters that never change. Is the adaptive logic the cause of unfairness? |
| `scripted` | `static_fair.py` | Diagnostic: replays the adaptive meter changes at fixed times with `ovs-ofctl`. `--scale S` multiplies the active hosts' rates. At scale 1.0 this is the Phase 4 probe |
| `prewarm` | `adaptive.py` | Diagnostic: raises meter 3 to 26 Mbps at 25 s, before h3 starts. Is TCP starting under the 1 Mbps floor the cause? |

Output names are `results/phase3b<tag>_*`. The tag is empty for `adaptive`, and
`_static26`, `_scripted`, `_scripted_s<S>` or `_prewarm` for the others.

### Timeline columns (`phase3b<tag>_timeline.csv`)

One row per second; row `t_s` covers [t, t+1).

| Column | Meaning |
|---|---|
| `t_s`, `phase` | Scenario second and phase name |
| `h<i>_mbps`, `total_mbps` | Throughput measured by iperf3, at the receiver when available |
| `h<i>_retx`, `h<i>_cwnd_kB`, `h<i>_rtt_ms` | Sender's TCP retransmits, congestion window and RTT |
| `h<i>_rwnd_lim_pct`, `h<i>_sndbuf_lim_pct` | Share of TCP busy time limited by the receive window / send buffer |
| `h<i>_snd_wnd_kB`, `h<i>_unacked` | Window advertised by the receiver; segments in flight |
| `m<i>_rate_kbps`, `m<i>_burst_kbit` | Meter configuration at the end of the second |
| `m<i>_in_bytes`, `m<i>_in_mbps` | Traffic that reached the meter |
| `m<i>_drop_bytes`, `m<i>_drop_mbps` | Traffic the meter dropped |
| `m<i>_reset` | 1 if the meter was modified in this second. OVS then resets its counters, so in/drop are slightly under-counted |
| `srvq_backlog_kB`, `srvq_drops` | Queue length and drops on the switch port to the server |

### CPU columns (`phase3b<tag>_cpu.csv`)

| Column | Meaning |
|---|---|
| `cpu_*`, `cpu<n>_*` | All CPUs together, and each CPU separately |
| `*_busy`, `*_softirq`, `*_iowait`, `*_steal` | % of CPU time; busy is everything except idle and iowait |
| `proc_<name>` | CPU % of a process (100 = one full core): `iperf3-c:<host>` clients, `iperf3-s:<port>` servers, `ovs-vswitchd`, `ryu-manager`, `ksoftirqd/<n>` |

Each run also appends a per-phase summary to
`results/cpu_test_summary_<nproc>cpu.txt`.

## Phase 4: environment probe (`probe.py`)

Throughput in Mininet depends on what else the laptop is doing. The probe runs
`run_phase3b_test.py --mode scripted --scale 1.0`, where the meter changes are
fixed in advance, so h1–h3 should get equal shares in P3. If the P3 Jain index
is below 0.99, the environment is noisy: plug in the charger, select High
performance, close other applications, or run later.

## Phase 4: experiments (`run_experiments.py`)

Scenarios: **A** `baseline.py` (no meters), **B** `static_fair.py` (16 Mbps per
host), **C** `adaptive.py`. Each run is the staged traffic of Phase 3b, using the
same code. In addition h5, otherwise idle, pings the server every 0.2 s for
latency and loss. The order is A,B,C,A,B,C,… so that drift does not favour one
scenario, and `mn -c` runs before every run.

- **Probe:** before the first and after the last run, and with `--probe-every K`
  after every K repeats. A noisy probe stops the series unless `--force`.
- **`noisy`:** `True` if the probe before or after the run was below 0.99.
  Blank if one of them is missing; such a run is not counted as clean.
- **`suspect`:** h1 alone (P1) was below 80 (A), 14 (B) or 70 (C) Mbps.
- **`--resume`** does only the missing runs. Within 30 minutes of the last run
  it continues the same session, so earlier runs still get their second probe.
- **`--rerun-suspect`** repeats runs that are suspect, noisy or lack a probe.
  The repeat is stored as `<scenario>_rep<k>_try2`; the old run is kept.

Files in `results/experiments/`:

| File | Content |
|---|---|
| `runs.csv` | One row per run and probe, in time order, with the tags above |
| `<tag>_timeline.csv` | The Phase 3b timeline columns plus `cpu_busy_pct`, `ping_rtt_ms`, `ping_lost` |
| `<tag>_phases.csv` | Per phase: Mbps per host, total, utilization of C, Jain, sending hosts, RTT mean/p95, ping loss, retransmits, CPU |
| `C_*_reaction.csv` | `alloc_s` (event to meter change) and `conv_s` (event to within 10 % of the target) |
| `C_*_adaptive_log.csv`, `C_*_adaptive_events.csv` | Controller logs of that run |

Phase metrics leave out the first 5 s of each phase. The exception is
`retx_total_full`, which counts retransmits over the whole phase. Raw iperf3,
ping and controller output is in `results/raw/experiments/` (git-ignored).

## Phase 4: analysis (`analyze.py`)

Reports mean ± sample standard deviation for **clean** runs (not noisy, not
suspect) and for **all** finished runs separately, with the number of runs in
every cell. It writes `results/summary.csv`, `results/summary.md` and the figures
`results/figures/<name>_clean.png` and `<name>_all.png`: throughput over time,
utilization, Jain index, latency with retransmits, and reaction time of C.

It also derives two values from the timelines: the mean utilization of the whole
run (all 60 s, nothing skipped), and the TCP retransmit rate (retransmits /
delivered packets, where packets = delivered bytes / 1448). Utilization is
relative to the managed 80 Mbps, so the unmanaged scenario A can exceed 100 %.

## Diagnostic archive (`results/diag_archive/`)

Output of diagnostic runs, kept as evidence and not used as thesis results. From
14 December 2026:

- `phase3b_prewarm_*`, `phase3b_scripted_*` (scale 1.0) and
  `phase3b_scripted_s0.5_*` (scale 0.5);
- `cpu_test_summary_2cpu.txt`: per-phase CPU and throughput for those runs and
  for the adaptive run of the same day;
- `raw/`: their raw iperf3 JSON (git-ignored).

`probe_20261231/` holds the full output of the probe of 31 December 2026 (clean,
P3 Jain 1.000).

New diagnostic runs and probes still write to `results/phase3b_scripted*` etc.
and append to `results/cpu_test_summary_<n>cpu.txt`. Those files are git-ignored;
move them into the archive to keep them. The timeline of every probe is kept in
`results/phase4_probes/`.
