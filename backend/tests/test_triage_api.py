from fastapi.testclient import TestClient

from backend.app.main import app


client = TestClient(app)


def test_triage_status_discovers_net101_mcp_tools():
    res = client.get("/triage/status")
    assert res.status_code == 200
    data = res.json()
    assert data["available"] is True
    assert data["server_info"]["name"] == "net-101-diagnostic-sensor"
    tool_names = {t["name"] for t in data["tools"]}
    assert tool_names == {"get_system_metrics", "get_arp_table", "ping_target"}
    assert len(data["root_cause_categories"]) == 7


def test_triage_simulate_all_seven_failure_modes_and_persists_reports():
    scenarios = [
        "HOST_MEMORY_EXHAUSTION",
        "HOST_DISK_EXHAUSTION",
        "HOST_CPU_SATURATION",
        "LAYER2_ARP_UNRESOLVED",
        "LAYER3_HOST_UNREACHABLE",
        "NETWORK_LATENCY_DEGRADATION",
        "APPLICATION_LAYER_FAULT",
    ]
    for scenario in scenarios:
        res = client.post(
            "/triage/simulate",
            json={"scenario": scenario, "target_ip": "192.168.8.50"},
        )
        assert res.status_code == 200, f"Failed for {scenario}: {res.text}"
        body = res.json()
        assert body["mode"] == "simulated"
        assert body["report"]["root_cause_category"] == scenario
        assert len(body["report"]["evidence_chain"]) >= 1
        assert len(body["report"]["suggested_remediations"]) >= 1

    history = client.get("/triage/reports?limit=10")
    assert history.status_code == 200
    assert len(history.json()["reports"]) >= 7


def test_triage_run_rejects_command_injection_payload():
    res = client.post(
        "/triage/run",
        json={
            "title": "Injection test",
            "description": "Should be blocked by OPS-201 contract boundary",
            "target_ip": "192.168.8.1; rm -rf /",
            "severity": "HIGH",
        },
    )
    assert res.status_code == 400
    assert "Invalid IP address" in res.json()["detail"]


def test_triage_run_live_local_host_triage():
    res = client.post(
        "/triage/run",
        json={
            "title": "Local host live triage check",
            "description": "Verify live NET-101 stdio MCP execution from NETOPS API",
            "target_ip": None,
            "severity": "MEDIUM",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["mode"] == "live"
    assert body["report"]["schema_version"] == "1.0"
    assert len(body["report"]["evidence_chain"]) >= 1


def test_triage_lan_health_returns_only_online_devices_with_metrics():
    res = client.get("/triage/lan-health")
    assert res.status_code == 200, res.text
    body = res.json()
    assert "summary" in body and "devices" in body
    assert body["summary"]["online_count"] == len(body["devices"])
    for dev in body["devices"]:
        assert dev["health"] in {"HEALTHY", "DEGRADED", "UNREACHABLE"}
        assert "vendor" in dev and "os_guess" in dev and "open_ports" in dev

