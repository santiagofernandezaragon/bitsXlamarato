import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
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
    <nav className="bg-white border-b px-4 py-2 flex justify-end items-center gap-3 text-sm">
      <span className="text-gray-600">{username} ({ROLE_TEXT[role ?? ""] ?? role})</span>
      <button onClick={logout} className="px-3 py-1 border rounded hover:bg-gray-100">Tancar sessió</button>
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
