import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { apiClient, getToken } from "./api";

interface AuthCtx { role: string | null; username: string | null; ready: boolean; logout: () => void }
const Ctx = createContext<AuthCtx>({ role: null, username: null, ready: false, logout: () => {} });

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<{ role: string; username: string } | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!getToken()) { setReady(true); return; }
    apiClient.me().then(setMe).catch(() => setMe(null)).finally(() => setReady(true));
  }, []);
  return (
    <Ctx.Provider value={{ role: me?.role ?? null, username: me?.username ?? null, ready,
                           logout: () => { apiClient.logout(); setMe(null); } }}>
      {children}
    </Ctx.Provider>
  );
}

export const useAuth = () => useContext(Ctx);
