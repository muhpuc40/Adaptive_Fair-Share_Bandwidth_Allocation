# Adaptive Fair-Share Bandwidth Allocation Using Idle-Bandwidth Borrowing

An SDN thesis project using Ryu (OpenFlow 1.3) and Mininet. Every host is
guaranteed a fair share of a shared bottleneck, and hosts that need more can
borrow bandwidth that other hosts are leaving idle. This repository has
Phases 1–3a so far: the environment, the topology, the baseline and static
fair-share controllers, and the OpenFlow meter calibration.

## Folder layout

```
sdn-thesis/
├── topo.py               # Mininet star topology: h1..h5 + server on one OVS switch (100 Mbps links)
├── config.py             # Shared parameters: managed capacity, number of hosts, meter burst
├── run_phase3a.py        # Phase 3a: Scenario A (baseline) vs Scenario B (static fair share)
├── calibrate.py          # Meter / HTB calibration sweep
├── controllers/
│   ├── baseline.py       # Scenario A: L2 learning switch, no rate limiting
│   ├── static_fair.py    # Scenario B: equal per-host share enforced with OpenFlow meters
│   └── calib_meter.py    # Calibration app used by calibrate.py
├── results/              # Thesis data: *.csv, *.txt summaries and controller logs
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
