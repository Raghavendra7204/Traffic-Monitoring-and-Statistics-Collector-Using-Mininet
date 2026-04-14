"""
SDN Traffic Monitoring and Statistics Collector
================================================
Ryu OpenFlow Controller for:
  - Learning switch (MAC-based forwarding)
  - Periodic flow statistics polling
  - Packet/byte count display
  - Simple traffic report generation

Author  : <Your Name>
Course  : SDN Mininet Simulation Project
"""

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import (
    CONFIG_DISPATCHER, MAIN_DISPATCHER, DEAD_DISPATCHER, set_ev_cls
)
from ryu.ofproto import ofproto_v1_3
from ryu.lib.packet import packet, ethernet, ether_types, ipv4, tcp, udp
from ryu.lib import hub

import time
import os
import json
import logging
import datetime

# ── Tuneable knobs ────────────────────────────────────────────────────────────
STATS_INTERVAL   = 10          # seconds between each poll
REPORT_DIR       = os.path.join(os.path.dirname(__file__), '..', 'reports')
IDLE_TIMEOUT     = 30          # flow idle timeout (seconds)
HARD_TIMEOUT     = 120         # flow hard timeout (seconds)
# ─────────────────────────────────────────────────────────────────────────────


class TrafficMonitor(app_manager.RyuApp):
    """Ryu application: learning switch + periodic stats collector."""

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super(TrafficMonitor, self).__init__(*args, **kwargs)

        # { dpid -> { mac -> port } }
        self.mac_to_port = {}

        # { dpid -> { (in_port, eth_dst) -> {'packets': int, 'bytes': int} } }
        self.flow_stats = {}

        # Track which datapaths (switches) are live
        self.datapaths = {}

        os.makedirs(REPORT_DIR, exist_ok=True)

        # Kick off the background polling green-thread
        self.monitor_thread = hub.spawn(self._monitor_loop)

        self.logger.info("TrafficMonitor controller started. "
                         "Polling every %d seconds.", STATS_INTERVAL)

    # ── Datapath lifecycle ────────────────────────────────────────────────────

    @set_ev_cls(ofp_event.EventOFPStateChange,
                [MAIN_DISPATCHER, DEAD_DISPATCHER])
    def _state_change_handler(self, ev):
        datapath = ev.datapath
        if ev.state == MAIN_DISPATCHER:
            if datapath.id not in self.datapaths:
                self.logger.info("Switch connected: dpid=%016x", datapath.id)
                self.datapaths[datapath.id] = datapath
        elif ev.state == DEAD_DISPATCHER:
            if datapath.id in self.datapaths:
                self.logger.info("Switch disconnected: dpid=%016x", datapath.id)
                del self.datapaths[datapath.id]

    # ── Switch feature handshake: install table-miss entry ───────────────────

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        datapath = ev.msg.datapath
        ofproto  = datapath.ofproto
        parser   = datapath.ofproto_parser

        # Table-miss: send unmatched packets to controller
        match  = parser.OFPMatch()
        actions = [parser.OFPActionOutput(ofproto.OFPP_CONTROLLER,
                                          ofproto.OFPCML_NO_BUFFER)]
        self._add_flow(datapath, priority=0, match=match, actions=actions,
                       idle_timeout=0, hard_timeout=0)
        self.logger.info("Table-miss flow installed on dpid=%016x", datapath.id)

    # ── Packet-in handler: learning switch logic ──────────────────────────────

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def packet_in_handler(self, ev):
        msg      = ev.msg
        datapath = msg.datapath
        ofproto  = datapath.ofproto
        parser   = datapath.ofproto_parser
        in_port  = msg.match['in_port']

        pkt     = packet.Packet(msg.data)
        eth_pkt = pkt.get_protocol(ethernet.ethernet)

        if eth_pkt is None:
            return

        # Ignore LLDP to avoid flooding noise
        if eth_pkt.ethertype == ether_types.ETH_TYPE_LLDP:
            return

        dst = eth_pkt.dst
        src = eth_pkt.src
        dpid = datapath.id

        # ── Learning: record src MAC → in_port
        self.mac_to_port.setdefault(dpid, {})
        if src not in self.mac_to_port[dpid]:
            self.logger.info("MAC learned: dpid=%016x  %s → port %s",
                             dpid, src, in_port)
        self.mac_to_port[dpid][src] = in_port

        # ── Forwarding decision
        if dst in self.mac_to_port[dpid]:
            out_port = self.mac_to_port[dpid][dst]
        else:
            out_port = ofproto.OFPP_FLOOD

        actions = [parser.OFPActionOutput(out_port)]

        # ── Install a proactive flow rule (not flood entries)
        if out_port != ofproto.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_dst=dst, eth_src=src)
            self._add_flow(datapath, priority=1, match=match, actions=actions,
                           idle_timeout=IDLE_TIMEOUT, hard_timeout=HARD_TIMEOUT)
            self.logger.debug("Flow installed: dpid=%016x %s → %s via port %d",
                              dpid, src, dst, out_port)

        # ── Send the current packet out
        data = None
        if msg.buffer_id == ofproto.OFP_NO_BUFFER:
            data = msg.data

        out = parser.OFPPacketOut(
            datapath=datapath,
            buffer_id=msg.buffer_id,
            in_port=in_port,
            actions=actions,
            data=data
        )
        datapath.send_msg(out)

    # ── Flow stats reply ──────────────────────────────────────────────────────

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def flow_stats_reply_handler(self, ev):
        dpid = ev.msg.datapath.id
        body = ev.msg.body

        self.flow_stats.setdefault(dpid, {})
        entries = []

        for stat in sorted(body, key=lambda s: (s.priority, s.match)):
            key = (stat.match.get('in_port', '*'),
                   stat.match.get('eth_dst', '*'))
            self.flow_stats[dpid][key] = {
                'packet_count': stat.packet_count,
                'byte_count':   stat.byte_count,
                'duration_sec': stat.duration_sec,
                'priority':     stat.priority,
                'match':        str(stat.match),
            }
            entries.append(stat)

        self._print_stats(dpid, entries)

    # ── Port stats reply ──────────────────────────────────────────────────────

    @set_ev_cls(ofp_event.EventOFPPortStatsReply, MAIN_DISPATCHER)
    def port_stats_reply_handler(self, ev):
        dpid = ev.msg.datapath.id
        body = ev.msg.body

        self.logger.info("\n  [Port Stats] dpid=%016x", dpid)
        self.logger.info("  %-8s %-12s %-12s %-12s %-12s",
                         "Port", "RX-pkts", "TX-pkts", "RX-bytes", "TX-bytes")
        self.logger.info("  " + "-" * 60)
        for stat in sorted(body, key=lambda s: s.port_no):
            self.logger.info("  %-8s %-12d %-12d %-12d %-12d",
                             stat.port_no,
                             stat.rx_packets, stat.tx_packets,
                             stat.rx_bytes,   stat.tx_bytes)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _add_flow(self, datapath, priority, match, actions,
                  idle_timeout=0, hard_timeout=0):
        """Send OFPFlowMod to install a flow entry."""
        ofproto = datapath.ofproto
        parser  = datapath.ofproto_parser

        inst = [parser.OFPInstructionActions(ofproto.OFPIT_APPLY_ACTIONS,
                                             actions)]
        mod  = parser.OFPFlowMod(
            datapath=datapath,
            priority=priority,
            idle_timeout=idle_timeout,
            hard_timeout=hard_timeout,
            match=match,
            instructions=inst
        )
        datapath.send_msg(mod)

    def _request_stats(self, datapath):
        """Send flow-stats and port-stats request to a switch."""
        parser = datapath.ofproto_parser
        ofproto = datapath.ofproto

        # Flow stats
        req = parser.OFPFlowStatsRequest(datapath)
        datapath.send_msg(req)

        # Port stats
        req = parser.OFPPortStatsRequest(datapath, 0, ofproto.OFPP_ANY)
        datapath.send_msg(req)

    def _monitor_loop(self):
        """Background green-thread: poll every STATS_INTERVAL seconds."""
        while True:
            for dp in list(self.datapaths.values()):
                self._request_stats(dp)
            self._generate_report()
            hub.sleep(STATS_INTERVAL)

    def _print_stats(self, dpid, entries):
        """Pretty-print flow stats to the Ryu log."""
        self.logger.info("\n  [Flow Stats] dpid=%016x  (%d flows)",
                         dpid, len(entries))
        self.logger.info("  %-6s %-50s %-12s %-14s %-10s",
                         "Prio", "Match", "Packets", "Bytes", "Duration(s)")
        self.logger.info("  " + "-" * 96)
        for stat in entries:
            self.logger.info("  %-6d %-50s %-12d %-14d %-10d",
                             stat.priority,
                             str(stat.match)[:50],
                             stat.packet_count,
                             stat.byte_count,
                             stat.duration_sec)

    def _generate_report(self):
        """Write a JSON snapshot of all collected stats to the reports dir."""
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        report = {
            "timestamp": timestamp,
            "switches":  {}
        }

        for dpid, flows in self.flow_stats.items():
            switch_entry = {
                "dpid":        format(dpid, '016x'),
                "mac_table":   self.mac_to_port.get(dpid, {}),
                "flow_count":  len(flows),
                "flows":       []
            }
            total_pkts  = 0
            total_bytes = 0
            for key, data in flows.items():
                total_pkts  += data['packet_count']
                total_bytes += data['byte_count']
                switch_entry["flows"].append({
                    "match":        str(key),
                    "packets":      data['packet_count'],
                    "bytes":        data['byte_count'],
                    "duration_sec": data['duration_sec'],
                })
            switch_entry["total_packets"] = total_pkts
            switch_entry["total_bytes"]   = total_bytes
            report["switches"][format(dpid, '016x')] = switch_entry

        report_path = os.path.join(REPORT_DIR,
                                   f"report_{timestamp}.json")
        with open(report_path, 'w') as f:
            json.dump(report, f, indent=2)

        self.logger.info("Report saved → %s", report_path)
