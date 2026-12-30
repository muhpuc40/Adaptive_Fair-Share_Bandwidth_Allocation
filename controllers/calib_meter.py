"""
Calibration app (Phase 3a-fix): same learning switch as baseline.py, plus at
most ONE rate limiter, on h1 -> server only. Used by calibrate.py; it is not
one of the thesis scenarios.

Configured through environment variables, which calibrate.py sets when it
starts ryu-manager:

    CALIB_MODE         none  : no limiter (measures the topology's capacity C)
                       meter : OpenFlow meter 1 (DROP band) on h1 -> server
                       queue : set_queue(CALIB_QUEUE_ID) on h1 -> server; the
                               HTB queue itself is created by calibrate.py
                               with ovs-vsctl on the server-facing port
    CALIB_RATE_KBPS    meter rate in kbit/s            (meter mode)
    CALIB_BURST_KBITS  meter burst size in kbit        (meter mode)
    CALIB_QUEUE_ID     OVS queue number, default 1     (queue mode)

The pipeline is the one static_fair.py uses (table 0 policy, table 1
forwarding), so a meter measured here behaves as it would there.
"""

import os

from baseline import BaselineSwitch  # Ryu adds this folder to sys.path

SERVER_IP = "10.0.0.100"
H1_PORT = 1

POLICY_TABLE = 0
FORWARD_TABLE = 1
METER_ID = 1


class CalibSwitch(BaselineSwitch):
    FORWARD_TABLE = FORWARD_TABLE

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.mode = os.environ.get("CALIB_MODE", "none")
        self.rate_kbps = int(os.environ.get("CALIB_RATE_KBPS", "0"))
        self.burst_kbits = int(os.environ.get("CALIB_BURST_KBITS", "0"))
        self.queue_id = int(os.environ.get("CALIB_QUEUE_ID", "1"))
        if self.mode not in ("none", "meter", "queue"):
            raise ValueError(f"CALIB_MODE must be none/meter/queue, "
                             f"not {self.mode!r}")
        self.logger.info("CALIB mode=%s rate=%d kbps burst=%d kbit queue=%d",
                         self.mode, self.rate_kbps, self.burst_kbits,
                         self.queue_id)

    def setup_switch(self, datapath):
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        goto_fwd = parser.OFPInstructionGotoTable(FORWARD_TABLE)

        # Remove meters left by an earlier run.
        datapath.send_msg(parser.OFPMeterMod(
            datapath, command=ofproto.OFPMC_DELETE, meter_id=ofproto.OFPM_ALL))

        h1_to_server = parser.OFPMatch(in_port=H1_PORT, eth_type=0x0800,
                                       ipv4_dst=SERVER_IP)
        if self.mode == "meter":
            band = parser.OFPMeterBandDrop(rate=self.rate_kbps,
                                           burst_size=self.burst_kbits)
            datapath.send_msg(parser.OFPMeterMod(
                datapath, command=ofproto.OFPMC_ADD,
                flags=ofproto.OFPMF_KBPS | ofproto.OFPMF_BURST
                | ofproto.OFPMF_STATS,
                meter_id=METER_ID, bands=[band]))
            self.add_flow(datapath, priority=10, match=h1_to_server,
                          table_id=POLICY_TABLE,
                          extra_instructions=[
                              parser.OFPInstructionMeter(METER_ID), goto_fwd])
        elif self.mode == "queue":
            set_q = parser.OFPInstructionActions(
                ofproto.OFPIT_APPLY_ACTIONS,
                [parser.OFPActionSetQueue(self.queue_id)])
            self.add_flow(datapath, priority=10, match=h1_to_server,
                          table_id=POLICY_TABLE,
                          extra_instructions=[set_q, goto_fwd])

        # Everything else: straight to forwarding, unlimited.
        self.add_flow(datapath, priority=0, match=parser.OFPMatch(),
                      table_id=POLICY_TABLE, extra_instructions=[goto_fwd])
        super().setup_switch(datapath)  # table-miss in table 1
