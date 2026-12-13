import { useEffect, useState, type FormEvent } from "react";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, CartesianGrid } from "recharts";
import { apiClient, type ChartPoint } from "../api";
import { useAuth } from "../auth";
import { COLOR } from "../theme";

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
      setMsg("Enviat. El teu metge ja ho pot veure.");
      setWeight(""); setFvc(""); setNotes("");
      loadCharts(patientId);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Error");
    }
  }

  const weightSeries = series.filter((p) => p.weight_kg != null)
    .map((p) => ({ date: p.date, pes: p.weight_kg }));

  if (unlinked) return (
    <main className="mx-auto max-w-xl px-4 py-8 text-lg sm:px-8 sm:py-10">
      <section className="space-y-4">
        <h1>Hola, {username}!</h1>
        <p>El teu compte ja està creat. Ara cal que el teu metge el connecti amb la teva fitxa.</p>
        <p className="rounded bg-carmi-clar px-4 py-3">Digues-li el teu nom d'usuari: <b className="text-2xl text-carmi">{username}</b></p>
        <button onClick={loadOwn} className="btn-primary min-h-12">Ja m'ha connectat</button>
      </section>
    </main>
  );

  return (
    <main className="mx-auto max-w-xl space-y-12 px-4 py-8 text-lg sm:px-8 sm:py-10">
      <form onSubmit={onSubmit} className="space-y-6">
        <h1>Com estàs avui, {username}?</h1>
        <label className="block">
          <span className="etiqueta !text-base">Pes (kg) *</span>
          <input type="number" step="0.1" value={weight} onChange={(e) => setWeight(e.target.value)}
                 className="camp min-h-12" placeholder="p. ex. 70.5" required />
        </label>
        <label className="block">
          <span className="etiqueta !text-base">FVC % (opcional, si tens esperòmetre)</span>
          <input type="number" step="0.1" value={fvc} onChange={(e) => setFvc(e.target.value)}
                 className="camp min-h-12" placeholder="p. ex. 78" />
        </label>
        <label className="block">
          <span className="etiqueta !text-base">Notes (com menges, tos...)</span>
          <textarea value={notes} onChange={(e) => setNotes(e.target.value)}
                    className="camp min-h-12" rows={3} />
        </label>
        {err && <p role="alert" className="avis-error !text-base">{err}</p>}
        {msg && <p role="status" className="avis-ok !text-base">{msg}</p>}
        <button className="btn-primary min-h-14 w-full text-xl">Enviar</button>
      </form>

      <section className="border-t border-linia pt-8">
        <h2 className="mb-4 text-xl">El teu pes</h2>
        {weightSeries.length === 0 ? (
          <p className="text-gris">Encara no hi ha registres.</p>
        ) : (
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={weightSeries}>
              <CartesianGrid stroke={COLOR.graella} vertical={false} />
              <XAxis dataKey="date" fontSize={14} stroke={COLOR.eix} tickLine={false} />
              <YAxis fontSize={14} stroke={COLOR.eix} tickLine={false} domain={["auto", "auto"]} />
              <Tooltip />
              <Line type="linear" isAnimationActive={false} dataKey="pes" name="Pes (kg)" stroke={COLOR.peg} strokeWidth={3} dot={{ r: 5, fill: COLOR.peg }} />
            </LineChart>
          </ResponsiveContainer>
        )}
      </section>
    </main>
  );
}
