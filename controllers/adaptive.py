"""
Scenario C - Adaptive fair share with idle-bandwidth borrowing.

Run with:
    ryu-manager --ofp-tcp-listen-port 6653 controllers/adaptive.py

Idea
----
Scenario B (static_fair.py) gives every host a fixed 16 Mbps (80 Mbps / 5),
even if the other four hosts send nothing, so most of the capacity stays
unused. This controller keeps exactly the same switch pipeline and the same
per-host meters, and changes the meter rates at run time:

  * hosts that are not sending ("idle") keep only a small floor (1 Mbps);
  * the rest of the capacity is split equally among the hosts that are
    sending ("active"):

        share = (C - n_idle * floor) / n_active

    e.g. C = 80, one active host:    (80 - 4*1) / 1 = 76 Mbps
                 two active hosts:   (80 - 3*1) / 2 = 38.5 Mbps
                 three active hosts: (80 - 2*1) / 3 = 26 Mbps
  * if nobody is active, every host returns to the static share (16 Mbps),
    so the next host to start sending is not stuck at the floor.

Every host still gets at least an equal share whenever it is active, and it
can only borrow bandwidth that other hosts are leaving idle.

Pipeline (inherited unchanged from static_fair.py)
--------------------------------------------------
    Table 0  "policy"    : prio 10  in_port=i, IPv4, ipv4_dst=10.0.0.100
                                     -> meter i, goto table 1
                           prio 0   everything else -> goto table 1
    Table 1  "forwarding": learning switch from baseline.py

Control loop (once every POLL_INTERVAL_S = 1 s)
-----------------------------------------------
  1. MEASURE   Send OFPFlowStatsRequest for table 0. The reply has a byte
               counter for every host's policy flow. The offered rate is
                   rate = (bytes_now - bytes_before) * 8 / dt.
               The counter is incremented when a packet matches the flow,
               *before* the meter instruction can drop it. So it measures
               what the host tries to send (demand), even while its meter
               is throttling it. A host held at the 1 Mbps floor that wants
               more is still visible.
  2. SMOOTH    EWMA: ewma = alpha * rate + (1 - alpha) * ewma  (alpha 0.5).
  3. CLASSIFY  active immediately when the rate > ACTIVE_THRESHOLD_MBPS;
               idle only after IDLE_POLLS (3) consecutive polls below it.
  4. ALLOCATE  floor for idle hosts, equal split of the rest for active ones.
  5. APPLY     OFPMeterMod(OFPMC_MODIFY) on the existing meter of each host
               whose rate changes by more than 5 %. Meters are never deleted
               and re-added, so traffic is never left unmetered.
  6. LOG       one row per poll in results/adaptive_log.csv, one row per meter
               change in results/adaptive_events.csv.

All tunable values are in config.py.
"""

import csv
import os
import sys
import time

from ryu.controller import ofp_event
from ryu.controller.handler import (DEAD_DISPATCHER, MAIN_DISPATCHER,
                                    set_ev_cls)
from ryu.lib import hub

# Ryu adds this folder (controllers/) to sys.path, so the sibling module
# imports directly. HOST_PORTS / POLICY_TABLE are the same constants
# static_fair uses, so both scenarios agree on which port is which host.
from static_fair import HOST_PORTS, POLICY_TABLE, StaticFairSwitch

# config.py lives in the project root (one level up).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402

# Priority of the per-host metering rules in table 0 (see static_fair.py).
# Used to pick those rules out of the flow-stats reply.
POLICY_PRIORITY = 10

# Reverse map: switch port -> host number (port 1 -> h1, ...).
PORT_TO_HOST = {port: host for host, port in HOST_PORTS.items()}
HOSTS = sorted(HOST_PORTS)  # [1, 2, 3, 4, 5]


def mbps_to_kbps(mbps):
    """OpenFlow meters take rates in kbit/s (integers)."""
    return int(round(mbps * 1000))


def compute_allocation(active):
    """The allocation rule, as a pure function so it is easy to check.

    active : dict {host: bool}
    returns: dict {host: rate in Mbps}
    """
    active_hosts = [h for h, a in active.items() if a]
    n_active = len(active_hosts)
    n_idle = len(active) - n_active

    if n_active == 0:
        # Nobody is sending: fall back to the static equal share, so that
        # whichever host starts first begins at 16 Mbps, not at the floor.
        return {h: config.STATIC_SHARE_MBPS for h in active}

    # Idle hosts keep the floor; the remaining capacity is split equally
    # between the active hosts.
    share = (config.CAPACITY_MBPS - n_idle * config.IDLE_FLOOR_MBPS) / n_active
    return {h: (share if active[h] else config.IDLE_FLOOR_MBPS)
            for h in active}


class AdaptiveSwitch(StaticFairSwitch):
    """static_fair's pipeline + a 1 s measure/allocate/apply loop."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.datapath = None  # the single switch s1, once connected
        self._reset_state()

        # Open the two CSV logs (overwritten on every controller start).
        os.makedirs(os.path.dirname(config.ADAPTIVE_LOG_CSV), exist_ok=True)
        self._poll_file = open(config.ADAPTIVE_LOG_CSV, "w", newline="")
        self._poll_csv = csv.writer(self._poll_file)
        header = ["timestamp"]
        for h in HOSTS:
            header += [f"h{h}_offered_mbps", f"h{h}_active",
                       f"h{h}_assigned_mbps"]
        header += ["n_active"]
        # Extra columns: the unsmoothed sample of each host. The active/idle
        # test uses it when config.ACTIVITY_SIGNAL == "raw".
        header += [f"h{h}_raw_mbps" for h in HOSTS]
        self._poll_csv.writerow(header)

        self._event_file = open(config.ADAPTIVE_EVENTS_CSV, "w", newline="")
        self._event_csv = csv.writer(self._event_file)
        self._event_csv.writerow(["timestamp", "host", "old_mbps", "new_mbps",
                                  "n_active", "active_hosts", "reason"])

        # Background green thread that sends one stats request per interval.
        # (Ryu runs on eventlet; hub.spawn/hub.sleep are cooperative and do
        # not block the OpenFlow message handlers.)
        self._poller = hub.spawn(self._poll_loop)

    def _reset_state(self):
        """Per-host measurement and allocation state.

        Called at start-up and whenever the switch (re)connects, because a
        reconnecting switch gets fresh meters (static share) and flows (byte
        counters back at 0).
        """
        # Last counter sample per host: (flow duration in s, byte_count).
        self.last_sample = {h: None for h in HOSTS}
        self.raw_mbps = {h: 0.0 for h in HOSTS}    # last unsmoothed rate
        self.ewma_mbps = {h: 0.0 for h in HOSTS}   # smoothed offered rate
        # Everybody starts idle; idle_polls = consecutive polls below the
        # threshold (starting "full" means "already idle").
        self.active = {h: False for h in HOSTS}
        self.idle_polls = {h: config.IDLE_POLLS for h in HOSTS}
        # Rate currently programmed into each meter (Mbps). static_fair's
        # install_meters() creates them at the static share.
        self.assigned_mbps = {h: config.STATIC_SHARE_MBPS for h in HOSTS}

    # ------------------------------------------------------------------ #
    # Switch connection / disconnection
    # ------------------------------------------------------------------ #
    def setup_switch(self, datapath):
        """Same initial rules as static_fair, then start measuring."""
        self._reset_state()
        super().setup_switch(datapath)  # meters at 16 Mbps + policy + table-miss
        self.datapath = datapath
        self.logger.info("Adaptive control loop active (every %.1f s)",
                         config.POLL_INTERVAL_S)

    @set_ev_cls(ofp_event.EventOFPStateChange, DEAD_DISPATCHER)
    def _on_disconnect(self, ev):
        if self.datapath is not None and ev.datapath.id == self.datapath.id:
            self.logger.info("Switch disconnected; polling paused")
            self.datapath = None

    # ------------------------------------------------------------------ #
    # Step 1a: ask for the counters, once per interval
    # ------------------------------------------------------------------ #
    def _poll_loop(self):
        while True:
            dp = self.datapath
            if dp is not None:
                parser = dp.ofproto_parser
                # Only table 0 (the policy table); the reply arrives
                # asynchronously in _flow_stats_reply below.
                dp.send_msg(parser.OFPFlowStatsRequest(
                    dp, table_id=POLICY_TABLE))
            hub.sleep(config.POLL_INTERVAL_S)

    # ------------------------------------------------------------------ #
    # Steps 1b-6: the reply drives one full control iteration
    # ------------------------------------------------------------------ #
    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def _flow_stats_reply(self, ev):
        if ev.msg.datapath is not self.datapath:
            return
        now = time.time()

        # Step 1b: offered rate of each host from its policy-flow counter.
        self._measure(ev.msg.body)

        # Steps 3-4: classify, then compute the target rates.
        changed_state = self._classify()
        target = compute_allocation(self.active)

        # Step 5: push the meter changes that are large enough to matter.
        self._apply(target, changed_state, now)

        # Step 6: one log row for this poll.
        self._log_poll(now)

    # ---- Step 1b + 2 ------------------------------------------------- #
    def _measure(self, flow_stats):
        for stat in flow_stats:
            # Only the per-host metering rules (priority 10, match in_port).
            if stat.priority != POLICY_PRIORITY or "in_port" not in stat.match:
                continue
            host = PORT_TO_HOST.get(stat.match["in_port"])
            if host is None:
                continue

            # Use the flow's own age (kept by the switch) as the clock. dt is
            # then the exact time between the two counter readings, without
            # network or scheduling delays on the controller side.
            t = stat.duration_sec + stat.duration_nsec / 1e9
            prev = self.last_sample[host]
            self.last_sample[host] = (t, stat.byte_count)
            if prev is None:
                continue  # first sample: nothing to subtract yet

            dt = t - prev[0]
            dbytes = stat.byte_count - prev[1]
            if dt <= 0 or dbytes < 0:
                continue  # flow was re-installed / counter reset: skip once

            rate = dbytes * 8 / dt / 1e6  # Mbps
            self.raw_mbps[host] = rate
            # Step 2: exponentially weighted moving average.
            a = config.EWMA_ALPHA
            self.ewma_mbps[host] = a * rate + (1 - a) * self.ewma_mbps[host]

    # ---- Step 3 ------------------------------------------------------- #
    def _classify(self):
        """Update active/idle state; return the list of hosts that changed."""
        changed = []
        for h in HOSTS:
            # Which value is compared with the threshold (see config.py for
            # why "raw" is the default).
            signal = (self.raw_mbps[h] if config.ACTIVITY_SIGNAL == "raw"
                      else self.ewma_mbps[h])

            if signal > config.ACTIVE_THRESHOLD_MBPS:
                # Above the threshold: active immediately, reset the counter.
                self.idle_polls[h] = 0
                if not self.active[h]:
                    self.active[h] = True
                    changed.append(f"h{h} active")
            else:
                # Below: count quiet polls; go idle only after IDLE_POLLS
                # in a row (hysteresis against short pauses / noise).
                self.idle_polls[h] += 1
                if self.active[h] and self.idle_polls[h] >= config.IDLE_POLLS:
                    self.active[h] = False
                    changed.append(f"h{h} idle")
        return changed

    # ---- Step 5 ------------------------------------------------------- #
    def _apply(self, target, changed_state, now):
        dp = self.datapath
        ofproto, parser = dp.ofproto, dp.ofproto_parser

        # Hosts whose new rate is more than 5 % away from the installed one.
        updates = []
        for h in HOSTS:
            old, new = self.assigned_mbps[h], target[h]
            if abs(new - old) > config.REALLOC_MIN_CHANGE * old:
                updates.append((h, old, new))
        if not updates:
            return

        # Lower rates first, then raise the others, so that the sum of the
        # meter rates does not briefly go above C during the update.
        updates.sort(key=lambda u: u[2] - u[1])

        n_active = sum(self.active.values())
        active_list = " ".join(f"h{h}" for h in HOSTS if self.active[h])
        reason = ", ".join(changed_state)

        for h, old, new in updates:
            band = parser.OFPMeterBandDrop(rate=mbps_to_kbps(new),
                                           burst_size=config.METER_BURST_KBIT)
            # MODIFY replaces the band of the existing meter in place; the
            # flow in table 0 keeps pointing at meter h without interruption.
            # Flags must match those used when the meter was added.
            dp.send_msg(parser.OFPMeterMod(
                dp, command=ofproto.OFPMC_MODIFY,
                flags=ofproto.OFPMF_KBPS | ofproto.OFPMF_BURST
                | ofproto.OFPMF_STATS,
                meter_id=h, bands=[band]))
            self.assigned_mbps[h] = new

            self.logger.info("Realloc h%d: %.2f -> %.2f Mbps  (active: %s; %s)",
                             h, old, new, active_list or "none", reason)
            self._event_csv.writerow([f"{now:.3f}", f"h{h}", f"{old:.2f}",
                                      f"{new:.2f}", n_active, active_list,
                                      reason])
        self._event_file.flush()

    # ---- Step 6 ------------------------------------------------------- #
    def _log_poll(self, now):
        row = [f"{now:.3f}"]
        for h in HOSTS:
            row += [f"{self.ewma_mbps[h]:.3f}", int(self.active[h]),
                    f"{self.assigned_mbps[h]:.2f}"]
        row += [sum(self.active.values())]
        row += [f"{self.raw_mbps[h]:.3f}" for h in HOSTS]
        self._poll_csv.writerow(row)
        # Flush every poll so the file is complete even if Ryu is killed.
        self._poll_file.flush()
