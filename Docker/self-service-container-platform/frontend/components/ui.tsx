import type { Deployment } from "@/lib/api";

export const StatusBadge = ({ status }: { status: string }) => <span className={`badge ${status}`}><i />{status}</span>;

export const Alert = ({ children, info }: { children: React.ReactNode; info?: boolean }) =>
  children ? <div className={`alert ${info ? "info" : ""}`} role="alert">{children}</div> : null;

const ICONS: Record<string, string> = {
  web: "M12 3a9 9 0 100 18 9 9 0 000-18zM3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z",
  database: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6",
  monitoring: "M3 12h4l3-8 4 16 3-8h4",
  tools: "M14.7 6.3a4 4 0 00-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 005.4-5.4l-2.6 2.6-2.4-.6-.6-2.4z",
  automation: "M4 7h12l-3-3M20 17H8l3 3M4 7l3 3M20 17l-3-3",
  custom: "M12 2l9 5v10l-9 5-9-5V7zM12 12l9-5M12 12v10M12 12L3 7",
};
export const CategoryIcon = ({ category }: { category: string }) => (
  <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="#ff8a3d" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[category] || ICONS.custom} /></svg>
);
