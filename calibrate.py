#!/usr/bin/env python3
"""
Phase 3a-fix: calibrate the OpenFlow meters (and, if needed, an HTB queue).

Problem: a 20000 kbps meter delivered only ~11-13.5 Mbps to one flow, and the
unmetered topology reached ~86 Mbps, not 100.

What this script does, for h1 -> server only (controllers/calib_meter.py):
  1. No limiter: measures the capacity C (UDP offered at 100 Mbps, and TCP).
  2. Meter sweep: rate [10,20,40,60,80] Mbps x burst [2000,5000,10000,20000]
     kbit. For each combination: h1 alone, 10 s UDP at 100 Mbps offered and
     10 s TCP, 3 repeats each. Ryu and Mininet are restarted for every
     combination, so no token-bucket or flow state carries over.
  3. Writes results/calibration.csv (one row per run) and
     results/calibration_summary.csv (mean per configuration).
  4. Recommends the smallest burst whose mean delivered rate is within
     +/-10 % of the configured rate for every rate, for both UDP and TCP.
     If no burst passes (or with --htb yes), it repeats the rate sweep with
     an OVS linux-htb queue instead of a meter, and compares.

Delivered rate is iperf3 goodput as the server sees it. The meter counts whole
Ethernet frames, so even a perfect meter delivers about 3-5 % less goodput
than its configured rate (headers); this is inside the 10 % band.

Usage (needs root for Mininet). It takes about 40-50 minutes:
  sudo python3 calibrate.py
  sudo python3 calibrate.py --resume          # continue an interrupted run
  sudo python3 calibrate.py --htb yes         # always run the HTB comparison
  sudo python3 calibrate.py --rates 20 --bursts 2000,20000 --repeats 1  # quick
"""

import argparse
import csv
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime

from mininet.clean import cleanup
from mininet.log import info, setLogLevel

from run_phase3a import parse_iperf, port_open, stop_ryu
from topo import SERVER_IP, build_net

ROOT = os.path.dirname(os.path.abspath(__file__))
RYU_MANAGER = os.path.join(ROOT, "ryu-env", "bin", "ryu-manager")
APP = os.path.join(ROOT, "controllers", "calib_meter.py")
RESULTS = os.path.join(ROOT, "results")
RAW = os.path.join(RESULTS, "raw", "calibration")
CSV_PATH = os.path.join(RESULTS, "calibration.csv")
SUMMARY_PATH = os.path.join(RESULTS, "calibration_summary.csv")

CTRL_PORT = 6653
IPERF_PORT = 5201
UDP_OFFERED = "100M"
TOLERANCE = 0.10
QUEUE_ID = 1
LINK_BPS = 100_000_000

CSV_FIELDS = ["timestamp", "mode", "configured_mbps", "burst_kbit",
              "protocol", "repeat", "duration_s", "delivered_mbps",
              "ratio", "udp_sent_mbps", "udp_loss_pct", "tcp_retransmits"]


# ---------------------------------------------------------------------- #
def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)


def start_ryu(env_extra, logfile):
    env = dict(os.environ, **env_extra)
    log = open(logfile, "w")
    proc = subprocess.Popen(
        [RYU_MANAGER, "--ofp-tcp-listen-port", str(CTRL_PORT), APP],
        stdout=log, stderr=subprocess.STDOUT, cwd=ROOT, env=env)
    for _ in range(60):
        if proc.poll() is not None:
            raise RuntimeError(f"ryu-manager exited early, see {logfile}")
        if port_open(CTRL_PORT):
            return proc
        time.sleep(0.25)
    proc.kill()
    raise RuntimeError(f"ryu-manager did not open port {CTRL_PORT}")


def clear_qos():
    """Remove every OVS QoS/queue record (left by this or an earlier run)."""
    for port in sh("ovs-vsctl --bare --columns=name find port "
                   "'qos!=[]'").stdout.split():
        sh(f"ovs-vsctl clear port {port} qos")
    sh("ovs-vsctl -- --all destroy qos -- --all destroy queue")


def setup_htb(port, rate_mbps):
    """linux-htb on the server-facing switch port: queue 1 = rate_mbps cap.

    This replaces the tc qdisc TCLink put on that port; h1's own link is
    still shaped to 100 Mbps by TCLink, so capacity is unchanged.
    """
    r = int(rate_mbps * 1e6)
    res = sh(f"ovs-vsctl -- set port {port} qos=@q "
             f"-- --id=@q create qos type=linux-htb "
             f"other-config:max-rate={LINK_BPS} "
             f"queues:0=@q0 queues:{QUEUE_ID}=@q1 "
             f"-- --id=@q0 create queue other-config:max-rate={LINK_BPS} "
             f"-- --id=@q1 create queue other-config:min-rate={r} "
             f"other-config:max-rate={r}")
    if res.returncode != 0:
        raise RuntimeError(f"ovs-vsctl QoS setup failed: {res.stderr}")


def run_one(net, duration, omit, udp, tag):
    cmd = ["iperf3", "-c", SERVER_IP, "-p", str(IPERF_PORT),
           "-t", str(duration), "-O", str(omit), "-J"]
    if udp:
        cmd += ["-u", "-b", UDP_OFFERED]
    p = net.get("h1").popen(cmd, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    out, err = p.communicate(timeout=duration + omit + 30)
    raw = out.decode()
    with open(os.path.join(RAW, f"{tag}.json"), "w") as f:
        f.write(raw)
    try:
        mbps, retr, loss = parse_iperf(raw, udp)
    except Exception as e:
        info(f"*** iperf3 failed ({tag}): {e} {err.decode().strip()}\n")
        return float("nan"), "", "", ""
    sent = ""
    if udp:
        sent = round(json.loads(raw)["end"]["sum"]["bits_per_second"] / 1e6, 2)
    return mbps, retr, loss, sent


def run_config(mode, rate, burst, args, writer, fh):
    """Start Ryu + Mininet for one configuration and run all repeats."""
    label = (f"{mode}" if mode == "none"
             else f"{mode}_r{rate}" + (f"_b{burst}" if mode == "meter" else ""))
    info(f"\n===== {label} =====\n")
    env = {"CALIB_MODE": mode,
           "CALIB_RATE_KBPS": str(int(rate * 1000) if rate else 0),
           "CALIB_BURST_KBITS": str(burst or 0),
           "CALIB_QUEUE_ID": str(QUEUE_ID)}
    ryu = start_ryu(env, os.path.join(RAW, f"{label}_ryu.log"))
    net = build_net()
    srv_proc = None
    try:
        net.start()
        if not net.waitConnected(timeout=15):
            raise RuntimeError("switch did not connect to the controller")
        time.sleep(1)
        if mode == "queue":
            s1, server = net.get("s1"), net.get("server")
            port = server.connectionsTo(s1)[0][1].name
            setup_htb(port, rate)
        if net.pingAll() > 0:
            raise RuntimeError("pingall lost packets - forwarding is broken")

        srv_proc = net.get("server").popen(
            ["iperf3", "-s", "-p", str(IPERF_PORT)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)

        for rep in range(1, args.repeats + 1):
            for udp in (True, False):
                proto = "udp" if udp else "tcp"
                mbps, retr, loss, sent = run_one(
                    net, args.duration, args.omit, udp,
                    f"{label}_{proto}_{rep}")
                ratio = round(mbps / rate, 3) if rate else ""
                writer.writerow({
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                    "mode": mode, "configured_mbps": rate or "",
                    "burst_kbit": burst or "", "protocol": proto,
                    "repeat": rep, "duration_s": args.duration,
                    "delivered_mbps": round(mbps, 2), "ratio": ratio,
                    "udp_sent_mbps": sent, "udp_loss_pct": loss,
                    "tcp_retransmits": retr})
                fh.flush()
                info(f"    {proto} rep {rep}: {mbps:7.2f} Mbps"
                     + (f"  ({ratio:.2f} x configured)" if rate else "") + "\n")
                time.sleep(2)

        # Switch state for this configuration (meter drop counters etc.).
        with open(os.path.join(RAW, f"{label}_ovs.txt"), "w") as f:
            for title, cmd in [
                ("FLOWS", "ovs-ofctl -O OpenFlow13 dump-flows s1"),
                ("METERS", "ovs-ofctl -O OpenFlow13 dump-meters s1"),
                ("METER STATS", "ovs-ofctl -O OpenFlow13 meter-stats s1"),
                ("QOS", "ovs-appctl qos/show s1-eth6"),
                ("TC", "tc -s class show dev s1-eth6"),
                ("KERNEL DATAPATH FLOWS", "ovs-appctl dpctl/dump-flows"),
            ]:
                f.write(f"===== {title} =====\n{sh(cmd).stdout}\n")
    finally:
        if srv_proc:
            srv_proc.terminate()
        if mode == "queue":
            clear_qos()
        net.stop()
        stop_ryu(ryu)


# ---------------------------------------------------------------------- #
def load_rows():
    if not os.path.exists(CSV_PATH):
        return []
    with open(CSV_PATH) as f:
        return list(csv.DictReader(f))


def key(mode, rate, burst):
    return (mode, str(rate or ""), str(burst or ""))


def summarize(rows):
    """{(mode, rate, burst): {proto: [delivered...]}}"""
    out = {}
    for r in rows:
        k = (r["mode"], r["configured_mbps"], r["burst_kbit"])
        try:
            v = float(r["delivered_mbps"])
        except ValueError:
            continue
        if v == v:  # skip NaN
            out.setdefault(k, {}).setdefault(r["protocol"], []).append(v)
    return out


def mean(xs):
    return statistics.mean(xs) if xs else float("nan")


def within(delivered, rate):
    return abs(delivered / rate - 1) <= TOLERANCE


def evaluate(summ, mode, rates, burst):
    """Return (passes, worst_abs_error, per-rate details)."""
    worst, ok, details = 0.0, True, []
    for rate in rates:
        d = summ.get(key(mode, rate, burst), {})
        u, t = mean(d.get("udp", [])), mean(d.get("tcp", []))
        for v in (u, t):
            if v != v:          # missing data counts as a failure
                ok = False
                worst = float("inf")
            else:
                worst = max(worst, abs(v / rate - 1))
                ok = ok and within(v, rate)
        details.append((rate, u, t))
    return ok, worst, details


def fmt_cell(v, rate):
    if v != v:
        return f"{'n/a':>14}"
    mark = "" if within(v, rate) else "*"
    return f"{v:6.2f} ({v / rate:4.2f}){mark:1}"


def report(summ, rates, bursts, ran_htb):
    lines = []
    none = summ.get(key("none", None, None), {})
    c_udp, c_tcp = mean(none.get("udp", [])), mean(none.get("tcp", []))
    lines.append(f"Capacity C (no limiter): UDP {c_udp:.2f} Mbps, "
                 f"TCP {c_tcp:.2f} Mbps")
    lines.append("")
    lines.append("Delivered Mbps (delivered/configured); * = outside +/-10 %")
    hdr = f"{'config':>18} " + " ".join(
        f"{f'{r} Mbps UDP':>15} {f'{r} Mbps TCP':>15}" for r in rates)
    lines.append(hdr)
    rows = [("meter", b, f"meter b={b}") for b in bursts]
    if ran_htb:
        rows.append(("queue", None, "htb queue"))
    results = {}
    for mode, b, name in rows:
        ok, worst, det = evaluate(summ, mode, rates, b)
        results[(mode, b)] = (ok, worst)
        cells = " ".join(f"{fmt_cell(u, r):>15} {fmt_cell(t, r):>15}"
                         for r, u, t in det)
        lines.append(f"{name:>18} {cells}   "
                     f"{'PASS' if ok else 'FAIL'} worst {worst * 100:.0f}%")
    capped = [r for r in rates if c_tcp == c_tcp and r * (1 - TOLERANCE) > c_tcp]
    if capped:
        lines.append(f"\nNote: rates {capped} exceed what the topology can "
                     f"deliver over TCP (C={c_tcp:.1f}); a miss there is the "
                     "topology, not the limiter.")
    passing = [b for b in bursts if results[("meter", b)][0]]
    lines.append("")
    if passing:
        best = min(passing)
        lines.append(f"RECOMMENDATION: meter burst_size = {best} kbit "
                     f"(smallest burst within +/-10 % at every rate; "
                     f"passing bursts: {passing}).")
    else:
        lines.append("RECOMMENDATION: no meter burst size stays within "
                     "+/-10 % at every rate.")
        if ran_htb:
            ok, worst = results[("queue", None)]
            lines.append(f"HTB queue fallback: {'PASS' if ok else 'FAIL'} "
                         f"(worst error {worst * 100:.0f} %). "
                         + ("Use OVS linux-htb queues instead of meters."
                            if ok else "HTB does not pass either; see table."))
    return "\n".join(lines), passing


def write_summary(summ):
    with open(SUMMARY_PATH, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["mode", "configured_mbps", "burst_kbit", "protocol", "n",
                    "mean_mbps", "min_mbps", "max_mbps", "stdev_mbps",
                    "mean_ratio", "within_10pct"])
        for (mode, rate, burst), d in sorted(
                summ.items(), key=lambda kv: (kv[0][0],
                                              float(kv[0][1] or 0),
                                              float(kv[0][2] or 0))):
            for proto, xs in sorted(d.items()):
                m = mean(xs)
                sd = statistics.stdev(xs) if len(xs) > 1 else 0.0
                ratio = round(m / float(rate), 3) if rate else ""
                ok = within(m, float(rate)) if rate else ""
                w.writerow([mode, rate, burst, proto, len(xs), round(m, 2),
                            round(min(xs), 2), round(max(xs), 2),
                            round(sd, 2), ratio, ok])


# ---------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rates", default="10,20,40,60,80",
                    help="configured rates in Mbps, comma separated")
    ap.add_argument("--bursts", default="2000,5000,10000,20000",
                    help="meter burst sizes in kbit, comma separated")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--duration", type=int, default=10)
    ap.add_argument("--omit", type=int, default=2,
                    help="warm-up seconds excluded (TCP slow start)")
    ap.add_argument("--htb", choices=["auto", "yes", "no"], default="auto",
                    help="auto: run the HTB fallback only if no burst passes")
    ap.add_argument("--resume", action="store_true",
                    help="keep results/calibration.csv and skip "
                         "configurations it already has in full")
    ap.add_argument("--report-only", action="store_true",
                    help="no measurements; report from the existing CSV")
    args = ap.parse_args()
    rates = [int(x) for x in args.rates.split(",")]
    bursts = [int(x) for x in args.bursts.split(",")]

    if not args.report_only:
        if os.geteuid() != 0:
            sys.exit("Run as root: sudo python3 calibrate.py")
        if port_open(CTRL_PORT):
            sys.exit(f"Port {CTRL_PORT} is in use; stop the other controller.")

    setLogLevel("info")
    os.makedirs(RAW, exist_ok=True)

    rows = load_rows() if (args.resume or args.report_only) else []
    done = {k for k, d in summarize(rows).items()
            if all(len(d.get(p, [])) >= args.repeats for p in ("udp", "tcp"))}

    if not args.report_only:
        cleanup()
        clear_qos()
        new_file = not (args.resume and rows)
        fh = open(CSV_PATH, "w" if new_file else "a", newline="")
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        if new_file:
            writer.writeheader()

        def run(mode, rate, burst):
            if key(mode, rate, burst) in done:
                info(f"*** skip {mode} {rate} {burst} (already in CSV)\n")
                return
            run_config(mode, rate, burst, args, writer, fh)

        try:
            run("none", None, None)
            for burst in bursts:
                for rate in rates:
                    run("meter", rate, burst)

            summ = summarize(load_rows())
            any_pass = any(evaluate(summ, "meter", rates, b)[0]
                           for b in bursts)
            if args.htb == "yes" or (args.htb == "auto" and not any_pass):
                for rate in rates:
                    run("queue", rate, None)
        finally:
            fh.close()

    summ = summarize(load_rows())
    write_summary(summ)
    ran_htb = any(k[0] == "queue" for k in summ)
    text, _ = report(summ, rates, bursts, ran_htb)

    with open(os.path.join(RESULTS, "calibration_report.txt"), "w") as f:
        f.write(text + "\n")
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if uid and gid:
        subprocess.run(["chown", "-R", f"{uid}:{gid}", RESULTS])

    print("\n" + "=" * 72)
    print(text)
    print(f"\nCSV: {CSV_PATH}\nSummary: {SUMMARY_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
