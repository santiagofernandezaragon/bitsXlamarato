import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiClient, type Patient, type Summary } from "../api";
import { useAuth } from "../auth";
import Modal from "../components/Modal";
import PatientForm from "../components/PatientForm";
import DoctorForm from "../components/DoctorForm";
import FirstEventBar from "../components/FirstEventBar";
import Semafor from "../components/Semafor";

const WINDOW_TEXT: Record<string, string> = {
  oberta: "Finestra oberta", "tancant-se": "La finestra es tanca", "risc elevat": "Risc elevat",
  // sense finestra (mock): banda de risc
  low: "Risc baix", medium: "Risc mitjà", high: "Risc alt",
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
    <main className="mx-auto max-w-6xl px-4 py-8 sm:px-8 sm:py-10">
      <header className="flex flex-wrap items-center justify-between gap-4 mb-8">
        <h1>Pacients</h1>
        <div className="flex flex-wrap items-center gap-3">
          {role === "admin" && <Link to="/hospital" className="enllac mr-2">Dades d'hospital</Link>}
          <Link to="/feedback" className="enllac mr-2">Feedback pendent</Link>
          {role === "admin" && (
            <button onClick={() => setShowDoctor(true)} className="btn">
              Nou metge
            </button>
          )}
          <button onClick={() => setShowPatient(true)}
                  className="btn-primary">
            Nou pacient
          </button>
        </div>
      </header>
      {toast && <p role="status" className="avis-ok mb-4">{toast}</p>}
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
      {error && <p role="alert" className="avis-error">{error}</p>}
      <ul className="divide-y divide-linia border-y border-linia">
        {rows.map((p) => {
          const pred = p.summary?.latest_prediction;
          const estat = pred?.window?.label ?? pred?.risk_band;
          return (
            <li key={p.id}>
              <Link to={`/patients/${p.id}`}
                    className="grid items-center gap-x-8 gap-y-4 px-2 py-5 hover:bg-carmi-clar md:grid-cols-[1fr_13rem_1.3fr]">
                <div>
                  <p className="text-xl font-bold">{p.code}</p>
                  <p className="text-sm text-gris">{p.age ?? "?"} anys, {p.sex ?? "?"}, inici {p.onset_site ?? "?"}</p>
                  {p.summary && (
                    <p className="text-sm text-gris">{p.summary.n_visits} visites, {p.summary.n_entries} entrades</p>
                  )}
                  {!!p.summary?.feedback_pending && (
                    <p className="text-sm font-semibold text-ambre-fosc">{p.summary.feedback_pending} feedback pendent</p>
                  )}
                </div>
                {pred ? (
                  <div className="flex items-center gap-3">
                    <Semafor estat={pred.after_event ? undefined : estat} />
                    <span className="font-semibold">
                      {pred.after_event ? "PEG o VNI ja feta" : WINDOW_TEXT[estat ?? ""] ?? estat}
                    </span>
                  </div>
                ) : <p className="text-sm text-gris">Sense predicció</p>}
                {pred && !pred.after_event && (pred.competing
                  ? <FirstEventBar c={pred.competing} />
                  : <p className="text-sm">PEG en 6 mesos: <b>{(pred.prob_peg_6m.value * 100).toFixed(0)}%</b></p>)}
              </Link>
            </li>
          );
        })}
      </ul>
    </main>
  );
}
