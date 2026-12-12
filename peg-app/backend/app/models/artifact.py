"""ArtifactProvider — carrega l'artefacte entrenat (MN5/PRO-ACT) i usa src/ela/api.py.

El model és `models/proact/competing_6m.joblib` (l'únic que fa servir l'app). La predicció la fa
`ela.api.predict_patient` (Contracte B de PLA_EQUIP.md), NO el mock.

    MODEL_PROVIDER=artifact
    MODEL_ARTIFACT_PATH=models/proact/competing_6m.joblib   (relatiu a l'arrel del repo o absolut)

Com es passen les dades al model (ha de quadrar amb com es va entrenar a PRO-ACT):
- Una fila per VISITA CLÍNICA (on es mesura l'ALSFRS-R). Les entrades del pacient no són visites:
  només actualitzen l'FVC i el pes, que a cada fila són l'últim valor conegut fins aquella data.
- La predicció es fa a l'última visita clínica, amb l'FVC i el pes més recents (encara que siguin
  d'una entrada del pacient posterior).
- Ítems ALSFRS-R reals si el metge els ha entrat. Si una visita antiga només té la subescala
  bulbar, es reparteix entre els 3 ítems i es diu a la confiança.
- Temps des de l'inici de símptomes a partir de la data d'inici del pacient; si no n'hi ha, es
  suposa la mediana de PRO-ACT a la primera visita i es diu a la confiança.
- El que falti, el model ho imputa amb la mediana de la població: es llista a la confiança i
  les contribucions d'aquestes variables es marquen com a `imputed`.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

from ..alsfrs import ITEMS, SUBSCORES
from .base import (
    CompetingRisks, Confidence, FeatureContribution, ModelStatus, PredictRequest, PredictResponse,
    ProbPeg6m, Window, new_prediction_id,
)

MODEL_VERSION = "proact-competing-6m"
HORIZON = 6
DAYS_PER_MONTH = 30.44
# Mediana de mesos des de l'inici de símptomes a la primera visita a PRO-ACT (dades netes)
MEDIAN_MONTHS_AT_FIRST_VISIT = 17.4
OLD_VISIT_DAYS = 90
BULBAR = SUBSCORES["bulbar"]

FEATURE_LABELS = {
    "age": "Edat",
    "sex_male": "Sexe (home)",
    "bulbar_onset": "Inici bulbar",
    "months_from_onset": "Mesos des de l'inici",
    "diagnostic_delay_months": "Retard diagnòstic (mesos)",
    "alsfrs_wo_both": "ALSFRS-R sense ítems 3, 5 i 12",
    "q1_speech": "Parla (ítem 1)",
    "q2_salivation": "Salivació (ítem 2)",
    "fine_motor_subscore": "Motora fina",
    "gross_motor_subscore": "Motora grossa",
    "q10_dyspnea": "Dispnea (ítem 10)",
    "q11_orthopnea": "Ortopnea (ítem 11)",
    "delta_fs_wo_both": "Velocitat de progressió (ΔFS)",
    "fvc_pct": "FVC % del previst",
    "weight_change_pct": "Canvi de pes (%)",
    "bmi": "IMC",
    "visit_idx": "Nombre de visites",
    "months_since_first_visit": "Mesos de seguiment",
    "alsfrs_wo_both_slope": "Pendent ALSFRS-R (des de la 1a visita)",
    "alsfrs_wo_both_recent": "Canvi recent ALSFRS-R",
    "bulbar_wo_peg_slope": "Pendent parla + salivació",
    "bulbar_wo_peg_recent": "Canvi recent parla + salivació",
    "resp_wo_niv_slope": "Pendent dispnea + ortopnea",
    "resp_wo_niv_recent": "Canvi recent dispnea + ortopnea",
}


def label(feature: str) -> str:
    return FEATURE_LABELS.get(feature, feature)


def artifact_path() -> Path:
    name = f"competing_{HORIZON}m.joblib"
    candidates = []
    env = os.environ.get("MODEL_ARTIFACT_PATH")
    if env:
        p = Path(env)
        candidates.append(p if p.is_absolute() else Path.cwd() / env)
    candidates.append(Path("/code/models/proact") / name)               # dins del contenidor
    for parent in Path(__file__).resolve().parents:                      # repo local
        cand = parent / "models/proact" / name
        if cand.exists():
            candidates.append(cand)
            break
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError(f"No trobo l'artefacte del model; candidats: {candidates}")


def _last(points: list, attr: str) -> float:
    vals = [getattr(p, attr) for p in points if getattr(p, attr) is not None]
    return float(vals[-1]) if vals else np.nan


def _request_to_visits(req: PredictRequest) -> tuple[pd.DataFrame, list[str]]:
    """Contracte 5.1 -> taula de visites amb els noms d'ela (una fila per visita clínica).

    Retorna també les notes sobre dades suposades, per a la confiança.
    """
    from ela.alsfrs import add_scores

    hist = sorted(req.history, key=lambda h: h.date)
    visits = [h for h in hist if h.source == "visit"]
    if not visits:
        raise ValueError("cal almenys una visita clínica amb l'ALSFRS-R per predir")
    b = req.baseline
    notes: list[str] = []
    if b.onset_date:
        def months(d):
            return (d - b.onset_date).days / DAYS_PER_MONTH
    else:
        notes.append(f"sense data d'inici de símptomes: s'han suposat {MEDIAN_MONTHS_AT_FIRST_VISIT:.0f} "
                     "mesos a la primera visita (mediana de PRO-ACT)")

        def months(d):
            return MEDIAN_MONTHS_AT_FIRST_VISIT + (d - visits[0].date).days / DAYS_PER_MONTH

    last_data = hist[-1].date
    w0 = next((float(h.weight_kg) for h in hist if h.weight_kg is not None), np.nan)  # 1r pes conegut
    diag_days = ((b.diagnosis_date - b.onset_date).days
                 if b.onset_date and b.diagnosis_date else np.nan)
    split = False
    rows = []
    for i, h in enumerate(visits):
        # FVC i pes: últim valor conegut fins a la visita; a l'última, fins a la dada més recent
        cutoff = last_data if i == len(visits) - 1 else h.date
        known = [p for p in hist if p.date <= cutoff]
        fvc, w = _last(known, "fvc_pct"), _last(known, "weight_kg")
        items = {k: float(v) for k, v in (h.items or {}).items() if k in ITEMS and v is not None}
        if h.bulbar is not None and not any(k in items for k in BULBAR):
            items.update({k: float(h.bulbar) / 3 for k in BULBAR})
            split = True
        bmi = (w / (b.height_cm / 100) ** 2 if b.height_cm and not np.isnan(w)
               else (b.bmi_at_baseline if b.bmi_at_baseline is not None else np.nan))
        rows.append({
            "subject_id": req.patient_id,
            "days": float((h.date - visits[0].date).days),
            "months_from_onset": months(h.date),
            **{k: items.get(k, np.nan) for k in ITEMS},
            "fvc_pct": fvc, "weight_kg": w, "bmi": bmi,
            "weight_change_pct": (w - w0) / w0 * 100 if w0 and not np.isnan(w0) else np.nan,
            "gastrostomy": bool(b.peg_date and h.date >= b.peg_date),
            "is_alsfrs_r": True,
            "age": b.age if b.age is not None else np.nan, "sex": b.sex,
            "site_of_onset": b.onset_site,
            "onset_days": 0.0 if b.onset_date else np.nan, "diagnosis_days": diag_days,
        })
    if split:
        notes.append("hi ha visites sense ítems: la subescala bulbar s'ha repartit a parts iguals "
                     "entre parla, salivació i deglució")
    return add_scores(pd.DataFrame(rows)), notes


def _after_event(req: PredictRequest) -> list[str]:
    """PEG o VNI ja fetes a la data de la predicció (per dates o pels ítems reals de l'última visita)."""
    b, when = req.baseline, req.landmark_date
    last = [h for h in sorted(req.history, key=lambda h: h.date) if h.source == "visit"][-1]
    items = last.items or {}
    out = []
    if (b.peg_date and b.peg_date <= when) or items.get("q3_swallowing", 9) <= 1:
        out.append("ja té gastrostomia (o alimentació per sonda)")
    if (b.niv_date and b.niv_date <= when) or items.get("q12_resp_insufficiency", 9) <= 3:
        out.append("ja fa servir VNI")
    return out


def _contribs(detail: list[dict] | None) -> list[FeatureContribution]:
    """feature_contributions: efecte sobre P(PEG primer) en tant per u (ela.api._peg_contributions).
    window_contributions: logit de P(VNI abans que PEG), + cap a VNI (ela.api._top_features_detail)."""
    return [FeatureContribution(feature=d["feature"], label=label(d["feature"]),
                                value=round(float(d["value"]), 3),
                                contribution=f"{float(d['contribution']):+.3f}",
                                imputed=bool(d.get("imputed", False)))
            for d in (detail or [])]


def _describe(f: FeatureContribution) -> str:
    """Nom per a l'explicació; les variables binàries diuen el valor del pacient."""
    if f.feature == "sex_male":
        return "ser home" if f.value >= 0.5 else "ser dona"
    if f.feature == "bulbar_onset":
        return "inici bulbar" if f.value >= 0.5 else "inici no bulbar"
    return (f.label or f.feature).lower()


def _points(x: float) -> str:
    n = round(x * 100)
    return f"{n:+d} punt" + ("" if abs(n) == 1 else "s")


def _pct(x: float) -> str:
    return f"{x * 100:.0f} %"


def _p(x) -> float:
    return round(float(np.clip(x, 0.0, 1.0)), 3)


def _competing(row: pd.Series, horizon: int, base: dict | None) -> CompetingRisks:
    return CompetingRisks(horizon_months=horizon, p_peg_first=_p(row["p_peg"]),
                          p_niv_first=_p(row["p_niv"]), p_death_first=_p(row["p_death"]),
                          p_none=_p(row["p_none"]), p_niv_before_peg=_p(row["p_niv_before_peg"]),
                          base_risk=base or None)


def _time_band(p_peg: float) -> str:
    """Franja de temps a partir de P(PEG primer) a 6 mesos. El model no estima una mediana."""
    if p_peg >= 0.5:
        return f"probablement en els propers {HORIZON} mesos"
    return f"probablement no en els propers {HORIZON} mesos (o no abans que la VNI o la mort)"


def _risk_band(p_peg: float, base: dict | None) -> str:
    """Relativa al risc mitjà de la població: baix < 1x, mitjà < 2x, alt >= 2x (com el semàfor)."""
    ref = (base or {}).get("peg")
    if ref:
        return "low" if p_peg < ref else ("medium" if p_peg < 2 * ref else "high")
    return "low" if p_peg < 0.2 else ("medium" if p_peg < 0.5 else "high")


def _window(row: pd.Series, fvc: float, base: dict | None) -> Window:
    from ela.api import FVC_NIV_THRESHOLD, P_NIV_BEFORE_PEG_HIGH, thresholds

    niv_high, peg_high = thresholds(base)
    p_niv, p_peg, nbp = float(row["p_niv"]), float(row["p_peg"]), float(row["p_niv_before_peg"])
    ref = base or {}
    reasons = []
    if not np.isnan(fvc) and fvc < FVC_NIV_THRESHOLD:
        reasons.append(f"FVC {fvc:.0f} % < {FVC_NIV_THRESHOLD:.0f} %: criteri clàssic per iniciar la VNI")
    if p_niv >= niv_high:
        reasons.append(f"risc de VNI primer {_pct(p_niv)}, el doble o més del de la població"
                       + (f" ({_pct(ref['niv'])})" if ref.get("niv") else ""))
        if nbp >= P_NIV_BEFORE_PEG_HIGH:
            reasons.append(f"la VNI arribaria abans que la PEG (P = {_pct(nbp)}): si es vol "
                           "gastrostomia, convé no endarrerir-la")
    if p_peg >= peg_high:
        reasons.append(f"risc de PEG primer {_pct(p_peg)}, el doble o més del de la població"
                       + (f" ({_pct(ref['peg'])})" if ref.get("peg") else ""))
    if not reasons:
        reasons.append("cap risc alt en 6 mesos: seguir revisant a cada visita")
    return Window(label=str(row["window"]), reasons=reasons)


class ArtifactProvider:
    """Provider real: carrega els joblib i crida ela.api.predict_patient."""

    def _run(self, v: pd.DataFrame) -> tuple[pd.Series, dict]:
        from ela.api import _load, predict_patient
        path = str(artifact_path())
        out = predict_patient(v, horizon=HORIZON, model_path=path, model_name="logistic")
        return out.iloc[-1], _load(path)

    async def predict(self, request: PredictRequest) -> PredictResponse:
        from ela.features import prepare_visits

        raw, notes = _request_to_visits(request)
        v = prepare_visits(raw)
        row, bundle = self._run(v)
        base = bundle.get("base_risk")
        main = _competing(row, HORIZON, base)
        p_peg = main.p_peg_first

        # ---- confiança: quantes dades ha hagut de suposar el model
        feats = bundle["features"]
        x_last = v.reindex(columns=feats).iloc[-1]
        missing = [f for f in feats if pd.isna(x_last[f])]
        visits = sorted((h for h in request.history if h.source == "visit"), key=lambda h: h.date)
        days_since = (request.landmark_date - visits[-1].date).days
        after = _after_event(request)
        reasons = list(notes)
        if missing:
            reasons.append(f"{len(missing)} de {len(feats)} variables sense dada (el model hi posa la "
                           f"mitjana de la població): " + ", ".join(label(f) for f in missing))
        if len(visits) < 2:
            reasons.append("només una visita: encara no hi ha pendents d'evolució")
        if days_since > OLD_VISIT_DAYS:
            reasons.append(f"l'última visita clínica és de fa {days_since} dies")
        if after:
            reasons.append("el pacient " + " i ".join(after) + ": la predicció ja no és aplicable")
        level = ("low" if after or len(missing) >= 8 or days_since > 2 * OLD_VISIT_DAYS
                 else "medium" if reasons else "high")

        # ---- semàfor, contribucions i explicació
        fvc = float(v["fvc_pct"].iloc[-1])
        window = _window(row, fvc, base)
        peg_fc = _contribs(row.get("peg_contribs"))
        win_fc = _contribs(row.get("feature_contribs"))
        # contribucions a P(PEG primer) en tant per u: es mostren en punts percentuals
        pts = lambda f: f"{_describe(f)} ({_points(float(f.contribution))})"  # noqa: E731
        up = [pts(f) for f in peg_fc if float(f.contribution) >= 0.005][:3]
        down = [pts(f) for f in peg_fc if float(f.contribution) <= -0.005][:3]
        ref = base or {}
        parts = [f"Semàfor: {window.label}.",
                 f"Primer esdeveniment en {HORIZON} mesos: PEG {_pct(main.p_peg_first)}"
                 + (f" (població {_pct(ref['peg'])})" if ref.get("peg") else "")
                 + f", VNI {_pct(main.p_niv_first)}"
                 + (f" (població {_pct(ref['niv'])})" if ref.get("niv") else "")
                 + f", mort {_pct(main.p_death_first)}; cap dels tres {_pct(main.p_none)}."]
        if up:
            parts.append("Respecte d'un pacient amb valors típics, pugen el risc de PEG: "
                         + ", ".join(up) + ".")
        if down:
            parts.append("El baixen: " + ", ".join(down) + ".")
        if after:
            parts.append("Atenció: el pacient " + " i ".join(after) + "; la predicció ja no s'aplica.")

        return PredictResponse(
            prediction_id=new_prediction_id(request.patient_id, request.landmark_date),
            model_version=MODEL_VERSION,
            prob_peg_6m=ProbPeg6m(value=p_peg),          # sense IC: el model no en calcula
            expected_time_to_peg_months=None,            # el model no estima una mediana de temps
            confidence=Confidence(level=level, reasons=reasons),
            feature_contributions=peg_fc,
            risk_band=_risk_band(p_peg, base),
            explanation=" ".join(parts),
            competing=main,
            horizons=[main],
            time_band=_time_band(p_peg),
            window=window,
            window_contributions=win_fc,
            after_event=bool(after),
            landmark_visit_date=visits[-1].date,
        )

    async def status(self) -> ModelStatus:
        try:
            p = artifact_path()
            return ModelStatus(operational=True, version=MODEL_VERSION, detail=f"artefacte {p.name}")
        except FileNotFoundError as e:
            return ModelStatus(operational=False, version=MODEL_VERSION, detail=str(e))
