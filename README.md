# SDN Traffic Monitoring and Statistics Collector

> **SDN Mininet Simulation Project — Orange Problem**  
> Controller: Ryu (OpenFlow 1.3) | Emulator: Mininet

---

## Problem Statement

Build an SDN controller module that **collects and displays traffic statistics** from OpenFlow switches in real time. The controller acts as a learning switch while simultaneously polling all connected switches for:

- Per-flow **packet and byte counts**
- **Port-level** RX/TX statistics
- Periodic **JSON reports** written to disk
- A human-readable **report viewer** utility

---

## Repository Structure

```
sdn-traffic-monitor/
├── controller/
│   └── traffic_monitor.py     # Ryu controller (main application)
├── topology/
│   ├── custom_topo.py         # Mininet topology (3 switches, 6 hosts)
│   └── test_scenarios.py      # Automated test scenarios
├── reports/
│   └── view_report.py         # Human-readable report viewer
└── README.md
```

---

## Network Topology

```
        h1 (10.0.0.1) ──┐
        h2 (10.0.0.2) ──┤── s1 ──── s2 ──┬── h4 (10.0.0.4)
        h3 (10.0.0.3) ──┘    │      └── h5 (10.0.0.5)
                             └── s3 ──── h6 (10.0.0.6)
```

| Layer | Devices | Link Speed |
|-------|---------|-----------|
| Access | h1-h3 ↔ s1, h4-h5 ↔ s2, h6 ↔ s3 | 100 Mbps |
| Backbone | s1 ↔ s2, s1 ↔ s3 | 1 Gbps |

**Justification:** A two-tier (access + distribution) topology creates realistic cross-switch traffic flows that exercise the controller's statistics collection across multiple datapaths simultaneously.

---

## Prerequisites

```bash
# Ubuntu 20.04 / 22.04 recommended
sudo apt-get update
sudo apt-get install -y mininet python3-pip wireshark iperf

# Install Ryu
pip3 install ryu
```

---

## Setup & Execution

### Step 1 — Start the Ryu Controller

Open **Terminal 1**:

```bash
cd sdn-traffic-monitor/
ryu-manager controller/traffic_monitor.py --verbose
```

You should see:
```
TrafficMonitor controller started. Polling every 10 seconds.
```

### Step 2 — Launch the Mininet Topology

Open **Terminal 2**:

```bash
sudo python3 topology/custom_topo.py
```

The Mininet CLI will appear once all switches connect to the controller.

### Step 3 — Run Test Scenarios

**Scenario 1 — Basic connectivity (inside Mininet CLI):**
```
mininet> pingall
mininet> h1 ping -c 5 h4
```

**Scenario 2 — Throughput measurement:**
```
mininet> h6 iperf -s &
mininet> h1 iperf -c 10.0.0.6 -t 10
```

**Scenario 3 — Multi-flow stress test (automated):**

Open **Terminal 3** while network is running:
```bash
# OR run all scenarios automatically without CLI:
sudo python3 topology/test_scenarios.py
```

### Step 4 — View Reports

```bash
# View the latest auto-generated report
python3 reports/view_report.py

# View a specific report
python3 reports/view_report.py report_20240101_120000.json
```

---

## Expected Output

### Controller Terminal (Ryu logs)
```
Switch connected: dpid=0000000000000001
Table-miss flow installed on dpid=0000000000000001
MAC learned: dpid=... 00:00:00:00:00:01 → port 1
Flow installed: dpid=... 00:00:00:00:00:01 → 00:00:00:00:00:04 via port 4

  [Flow Stats] dpid=0000000000000001  (5 flows)
  Prio   Match                                              Packets      Bytes          Duration(s)
  ------------------------------------------------------------------------------------------------
  1      OFPMatch(...)                                      142          18634          45
  0      OFPMatch()                                         12           720            60

  [Port Stats] dpid=0000000000000001
  Port     RX-pkts      TX-pkts      RX-bytes     TX-bytes
  ----------------------------------------------------------------
  1        85           93           11220        12276
  ...

Report saved → reports/report_20240101_120010.json
```

### Report Viewer Output
```
======================================================================
  SDN TRAFFIC MONITORING REPORT  —  20240101_120010
======================================================================

  Switch DPID : 0000000000000001
  Flow count  : 5
  Total pkts  : 154
  Total bytes : 19,354 (18.90 KB)

  MAC Address Table:
    00:00:00:00:00:01  →  port 1
    00:00:00:00:00:04  →  port 4

  Flow Entries:
  Match                                    Packets          Bytes   Duration
  -------------------------------------------------------------------------------
  ('1', '00:00:00:00:00:04')                   142         18,634         45s
  ('*', '*')                                    12            720         60s
```

---

## SDN Concepts Demonstrated

| Concept | Implementation |
|---------|---------------|
| **Packet-in** | Controller handles unknown MACs, installs flow rules |
| **Match + Action** | Match: `in_port + eth_src + eth_dst` → Action: `output(port)` |
| **Flow priority** | Table-miss at priority 0; learned flows at priority 1 |
| **Idle/Hard timeout** | 30s idle / 120s hard — prevents stale flow buildup |
| **Stats polling** | `OFPFlowStatsRequest` + `OFPPortStatsRequest` every 10s |
| **OpenFlow 1.3** | OVS switches configured with `protocols=OpenFlow13` |

---

## Performance Metrics

| Metric | Tool | How to Measure |
|--------|------|----------------|
| Latency | `ping` | `h1 ping -c 10 h6` |
| Throughput | `iperf` | `iperf h1 h5` (TCP), `iperf -u` (UDP) |
| Flow count | Ryu logs | Printed every 10 s |
| Packet/byte count | JSON reports | `python3 reports/view_report.py` |
| Flow table | `ovs-ofctl` | `sudo ovs-ofctl dump-flows s1` |

---

## Validation

```bash
# Dump flow table on switch s1
sudo ovs-ofctl -O OpenFlow13 dump-flows s1

# Dump port stats
sudo ovs-ofctl -O OpenFlow13 dump-ports s1

# Watch Wireshark on the loopback for OpenFlow messages
sudo wireshark &    # Filter: openflow_v4
```

---

## References

1. Ryu SDN Framework — https://ryu.readthedocs.io/
2. OpenFlow 1.3 Specification — https://opennetworking.org/wp-content/uploads/2014/10/openflow-spec-v1.3.0.pdf
3. Mininet Documentation — http://mininet.org/
4. OVS OpenFlow Tutorial — https://github.com/mininet/openflow-tutorial
5. "Software Defined Networks: A Comprehensive Approach" — Goransson & Black, 2014
