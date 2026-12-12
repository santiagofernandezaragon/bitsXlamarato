import { useEffect, useState } from "react";
import { getHealth } from "./api";

/** Fase 1: pàgina buida que confirma que frontend i backend es parlen. */
export default function App() {
  const [health, setHealth] = useState<string>("connectant…");

  useEffect(() => {
    getHealth()
      .then((h) => setHealth(`backend respon: ${h.status}`))
      .catch((e) => setHealth(`error de connexió: ${e.message}`));
  }, []);

  return (
    <main className="min-h-screen flex items-center justify-center bg-gray-50">
      <div className="text-center">
        <h1 className="text-2xl font-bold">App PEG-ALS</h1>
        <p className="mt-2 text-gray-600">{health}</p>
      </div>
    </main>
  );
}
