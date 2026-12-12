// Ítems de l'ALSFRS-R (mateixos noms que el backend i el model). 4 = normal, 0 = pèrdua total.

export const SUBSCALES: { key: string; label: string; items: { key: string; label: string }[] }[] = [
  { key: "bulbar", label: "Bulbar", items: [
    { key: "q1_speech", label: "1. Parla" },
    { key: "q2_salivation", label: "2. Salivació" },
    { key: "q3_swallowing", label: "3. Deglució" },
  ] },
  { key: "fine_motor", label: "Motora fina", items: [
    { key: "q4_handwriting", label: "4. Escriptura" },
    { key: "q5_cutting", label: "5a. Tallar menjar" },
    { key: "q6_dressing", label: "6. Vestir-se i higiene" },
  ] },
  { key: "gross_motor", label: "Motora grossa", items: [
    { key: "q7_turning", label: "7. Girar-se al llit" },
    { key: "q8_walking", label: "8. Caminar" },
    { key: "q9_stairs", label: "9. Pujar escales" },
  ] },
  { key: "respiratory", label: "Respiratòria", items: [
    { key: "q10_dyspnea", label: "10. Dispnea" },
    { key: "q11_orthopnea", label: "11. Ortopnea" },
    { key: "q12_resp_insufficiency", label: "12. Insuficiència respiratòria" },
  ] },
];

export const ITEM_KEYS = SUBSCALES.flatMap((s) => s.items.map((i) => i.key));

export type Items = Record<string, number>;

/** Suma d'una subescala, o null si en falta algun ítem. */
export function subscale(items: Items, key: string): number | null {
  const s = SUBSCALES.find((x) => x.key === key)!;
  return s.items.every((i) => items[i.key] !== undefined) ? s.items.reduce((a, i) => a + items[i.key], 0) : null;
}

/** ALSFRS-R total (0-48), o null si en falta algun ítem. */
export function total(items: Items): number | null {
  return ITEM_KEYS.every((k) => items[k] !== undefined) ? ITEM_KEYS.reduce((a, k) => a + items[k], 0) : null;
}
