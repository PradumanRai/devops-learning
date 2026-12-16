"use client";
import { useState } from "react";
import { Alert } from "@/components/ui";
import { api, timeAgo, type User } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";

export default function Admin() {
  const { user: me } = useAuth();
  const { data, error, reload } = useApi<User[]>(me?.role === "admin" ? "/users" : null);
  const [err, setErr] = useState("");
  if (me && me.role !== "admin") return <div className="glass empty" style={{ marginTop: 40 }}><h3>Admins only</h3></div>;

  async function patch(u: User, body: Partial<User>) {
    setErr("");
    try { await api(`/users/${u.id}`, { method: "PATCH", body }); reload(); } catch (e: any) { setErr(e.message); }
  }
  return (
    <>
      <div className="head"><div><h1>Users &amp; <span className="accent">roles</span></h1>
        <p><b>admin</b> manages everything · <b>developer</b> deploys and manages own apps · <b>viewer</b> read-only.</p></div></div>
      <Alert>{err || error}</Alert>
      <div className="table-wrap"><table>
        <thead><tr><th>user</th><th>role</th><th>status</th><th>joined</th><th></th></tr></thead>
        <tbody>{data?.map((u) => (
          <tr key={u.id}><td><b>{u.username}</b>{u.id === me?.id && <span className="muted"> (you)</span>}</td>
            <td><select className="input" style={{ height: 36, width: 150 }} value={u.role} disabled={u.id === me?.id} aria-label={`Role for ${u.username}`} onChange={(e) => patch(u, { role: e.target.value as any })}>
              <option>admin</option><option>developer</option><option>viewer</option></select></td>
            <td><span className={`badge ${u.is_active ? "running" : "failed"}`}><i />{u.is_active ? "active" : "disabled"}</span></td>
            <td className="muted mono">{timeAgo(u.created_at)}</td>
            <td style={{ textAlign: "right" }}>{u.id !== me?.id && <button className="btn btn-ghost btn-sm" onClick={() => patch(u, { is_active: !u.is_active })}>{u.is_active ? "Disable" : "Enable"}</button>}</td></tr>))}
        </tbody></table></div>
    </>
  );
}
