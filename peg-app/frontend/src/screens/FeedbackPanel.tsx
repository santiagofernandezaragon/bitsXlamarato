import { useEffect, useState } from "react";
import { apiClient, type FeedbackRow } from "../api";

const ERROR_TYPES = ["sobreprediccio", "infraprediccio", "moment_equivocat", "dades_incorrectes"];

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
    <main className="max-w-3xl mx-auto p-4 sm:p-8">
      <h1 className="text-2xl font-bold mb-4">Feedback pendent de revisió</h1>
      {error && <p className="text-red-600">{error}</p>}
      {items.length === 0 && <p className="text-gray-500">No hi ha casos pendents. 🎉</p>}
      <div className="space-y-3">
        {items.map((f) => (
          <div key={f.id} className="bg-white shadow rounded-lg p-4 flex flex-wrap justify-between gap-2">
            <div>
              <p className="font-semibold">Predicció #{f.prediction_id} · {f.error_type} · {f.severity}</p>
              {f.reason_text && <p className="text-sm text-gray-600">{f.reason_text}</p>}
              <p className="text-xs text-gray-400">{new Date(f.created_at).toLocaleString()}</p>
            </div>
            <button onClick={() => mark(f.id)} className="self-center bg-green-600 text-white px-3 py-1 rounded hover:bg-green-700">
              Marcar revisat
            </button>
          </div>
        ))}
      </div>
    </main>
  );
}
