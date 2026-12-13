import { useEffect, useState } from "react";
import { apiClient, type FeedbackRow } from "../api";
import { ERROR_TEXT } from "../feedback";

export default function FeedbackPanel() {
  const [items, setItems] = useState<FeedbackRow[]>([]);
  const [error, setError] = useState("");

  const load = () => apiClient.feedback(false).then(setItems).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  async function mark(id: number) {
    await apiClient.markReviewed(id);
    load();
  }

  return (
    <main className="mx-auto max-w-4xl px-4 py-8 sm:px-8 sm:py-10">
      <h1 className="mb-8">Feedback pendent de revisió</h1>
      {error && <p role="alert" className="avis-error">{error}</p>}
      {items.length === 0 && !error && <p className="text-gris">No hi ha casos pendents.</p>}
      <div className="divide-y divide-linia border-linia">
        {items.map((f) => (
          <div key={f.id} className="py-5 flex flex-wrap justify-between gap-2">
            <div>
              <p className="font-bold">Predicció {f.prediction_id}: {ERROR_TEXT[f.error_type] ?? f.error_type} ({f.severity})</p>
              {f.reason_text && <p className="text-tinta">{f.reason_text}</p>}
              <p className="text-sm text-gris">{new Date(f.created_at).toLocaleString()}</p>
            </div>
            <button onClick={() => mark(f.id)} className="btn self-center">
              Marcar com a revisat
            </button>
          </div>
        ))}
      </div>
    </main>
  );
}
