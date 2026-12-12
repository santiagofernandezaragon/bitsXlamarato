import { useState, type FormEvent } from "react";
import { apiClient } from "../api";

/** Formulari "Nou pacient" — el metge el crea des de la seva pàgina (queda assignat a ell). */
export default function PatientForm({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState({ code: "", age: "", sex: "M", onset_site: "limb", height_cm: "",
                                onset_date: "", diagnosis_date: "", username: "" });
  const [err, setErr] = useState("");

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setErr("");
    const code = f.code.trim();
    if (!code) { setErr("El codi (pseudònim) és obligatori"); return; }
    const age = Number(f.age);
    if (f.age && (isNaN(age) || age < 18 || age > 100)) { setErr("Edat 18–100"); return; }
    if (f.onset_date && f.diagnosis_date && f.diagnosis_date < f.onset_date) {
      setErr("El diagnòstic no pot ser anterior a l'inici de símptomes"); return;
    }
    try {
      await apiClient.createPatient({
        code, age: f.age ? age : undefined, sex: f.sex, onset_site: f.onset_site,
        height_cm: f.height_cm ? Number(f.height_cm) : undefined,
        onset_date: f.onset_date || undefined, diagnosis_date: f.diagnosis_date || undefined,
        username: f.username.trim() || undefined,
      });
      onDone();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Error");
    }
  }

  const input = "w-full border rounded px-3 py-2";
  return (
    <form onSubmit={onSubmit} className="space-y-3">
      <label className="block"><span className="text-sm">Codi / pseudònim *</span>
        <input className={input} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} placeholder="P-101" required /></label>
      <label className="block"><span className="text-sm">Usuari del pacient a l'app</span>
        <input className={input} value={f.username} autoCapitalize="none" autoComplete="off"
               onChange={(e) => setF({ ...f, username: e.target.value })} placeholder="el que s'ha creat el pacient" />
        <span className="text-xs text-gray-500">
          Connecta la fitxa amb el seu compte. Si encara no en té, deixa-ho buit: ho podràs fer després des de la fitxa.
        </span></label>
      <div className="grid grid-cols-2 gap-3">
        <label className="block"><span className="text-sm">Edat</span>
          <input type="number" className={input} value={f.age} onChange={(e) => setF({ ...f, age: e.target.value })} /></label>
        <label className="block"><span className="text-sm">Sexe</span>
          <select className={input} value={f.sex} onChange={(e) => setF({ ...f, sex: e.target.value })}>
            <option value="M">M</option><option value="F">F</option>
          </select></label>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <label className="block"><span className="text-sm">Inici</span>
          <select className={input} value={f.onset_site} onChange={(e) => setF({ ...f, onset_site: e.target.value })}>
            <option value="limb">Limb</option><option value="bulbar">Bulbar</option>
            <option value="spinal">Spinal</option><option value="other">Other</option>
          </select></label>
        <label className="block"><span className="text-sm">Alçada (cm)</span>
          <input type="number" className={input} value={f.height_cm} onChange={(e) => setF({ ...f, height_cm: e.target.value })} /></label>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <label className="block"><span className="text-sm">Inici de símptomes</span>
          <input type="date" className={input} value={f.onset_date} onChange={(e) => setF({ ...f, onset_date: e.target.value })} /></label>
        <label className="block"><span className="text-sm">Data de diagnòstic</span>
          <input type="date" className={input} value={f.diagnosis_date} onChange={(e) => setF({ ...f, diagnosis_date: e.target.value })} /></label>
      </div>
      <p className="text-xs text-gray-500">
        Les dates són opcionals però el model les fa servir: sense la d'inici, suposa el valor típic de PRO-ACT.
      </p>
      {err && <p className="text-red-600 text-sm">{err}</p>}
      <button className="w-full bg-blue-600 text-white rounded py-2 hover:bg-blue-700">Crear pacient</button>
    </form>
  );
}
