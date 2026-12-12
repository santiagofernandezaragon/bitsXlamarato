import { useState, type FormEvent } from "react";
import { apiClient } from "../api";

/** Formulari "Nou metge" — només visible per a l'admin. */
export default function DoctorForm({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState({ username: "", password: "", confirm: "" });
  const [err, setErr] = useState("");

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setErr("");
    if (!f.username.trim()) { setErr("Usuari obligatori"); return; }
    if (f.password.length < 6) { setErr("La contrasenya ha de tenir mínim 6 caràcters"); return; }
    if (f.password !== f.confirm) { setErr("Les contrasenyes no coincideixen"); return; }
    try {
      await apiClient.createUser({ username: f.username.trim(), password: f.password, role: "doctor" });
      onDone();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Error");
    }
  }

  const input = "w-full border rounded px-3 py-2";
  return (
    <form onSubmit={onSubmit} className="space-y-3">
      <label className="block"><span className="text-sm">Usuari (login) *</span>
        <input className={input} value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} required /></label>
      <label className="block"><span className="text-sm">Contrasenya *</span>
        <input type="password" className={input} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></label>
      <label className="block"><span className="text-sm">Repeteix la contrasenya *</span>
        <input type="password" className={input} value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} required /></label>
      {err && <p className="text-red-600 text-sm">{err}</p>}
      <button className="w-full bg-blue-600 text-white rounded py-2 hover:bg-blue-700">Crear metge</button>
    </form>
  );
}
