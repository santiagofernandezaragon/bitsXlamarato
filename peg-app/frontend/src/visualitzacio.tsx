import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import Modal from "./components/Modal";

/** Ajustos de visualització: es guarden en aquest navegador i s'apliquen a <html> (valors a index.css). */
type Text = "normal" | "gran" | "molt-gran";
type Contrast = "normal" | "alt";
interface Ajustos { text: Text; contrast: Contrast }
const CLAU = "visualitzacio";
const ESCALA: Record<Text, number> = { normal: 1, gran: 1.25, "molt-gran": 1.5 };

function inicials(): Ajustos {
  const a: Ajustos = { text: "normal", contrast: window.matchMedia("(prefers-contrast: more)").matches ? "alt" : "normal" };
  try {
    const desat = JSON.parse(localStorage.getItem(CLAU) ?? "{}");
    if (desat.text in ESCALA) a.text = desat.text;
    if (desat.contrast === "normal" || desat.contrast === "alt") a.contrast = desat.contrast;
  } catch { /* sense emmagatzematge: valors per defecte */ }
  return a;
}
function aplica(a: Ajustos) {
  document.documentElement.dataset.text = a.text;
  document.documentElement.dataset.contrast = a.contrast;
}

const Ctx = createContext<{ ajustos: Ajustos; canvia: (a: Partial<Ajustos>) => void }>(
  { ajustos: { text: "normal", contrast: "normal" }, canvia: () => {} });

export function VisualitzacioProvider({ children }: { children: ReactNode }) {
  const [ajustos, setAjustos] = useState<Ajustos>(() => { const a = inicials(); aplica(a); return a; });
  useEffect(() => aplica(ajustos), [ajustos]);
  function canvia(parcial: Partial<Ajustos>) {
    const nou = { ...ajustos, ...parcial };
    setAjustos(nou);
    try { localStorage.setItem(CLAU, JSON.stringify(nou)); } catch { /* només val per a aquesta visita */ }
  }
  return <Ctx.Provider value={{ ajustos, canvia }}>{children}</Ctx.Provider>;
}

/** Factor de la mida del text, per als gràfics (mesuren en píxels). */
export const useEscala = () => ESCALA[useContext(Ctx).ajustos.text];

function Opcions<T extends string>({ titol, nom, valor, opcions, onChange }: {
  titol: string; nom: string; valor: T; opcions: [T, string][]; onChange: (v: T) => void;
}) {
  return (
    <fieldset>
      <legend className="mb-2 font-bold">{titol}</legend>
      <div className="space-y-2">
        {opcions.map(([v, text]) => (
          <label key={v} className="flex min-h-11 cursor-pointer items-center gap-3 rounded border border-gris/90 px-3 py-2 hover:bg-boira">
            <input type="radio" name={nom} checked={valor === v} onChange={() => onChange(v)} className="h-5 w-5 accent-carmi" />{text}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** Botó "Visualització" i el seu panell: mida del text i contrast. */
export function BotoVisualitzacio({ className }: { className: string }) {
  const { ajustos, canvia } = useContext(Ctx);
  const [obert, setObert] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setObert(true)} className={className}>Visualització</button>
      {obert && (
        <Modal title="Visualització" onClose={() => setObert(false)}>
          <div className="space-y-6">
            <Opcions titol="Mida del text" nom="text" valor={ajustos.text} onChange={(text) => canvia({ text })}
                     opcions={[["normal", "Normal"], ["gran", "Gran"], ["molt-gran", "Molt gran"]]} />
            <Opcions titol="Contrast" nom="contrast" valor={ajustos.contrast} onChange={(contrast) => canvia({ contrast })}
                     opcions={[["normal", "Normal"], ["alt", "Alt"]]} />
            <p className="text-sm text-gris">Es guarda en aquest navegador.</p>
          </div>
        </Modal>
      )}
    </>
  );
}
