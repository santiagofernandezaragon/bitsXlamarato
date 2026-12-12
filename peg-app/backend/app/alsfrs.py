"""Ítems de l'ALSFRS-R (escala clínica, no depèn de cap model).

Els noms són els mateixos que fa servir `ela.alsfrs` perquè el provider no hagi de traduir-los.
Cada ítem va de 4 (normal) a 0 (pèrdua total de la funció).
"""
from __future__ import annotations

ITEMS = [
    "q1_speech", "q2_salivation", "q3_swallowing",
    "q4_handwriting", "q5_cutting", "q6_dressing",
    "q7_turning", "q8_walking", "q9_stairs",
    "q10_dyspnea", "q11_orthopnea", "q12_resp_insufficiency",
]

SUBSCORES = {
    "bulbar": ["q1_speech", "q2_salivation", "q3_swallowing"],
    "fine_motor": ["q4_handwriting", "q5_cutting", "q6_dressing"],
    "gross_motor": ["q7_turning", "q8_walking", "q9_stairs"],
    "respiratory": ["q10_dyspnea", "q11_orthopnea", "q12_resp_insufficiency"],
}


def clean_items(items: dict | None) -> dict[str, int]:
    """Valida i normalitza els ítems: claus conegudes, enters de 0 a 4. Llança ValueError si no."""
    out: dict[str, int] = {}
    for k, v in (items or {}).items():
        if v is None:
            continue
        if k not in ITEMS:
            raise ValueError(f"ítem ALSFRS-R desconegut: {k!r}")
        if float(v) != int(v) or not 0 <= int(v) <= 4:
            raise ValueError(f"{k}: ha de ser un enter de 0 a 4 (rep {v!r})")
        out[k] = int(v)
    return out


def subscore(items: dict, name: str) -> int | None:
    """Suma d'una subescala; None si en falta algun ítem."""
    cols = SUBSCORES[name]
    return sum(items[c] for c in cols) if all(c in items for c in cols) else None


def total(items: dict) -> int | None:
    """ALSFRS-R total (0-48); None si falta algun ítem."""
    return sum(items[c] for c in ITEMS) if all(c in items for c in ITEMS) else None
