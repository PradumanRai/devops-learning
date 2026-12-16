"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { AreaChart, cpuSeries, memSeries } from "@/components/Charts";
import HistoryTable from "@/components/HistoryTable";
import LiveLogs from "@/components/LiveLogs";
import { Alert, StatusBadge } from "@/components/ui";
import { api, fmtBytes, timeAgo, type Deployment, type Event, type Stats } from "@/lib/api";
import { useApi } from "@/lib/hooks";

const StatusCube = dynamic(() => import("@/components/StatusCube"), { ssr: false, loading: () => <div style={{ width: 150, height: 150 }} /> });
type Tab = "overview" | "logs" | "metrics" | "history";

export default function DeploymentPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const dep = useApi<Deployment>(`/deployments/${id}`, 3000);
  const stats = useApi<Stats>(`/deployments/${id}/stats?points=60`, 5000);
  const events = useApi<Event[]>(`/deployments/${id}/history`, 6000);
  const [tab, setTab] = useState<Tab>("overview");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const d = dep.data;

  async function act(a: "start" | "stop" | "restart") {
    setBusy(a); setError("");
    try { await api(`/deployments/${id}/${a}`, { method: "POST" }); await Promise.all([dep.reload(), events.reload()]); }
    catch (e: any) { setError(e.message); } finally { setBusy(""); }
  }
  async function remove() {
    if (!d || !confirm(`Delete "${d.name}"? The container and its data will be removed.`)) return;
    setBusy("delete");
    try { await api(`/deployments/${id}`, { method: "DELETE" }); router.replace("/dashboard"); } catch (e: any) { setError(e.message); setBusy(""); }
  }

  if (dep.error && !d) return <div className="glass empty" style={{ marginTop: 40 }}><h3>Deployment not found</h3><p>{dep.error}</p><Link className="btn btn-ghost" href="/dashboard">Back to dashboard</Link></div>;
  if (!d) return <div className="center-screen" style={{ minHeight: 300 }}><span className="spinner" /></div>;

  const h = stats.data?.history || [];
  const cur = stats.data?.current;
  const memLimit = d.memory_mb * 1024 * 1024;
  const memPct = cur ? Math.min(100, (cur.memory_bytes / memLimit) * 100) : 0;
  const cpuPct = cur ? Math.min(100, (cur.cpu_percent / (d.cpus * 100)) * 100) : 0;

  return (
    <>
      <div className="detail-head">
        <StatusCube status={d.status} />
        <div className="info">
          <Link href="/dashboard" className="muted mono" style={{ fontSize: 12 }}>← deployments</Link>
          <h1 style={{ margin: "8px 0 10px" }}>{d.name}</h1>
          <div className="row"><StatusBadge status={d.status} /><span className="mono muted" style={{ fontSize: 12.5 }}>{d.image}</span>
            {d.url && <a href={d.url} target="_blank" rel="noreferrer" className="btn btn-ghost btn-sm">Open app ↗ <span className="mono">:{d.host_port}</span></a>}</div>
        </div>
        {d.can_manage && (
          <div className="row">
            {d.status === "running"
              ? <button className="btn btn-ghost" disabled={!!busy} onClick={() => act("stop")}>{busy === "stop" ? <span className="spinner" /> : "Stop"}</button>
              : <button className="btn btn-primary" disabled={!!busy || d.status === "deploying"} onClick={() => act("start")}>{busy === "start" ? <span className="spinner" /> : "Start"}</button>}
            <button className="btn btn-ghost" disabled={!!busy || d.status === "deploying"} onClick={() => act("restart")}>{busy === "restart" ? <span className="spinner" /> : "Restart"}</button>
            <button className="btn btn-danger" disabled={!!busy} onClick={remove}>Delete</button>
          </div>)}
      </div>

      <Alert>{error}</Alert>
      {d.status === "failed" && d.error && <Alert>Deployment failed: {d.error}</Alert>}
      {d.status === "deploying" && <Alert info>Pulling image and starting the container… this page updates automatically.</Alert>}

      <div className="tabs" role="tablist">
        {(["overview", "logs", "metrics", "history"] as Tab[]).map((t) => <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>{t}</button>)}
      </div>

      {tab === "overview" && (
        <>
          <div className="charts" style={{ marginBottom: 16 }}>
            <div className="glass panel"><h3 className="muted">CPU</h3><div className="big">{cur ? `${cur.cpu_percent.toFixed(1)}%` : "–"}</div>
              <div className="meter"><i style={{ width: `${cpuPct}%` }} /></div><div className="mono dim" style={{ fontSize: 11.5, marginTop: 8 }}>limit {d.cpus} vCPU</div></div>
            <div className="glass panel"><h3 className="muted">Memory</h3><div className="big">{cur ? fmtBytes(cur.memory_bytes) : "–"}</div>
              <div className="meter"><i style={{ width: `${memPct}%` }} /></div><div className="mono dim" style={{ fontSize: 11.5, marginTop: 8 }}>limit {d.memory_mb} MB · {memPct.toFixed(0)}% used</div></div>
          </div>
          <div className="kvlist">
            <div><small>owner</small><b>{d.owner_name}</b></div><div><small>template</small><b>{d.template_slug || "custom image"}</b></div>
            <div><small>published port</small><b>{d.host_port ? `${d.host_port} → ${d.container_port}` : "none"}</b></div><div><small>created</small><b>{timeAgo(d.created_at)}</b></div>
            <div><small>memory limit</small><b>{d.memory_mb} MB</b></div><div><small>cpu limit</small><b>{d.cpus} vCPU</b></div>
            <div style={{ gridColumn: "1/-1" }}><small>environment</small><b className="mono" style={{ fontSize: 12.5 }}>{Object.keys(d.env).length ? Object.keys(d.env).map((k) => `${k}=••••`).join("  ") : "none"}</b></div>
          </div>
        </>)}

      {tab === "logs" && <LiveLogs id={d.id} enabled={d.status === "running"} />}

      {tab === "metrics" && (
        <div className="charts">
          <div className="glass panel"><h3>CPU usage</h3><div className="big">{cur ? `${cur.cpu_percent.toFixed(2)}%` : "–"}</div><AreaChart values={cpuSeries(h)} unit="%" /></div>
          <div className="glass panel"><h3>Memory usage</h3><div className="big">{cur ? fmtBytes(cur.memory_bytes) : "–"}</div><AreaChart values={memSeries(h)} max={d.memory_mb} unit=" MB" color="var(--accent2)" /></div>
          <div className="glass panel"><h3>Network</h3><div className="big mono" style={{ fontSize: 22 }}>↓ {fmtBytes(cur?.net_rx || 0)} &nbsp; ↑ {fmtBytes(cur?.net_tx || 0)}</div>
            <p className="muted" style={{ fontSize: 13 }}>Cumulative since the container started. Long-term history is in Grafana.</p></div>
          {h.length === 0 && <Alert info>{d.status === "running" ? "Collecting samples… the first data point arrives within a few seconds." : "Metrics are only collected while the app is running."}</Alert>}
        </div>)}

      {tab === "history" && <HistoryTable events={events.data || []} />}
    </>
  );
}
