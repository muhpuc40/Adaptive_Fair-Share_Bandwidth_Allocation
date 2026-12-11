#!/usr/bin/env python3
"""
Phase 3a verification: Scenario A (baseline) vs Scenario B (static_fair).

For each scenario this script:
  1. starts ryu-manager with that scenario's app (controllers/<app>.py),
  2. builds the topology from topo.py (no CLI) and checks that the switch
     connected and that pingall passes,
  3. runs iperf3 tests from the hosts to the server:
       single_tcp : h1 alone, TCP
       all5_tcp   : h1..h5 at the same time, TCP
       single_udp : h1 alone, UDP offered at 1.25 x the static share
                    (20 Mbps; shows the cap directly, without TCP congestion
                    control in the way)
  4. saves OVS flow/meter state, stops everything, and moves to the next
     scenario.

Results:
  results/phase3a_throughput.csv          one row per host per test
  results/phase3a_<scenario>_ovs.txt      flows, meters, meter counters
  results/phase3a_<scenario>_ryu.log      controller log
  results/raw/phase3a/*.json              raw iperf3 output

Usage (needs root for Mininet):
  sudo python3 run_phase3a.py                  # both scenarios
  sudo python3 run_phase3a.py --scenario static_fair --duration 20
"""

import argparse
import csv
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime

from mininet.clean import cleanup
from mininet.log import info, setLogLevel

from config import CFG
from topo import SERVER_IP, build_net

ROOT = os.path.dirname(os.path.abspath(__file__))
RYU_MANAGER = os.path.join(ROOT, "ryu-env", "bin", "ryu-manager")
RESULTS = os.path.join(ROOT, "results")
RAW = os.path.join(RESULTS, "raw", "phase3a")
CSV_PATH = os.path.join(RESULTS, "phase3a_throughput.csv")

CTRL_PORT = 6653
CLIENTS = ["h1", "h2", "h3", "h4", "h5"]
BASE_IPERF_PORT = 5201  # server listens on 5201..5205, one port per client
# Managed capacity C = 80 Mbps, 5 hosts -> static share 16 Mbps (config.py).
SHARE = CFG.static_share_mbps                 # 16 Mbps
UDP_OFFERED_MBPS = 1.25 * SHARE               # 20 Mbps, above the cap
UDP_OFFERED = f"{UDP_OFFERED_MBPS:g}M"

# Pass criteria in Mbps: (min, max), or None = record only, no check.
# max None = no upper limit.
EXPECT = {
    "baseline": {
        "single_tcp": (85, 101),   # one host alone gets nearly the whole link
        "all5_tcp": None,          # TCP shares the link; no fixed target
        "single_udp": (18, 20.4),  # 20 Mbps offered, nothing limits it
    },
    "static_fair": {
        "single_tcp": (14.4, 17.6),  # share +/-10 %
        "all5_tcp": (13, 19),        # each host near the share
        "single_udp": (13.5, 17.6),  # 20 offered -> meter cuts it to ~16
    },
}

# Checks on the sum over all hosts of one test (written as host "total").
EXPECT_TOTAL = {
    "static_fair": {
        "all5_tcp": (0.9 * CFG.capacity_mbps, None),  # >= 72 Mbps of C = 80
    },
}

CSV_FIELDS = ["timestamp", "scenario", "test", "protocol", "host",
              "duration_s", "throughput_mbps", "tcp_retransmits",
              "udp_loss_pct", "expected_min", "expected_max", "pass"]


# ---------------------------------------------------------------------- #
# Controller handling
# ---------------------------------------------------------------------- #
def port_open(port, host="127.0.0.1"):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def start_ryu(app, logfile):
    """Start ryu-manager with controllers/<app>.py and wait until it listens."""
    app_path = os.path.join(ROOT, "controllers", f"{app}.py")
    log = open(logfile, "w")
    proc = subprocess.Popen(
        [RYU_MANAGER, "--ofp-tcp-listen-port", str(CTRL_PORT), app_path],
        stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)
    for _ in range(60):
        if proc.poll() is not None:
            raise RuntimeError(f"ryu-manager exited early, see {logfile}")
        if port_open(CTRL_PORT):
            return proc
        time.sleep(0.25)
    proc.kill()
    raise RuntimeError(f"ryu-manager did not open port {CTRL_PORT}")


def stop_ryu(proc):
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


# ---------------------------------------------------------------------- #
# iperf3 helpers
# ---------------------------------------------------------------------- #
def iperf_client_cmd(port, duration, omit, udp):
    cmd = ["iperf3", "-c", SERVER_IP, "-p", str(port),
           "-t", str(duration), "-O", str(omit), "-J"]
    if udp:
        cmd += ["-u", "-b", UDP_OFFERED]
    return cmd


def parse_iperf(raw, udp):
    """Return (throughput_mbps, tcp_retransmits, udp_loss_pct)."""
    data = json.loads(raw)
    if "error" in data:
        raise RuntimeError(data["error"])
    end = data["end"]
    if udp:
        # The client report gives the sent rate plus the loss the server saw.
        # Received rate = sent rate * (1 - loss).
        s = end["sum"]
        loss = s.get("lost_percent", 0.0)
        mbps = s["bits_per_second"] * (1 - loss / 100) / 1e6
        return mbps, "", round(loss, 2)
    # TCP: use what the server actually received, not what the client sent.
    mbps = end["sum_received"]["bits_per_second"] / 1e6
    return mbps, end["sum_sent"].get("retransmits", ""), ""


def run_iperf(net, hosts, duration, omit, udp, scenario, test):
    """Run iperf3 from all `hosts` at once; return {host: (mbps, retr, loss)}."""
    procs = {}
    for name in hosts:
        port = BASE_IPERF_PORT + CLIENTS.index(name)
        procs[name] = net.get(name).popen(
            iperf_client_cmd(port, duration, omit, udp),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    results = {}
    for name, p in procs.items():
        out, err = p.communicate(timeout=duration + omit + 30)
        raw = out.decode()
        with open(os.path.join(RAW, f"{scenario}_{test}_{name}.json"), "w") as f:
            f.write(raw)
        try:
            results[name] = parse_iperf(raw, udp)
        except Exception as e:  # keep going, record the failure
            info(f"*** iperf3 {name} failed: {e} {err.decode().strip()}\n")
            results[name] = (float("nan"), "", "")
    return results


# ---------------------------------------------------------------------- #
# One scenario
# ---------------------------------------------------------------------- #
def in_range(mbps, exp):
    lo, hi = exp
    return lo <= mbps and (hi is None or mbps <= hi)


def ovs(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True,
                          text=True).stdout


def run_scenario(scenario, duration, omit, writer, summary):
    info(f"\n===== Scenario: {scenario} =====\n")
    ryu = start_ryu(scenario,
                    os.path.join(RESULTS, f"phase3a_{scenario}_ryu.log"))
    net = build_net()
    servers = []
    try:
        net.start()
        if not net.waitConnected(timeout=15):
            raise RuntimeError("switch did not connect to the controller")
        time.sleep(1)  # let the controller finish pushing initial rules
        loss = net.pingAll()
        if loss > 0:
            raise RuntimeError(f"pingall lost {loss}% - forwarding is broken")

        # One iperf3 server per client port (an iperf3 server runs one
        # test at a time, so concurrent clients need separate ports).
        srv = net.get("server")
        for i in range(len(CLIENTS)):
            servers.append(srv.popen(
                ["iperf3", "-s", "-p", str(BASE_IPERF_PORT + i)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        time.sleep(1)

        tests = [("single_tcp", ["h1"], False),
                 ("all5_tcp", CLIENTS, False),
                 ("single_udp", ["h1"], True)]

        for test, hosts, udp in tests:
            info(f"*** {scenario}/{test}: {' '.join(hosts)} -> server "
                 f"({'UDP ' + UDP_OFFERED if udp else 'TCP'}, {duration}s)\n")
            res = run_iperf(net, hosts, duration, omit, udp, scenario, test)
            exp = EXPECT[scenario][test]
            rows = [(h, mbps, retr, uloss, exp)
                    for h, (mbps, retr, uloss) in res.items()]
            exp_total = EXPECT_TOTAL.get(scenario, {}).get(test)
            if exp_total:
                rows.append(("total", sum(r[0] for r in res.values()),
                             "", "", exp_total))
            for host, mbps, retr, uloss, exp in rows:
                ok = "" if exp is None else str(in_range(mbps, exp))
                writer.writerow({
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                    "scenario": scenario, "test": test,
                    "protocol": "udp" if udp else "tcp", "host": host,
                    "duration_s": duration,
                    "throughput_mbps": round(mbps, 2),
                    "tcp_retransmits": retr, "udp_loss_pct": uloss,
                    "expected_min": exp[0] if exp else "",
                    "expected_max": "" if not exp or exp[1] is None else exp[1],
                    "pass": ok})
                summary.append((scenario, test, host, mbps, ok))
                info(f"    {host}: {mbps:7.2f} Mbps  {'' if not ok else ('PASS' if ok == 'True' else 'FAIL')}\n")
            time.sleep(2)  # let queues drain between tests

        # Save the switch state: proves which rules/meters were in place,
        # and the meter counters show how much traffic was dropped.
        with open(os.path.join(RESULTS, f"phase3a_{scenario}_ovs.txt"), "w") as f:
            for title, cmd in [
                ("FLOWS", "ovs-ofctl -O OpenFlow13 dump-flows s1"),
                ("METERS", "ovs-ofctl -O OpenFlow13 dump-meters s1"),
                ("METER STATS", "ovs-ofctl -O OpenFlow13 meter-stats s1"),
                ("METER FEATURES", "ovs-ofctl -O OpenFlow13 meter-features s1"),
                ("KERNEL DATAPATH FLOWS", "ovs-appctl dpctl/dump-flows"),
            ]:
                f.write(f"===== {title} =====\n{ovs(cmd)}\n")
    finally:
        for p in servers:
            p.terminate()
        net.stop()
        stop_ryu(ryu)


# ---------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", choices=["baseline", "static_fair", "both"],
                    default="both")
    ap.add_argument("--duration", type=int, default=10,
                    help="measured seconds per iperf3 test")
    ap.add_argument("--omit", type=int, default=2,
                    help="warm-up seconds excluded from results (TCP slow start)")
    args = ap.parse_args()

    if os.geteuid() != 0:
        sys.exit("Run as root: sudo python3 run_phase3a.py")
    if port_open(CTRL_PORT):
        sys.exit(f"Port {CTRL_PORT} is already in use. Stop the other "
                 "controller first; this script starts its own.")

    setLogLevel("info")
    cleanup()  # remove leftovers from an interrupted earlier run
    os.makedirs(RAW, exist_ok=True)

    scenarios = (["baseline", "static_fair"] if args.scenario == "both"
                 else [args.scenario])
    summary = []
    with open(CSV_PATH, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for sc in scenarios:
            run_scenario(sc, args.duration, args.omit, writer, summary)
            f.flush()

    # Files were created as root; give them back to the normal user.
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if uid and gid:
        subprocess.run(["chown", "-R", f"{uid}:{gid}", RESULTS])

    print("\n================ SUMMARY ================")
    print(f"{'scenario':12} {'test':11} {'host':6} {'Mbps':>8}  result")
    for sc, test, host, mbps, ok in summary:
        res = "-" if not ok else ("PASS" if ok == "True" else "FAIL")
        print(f"{sc:12} {test:11} {host:6} {mbps:8.2f}  {res}")
    print(f"\nCSV: {CSV_PATH}")

    # Specific check the thesis depends on: do kernel meters actually work?
    sf = [m for sc, t, h, m, _ in summary
          if sc == "static_fair" and t == "single_tcp"]
    if sf and sf[0] > 1.5 * SHARE:
        print("\n!!! Meters were installed but did NOT limit the rate "
              f"(h1 alone got {sf[0]:.1f} Mbps). This kernel/OVS datapath is "
              "not enforcing OpenFlow meters; use OVS queues (HTB) instead.")

    failed = [s for s in summary if s[4] == "False"]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
