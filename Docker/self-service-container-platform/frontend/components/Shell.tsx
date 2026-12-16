"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { useAuth } from "@/lib/auth";

export const Logo = () => (
  <span className="brand-mark"><svg viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d="M12 2l9 5v10l-9 5-9-5V7z" /><path d="M12 12l9-5M12 12v10M12 12L3 7" /></svg></span>
);

export default function Shell({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const path = usePathname();
  const router = useRouter();
  useEffect(() => { if (!loading && !user) router.replace("/login"); }, [loading, user, router]);
  if (loading || !user) return <div className="center-screen"><span className="spinner" /></div>;

  const links = [
    ["/dashboard", "Dashboard"], ["/deployments/new", "Deploy"], ["/templates", "Templates"], ["/history", "History"],
    ...(user.role === "admin" ? [["/admin", "Users"]] : []),
  ];
  return (
    <>
      <header className="nav">
        <nav className="nav-pill" aria-label="Main">
          <Link href="/dashboard" className="brand"><Logo /><span>Container Platform</span></Link>
          {links.map(([href, label]) => (
            <Link key={href} href={href} className={`link ${path === href || (href !== "/dashboard" && path.startsWith(href) && href !== "/deployments/new") ? "on" : ""}`}>{label}</Link>
          ))}
        </nav>
        <div className="nav-right">
          <div className="user-chip">
            <span className="uname">{user.username}</span><span className={`role ${user.role}`}>{user.role}</span>
            <button className="btn btn-ghost btn-sm" onClick={logout}>Sign out</button>
          </div>
        </div>
      </header>
      <main className="page">{children}</main>
    </>
  );
}
