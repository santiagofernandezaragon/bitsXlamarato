import { useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { apiClient } from "../api";
import { ITEM_KEYS, SUBSCALES, subscale, total, type Items } from "../alsfrs";

// Validacions inline (punt 3.1): rangs clínicament plausibles
function validate(f: { fvc: string; weight: string; date: string }) {
  const errs: Record<string, string> = {};
  if (!f.date) errs.date = "Data obligatòria";
  const fvc = Number(f.fvc), w = Number(f.weight);
  if (f.fvc && (isNaN(fvc) || fvc <= 0 || fvc > 150)) errs.fvc = "FVC% 0–150";
  if (f.weight && (isNaN(w) || w < 30 || w > 250)) errs.weight = "Pes 30–250 kg";
  return errs;
}

const WINDOW_TEXT: Record<string, string> = { oberta: "verd (finestra oberta)", "tancant-se": "ambre (la finestra es tanca)", "risc elevat": "vermell (risc elevat)" };

export default function VisitForm() {
  const { id } = useParams();
  const pid = Number(id);
  const nav = useNavigate();
  const [f, setF] = useState({ date: new Date().toISOString().slice(0, 10), fvc: "", weight: "", notes: "" });
  const [items, setItems] = useState<Items>({});
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState("");

  const missing = ITEM_KEYS.filter((k) => items[k] === undefined).length;
  const tot = total(items);

  function setItem(key: string, value: string) {
    const next = { ...items };
    if (value === "") delete next[key]; else next[key] = Number(value);
    setItems(next);
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const v = validate(f);
    if (subscale(items, "bulbar") === null) v.items = "Cal com a mínim la subescala bulbar (ítems 1–3)";
    setErrs(v);
    if (Object.keys(v).length) return;
    setMsg("");
    try {
      const r = await apiClient.createVisit(pid, {
        date: f.date,
        alsfrs_items: items,
        fvc_pct: f.fvc ? Number(f.fvc) : undefined,
        weight_kg: f.weight ? Number(f.weight) : undefined,
        notes: f.notes || undefined,
      });
      const p = r.prediction;
      setMsg(p
        ? `Visita registrada. Nova predicció: semàfor ${p.window ? WINDOW_TEXT[p.window.label] : p.risk_band}, `
          + `PEG com a primer esdeveniment en 6 mesos ${(p.prob_peg_6m.value * 100).toFixed(0)}%`
          + (r.prediction_stale ? " (desactualitzada)" : "")
        : `Visita registrada.${r.prediction_error ? ` No s'ha pogut predir: ${r.prediction_error}` : ""}`);
      setTimeout(() => nav(`/patients/${pid}`), 1500);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Error");
    }
  }

  const field = (k: "date" | "fvc" | "weight", label: string, ph: string, type = "number") => (
    <label className="block">
      <span className="etiqueta">{label}</span>
      <input type={type} aria-invalid={!!errs[k]} value={f[k]} placeholder={ph}
             onChange={(e) => setF({ ...f, [k]: e.target.value })}
             className="camp" />
      {errs[k] && <span className="text-sm font-semibold text-alarma-fosc">{errs[k]}</span>}
    </label>
  );

  return (
    <main className="mx-auto max-w-3xl px-4 py-8 sm:px-8 sm:py-10">
      <h1 className="mb-8">Nova visita del pacient {id}</h1>
      <form onSubmit={onSubmit} className="space-y-8">
        {field("date", "Data", "", "date")}

        <fieldset>
          <legend className="text-lg font-bold">ALSFRS-R</legend>
          <p className="mb-5 max-w-prose text-sm text-gris">
            Cada ítem: 4 = normal … 0 = pèrdua total de la funció. Com més ítems, millor la predicció:
            els que falten, el model els substitueix per la mitjana de la població.
          </p>
          <div className="grid gap-x-10 gap-y-8 sm:grid-cols-2">
            {SUBSCALES.map((s) => (
              <div key={s.key}>
                <div className="flex justify-between mb-2 border-b-2 border-carmi pb-1 font-bold">
                  <span>{s.label}</span>
                  <span>{subscale(items, s.key) ?? "—"} / 12</span>
                </div>
                {s.items.map((it) => (
                  <label key={it.key} className="flex items-center justify-between gap-2 py-1">
                    <span>{it.label}</span>
                    <select value={items[it.key] ?? ""} onChange={(e) => setItem(it.key, e.target.value)}
                            className="w-20 rounded border border-gris/60 bg-white px-2 py-1.5">
                      <option value="">—</option>
                      {[4, 3, 2, 1, 0].map((n) => <option key={n} value={n}>{n}</option>)}
                    </select>
                  </label>
                ))}
              </div>
            ))}
          </div>
          <p className="mt-6 text-lg">
            ALSFRS-R total: <b>{tot ?? "—"}</b> / 48
            {missing > 0 && missing < 12 && (
              <span className="text-ambre-fosc"> (falten {missing} ítems)</span>
            )}
          </p>
          {errs.items && <span role="alert" className="text-sm font-semibold text-alarma-fosc">{errs.items}</span>}
        </fieldset>

        <div className="grid gap-4 sm:grid-cols-2">
          {field("fvc", "FVC % del previst", "p. ex. 78")}
          {field("weight", "Pes (kg)", "p. ex. 71")}
        </div>
        <label className="block">
          <span className="etiqueta">Notes</span>
          <textarea value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })}
                    className="camp" rows={3} />
        </label>
        {msg && <p role="status" className="rounded bg-boira px-3 py-2 font-semibold">{msg}</p>}
        <button className="btn-primary w-full sm:w-auto">Registrar visita</button>
      </form>
    </main>
  );
}
