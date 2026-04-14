"""
Custom Mininet Topology for Traffic Monitoring Project
======================================================
Topology:

        h1 ──┐
        h2 ──┤── s1 ──── s2 ──┬── h4
        h3 ──┘         │      └── h5
                       └── s3 ──── h6

- 3 core hosts connected to s1
- s2 and s3 as distribution switches
- h4, h5 on s2 ; h6 on s3
- Ryu controller on 127.0.0.1:6633

Run:
    sudo python3 topology/custom_topo.py
"""

from mininet.net import Mininet
from mininet.node import OVSKernelSwitch, RemoteController
from mininet.cli import CLI
from mininet.log import setLogLevel, info
from mininet.link import TCLink


def build_topology():
    """Build and return the configured Mininet network."""

    net = Mininet(
        switch=OVSKernelSwitch,
        controller=RemoteController,
        link=TCLink,
        autoSetMacs=True
    )

    info("*** Adding Ryu Remote Controller\n")
    c0 = net.addController(
        'c0',
        controller=RemoteController,
        ip='127.0.0.1',
        port=6633
    )

    info("*** Adding switches\n")
    s1 = net.addSwitch('s1', protocols='OpenFlow13')
    s2 = net.addSwitch('s2', protocols='OpenFlow13')
    s3 = net.addSwitch('s3', protocols='OpenFlow13')

    info("*** Adding hosts\n")
    # Hosts on s1 (access layer)
    h1 = net.addHost('h1', ip='10.0.0.1/24')
    h2 = net.addHost('h2', ip='10.0.0.2/24')
    h3 = net.addHost('h3', ip='10.0.0.3/24')

    # Hosts on s2
    h4 = net.addHost('h4', ip='10.0.0.4/24')
    h5 = net.addHost('h5', ip='10.0.0.5/24')

    # Hosts on s3
    h6 = net.addHost('h6', ip='10.0.0.6/24')

    info("*** Adding links\n")
    # Host–switch links (100 Mbps)
    net.addLink(h1, s1, bw=100)
    net.addLink(h2, s1, bw=100)
    net.addLink(h3, s1, bw=100)

    net.addLink(h4, s2, bw=100)
    net.addLink(h5, s2, bw=100)

    net.addLink(h6, s3, bw=100)

    # Switch–switch links (1 Gbps backbone)
    net.addLink(s1, s2, bw=1000)
    net.addLink(s1, s3, bw=1000)

    return net, c0


def run():
    setLogLevel('info')
    net, c0 = build_topology()

    info("*** Starting network\n")
    net.start()

    info("\n*** Network is up. Hosts and IPs:\n")
    for h in net.hosts:
        info(f"    {h.name}  IP={h.IP()}\n")

    info("\n*** You can now run test scenarios from the CLI.\n")
    info("    Example scenario 1 - Basic ping:\n")
    info("      mininet> h1 ping -c 4 h4\n")
    info("    Example scenario 2 - Throughput test:\n")
    info("      mininet> iperf h1 h5\n")
    info("    Example scenario 3 - All-pairs ping:\n")
    info("      mininet> pingall\n\n")

    CLI(net)

    info("*** Stopping network\n")
    net.stop()


if __name__ == '__main__':
    run()
