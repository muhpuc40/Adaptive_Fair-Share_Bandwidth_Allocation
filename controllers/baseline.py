"""
Scenario A - Baseline: plain L2 learning switch, no rate limiting.

Run with:
    ryu-manager --ofp-tcp-listen-port 6653 controllers/baseline.py

How it works
------------
1. When the switch connects, the controller installs a "table-miss" flow:
   any packet that matches nothing else is sent to the controller.
2. For every packet the controller receives (PacketIn) it
     a) learns  "source MAC  ->  ingress port"  for that switch, and
     b) looks up the destination MAC. If known, it installs a flow so the
        switch forwards later packets of that pair by itself; if unknown,
        it floods the packet out of all ports.
3. ARP is handled like any other frame: broadcasts are flooded, replies are
   unicast once the MACs are learned. No special ARP logic is needed.

The class is written so that Scenario B (static_fair.py) can subclass it and
only add the rate-limiting part, which keeps the forwarding logic identical
between the two scenarios. The only thing the experiment changes is the
rate limiting.
"""

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import CONFIG_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from ryu.lib.packet import ether_types, ethernet, packet
from ryu.ofproto import ofproto_v1_3


class BaselineSwitch(app_manager.RyuApp):
    # Speak OpenFlow 1.3 only (matches protocols="OpenFlow13" in topo.py).
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    # Flow table that holds the MAC-learning (forwarding) rules.
    # Baseline uses table 0. Scenario B moves forwarding to table 1 so that
    # table 0 is free for the rate-limiting (metering) rules.
    FORWARD_TABLE = 0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # mac_to_port[datapath_id][mac_address] = switch port number
        self.mac_to_port = {}

    # ------------------------------------------------------------------ #
    # Switch connection
    # ------------------------------------------------------------------ #
    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        """Called once when a switch connects and completes the handshake."""
        datapath = ev.msg.datapath
        self.logger.info("Switch connected: dpid=%016x", datapath.id)
        self.setup_switch(datapath)

    def setup_switch(self, datapath):
        """Initial configuration pushed to a new switch.

        Baseline: only the table-miss rule. Subclasses override this hook to
        add extra rules (e.g. meters) and then call super().setup_switch().
        """
        self.install_table_miss(datapath)

    def install_table_miss(self, datapath):
        """Lowest-priority rule in the forwarding table: send to controller."""
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        match = parser.OFPMatch()  # empty match = matches every packet
        # OFPCML_NO_BUFFER: send the whole packet to the controller instead
        # of buffering it in the switch.
        actions = [parser.OFPActionOutput(ofproto.OFPP_CONTROLLER,
                                          ofproto.OFPCML_NO_BUFFER)]
        self.add_flow(datapath, priority=0, match=match, actions=actions,
                      table_id=self.FORWARD_TABLE)

    # ------------------------------------------------------------------ #
    # Helper: install a flow entry
    # ------------------------------------------------------------------ #
    def add_flow(self, datapath, priority, match, actions=None,
                 table_id=0, extra_instructions=None, buffer_id=None):
        """Send an OFPFlowMod that adds one flow entry.

        actions            -> wrapped in an APPLY_ACTIONS instruction
        extra_instructions -> any other instructions (meter, goto-table...)
        """
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        inst = list(extra_instructions or [])
        if actions:
            inst.append(parser.OFPInstructionActions(
                ofproto.OFPIT_APPLY_ACTIONS, actions))

        kwargs = dict(datapath=datapath, table_id=table_id,
                      priority=priority, match=match, instructions=inst)
        if buffer_id is not None and buffer_id != ofproto.OFP_NO_BUFFER:
            kwargs["buffer_id"] = buffer_id
        datapath.send_msg(parser.OFPFlowMod(**kwargs))

    # ------------------------------------------------------------------ #
    # Learning switch logic
    # ------------------------------------------------------------------ #
    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def packet_in_handler(self, ev):
        msg = ev.msg
        datapath = msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        in_port = msg.match["in_port"]

        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocols(ethernet.ethernet)[0]

        # Ignore LLDP (topology discovery frames, not user traffic).
        if eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return

        dpid = datapath.id
        src, dst = eth.src, eth.dst
        self.mac_to_port.setdefault(dpid, {})

        # (a) Learn where the source lives.
        self.mac_to_port[dpid][src] = in_port

        # (b) Decide where to send it.
        if dst in self.mac_to_port[dpid]:
            out_port = self.mac_to_port[dpid][dst]
        else:
            out_port = ofproto.OFPP_FLOOD  # unknown/broadcast (e.g. ARP request)

        actions = [parser.OFPActionOutput(out_port)]

        # If the destination is known, install a flow so the switch handles
        # the following packets itself (no more PacketIns for this pair).
        if out_port != ofproto.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_src=src, eth_dst=dst)
            self.add_flow(datapath, priority=1, match=match, actions=actions,
                          table_id=self.FORWARD_TABLE, buffer_id=msg.buffer_id)
            # If the switch buffered the packet, the FlowMod above already
            # forwarded it. Nothing more to do.
            if msg.buffer_id != ofproto.OFP_NO_BUFFER:
                return

        # Send this particular packet out (PacketOut).
        data = msg.data if msg.buffer_id == ofproto.OFP_NO_BUFFER else None
        out = parser.OFPPacketOut(datapath=datapath, buffer_id=msg.buffer_id,
                                  in_port=in_port, actions=actions, data=data)
        datapath.send_msg(out)
