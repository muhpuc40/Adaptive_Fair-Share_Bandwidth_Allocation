#!/usr/bin/env python3
"""
Single-switch star topology for SDN thesis experiments.

    h1 (10.0.0.1)  ─┐
    h2 (10.0.0.2)  ─┤
    h3 (10.0.0.3)  ─┼── s1 (OVS, OpenFlow 1.3) ── server (10.0.0.100)
    h4 (10.0.0.4)  ─┤        │
    h5 (10.0.0.5)  ─┘        └── remote controller 127.0.0.1:6653

All links are TCLink, 100 Mbps, no added delay or loss. The server link is
the shared bottleneck. Rate limiting is left to the controller.

Usage:
    sudo python3 topo.py                 # start, pingall, open Mininet CLI
    sudo python3 topo.py --no-cli        # start, pingall, stop (for scripts)
    sudo python3 topo.py --no-cli --no-pingall

For automated experiments, import it instead:
    from topo import build_net
    net = build_net(); net.start(); ...; net.stop()
"""

import argparse
import sys

from mininet.cli import CLI
from mininet.link import TCLink
from mininet.log import info, setLogLevel
from mininet.net import Mininet
from mininet.node import OVSSwitch, RemoteController
from mininet.topo import Topo

LINK_BW_MBPS = 100
NUM_CLIENTS = 5
SERVER_IP = "10.0.0.100"


class ThesisTopo(Topo):
    """One OVS switch, five client hosts, one server."""

    def build(self, n_clients=NUM_CLIENTS, bw=LINK_BW_MBPS):
        s1 = self.addSwitch("s1", protocols="OpenFlow13")

        for i in range(1, n_clients + 1):
            h = self.addHost(f"h{i}", ip=f"10.0.0.{i}/24",
                             mac=f"00:00:00:00:00:{i:02x}")
            self.addLink(h, s1, bw=bw)

        server = self.addHost("server", ip=f"{SERVER_IP}/24",
                              mac="00:00:00:00:00:64")
        self.addLink(server, s1, bw=bw)


def build_net(controller_ip="127.0.0.1", controller_port=6653):
    """Return an unstarted Mininet object for this topology."""
    return Mininet(
        topo=ThesisTopo(),
        switch=OVSSwitch,
        controller=lambda name: RemoteController(
            name, ip=controller_ip, port=controller_port),
        link=TCLink,
        autoSetMacs=False,
        autoStaticArp=False,
    )


def parse_args():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--no-cli", action="store_true",
                   help="do not open the Mininet CLI; stop after setup/pingall")
    p.add_argument("--no-pingall", action="store_true",
                   help="skip the initial pingall")
    p.add_argument("--controller-ip", default="127.0.0.1")
    p.add_argument("--controller-port", type=int, default=6653)
    p.add_argument("--log", default="info",
                   help="Mininet log level (debug, info, output, warning...)")
    return p.parse_args()


def main():
    args = parse_args()
    setLogLevel(args.log)

    net = build_net(args.controller_ip, args.controller_port)
    loss = 0.0
    try:
        net.start()
        if not args.no_pingall:
            info("*** Waiting for switch to connect to controller\n")
            net.waitConnected(timeout=10)
            loss = net.pingAll()
        if not args.no_cli:
            CLI(net)
    finally:
        net.stop()

    # Non-zero exit if pingall lost packets, so scripts can detect failure.
    return 1 if loss > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
