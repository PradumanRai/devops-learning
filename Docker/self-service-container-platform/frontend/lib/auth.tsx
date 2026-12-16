"use client";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, clearToken, getToken, setToken, type User } from "./api";

type Ctx = { user: User | null; loading: boolean; login: (u: string, p: string) => Promise<void>; logout: () => void };
const AuthCtx = createContext<Ctx>(null as any);
export const useAuth = () => useContext(AuthCtx);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();

  useEffect(() => {
    if (!getToken()) { setLoading(false); return; }
    api<User>("/auth/me").then(setUser).catch(() => clearToken()).finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const { access_token } = await api("/auth/login", { method: "POST", body: { username, password } });
    setToken(access_token);
    setUser(await api<User>("/auth/me"));
  }, []);

  const logout = useCallback(() => { clearToken(); setUser(null); router.replace("/login"); }, [router]);
  return <AuthCtx.Provider value={{ user, loading, login, logout }}>{children}</AuthCtx.Provider>;
}
