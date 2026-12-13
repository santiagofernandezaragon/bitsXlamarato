import { useEffect, useRef } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import { BotoVisualitzacio, VisualitzacioProvider } from "./visualitzacio";
import Login from "./screens/Login";
import Register from "./screens/Register";
import PatientList from "./screens/PatientList";
import PatientDetail from "./screens/PatientDetail";
import VisitForm from "./screens/VisitForm";
import FeedbackPanel from "./screens/FeedbackPanel";
import PatientHome from "./screens/PatientHome";
import HospitalData from "./screens/HospitalData";

const ROLE_TEXT: Record<string, string> = { admin: "administrador", doctor: "metge", patient: "pacient" };

/** Barra de sessió, comuna a totes les pantalles: qui ha entrat i com sortir. */
function SessionBar() {
  const { username, role, logout } = useAuth();
  return (
    <nav className="sobre-carmi bg-carmi text-white">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3 sm:px-8">
        <Link to="/" className="text-xl font-bold">PEG-ALS</Link>
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <span>{username} ({ROLE_TEXT[role ?? ""] ?? role})</span>
          <BotoVisualitzacio className="btn-barra" />
          <button onClick={logout} className="btn-barra">Tancar sessió</button>
        </div>
      </div>
    </nav>
  );
}

/** En canviar de pantalla, porta-hi el focus: si no, un lector de pantalla no se n'assabenta. */
function Contingut({ children }: { children: React.ReactNode }) {
  const { pathname } = useLocation();
  const ref = useRef<HTMLDivElement>(null);
  const anterior = useRef(pathname);
  useEffect(() => {
    if (anterior.current !== pathname) ref.current?.focus();
    anterior.current = pathname;
  }, [pathname]);
  return <div id="contingut" ref={ref} tabIndex={-1} className="!outline-none">{children}</div>;
}

function Guard({ children }: { children: React.ReactNode }) {
  const { role, ready } = useAuth();
  if (!ready) return <p className="p-8 text-center">Carregant…</p>;
  if (!role) return <Navigate to="/login" replace />;
  return (
    <>
      <a href="#contingut" className="sr-only focus:not-sr-only focus:block focus:p-4 focus:font-bold">Salta al contingut</a>
      <SessionBar />
      <Contingut>{children}</Contingut>
    </>
  );
}

/** El pacient entra a la seva home; el metge a la llista (punt 8). */
function Home() {
  const { role } = useAuth();
  return role === "patient" ? <PatientHome /> : <PatientList />;
}

export default function App() {
  return (
    <VisualitzacioProvider>
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/registre" element={<Register />} />
          <Route path="/" element={<Guard><Home /></Guard>} />
          <Route path="/patients/:id" element={<Guard><PatientDetail /></Guard>} />
          <Route path="/patients/:id/visit" element={<Guard><VisitForm /></Guard>} />
          <Route path="/feedback" element={<Guard><FeedbackPanel /></Guard>} />
          <Route path="/hospital" element={<Guard><HospitalData /></Guard>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
    </VisualitzacioProvider>
  );
}
