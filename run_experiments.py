#!/usr/bin/env python3
"""
Phase 4: repeated experiments, scenario A vs B vs C.

  A  controllers/baseline.py     no meters
  B  controllers/static_fair.py  16 Mbps per host
  C  controllers/adaptive.py     idle-bandwidth borrowing

Every run is the staged TCP scenario of run_phase3b_test.py (h1 0-60 s,
h2 15-45 s, h3 30-60 s) and uses that script's code. In addition h5, otherwise
idle, pings the server every 0.2 s. The scenarios are interleaved
(A,B,C,A,B,C,...) so that slow drift of the machine does not favour one.

Noise checks
  probe    probe.py runs before the first and after the last run, and after
           every K repeats with --probe-every K. P3 Jain < 0.99 = noisy: the
           script stops unless --force. Each run gets probe_before/probe_after
           and noisy = True / False, or blank if a probe is missing because
           the session was interrupted.
  suspect  P1 (h1 alone) below 80 (A), 14 (B) or 70 (C) Mbps.
No run is ever deleted: a repeated run is stored as a new attempt
(..._rep<k>_try2_...), and the old one stays in runs.csv.

Output in results/experiments/, <tag> = <scenario>_rep<k>[_try<n>]:
  runs.csv                    one row per run and per probe, in time order
  <tag>_timeline.csv          per second: the phase 3b timeline columns plus
                              cpu_busy_pct, ping_rtt_ms, ping_lost
  <tag>_phases.csv            metrics per phase, first 5 s of a phase skipped
  C_*_reaction.csv            alloc_s / conv_s per event
  C_*_adaptive_log.csv, C_*_adaptive_events.csv
Raw iperf3 JSON, ping, samples and logs: results/raw/experiments/<tag>/.

Usage (needs root for Mininet; one run or probe takes about 2 minutes):
  sudo python3 run_experiments.py                    # 5 repeats, 2 probes
  sudo python3 run_experiments.py --probe-every 1    # probe between repeats
  sudo python3 run_experiments.py --resume           # only the missing runs
  sudo python3 run_experiments.py --rerun-suspect    # repeat runs not clean
Then: ryu-env/bin/python analyze.py
"""

import argparse
import csv
import math
import os
import re
import shutil
import subprocess
import sys
import time

from mininet.clean import cleanup
from mininet.log import setLogLevel

import config
import probe
import run_phase3b_test as p3b
from run_phase3a import RESULTS, port_open

SCENARIOS = {"A": "baseline", "B": "static_fair", "C": "adaptive"}
P1_MIN_MBPS = {"A": 80, "B": 14, "C": 70}
SETTLE_S = 5             # skipped at the start of each phase, as in phase 3b
PING_HOST = "h5"
# --resume within this time of the last run continues the same session, so the
# next probe still counts as "after" the runs that were already finished.
SESSION_GAP_S = 30 * 60
MAX_FAILURES = 2         # stop after this many failed runs in a row

EXP_DIR = os.path.join(RESULTS, "experiments")
RAW_DIR = os.path.join(RESULTS, "raw", "experiments")

RUN_FIELDS = ["session", "epoch", "time", "kind", "scenario", "rep", "attempt",
              "tag", "status", "probe_before", "probe_after", "noisy",
              "suspect", "p1_h1_mbps", "p3_jain", "p3_h1_mbps", "p3_h2_mbps",
              "p3_h3_mbps", "error"]


# ---------------------------------------------------------------------- #
# runs.csv
# ---------------------------------------------------------------------- #
def runs_csv():
    return os.path.join(EXP_DIR, "runs.csv")


def load_runs():
    if not os.path.exists(runs_csv()):
        return []
    with open(runs_csv(), newline="") as f:
        return list(csv.DictReader(f))


def save_runs(rows):
    """Re-tag all runs with their neighbouring probes and rewrite runs.csv
    (via a temporary file, so a crash cannot leave half a file)."""
    for s in {r["session"] for r in rows}:
        probe.tag_runs([r for r in rows if r["session"] == s])
    os.makedirs(EXP_DIR, exist_ok=True)
    tmp = runs_csv() + ".tmp"
    write_csv(tmp, RUN_FIELDS, rows)
    os.replace(tmp, runs_csv())
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if uid and gid:  # give the files back to the normal user
        subprocess.run(["chown", "-R", f"{uid}:{gid}", RESULTS])


def write_csv(path, cols, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, restval="")
        w.writeheader()
        w.writerows(rows)


def new_row(session, kind, **values):
    now = time.time()
    # str: the same type as in rows read back from runs.csv.
    return {"session": str(session), "epoch": f"{now:.0f}",
            "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
            "kind": kind, "status": "ok", **values}


def is_clean(row):
    return (row["status"] == "ok" and str(row["noisy"]) == "False"
            and str(row["suspect"]) == "False")


def pending(rows, repeats, rerun_suspect=False):
    """Runs still to do, interleaved: [(rep, [scenario, ...]), ...].
    Normal/--resume: no successful run yet. --rerun-suspect: there are
    successful runs, but none of them is clean."""
    todo = []
    exp = [r for r in rows if r["kind"] == "experiment"]
    reps = range(1, repeats + 1)
    if rerun_suspect:
        reps = sorted({int(r["rep"]) for r in exp})
    for rep in reps:
        scen = []
        for s in SCENARIOS:
            ok = [r for r in exp if r["scenario"] == s
                  and int(r["rep"]) == rep and r["status"] == "ok"]
            if (ok and not any(map(is_clean, ok))) if rerun_suspect else not ok:
                scen.append(s)
        if scen:
            todo.append((rep, scen))
    return todo


# ---------------------------------------------------------------------- #
# Ping
# ---------------------------------------------------------------------- #
def parse_ping(text, t0):
    """`ping -D -O` output -> sorted [(send time s, rtt ms or None = lost)] on
    the scenario clock. A reply is stamped on arrival, so sent = stamp - rtt.
    "no answer yet" is stamped when the next request goes out, one interval
    later; the request counts as lost unless its reply still arrives."""
    replies, unanswered = {}, {}
    for m in re.finditer(r"^\[([\d.]+)\] (no answer yet for )?.*?"
                         r"icmp_seq=(\d+)(?:.*?time=([\d.]+) ms)?", text, re.M):
        stamp, seq = float(m[1]) - t0, int(m[3])
        if m[2]:
            unanswered[seq] = (stamp - p3b.PING_INTERVAL_S, None)
        elif m[4] and seq not in replies:
            replies[seq] = (stamp - float(m[4]) / 1000, float(m[4]))
    return sorted({**unanswered, **replies}.values(), key=lambda x: x[0])


def percentile(values, q):
    """Linear interpolation between closest ranks (numpy's default)."""
    if not values:
        return float("nan")
    v = sorted(values)
    pos = (len(v) - 1) * q / 100
    lo = int(pos)
    return v[lo] + (v[min(lo + 1, len(v) - 1)] - v[lo]) * (pos - lo)


# ---------------------------------------------------------------------- #
# One run
# ---------------------------------------------------------------------- #
def phase_metrics(series, sender, cpu_iv, pings):
    """One dict per phase over [start + SETTLE_S, end); retx_total_full also
    covers the first seconds, where most retransmits of a join occur."""
    means = p3b.mean_mbps_per_phase(series, SETTLE_S)
    out = []

    def retx(h, secs):
        return sum(sender[h][t][0] or 0 for t in secs if t in sender[h])

    for name, a, b, active in p3b.PHASES:
        secs = range(a + SETTLE_S, b)
        mbps = means[name]
        total = sum(mbps.values())
        sent = [rtt for t, rtt in pings if a + SETTLE_S <= t < b]
        rtts = [r for r in sent if r is not None]
        busy = [cpu_iv[t]["cpus"]["cpu"]["busy"] for t in secs
                if t in cpu_iv and cpu_iv[t]["cpus"].get("cpu")]
        row = {"phase": name, "n_active": len(active)}
        for h in p3b.HOSTS:
            row[f"{h}_mbps"] = mbps.get(h)
            row[f"{h}_retx"] = retx(h, secs) if h in active else None
        row.update(
            total_mbps=total, util_pct=100 * total / config.CAPACITY_MBPS,
            jain=p3b.jain(list(mbps.values())),
            rtt_mean_ms=p3b.mean(rtts), rtt_p95_ms=percentile(rtts, 95),
            ping_sent=len(sent),
            ping_loss_pct=(100 * (len(sent) - len(rtts)) / len(sent)
                           if sent else None),
            retx_total=sum(retx(h, secs) for h in active),
            retx_total_full=sum(retx(h, range(a, b)) for h in active),
            cpu_busy_pct=p3b.mean(busy))
        out.append({k: "" if v is None or (isinstance(v, float)
                                           and math.isnan(v))
                    else f"{v:.4f}" if isinstance(v, float) else v
                    for k, v in row.items()})
    return out


def run_one(scenario, tag):
    """Execute one run, write its files and return the P1/P3 columns."""
    app = SCENARIOS[scenario]
    raw = os.path.join(RAW_DIR, tag)
    os.makedirs(raw, exist_ok=True)
    os.makedirs(EXP_DIR, exist_ok=True)
    run = p3b.execute_run(
        app, tag, os.path.join(raw, "samples.txt"),
        os.path.join(raw, "ryu.log"), os.path.join(raw, "ovs.txt"), raw,
        ping_host=PING_HOST)
    with open(os.path.join(raw, "ping.txt"), "w") as f:
        f.write(run["ping_text"])

    t0 = run["t0"]
    series, sender = ({h: fn(t0, launched, data) for h, (launched, data)
                       in run["results"].items()}
                      for fn in (p3b.per_second_series, p3b.sender_series))
    pings = parse_ping(run["ping_text"], t0)
    events = []
    out = os.path.join(EXP_DIR, tag)
    if app == "adaptive":
        _polls, events = p3b.load_controller_logs()
        shutil.copy(config.ADAPTIVE_LOG_CSV, f"{out}_adaptive_log.csv")
        shutil.copy(config.ADAPTIVE_EVENTS_CSV, f"{out}_adaptive_events.csv")
        write_csv(f"{out}_reaction.csv",
                  ["event", "trigger", "host", "target_mbps", "alloc_s",
                   "conv_s"],
                  [{"event": label, "trigger": trig, "host": h,
                    "target_mbps": target,
                    "alloc_s": "" if alloc is None else f"{alloc:.3f}",
                    "conv_s": "" if conv is None else conv}
                   for label, trig, h, target, alloc, conv
                   in p3b.reaction_times(events, series, t0)])

    cols, rows = p3b.build_timeline(
        series, sender, run["sampler"].samples,
        p3b.known_modifies(events, run["sampler"], t0))
    for row in rows:
        t = row["t_s"]
        cpu = (run["cpu_intervals"].get(t) or {}).get("cpus", {}).get("cpu")
        sent = [rtt for ts, rtt in pings if t <= ts < t + 1]
        rtts = [r for r in sent if r is not None]
        row["cpu_busy_pct"] = f"{cpu['busy']:.1f}" if cpu else ""
        row["ping_rtt_ms"] = f"{p3b.mean(rtts):.3f}" if rtts else ""
        row["ping_lost"] = len(sent) - len(rtts)
    write_csv(f"{out}_timeline.csv",
              cols + ["cpu_busy_pct", "ping_rtt_ms", "ping_lost"], rows)

    phases = phase_metrics(series, sender, run["cpu_intervals"], pings)
    write_csv(f"{out}_phases.csv", list(phases[0]), phases)

    p1, p3 = phases[0], phases[2]
    p1_mbps = float(p1["h1_mbps"] or 0)
    return {"p1_h1_mbps": f"{p1_mbps:.2f}",
            "suspect": p1_mbps < P1_MIN_MBPS[scenario],
            "p3_jain": p3["jain"],
            **{f"p3_{h}_mbps": p3[f"{h}_mbps"] for h in p3b.HOSTS}}


# ---------------------------------------------------------------------- #
# The whole series
# ---------------------------------------------------------------------- #
def add_probe(rows, session, force):
    """Run probe.py's probe, store it and return True if we may go on."""
    print("\n######## environment probe ########", flush=True)
    res = probe.run_probe()
    rows.append(new_row(session, "probe",
                        **{k: f"{v:.4f}" for k, v in res.items()}))
    save_runs(rows)
    print(f"probe: P3 Jain {res['p3_jain']:.4f}")
    return probe.gate(res, force)


def run_series(rows, todo, session, probe_every=0, force=False):
    """Probe, all runs in todo, probe. Returns the exit code."""
    if not add_probe(rows, session, force):
        return 1
    total = sum(len(s) for _, s in todo)
    done = failures = 0
    for i, (rep, scenarios) in enumerate(todo):
        if probe_every and i and i % probe_every == 0:
            if not add_probe(rows, session, force):
                print("Stopped. Continue later with --resume.")
                return 1
        for s in scenarios:
            attempt = 1 + sum(r["kind"] == "experiment" and r["scenario"] == s
                              and int(r["rep"]) == rep for r in rows)
            tag = f"{s}_rep{rep}" + (f"_try{attempt}" if attempt > 1 else "")
            done += 1
            print(f"\n######## run {done}/{total}: {tag} "
                  f"({SCENARIOS[s]}) ########", flush=True)
            row = new_row(session, "experiment", scenario=s, rep=rep,
                          attempt=attempt, tag=tag)
            try:
                row.update(run_one(s, tag))
                failures = 0
            except Exception as e:  # keep the finished runs, record this one
                failures += 1
                row.update(status="failed", error=f"{type(e).__name__}: {e}")
                print(f"RUN FAILED {tag}: {row['error']}")
            rows.append(row)
            save_runs(rows)
            if row.get("suspect"):
                print(f"SUSPECT {tag}: h1 alone only {row['p1_h1_mbps']} Mbps "
                      f"(expected >= {P1_MIN_MBPS[s]})")
            if failures >= MAX_FAILURES:
                print(f"{failures} failed runs in a row, stopping. "
                      "Continue with --resume.")
                return 1
    # Nothing left to stop: a noisy last probe only tags the runs before it.
    add_probe(rows, session, force=False)
    return 0


def report(rows):
    exp = [r for r in rows if r["kind"] == "experiment"]
    print(f"\n{'run':14} {'status':7} {'P1 h1':>6} {'P3 Jain':>8} "
          f"{'probe before/after':>19} {'noisy':>6} {'suspect':>8}")
    for r in exp:
        around = "/".join("-" if r[k] == "" else f"{float(r[k]):.4f}"
                          for k in ("probe_before", "probe_after"))
        noisy = "?" if r["noisy"] == "" else str(r["noisy"])
        print(f"{r['tag']:14} {r['status']:7} {r.get('p1_h1_mbps', ''):>6} "
              f"{r.get('p3_jain', ''):>8} {around:>19} {noisy:>6} "
              f"{str(r.get('suspect', '')):>8}")
    clean = sum(map(is_clean, exp))
    print(f"\n{len(exp)} runs, {clean} clean. {runs_csv()}")
    if any(r["status"] != "ok" for r in exp) and pending(
            rows, max(int(r["rep"]) for r in exp)):
        print("Missing runs: sudo python3 run_experiments.py --resume")
    if pending(rows, 0, rerun_suspect=True):
        print("Runs that are not clean: "
              "sudo python3 run_experiments.py --rerun-suspect")
    print("Analysis: ryu-env/bin/python analyze.py")


def main():
    ap = argparse.ArgumentParser(description="Phase 4 experiment runner")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--probe-every", type=int, default=0, metavar="K",
                    help="also probe after every K repeats (0 = off)")
    ap.add_argument("--resume", action="store_true",
                    help="keep finished runs, do only the missing ones")
    ap.add_argument("--rerun-suspect", action="store_true",
                    help="repeat only runs that are suspect, noisy or lack a "
                         "probe; the old runs are kept")
    ap.add_argument("--force", action="store_true",
                    help="continue even if a probe is noisy")
    args = ap.parse_args()
    if args.repeats < 1 or args.probe_every < 0:
        sys.exit("--repeats must be >= 1 and --probe-every >= 0")

    rows = load_runs()
    if (any(r["kind"] == "experiment" for r in rows)
            and not (args.resume or args.rerun_suspect)):
        sys.exit(f"{runs_csv()} already has runs. Use --resume or "
                 "--rerun-suspect, or move results/experiments away to start "
                 "a new series.")
    todo = pending(rows, args.repeats, args.rerun_suspect)
    if not todo:
        print("Nothing to do.")
        if rows:
            report(rows)
        return 0
    if os.geteuid() != 0:
        sys.exit("Run as root: sudo python3 run_experiments.py")
    if port_open(p3b.CTRL_PORT):
        sys.exit(f"Port {p3b.CTRL_PORT} is already in use. Stop the other "
                 "controller first; this script starts its own.")

    session = 1
    if rows:
        last = rows[-1]
        same = time.time() - float(last["epoch"]) < SESSION_GAP_S
        session = int(last["session"]) + (0 if same else 1)

    setLogLevel("info")
    try:
        code = run_series(rows, todo, session, args.probe_every, args.force)
    except KeyboardInterrupt:
        print("\nInterrupted. Finished runs are kept; use --resume.")
        code = 130
    except subprocess.CalledProcessError as e:
        print(f"\nThe probe itself failed ({e}). Finished runs are kept; "
              "use --resume.")
        code = 1
    finally:
        cleanup()  # mn -c; execute_run() also does this before every run
    if any(r["kind"] == "experiment" for r in rows):
        report(rows)
    return code


if __name__ == "__main__":
    sys.exit(main())
