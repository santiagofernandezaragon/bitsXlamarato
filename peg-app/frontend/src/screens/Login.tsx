import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import Entrada from "../components/Entrada";

export default function Login() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const { login } = useAuth();
  const nav = useNavigate();

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await login(username, password);
      nav("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error d'autenticació");
    }
  }

  return (
    <Entrada>
      <form onSubmit={onSubmit} className="space-y-5">
        <h1>Entra al teu compte</h1>
        <label className="block"><span className="etiqueta">Usuari</span>
          <input className="camp" autoCapitalize="none" autoComplete="username" value={username}
                 onChange={(e) => setUsername(e.target.value)} required /></label>
        <label className="block"><span className="etiqueta">Contrasenya</span>
          <input className="camp" type="password" autoComplete="current-password"
                 value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
        {error && <p role="alert" className="avis-error">{error}</p>}
        <button className="btn-primary w-full">Entrar</button>
        <p className="text-gris">
          Ets pacient i no tens compte? <Link to="/registre" className="enllac">Crea'l aquí</Link>
        </p>
      </form>
    </Entrada>
  );
}
