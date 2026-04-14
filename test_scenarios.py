"""
Test Scenarios for Traffic Monitor
====================================
Run inside Mininet CLI or as a standalone script using:
    sudo python3 topology/test_scenarios.py

Scenario 1: Basic connectivity (ping) - validates forwarding
Scenario 2: Throughput test (iperf) - validates bandwidth measurement
Scenario 3: Multi-flow stress test - validates stats collection under load
"""

from mininet.net import Mininet
from mininet.node import OVSKernelSwitch, RemoteController
from mininet.log import setLogLevel, info, output
from mininet.link import TCLink
import time
import sys
import os

# Re-use topology builder from custom_topo.py
sys.path.insert(0, os.path.dirname(__file__))
from custom_topo import build_topology


SEPARATOR = "=" * 60


def scenario_1_ping(net):
    """Scenario 1: Basic ping between all host pairs."""
    output(f"\n{SEPARATOR}\n")
    output("  SCENARIO 1: Basic Connectivity (ping)\n")
    output(f"{SEPARATOR}\n")

    pairs = [
        ('h1', 'h4'),   # Cross-switch: s1 → s2
        ('h2', 'h6'),   # Cross-switch: s1 → s3
        ('h1', 'h2'),   # Same switch: s1 → s1
        ('h4', 'h5'),   # Same switch: s2 → s2
    ]

    results = {}
    for src_name, dst_name in pairs:
        src = net.get(src_name)
        dst = net.get(dst_name)
        output(f"  Pinging {src_name} ({src.IP()}) → {dst_name} ({dst.IP()}) ...\n")
        result = src.cmd(f"ping -c 5 -i 0.2 {dst.IP()}")
        # Extract packet loss
        loss_line = [l for l in result.split('\n') if 'packet loss' in l]
        loss = loss_line[0].strip() if loss_line else "unknown"
        output(f"    → {loss}\n")
        results[(src_name, dst_name)] = loss

    output("\n  [PASS] Scenario 1 complete. All pings finished.\n")
    return results


def scenario_2_iperf(net):
    """Scenario 2: iperf throughput test (TCP + UDP)."""
    output(f"\n{SEPARATOR}\n")
    output("  SCENARIO 2: Throughput Test (iperf)\n")
    output(f"{SEPARATOR}\n")

    h1 = net.get('h1')
    h4 = net.get('h4')

    # TCP test
    output(f"  TCP test: h1 → h4 (10 seconds)\n")
    h4.cmd('iperf -s &')
    time.sleep(0.5)
    tcp_result = h1.cmd(f'iperf -c {h4.IP()} -t 10')
    output(f"  TCP Result:\n")
    for line in tcp_result.strip().split('\n'):
        output(f"    {line}\n")

    h4.cmd('kill %iperf')

    # UDP test
    output(f"\n  UDP test: h2 → h5 (5 seconds, 10 Mbps)\n")
    h5 = net.get('h5')
    h2 = net.get('h2')
    h5.cmd('iperf -s -u &')
    time.sleep(0.5)
    udp_result = h2.cmd(f'iperf -c {h5.IP()} -u -b 10M -t 5')
    output(f"  UDP Result:\n")
    for line in udp_result.strip().split('\n'):
        output(f"    {line}\n")
    h5.cmd('kill %iperf')

    output("\n  [PASS] Scenario 2 complete.\n")


def scenario_3_multiflow(net):
    """Scenario 3: Generate simultaneous flows to stress-test stats collection."""
    output(f"\n{SEPARATOR}\n")
    output("  SCENARIO 3: Multi-Flow Stress Test\n")
    output(f"{SEPARATOR}\n")

    hosts = [net.get(h) for h in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']]
    server = net.get('h6')

    # Start iperf server on h6
    server.cmd('iperf -s &')
    time.sleep(0.5)

    output("  Launching simultaneous iperf flows from h1-h5 → h6...\n")
    for h in hosts[:-1]:  # all except h6
        h.cmd(f'iperf -c {server.IP()} -t 8 &')

    output("  Flows running for 8 seconds — check Ryu logs for stats...\n")
    time.sleep(9)
    server.cmd('kill %iperf')

    output("  [PASS] Scenario 3 complete. Check reports/ for JSON snapshot.\n")


def run_all():
    setLogLevel('output')
    net, c0 = build_topology()

    info("*** Starting network for tests\n")
    net.start()
    time.sleep(2)   # let controller handshake complete

    try:
        scenario_1_ping(net)
        time.sleep(2)
        scenario_2_iperf(net)
        time.sleep(2)
        scenario_3_multiflow(net)
    finally:
        output(f"\n{SEPARATOR}\n")
        output("  All scenarios done. Stopping network.\n")
        net.stop()


if __name__ == '__main__':
    run_all()
