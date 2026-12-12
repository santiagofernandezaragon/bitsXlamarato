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

const WINDOW_TEXT: Record<string, string> = { oberta: "verd", "tancant-se": "ambre", "risc elevat": "vermell" };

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
          + (r.prediction_stale ? " — desactualitzada" : "")
        : `Visita registrada.${r.prediction_error ? ` No s'ha pogut predir: ${r.prediction_error}` : ""}`);
      setTimeout(() => nav(`/patients/${pid}`), 1500);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Error");
    }
  }

  const field = (k: "date" | "fvc" | "weight", label: string, ph: string, type = "number") => (
    <label className="block">
      <span className="text-sm text-gray-700">{label}</span>
      <input type={type} value={f[k]} placeholder={ph}
             onChange={(e) => setF({ ...f, [k]: e.target.value })}
             className="w-full border rounded px-3 py-2" />
      {errs[k] && <span className="text-red-600 text-xs">{errs[k]}</span>}
    </label>
  );

  return (
    <main className="max-w-2xl mx-auto p-4 sm:p-8">
      <h1 className="text-2xl font-bold mb-4">Nova visita — pacient {id}</h1>
      <form onSubmit={onSubmit} className="bg-white shadow rounded-lg p-6 space-y-5">
        {field("date", "Data", "", "date")}

        <fieldset>
          <legend className="font-semibold">ALSFRS-R</legend>
          <p className="text-xs text-gray-500 mb-3">
            Cada ítem: 4 = normal … 0 = pèrdua total de la funció. Com més ítems, millor la predicció:
            els que falten, el model els substitueix per la mitjana de la població.
          </p>
          <div className="grid gap-4 sm:grid-cols-2">
            {SUBSCALES.map((s) => (
              <div key={s.key} className="border rounded p-3">
                <div className="flex justify-between text-sm font-medium mb-2">
                  <span>{s.label}</span>
                  <span className="text-gray-600">{subscale(items, s.key) ?? "—"} / 12</span>
                </div>
                {s.items.map((it) => (
                  <label key={it.key} className="flex items-center justify-between gap-2 text-sm py-0.5">
                    <span>{it.label}</span>
                    <select value={items[it.key] ?? ""} onChange={(e) => setItem(it.key, e.target.value)}
                            className="border rounded px-2 py-1 w-16">
                      <option value="">—</option>
                      {[4, 3, 2, 1, 0].map((n) => <option key={n} value={n}>{n}</option>)}
                    </select>
                  </label>
                ))}
              </div>
            ))}
          </div>
          <p className="text-sm mt-3">
            ALSFRS-R total: <b>{tot ?? "—"}</b> / 48
            {missing > 0 && missing < 12 && (
              <span className="text-amber-700"> · falten {missing} ítems</span>
            )}
          </p>
          {errs.items && <span className="text-red-600 text-xs">{errs.items}</span>}
        </fieldset>

        <div className="grid gap-4 sm:grid-cols-2">
          {field("fvc", "FVC % del previst", "p. ex. 78")}
          {field("weight", "Pes (kg)", "p. ex. 71")}
        </div>
        <label className="block">
          <span className="text-sm text-gray-700">Notes</span>
          <textarea value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })}
                    className="w-full border rounded px-3 py-2" rows={3} />
        </label>
        {msg && <p className="text-sm text-blue-700">{msg}</p>}
        <button className="w-full bg-blue-600 text-white rounded py-2 hover:bg-blue-700">Registrar visita</button>
      </form>
    </main>
  );
}
