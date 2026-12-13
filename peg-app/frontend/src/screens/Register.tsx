import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import Entrada from "../components/Entrada";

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

  return (
    <Entrada>
      <form onSubmit={onSubmit} className="space-y-5">
        <h1>Crea el teu compte</h1>
        <p className="text-gris">
          Per a pacients. Després, digues el teu nom d'usuari al teu metge perquè el connecti amb la teva fitxa.
        </p>
        <label className="block"><span className="etiqueta">Usuari</span>
          <input className="camp" value={f.username} maxLength={64} autoCapitalize="none" autoComplete="username"
                 onChange={(e) => setF({ ...f, username: e.target.value })} required /></label>
        <label className="block"><span className="etiqueta">Contrasenya (mínim 6 caràcters)</span>
          <input className="camp" type="password" value={f.password} maxLength={72} autoComplete="new-password"
                 onChange={(e) => setF({ ...f, password: e.target.value })} required /></label>
        <label className="block"><span className="etiqueta">Repeteix la contrasenya</span>
          <input className="camp" type="password" value={f.confirm} maxLength={72} autoComplete="new-password"
                 onChange={(e) => setF({ ...f, confirm: e.target.value })} required /></label>
        {error && <p role="alert" className="avis-error">{error}</p>}
        <button className="btn-primary w-full">Crear el compte</button>
        <p><Link to="/login" className="enllac">Ja tinc compte</Link></p>
      </form>
    </Entrada>
  );
}
