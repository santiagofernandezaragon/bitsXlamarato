import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";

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
    <main className="min-h-screen flex items-center justify-center bg-gray-50 px-4">
      <form onSubmit={onSubmit} className="bg-white shadow rounded-lg p-8 w-full max-w-sm space-y-4">
        <h1 className="text-2xl font-bold text-center">App PEG-ALS</h1>
        <input className="w-full border rounded px-3 py-2" placeholder="Usuari" autoCapitalize="none" value={username}
               onChange={(e) => setUsername(e.target.value)} required />
        <input className="w-full border rounded px-3 py-2" type="password" placeholder="Contrasenya"
               value={password} onChange={(e) => setPassword(e.target.value)} required />
        {error && <p className="text-red-600 text-sm">{error}</p>}
        <button className="w-full bg-blue-600 text-white rounded py-2 hover:bg-blue-700">Entrar</button>
        <p className="text-sm text-center text-gray-600">
          Ets pacient i no tens compte? <Link to="/registre" className="text-blue-600 hover:underline">Crea'l aquí</Link>
        </p>
      </form>
    </main>
  );
}
