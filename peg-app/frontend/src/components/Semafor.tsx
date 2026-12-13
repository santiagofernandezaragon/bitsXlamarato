const LLUMS = [
  { label: "risc elevat", on: "bg-alarma" },
  { label: "tancant-se", on: "bg-ambre" },
  { label: "oberta", on: "bg-verd-llum" },
];
/** Banda de risc (mock, sense finestra) -> llum equivalent. */
const BANDA: Record<string, string> = { low: "oberta", medium: "tancant-se", high: "risc elevat" };

/** Semàfor de la finestra de gastrostomia. La posició també diu l'estat, no només el color. */
export default function Semafor({ estat, gran = false }: { estat?: string; gran?: boolean }) {
  const actiu = estat ? BANDA[estat] ?? estat : undefined;
  return (
    <span aria-hidden="true" className={`inline-flex shrink-0 flex-col rounded-full bg-tinta [forced-color-adjust:none] ${gran ? "gap-1.5 p-2" : "gap-0.5 p-1"}`}>
      {LLUMS.map((l) => (
        <span key={l.label} className={`rounded-full ${gran ? "h-5 w-5" : "h-2.5 w-2.5"} ${l.label === actiu ? l.on : "bg-white/20"}`} />
      ))}
    </span>
  );
}
