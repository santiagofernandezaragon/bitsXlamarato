/** Les dades d'un gràfic en una taula, per a qui no el pot veure bé o fa servir un lector de pantalla. */
export default function TaulaDades({ titol, columnes, files }: { titol: string; columnes: string[]; files: (string | number | null | undefined)[][] }) {
  return (
    <details className="mt-3">
      <summary className="enllac w-fit cursor-pointer py-1">Veure les dades en una taula</summary>
      <div className="mt-2 overflow-x-auto" tabIndex={0} role="region" aria-label={titol}>
        <table className="w-full text-left">
          <caption className="sr-only">{titol}</caption>
          <thead>
            <tr className="border-b-2 border-tinta">{columnes.map((c) => <th key={c} scope="col" className="py-1 pr-4">{c}</th>)}</tr>
          </thead>
          <tbody>
            {files.map((f, i) => (
              <tr key={i} className="border-b border-linia">
                {f.map((v, j) => j === 0
                  ? <th key={j} scope="row" className="whitespace-nowrap py-1 pr-4 font-normal">{v}</th>
                  : <td key={j} className="py-1 pr-4">{v ?? "sense dada"}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
