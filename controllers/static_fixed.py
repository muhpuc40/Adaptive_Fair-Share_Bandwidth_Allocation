"""
Diagnostic controller for Phase 3b (control experiment "static26").

Same pipeline as static_fair.py (per-host drop meters in table 0, learning
switch in table 1), but the meter rates are fixed per host and never
modified at run time:

    h1, h2, h3 : 26 Mbps   (the adaptive controller's 3-active share)
    h4, h5     :  1 Mbps   (the adaptive controller's idle floor)

So the staged run sees exactly the meters the adaptive controller installs in
P3 (30-45 s), but without any OFPMC_MODIFY and without h3 ever being at the
1 Mbps floor. If h3 still lags behind h1/h2 here, the cause is not the
adaptive logic.

Run with:
    ryu-manager --ofp-tcp-listen-port 6653 controllers/static_fixed.py
"""

import os
import sys

from static_fair import BURST_KBITS, HOST_PORTS, StaticFairSwitch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402

# Fixed rate per host, Mbps.
FIXED_RATES_MBPS = {1: 26.0, 2: 26.0, 3: 26.0,
                    4: config.IDLE_FLOOR_MBPS, 5: config.IDLE_FLOOR_MBPS}


class StaticFixedSwitch(StaticFairSwitch):
    """static_fair with a fixed, per-host meter rate table."""

    def install_meters(self, datapath):
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        datapath.send_msg(parser.OFPMeterMod(
            datapath, command=ofproto.OFPMC_DELETE, meter_id=ofproto.OFPM_ALL))
        for host in HOST_PORTS:
            rate_kbps = int(round(FIXED_RATES_MBPS[host] * 1000))
            band = parser.OFPMeterBandDrop(rate=rate_kbps,
                                           burst_size=BURST_KBITS)
            datapath.send_msg(parser.OFPMeterMod(
                datapath, command=ofproto.OFPMC_ADD,
                flags=ofproto.OFPMF_KBPS | ofproto.OFPMF_BURST
                | ofproto.OFPMF_STATS,
                meter_id=host, bands=[band]))
            self.logger.info("Meter %d: h%d fixed at %d kbps (burst %d kbit)",
                             host, host, rate_kbps, BURST_KBITS)
