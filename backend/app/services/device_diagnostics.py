"""
Multi-Layer Network Diagnostics, Root-Cause Troubleshooter, 1-Click Auto-Remediation,
Zero-Trust Firmware/OS CVE Vulnerability Scanner, and Multi-Interface Subnet Detector.
"""

from __future__ import annotations

import ipaddress
import platform
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from ..models.device import Device
from .discovery import (
    get_active_interface,
    get_active_network_cidr,
    get_local_ip,
    get_local_mac,
     get_neighbor_devices,
    normalize_mac,
)
from .event_service import create_event
from .lan_intelligence import (
    _probe_icmp_and_arp_state,
    get_default_gateway_ip,
    probe_host_services,
    resolve_lan_hostname_and_model,
)
from .vlan_policy import get_vlan_for_device_type


def get_local_subnets() -> dict:
    """
    Enumerate all active IPv4 network interfaces and subnets on this machine
    (e.g., `eno1` 802.3 Ethernet LAN `192.168.50.0/24`, `wlp1s0` 802.11 WLAN, etc.).
    """
    interfaces: list[dict] = []
    default_net = get_active_network_cidr()
    active_iface = get_active_interface()
    gateway_ip = get_default_gateway_ip()
    system = platform.system().lower()

    if system == "linux" and shutil.which("ip"):
        try:
            res = subprocess.run(
                ["ip", "-o", "-4", "addr", "show"],
                capture_output=True,
                text=True,
                check=False,
                timeout=3,
            )
            for line in res.stdout.splitlines():
                parts = line.split()
                if len(parts) < 4:
                    continue
                iface = parts[1]
                if iface == "lo":
                    continue
                cidr_str = parts[3]
                try:
                    ip_addr = cidr_str.split("/")[0]
                    net_str = str(ipaddress.ip_network(cidr_str, strict=False))
                except ValueError:
                    continue

                is_virtual = iface.startswith(("docker", "br-", "veth", "virbr", "tun", "tap"))
                is_wireless = iface.startswith(("wl", "wlan", "wifi")) or Path(
                    f"/sys/class/net/{iface}/wireless"
                ).exists()
                mac_path = Path(f"/sys/class/net/{iface}/address")
                mac_addr = None
                if mac_path.exists():
                    try:
                        mac_addr = normalize_mac(mac_path.read_text(encoding="utf-8").strip())
                    except Exception:
                        pass

                interfaces.append(
                    {
                        "interface": iface,
                        "ip_address": ip_addr,
                        "network": net_str,
                        "mac_address": mac_addr,
                        "is_wireless": is_wireless,
                        "is_virtual": is_virtual,
                        "is_default": iface == active_iface,
                        "medium": (
                            "Virtual Bridge"
                            if is_virtual
                            else ("802.11 Wireless LAN" if is_wireless else "802.3 Wired Ethernet")
                        ),
                    }
                )
        except Exception:
            pass

    if not interfaces:
        local_ip = get_local_ip()
        interfaces.append(
            {
                "interface": active_iface or "eth0",
                "ip_address": local_ip,
                "network": default_net,
                "mac_address": get_local_mac(),
                "is_wireless": (active_iface or "").startswith("wl"),
                "is_virtual": False,
                "is_default": True,
                "medium": "802.11 Wireless LAN" if (active_iface or "").startswith("wl") else "802.3 Wired Ethernet",
            }
        )

    return {
        "default_network": default_net,
        "active_interface": active_iface,
        "gateway_ip": gateway_ip,
        "interfaces": interfaces,
    }


def run_device_troubleshoot(device: Device, db: Session) -> dict:
    """
    Execute a 5-stage Multi-Layer Diagnostic & Root Cause Analysis suite on a device:
      1. Layer 2 ARP & MAC Neighbor Verification
      2. DHCP IP Drift & MAC-to-IP Correlation
      3. Layer 3 ICMP Echo Reachability & TTL Stack Fingerprint
      4. Layer 4 TCP Service & Management Port Probe
      5. Zero-Trust VLAN & Access Control Policy Audit
    """
    iface = get_active_interface() or "eth0"
    ip_addr = device.ip_address
    mac_addr = (device.mac_address or "").upper()
    neighbors = get_neighbor_devices()
    neighbor_by_mac = {n["mac_address"].upper(): n for n in neighbors if n.get("mac_address")}
    neighbor_by_ip = {n["ip_address"]: n for n in neighbors if n.get("ip_address")}

    checks: list[dict] = []
    probable_causes: list[str] = []
    recommendations: list[str] = []
    can_auto_fix = False
    suggested_fix_action = None
    detected_ip = None

    # Check 1: Layer 2 ARP & MAC Link
    arp_match = neighbor_by_mac.get(mac_addr)
    if arp_match:
        arp_ip = arp_match.get("ip_address")
        checks.append(
            {
                "name": "Layer 2 ARP & MAC Neighbor Link",
                "status": "passed",
                "details": f"MAC {mac_addr} is active in OS neighbor table on {iface} (bound to {arp_ip}).",
            }
        )
    elif ip_addr and ip_addr.startswith("127.0.2."):
        checks.append(
            {
                "name": "Layer 2 ARP & MAC Neighbor Link",
                "status": "passed",
                "details": f"Virtual Lab loopback interface active for {ip_addr} ({mac_addr}).",
            }
        )
    else:
        checks.append(
            {
                "name": "Layer 2 ARP & MAC Neighbor Link",
                "status": "failed",
                "details": f"MAC {mac_addr} is not present in the active Layer-2 ARP cache on {iface}.",
            }
        )

    # Check 2: DHCP IP Drift Check
    if arp_match and arp_match.get("ip_address") and arp_match["ip_address"] != ip_addr:
        detected_ip = arp_match["ip_address"]
        checks.append(
            {
                "name": "DHCP IP Drift & Lease Correlation",
                "status": "warning",
                "details": (
                    f"DHCP IP drift detected! MAC {mac_addr} is recorded as {ip_addr or 'None'}, "
                    f"but is currently responding at {detected_ip}."
                ),
            }
        )
    elif ip_addr and ip_addr in neighbor_by_ip and neighbor_by_ip[ip_addr]["mac_address"].upper() != mac_addr:
        other_mac = neighbor_by_ip[ip_addr]["mac_address"].upper()
        checks.append(
            {
                "name": "DHCP IP Drift & Lease Correlation",
                "status": "failed",
                "details": f"IP conflict: {ip_addr} is currently claimed by a different MAC address ({other_mac}).",
            }
        )
    else:
        checks.append(
            {
                "name": "DHCP IP Drift & Lease Correlation",
                "status": "passed",
                "details": f"No DHCP IP lease drift detected for {ip_addr or 'unassigned IP'} ({mac_addr}).",
            }
        )

    # Check 3 & 4: Layer 3 ICMP Ping & Layer 4 TCP Port Probe
    probe_target_ip = detected_ip or ip_addr
    icmp_ok = False
    icmp_rtt = None
    os_fp = "Unknown"
    open_ports: list[dict] = []
    tcp_rtt = None

    if probe_target_ip:
        l3 = _probe_icmp_and_arp_state(probe_target_ip)
        icmp_ok = bool(l3.get("icmp_reachable"))
        icmp_rtt = l3.get("icmp_rtt_ms")
        os_fp = l3.get("os_fingerprint") or "Unknown"

        svc = probe_host_services(probe_target_ip, timeout=0.25)
        open_ports = svc.get("open_ports") or []
        tcp_rtt = svc.get("latency_ms")

    if icmp_ok:
        checks.append(
            {
                "name": "Layer 3 ICMP Echo Reachability",
                "status": "passed",
                "details": f"Host {probe_target_ip} replied to ICMP Echo in {icmp_rtt or tcp_rtt or '<1'} ms ({os_fp}).",
            }
        )
    else:
        checks.append(
            {
                "name": "Layer 3 ICMP Echo Reachability",
                "status": "warning" if (open_ports or arp_match) else "failed",
                "details": (
                    f"ICMP Echo timed out on {probe_target_ip}, but host is alive at Layer 2/4 (Host firewall blocks ping)."
                    if (open_ports or arp_match)
                    else f"Host {probe_target_ip or 'N/A'} did not respond to ICMP Echo requests."
                ),
            }
        )

    if open_ports:
        ports_str = ", ".join(
            f":{p['port']}/{p['service']}" + (f" ({p['banner']})" if p.get("banner") else "")
            for p in open_ports
        )
        checks.append(
            {
                "name": "Layer 4 TCP Service & Banner Probe",
                "status": "passed",
                "details": f"{len(open_ports)} open TCP port(s) responding (RTT {tcp_rtt or '<1'} ms): {ports_str}",
            }
        )
    else:
        checks.append(
            {
                "name": "Layer 4 TCP Service & Banner Probe",
                "status": "warning" if (icmp_ok or arp_match) else "failed",
                "details": "Zero open TCP ports detected on standard management ports (host firewall active or ports closed).",
            }
        )

    # Check 5: Zero-Trust VLAN & Access Policy Audit
    expected_vlan = get_vlan_for_device_type(device.device_type or "unknown")
    if device.vlan_id == 90 or device.enforcement_status == "quarantined":
        checks.append(
            {
                "name": "Zero-Trust VLAN & Firewall Policy",
                "status": "warning",
                "details": (
                    f"Device is restricted in Quarantine/Policy state (VLAN {device.vlan_id or 90}, "
                    f"approval={device.approval_status}, enforcement={device.enforcement_status})."
                ),
            }
        )
    elif device.device_type and device.device_type != "unknown" and device.vlan_id != expected_vlan:
        checks.append(
            {
                "name": "Zero-Trust VLAN & Firewall Policy",
                "status": "warning",
                "details": (
                    f"VLAN mismatch: Device classified as '{device.device_type}' is in VLAN {device.vlan_id} "
                    f"(expected VLAN {expected_vlan})."
                ),
            }
        )
    else:
        checks.append(
            {
                "name": "Zero-Trust VLAN & Firewall Policy",
                "status": "passed",
                "details": (
                    f"Device is assigned to VLAN {device.vlan_id or expected_vlan} "
                    f"(type={device.device_type or 'unknown'}, enforcement={device.enforcement_status})."
                ),
            }
        )

    # Determine Root-Cause Verdict
    if detected_ip:
        diagnosed_status = "ip_mismatch"
        verdict = f"DHCP IP Lease Drift Detected ({ip_addr} → {detected_ip})"
        summary = (
            f"The device ({mac_addr}) is online on the LAN, but the DHCP server assigned it a new IPv4 address "
            f"({detected_ip}) instead of the previously recorded {ip_addr}."
        )
        can_auto_fix = True
        suggested_fix_action = f"Update inventory IP to {detected_ip} and synchronize online status."
        probable_causes = [
            f"DHCP lease expired and router assigned {detected_ip} to MAC {mac_addr}.",
            "Device was rebooted or reconnected to the switch/Wi-Fi.",
        ]
        recommendations = [
            f"Click 'Apply Detected IP ({detected_ip})' above to synchronize NETOPS inventory.",
            "Assign a static DHCP reservation on the Sophos firewall/router for mission-critical printers and cameras.",
        ]
    elif not icmp_ok and (open_ports or arp_match):
        diagnosed_status = "firewall_icmp_blocked"
        verdict = "Host Online (Local Host Firewall Blocks ICMP Ping)"
        summary = (
            f"Host {probe_target_ip} drops ICMP Echo (ping) packets via its local firewall (common on Windows 10/11 "
            f"and hardened appliances), but is verified ONLINE via Layer-2 ARP and Layer-4 TCP services."
        )
        if device.status != "online":
            can_auto_fix = True
            suggested_fix_action = "Synchronize device inventory status to ONLINE based on Layer-2/Layer-4 reachability."
        probable_causes = [
            "Windows Defender Firewall or appliance packet filter blocks inbound ICMPv4 Echo Requests.",
        ]
        recommendations = [
            "No physical cable or switch action needed — the machine is actively communicating on the LAN.",
            "If ICMP monitoring is required, enable 'File and Printer Sharing (Echo Request - ICMPv4-In)' on the endpoint.",
        ]
    elif icmp_ok or open_ports or arp_match:
        diagnosed_status = "online_reachable"
        verdict = "Endpoint Healthy & Reachable on LAN"
        summary = (
            f"Host {probe_target_ip} ({device.hostname or mac_addr}) passed Layer-2 ARP and Layer-3/4 reachability "
            f"checks on interface {iface}."
        )
        if device.status != "online":
            can_auto_fix = True
            suggested_fix_action = "Device is responding live on the LAN — mark as ONLINE in inventory."
        recommendations = [
            "Device link and IP stack are operating normally.",
            "Run a CVE Security Scan if you wish to audit exposed services and firmware posture.",
        ]
    else:
        diagnosed_status = "offline_unreachable"
        verdict = "Endpoint Unreachable (Physical Link Down or Powered Off)"
        summary = (
            f"Host {ip_addr or mac_addr} did not respond to Layer-2 ARP broadcasts, ICMP Echo requests, "
            f"or Layer-4 TCP service probes on {iface}."
        )
        probable_causes = [
            "Machine is powered off, hibernating, or disconnected from the office switch / Wi-Fi.",
            "Ethernet patch cable or PoE port on the managed switch is down.",
            "Device is isolated on a non-routed VLAN segment without trunk reachability.",
        ]
        recommendations = [
            "Verify physical power and RJ45 link lights on the endpoint and switch port.",
            "If this is a PoE Hikvision camera or IP phone, check PoE power budget on the access switch.",
        ]

    return {
        "device_id": device.id,
        "hostname": device.hostname,
        "ip_address": device.ip_address,
        "mac_address": device.mac_address,
        "network_interface": iface,
        "diagnosed_status": diagnosed_status,
        "verdict": verdict,
        "summary": summary,
        "can_auto_fix": can_auto_fix,
        "suggested_fix_action": suggested_fix_action,
        "detected_ip": detected_ip,
        "probable_causes": probable_causes,
        "recommendations": recommendations,
        "checks": checks,
    }


def apply_troubleshoot_fix(
    device: Device,
    action: str,
    new_ip: str | None,
    db: Session,
) -> dict:
    """
    Apply 1-click automated remediation from the Troubleshooter modal (`update_ip` or `mark_online`).
    """
    if action == "update_ip" and new_ip:
        old_ip = device.ip_address
        device.ip_address = new_ip
        device.status = "online"
        device.last_seen = datetime.utcnow()
        create_event(
            db,
            "troubleshoot_remediation",
            f"Auto-remediated DHCP IP drift for {device.hostname or device.mac_address}: {old_ip} -> {new_ip}.",
            device.id,
        )
    elif action == "mark_online":
        device.status = "online"
        device.last_seen = datetime.utcnow()
        create_event(
            db,
            "troubleshoot_remediation",
            f"Synchronized {device.hostname or device.ip_address} ({device.mac_address}) status to ONLINE after L2/L4 verification.",
            device.id,
        )
    else:
        raise ValueError(f"Unsupported remediation action: {action}")

    db.commit()
    db.refresh(device)
    return {
        "status": "applied",
        "action": action,
        "device_id": device.id,
        "ip_address": device.ip_address,
        "device_status": device.status,
    }


def scan_device_vulnerabilities(device: Device, live_probe: bool = False) -> dict:
    """
    Correlate device hardware vendor, model, OS/firmware, and open TCP ports against
    enterprise CVE vulnerability advisories and zero-trust posture rules.
    """
    open_ports: list[dict] = []
    if live_probe and device.ip_address:
        svc = probe_host_services(device.ip_address, timeout=0.25)
        open_ports = svc.get("open_ports") or []
        resolved_host, resolved_vendor = resolve_lan_hostname_and_model(
            ip_address=device.ip_address,
            mac_address=device.mac_address,
            vendor=device.vendor,
            open_ports=open_ports,
            existing_hostname=device.hostname,
            gateway_ip=get_default_gateway_ip(),
        )
        if resolved_host and (not device.hostname or device.hostname.startswith("LAN-DEVICE-")):
            device.hostname = resolved_host
        if resolved_vendor and not device.vendor:
            device.vendor = resolved_vendor

    notes_str = (device.notes or "").lower()
    vendor_str = (device.vendor or "").lower()
    host_str = (device.hostname or "").lower()
    dev_type = (device.device_type or "unknown").lower()
    port_nums = {p["port"] for p in open_ports}

    # Also infer open ports recorded in `device.notes` from discovery scans
    for p_num, token in [
        (21, "21/ftp"),
        (22, "22/ssh"),
        (23, "23/telnet"),
        (80, "80/http"),
        (139, "139/netbios"),
        (443, "443/https"),
        (445, "445/smb"),
        (554, "554/rtsp"),
        (2323, "2323/telnet"),
        (3389, "3389/rdp"),
        (4444, "4444/sophos"),
        (9100, "9100/jetdirect"),
    ]:
        if token in notes_str:
            port_nums.add(p_num)

    vulnerabilities: list[dict] = []

    # 1. Hikvision / IP CCTV Camera Advisories
    if dev_type == "cctv" or "hikvision" in vendor_str or "hikvision" in host_str or 554 in port_nums:
        vulnerabilities.append(
            {
                "cve_id": "CVE-2021-36260",
                "affected_component": "Hikvision Web Server / ISAPI (:80 / :554 RTSP)",
                "exploit_available": True,
                "cvss_score": 9.8,
                "severity": "CRITICAL",
                "title": "Hikvision IP Camera Web Server Unauthenticated Command Injection Advisory",
                "description": (
                    "Hikvision IP cameras with exposed HTTP (:80) and RTSP (:554) interfaces prior to patched "
                    "firmware builds are susceptible to unauthenticated remote command injection via crafted "
                    "ISAPI HTTP messages."
                ),
                "remediation": (
                    "1. Keep camera isolated in CCTV VLAN 30 with WAN internet access restricted. "
                    "2. Verify camera firmware is updated to >= V5.5.800 build 210628 and disable HTTP if only RTSP/NVR is needed."
                ),
            }
        )
        if 21 in port_nums:
            vulnerabilities.append(
                {
                    "cve_id": "CVE-2017-7921",
                    "affected_component": "Network Camera FTP & HTTP Auth Stack (:21 / :80)",
                    "exploit_available": True,
                    "cvss_score": 8.2,
                    "severity": "HIGH",
                    "title": "IP Camera Plaintext FTP Server & Configuration Exposure",
                    "description": (
                        "Camera exposes an active FTP service (:21) alongside HTTP/RTSP, allowing credentials "
                        "or video snapshots to traverse the LAN in cleartext."
                    ),
                    "remediation": "Disable the embedded FTP server in the camera's Network -> Advanced Settings.",
                }
            )

    # 2. Kyocera ECOSYS / MFP Printer Advisories
    if dev_type == "printer" or "kyocera" in vendor_str or "ecosys" in host_str or 9100 in port_nums:
        vulnerabilities.append(
            {
                "cve_id": "CVE-2022-1026",
                "affected_component": "Kyocera Command Center RX (KM-MFP-http :80 / :443)",
                "exploit_available": False,
                "cvss_score": 7.5,
                "severity": "HIGH",
                "title": "Kyocera ECOSYS MFP Command Center RX Address Book & SMB Credential Exposure",
                "description": (
                    "Kyocera ECOSYS multifunction printers running KM-MFP-http with default Command Center RX "
                    "settings may allow unauthenticated extraction of LDAP/SMB scan-to-folder address book targets."
                ),
                "remediation": (
                    "1. Isolate printer in Printer VLAN 40. "
                    "2. Set a strong Administrator password on Kyocera Command Center RX (https://<printer-ip>) "
                    "and disable unauthenticated guest address book export."
                ),
            }
        )
        if 21 in port_nums or 9100 in port_nums:
            vulnerabilities.append(
                {
                    "cve_id": "CVE-2020-23575",
                    "affected_component": "Kyocera ECOSYS FTP (:21) & JetDirect Raw Print (:9100)",
                    "exploit_available": False,
                    "cvss_score": 5.3,
                    "severity": "MEDIUM",
                    "title": "Unauthenticated Raw JetDirect (:9100) & Plaintext FTP (:21) Print Services",
                    "description": (
                        "Port :9100 (JetDirect) and :21 (ECOSYS FTP Server) accept unauthenticated print jobs "
                        "and directory queries from any subnet host."
                    ),
                    "remediation": (
                        "Restrict TCP :9100 and :21 to authorized print servers or disable FTP in Command Center RX -> Security."
                    ),
                }
            )

    # 3. Windows Workstations & Servers (SMB :445 / RDP :3389)
    if 445 in port_nums and dev_type != "printer":
        vulnerabilities.append(
            {
                "cve_id": "CVE-2020-0796",
                "affected_component": "Microsoft Windows SMBv3 Server (TCP :445)",
                "exploit_available": True,
                "cvss_score": 8.8,
                "severity": "HIGH",
                "title": "Windows SMB Server (TCP :445) Lateral Movement & Patch Baseline Audit",
                "description": (
                    "Host exposes Microsoft SMB file sharing (TCP :445) on the office LAN. Unpatched SMB endpoints "
                    "or hosts with SMB signing disabled are primary targets for lateral movement and relay attacks."
                ),
                "remediation": (
                    "Ensure cumulative Windows security updates are deployed via NETOPS Patch Management and enforce SMB Signing via Group Policy."
                ),
            }
        )

    if 3389 in port_nums:
        vulnerabilities.append(
            {
                "cve_id": "CVE-2024-38077",
                "affected_component": "Windows Remote Desktop Services (RDP TCP :3389)",
                "exploit_available": True,
                "cvss_score": 8.5,
                "severity": "HIGH",
                "title": "Exposed Remote Desktop Protocol (TCP :3389) on Corporate LAN",
                "description": (
                    "Remote Desktop Protocol (:3389) is directly reachable across the subnet, exposing the host "
                    "to credential brute-forcing and pre-auth RDP licensing/service vulnerabilities."
                ),
                "remediation": (
                    "Require Network Level Authentication (NLA), apply latest Windows cumulative patches, and restrict :3389 to Admin hosts."
                ),
            }
        )

    # 4. Unencrypted Telnet (:23 / :2323)
    if 23 in port_nums or 2323 in port_nums:
        vulnerabilities.append(
            {
                "cve_id": "CVE-2023-20198",
                "affected_component": "Unencrypted Telnet Management Daemon (:23 / :2323)",
                "exploit_available": True,
                "cvss_score": 9.1,
                "severity": "CRITICAL",
                "title": "Cleartext Telnet Remote Shell Exposed on LAN",
                "description": (
                    "Device is listening on unencrypted Telnet (:23/:2323), transmitting administrative credentials "
                    "and session commands in plaintext over Layer 2."
                ),
                "remediation": "Disable Telnet immediately (`transport input ssh`) and enforce SSHv2 management only.",
            }
        )

    max_cvss = max((v["cvss_score"] for v in vulnerabilities), default=0.0)
    if max_cvss >= 9.0:
        overall_risk = "CRITICAL"
    elif max_cvss >= 7.0:
        overall_risk = "HIGH"
    elif max_cvss >= 4.0:
        overall_risk = "MEDIUM"
    elif max_cvss > 0:
        overall_risk = "LOW"
    else:
        overall_risk = "CLEAN"

    return {
        "device_id": device.id,
        "hostname": device.hostname,
        "ip_address": device.ip_address,
        "mac_address": device.mac_address,
        "vendor": device.vendor,
        "device_type": device.device_type,
        "vlan_id": device.vlan_id,
        "overall_risk": overall_risk,
        "max_cvss_score": max_cvss,
        "vulnerabilities_count": len(vulnerabilities),
        "vulnerabilities": vulnerabilities,
    }
