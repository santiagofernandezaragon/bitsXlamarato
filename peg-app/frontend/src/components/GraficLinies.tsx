import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { COLOR } from "../theme";
import { useEscala } from "../visualitzacio";
import TaulaDades from "./TaulaDades";

/** Cada sèrie es distingeix pel color, per la forma del punt i pel traç: no cal veure els colors. */
export interface Serie {
  clau: string; nom: string; color: string; forma: "cercle" | "quadrat"; discontinua?: boolean; eixDret?: boolean;
}
type Punt = { date: string } & Record<string, unknown>;

function Marca({ s, cx, cy, r }: { s: Serie; cx: number; cy: number; r: number }) {
  const estil = { fill: s.discontinua ? "#fff" : s.color, stroke: s.color, strokeWidth: 2 };
  return s.forma === "cercle"
    ? <circle cx={cx} cy={cy} r={r} {...estil} />
    : <rect x={cx - r} y={cy - r} width={2 * r} height={2 * r} {...estil} />;
}

export default function GraficLinies({ titol, dades, series, unitat, domini, dominiDret }: {
  titol: string; dades: Punt[]; series: Serie[]; unitat?: string;
  domini?: [number | "auto", number | "auto"]; dominiDret?: [number, number];
}) {
  const escala = useEscala();
  const eix = { fontSize: 13 * escala, stroke: COLOR.eix, tickLine: false };
  const ample = 44 * escala;
  return (
    <div>
      <div role="img" aria-label={`Gràfic: ${titol}. Les dades són a la taula de sota.`}>
        <ResponsiveContainer width="100%" height={240 * escala}>
          <LineChart data={dades} margin={{ top: 10, right: dominiDret ? 0 : 16 }}>
            <CartesianGrid stroke={COLOR.graella} vertical={false} />
            <XAxis dataKey="date" {...eix} height={30 * escala} tickMargin={6} padding={{ left: 12, right: 12 }} />
            <YAxis yAxisId="e" unit={unitat} domain={domini} width={ample} {...eix} />
            {dominiDret && <YAxis yAxisId="d" orientation="right" domain={dominiDret} width={ample} {...eix} />}
            <Tooltip contentStyle={{ fontSize: "1rem" }} itemStyle={{ color: "inherit" }} />
            {series.map((s) => (
              <Line key={s.clau} yAxisId={s.eixDret ? "d" : "e"} type="linear" dataKey={s.clau} name={s.nom} connectNulls
                    stroke={s.color} strokeWidth={2.5 * escala} strokeDasharray={s.discontinua ? "7 5" : undefined} isAnimationActive={false}
                    dot={({ key, cx, cy }) => cx == null || cy == null ? <g key={key} /> : <Marca key={key} s={s} cx={cx} cy={cy} r={4.5 * escala} />} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      {series.length > 1 && (
        <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1">
          {series.map((s) => (
            <li key={s.clau} className="flex items-center gap-2">
              <svg aria-hidden="true" viewBox="0 0 36 14" className="h-[0.875rem] w-9">
                <line x1="0" x2="36" y1="7" y2="7" stroke={s.color} strokeWidth="2.5" strokeDasharray={s.discontinua ? "6 4" : undefined} />
                <Marca s={s} cx={18} cy={7} r={4.5} />
              </svg>
              {s.nom}
            </li>
          ))}
        </ul>
      )}
      <TaulaDades titol={titol} columnes={["Data", ...series.map((s) => s.nom + (unitat ? ` (${unitat})` : ""))]}
                  files={dades.map((d) => [d.date, ...series.map((s) => d[s.clau] as number | null | undefined)])} />
    </div>
  );
}
