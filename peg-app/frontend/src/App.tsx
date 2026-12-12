import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import Login from "./screens/Login";
import PatientList from "./screens/PatientList";
import PatientDetail from "./screens/PatientDetail";
import VisitForm from "./screens/VisitForm";
import FeedbackPanel from "./screens/FeedbackPanel";
import PatientHome from "./screens/PatientHome";

function Guard({ children }: { children: React.ReactNode }) {
  const { role, ready } = useAuth();
  if (!ready) return <p className="p-8 text-center">Carregant…</p>;
  if (!role) return <Navigate to="/login" replace />;
  return <>{children}</>;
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
