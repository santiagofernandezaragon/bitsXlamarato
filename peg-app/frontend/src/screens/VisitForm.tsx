import { useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { apiClient } from "../api";

// Validacions inline (punt 3.1): rangs clinically plausibles
function validate(f: { bulbar: string; alsfrs: string; fvc: string; weight: string; date: string }) {
  const errs: Record<string, string> = {};
  if (!f.date) errs.date = "Data obligatòria";
  const bulbar = Number(f.bulbar), alsfrs = Number(f.alsfrs), fvc = Number(f.fvc), w = Number(f.weight);
  if (f.bulbar && (isNaN(bulbar) || bulbar < 0 || bulbar > 12)) errs.bulbar = "Bulbar 0–12";
  if (f.alsfrs && (isNaN(alsfrs) || alsfrs < 0 || alsfrs > 48)) errs.alsfrs = "ALSFRS-R total 0–48";
  if (f.fvc && (isNaN(fvc) || fvc <= 0 || fvc > 120)) errs.fvc = "FVC% 0–120";
  if (f.weight && (isNaN(w) || w < 30 || w > 250)) errs.weight = "Pes 30–250 kg";
  return errs;
}

export default function VisitForm() {
  const { id } = useParams();
  const pid = Number(id);
  const nav = useNavigate();
  const [f, setF] = useState({ date: new Date().toISOString().slice(0, 10), bulbar: "", alsfrs: "", fvc: "", weight: "", notes: "" });
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState("");

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const v = validate(f);
    setErrs(v);
    if (Object.keys(v).length) return;
    setMsg("");
    try {
      const r = await apiClient.createVisit(pid, {
        date: f.date,
        bulbar_alsfrs: f.bulbar ? Number(f.bulbar) : undefined,
        alsfrs_total: f.alsfrs ? Number(f.alsfrs) : undefined,
        fvc_pct: f.fvc ? Number(f.fvc) : undefined,
        weight_kg: f.weight ? Number(f.weight) : undefined,
        notes: f.notes || undefined,
      });
      const p = r.prediction;
      setMsg(p
        ? `Visita registrada. Nova predicció: ${(p.prob_peg_6m.value * 100).toFixed(0)}% PEG a 6m (${p.risk_band})${r.prediction_stale ? " — desactualitzada" : ""}`
        : "Visita registrada.");
      setTimeout(() => nav(`/patients/${pid}`), 1200);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Error");
    }
  }

  const field = (k: keyof typeof f, label: string, ph: string, type = "number") => (
    <label className="block">
      <span className="text-sm text-gray-700">{label}</span>
      <input type={type} value={f[k] as string} placeholder={ph}
             onChange={(e) => setF({ ...f, [k]: e.target.value })}
             className="w-full border rounded px-3 py-2" />
      {errs[k] && <span className="text-red-600 text-xs">{errs[k]}</span>}
    </label>
  );

  return (
    <main className="max-w-lg mx-auto p-4 sm:p-8">
      <h1 className="text-2xl font-bold mb-4">Nova visita — pacient {id}</h1>
      <form onSubmit={onSubmit} className="bg-white shadow rounded-lg p-6 space-y-4">
        {field("date", "Data", "", "date")}
        {field("bulbar", "Subescala bulbar (0–12)", "p. ex. 9")}
        {field("alsfrs", "ALSFRS-R total (0–48)", "p. ex. 38")}
        {field("fvc", "FVC % del previst", "p. ex. 78")}
        {field("weight", "Pes (kg)", "p. ex. 71")}
        <label className="block">
          <span className="text-sm text-gray-700">Notes</span>
          <textarea value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })}
                    className="w-full border rounded px-3 py-2" rows={3} />
        </label>
        {msg && <p className="text-sm text-blue-700">{msg}</p>}
        <button className="w-full bg-blue-600 text-white rounded py-2 hover:bg-blue-700">Registrar visita</button>
      </form>
    </main>
  );
}
