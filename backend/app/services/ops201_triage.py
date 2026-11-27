"""
OPS-201 Autonomous Incident Triage Service for NETOPS.

Bridges NETOPS to the OPS-201 IncidentTriager and NET-101 Stdio MCP Sensor:
  - Spawns NET-101 over stdio pipes via McpStdioClient (zero open ports)
  - Runs the deterministic elimination tree (get_system_metrics -> ping_target -> get_arp_table)
  - Persists strictly schema-validated PostMortemReport JSON into SQLite
  - Broadcasts real-time NETOPS Event entries on every triage completion
  - Supports deterministic 7-failure-mode outage drills for live testing/demos
"""

from __future__ import annotations

import json
import re
import socket
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models.device import Device
from ..models.incident_triage import IncidentTriageReport
from .event_service import create_event


def _load_ops201_modules():
    lab_dir = Path(settings.ops201_lab_dir).resolve()
    if not lab_dir.exists():
        raise RuntimeError(f"OPS-201 lab directory not found: {lab_dir}")
    lab_str = str(lab_dir)
    if lab_str not in sys.path:
        sys.path.insert(0, lab_str)

    import mcp_client  # type: ignore[import-not-found]
    import models as ops_models  # type: ignore[import-not-found]
    import triager as ops_triager  # type: ignore[import-not-found]

    return ops_models, mcp_client, ops_triager


class _SimulatedToolCaller:
    """Deterministic tool caller for the 7 OPS-201 failure-mode outage drills."""

    def __init__(self, responses: dict[str, Any], outcome_cls: Any) -> None:
        self._responses = responses
        self._outcome_cls = outcome_cls

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        raise_on_tool_error: bool = False,
    ) -> Any:
        args = {} if arguments is None else dict(arguments)
        data = self._responses[name]
        return self._outcome_cls(
            tool_name=name,
            arguments=args,
            data=data,
            is_error=False,
            raw_result={"content": [{"type": "text", "text": json.dumps(data)}], "isError": False},
        )


def _healthy_metrics(**overrides: Any) -> dict[str, Any]:
    metrics = {
        "hostname": "wadeace",
        "uptime_seconds": 43200.0,
        "cpu_usage_percent": 16.2,
        "load_avg_1m": 0.42,
        "load_avg_5m": 0.31,
        "load_avg_15m": 0.25,
        "mem_total_mb": 16384.0,
        "mem_available_mb": 10600.0,
        "mem_used_percent": 35.3,
        "disk_total_gb": 256.0,
        "disk_used_gb": 108.0,
        "disk_free_gb": 148.0,
        "disk_used_percent": 42.2,
        "mount_point": "/",
    }
    metrics.update(overrides)
    return metrics


def _healthy_arp() -> list[dict[str, Any]]:
    return [
        {
            "ip": "192.168.8.1",
            "mac": "c2:3d:10:af:d1:81",
            "device": "wlp1s0",
            "flags": "0x2",
            "hostname": "homerouter.cpe",
        }
    ]


def get_triage_status() -> dict[str, Any]:
    """Check OPS-201 & NET-101 stdio MCP sensor health and list available tools."""
    ops_models, mcp_client, ops_triager = _load_ops201_modules()
    server_path = Path(settings.net101_server_path).resolve()
    thresholds = ops_triager.TriageThresholds()

    status: dict[str, Any] = {
        "available": False,
        "ops201_lab_dir": str(Path(settings.ops201_lab_dir).resolve()),
        "net101_server_path": str(server_path),
        "server_info": {},
        "protocol_version": None,
        "tools": [],
        "root_cause_categories": [cat.value for cat in ops_models.RootCauseCategory],
        "thresholds": {
            "mem_exhaustion_percent": thresholds.mem_exhaustion_percent,
            "disk_exhaustion_percent": thresholds.disk_exhaustion_percent,
            "cpu_saturation_percent": thresholds.cpu_saturation_percent,
            "high_latency_ms": thresholds.high_latency_ms,
        },
        "error": None,
    }

    if not server_path.exists():
        status["error"] = f"NET-101 MCP server not found at {server_path}"
        return status

    try:
        with mcp_client.McpStdioClient(
            server_script=server_path,
            timeout_seconds=settings.ops201_mcp_timeout_seconds,
        ) as client:
            tools = client.list_tools()
            status["available"] = True
            status["server_info"] = client.server_info
            status["protocol_version"] = client.protocol_version
            status["tools"] = [
                {"name": t.get("name"), "description": t.get("description", "")}
                for t in tools
            ]
    except Exception as exc:
        status["error"] = str(exc)

    return status


def _persist_report(
    db: Session,
    *,
    report: Any,
    title: str,
    severity: str,
    mode: str,
    device_id: int | None = None,
) -> dict[str, Any]:
    raw_json = report.to_json()
    record = IncidentTriageReport(
        incident_id=report.incident_id,
        device_id=device_id,
        title=title,
        severity=severity,
        target_ip=report.target_ip,
        mode=mode,
        root_cause_category=report.root_cause_category.value,
        root_cause_summary=report.root_cause_summary,
        impact=report.impact,
        confidence=report.confidence,
        report_json=raw_json,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    create_event(
        db=db,
        event_type="ops201_triage_completed",
        message=(
            f"[OPS-201 {mode.upper()}] {report.incident_id} ({report.target_ip or 'local host'}) -> "
            f"{report.root_cause_category.value} ({int(report.confidence * 100)}% confidence)"
        ),
        device_id=device_id,
    )

    return _serialize_record(record)


def _serialize_record(record: IncidentTriageReport) -> dict[str, Any]:
    parsed_report = json.loads(record.report_json)
    return {
        "id": record.id,
        "incident_id": record.incident_id,
        "device_id": record.device_id,
        "title": record.title,
        "severity": record.severity,
        "target_ip": record.target_ip,
        "mode": record.mode,
        "created_at": record.created_at.isoformat(),
        "report": parsed_report,
    }


def list_triage_reports(db: Session, limit: int = 25) -> list[dict[str, Any]]:
    records = db.scalars(
        select(IncidentTriageReport)
        .order_by(IncidentTriageReport.created_at.desc(), IncidentTriageReport.id.desc())
        .limit(limit)
    ).all()
    return [_serialize_record(record) for record in records]


def run_live_triage(
    db: Session,
    *,
    title: str,
    description: str,
    target_ip: str | None = None,
    severity: str = "HIGH",
    device_id: int | None = None,
) -> dict[str, Any]:
    """Spawn NET-101 over stdio, run OPS-201 IncidentTriager, and persist the Post-Mortem."""
    ops_models, mcp_client, ops_triager = _load_ops201_modules()
    server_path = Path(settings.net101_server_path).resolve()

    incident_id = f"NETOPS-{uuid.uuid4().hex[:8].upper()}"
    cleaned_ip = target_ip.strip() if isinstance(target_ip, str) and target_ip.strip() else None

    alert = ops_models.IncidentAlert(
        alert_id=incident_id,
        title=title,
        description=description,
        target_ip=cleaned_ip,
        severity=severity,
    )

    with mcp_client.McpStdioClient(
        server_script=server_path,
        timeout_seconds=settings.ops201_mcp_timeout_seconds,
    ) as client:
        report = ops_triager.IncidentTriager(client).triage(alert)

    ops_models.validate_post_mortem_json(report.to_json())
    return _persist_report(
        db,
        report=report,
        title=alert.title,
        severity=alert.severity.value,
        mode="live",
        device_id=device_id,
    )


def run_device_triage(db: Session, device: Device, *, title: str | None = None) -> dict[str, Any]:
    """Run live OPS-201 triage targeted at a discovered NETOPS Device."""
    device_label = device.hostname or device.ip_address or device.mac_address
    return run_live_triage(
        db,
        title=title or f"Autonomous triage for {device_label}",
        description=(
            f"Triggered from NETOPS for device #{device.id} "
            f"(IP={device.ip_address}, MAC={device.mac_address}, Type={device.device_type})."
        ),
        target_ip=device.ip_address,
        severity="HIGH",
        device_id=device.id,
    )


def run_simulated_triage(
    db: Session,
    *,
    scenario: str,
    target_ip: str = "192.168.8.50",
) -> dict[str, Any]:
    """Execute a deterministic simulated outage drill for any of the 7 OPS-201 categories."""
    ops_models, mcp_client, ops_triager = _load_ops201_modules()

    try:
        category = ops_models.RootCauseCategory(scenario.strip().upper())
    except ValueError as exc:
        valid = [c.value for c in ops_models.RootCauseCategory]
        raise ValueError(f"Unknown scenario {scenario!r}. Valid scenarios: {valid}") from exc

    normalized_ip = ops_models.validate_ip_address(target_ip)
    incident_id = f"DRILL-{uuid.uuid4().hex[:8].upper()}"

    scenario_configs: dict[Any, tuple[str, str, str, dict[str, Any]]] = {
        ops_models.RootCauseCategory.HOST_MEMORY_EXHAUSTION: (
            "Simulated Memory Exhaustion (96.2% RAM)",
            "Simulated memory leak approaching Linux OOM killer threshold.",
            "CRITICAL",
            {"get_system_metrics": _healthy_metrics(mem_used_percent=96.2)},
        ),
        ops_models.RootCauseCategory.HOST_DISK_EXHAUSTION: (
            "Simulated Disk Exhaustion (95.1% Disk)",
            "Simulated runaway log writer filling root filesystem.",
            "CRITICAL",
            {"get_system_metrics": _healthy_metrics(disk_used_percent=95.1)},
        ),
        ops_models.RootCauseCategory.HOST_CPU_SATURATION: (
            "Simulated CPU Saturation (97.8% CPU)",
            "Simulated compute storm saturating local host cores.",
            "HIGH",
            {"get_system_metrics": _healthy_metrics(cpu_usage_percent=97.8)},
        ),
        ops_models.RootCauseCategory.LAYER2_ARP_UNRESOLVED: (
            f"Simulated L2 ARP Failure on {normalized_ip}",
            "Target unreachable with incomplete 00:00:00:00:00:00 MAC entry.",
            "CRITICAL",
            {
                "get_system_metrics": _healthy_metrics(),
                "ping_target": {
                    "target_ip": normalized_ip,
                    "reachable": False,
                    "packet_loss_percent": 100.0,
                    "rtt_ms": None,
                },
                "get_arp_table": _healthy_arp()
                + [
                    {
                        "ip": normalized_ip,
                        "mac": "00:00:00:00:00:00",
                        "device": "wlp1s0",
                        "flags": "0x0",
                    }
                ],
            },
        ),
        ops_models.RootCauseCategory.LAYER3_HOST_UNREACHABLE: (
            f"Simulated L3 Host Unreachable on {normalized_ip}",
            "100% ICMP loss while local host and gateway ARP remain healthy.",
            "HIGH",
            {
                "get_system_metrics": _healthy_metrics(),
                "ping_target": {
                    "target_ip": normalized_ip,
                    "reachable": False,
                    "packet_loss_percent": 100.0,
                    "rtt_ms": None,
                },
                "get_arp_table": _healthy_arp(),
            },
        ),
        ops_models.RootCauseCategory.NETWORK_LATENCY_DEGRADATION: (
            f"Simulated Latency Degradation on {normalized_ip}",
            "Target reachable with 238ms RTT and 25% packet loss.",
            "MEDIUM",
            {
                "get_system_metrics": _healthy_metrics(),
                "ping_target": {
                    "target_ip": normalized_ip,
                    "reachable": True,
                    "packet_loss_percent": 25.0,
                    "rtt_ms": 238.4,
                },
            },
        ),
        ops_models.RootCauseCategory.APPLICATION_LAYER_FAULT: (
            f"Simulated Application Fault on {normalized_ip}",
            "Host and L2/L3 network cleared (2.3ms RTT, 0% loss); target service failing.",
            "HIGH",
            {
                "get_system_metrics": _healthy_metrics(),
                "ping_target": {
                    "target_ip": normalized_ip,
                    "reachable": True,
                    "packet_loss_percent": 0.0,
                    "rtt_ms": 2.3,
                },
                "get_arp_table": _healthy_arp(),
            },
        ),
    }

    title, description, severity, responses = scenario_configs[category]
    alert = ops_models.IncidentAlert(
        alert_id=incident_id,
        title=title,
        description=description,
        target_ip=normalized_ip,
        severity=severity,
    )
    caller = _SimulatedToolCaller(responses, mcp_client.ToolCallOutcome)
    report = ops_triager.IncidentTriager(caller).triage(alert)
    ops_models.validate_post_mortem_json(report.to_json())

    return _persist_report(
        db,
        report=report,
        title=title,
        severity=severity,
        mode="simulated",
        device_id=None,
    )


# ---------------------------------------------------------------------------
# Live Connected LAN Device Health Check (Parallel ICMP + ARP + OUI + Ports)
# ---------------------------------------------------------------------------

_LAN_SERVICE_PORTS: list[tuple[int, str]] = [
    (22, "SSH"),
    (53, "DNS"),
    (80, "HTTP"),
    (443, "HTTPS"),
    (445, "SMB"),
    (3389, "RDP"),
    (5432, "Postgres"),
    (8000, "API/8000"),
    (8080, "HTTP/8080"),
]

_LOSS_RE = re.compile(r"(\d+(?:\.\d+)?)%\s+packet loss")
_RTT_RE = re.compile(r"(?:rtt|round-trip)[^=]+=\s*[\d.]+/([\d.]+)/")
_TTL_RE = re.compile(r"ttl=(\d+)", re.IGNORECASE)


def _infer_os_from_ttl(ttl: int | None, hostname: str | None, vendor: str | None) -> str:
    host_l = (hostname or "").lower()
    vendor_l = (vendor or "").lower()
    if any(k in host_l for k in ("s23", "s24", "galaxy", "pixel", "oppo", "realme", "redmi", "android")):
        return "Android"
    if any(k in host_l for k in ("iphone", "ipad", "macbook")) or "apple" in vendor_l:
        return "Apple iOS/macOS"
    if "router" in host_l or "gateway" in host_l or "cpe" in host_l or "sophos" in vendor_l:
        return "Router / Gateway"
    if "desktop-" in host_l or "win-" in host_l:
        return "Windows"
    if ttl is None:
        return "Unknown"
    if ttl <= 64:
        return "Linux / Android / macOS"
    if ttl <= 128:
        return "Windows"
    return "Network Appliance"


def _quick_ping_with_ttl(ip: str) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            ["ping", "-c", "2", "-W", "1", "-n", ip],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
        output = (proc.stdout or "") + "\n" + (proc.stderr or "")
        loss_match = _LOSS_RE.search(output)
        loss = float(loss_match.group(1)) if loss_match else (0.0 if proc.returncode == 0 else 100.0)
        rtt_match = _RTT_RE.search(output)
        rtt_ms = round(float(rtt_match.group(1)), 2) if rtt_match else None
        ttl_match = _TTL_RE.search(output)
        ttl = int(ttl_match.group(1)) if ttl_match else None
        reachable = proc.returncode == 0 and loss < 100.0
        return {
            "reachable": reachable,
            "rtt_ms": rtt_ms,
            "packet_loss_percent": loss,
            "ttl": ttl,
            "error": None if reachable else (proc.stderr.strip() or "Unreachable"),
        }
    except Exception as exc:
        return {
            "reachable": False,
            "rtt_ms": None,
            "packet_loss_percent": 100.0,
            "ttl": None,
            "error": str(exc),
        }


def _quick_port_probe(ip: str) -> list[dict[str, Any]]:
    open_ports: list[dict[str, Any]] = []
    for port, label in _LAN_SERVICE_PORTS:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(0.25)
        try:
            if sock.connect_ex((ip, port)) == 0:
                open_ports.append({"port": port, "service": label})
        except OSError:
            pass
        finally:
            sock.close()
    return open_ports


def _read_local_arp_map() -> dict[str, dict[str, str]]:
    arp_map: dict[str, dict[str, str]] = {}
    arp_path = Path("/proc/net/arp")
    if not arp_path.exists():
        return arp_map
    try:
        lines = arp_path.read_text(encoding="utf-8").splitlines()[1:]
        for line in lines:
            parts = line.split()
            if len(parts) >= 6:
                ip, _hw, flags, mac, _mask, dev = parts[:6]
                arp_map[ip] = {"mac": mac.lower(), "flags": flags, "device": dev}
    except OSError:
        pass
    return arp_map


def _is_locally_administered_mac(mac: str) -> bool:
    parts = mac.strip().lower().split(":")
    if len(parts) != 6:
        return False
    try:
        return bool(int(parts[0], 16) & 0x02)
    except ValueError:
        return False


def get_live_lan_health(db: Session) -> dict[str, Any]:
    """
    Health-check ONLY currently connected (`status == 'online'`) LAN devices
    in parallel: ICMP latency/loss/TTL, Layer 2 ARP + IEEE OUI vendor via
    NET-101 Stdio MCP, LAA privacy flag, OS fingerprint, and key open TCP services.
    """
    ops_models, mcp_client, _ops_triager = _load_ops201_modules()
    server_path = Path(settings.net101_server_path).resolve()

    # Fetch enriched ARP + IEEE OUI vendor metadata cleanly via NET-101 MCP
    arp_map: dict[str, dict[str, Any]] = {}
    if server_path.exists():
        try:
            with mcp_client.McpStdioClient(
                server_script=server_path,
                timeout_seconds=settings.ops201_mcp_timeout_seconds,
            ) as client:
                arp_outcome = client.call_tool("get_arp_table", {})
                if not arp_outcome.is_error and isinstance(arp_outcome.data, list):
                    for entry in arp_outcome.data:
                        if isinstance(entry, dict) and entry.get("ip"):
                            arp_map[entry["ip"]] = entry
        except Exception:
            pass
    if not arp_map:
        arp_map = _read_local_arp_map()

    local_hostname = socket.gethostname().lower()

    online_devices = db.scalars(
        select(Device)
        .where(Device.status == "online")
        .order_by(Device.last_seen.desc(), Device.id.asc())
    ).all()

    def _inspect(device: Device) -> dict[str, Any]:
        ip = (device.ip_address or "").strip()
        mac = (device.mac_address or "").strip().lower()
        arp_entry = arp_map.get(ip) if ip else None
        vendor = device.vendor or (arp_entry.get("vendor") if arp_entry else None)
        is_laa = (
            bool(arp_entry.get("is_locally_administered"))
            if arp_entry and "is_locally_administered" in arp_entry
            else (_is_locally_administered_mac(mac) if mac else False)
        )
        is_self = bool(device.hostname and device.hostname.lower() == local_hostname)

        valid_ip = None
        if ip:
            try:
                valid_ip = ops_models.validate_ip_address(ip)
            except ValueError:
                valid_ip = None

        if valid_ip:
            ping = _quick_ping_with_ttl(valid_ip)
            open_ports = _quick_port_probe(valid_ip)
        else:
            ping = {"reachable": False, "rtt_ms": None, "packet_loss_percent": 100.0, "ttl": None, "error": "No valid IP"}
            open_ports = []

        if is_self:
            arp_state = "SELF"
            arp_interface = "local"
        elif arp_entry and arp_entry["mac"] != "00:00:00:00:00:00" and arp_entry["flags"] != "0x0":
            arp_state = "RESOLVED"
            arp_interface = arp_entry["device"]
        elif arp_entry:
            arp_state = "INCOMPLETE"
            arp_interface = arp_entry["device"]
        else:
            arp_state = "NOT_IN_ARP"
            arp_interface = None

        if not ping["reachable"]:
            health = "UNREACHABLE"
        elif ping["packet_loss_percent"] > 0.0 or (ping["rtt_ms"] is not None and ping["rtt_ms"] >= 150.0):
            health = "DEGRADED"
        else:
            health = "HEALTHY"

        return {
            "id": device.id,
            "hostname": device.hostname or "Unnamed Device",
            "ip_address": device.ip_address,
            "mac_address": device.mac_address,
            "device_type": device.device_type or "unknown",
            "vendor": vendor or ("Randomized MAC (Privacy)" if is_laa else "Unknown Vendor"),
            "is_locally_administered": is_laa,
            "is_self": is_self,
            "os_guess": _infer_os_from_ttl(ping["ttl"], device.hostname, vendor),
            "health": health,
            "reachable": ping["reachable"],
            "rtt_ms": ping["rtt_ms"],
            "packet_loss_percent": ping["packet_loss_percent"],
            "ttl": ping["ttl"],
            "arp_state": arp_state,
            "arp_interface": arp_interface,
            "open_ports": open_ports,
            "last_seen": device.last_seen.isoformat() if device.last_seen else None,
        }

    if online_devices:
        with ThreadPoolExecutor(max_workers=min(8, len(online_devices))) as pool:
            results = list(pool.map(_inspect, online_devices))
    else:
        results = []

    rtts = [r["rtt_ms"] for r in results if r["rtt_ms"] is not None]
    summary = {
        "online_count": len(results),
        "healthy_count": sum(1 for r in results if r["health"] == "HEALTHY"),
        "degraded_count": sum(1 for r in results if r["health"] == "DEGRADED"),
        "unreachable_count": sum(1 for r in results if r["health"] == "UNREACHABLE"),
        "avg_rtt_ms": round(sum(rtts) / len(rtts), 2) if rtts else None,
        "checked_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }

    return {"summary": summary, "devices": results}

