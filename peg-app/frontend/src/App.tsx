import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import Login from "./screens/Login";
import PatientList from "./screens/PatientList";
import PatientDetail from "./screens/PatientDetail";
import VisitForm from "./screens/VisitForm";
import FeedbackPanel from "./screens/FeedbackPanel";

function Guard({ children }: { children: React.ReactNode }) {
  const { role, ready } = useAuth();
  if (!ready) return <p className="p-8 text-center">Carregant…</p>;
  if (!role) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/" element={<Guard><PatientList /></Guard>} />
          <Route path="/patients/:id" element={<Guard><PatientDetail /></Guard>} />
          <Route path="/patients/:id/visit" element={<Guard><VisitForm /></Guard>} />
          <Route path="/feedback" element={<Guard><FeedbackPanel /></Guard>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
