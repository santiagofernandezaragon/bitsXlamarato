import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { apiClient, getToken } from "./api";

interface AuthCtx {
  role: string | null; username: string | null; ready: boolean;
  login: (username: string, password: string) => Promise<void>;
  register: (username: string, password: string) => Promise<void>; logout: () => void;
}
const Ctx = createContext<AuthCtx>({ role: null, username: null, ready: false, login: async () => {}, register: async () => {}, logout: () => {} });

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<{ role: string; username: string } | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!getToken()) { setReady(true); return; }
    apiClient.me().then(setMe).catch(() => setMe(null)).finally(() => setReady(true));
  }, []);
  // Desa el token i carrega l'usuari: sense això, l'app no sap que s'ha entrat fins a recarregar
  async function login(username: string, password: string) {
    apiClient.logout();
    await apiClient.login(username, password);
    setMe(await apiClient.me());
  }
  /** Registre del pacient: crea el compte i hi entra directament. */
  async function register(username: string, password: string) {
    apiClient.logout();
    await apiClient.register(username, password);
    setMe(await apiClient.me());
  }
  return (
    <Ctx.Provider value={{ role: me?.role ?? null, username: me?.username ?? null, ready, login, register,
                           logout: () => { apiClient.logout(); setMe(null); } }}>
      {children}
    </Ctx.Provider>
  );
}

export const useAuth = () => useContext(Ctx);
