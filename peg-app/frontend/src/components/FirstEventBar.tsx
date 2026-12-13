import type { CompetingRisks } from "../api";

const pct = (x: number) => `${(x * 100).toFixed(0)}%`;

/** Què arribarà primer (PEG, VNI, mort o cap): una sola barra que suma 100%. Cada tram té color i trama. */
export default function FirstEventBar({ c, gran = false }: { c: CompetingRisks; gran?: boolean }) {
  const parts = [
    { name: "PEG", p: c.p_peg_first, base: c.base_risk?.peg, tram: "tram-peg" },
    { name: "VNI", p: c.p_niv_first, base: c.base_risk?.niv, tram: "tram-vni" },
    { name: "Mort", p: c.p_death_first, base: c.base_risk?.death, tram: "tram-mort" },
    { name: gran ? "Cap dels tres" : "Cap", p: c.p_none, base: undefined, tram: "tram-cap" },
  ];
  return (
    <div>
      <div aria-hidden="true" className={`flex gap-0.5 overflow-hidden rounded ${gran ? "h-14" : "h-4"}`}>
        {parts.map((x) => (
          <span key={x.name} className={`tram ${x.tram}`} style={{ flexGrow: x.p, flexBasis: 0 }} />
        ))}
      </div>
      <dl className={gran ? "mt-4 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4" : "mt-2 flex flex-wrap gap-x-4 text-sm"}>
        {parts.map((x) => (
          <div key={x.name} className={gran ? "" : "flex items-center gap-1.5"}>
            <dt className="flex items-center gap-1.5">
              <span aria-hidden="true" className={`tram ${x.tram} h-4 w-4 shrink-0 rounded-sm`} />{x.name}
            </dt>
            <dd className={gran ? "text-4xl font-bold tracking-tight" : "font-bold"}>{pct(x.p)}</dd>
            {gran && x.base != null && <dd className="text-sm text-gris">{pct(x.base)} a la població</dd>}
          </div>
        ))}
      </dl>
    </div>
  );
}
