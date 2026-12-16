import Link from "next/link";
import { timeAgo, type Event } from "@/lib/api";

export default function HistoryTable({ events, showApp = false }: { events: Event[]; showApp?: boolean }) {
  if (!events.length) return <div className="glass empty"><h3>No events yet</h3></div>;
  return (
    <div className="table-wrap"><table>
      <thead><tr><th>when</th>{showApp && <th>app</th>}<th>action</th><th>result</th><th>by</th><th>details</th></tr></thead>
      <tbody>{events.map((e) => (
        <tr key={e.id}><td className="mono muted" title={new Date(e.created_at).toLocaleString()}>{timeAgo(e.created_at)}</td>
          {showApp && <td>{e.deployment_id ? <Link href={`/deployments/${e.deployment_id}`} style={{ textDecoration: "underline", textDecorationColor: "var(--line2)" }}>{e.deployment_name}</Link> : <span className="muted">{e.deployment_name} (deleted)</span>}</td>}
          <td className="act">{e.action}</td><td><span className={`badge ${e.status}`}><i />{e.status}</span></td><td>{e.username}</td><td className="muted" style={{ maxWidth: 360, overflowWrap: "anywhere" }}>{e.message || "—"}</td></tr>))}
      </tbody></table></div>
  );
}
