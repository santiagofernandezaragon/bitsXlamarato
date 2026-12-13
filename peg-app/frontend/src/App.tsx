import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import Login from "./screens/Login";
import Register from "./screens/Register";
import PatientList from "./screens/PatientList";
import PatientDetail from "./screens/PatientDetail";
import VisitForm from "./screens/VisitForm";
import FeedbackPanel from "./screens/FeedbackPanel";
import PatientHome from "./screens/PatientHome";

const ROLE_TEXT: Record<string, string> = { admin: "administrador", doctor: "metge", patient: "pacient" };

/** Barra de sessió, comuna a totes les pantalles: qui ha entrat i com sortir. */
function SessionBar() {
  const { username, role, logout } = useAuth();
  return (
    <nav className="sobre-carmi bg-carmi text-white">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3 sm:px-8">
        <Link to="/" className="text-xl font-bold">PEG-ALS</Link>
        <div className="flex items-center gap-4 text-sm">
          <span>{username} ({ROLE_TEXT[role ?? ""] ?? role})</span>
          <button onClick={logout} className="rounded border border-white/60 px-3 py-1.5 font-semibold hover:bg-white hover:text-carmi">Tancar sessió</button>
        </div>
      </div>
    </nav>
  );
}

function Guard({ children }: { children: React.ReactNode }) {
  const { role, ready } = useAuth();
  if (!ready) return <p className="p-8 text-center">Carregant…</p>;
  if (!role) return <Navigate to="/login" replace />;
  return <><SessionBar />{children}</>;
}

/** El pacient entra a la seva home; el metge a la llista (punt 8). */
function Home() {
  const { role } = useAuth();
  return role === "patient" ? <PatientHome /> : <PatientList />;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/registre" element={<Register />} />
          <Route path="/" element={<Guard><Home /></Guard>} />
          <Route path="/patients/:id" element={<Guard><PatientDetail /></Guard>} />
          <Route path="/patients/:id/visit" element={<Guard><VisitForm /></Guard>} />
          <Route path="/feedback" element={<Guard><FeedbackPanel /></Guard>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
