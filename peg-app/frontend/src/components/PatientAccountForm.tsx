import { useState, type FormEvent } from "react";
import { apiClient } from "../api";

/** "Donar accés al pacient": connecta la fitxa amb el compte que ja té, o n'hi crea un. */
export default function PatientAccountForm({ patientId, onDone }: { patientId: number; onDone: (username: string) => void }) {
  const [f, setF] = useState({ username: "", password: "", confirm: "" });
  const [exists, setExists] = useState(true);
  const [err, setErr] = useState("");

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setErr("");
    const username = f.username.trim();
    if (exists) {
      try {
        onDone((await apiClient.linkPatientAccount(patientId, username)).username);
      } catch (e2) {
        setErr(e2 instanceof Error ? e2.message : "Error");
      }
      return;
    }
    if (username.length < 3) { setErr("L'usuari ha de tenir mínim 3 caràcters"); return; }
    if (f.password.length < 6) { setErr("La contrasenya ha de tenir mínim 6 caràcters"); return; }
    if (f.password !== f.confirm) { setErr("Les contrasenyes no coincideixen"); return; }
    try {
      const r = await apiClient.createPatientAccount(patientId, { username, password: f.password });
      onDone(r.username);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Error");
    }
  }

  const input = "w-full border rounded px-3 py-2";
  return (
    <form onSubmit={onSubmit} className="space-y-3">
      <p className="text-sm text-gray-600">
        Podrà entrar el seu pes i la FVC. No veurà cap predicció.
        {!exists && " Dona-li l'usuari i la contrasenya: l'app no torna a mostrar la contrasenya ni la pot canviar."}
      </p>
      <div className="flex gap-4 text-sm">
        <label className="flex gap-1"><input type="radio" checked={exists} onChange={() => { setExists(true); setErr(""); }} />Ja té compte</label>
        <label className="flex gap-1"><input type="radio" checked={!exists} onChange={() => { setExists(false); setErr(""); }} />Crear-li un compte</label>
      </div>
      <label className="block"><span className="text-sm">Usuari *</span>
        <input className={input} value={f.username} maxLength={64} autoComplete="off" autoCapitalize="none"
               onChange={(e) => setF({ ...f, username: e.target.value })} required /></label>
      {!exists && <>
      <label className="block"><span className="text-sm">Contrasenya inicial *</span>
        <input type="password" className={input} value={f.password} maxLength={72} autoComplete="new-password"
               onChange={(e) => setF({ ...f, password: e.target.value })} required /></label>
      <label className="block"><span className="text-sm">Repeteix la contrasenya *</span>
        <input type="password" className={input} value={f.confirm} maxLength={72} autoComplete="new-password"
               onChange={(e) => setF({ ...f, confirm: e.target.value })} required /></label>
      </>}
      {err && <p className="text-red-600 text-sm">{err}</p>}
      <button className="w-full bg-blue-600 text-white rounded py-2 hover:bg-blue-700">{exists ? "Connectar" : "Crear el compte"}</button>
    </form>
  );
}
