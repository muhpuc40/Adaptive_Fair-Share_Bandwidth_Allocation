#!/usr/bin/env python3
"""
Phase 3b test: adaptive idle-bandwidth borrowing (controllers/adaptive.py).

One staged TCP scenario, 60 s, iperf3 from hosts to the server:

    t =  0 s   h1 starts                         -> h1 alone
    t = 15 s   h2 joins                          -> h1 + h2
    t = 30 s   h3 joins                          -> h1 + h2 + h3
    t = 45 s   h2 stops                          -> h1 + h3
    t = 60 s   h1 and h3 end

Expected allocation (config.py: C = 80, floor = 1, 5 hosts):
    one active    (80 - 4*1)/1 = 76   Mbps
    two active    (80 - 3*1)/2 = 38.5 Mbps each
    three active  (80 - 2*1)/3 = 26   Mbps each

Modes (--mode):
  adaptive  (default) controllers/adaptive.py, the normal Phase 3b run.
  static26  control experiment: controllers/static_fixed.py, meters fixed at
            26 Mbps for h1/h2/h3 (1 Mbps for h4/h5), never modified. Same
            staged schedule. If h3 still lags in P3, the adaptive logic is
            not the cause.
  prewarm   adaptive controller, but at t = PREWARM_AT_S (25 s) the script
            sets meter 3 to 26 Mbps with ovs-ofctl, i.e. before h3 starts
            sending at 30 s. The controller does not touch meter 3 until its
            own 1 -> 26 change at ~31 s (same rate). If h3 is fine here, the
            cause is TCP starting under the 1 Mbps floor.
  scripted  controllers/static_fair.py (meters 1-5 at the static 16 Mbps, no
            polling, no MODIFY from the controller). The script changes the
            meters only with ovs-ofctl mod-meter at fixed times (SCRIPT
            below), replaying what adaptive produced in the last run;
            decreases are sent before increases, burst stays 10000 kbit.
            --scale S multiplies every scripted rate by S (the 1 Mbps idle
            floor and the burst stay as they are; the TCP traffic itself is
            unchanged), to see whether fairness returns at lower total load.

CPU diagnostics (every mode, CpuSampler below): once per second
  - /proc/stat           : per-CPU and total busy %, softirq %, iowait %,
                           steal % (busy = everything except idle + iowait)
  - /proc/<pid>/stat     : CPU % (utime + stime; 100 = one full core) of
                           the iperf3 clients and servers, ovs-vswitchd,
                           ryu-manager and the ksoftirqd threads
  After the Phase 3b summary one compact block per run is printed and
  appended to results/cpu_test_summary_<nproc>cpu.txt; the per-second CPU
  data goes to results/phase3b<tag>_cpu.csv.

The script
  1. starts ryu-manager with the mode's controller,
  2. builds topo.py, checks pingall, starts one iperf3 server per client,
  3. runs the staged scenario with `iperf3 --json -i 1 --get-server-output`
     (throughput from the receiving side = server; retransmits, cwnd and RTT
     from the sending side = client),
  4. samples once per second during the run (Sampler below):
       - ovs-ofctl meter-stats  : per meter 1-5 bytes in / band-dropped bytes
       - ovs-ofctl dump-meters  : per meter rate (kbps) and burst (kbit)
       - tc -s qdisc s1-eth6    : backlog and drops of the server-link queue
       - ss -tin on h1..h3      : sender TCP state incl. rwnd_limited /
                                  sndbuf_limited time (lossless limits that
                                  neither meters nor retransmits show)
  5. writes the per-second timeline and prints a summary.

Note on meter counters: OVS resets a meter's byte/packet counters (but not
its duration) on every OFPMC_MODIFY - in phase3b_ovs.txt meter 2 shows 0 bytes
in although h2 sent 112 MB through it. A second is treated as containing a
reset when a counter went down, the configured rate changed, or a MODIFY is
known to have happened in it (controller event log / prewarm). For that second
only what was counted since the reset is used (a slight under-count, flagged
in column m<i>_reset).

Results (<tag> is "" for adaptive, "_static26", "_prewarm" or "_scripted"
otherwise; "_scripted_s<S>" when --scale S is not 1):
  results/phase3b<tag>_timeline.csv  one row per second
  results/phase3b<tag>_samples.txt   raw text of every 1-s sample
  results/phase3b<tag>_ryu.log       controller log
  results/phase3b<tag>_ovs.txt       final flows / meters / meter counters
  results/phase3b<tag>_cpu.csv       per-second CPU / process CPU
  results/cpu_test_summary_<n>cpu.txt  one block appended per run
  results/adaptive_log.csv           controller (adaptive, prewarm only)
  results/adaptive_events.csv        controller (adaptive, prewarm only)
  results/raw/phase3b<tag>/*.json    raw iperf3 output

Usage (needs root for Mininet):
  sudo python3 run_phase3b_test.py                     # adaptive
  sudo python3 run_phase3b_test.py --mode static26
  sudo python3 run_phase3b_test.py --mode prewarm
  sudo python3 run_phase3b_test.py --mode scripted
  sudo python3 run_phase3b_test.py --mode scripted --scale 0.5
  sudo python3 run_phase3b_test.py --settle 0          # phase means over full phase
"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import threading
import time

from mininet.clean import cleanup
from mininet.log import info, setLogLevel

import config
# Reuse the controller/iperf helpers from Phase 3a so both phases start Ryu
# and talk to OVS in exactly the same way.
from run_phase3a import RESULTS, ovs, port_open, start_ryu, stop_ryu
from topo import SERVER_IP, build_net

MODES = {
    # mode: (ryu app, file tag)
    "adaptive": ("adaptive", ""),
    "static26": ("static_fixed", "_static26"),
    "prewarm":  ("adaptive", "_prewarm"),
    "scripted": ("static_fair", "_scripted"),
}
# scripted: {scenario second: {meter: rate Mbps}}, replaying the meter
# changes of the last adaptive run (h2 was released ~3 s after it stopped).
# Before t = 0 all meters are at static_fair's 16 Mbps, as with adaptive.
SCRIPT = {
    0:  {1: 76.0, 2: 1.0, 3: 1.0, 4: 1.0, 5: 1.0},
    15: {1: 38.5, 2: 38.5},
    30: {1: 26.0, 2: 26.0, 3: 26.0},
    48: {1: 38.5, 2: 1.0, 3: 38.5},
}
PREWARM_AT_S = 25          # prewarm: when meter 3 is raised (h3 starts at 30)
PREWARM_KBPS = 26_000

CTRL_PORT = 6653
BASE_IPERF_PORT = 5201
TOTAL_S = 60
METERS = [1, 2, 3, 4, 5]
PING_INTERVAL_S = 0.2       # optional latency ping (execute_run ping_host)
SERVER_SW_PORT = "s1-eth6"  # switch port towards the server (shared link)

# Schedule: host -> (start time s, run length s). h2: 15..45, h3: 30..60.
SCHEDULE = {"h1": (0, 60), "h2": (15, 30), "h3": (30, 30)}
HOSTS = list(SCHEDULE)

# Phases: (name, start s, end s, hosts that send in this phase).
PHASES = [
    ("P1 h1",       0, 15, ["h1"]),
    ("P2 h1+h2",   15, 30, ["h1", "h2"]),
    ("P3 h1+h2+h3", 30, 45, ["h1", "h2", "h3"]),
    ("P4 h1+h3",   45, 60, ["h1", "h3"]),
]

# Changes to time: (label, time s, host whose state changes = the trigger).
# The controller's reaction is the first meter change for the trigger host
# after the event.
EVENTS = [
    ("t=0  h1 starts",  0, "h1"),
    ("t=15 h2 joins",  15, "h2"),
    ("t=30 h3 joins",  30, "h3"),
    ("t=45 h2 stops",  45, "h2"),
]


# ---------------------------------------------------------------------- #
# Expected values (same formula as compute_allocation() in adaptive.py;
# repeated here because that module needs Ryu, which system Python lacks)
# ---------------------------------------------------------------------- #
def expected_share(n_active, mode="adaptive", scale=1.0):
    if mode == "static26":
        return 26.0
    n_idle = config.N_HOSTS - n_active
    share = (config.CAPACITY_MBPS - n_idle * config.IDLE_FLOOR_MBPS) / n_active
    # scripted --scale: the active hosts' rates are scaled, the floor is not.
    return share * scale if mode == "scripted" else share


def scaled_script(script, scale):
    """SCRIPT with every rate multiplied by scale, except the idle floor."""
    return {t: {m: (mbps if mbps == config.IDLE_FLOOR_MBPS else mbps * scale)
                for m, mbps in changes.items()}
            for t, changes in script.items()}


def jain(values):
    """Jain's fairness index: (sum x)^2 / (n * sum x^2). 1 = perfectly equal,
    1/n = one host gets everything."""
    values = [v for v in values if v is not None]
    if not values or sum(v * v for v in values) == 0:
        return float("nan")
    return sum(values) ** 2 / (len(values) * sum(v * v for v in values))


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else float("nan")


# ---------------------------------------------------------------------- #
# Parsers for the 1-s samples
# ---------------------------------------------------------------------- #
def parse_meter_stats(text):
    """ovs-ofctl meter-stats -> {meter: dict(bytes_in, pkts_in, duration,
    drop_bytes, drop_pkts)} (band 0 = the single drop band)."""
    out = {}
    for m in re.finditer(
            r"meter:(\d+) .*?packet_in_count:(\d+) byte_in_count:(\d+) "
            r"duration:([\d.]+)s bands:\s*0: packet_count:(\d+) "
            r"byte_count:(\d+)", text, re.S):
        mid, pin, bin_, dur, dpk, dby = m.groups()
        out[int(mid)] = dict(pkts_in=int(pin), bytes_in=int(bin_),
                             duration=float(dur), drop_pkts=int(dpk),
                             drop_bytes=int(dby))
    return out


def parse_meter_config(text):
    """ovs-ofctl dump-meters -> {meter: (rate kbps, burst kbit)}."""
    out = {}
    for m in re.finditer(r"meter=(\d+).*?rate=(\d+)(?: burst_size=(\d+))?",
                         text, re.S):
        out[int(m.group(1))] = (int(m.group(2)),
                                int(m.group(3)) if m.group(3) else None)
    return out


def parse_tc(text):
    """tc -s qdisc show dev X -> (total drops, max backlog bytes,
    max backlog packets) over all qdiscs of that device."""
    drops = sum(int(d) for d in re.findall(r"dropped (\d+)", text))
    bl = [(int(b), int(p)) for b, p in
          re.findall(r"backlog (\d+)b (\d+)p", text)]
    return (drops, max((b for b, _ in bl), default=0),
            max((p for _, p in bl), default=0))


def _ss_num(line, key):
    m = re.search(rf"\b{key}:([\d.]+)", line)
    return float(m.group(1)) if m else None


def parse_ss(text):
    """ss -tin output -> state of the iperf3 data socket (the connection
    with the most bytes_acked; the other one is iperf3's control socket).
    Times (busy, rwnd_limited, sndbuf_limited) are cumulative ms since the
    connection started."""
    lines = text.splitlines()
    best = None
    for i in range(len(lines) - 1):
        if not lines[i].startswith("ESTAB"):
            continue
        info_line = lines[i + 1]
        acked = _ss_num(info_line, "bytes_acked") or 0
        if best is None or acked > best[0]:
            best = (acked, info_line)
    if best is None:
        return None
    line = best[1]
    busy = _ss_num(line, "busy")
    # ss prints rwnd_limited / sndbuf_limited only when they are non-zero.
    zero = 0.0 if busy is not None else None
    rtt = re.search(r"\brtt:([\d.]+)/", line)
    return dict(
        bytes_acked=best[0],
        cwnd=_ss_num(line, "cwnd"),
        rtt_ms=float(rtt.group(1)) if rtt else None,
        snd_wnd=_ss_num(line, "snd_wnd"),
        unacked=_ss_num(line, "unacked"),
        busy_ms=busy,
        rwnd_ms=_ss_num(line, "rwnd_limited") or zero,
        sndbuf_ms=_ss_num(line, "sndbuf_limited") or zero,
        delivery_mbps=_parse_rate(line, "delivery_rate"),
    )


def _parse_rate(line, key):
    m = re.search(rf"\b{key} ([\d.]+)([KMG]?)bps", line)
    if not m:
        return None
    scale = {"": 1e-6, "K": 1e-3, "M": 1, "G": 1e3}[m.group(2)]
    return float(m.group(1)) * scale


# ---------------------------------------------------------------------- #
# Once-per-second sampler (background thread)
# ---------------------------------------------------------------------- #
class Sampler(threading.Thread):
    """Takes one sample at t0 + k for k = 0..TOTAL_S (relative seconds).

    Each sample: meter stats, meter config, server-link qdisc, and ss on
    h1..h3. Parsed values go to self.samples[k]; the raw text is appended to
    raw_path so every number can be checked afterwards.
    """

    def __init__(self, net, t0, raw_path, prewarm=False, script=None):
        super().__init__(daemon=True)
        self.net, self.t0, self.raw_path = net, t0, raw_path
        self.prewarm = prewarm
        self.script = script or {}
        # Rate (kbps) last set per meter; static_fair starts at 16 Mbps.
        self.cur_kbps = {m: int(round(config.STATIC_SHARE_MBPS * 1000))
                         for m in METERS}
        self.script_log = []  # (epoch, meter, old kbps, new kbps, rc)
        self.samples = {}
        self.stop_evt = threading.Event()
        self.prewarm_epoch = None

    def run(self):
        with open(self.raw_path, "w") as raw:
            for k in range(TOTAL_S + 1):
                delay = self.t0 + k - time.time()
                if delay > 0 and self.stop_evt.wait(delay):
                    return
                if self.prewarm and k == PREWARM_AT_S:
                    self._prewarm(raw)
                if k in self.script:
                    self._apply_script(k, raw)
                self.samples[k] = self._sample(k, raw)

    def _apply_script(self, k, raw):
        """Send the scripted meter changes for second k with ovs-ofctl,
        lower rates first so the sum never briefly exceeds C."""
        changes = [(m, int(round(mbps * 1000)))
                   for m, mbps in self.script[k].items()]
        changes.sort(key=lambda c: c[1] - self.cur_kbps[c[0]])
        for m, kbps in changes:
            cmd = ("ovs-ofctl -O OpenFlow13 mod-meter s1 "
                   f"meter={m},kbps,burst,stats,bands=type=drop,"
                   f"rate={kbps},burst_size={config.METER_BURST_KBIT}")
            r = subprocess.run(cmd, shell=True, capture_output=True,
                               text=True)
            ts = time.time()
            self.script_log.append((ts, m, self.cur_kbps[m], kbps,
                                    r.returncode))
            raw.write(f"##### SCRIPT t={ts - self.t0:.2f} meter {m}: "
                      f"{self.cur_kbps[m]} -> {kbps} kbps rc={r.returncode} "
                      f"{cmd}\n{r.stdout}{r.stderr}\n")
            info(f"*** t={ts - self.t0:5.2f}s  script: meter {m} "
                 f"{self.cur_kbps[m]} -> {kbps} kbps (rc={r.returncode})\n")
            self.cur_kbps[m] = kbps

    def _prewarm(self, raw):
        cmd = ("ovs-ofctl -O OpenFlow13 mod-meter s1 "
               f"meter=3,kbps,burst,stats,bands=type=drop,"
               f"rate={PREWARM_KBPS},burst_size={config.METER_BURST_KBIT}")
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        self.prewarm_epoch = time.time()
        raw.write(f"##### PREWARM t={self.prewarm_epoch - self.t0:.2f} "
                  f"rc={r.returncode} {cmd}\n{r.stdout}{r.stderr}\n")
        info(f"*** t={self.prewarm_epoch - self.t0:5.2f}s  prewarm: meter 3 "
             f"-> {PREWARM_KBPS} kbps (rc={r.returncode})\n")

    def _sample(self, k, raw):
        ts = time.time()
        mstats = ovs("ovs-ofctl -O OpenFlow13 meter-stats s1")
        mconf = ovs("ovs-ofctl -O OpenFlow13 dump-meters s1")
        tc = ovs(f"tc -s qdisc show dev {SERVER_SW_PORT}")
        ss = {}
        for h in HOSTS:
            p = self.net.get(h).popen(["ss", "-tin", "dst", SERVER_IP],
                                      stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL)
            ss[h] = p.communicate(timeout=5)[0].decode()
        raw.write(f"##### k={k} t={ts - self.t0:.3f}\n"
                  f"--- meter-stats\n{mstats}\n--- dump-meters\n{mconf}\n"
                  f"--- tc {SERVER_SW_PORT}\n{tc}\n")
        for h in HOSTS:
            raw.write(f"--- ss {h}\n{ss[h]}\n")
        raw.flush()
        return dict(t=ts - self.t0, meters=parse_meter_stats(mstats),
                    config=parse_meter_config(mconf), tc=parse_tc(tc),
                    ss={h: parse_ss(ss[h]) for h in HOSTS})


# ---------------------------------------------------------------------- #
# CPU diagnostics: /proc/stat and /proc/<pid>/stat, once per second
# ---------------------------------------------------------------------- #
CLK_TCK = os.sysconf("SC_CLK_TCK")
# /proc/stat cpu fields: user nice system idle iowait irq softirq steal ...
# (guest / guest_nice are already included in user / nice).
_IDLE, _IOWAIT, _SOFTIRQ, _STEAL = 3, 4, 6, 7


def read_proc_stat():
    """{'cpu': [jiffies...], 'cpu0': [...], ...} from /proc/stat."""
    out = {}
    with open("/proc/stat") as f:
        for line in f:
            if not line.startswith("cpu"):
                break
            name, *vals = line.split()
            out[name] = [int(v) for v in vals[:8]]
    return out


def cpu_pcts(a, b):
    """Percentages of one CPU line between two /proc/stat readings."""
    d = [y - x for x, y in zip(a, b)]
    tot = sum(d)
    if tot <= 0:
        return None
    return dict(busy=100 * (tot - d[_IDLE] - d[_IOWAIT]) / tot,
                softirq=100 * d[_SOFTIRQ] / tot,
                iowait=100 * d[_IOWAIT] / tot,
                steal=100 * d[_STEAL] / tot)


def _proc_label(pid, ryu_pid):
    """Name a process we track, or None. iperf3 is told apart by its
    command line: client -> 'iperf3-c:<host>' (from its port),
    server -> 'iperf3-s:<port>'."""
    try:
        with open(f"/proc/{pid}/comm") as f:
            comm = f.read().strip()
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            argv = f.read().decode(errors="replace").split("\0")
    except OSError:
        return None
    if comm == "iperf3":
        port = argv[argv.index("-p") + 1] if "-p" in argv[:-1] else "?"
        if "-c" in argv:
            try:
                return f"iperf3-c:{HOSTS[int(port) - BASE_IPERF_PORT]}"
            except (ValueError, IndexError):
                return f"iperf3-c:{port}"
        return f"iperf3-s:{port}"
    if comm == "ovs-vswitchd":
        return "ovs-vswitchd"
    if comm.startswith("ksoftirqd/"):
        return comm
    if pid == ryu_pid or any("ryu-manager" in a for a in argv[:2]):
        return "ryu-manager"
    return None


def read_proc_ticks(pid):
    """utime + stime of a process in clock ticks, or None if it is gone."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            data = f.read()
    except OSError:
        return None
    # comm (field 2) may contain spaces: split after the last ')'.
    fields = data[data.rindex(")") + 2:].split()
    return int(fields[11]) + int(fields[12])  # fields 14, 15 of stat(5)


def cpu_mhz():
    """Mean current clock over all CPUs (MHz), from /proc/cpuinfo, falling
    back to cpufreq's scaling_cur_freq."""
    with open("/proc/cpuinfo") as f:
        mhz = [float(v) for v in re.findall(r"^cpu MHz\s*:\s*([\d.]+)",
                                            f.read(), re.M)]
    if not mhz:
        base = "/sys/devices/system/cpu"
        for d in sorted(os.listdir(base)):
            p = os.path.join(base, d, "cpufreq", "scaling_cur_freq")
            if re.fullmatch(r"cpu\d+", d) and os.path.exists(p):
                with open(p) as f:
                    mhz.append(int(f.read()) / 1000)
    return sum(mhz) / len(mhz) if mhz else float("nan")


def cpu_model():
    r = subprocess.run(["lscpu"], capture_output=True, text=True)
    m = re.search(r"^Model name:\s*(.+)$", r.stdout, re.M)
    return m.group(1).strip() if m else "unknown"


class CpuSampler(threading.Thread):
    """Reads /proc/stat and the tracked processes' /proc/<pid>/stat at
    t0 + k for k = 0..TOTAL_S. Interval k ([k, k+1)) is the difference
    between readings k and k+1 and goes to self.intervals[k] as
    dict(cpus={name: pcts}, procs={label: CPU %}). Process CPU % is per
    label (several pids of the same label are added), 100 = one core."""

    def __init__(self, t0, ryu_pid):
        super().__init__(daemon=True)
        self.t0, self.ryu_pid = t0, ryu_pid
        self.intervals = {}
        self.stop_evt = threading.Event()
        self.labels = {}  # pid -> (label or None = not tracked, first seen)

    def _scan(self):
        # Mininet starts iperf3 as mnexec, which then execs: an untracked
        # pid is looked at again during its first 3 s before it is ignored.
        now = time.time()
        for d in os.listdir("/proc"):
            if not d.isdigit():
                continue
            pid = int(d)
            old = self.labels.get(pid)
            if old is None or (old[0] is None and now - old[1] < 3):
                label = _proc_label(pid, self.ryu_pid)
                self.labels[pid] = (label, old[1] if old else now)

    def _read(self):
        self._scan()
        ticks = {}
        for pid, (label, _) in self.labels.items():
            if label:
                t = read_proc_ticks(pid)
                if t is not None:
                    ticks[pid] = (label, t)
        return time.time(), read_proc_stat(), ticks

    def run(self):
        prev = None
        for k in range(TOTAL_S + 1):
            delay = self.t0 + k - time.time()
            if delay > 0 and self.stop_evt.wait(delay):
                return
            cur = self._read()
            if prev is not None:
                self.intervals[k - 1] = self._diff(prev, cur)
            prev = cur

    @staticmethod
    def _diff(a, b):
        dt = b[0] - a[0]
        cpus = {n: cpu_pcts(a[1][n], b[1][n]) for n in b[1] if n in a[1]}
        procs = {}
        for pid, (label, t1) in b[2].items():
            # A pid that appeared during the interval counts from 0.
            t_prev = a[2][pid][1] if pid in a[2] else 0
            procs[label] = (procs.get(label, 0.0)
                            + 100 * (t1 - t_prev) / CLK_TCK / dt)
        return dict(cpus=cpus, procs=procs)


def meter_deltas(samples, k, mid, modifies=()):
    """Bytes in / dropped bytes for meter mid between sample k and k+1.
    modifies: times (s, scenario clock) of known MODIFYs of this meter.
    Returns (bytes_in, drop_bytes, reset_flag) or None."""
    a, b = samples.get(k), samples.get(k + 1)
    if not a or not b or mid not in a["meters"] or mid not in b["meters"]:
        return None
    ma, mb = a["meters"][mid], b["meters"][mid]
    reset = (any(mb[c] < ma[c] for c in ("bytes_in", "pkts_in", "drop_bytes"))
             or a["config"].get(mid) != b["config"].get(mid)
             or any(a["t"] <= tm < b["t"] for tm in modifies))
    if reset:
        # Stats were reset by a MODIFY in between: count since the reset.
        return mb["bytes_in"], mb["drop_bytes"], 1
    return (mb["bytes_in"] - ma["bytes_in"],
            mb["drop_bytes"] - ma["drop_bytes"], 0)


def ss_delta(samples, k, h, key):
    """Increase of a cumulative ss time counter (ms) from sample k to k+1."""
    a, b = samples.get(k), samples.get(k + 1)
    if not a or not b:
        return None
    sa, sb = a["ss"].get(h), b["ss"].get(h)
    if not sb or sb.get(key) is None:
        return None
    prev = (sa or {}).get(key) or 0
    # New connection between the samples (previous belongs to nothing).
    if sa is None or sb["bytes_acked"] < sa["bytes_acked"]:
        prev = 0
    return sb[key] - prev


# ---------------------------------------------------------------------- #
# Running the scenario (functions below are shared with run_experiments.py)
# ---------------------------------------------------------------------- #
def run_scenario(net, t0, raw_dir):
    """Launch the iperf3 clients on schedule relative to t0. Returns
    {host: (launch epoch, iperf3 JSON dict)}."""
    procs, launched = {}, {}
    for host in sorted(HOSTS, key=lambda h: SCHEDULE[h][0]):
        start, length = SCHEDULE[host]
        delay = t0 + start - time.time()
        if delay > 0:
            time.sleep(delay)
        port = BASE_IPERF_PORT + HOSTS.index(host)
        cmd = ["iperf3", "-c", SERVER_IP, "-p", str(port), "-t", str(length),
               "-i", "1", "--json", "--get-server-output"]
        launched[host] = time.time()
        procs[host] = net.get(host).popen(cmd, stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE)
        info(f"*** t={launched[host] - t0:5.2f}s  {host} starts "
             f"({length}s to port {port})\n")

    results = {}
    for host, p in procs.items():
        out, err = p.communicate(timeout=TOTAL_S + 30)
        raw = out.decode()
        with open(os.path.join(raw_dir, f"{host}.json"), "w") as f:
            f.write(raw)
        data = json.loads(raw)
        if "error" in data:
            raise RuntimeError(f"iperf3 {host}: {data['error']} {err.decode()}")
        results[host] = (launched[host], data)
    return results


def _second(t0, launched, start):
    return int(round(launched - t0 + start))


def per_second_series(t0, launched, data):
    """Map iperf3 intervals onto the scenario clock: {second: Mbps}.

    Uses the server's (receiver's) intervals when available - that is what
    actually crossed the bottleneck. Falls back to the client's (sender's)
    intervals otherwise.
    """
    srv = data.get("server_output_json")
    intervals = (srv or data)["intervals"]
    series = {}
    for iv in intervals:
        s = iv["sum"]
        second = _second(t0, launched, s["start"])
        if s["seconds"] < 0.5 or not 0 <= second < TOTAL_S:
            continue  # skip a tiny trailing fragment
        series[second] = s["bits_per_second"] / 1e6
    return series


def sender_series(t0, launched, data):
    """Client-side (sender) TCP state per second:
    {second: (retransmits, snd_cwnd bytes, rtt ms)}."""
    series = {}
    for iv in data["intervals"]:
        s = iv["streams"][0]
        second = _second(t0, launched, s["start"])
        if s["seconds"] < 0.5 or not 0 <= second < TOTAL_S:
            continue
        series[second] = (s.get("retransmits"), s.get("snd_cwnd"),
                          s["rtt"] / 1000 if s.get("rtt") else None)
    return series


def load_controller_logs():
    """Read the controller's poll log and event log written during the run."""
    with open(config.ADAPTIVE_LOG_CSV) as f:
        polls = [r for r in csv.DictReader(f)]
    with open(config.ADAPTIVE_EVENTS_CSV) as f:
        events = [r for r in csv.DictReader(f)]
    return polls, events


def known_modifies(events, sampler, t0):
    """Known MODIFY times per meter (scenario clock), for counter resets."""
    modifies = {m: [] for m in METERS}
    for e in events:
        modifies[int(e["host"][1:])].append(float(e["timestamp"]) - t0)
    if sampler.prewarm_epoch:
        modifies[3].append(sampler.prewarm_epoch - t0)
    for ts, m, _old, _new, _rc in sampler.script_log:
        modifies[m].append(ts - t0)
    return modifies


def mean_mbps_per_phase(series, settle):
    """{phase name: {sending host: mean Mbps over [start + settle, end)}}."""
    return {name: {h: mean([series[h].get(t) for t in range(a + settle, b)])
                   for h in active}
            for name, a, b, active in PHASES}


def reaction_times(events, series, t0, mode="adaptive", scale=1.0):
    """[(event label, trigger host, host, target Mbps, alloc_s, conv_s)];
    None = no meter change / never converged."""
    # alloc_s : event -> first meter change for the trigger host (controller
    #           reaction: detection + one poll + MeterMod). Adaptive only.
    # conv_s  : event -> end of the first 1-s interval in which the host's
    #           throughput is within 10 % of its new target.
    out = []
    for label, te, trigger in EVENTS:
        alloc = next((float(e["timestamp"]) - (t0 + te) for e in events
                      if e["host"] == trigger
                      and float(e["timestamp"]) >= t0 + te), None)
        phase = next(p for p in PHASES if p[1] == te)
        target = expected_share(len(phase[3]), mode, scale)
        for h in phase[3]:
            conv = next((t + 1 - te for t in range(te, phase[2])
                         if series[h].get(t) is not None
                         and abs(series[h][t] - target) <= 0.10 * target),
                        None)
            out.append((label, trigger, h, target, alloc, conv))
    return out


def fmt(v, spec=".2f"):
    return "" if v is None else format(v, spec)


def execute_run(app, label, samples_txt, ryu_log, ovs_dump, raw_dir,
                prewarm=False, script=None, scale=1.0, ping_host=None):
    """Clean up (mn -c), start controllers/<app>.py and the topology, run the
    staged scenario once and tear everything down again. Needs root.

    ping_host: optionally ping the server from this (otherwise idle) host
    during the whole run. Also used by run_experiments.py.
    Returns dict(t0, results, sampler, cpu_intervals, model, mhz_start,
    mhz_end, ping_text)."""
    cleanup()  # remove leftovers from an interrupted earlier run
    os.makedirs(raw_dir, exist_ok=True)

    # ---- run -----------------------------------------------------------
    ryu = start_ryu(app, ryu_log)
    net = build_net()
    servers = []
    ping = None
    ping_text = ""
    sampler = cpu_sampler = None
    model, mhz_start = cpu_model(), cpu_mhz()
    try:
        net.start()
        if not net.waitConnected(timeout=15):
            raise RuntimeError("switch did not connect to the controller")
        time.sleep(1)
        loss = net.pingAll()
        if loss > 0:
            raise RuntimeError(f"pingall lost {loss}% - forwarding is broken")

        srv = net.get("server")
        for i in range(len(HOSTS)):
            servers.append(srv.popen(
                ["iperf3", "-s", "-p", str(BASE_IPERF_PORT + i)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        # Let the controller see a few quiet polls, so every host is idle
        # and all meters are at the static share before t = 0.
        time.sleep(config.IDLE_POLLS * config.POLL_INTERVAL_S + 2)

        info(f"*** [{label}] Staged scenario: h1 0-60 s, h2 15-45 s, "
             f"h3 30-60 s (scale {scale:g})\n")
        mhz_start = cpu_mhz()
        t0 = time.time() + 0.5
        sampler = Sampler(net, t0, samples_txt,
                          prewarm=prewarm, script=script)
        cpu_sampler = CpuSampler(t0, ryu.pid)
        sampler.start()
        cpu_sampler.start()
        if ping_host:
            # -D: epoch time per line; -O: also report unanswered requests.
            ping = net.get(ping_host).popen(
                ["env", "LC_ALL=C", "ping", "-n", "-D", "-O",
                 "-i", str(PING_INTERVAL_S), "-w", str(TOTAL_S + 2),
                 SERVER_IP],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        results = run_scenario(net, t0, raw_dir)
        if ping:
            ping_text = ping.communicate(timeout=30)[0].decode()
        sampler.join(timeout=max(0, TOTAL_S + 10 - (time.time() - t0)))
        cpu_sampler.join(timeout=max(0, TOTAL_S + 10 - (time.time() - t0)))
        mhz_end = cpu_mhz()
        time.sleep(2)  # one or two more polls after the end, for the log

        with open(ovs_dump, "w") as f:
            for title, cmd in [
                ("FLOWS", "ovs-ofctl -O OpenFlow13 dump-flows s1"),
                ("METERS", "ovs-ofctl -O OpenFlow13 dump-meters s1"),
                ("METER STATS", "ovs-ofctl -O OpenFlow13 meter-stats s1"),
            ]:
                f.write(f"===== {title} =====\n{ovs(cmd)}\n")
    finally:
        if sampler is not None:
            sampler.stop_evt.set()
        if cpu_sampler is not None:
            cpu_sampler.stop_evt.set()
        if ping is not None and ping.poll() is None:
            ping.terminate()
        for p in servers:
            p.terminate()
        net.stop()
        stop_ryu(ryu)
    return dict(t0=t0, results=results, sampler=sampler,
                cpu_intervals=cpu_sampler.intervals, model=model,
                mhz_start=mhz_start, mhz_end=mhz_end, ping_text=ping_text)


def build_timeline(series, sender, smp, modifies):
    """(column names, one row dict per second) of the timeline CSV."""
    # Per-second timeline. Row t covers [t, t+1): throughput / retransmits
    # from iperf3; meter in/drop = counter difference between the samples at
    # t and t+1; meter rate/burst = configuration read at t+1 (end of the
    # second, i.e. what the meter enforced at the time, like before).
    cols = (["t_s", "phase"]
            + [f"{h}_mbps" for h in HOSTS] + ["total_mbps"]
            + [f"{h}_{c}" for h in HOSTS
               for c in ("retx", "cwnd_kB", "rtt_ms", "rwnd_lim_pct",
                         "sndbuf_lim_pct", "snd_wnd_kB", "unacked")]
            + [f"m{m}_{c}" for m in METERS
               for c in ("rate_kbps", "burst_kbit", "in_mbps", "drop_mbps",
                         "in_bytes", "drop_bytes", "reset")]
            + ["srvq_backlog_kB", "srvq_drops"])
    rows = []
    for t in range(TOTAL_S):
        phase = next(p[0] for p in PHASES if p[1] <= t < p[2])
        meas = [series[h].get(t) for h in HOSTS]
        row = {"t_s": t, "phase": phase,
               "total_mbps": f"{sum(m for m in meas if m):.2f}"}
        for h, m in zip(HOSTS, meas):
            row[f"{h}_mbps"] = fmt(m)
            retx, cwnd, rtt = sender[h].get(t, (None, None, None))
            row[f"{h}_retx"] = fmt(retx, "d")
            row[f"{h}_cwnd_kB"] = fmt(cwnd / 1000 if cwnd else None, ".1f")
            row[f"{h}_rtt_ms"] = fmt(rtt)
            for key, col in (("rwnd_ms", "rwnd_lim_pct"),
                             ("sndbuf_ms", "sndbuf_lim_pct")):
                d = ss_delta(smp, t, h, key)
                busy = ss_delta(smp, t, h, "busy_ms")
                row[f"{h}_{col}"] = (fmt(100 * d / busy, ".0f")
                                     if d is not None and busy else "")
            s_end = (smp.get(t + 1) or {}).get("ss", {}).get(h)
            row[f"{h}_snd_wnd_kB"] = fmt(
                s_end["snd_wnd"] / 1000 if s_end and s_end["snd_wnd"]
                else None, ".1f")
            row[f"{h}_unacked"] = fmt(s_end["unacked"] if s_end else None,
                                      ".0f")
        for mid in METERS:
            d = meter_deltas(smp, t, mid, modifies[mid])
            cfg = (smp.get(t + 1) or {}).get("config", {}).get(mid)
            row[f"m{mid}_rate_kbps"] = cfg[0] if cfg else ""
            row[f"m{mid}_burst_kbit"] = cfg[1] if cfg and cfg[1] else ""
            if d:
                row[f"m{mid}_in_bytes"], row[f"m{mid}_drop_bytes"] = d[0], d[1]
                row[f"m{mid}_in_mbps"] = f"{d[0] * 8 / 1e6:.2f}"
                row[f"m{mid}_drop_mbps"] = f"{d[1] * 8 / 1e6:.2f}"
                row[f"m{mid}_reset"] = d[2]
        a, b = smp.get(t), smp.get(t + 1)
        if a and b:
            row["srvq_backlog_kB"] = f"{b['tc'][1] / 1000:.1f}"
            row["srvq_drops"] = b["tc"][0] - a["tc"][0]
        rows.append(row)
    return cols, rows


def cpu_block(args, nproc, model, mhz_start, mhz_end, cpu_iv, phase_means):
    """One compact text block per run: CPU load and throughput per phase,
    over the same [start + settle, end) window as the phase means."""
    lines = [
        f"===== CPU TEST {time.strftime('%Y-%m-%d %H:%M:%S')}  "
        f"mode={args.mode} nproc={nproc} scale={args.scale:g} "
        f"settle={args.settle}s =====",
        f"cpu: {model} | MHz start {mhz_start:.0f} end {mhz_end:.0f}",
    ]
    for name, a, b, active in PHASES:
        ivs = [cpu_iv[t] for t in range(a + args.settle, b) if t in cpu_iv]
        tot = [iv["cpus"]["cpu"] for iv in ivs if iv["cpus"].get("cpu")]
        busy = [p["busy"] for p in tot]
        # Hottest single CPU: the per-CPU mean busy % that is highest.
        per_cpu = {}
        for iv in ivs:
            for n, pct in iv["cpus"].items():
                if n != "cpu" and pct:
                    per_cpu.setdefault(n, []).append(pct["busy"])
        hot = max(((mean(v), n) for n, v in per_cpu.items()),
                  default=(float("nan"), "-"))
        procs = {}
        for iv in ivs:
            for n, v in iv["procs"].items():
                procs.setdefault(n, []).append(v)
        # Mean over the window (seconds a process did not exist count as 0).
        top = sorted(((sum(v) / len(ivs), n) for n, v in procs.items()),
                     reverse=True)[:3]
        means = phase_means[name]
        mbps = " ".join(f"{h}={v:.2f}" for h, v in means.items())
        lines.append(
            f"{name.split()[0]} {name.split()[1]:9} "
            f"busy mean {mean(busy):5.1f}% max {max(busy, default=float('nan')):5.1f}% "
            f"softirq {mean([p['softirq'] for p in tot]):4.1f}% "
            f"iowait {mean([p['iowait'] for p in tot]):4.1f}% "
            f"steal {mean([p['steal'] for p in tot]):4.1f}% "
            f"hottest {hot[1]} {hot[0]:5.1f}%")
        lines.append(
            "     top: " + ", ".join(f"{n} {v:.1f}%" for v, n in top))
        lines.append(
            f"     Mbps {mbps} total={sum(means.values()):.2f} "
            f"Jain={jain(list(means.values())):.3f} "
            f"target={expected_share(len(active), args.mode, args.scale):.2f}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=list(MODES), default="adaptive",
                    help="adaptive (default), static26 (fixed 26 Mbps meters, "
                         "control), prewarm (meter 3 at 26 Mbps before h3 "
                         "starts) or scripted (static_fair + ovs-ofctl "
                         "replay of the adaptive meter changes)")
    ap.add_argument("--settle", type=int, default=5,
                    help="seconds at the start of each phase left out of the "
                         "phase means (transition / TCP ramp-up); 0 = full phase")
    ap.add_argument("--scale", type=float, default=1.0,
                    help="scripted mode only: multiply every scripted meter "
                         "rate by S (idle floor and burst unchanged)")
    args = ap.parse_args()
    app, tag = MODES[args.mode]
    if args.scale <= 0:
        sys.exit("--scale must be > 0")
    if args.scale != 1.0 and args.mode != "scripted":
        sys.exit("--scale only applies to --mode scripted")
    if args.scale != 1.0:
        tag += f"_s{args.scale:g}"
    script = (scaled_script(SCRIPT, args.scale)
              if args.mode == "scripted" else None)
    nproc = len(os.sched_getaffinity(0))
    cpu_csv = os.path.join(RESULTS, f"phase3b{tag}_cpu.csv")
    cpu_summary = os.path.join(RESULTS, f"cpu_test_summary_{nproc}cpu.txt")

    raw_dir = os.path.join(RESULTS, "raw", f"phase3b{tag}")
    timeline_csv = os.path.join(RESULTS, f"phase3b{tag}_timeline.csv")
    samples_txt = os.path.join(RESULTS, f"phase3b{tag}_samples.txt")
    ryu_log = os.path.join(RESULTS, f"phase3b{tag}_ryu.log")
    ovs_dump = os.path.join(RESULTS, f"phase3b{tag}_ovs.txt")

    if os.geteuid() != 0:
        sys.exit("Run as root: sudo python3 run_phase3b_test.py")
    if port_open(CTRL_PORT):
        sys.exit(f"Port {CTRL_PORT} is already in use. Stop the other "
                 "controller first; this script starts its own.")

    setLogLevel("info")
    run = execute_run(app, args.mode, samples_txt, ryu_log, ovs_dump, raw_dir,
                      prewarm=(args.mode == "prewarm"), script=script,
                      scale=args.scale)
    t0, results, sampler = run["t0"], run["results"], run["sampler"]
    model, mhz_start, mhz_end = run["model"], run["mhz_start"], run["mhz_end"]

    # ---- analyse -------------------------------------------------------
    series = {h: per_second_series(t0, launched, data)
              for h, (launched, data) in results.items()}
    sender = {h: sender_series(t0, launched, data)
              for h, (launched, data) in results.items()}
    smp = sampler.samples
    events = []
    if app == "adaptive":
        _polls, events = load_controller_logs()
        if tag:  # keep the controller logs of this mode apart
            for src in (config.ADAPTIVE_LOG_CSV, config.ADAPTIVE_EVENTS_CSV):
                dst = os.path.join(RESULTS, f"phase3b{tag}_"
                                   + os.path.basename(src))
                subprocess.run(["cp", src, dst])
    modifies = known_modifies(events, sampler, t0)

    cols, rows = build_timeline(series, sender, smp, modifies)
    with open(timeline_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, restval="")
        w.writeheader()
        w.writerows(rows)

    # Per-second CPU timeline. Row t covers [t, t+1).
    cpu_iv = run["cpu_intervals"]
    cpu_names = sorted({n for iv in cpu_iv.values() for n in iv["cpus"]},
                       key=lambda n: -1 if n == "cpu" else int(n[3:]))
    proc_names = sorted({n for iv in cpu_iv.values() for n in iv["procs"]})
    cpu_cols = (["t_s", "phase"]
                + [f"{n}_{c}" for n in cpu_names
                   for c in ("busy", "softirq", "iowait", "steal")]
                + [f"proc_{n}" for n in proc_names])
    with open(cpu_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cpu_cols, restval="")
        w.writeheader()
        for t in range(TOTAL_S):
            iv = cpu_iv.get(t)
            row = {"t_s": t,
                   "phase": next(p[0] for p in PHASES if p[1] <= t < p[2])}
            if iv:
                for n, pct in iv["cpus"].items():
                    for c, v in (pct or {}).items():
                        row[f"{n}_{c}"] = f"{v:.1f}"
                for n, v in iv["procs"].items():
                    row[f"proc_{n}"] = f"{v:.1f}"
            w.writerow(row)

    # Files were created as root; give them back to the normal user.
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if uid and gid:
        subprocess.run(["chown", "-R", f"{uid}:{gid}", RESULTS])

    # ---- summary: phase means ------------------------------------------
    print(f"\n================ PHASE 3b SUMMARY [{args.mode}] ================")
    print(f"Phase means over [start+{args.settle}s, end) of each phase; "
          "Jain over the hosts sending in that phase.\n")
    head = f"{'phase':13} {'t (s)':>7} " + " ".join(f"{h:>7}" for h in HOSTS)
    print(head + f" {'total':>7} {'Jain':>6} {'target':>7}")
    phase_means = mean_mbps_per_phase(series, args.settle)
    for name, a, b, active in PHASES:
        means = phase_means[name]
        cells = " ".join(f"{means[h]:7.2f}" if h in means else f"{'-':>7}"
                         for h in HOSTS)
        total = sum(means.values())
        print(f"{name:13} {f'{a}-{b}':>7} {cells} {total:7.2f} "
              f"{jain(list(means.values())):6.3f} "
              f"{expected_share(len(active), args.mode, args.scale):7.2f}")

    # ---- summary: meters per phase (whole phase, no settle) ------------
    print("\nMeter counters per phase (sum of 1-s differences; MB = 1e6 B):")
    print(f"{'phase':13} " + " ".join(
        f"{f'm{m} in/drop MB (%)':>24}" for m in METERS[:3]))
    for name, a, b, _ in PHASES:
        cells = []
        for mid in METERS[:3]:
            tin = sum(r.get(f"m{mid}_in_bytes") or 0 for r in rows[a:b])
            tdr = sum(r.get(f"m{mid}_drop_bytes") or 0 for r in rows[a:b])
            pct = 100 * tdr / tin if tin else 0
            cells.append(f"{tin / 1e6:9.2f}/{tdr / 1e6:6.2f} ({pct:4.1f}%)")
        print(f"{name:13} " + " ".join(f"{c:>24}" for c in cells))
    tin45 = {m: sum(r.get(f"m{m}_in_bytes") or 0 for r in rows)
             for m in METERS[3:]}
    print("meters 4/5 (idle hosts), whole run bytes in: "
          + ", ".join(f"m{m}={v}" for m, v in tin45.items()))

    # ---- summary: h3 per second, 30-60 s --------------------------------
    print("\nh3 per second (t = 30..59):")
    print(f"{'t':>3} {'h3':>6} {'m3 rate':>8} {'burst':>6} {'m3 in':>6} "
          f"{'drop':>5} {'retx':>5} {'cwnd kB':>7} {'rtt':>5} {'rwnd%':>5} "
          f"{'sbuf%':>5} {'sndwnd':>6} {'h1':>6} {'h2':>6} {'srvQ kB':>7}")
    for r in rows[30:60]:
        print(f"{r['t_s']:>3} {r['h3_mbps']:>6} {r['m3_rate_kbps']!s:>8} "
              f"{r['m3_burst_kbit']!s:>6} {r.get('m3_in_mbps', ''):>6} "
              f"{r.get('m3_drop_mbps', ''):>5} {r['h3_retx']:>5} "
              f"{r['h3_cwnd_kB']:>7} {r['h3_rtt_ms']:>5} "
              f"{r['h3_rwnd_lim_pct']:>5} {r['h3_sndbuf_lim_pct']:>5} "
              f"{r['h3_snd_wnd_kB']:>6} {r['h1_mbps']:>6} {r['h2_mbps']:>6} "
              f"{r.get('srvq_backlog_kB', ''):>7}")
    for name, a, b, _ in PHASES[2:]:
        retx = sum(int(r["h3_retx"] or 0) for r in rows[a:b])
        print(f"h3 retransmits in {name}: {retx}")

    # ---- summary: reaction / convergence per change --------------------
    print(f"\n{'change':16} {'host':5} {'target':>7} {'alloc_s':>8} "
          f"{'conv_s':>7}")
    for label, _trigger, h, target, alloc, conv in reaction_times(
            events, series, t0, args.mode, args.scale):
        a_txt = f"{alloc:8.2f}" if alloc is not None else f"{'n/a':>8}"
        c_txt = f"{conv:7.0f}" if conv is not None else f"{'never':>7}"
        print(f"{label:16} {h:5} {target:7.2f} {a_txt} {c_txt}")

    if sampler.script_log:
        print("\nscripted meter changes (ovs-ofctl mod-meter):")
        for ts, m, old, new, rc in sampler.script_log:
            print(f"  t={ts - t0:6.2f}s  meter {m}: {old:>6} -> {new:>6} kbps"
                  f"  rc={rc}")
    p3 = next(p for p in PHASES if p[0].startswith("P3"))
    p3_means = {h: mean([series[h].get(t)
                         for t in range(p3[1] + args.settle, p3[2])])
                for h in p3[3]}
    print(f"\nP3 ({p3[1] + args.settle}-{p3[2]} s): "
          + "  ".join(f"{h} {v:.2f} Mbps" for h, v in p3_means.items())
          + f"  Jain {jain(list(p3_means.values())):.3f}")
    if sampler.prewarm_epoch:
        print(f"\nprewarm: meter 3 set to {PREWARM_KBPS} kbps at "
              f"t={sampler.prewarm_epoch - t0:.2f}s")
    # ---- CPU summary block (printed and appended) ------------------------
    block = cpu_block(args, nproc, model, mhz_start, mhz_end, cpu_iv,
                      phase_means)
    print("\n" + block, end="")
    with open(cpu_summary, "a") as f:
        f.write(block + "\n")
    if uid and gid:
        os.chown(cpu_summary, int(uid), int(gid))

    print(f"\nTimeline:   {timeline_csv}")
    print(f"CPU:        {cpu_csv}")
    print(f"            {cpu_summary}")
    print(f"Samples:    {samples_txt}")
    if app == "adaptive":
        print(f"Controller: {config.ADAPTIVE_LOG_CSV}")
        print(f"            {config.ADAPTIVE_EVENTS_CSV}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
