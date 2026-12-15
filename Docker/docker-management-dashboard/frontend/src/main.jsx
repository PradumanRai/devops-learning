import React, { useCallback, useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

function App() {
  const [token, setToken] = useState(localStorage.getItem("ddkey") || "");
  const [entry, setEntry] = useState("");
  const [containers, setContainers] = useState([]);
  const [images, setImages] = useState([]);
  const [stats, setStats] = useState({});
  const [tab, setTab] = useState("containers");
  const [logs, setLogs] = useState(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [busy, setBusy] = useState({});
  const [lastUpdated, setLastUpdated] = useState(null);
  const [loading, setLoading] = useState(false);

  const api = useCallback(async (path, options = {}) => {
    const response = await fetch(`/api${path}`, {
      ...options,
      headers: {
        ...(options.headers || {}),
        Authorization: `Bearer ${token}`,
      },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || response.statusText || "Request failed");
    return data;
  }, [token]);

  const refresh = useCallback(async (showLoading = false) => {
    if (!token) return;
    if (showLoading) setLoading(true);
    try {
      const [containerData, imageData] = await Promise.all([
        api("/containers?all=true"),
        api("/images"),
      ]);
      setContainers(Array.isArray(containerData) ? containerData : []);
      setImages(Array.isArray(imageData) ? imageData : []);

      const running = (Array.isArray(containerData) ? containerData : []).filter(
        (container) => container.status === "running"
      );
      const statPairs = await Promise.all(
        running.map(async (container) => [
          container.id,
          await api(`/containers/${container.id}/stats`).catch(() => null),
        ])
      );
      setStats(Object.fromEntries(statPairs.filter(([, value]) => value)));
      setLastUpdated(new Date());
      setError("");
    } catch (err) {
      setError(err.message || "Unable to refresh Docker data");
    } finally {
      if (showLoading) setLoading(false);
    }
  }, [api, token]);

  useEffect(() => {
    if (!token) return undefined;
    refresh();
    const timer = window.setInterval(() => refresh(), 6000);
    return () => window.clearInterval(timer);
  }, [refresh, token]);

  const connect = (event) => {
    event.preventDefault();
    const cleanKey = entry.trim();
    if (!cleanKey) return;
    localStorage.setItem("ddkey", cleanKey);
    setToken(cleanKey);
    setEntry("");
  };

  const disconnect = () => {
    localStorage.removeItem("ddkey");
    setToken("");
    setContainers([]);
    setImages([]);
    setStats({});
    setError("");
  };

  const act = async (id, action) => {
    setBusy((current) => ({ ...current, [id]: action }));
    try {
      await api(`/containers/${id}/${action}`, { method: "POST" });
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy((current) => {
        const next = { ...current };
        delete next[id];
        return next;
      });
    }
  };

  const showLogs = async (container) => {
    try {
      setLogs(await api(`/containers/${container.id}/logs?tail=200`));
    } catch (err) {
      setError(err.message);
    }
  };

  const removeImage = async (image) => {
    const label = image.tags?.join(", ") || image.id;
    if (!window.confirm(`Remove image ${label}?`)) return;
    setBusy((current) => ({ ...current, [image.full_id]: "remove" }));
    try {
      await api(`/images/${encodeURIComponent(image.id)}`, { method: "DELETE" });
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy((current) => {
        const next = { ...current };
        delete next[image.full_id];
        return next;
      });
    }
  };

  const formatBytes = (bytes) => {
    if (bytes == null || Number.isNaN(Number(bytes))) return "—";
    const value = Number(bytes);
    if (value < 1024 * 1024) return `${(value / 1024).toFixed(0)} KB`;
    return `${(value / (1024 * 1024)).toFixed(1)} MB`;
  };

  const formatTime = (date) => date
    ? date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
    : "Waiting for data";

  const runningCount = containers.filter((container) => container.status === "running").length;
  const stoppedCount = containers.length - runningCount;

  const filteredContainers = useMemo(() => containers.filter((container) => {
    const matchesQuery = `${container.name} ${container.image} ${container.id}`
      .toLowerCase().includes(query.toLowerCase());
    const matchesFilter = filter === "all"
      || (filter === "running" && container.status === "running")
      || (filter === "stopped" && container.status !== "running");
    return matchesQuery && matchesFilter;
  }), [containers, filter, query]);

  const memoryPercent = (stat) => {
    if (!stat?.memory_limit) return 0;
    return Math.min(100, Math.max(0, (stat.memory_usage / stat.memory_limit) * 100));
  };

  const Logo = ({ size = "" }) => (
    <span className={`logo-cube ${size}`} aria-hidden="true">
      <svg viewBox="0 0 24 24" width="55%" height="55%" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round"><path d="M5 5l7 7-7 7" /><path d="M13 5l7 7-7 7" /></svg>
    </span>
  );

  const Aurora = () => (
    <div className="aurora" aria-hidden="true">
      <i className="streak s1" /><i className="streak s2" /><i className="streak s3" /><i className="glow" /><i className="grid" />
    </div>
  );

  if (!token) {
    return (
      <main className="login-page">
        <Aurora />
        <section className="login-card">
          <Logo size="lg" />
          <p className="eyebrow"><span className="live-dot" /> container operations</p>
          <h1>Your containers, <em>under control.</em></h1>
          <p className="muted-copy">Connect to your Docker Engine and manage every container and image from one calm, fast dashboard.</p>
          <form onSubmit={connect} className="connect-form">
            <label htmlFor="dashboard-key">Dashboard API key</label>
            <input id="dashboard-key" type="password" value={entry} onChange={(event) => setEntry(event.target.value)} placeholder="Paste your API key" required autoFocus />
            <button className="btn btn-lime btn-wide" type="submit">Connect to Engine <span aria-hidden="true">→</span></button>
          </form>
          <p className="security-note"><span className="live-dot" /> Your key is stored in this browser only.</p>
        </section>
        <footer className="login-footer">Docker Command Center · private lab environment</footer>
      </main>
    );
  }

  return (
    <main className="app-shell">
      <Aurora />

      <header className="topbar">
        <div className="brand-lockup">
          <Logo />
          <span className="brand-name">Command Center</span>
        </div>
        <nav className="topnav" aria-label="Sections">
          <button className={tab === "containers" ? "on" : ""} onClick={() => setTab("containers")}>Containers</button>
          <button className={tab === "images" ? "on" : ""} onClick={() => setTab("images")}>Images</button>
        </nav>
        <div className="topbar-right">
          <span className={error ? "sys-pill warn" : "sys-pill"}><span className="live-dot" /> {error ? "attention needed" : "engine connected"}</span>
          <button className="btn btn-lime btn-sm" onClick={disconnect}>Disconnect</button>
        </div>
      </header>

      <section className="hero">
        <p className="eyebrow"><span className="live-dot" /> live · refreshes every 6s</p>
        <h1>Infrastructure, <em>at a glance.</em></h1>
        <p className="hero-description">Monitor workloads, watch resource usage, and control your Docker host without leaving this page.</p>
      </section>

      <section className="metrics-grid" aria-label="Docker summary">
        <article className="metric-card metric-primary">
          <div className="metric-top"><span>Total containers</span><span className="metric-symbol">▤</span></div>
          <div className="metric-value">{String(containers.length).padStart(2, "0")}</div>
          <div className="metric-foot">Across this Docker host</div>
        </article>
        <article className="metric-card">
          <div className="metric-top"><span>Running</span><span className="status-pill"><span className="live-dot" /> active</span></div>
          <div className="metric-value">{String(runningCount).padStart(2, "0")}</div>
          <div className="metric-bar"><i style={{ width: `${containers.length ? (runningCount / containers.length) * 100 : 0}%` }} /></div>
          <div className="metric-foot">{containers.length ? `${Math.round((runningCount / containers.length) * 100)}% of containers online` : "No containers detected"}</div>
        </article>
        <article className="metric-card">
          <div className="metric-top"><span>Local images</span><span className="metric-symbol">◈</span></div>
          <div className="metric-value">{String(images.length).padStart(2, "0")}</div>
          <div className="metric-foot">{stoppedCount} stopped container{stoppedCount === 1 ? "" : "s"}</div>
        </article>
      </section>

      {error && <div className="error-banner" role="alert"><span>!</span><div><b>Operation needs attention</b><p>{error}</p></div><button onClick={() => setError("")} aria-label="Dismiss error">×</button></div>}

      <section className="workspace-panel">
        <div className="workspace-heading">
          <div><p className="eyebrow">manage your resources</p><h2>Docker <em>resources</em></h2></div>
          <div className="workspace-tools">
            <span className="updated-time">updated {formatTime(lastUpdated)}</span>
            <button className="btn btn-lime refresh-button" onClick={() => refresh(true)} disabled={loading}>{loading ? <span className="spinner" /> : "↻"} {loading ? "Refreshing" : "Refresh"}</button>
          </div>
        </div>

        <div className="tabs-row">
          <div className="tabs" role="tablist" aria-label="Docker resource type">
            <button role="tab" aria-selected={tab === "containers"} className={tab === "containers" ? "tab active" : "tab"} onClick={() => setTab("containers")}>Containers <span>{containers.length}</span></button>
            <button role="tab" aria-selected={tab === "images"} className={tab === "images" ? "tab active" : "tab"} onClick={() => setTab("images")}>Images <span>{images.length}</span></button>
          </div>
          <div className="host-tag"><span className="live-dot" /> local docker host</div>
        </div>

        {tab === "containers" ? (
          <>
            <div className="table-toolbar">
              <div className="filter-group">
                {[["all", "All", containers.length], ["running", "Running", runningCount], ["stopped", "Stopped", stoppedCount]].map(([value, label, count]) => (
                  <button key={value} className={filter === value ? "filter-chip selected" : "filter-chip"} onClick={() => setFilter(value)}>{label} <b>{count}</b></button>
                ))}
              </div>
              <div className="search-box"><span aria-hidden="true">⌕</span><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search containers…" aria-label="Search containers" /></div>
            </div>
            <div className="table-wrap">
              <table className="resource-table">
                <thead><tr><th>Container</th><th>Image</th><th>Status</th><th>CPU</th><th>Memory</th><th className="actions-heading">Actions</th></tr></thead>
                <tbody>
                  {filteredContainers.map((container) => {
                    const stat = stats[container.id];
                    const isRunning = container.status === "running";
                    const memory = memoryPercent(stat);
                    const hot = memory > 80;
                    return <tr key={container.id}>
                      <td><div className="container-identity"><span className={isRunning ? "container-icon is-running" : "container-icon"}>▦</span><div><b>{container.name}</b><small>{container.id}</small></div></div></td>
                      <td><span className="image-name">{container.image}</span></td>
                      <td><span className={isRunning ? "state-badge running" : "state-badge stopped"}><i />{container.status}</span></td>
                      <td><span className="usage-number">{stat?.cpu_percent != null ? `${Number(stat.cpu_percent).toFixed(2)}%` : "—"}</span></td>
                      <td><div className="memory-cell"><div className="memory-label"><b>{stat ? formatBytes(stat.memory_usage) : "—"}</b><span>{stat ? formatBytes(stat.memory_limit) : ""}</span></div><div className={hot ? "usage-track hot" : "usage-track"}><i style={{ width: `${memory}%` }} /></div></div></td>
                      <td><div className="row-actions">
                        {isRunning
                          ? <button className="action-button action-stop" disabled={!!busy[container.id]} onClick={() => act(container.id, "stop")}>{busy[container.id] === "stop" ? "…" : "Stop"}</button>
                          : <button className="action-button action-start" disabled={!!busy[container.id]} onClick={() => act(container.id, "start")}>{busy[container.id] === "start" ? "…" : "Start"}</button>}
                        <button className="action-button action-outline" title="Restart" aria-label="Restart" disabled={!!busy[container.id]} onClick={() => act(container.id, "restart")}>↻</button>
                        <button className="action-button action-outline" onClick={() => showLogs(container)}>Logs</button>
                      </div></td>
                    </tr>;
                  })}
                </tbody>
              </table>
              {!filteredContainers.length && <div className="empty-state"><span>▤</span><b>No containers match this view</b><p>Try changing the filter or search term.</p></div>}
            </div>
          </>
        ) : (
          <div className="images-grid">
            {images.map((image) => <article className="image-card" key={image.full_id}>
              <div className="image-card-top"><div className="image-cube">▦</div><span className="image-size">{formatBytes(image.size)}</span></div>
              <b className="image-tag">{image.tags?.length ? image.tags.join(", ") : "<none>:<none>"}</b>
              <small className="image-id">{image.id}</small>
              <button className="btn btn-ghost image-remove" disabled={busy[image.full_id] === "remove"} onClick={() => removeImage(image)}>{busy[image.full_id] === "remove" ? "Removing…" : "Remove image"}</button>
            </article>)}
            {!images.length && <div className="empty-state"><span>◈</span><b>No local images found</b><p>Images will appear here when available on this Docker host.</p></div>}
          </div>
        )}
      </section>

      <footer className="app-footer"><span>Docker Command Center · private lab</span><span><i className="live-dot" /> engine connected · data refreshes every 6 seconds</span></footer>

      {logs && <div className="modal-backdrop" onClick={() => setLogs(null)}><section className="logs-modal" role="dialog" aria-modal="true" onClick={(event) => event.stopPropagation()}>
        <div className="modal-heading"><div><p className="eyebrow">container output</p><h2>{logs.name || "Container logs"}</h2></div><button className="close-button" onClick={() => setLogs(null)} aria-label="Close logs">×</button></div>
        <pre>{logs.logs || "(No logs returned)"}</pre>
        <div className="modal-footer"><span>last 200 lines</span><button className="btn btn-lime" onClick={() => setLogs(null)}>Close logs</button></div>
      </section></div>}
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
