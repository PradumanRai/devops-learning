import { useEffect, useState } from "react";

// Injected at build time (see docker-compose build args)
const API = import.meta.env.VITE_API_URL || "";

export default function App() {
  const [tasks, setTasks] = useState([]);
  const [source, setSource] = useState("");
  const [stats, setStats] = useState(null);
  const [title, setTitle] = useState("");
  const [error, setError] = useState("");

  async function request(path, options) {
    const res = await fetch(`${API}${path}`, options);
    if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
    return res.json();
  }

  async function loadTasks() {
    try {
      const data = await request("/api/tasks");
      setTasks(data.tasks);
      setSource(data.source);
      setError("");
    } catch (e) {
      setError(`Cannot reach the API at ${API} (${e.message})`);
    }
  }

  useEffect(() => {
    loadTasks();
    request("/api/stats").then(setStats).catch(() => {});
  }, []);

  async function addTask(e) {
    e.preventDefault();
    if (!title.trim()) return;
    await request("/api/tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    });
    setTitle("");
    loadTasks();
  }

  async function toggle(id) {
    await request(`/api/tasks/${id}/toggle`, { method: "PATCH" });
    loadTasks();
  }

  async function remove(id) {
    await request(`/api/tasks/${id}`, { method: "DELETE" });
    loadTasks();
  }

  return (
    <main>
      <h1>Tasks</h1>
      <p className="sub">React → FastAPI → Redis cache → PostgreSQL</p>

      {stats && (
        <p className="stats">
          Page visits (Redis counter): <b>{stats.visits}</b> · Tasks in DB: <b>{stats.total_tasks}</b>
        </p>
      )}

      {error && <p className="error">{error}</p>}

      <form onSubmit={addTask}>
        <input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="What needs doing?"
          maxLength={200}
        />
        <button type="submit">Add</button>
      </form>

      {source && (
        <p className="source">
          Last list served from: <span className={`badge ${source}`}>{source}</span>
          <button className="link" onClick={loadTasks}>refresh</button>
        </p>
      )}

      <ul>
        {tasks.map((t) => (
          <li key={t.id} className={t.done ? "done" : ""}>
            <label>
              <input type="checkbox" checked={t.done} onChange={() => toggle(t.id)} />
              <span>{t.title}</span>
            </label>
            <button className="del" onClick={() => remove(t.id)} aria-label="Delete">×</button>
          </li>
        ))}
        {tasks.length === 0 && !error && <li className="empty">No tasks yet.</li>}
      </ul>
    </main>
  );
}
