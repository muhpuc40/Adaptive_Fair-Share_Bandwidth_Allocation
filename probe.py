#!/usr/bin/env python3
"""
Phase 4 environment probe: is this machine quiet enough to measure on?

The probe is one run of
    run_phase3b_test.py --mode scripted --scale 1.0
i.e. fixed, scripted meter changes without the adaptive controller. With three
hosts at 26 Mbps each (phase P3) the shares should be equal. If they are not,
the cause is the environment, not the algorithm under test.

Verdict: P3 Jain index < 0.99 (or not measurable) = noisy.

Used in two ways:
  sudo python3 probe.py            # one probe (about 2 min); exit code 1 if noisy
  import probe                     # run_probe(), gate(), tag_runs()

Each probe overwrites results/phase3b_scripted_*, so its timeline is copied to
results/phase4_probes/<time>_timeline.csv.
"""

import argparse
import csv
import math
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(ROOT, "results")
TIMELINE = os.path.join(RESULTS, "phase3b_scripted_timeline.csv")
PROBE_DIR = os.path.join(RESULTS, "phase4_probes")

JAIN_MIN = 0.99
HOSTS = ("h1", "h2", "h3")
P3_WINDOW = (35, 45)  # P3 is 30-45 s; the first 5 s are TCP ramp-up
NOISY_MSG = ("environment noisy: plug in charger, High performance, "
             "close apps, or run later")


def is_noisy(jain):
    """An unmeasurable Jain (nan) counts as noisy."""
    return math.isnan(jain) or jain < JAIN_MIN


def p3_from_timeline(path):
    """dict(p3_jain, p3_h1_mbps, p3_h2_mbps, p3_h3_mbps) from a phase 3b
    timeline. A host without any value in P3 counts as 0 Mbps."""
    with open(path) as f:
        rows = [r for r in csv.DictReader(f)
                if P3_WINDOW[0] <= int(r["t_s"]) < P3_WINDOW[1]]
    means = []
    for h in HOSTS:
        vals = [float(r[f"{h}_mbps"]) for r in rows if r[f"{h}_mbps"]]
        means.append(sum(vals) / len(vals) if vals else 0.0)
    squares = sum(v * v for v in means)
    jain = (sum(means) ** 2 / (len(means) * squares) if squares
            else float("nan"))
    return {"p3_jain": jain,
            **{f"p3_{h}_mbps": v for h, v in zip(HOSTS, means)}}


def run_probe():
    """Run one probe (needs root) and return p3_from_timeline()'s dict.
    Raises CalledProcessError if the run fails, so an old timeline is never
    mistaken for a new measurement."""
    stamp = time.strftime("%Y%m%d_%H%M%S")
    subprocess.run([sys.executable, os.path.join(ROOT, "run_phase3b_test.py"),
                    "--mode", "scripted", "--scale", "1.0"],
                   check=True, cwd=ROOT)
    os.makedirs(PROBE_DIR, exist_ok=True)
    copy = os.path.join(PROBE_DIR, f"{stamp}_timeline.csv")
    shutil.copy(TIMELINE, copy)
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if uid and gid:
        for p in (PROBE_DIR, copy):
            os.chown(p, int(uid), int(gid))
    return p3_from_timeline(copy)


def gate(result, force=False):
    """True if measuring may go on. Prints the advice when noisy."""
    if not is_noisy(result["p3_jain"]):
        return True
    print(f"{NOISY_MSG} (P3 Jain {result['p3_jain']:.3f} < {JAIN_MIN})")
    if force:
        print("--force: continuing anyway; the runs are tagged noisy")
    return force


def tag_runs(rows):
    """Tag experiment rows in place with the probes around them.

    rows: dicts in the order they were run, each with "kind" = "probe" (and
    "p3_jain") or "experiment". Experiments get probe_before / probe_after
    (Jain, or "" if there is none) and noisy:
        True   either probe was noisy
        False  both probes were clean
        ""     unknown: a probe is missing and the other one was clean, e.g.
               the session was interrupted. Not to be counted as clean.
    """
    def nearest(order, key):
        last = ""
        for r in order:
            if r["kind"] == "probe":
                last = float(r["p3_jain"])
            else:
                r[key] = last

    nearest(rows, "probe_before")
    nearest(reversed(rows), "probe_after")
    for r in rows:
        if r["kind"] == "probe":
            continue
        jains = [r["probe_before"], r["probe_after"]]
        if any(j != "" and is_noisy(j) for j in jains):
            r["noisy"] = True
        else:
            r["noisy"] = "" if "" in jains else False
    return rows


def main():
    ap = argparse.ArgumentParser(description="Phase 4 environment probe")
    ap.add_argument("--force", action="store_true",
                    help="exit with 0 even if the environment is noisy")
    args = ap.parse_args()
    if os.geteuid() != 0:
        sys.exit("Run as root: sudo python3 probe.py")
    res = run_probe()
    print("\nPROBE P3: "
          + "  ".join(f"{h} {res[f'p3_{h}_mbps']:.2f} Mbps" for h in HOSTS)
          + f"  Jain {res['p3_jain']:.3f}")
    ok = gate(res, args.force)
    if not is_noisy(res["p3_jain"]):
        print("environment clean")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
