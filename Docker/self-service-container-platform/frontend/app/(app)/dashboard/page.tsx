"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useState } from "react";
import Tilt from "@/components/Tilt";
import { StatusBadge, Alert } from "@/components/ui";
import { can, api, fmtBytes, timeAgo, type Deployment, type Overview } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";

const Scene3D = dynamic(() => import("@/components/Scene3D"), { ssr: false });

export default function Dashboard() {
  const { user } = useAuth();
  const deps = useApi<Deployment[]>("/deployments", 4000);
  const ov = useApi<Overview>("/overview", 5000);
  const [filter, setFilter] = useState("all");
  const [error, setError] = useState("");
  const list = (deps.data || []).filter((d) => filter === "all" || d.status === filter);

  async function act(d: Deployment, a: "start" | "stop" | "restart", e: React.MouseEvent) {
    e.preventDefault(); e.stopPropagation(); setError("");
    try { await api(`/deployments/${d.id}/${a}`, { method: "POST" }); deps.reload(); ov.reload(); } catch (err: any) { setError(err.message); }
  }

  const o = ov.data;
  return (
    <>
      <section className="hero">
        <Scene3D />
        <div className="hero-copy">
          <span className="eyebrow"><span className={`dot ${o?.docker_ok ? "ok" : ""}`} /> {o ? (o.docker_ok ? "Docker engine connected" : "Docker engine unreachable") : "Connecting…"}</span>
          <h1>Your fleet, <span className="accent">in orbit.</span></h1>
          <p>Deploy from a template in seconds, watch live logs and resource usage, and keep a clean history of everything that changed.</p>
          <div className="row">
            {can.deploy(user?.role) && <Link href="/deployments/new" className="btn btn-primary">New deployment →</Link>}
            <Link href="/templates" className="btn btn-ghost">Browse templates</Link>
          </div>
        </div>
      </section>

      <section className="stats" aria-label="Summary">
        <Tilt className="glass stat hot"><small>total deployments</small><b>{o?.total ?? "–"}</b><span>{o ? `${o.deploying} deploying` : ""}</span></Tilt>
        <Tilt className="glass stat"><small>running</small><b>{o?.running ?? "–"}</b><span>{o ? `${o.stopped} stopped · ${o.failed} failed` : ""}</span></Tilt>
        <Tilt className="glass stat"><small>cpu in use</small><b>{o ? `${o.cpu_percent.toFixed(1)}%` : "–"}</b><span>sum across running apps</span></Tilt>
        <Tilt className="glass stat"><small>memory in use</small><b>{o ? fmtBytes(o.memory_bytes) : "–"}</b><span>sum across running apps</span></Tilt>
      </section>

      <div className="section-title">
        <h2>Deployments</h2>
        <div className="tabs" style={{ margin: 0 }}>
          {["all", "running", "stopped", "failed"].map((f) => <button key={f} className={filter === f ? "on" : ""} onClick={() => setFilter(f)}>{f}</button>)}
        </div>
      </div>
      <Alert>{error || deps.error}</Alert>

      {!deps.loading && list.length === 0 ? (
        <div className="glass empty"><h3>{deps.data?.length ? "Nothing matches this filter" : "No deployments yet"}</h3>
          {can.deploy(user?.role) ? <p>Pick a template and your first app is live in under a minute.</p> : <p>Viewers can browse deployments created by others.</p>}
          {can.deploy(user?.role) && !deps.data?.length && <Link href="/deployments/new" className="btn btn-primary" style={{ marginTop: 14 }}>Deploy your first app</Link>}
        </div>
      ) : (
        <div className="grid">
          {list.map((d) => (
            <Tilt key={d.id} as={Link} href={`/deployments/${d.id}`} className="glass dep-card">
              <div className="dep-top"><StatusBadge status={d.status} />
                {d.can_manage && (
                  <span className="row" style={{ gap: 6 }}>
                    {d.status === "running" ? <button className="btn btn-ghost btn-sm" onClick={(e) => act(d, "stop", e)}>Stop</button>
                      : d.status !== "deploying" && <button className="btn btn-primary btn-sm" onClick={(e) => act(d, "start", e)}>Start</button>}
                    {d.status !== "deploying" && <button className="btn btn-ghost btn-sm btn-icon" title="Restart" aria-label="Restart" onClick={(e) => act(d, "restart", e)}>↻</button>}
                  </span>)}
              </div>
              <h3>{d.name}</h3>
              <div className="img">{d.image}</div>
              {d.error && d.status === "failed" && <div className="mono" style={{ color: "var(--bad)", fontSize: 12, marginTop: 10 }}>{d.error.slice(0, 90)}</div>}
              <div className="dep-meta">
                <div>port<b>{d.host_port ?? "—"}</b></div><div>owner<b>{d.owner_name}</b></div><div>created<b>{timeAgo(d.created_at)}</b></div>
              </div>
            </Tilt>
          ))}
        </div>
      )}
    </>
  );
}
