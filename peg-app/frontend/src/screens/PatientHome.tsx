import { useEffect, useState, type FormEvent } from "react";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, CartesianGrid } from "recharts";
import { apiClient, type ChartPoint } from "../api";
import { useAuth } from "../auth";

/** Fase 6, pantalles 5-6 (punt 8): inici senzill + historial de pes. El pacient NO veu prediccions. */
export default function PatientHome() {
  const { username } = useAuth();
  const [patientId, setPatientId] = useState<number | null>(null);
  const [unlinked, setUnlinked] = useState(false);   // compte creat, però el metge encara no l'ha connectat
  const [weight, setWeight] = useState("");
  const [fvc, setFvc] = useState("");
  const [notes, setNotes] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [series, setSeries] = useState<ChartPoint[]>([]);

  const loadOwn = () => {
    apiClient.me().then(() => {
      // el backend retorna patient_id a /auth/me; el fem servir per carregar dades pròpies
      apiClient.patients().then((ps) => {
        const own = ps[0];   // el pacient només veu la seva fitxa (Fase 3)
        setUnlinked(!own);
        if (own) { setPatientId(own.id); loadCharts(own.id); }
      });
    }).catch((e) => setErr(e instanceof Error ? e.message : "Error"));
  };
  useEffect(loadOwn, []);

  const loadCharts = (id: number) =>
    apiClient.charts(id).then((c) => setSeries(c.series)).catch(() => {});

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setErr(""); setMsg("");
    const w = Number(weight);
    if (!weight || isNaN(w) || w < 30 || w > 250) { setErr("Pes obligatori (30–250 kg)"); return; }
    const f = Number(fvc);
    if (fvc && (isNaN(f) || f <= 0 || f > 120)) { setErr("FVC% ha d'estar entre 0 i 120"); return; }
    if (!patientId) { setErr("No s'ha pogut identificar el teu perfil"); return; }
    try {
      await apiClient.createEntry?.(patientId, {
        date: new Date().toISOString().slice(0, 10), weight_kg: w,
        fvc_pct: fvc ? f : undefined, notes: notes || undefined,
      });
      setMsg("Registrat! Gràcies.");
      setWeight(""); setFvc(""); setNotes("");
      loadCharts(patientId);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Error");
    }
  }

  const weightSeries = series.filter((p) => p.weight_kg != null)
    .map((p) => ({ date: p.date, pes: p.weight_kg }));

  if (unlinked) return (
    <main className="max-w-lg mx-auto p-4 sm:p-8">
      <section className="bg-white shadow rounded-lg p-6 space-y-3">
        <h1 className="text-2xl font-bold">Hola, {username}!</h1>
        <p>El teu compte ja està creat. Ara cal que el teu metge el connecti amb la teva fitxa.</p>
        <p>Digues-li el teu nom d'usuari: <b className="text-lg">{username}</b></p>
        <button onClick={loadOwn} className="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700">Ja m'ha connectat</button>
      </section>
    </main>
  );

  return (
    <main className="max-w-lg mx-auto p-4 sm:p-8 space-y-6">
      <h1 className="text-2xl font-bold">Com estàs avui, {username}?</h1>
      <form onSubmit={onSubmit} className="bg-white shadow rounded-lg p-6 space-y-4">
        <label className="block">
          <span className="text-sm text-gray-700">Pes (kg) *</span>
          <input type="number" step="0.1" value={weight} onChange={(e) => setWeight(e.target.value)}
                 className="w-full border rounded px-3 py-2" placeholder="p. ex. 70.5" required />
        </label>
        <label className="block">
          <span className="text-sm text-gray-700">FVC % (opcional, si tens esperòmetre)</span>
          <input type="number" step="0.1" value={fvc} onChange={(e) => setFvc(e.target.value)}
                 className="w-full border rounded px-3 py-2" placeholder="p. ex. 78" />
        </label>
        <label className="block">
          <span className="text-sm text-gray-700">Notes (com menges, tos...)</span>
          <textarea value={notes} onChange={(e) => setNotes(e.target.value)}
                    className="w-full border rounded px-3 py-2" rows={3} />
        </label>
        {err && <p className="text-red-600 text-sm">{err}</p>}
        {msg && <p className="text-green-700 text-sm">{msg}</p>}
        <button className="w-full bg-blue-600 text-white rounded py-2 hover:bg-blue-700">Enviar</button>
      </form>

      <section className="bg-white shadow rounded-lg p-4">
        <h2 className="font-semibold mb-2">El teu pes</h2>
        {weightSeries.length === 0 ? (
          <p className="text-gray-500 text-sm">Encara no hi ha registres.</p>
        ) : (
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={weightSeries}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" fontSize={12} />
              <YAxis fontSize={12} domain={["auto", "auto"]} />
              <Tooltip />
              <Line type="monotone" dataKey="pes" stroke="#059669" dot />
            </LineChart>
          </ResponsiveContainer>
        )}
      </section>
    </main>
  );
}
