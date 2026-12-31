#!/usr/bin/env python3
"""
Phase 4 analysis: tables and figures from results/experiments/.

Needs matplotlib, not Mininet or root:
  ryu-env/bin/python analyze.py

Two sets of runs are always reported separately, each with its run counts:
  clean  noisy = False (both neighbouring probes had P3 Jain >= 0.99) and not
         suspect (h1 alone reached the expected rate in P1)
  all    every run that finished, including noisy, suspect and repeated ones

Writes
  results/summary.csv   set, scenario, phase, metric, mean, std, n
  results/summary.md    the same as tables, plus the runs that are not clean
  results/figures/*_clean.png and *_all.png
std is the sample standard deviation over runs (blank for a single run).
"""

import argparse
import csv
import math
import os
import statistics
import sys

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except ImportError:
    sys.exit("matplotlib not found. Use: ryu-env/bin/python analyze.py")

ROOT = os.path.dirname(os.path.abspath(__file__))
SCENARIOS = {"A": "A baseline", "B": "B static", "C": "C adaptive"}
# Fixed colour per scenario (colour-blind-safe set).
COLORS = {"A": "#257de0", "B": "#f47230", "C": "#00b894"}
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
HOSTS = ["h1", "h2", "h3"]
HOST_LINES = {"h1": "-", "h2": "--", "h3": ":"}
PHASES = ["P1 h1", "P2 h1+h2", "P3 h1+h2+h3", "P4 h1+h3"]
WHOLE = "Whole run 0-60 s"   # every second, nothing skipped; utilization only
CAPACITY_MBPS = 80
SETTLE_S = 5                # skipped at the start of a phase (run_experiments.py)
MSS_BYTES = 1448            # TCP payload per packet
UTIL_NOTE = ("\\* 80 Mbps is the managed capacity, not the link limit. Scenario A "
             "can exceed 100 % because it is unmanaged (measured TCP maximum "
             "about 89 Mbps).")
SETS = ("clean", "all")

METRICS = [  # column in *_phases.csv, label, decimals
    ("n_active", "Sending hosts", 0),
    ("h1_mbps", "h1 (Mbps)", 2),
    ("h2_mbps", "h2 (Mbps)", 2),
    ("h3_mbps", "h3 (Mbps)", 2),
    ("total_mbps", "Total (Mbps)", 2),
    ("util_pct", "Utilization (% of 80 Mbps) \\*", 1),
    ("jain", "Jain index", 4),
    ("rtt_mean_ms", "RTT mean (ms)", 2),
    ("rtt_p95_ms", "RTT p95 (ms)", 2),
    ("ping_loss_pct", "Ping loss (%)", 2),
    ("h1_retx", "h1 retransmits", 1),
    ("h2_retx", "h2 retransmits", 1),
    ("h3_retx", "h3 retransmits", 1),
    ("retx_total", "Retransmits, all hosts", 1),
    ("h1_retx_pct", "h1 retransmit rate (%)", 2),
    ("h2_retx_pct", "h2 retransmit rate (%)", 2),
    ("h3_retx_pct", "h3 retransmit rate (%)", 2),
    ("retx_total_pct", "Retransmit rate, all hosts (%)", 2),
    ("retx_total_full", "Retransmits incl. first 5 s", 1),
    ("retx_total_full_pct", "Retransmit rate incl. first 5 s (%)", 2),
    ("cpu_busy_pct", "CPU busy (%)", 1),
]


# ---------------------------------------------------------------------- #
# Data
# ---------------------------------------------------------------------- #
def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def stats(values):
    """(mean, sample std or None, n), ignoring None."""
    v = [x for x in values if x is not None]
    if not v:
        return None, None, 0
    return (statistics.fmean(v), statistics.stdev(v) if len(v) > 1 else None,
            len(v))


def num(text):
    if text in ("", None):
        return None
    v = float(text)
    return None if math.isnan(v) else v


def why_not_clean(run):
    reasons = []
    if run["noisy"] == "True":
        reasons.append("noisy probe")
    elif run["noisy"] != "False":
        reasons.append("no probe before or after")
    if run["suspect"] != "False":
        reasons.append("suspect: h1 alone too slow in P1")
    return ", ".join(reasons)


def add_derived(run):
    """Add values computed from the per-second timeline to run["phases"]:
    retransmit rates per phase and the utilization of the whole run."""
    timeline = run["timeline"]
    if len(timeline) != 60:
        sys.exit(f"{run['tag']}: timeline has {len(timeline)} rows, not 60")

    def rate(rows, hosts):
        """Retransmits per 100 delivered packets (delivered bytes / MSS)."""
        retx = sum(num(r[f"{h}_retx"]) or 0 for r in rows for h in hosts)
        mbit = sum(num(r[f"{h}_mbps"]) or 0 for r in rows for h in hosts)
        return 100 * retx / (mbit * 1e6 / 8 / MSS_BYTES) if mbit else None

    for name, phase in run["phases"].items():
        full = [r for r in timeline if r["phase"] == name]
        settled = full[SETTLE_S:]
        active = [h for h in HOSTS if h in name]
        for h in HOSTS:
            phase[f"{h}_retx_pct"] = (rate(settled, [h]) if h in active
                                      else None)
        phase["retx_total_pct"] = rate(settled, active)
        phase["retx_total_full_pct"] = rate(full, active)
    mean_mbps = statistics.fmean(float(r["total_mbps"]) for r in timeline)
    run["phases"][WHOLE] = {"util_pct": 100 * mean_mbps / CAPACITY_MBPS}


def load(exp_dir):
    """(finished runs with their data attached, failed runs)."""
    path = os.path.join(exp_dir, "runs.csv")
    if not os.path.exists(path):
        sys.exit(f"{path} not found: run run_experiments.py first")
    exp = [r for r in read_csv(path) if r["kind"] == "experiment"]
    ok = [r for r in exp if r["status"] == "ok"]
    if not ok:
        sys.exit("runs.csv has no finished experiment runs")
    for r in ok:
        base = os.path.join(exp_dir, r["tag"])
        r["phases"] = {p["phase"]: p for p in read_csv(base + "_phases.csv")}
        r["timeline"] = read_csv(base + "_timeline.csv")
        r["reaction"] = (read_csv(base + "_reaction.csv")
                         if r["scenario"] == "C" else [])
        r["why"] = why_not_clean(r)
        add_derived(r)
    return ok, [r for r in exp if r["status"] != "ok"]


def summarise(runs):
    """{(scenario, phase, metric): (mean, std, n)}"""
    keys = [(p, m) for p in PHASES for m, _, _ in METRICS]
    return {(s, p, m): stats([num(r["phases"][p][m]) for r in runs
                              if r["scenario"] == s])
            for s in SCENARIOS for p, m in keys + [(WHOLE, "util_pct")]}


def summarise_reaction(runs):
    """[(event, host, trigger?, alloc stats, conv stats, runs)] for C.
    conv n < runs means that the host did not converge in the other runs."""
    rows = [x for r in runs for x in r["reaction"]]
    out = []
    for event, host in dict.fromkeys((x["event"], x["host"]) for x in rows):
        sel = [x for x in rows if (x["event"], x["host"]) == (event, host)]
        out.append((event, host, sel[0]["trigger"],
                    stats([num(x["alloc_s"]) for x in sel]),
                    stats([num(x["conv_s"]) for x in sel]), len(sel)))
    return out


# ---------------------------------------------------------------------- #
# Tables
# ---------------------------------------------------------------------- #
def cell(st, dec):
    mean, std, n = st
    if not n:
        return "– (n=0)"
    pm = f" ± {std:.{dec}f}" if std is not None else ""
    return f"{mean:.{dec}f}{pm} (n={n})"


def count_line(runs):
    return ", ".join(f"{s}: {sum(r['scenario'] == s for r in runs)}"
                     for s in SCENARIOS)


def c_vs_b(summary):
    """[(phase, util B, util C, gain, jain B, jain C, change)] as strings."""
    out = []
    for p in PHASES:
        row = [p]
        for m, dec in (("util_pct", 1), ("jain", 4)):
            b, c = summary["B", p, m], summary["C", p, m]
            diff = f"{c[0] - b[0]:+.{dec}f}" if b[2] and c[2] else "–"
            row += [cell(b, dec), cell(c, dec), diff]
        out.append(row)
    b, c = summary["B", WHOLE, "util_pct"], summary["C", WHOLE, "util_pct"]
    diff = f"{c[0] - b[0]:+.1f}" if b[2] and c[2] else "–"
    out.append([WHOLE, cell(b, 1), cell(c, 1), diff, "–", "–", "–"])
    return out


CVB_HEAD = ["Phase", "Util. B (%) \\*", "Util. C (%) \\*", "Gain (% points)",
            "Jain B", "Jain C", "Change"]


def md_table(head, rows):
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return lines + ["| " + " | ".join(map(str, r)) + " |" for r in rows] + [""]


def text_table(head, rows):
    width = [max(len(str(r[i])) for r in [head] + rows)
             for i in range(len(head))]
    return "\n".join("  ".join(str(c).ljust(w) for c, w in zip(r, width))
                     for r in [head] + rows)


def write_tables(out_dir, sets, summaries, reactions, failed):
    with open(os.path.join(out_dir, "summary.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["set", "scenario", "phase", "metric", "mean", "std", "n"])

        def put(name, s, phase, metric, st):
            w.writerow([name, s, phase, metric]
                       + ["" if v is None else f"{v:.4f}" for v in st[:2]]
                       + [st[2]])
        for name in SETS:
            for (s, p, m), st in summaries[name].items():
                put(name, s, p, m, st)
            seen = set()
            for event, host, trig, alloc, conv, _n in reactions[name]:
                if event not in seen:  # one alloc_s per event
                    put(name, "C", event, f"alloc_s ({trig})", alloc)
                    seen.add(event)
                put(name, "C", event, f"conv_s ({host})", conv)

    md = ["# Phase 4 results", "",
          "Mean ± sample standard deviation over n runs. The first 5 s of "
          "each phase are left out. A = baseline (no meters), B = static "
          "16 Mbps per host, C = adaptive.", "",
          f"Retransmit rate = TCP retransmits / delivered packets, with "
          f"delivered packets = delivered bytes / {MSS_BYTES}. Throughput and delivered bytes are "
          "iperf3's per-second counts at the sender.", ""]
    for name in SETS:
        runs = sets[name]
        md += [f"## {'Clean' if name == 'clean' else 'All'} runs "
               f"({len(runs)}; {count_line(runs)})", ""]
        if not runs:
            md += ["No runs in this set.", ""]
            continue
        md += ["### Utilization (% of 80 Mbps) \\*", ""] + md_table(
            ["Phase"] + list(SCENARIOS.values()),
            [[p] + [cell(summaries[name][s, p, "util_pct"], 1)
                    for s in SCENARIOS] for p in PHASES + [WHOLE]])
        md += [UTIL_NOTE + " The whole-run row is the mean over all 60 s of a "
               "run, including the first seconds of each phase.", ""]
        for p in PHASES:
            md += [f"### {p}", ""] + md_table(
                ["Metric"] + list(SCENARIOS.values()),
                [[label] + [cell(summaries[name][s, p, m], dec)
                            for s in SCENARIOS]
                 for m, label, dec in METRICS
                 if any(summaries[name][s, p, m][2] for s in SCENARIOS)])
            md += [UTIL_NOTE, ""]
        md += ["### C vs B", ""] + md_table(CVB_HEAD, c_vs_b(summaries[name]))
        md += [UTIL_NOTE, ""]
        if reactions[name]:
            md += ["### Reaction time of C", "",
                   "alloc_s: event to first meter change of the host that "
                   "joined or stopped. conv_s: event to the end of the first "
                   "second within 10 % of the new target; a smaller n than "
                   "runs means it was never reached in the others.", ""]
            md += md_table(
                ["Event", "Host", "alloc_s", "conv_s", "Runs"],
                [[e, h, cell(al, 2), cell(co, 1), n]
                 for e, h, _t, al, co, n in reactions[name]])
    not_clean = [r for r in sets["all"] if r["why"]]
    md += [f"## Runs that are not clean ({len(not_clean)})", ""]
    md += (md_table(["Run", "Reason", "Probe before", "Probe after",
                     "P1 h1 (Mbps)"],
                    [[r["tag"], r["why"], r["probe_before"] or "–",
                      r["probe_after"] or "–", r["p1_h1_mbps"]]
                     for r in not_clean]) if not_clean else ["None.", ""])
    if failed:
        md += [f"## Failed runs, no data ({len(failed)})", ""] + md_table(
            ["Run", "Error"],
            [[r["tag"], " ".join(r["error"].split()).replace("|", "/")]
             for r in failed])
    with open(os.path.join(out_dir, "summary.md"), "w") as f:
        f.write("\n".join(md))


# ---------------------------------------------------------------------- #
# Figures
# ---------------------------------------------------------------------- #
def style():
    plt.rcParams.update({
        "font.size": 9, "axes.titlesize": 10, "axes.titleweight": "bold",
        "axes.edgecolor": MUTED, "axes.labelcolor": INK, "text.color": INK,
        "xtick.color": MUTED, "ytick.color": MUTED, "axes.grid": True,
        "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.8,
        "axes.axisbelow": True, "axes.spines.top": False,
        "axes.spines.right": False, "legend.frameon": False,
        "figure.facecolor": "white", "savefig.dpi": 200,
        "savefig.bbox": "tight"})


def fig_throughput(runs):
    fig, axes = plt.subplots(3, 1, figsize=(7.5, 8), sharex=True, sharey=True,
                             layout="constrained")
    top = 100
    for ax, (s, label) in zip(axes, SCENARIOS.items()):
        sel = [r for r in runs if r["scenario"] == s]
        for h in HOSTS:
            xs, mid, lo, hi = [], [], [], []
            for t in range(60):
                m, sd, n = stats([num(r["timeline"][t][f"{h}_mbps"])
                                  for r in sel if t < len(r["timeline"])])
                if n:
                    xs.append(t + 0.5)
                    mid.append(m)
                    lo.append(m - (sd or 0))
                    hi.append(m + (sd or 0))
                    top = max(top, hi[-1] * 1.05)
            ax.fill_between(xs, lo, hi, color=COLORS[s], alpha=0.18, lw=0)
            ax.plot(xs, mid, HOST_LINES[h], color=COLORS[s], lw=2, label=h)
        for t in (15, 30, 45):
            ax.axvline(t, color=MUTED, lw=0.8, alpha=0.5)
        ax.set_title(f"{label} (n={len(sel)})", loc="left")
        ax.set_ylabel("Throughput (Mbps)")
        ax.set_xlim(0, 60)
        ax.legend(ncols=3, loc="upper right", handlelength=3)
    for x, name in zip((7.5, 22.5, 37.5, 52.5), PHASES):
        axes[0].text(x, 1.14, name, color=MUTED, ha="center",
                     transform=axes[0].get_xaxis_transform())
    axes[0].set_ylim(0, top)  # shared by all panels
    axes[-1].set_xlabel("Time (s)")
    return fig, "Per-host throughput, mean and std band"


def bars(ax, summary, metric, dec, phases=PHASES):
    """Grouped bars: phases on x, one bar per scenario, error bar = std."""
    width = 0.27
    top = 0
    for i, s in enumerate(SCENARIOS):
        for j, p in enumerate(phases):
            m, sd, n = summary[s, p, metric]
            if not n:
                continue
            x = j + (i - 1) * width
            ax.bar(x, m, width - 0.03, color=COLORS[s])
            if sd is not None:
                ax.errorbar(x, m, yerr=[[min(sd, m)], [sd]], color=INK,
                            lw=1, capsize=2.5)
            ax.annotate(f"{m:.{dec}f}", (x, m + (sd or 0)), (0, 3),
                        textcoords="offset points", ha="center", fontsize=6.5,
                        bbox=dict(fc="white", ec="none", pad=0.6), zorder=5)
            top = max(top, m + (sd or 0))
    ax.set_xticks(range(len(phases)),
                  ["Whole run\n0–60 s" if p == WHOLE else p.replace(" ", "\n", 1)
                   for p in phases])
    ax.tick_params(axis="x", length=0)
    ax.set_ylim(0, (top or 1) * 1.12)


def scenario_legend(fig, runs):
    handles = [plt.Rectangle((0, 0), 1, 1, color=COLORS[s]) for s in SCENARIOS]
    labels = [f"{label} (n={sum(r['scenario'] == s for r in runs)})"
              for s, label in SCENARIOS.items()]
    fig.legend(handles, labels, ncols=3, loc="outside lower center")


def fig_utilization(runs, summary):
    fig, ax = plt.subplots(figsize=(7.5, 4), layout="constrained")
    bars(ax, summary, "util_pct", 1, PHASES + [WHOLE])
    ax.axvline(len(PHASES) - 0.5, color=MUTED, lw=0.8, alpha=0.5)
    ax.axhline(100, color=MUTED, lw=1, ls="--")
    ax.set_ylim(0, max(118, ax.get_ylim()[1]))
    ax.set_ylabel(f"Utilization (% of C = {CAPACITY_MBPS} Mbps)")
    ax.set_xlabel("Phase (sending hosts), first 5 s skipped; "
                  "whole run: all 60 s\n"
                  "80 Mbps is the managed capacity. A is unmanaged and can "
                  "exceed 100 % (measured TCP max about 89 Mbps).")
    scenario_legend(fig, runs)
    return fig, "Total utilization per phase, mean ± std"


def fig_jain(runs, summary):
    fig, ax = plt.subplots(figsize=(7.5, 4), layout="constrained")
    bars(ax, summary, "jain", 3)
    ax.set_ylabel("Jain fairness index (1 = equal)")
    ax.set_xlabel("Phase (sending hosts); P1 has one host, so always 1")
    scenario_legend(fig, runs)
    return fig, "Jain index over sending hosts per phase, mean ± std"


def fig_latency(runs, summary):
    fig, axes = plt.subplots(4, 1, figsize=(7.5, 11), layout="constrained")
    for ax, metric, dec, label in (
            (axes[0], "rtt_mean_ms", 1, "RTT mean (ms)"),
            (axes[1], "rtt_p95_ms", 1, "RTT p95 (ms)"),
            (axes[2], "retx_total", 0, "TCP retransmits (segments)"),
            (axes[3], "retx_total_pct", 1,
             "Retransmit rate\n(% of delivered packets)")):
        bars(ax, summary, metric, dec)
        ax.set_ylabel(label)
    top = max(ax.get_ylim()[1] for ax in axes[:2])
    for ax in axes[:2]:
        ax.set_ylim(0, top)
    axes[-1].set_xlabel("Phase (sending hosts)")
    scenario_legend(fig, runs)
    return fig, "Ping RTT h5 to server and TCP retransmits, mean ± std"


def fig_reaction(runs, reaction):
    """alloc_s of the trigger host; conv_s of every sending host."""
    events = list(dict.fromkeys(r[0] for r in reaction))
    fig, axes = plt.subplots(1, 2, figsize=(7.5, 4), layout="constrained",
                             width_ratios=[2, 3])
    y, ticks, labels = 0, [], []
    for i, ev in enumerate(events):
        rows = [r for r in reaction if r[0] == ev]
        m, sd, n = rows[0][3]
        if n:
            axes[0].bar(i, m, 0.55, color=COLORS["C"])
            if sd is not None:
                axes[0].errorbar(i, m, yerr=[[min(sd, m)], [sd]], color=INK,
                                 lw=1, capsize=2.5)
            axes[0].annotate(f"{m:.2f}", (i, m + (sd or 0)), (0, 3),
                             textcoords="offset points", ha="center",
                             fontsize=7)
        for _e, host, _t, _al, (m, sd, n), total in rows:
            if n:
                axes[1].bar(y, m, 0.8, color=COLORS["C"])
                if sd is not None:
                    axes[1].errorbar(y, m, yerr=[[min(sd, m)], [sd]],
                                     color=INK, lw=1, capsize=2.5)
            note = f"{m:.1f}" if n else "never"
            if n < total:
                note += f"\n{n}/{total}"
            axes[1].annotate(note, (y, (m or 0) + (sd or 0)), (0, 3),
                             textcoords="offset points", ha="center",
                             fontsize=7)
            ticks.append(y)
            labels.append(f"{host}\n{ev.split()[0]}")
            y += 1
        y += 0.6
    axes[0].set_xticks(range(len(events)),
                       [e.replace("  ", " ").replace(" ", "\n", 1)
                        for e in events])
    axes[1].set_xticks(ticks, labels)
    axes[1].set_xlim(-0.9, y - 0.6 - 0.1)
    for ax in axes:
        ax.tick_params(axis="x", length=0)
        ax.set_ylim(0, ax.get_ylim()[1] * 1.12)
    axes[0].set_ylabel("Reaction time alloc_s (s)")
    axes[0].set_title("Event to meter change", loc="left")
    axes[0].set_xlabel("Event")
    axes[1].set_ylabel("Convergence time conv_s (s)")
    axes[1].set_title("Event to within 10 % of target", loc="left")
    axes[1].set_xlabel("Host and event time")
    return fig, f"Reaction of C adaptive, mean ± std (n={len(runs)} runs)"


def write_figures(fig_dir, name, runs, summary, reaction):
    """The five figures of one set. Without data the old file is removed, so
    a figure never shows an earlier data set."""
    os.makedirs(fig_dir, exist_ok=True)
    c_runs = [r for r in runs if r["scenario"] == "C"]
    jobs = {
        "a_throughput": lambda: fig_throughput(runs) if runs else None,
        "b_utilization": lambda: (fig_utilization(runs, summary)
                                  if runs else None),
        "c_jain": lambda: fig_jain(runs, summary) if runs else None,
        "d_latency_retransmits": lambda: (fig_latency(runs, summary)
                                          if runs else None),
        "e_reaction": lambda: (fig_reaction(c_runs, reaction)
                               if reaction else None),
    }
    for fname, make in jobs.items():
        path = os.path.join(fig_dir, f"{fname}_{name}.png")
        res = make()
        if res is None:
            if os.path.exists(path):
                os.remove(path)
            print(f"no {name} runs for {os.path.basename(path)}")
            continue
        fig, title = res
        fig.suptitle(f"{title} – {name} runs", fontsize=11)
        fig.savefig(path)
        plt.close(fig)


# ---------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="Phase 4 analysis")
    ap.add_argument("--results", default=os.path.join(ROOT, "results"),
                    help="folder with experiments/ (default: results)")
    args = ap.parse_args()
    runs, failed = load(os.path.join(args.results, "experiments"))
    sets = {"clean": [r for r in runs if not r["why"]], "all": runs}
    summaries = {n: summarise(r) for n, r in sets.items()}
    reactions = {n: summarise_reaction(r) for n, r in sets.items()}

    write_tables(args.results, sets, summaries, reactions, failed)
    style()
    for name in SETS:
        write_figures(os.path.join(args.results, "figures"), name, sets[name],
                      summaries[name], reactions[name])
        print(f"\n=== C vs B, {name.upper()} runs: {len(sets[name])} "
              f"({count_line(sets[name])}) ===")
        print(text_table([h.replace("\\*", "*") for h in CVB_HEAD],
                         c_vs_b(summaries[name])))
        print(UTIL_NOTE.replace("\\*", "*"))
    if failed:
        print(f"\n{len(failed)} failed runs have no data: "
              + ", ".join(r["tag"] for r in failed))
    print(f"\nWritten: {args.results}/summary.csv, summary.md, figures/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
