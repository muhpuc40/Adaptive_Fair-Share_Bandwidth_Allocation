"""
Scenario B - Static fair share: each client host is capped at an equal share
of the managed capacity (config.py: 80 Mbps / 5 hosts = 16 Mbps) toward the
server using OpenFlow 1.3 meters.

Run with:
    ryu-manager --ofp-tcp-listen-port 6653 controllers/static_fair.py

Topology assumptions (see topo.py)
----------------------------------
    switch port 1..5  ->  h1..h5   (10.0.0.1 .. 10.0.0.5)
    switch port 6     ->  server   (10.0.0.100)
    every link 100 Mbps nominal, so the server link is the shared bottleneck.
    Measured TCP capacity is about 86 Mbps, so we manage C = 80 Mbps (below
    it, so the meters, not the link, decide the shares):
    80 Mbps / 5 hosts = 16 Mbps fair share per host. All of these values
    come from config.py, which the adaptive controller will also use.

Pipeline (two flow tables)
--------------------------
    Table 0  "policy"   : decides whether a packet is rate limited
        prio 10  in_port=i, IPv4, ipv4_dst=10.0.0.100
                 -> meter i, then goto table 1          (one rule per host)
        prio 0   (everything else: ARP, server->host replies, host<->host)
                 -> goto table 1                          (no limit)

    Table 1  "forwarding": the unchanged learning switch from baseline.py
        prio 1   learned MAC rules -> output port
        prio 0   table-miss -> controller

Separating policy (table 0) from forwarding (table 1) means the learning
switch never has to know about rate limits, and ARP / reverse traffic is never
metered. Forwarding is therefore exactly the same as in Scenario A.

Meters
------
One meter per host (meter_id = host number), so each host gets its own
independent token bucket at the static share. One shared meter would cap all
hosts together at a single share. Each meter has a single DROP band: packets that exceed
the rate are dropped by the switch, and TCP then backs off to about the
metered rate.
"""

import os
import sys

from baseline import BaselineSwitch  # Ryu adds this folder to sys.path

# config.py lives in the project root (one level up), which Ryu does not add
# to sys.path.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import CFG  # noqa: E402

# ---------------------------------------------------------------------- #
# Experiment parameters
# ---------------------------------------------------------------------- #
SERVER_IP = "10.0.0.100"

# host number -> switch port it is attached to (from topo.py link order)
HOST_PORTS = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5}

RATE_KBPS = CFG.static_share_kbps  # 16 000 kbit/s = 80 Mbps / 5 hosts

# Token-bucket depth in kilobits. It must be larger than one GSO/TSO
# "super-packet" (up to 64 KB = 512 kbit), because Mininet veths hand the
# switch such large segments. Calibration (calibrate.py) showed that 2000 kbit
# is still too small for TCP: h1 reached only 58% of a 20 Mbps target. With
# >= 10 000 kbit, TCP stays within +/-3% of the target from 10 to 80 Mbps.
BURST_KBITS = CFG.meter_burst_kbit

POLICY_TABLE = 0
FORWARD_TABLE = 1


class StaticFairSwitch(BaselineSwitch):
    # Learning-switch rules go to table 1. Table 0 is the policy table.
    FORWARD_TABLE = FORWARD_TABLE

    def setup_switch(self, datapath):
        """Push meters + policy rules, then the normal table-miss rule."""
        self.install_meters(datapath)
        self.install_policy_rules(datapath)
        super().setup_switch(datapath)  # table-miss in FORWARD_TABLE

    # ------------------------------------------------------------------ #
    def install_meters(self, datapath):
        """Create one drop meter per client host, at the static share."""
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        # Remove meters left over from an earlier controller run, so that
        # OFPMC_ADD below cannot fail with "meter exists".
        datapath.send_msg(parser.OFPMeterMod(
            datapath, command=ofproto.OFPMC_DELETE, meter_id=ofproto.OFPM_ALL))

        for host, _port in HOST_PORTS.items():
            band = parser.OFPMeterBandDrop(rate=RATE_KBPS,
                                           burst_size=BURST_KBITS)
            datapath.send_msg(parser.OFPMeterMod(
                datapath,
                command=ofproto.OFPMC_ADD,
                # KBPS: rate is in kbit/s.  BURST: use our burst_size.
                # STATS: keep packet/byte counters (to check the meter works).
                flags=ofproto.OFPMF_KBPS | ofproto.OFPMF_BURST
                | ofproto.OFPMF_STATS,
                meter_id=host,
                bands=[band]))
            self.logger.info("Meter %d: h%d capped at %d kbps (burst %d kbit)",
                             host, host, RATE_KBPS, BURST_KBITS)

    # ------------------------------------------------------------------ #
    def install_policy_rules(self, datapath):
        """Table 0: send host->server IPv4 traffic through its meter."""
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        goto_forwarding = parser.OFPInstructionGotoTable(FORWARD_TABLE)

        for host, port in HOST_PORTS.items():
            match = parser.OFPMatch(in_port=port,
                                    eth_type=0x0800,  # IPv4 (ARP is 0x0806)
                                    ipv4_dst=SERVER_IP)
            # Instruction order is fixed by the OpenFlow spec: the meter is
            # applied first, and packets it drops never reach table 1.
            self.add_flow(datapath, priority=10, match=match,
                          table_id=POLICY_TABLE,
                          extra_instructions=[
                              parser.OFPInstructionMeter(host),
                              goto_forwarding])

        # Default policy: everything else goes to forwarding without a limit.
        self.add_flow(datapath, priority=0, match=parser.OFPMatch(),
                      table_id=POLICY_TABLE,
                      extra_instructions=[goto_forwarding])
