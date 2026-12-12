import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiClient, type Patient, type Summary } from "../api";
import { useAuth } from "../auth";
import Modal from "../components/Modal";
import PatientForm from "../components/PatientForm";
import DoctorForm from "../components/DoctorForm";

const BAND_COLOR: Record<string, string> = {
  low: "bg-green-100 text-green-800", medium: "bg-yellow-100 text-yellow-800", high: "bg-red-100 text-red-800",
};
// Semàfor de la finestra de gastrostomia (model real); si no n'hi ha (mock), la banda de risc
const WINDOW_COLOR: Record<string, string> = {
  oberta: BAND_COLOR.low, "tancant-se": BAND_COLOR.medium, "risc elevat": BAND_COLOR.high,
};

export default function PatientList() {
  const { role } = useAuth();
  const [rows, setRows] = useState<(Patient & { summary?: Summary })[]>([]);
  const [error, setError] = useState("");
  const [showPatient, setShowPatient] = useState(false);
  const [showDoctor, setShowDoctor] = useState(false);
  const [toast, setToast] = useState("");

  const load = () =>
    apiClient.patients()
      .then(async (ps) => {
        const withSummary = await Promise.all(
          ps.map(async (p) => ({ ...p, summary: await apiClient.summary(p.id).catch(() => undefined) })));
        setRows(withSummary);
      })
      .catch((e) => setError(e.message));

  useEffect(() => { load(); }, []);

  return (
    <main className="max-w-4xl mx-auto p-4 sm:p-8">
      <header className="flex flex-wrap items-center justify-between gap-2 mb-6">
        <h1 className="text-2xl font-bold">Pacients</h1>
        <div className="flex gap-2">
          {role === "admin" && (
            <button onClick={() => setShowDoctor(true)} className="px-3 py-2 border rounded hover:bg-gray-100">
              + Nou metge
            </button>
          )}
          <button onClick={() => setShowPatient(true)}
                  className="px-3 py-2 bg-blue-600 text-white rounded hover:bg-blue-700">
            + Nou pacient
          </button>
          <Link to="/feedback" className="px-3 py-2 text-blue-600 hover:underline">Feedback pendent</Link>
        </div>
      </header>
      {toast && <p className="mb-4 text-green-700 bg-green-50 rounded px-3 py-2">{toast}</p>}
      {showPatient && (
        <Modal title="Nou pacient" onClose={() => setShowPatient(false)}>
          <PatientForm onDone={() => { setShowPatient(false); setToast("Pacient creat"); load(); }} />
        </Modal>
      )}
      {showDoctor && (
        <Modal title="Nou metge" onClose={() => setShowDoctor(false)}>
          <DoctorForm onDone={() => { setShowDoctor(false); setToast("Metge creat"); }} />
        </Modal>
      )}
      {error && <p className="text-red-600">{error}</p>}
      <div className="grid gap-4 sm:grid-cols-2">
        {rows.map((p) => {
          const pred = p.summary?.latest_prediction;
          return (
            <Link key={p.id} to={`/patients/${p.id}`}
                  className="bg-white shadow rounded-lg p-4 hover:shadow-md transition block">
              <div className="flex justify-between items-center">
                <span className="font-semibold">{p.code}</span>
                {pred && (pred.window ? (
                  <span className={`px-2 py-1 rounded text-sm ${WINDOW_COLOR[pred.window.label] ?? "bg-gray-100"}`}>
                    {pred.after_event ? "PEG/VNI ja feta" : pred.window.label} · PEG {(pred.prob_peg_6m.value * 100).toFixed(0)}%
                    {pred.competing && ` · VNI ${(pred.competing.p_niv_first * 100).toFixed(0)}%`}
                  </span>
                ) : (
                  <span className={`px-2 py-1 rounded text-sm ${BAND_COLOR[pred.risk_band] ?? "bg-gray-100"}`}>
                    {(pred.prob_peg_6m.value * 100).toFixed(0)}% · {pred.risk_band}
                  </span>
                ))}
              </div>
              <p className="text-sm text-gray-600 mt-1">
                {p.age ?? "?"} anys · {p.sex ?? "?"} · inici {p.onset_site ?? "?"}
              </p>
              {p.summary && (
                <p className="text-xs text-gray-500 mt-1">
                  {p.summary.n_visits} visites · {p.summary.n_entries} entrades
                  {p.summary.feedback_pending > 0 && (
                    <span className="ml-2 text-orange-600">⚠ {p.summary.feedback_pending} feedback pendent</span>
                  )}
                </p>
              )}
            </Link>
          );
        })}
      </div>
    </main>
  );
}
