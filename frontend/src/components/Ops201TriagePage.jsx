import { useEffect, useState } from "react";

const SCENARIO_BUTTONS = [
  { id: "HOST_MEMORY_EXHAUSTION", label: "Memory OOM (96%)" },
  { id: "HOST_DISK_EXHAUSTION", label: "Disk Full (95%)" },
  { id: "HOST_CPU_SATURATION", label: "CPU Storm (98%)" },
  { id: "LAYER2_ARP_UNRESOLVED", label: "L2 ARP Unresolved" },
  { id: "LAYER3_HOST_UNREACHABLE", label: "L3 Unreachable" },
  { id: "NETWORK_LATENCY_DEGRADATION", label: "High Latency / Loss" },
  { id: "APPLICATION_LAYER_FAULT", label: "App Layer Fault" },
];

const CATEGORY_TONE = {
  HOST_MEMORY_EXHAUSTION: "danger",
  HOST_DISK_EXHAUSTION: "danger",
  HOST_CPU_SATURATION: "warning",
  LAYER2_ARP_UNRESOLVED: "danger",
  LAYER3_HOST_UNREACHABLE: "danger",
  NETWORK_LATENCY_DEGRADATION: "warning",
  APPLICATION_LAYER_FAULT: "info",
};

const HEALTH_BADGE_CLASS = {
  HEALTHY: "approved",
  DEGRADED: "pending",
  UNREACHABLE: "rejected",
};

export default function Ops201TriagePage({ apiUrl, devices, gatewayIp, onTriageComplete }) {
  const [status, setStatus] = useState(null);
  const [statusLoading, setStatusLoading] = useState(true);
  const [lanHealth, setLanHealth] = useState(null);
  const [lanHealthLoading, setLanHealthLoading] = useState(false);
  const [reports, setReports] = useState([]);
  const [selectedRecord, setSelectedRecord] = useState(null);

  const [selectedDeviceId, setSelectedDeviceId] = useState("");
  const [targetIp, setTargetIp] = useState(gatewayIp || "192.168.8.1");
  const [title, setTitle] = useState("Connectivity & Host Health Triage");
  const [description, setDescription] = useState(
    "On-demand OPS-201 autonomous elimination-tree investigation over NET-101 stdio MCP."
  );
  const [severity, setSeverity] = useState("HIGH");

  const [running, setRunning] = useState(false);
  const [triagingDeviceId, setTriagingDeviceId] = useState(null);
  const [simulating, setSimulating] = useState(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  const fetchLanHealth = async () => {
    setLanHealthLoading(true);
    try {
      const res = await fetch(`${apiUrl}/triage/lan-health`);
      if (res.ok) {
        setLanHealth(await res.json());
      }
    } catch (err) {
      setError(`Live LAN health check failed: ${err.message}`);
    } finally {
      setLanHealthLoading(false);
    }
  };

  const fetchStatusAndHistory = async () => {
    setStatusLoading(true);
    try {
      const [statusRes, reportsRes] = await Promise.all([
        fetch(`${apiUrl}/triage/status`),
        fetch(`${apiUrl}/triage/reports?limit=25`),
      ]);
      if (statusRes.ok) {
        setStatus(await statusRes.json());
      }
      if (reportsRes.ok) {
        const data = await reportsRes.json();
        const list = data.reports || [];
        setReports(list);
        if (list.length > 0 && !selectedRecord) {
          setSelectedRecord(list[0]);
        }
      }
    } catch (err) {
      setError(`Failed to load OPS-201 triage status: ${err.message}`);
    } finally {
      setStatusLoading(false);
    }
  };

  useEffect(() => {
    fetchStatusAndHistory();
    fetchLanHealth();
  }, []);

  useEffect(() => {
    if (gatewayIp && !selectedDeviceId && targetIp === "192.168.8.1") {
      setTargetIp(gatewayIp);
    }
  }, [gatewayIp]);

  const handleDevicePick = (value) => {
    setSelectedDeviceId(value);
    if (!value) return;
    const match = (devices || []).find((d) => String(d.id) === String(value));
    if (match) {
      setTargetIp(match.ip_address || "");
      setTitle(`Autonomous triage for ${match.hostname || match.ip_address}`);
    }
  };

  const handleQuickDeviceTriage = async (dev) => {
    setError("");
    setTriagingDeviceId(dev.id);
    try {
      const res = await fetch(`${apiUrl}/triage/device/${dev.id}`, {
        method: "POST",
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      setSelectedRecord(data);
      setReports((prev) => [data, ...prev.filter((r) => r.id !== data.id)]);
      if (onTriageComplete) onTriageComplete();
    } catch (err) {
      setError(err.message);
    } finally {
      setTriagingDeviceId(null);
    }
  };

  const handleRunLiveTriage = async (e) => {
    e.preventDefault();
    setError("");
    setRunning(true);
    try {
      const res = await fetch(`${apiUrl}/triage/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: title.trim() || "Live Incident Triage",
          description: description.trim() || "Live OPS-201 investigation",
          target_ip: targetIp.trim() || null,
          severity,
          device_id: selectedDeviceId ? Number(selectedDeviceId) : null,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      setSelectedRecord(data);
      setReports((prev) => [data, ...prev.filter((r) => r.id !== data.id)]);
      if (onTriageComplete) onTriageComplete();
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  };

  const handleSimulate = async (scenario) => {
    setError("");
    setSimulating(scenario);
    try {
      const res = await fetch(`${apiUrl}/triage/simulate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          scenario,
          target_ip: targetIp.trim() || "192.168.8.50",
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      setSelectedRecord(data);
      setReports((prev) => [data, ...prev.filter((r) => r.id !== data.id)]);
      if (onTriageComplete) onTriageComplete();
    } catch (err) {
      setError(err.message);
    } finally {
      setSimulating(null);
    }
  };

  const handleCopyJson = async () => {
    if (!selectedRecord?.report) return;
    try {
      await navigator.clipboard.writeText(
        JSON.stringify(selectedRecord.report, null, 2)
      );
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard may be unavailable on non-HTTPS origins
    }
  };

  const activeReport = selectedRecord?.report || null;
  const tone = activeReport
    ? CATEGORY_TONE[activeReport.root_cause_category] || "info"
    : "info";

  const healthSummary = lanHealth?.summary;
  const onlineHealthDevices = lanHealth?.devices || [];

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <div className="page-title">OPS-201 Live LAN Health &amp; Autonomous Triage</div>
          <div className="page-description">
            Real-time health figures for currently connected LAN devices, backed by the
            NET-101 Stdio MCP Sensor and OPS-201 deterministic elimination tree.
          </div>
        </div>
        <div style={{ display: "flex", gap: "8px" }}>
          <button
            type="button"
            className="primary-button small"
            onClick={fetchLanHealth}
            disabled={lanHealthLoading}
          >
            {lanHealthLoading ? "Health-Checking LAN..." : "Health Check Connected Devices"}
          </button>
          <button
            type="button"
            className="secondary-button small"
            onClick={fetchStatusAndHistory}
            disabled={statusLoading}
          >
            {statusLoading ? "Checking MCP..." : "Refresh MCP"}
          </button>
        </div>
      </div>

      {error && (
        <div className="error-message" style={{ marginBottom: "16px" }}>
          {error}
        </div>
      )}

      {/* Live Connected Devices Health Monitor (ONLY currently online devices) */}
      <div className="panel" style={{ marginBottom: "18px" }}>
        <div className="panel-header">
          <div>
            <div className="panel-title">
              Currently Connected LAN Devices — Live Health Figures
            </div>
            <div className="panel-subtitle">
              Showing only active online devices on your current network
              {healthSummary?.checked_at
                ? ` • Last checked ${new Date(healthSummary.checked_at).toLocaleTimeString()}`
                : ""}
            </div>
          </div>
          <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}>
            <span className="status-badge approved">
              {healthSummary?.healthy_count ?? 0} HEALTHY
            </span>
            {(healthSummary?.degraded_count ?? 0) > 0 && (
              <span className="status-badge pending">
                {healthSummary.degraded_count} DEGRADED
              </span>
            )}
            {(healthSummary?.unreachable_count ?? 0) > 0 && (
              <span className="status-badge rejected">
                {healthSummary.unreachable_count} UNREACHABLE
              </span>
            )}
            {healthSummary?.avg_rtt_ms !== null && healthSummary?.avg_rtt_ms !== undefined && (
              <span className="mono" style={{ fontSize: "12px", color: "var(--text-secondary)" }}>
                Avg RTT: <strong>{healthSummary.avg_rtt_ms} ms</strong>
              </span>
            )}
            <span
              className={`status-badge ${status?.available ? "approved" : "rejected"}`}
              title={
                status?.available
                  ? `${status.server_info?.name} v${status.server_info?.version} (MCP ${status.protocol_version})`
                  : status?.error || "Offline"
              }
            >
              {status?.available ? "MCP ONLINE" : "MCP OFFLINE"}
            </span>
          </div>
        </div>

        {lanHealthLoading && onlineHealthDevices.length === 0 ? (
          <div style={{ padding: "0 20px 20px", fontSize: "13px", color: "var(--text-secondary)" }}>
            Probing ICMP latency, Layer 2 ARP state, MAC vendors, OS fingerprints, and open services for all connected devices...
          </div>
        ) : onlineHealthDevices.length === 0 ? (
          <div style={{ padding: "0 20px 20px", fontSize: "13px", color: "var(--text-secondary)" }}>
            No currently connected online devices found. Click <strong>Scan Live LAN</strong> in the top bar to discover active devices.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Connected Device</th>
                  <th>Vendor &amp; OS</th>
                  <th>Health</th>
                  <th>Latency / Loss</th>
                  <th>Layer 2 ARP</th>
                  <th>Open Services</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {onlineHealthDevices.map((dev) => (
                  <tr key={dev.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>
                        {dev.hostname}{" "}
                        {dev.is_self && (
                          <span
                            className="mono"
                            style={{
                              fontSize: "10px",
                              padding: "2px 6px",
                              borderRadius: "4px",
                              background: "var(--bg-input)",
                              border: "1px solid var(--border-subtle)",
                              marginLeft: "4px",
                            }}
                          >
                            THIS HOST
                          </span>
                        )}
                      </div>
                      <div className="mono" style={{ fontSize: "12px", color: "var(--text-secondary)" }}>
                        {dev.ip_address || "—"} • {dev.mac_address || "—"}
                      </div>
                    </td>
                    <td>
                      <div style={{ fontSize: "13px" }}>{dev.os_guess}</div>
                      <div style={{ fontSize: "11px", color: "var(--text-secondary)" }}>
                        {dev.vendor}
                        {dev.is_locally_administered ? " • Privacy MAC" : ""}
                      </div>
                    </td>
                    <td>
                      <span className={`status-badge ${HEALTH_BADGE_CLASS[dev.health] || "pending"}`}>
                        {dev.health}
                      </span>
                    </td>
                    <td className="mono" style={{ fontSize: "12px" }}>
                      <div>
                        <strong>{dev.rtt_ms !== null ? `${dev.rtt_ms} ms` : "—"}</strong>
                      </div>
                      <div style={{ fontSize: "11px", color: "var(--text-secondary)" }}>
                        {dev.packet_loss_percent}% loss
                        {dev.ttl !== null ? ` • TTL ${dev.ttl}` : ""}
                      </div>
                    </td>
                    <td className="mono" style={{ fontSize: "12px" }}>
                      <div>{dev.arp_state}</div>
                      {dev.arp_interface && (
                        <div style={{ fontSize: "11px", color: "var(--text-secondary)" }}>
                          {dev.arp_interface}
                        </div>
                      )}
                    </td>
                    <td>
                      {dev.open_ports && dev.open_ports.length > 0 ? (
                        <div style={{ display: "flex", gap: "4px", flexWrap: "wrap" }}>
                          {dev.open_ports.map((p) => (
                            <span
                              key={p.port}
                              className="mono"
                              style={{
                                fontSize: "11px",
                                padding: "2px 6px",
                                borderRadius: "4px",
                                border: "1px solid var(--border-subtle)",
                                background: "var(--bg-input)",
                              }}
                            >
                              {p.port}/{p.service}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span style={{ fontSize: "12px", color: "var(--text-secondary)" }}>
                          None detected
                        </span>
                      )}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="primary-button small"
                        disabled={triagingDeviceId === dev.id || !status?.available}
                        onClick={() => handleQuickDeviceTriage(dev)}
                      >
                        {triagingDeviceId === dev.id ? "Triaging..." : "Triage Now"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Custom Launcher + 7-Mode Simulator */}
      <div className="settings-grid" style={{ marginBottom: "18px" }}>
        <div className="panel">
          <div className="panel-header">
            <div>
              <div className="panel-title">Custom OPS-201 Triage</div>
              <div className="panel-subtitle">
                Run get_system_metrics → ping_target → get_arp_table against any IP or online device
              </div>
            </div>
          </div>

          <form
            onSubmit={handleRunLiveTriage}
            style={{ padding: "0 20px 20px", display: "grid", gap: "12px" }}
          >
            <div>
              <label style={{ display: "block", fontSize: "12px", marginBottom: "4px", color: "var(--text-secondary)" }}>
                Pick Currently Connected Device (Online Only)
              </label>
              <select
                value={selectedDeviceId}
                onChange={(e) => handleDevicePick(e.target.value)}
                style={{
                  width: "100%",
                  padding: "8px 10px",
                  borderRadius: "6px",
                  border: "1px solid var(--border-subtle)",
                  background: "var(--bg-input)",
                  color: "var(--text-primary)",
                }}
              >
                <option value="">-- Custom Target IP or Local Host --</option>
                {(devices || []).map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.hostname || "Unnamed"} ({d.ip_address || d.mac_address})
                  </option>
                ))}
              </select>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: "10px" }}>
              <div>
                <label style={{ display: "block", fontSize: "12px", marginBottom: "4px", color: "var(--text-secondary)" }}>
                  Target IPv4/IPv6 (blank for local host)
                </label>
                <input
                  type="text"
                  value={targetIp}
                  onChange={(e) => setTargetIp(e.target.value)}
                  placeholder="e.g. 192.168.8.1 or 8.8.8.8"
                  className="mono"
                  style={{
                    width: "100%",
                    padding: "8px 10px",
                    borderRadius: "6px",
                    border: "1px solid var(--border-subtle)",
                    background: "var(--bg-input)",
                    color: "var(--text-primary)",
                  }}
                />
              </div>
              <div>
                <label style={{ display: "block", fontSize: "12px", marginBottom: "4px", color: "var(--text-secondary)" }}>
                  Severity
                </label>
                <select
                  value={severity}
                  onChange={(e) => setSeverity(e.target.value)}
                  style={{
                    width: "100%",
                    padding: "8px 10px",
                    borderRadius: "6px",
                    border: "1px solid var(--border-subtle)",
                    background: "var(--bg-input)",
                    color: "var(--text-primary)",
                  }}
                >
                  <option value="CRITICAL">CRITICAL</option>
                  <option value="HIGH">HIGH</option>
                  <option value="MEDIUM">MEDIUM</option>
                  <option value="LOW">LOW</option>
                </select>
              </div>
            </div>

            <div>
              <label style={{ display: "block", fontSize: "12px", marginBottom: "4px", color: "var(--text-secondary)" }}>
                Incident Title
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                required
                style={{
                  width: "100%",
                  padding: "8px 10px",
                  borderRadius: "6px",
                  border: "1px solid var(--border-subtle)",
                  background: "var(--bg-input)",
                  color: "var(--text-primary)",
                }}
              />
            </div>

            <div style={{ display: "flex", gap: "10px", alignItems: "center" }}>
              <button
                type="submit"
                className="primary-button"
                disabled={running || !status?.available}
              >
                {running ? "Running Elimination Tree..." : "Run Live OPS-201 Triage"}
              </button>
              <button
                type="button"
                className="secondary-button small"
                onClick={() => {
                  setSelectedDeviceId("");
                  setTargetIp("");
                  setTitle("Local Host Resource Audit");
                }}
              >
                Local Host Only
              </button>
            </div>
          </form>
        </div>

        <div className="panel">
          <div className="panel-header">
            <div>
              <div className="panel-title">7 Failure-Mode Outage Drills</div>
              <div className="panel-subtitle">
                Safely simulate any OPS-201 classification matrix failure without harming your host
              </div>
            </div>
          </div>
          <div
            style={{
              padding: "0 20px 20px",
              display: "grid",
              gridTemplateColumns: "repeat(auto-fill, minmax(175px, 1fr))",
              gap: "10px",
            }}
          >
            {SCENARIO_BUTTONS.map((btn) => (
              <button
                key={btn.id}
                type="button"
                className="secondary-button small"
                disabled={simulating !== null}
                onClick={() => handleSimulate(btn.id)}
                style={{ justifyContent: "flex-start", padding: "10px 12px" }}
              >
                {simulating === btn.id ? "Simulating..." : btn.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Active Post-Mortem Report Viewer */}
      {activeReport && (
        <div className="panel" style={{ marginBottom: "18px" }}>
          <div className="panel-header">
            <div>
              <div className="panel-title">
                Post-Mortem Report: {activeReport.incident_id}
              </div>
              <div className="panel-subtitle">
                Mode: {selectedRecord.mode.toUpperCase()} • Target:{" "}
                {activeReport.target_ip || "Local Host"} • Generated:{" "}
                {activeReport.generated_at}
              </div>
            </div>
            <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
              <span
                className={`status-badge ${
                  tone === "danger"
                    ? "rejected"
                    : tone === "warning"
                    ? "pending"
                    : "approved"
                }`}
              >
                {activeReport.root_cause_category}
              </span>
              <span className="mono" style={{ fontSize: "12px", fontWeight: 700 }}>
                {Math.round(activeReport.confidence * 100)}% conf
              </span>
              <button
                type="button"
                className="secondary-button small"
                onClick={handleCopyJson}
              >
                {copied ? "Copied JSON!" : "Copy JSON"}
              </button>
            </div>
          </div>

          <div style={{ padding: "0 20px 20px", display: "grid", gap: "14px" }}>
            <div className="classification-list">
              <div className="settings-row">
                <span>Root Cause Summary</span>
                <strong style={{ maxWidth: "68%", textAlign: "right" }}>
                  {activeReport.root_cause_summary}
                </strong>
              </div>
              <div className="settings-row">
                <span>Operational Impact</span>
                <span style={{ maxWidth: "68%", textAlign: "right" }}>
                  {activeReport.impact}
                </span>
              </div>
            </div>

            <div>
              <div
                className="panel-title"
                style={{ fontSize: "13px", marginBottom: "8px" }}
              >
                Auditable Evidence Chain ({activeReport.evidence_chain.length} steps)
              </div>
              <div style={{ display: "grid", gap: "8px" }}>
                {activeReport.evidence_chain.map((step) => (
                  <details
                    key={step.step_number}
                    style={{
                      padding: "10px 14px",
                      borderRadius: "8px",
                      border: "1px solid var(--border-subtle)",
                      background: "var(--bg-input)",
                    }}
                  >
                    <summary
                      style={{
                        cursor: "pointer",
                        display: "flex",
                        justifyContent: "space-between",
                        gap: "12px",
                        fontSize: "13px",
                      }}
                    >
                      <span>
                        <strong className="mono">
                          [{step.step_number}] {step.tool_name}
                        </strong>{" "}
                        — {step.summary}
                      </span>
                      <span
                        className={`status-badge ${step.is_error ? "rejected" : "approved"}`}
                      >
                        {step.is_error ? "ERROR" : "OK"}
                      </span>
                    </summary>
                    <pre
                      className="mono"
                      style={{
                        marginTop: "10px",
                        padding: "10px",
                        borderRadius: "6px",
                        background: "var(--bg-card)",
                        fontSize: "11px",
                        overflowX: "auto",
                      }}
                    >
                      {JSON.stringify(step.raw_observation, null, 2)}
                    </pre>
                  </details>
                ))}
              </div>
            </div>

            <div>
              <div
                className="panel-title"
                style={{ fontSize: "13px", marginBottom: "8px" }}
              >
                Suggested Remediations
              </div>
              <ul style={{ margin: 0, paddingLeft: "20px", display: "grid", gap: "6px", fontSize: "13px" }}>
                {activeReport.suggested_remediations.map((rem, idx) => (
                  <li key={idx}>{rem}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}

      {/* Persisted Triage History */}
      <div className="panel">
        <div className="panel-header">
          <div>
            <div className="panel-title">Recent Incident Triage History</div>
            <div className="panel-subtitle">
              Persisted OPS-201 Post-Mortem reports ({reports.length} stored)
            </div>
          </div>
        </div>
        {reports.length === 0 ? (
          <div style={{ padding: "0 20px 20px", fontSize: "13px", color: "var(--text-secondary)" }}>
            No triage reports yet. Click <strong>Triage Now</strong> on any connected device above.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Incident ID</th>
                  <th>Mode</th>
                  <th>Target IP</th>
                  <th>Root Cause</th>
                  <th>Confidence</th>
                  <th>Title</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {reports.map((item) => (
                  <tr key={item.id}>
                    <td className="mono">{item.incident_id}</td>
                    <td>
                      <span className={`status-badge ${item.mode === "live" ? "approved" : "pending"}`}>
                        {item.mode}
                      </span>
                    </td>
                    <td className="mono">{item.target_ip || "local"}</td>
                    <td className="mono" style={{ fontSize: "12px" }}>
                      {item.report.root_cause_category}
                    </td>
                    <td className="mono">
                      {Math.round(item.report.confidence * 100)}%
                    </td>
                    <td>{item.title}</td>
                    <td>
                      <button
                        type="button"
                        className="secondary-button small"
                        onClick={() => setSelectedRecord(item)}
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
