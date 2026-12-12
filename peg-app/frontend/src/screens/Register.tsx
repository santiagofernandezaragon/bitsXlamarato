import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";

/** Registre del pacient. Els metges no es registren: els crea l'administrador. */
export default function Register() {
  const [f, setF] = useState({ username: "", password: "", confirm: "" });
  const [error, setError] = useState("");
  const { register } = useAuth();
  const nav = useNavigate();

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    const username = f.username.trim();
    if (username.length < 3) { setError("L'usuari ha de tenir mínim 3 caràcters"); return; }
    if (f.password.length < 6) { setError("La contrasenya ha de tenir mínim 6 caràcters"); return; }
    if (f.password !== f.confirm) { setError("Les contrasenyes no coincideixen"); return; }
    try {
      await register(username, f.password);
      nav("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error");
    }
  }

  const input = "w-full border rounded px-3 py-2";
  return (
    <main className="min-h-screen flex items-center justify-center bg-gray-50 px-4">
      <form onSubmit={onSubmit} className="bg-white shadow rounded-lg p-8 w-full max-w-sm space-y-4">
        <h1 className="text-2xl font-bold text-center">Crea el teu compte</h1>
        <p className="text-sm text-gray-600">
          Per a pacients. Després, digues el teu nom d'usuari al teu metge perquè el connecti amb la teva fitxa.
        </p>
        <input className={input} placeholder="Usuari" value={f.username} maxLength={64}
               autoCapitalize="none" autoComplete="username"
               onChange={(e) => setF({ ...f, username: e.target.value })} required />
        <input className={input} type="password" placeholder="Contrasenya" value={f.password} maxLength={72}
               autoComplete="new-password" onChange={(e) => setF({ ...f, password: e.target.value })} required />
        <input className={input} type="password" placeholder="Repeteix la contrasenya" value={f.confirm} maxLength={72}
               autoComplete="new-password" onChange={(e) => setF({ ...f, confirm: e.target.value })} required />
        {error && <p className="text-red-600 text-sm">{error}</p>}
        <button className="w-full bg-blue-600 text-white rounded py-2 hover:bg-blue-700">Crear el compte</button>
        <p className="text-sm text-center"><Link to="/login" className="text-blue-600 hover:underline">Ja tinc compte</Link></p>
      </form>
    </main>
  );
}
