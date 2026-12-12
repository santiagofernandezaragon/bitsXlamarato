"""ArtifactProvider — carrega l'artefacte entrenat (MN5/PRO-ACT) i usa src/ela/api.py.

El model és `models/proact/competing_6m.joblib` (al repo) i la predicció la fa
`ela.api.predict_patient` (Contracte B de PLA_EQUIP.md), NO el mock.

    MODEL_PROVIDER=artifact
    MODEL_ARTIFACT_PATH=models/proact/competing_6m.joblib   (relatiu a l'arrel del repo o absolut)
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .base import (
    Confidence, FeatureContribution, ModelStatus, PredictRequest, PredictResponse,
    ProbPeg6m, TimeToPegMonths, new_prediction_id,
)

MODEL_VERSION = "proact-competing-6m"
HORIZON = 6
DAYS_PER_MONTH = 30.44


def artifact_path() -> Path:
    env = os.environ.get("MODEL_ARTIFACT_PATH")
    candidates = [Path("/code/models/proact/competing_6m.joblib")]   # dins del contenidor
    if env:
        p = Path(env)
        candidates.insert(0, p if p.is_absolute() else Path.cwd() / env)
    # repo local: .../BitsxMarato/models/... (puja fins a trobar la carpeta models/)
    here = Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / "models/proact/competing_6m.joblib"
        if cand.exists():
            candidates.append(cand)
            break
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError(f"No trobo l'artefacte del model; candidats: {candidates}")


def _request_to_visits(req: PredictRequest) -> pd.DataFrame:
    """Contracte 5.1 (history) -> taula de visites amb els ítems canònics d'ela.alsfrs.

    L'app guarda la subescala bulbar (q1+q2+q3); la repartim igual entre els 3 ítems
    (el model fa servir bulbar_wo_peg = q1+q2, que queda coherent). Els ítems que l'app
    no recull van a NaN i el pipeline del model els imputa.
    """
    hist = sorted(req.history, key=lambda h: h.date)
    if not hist:
        raise ValueError("history buit: no es pot predir")
    first = hist[0].date
    rows = []
    for h in hist:
        months = (h.date - first).days / DAYS_PER_MONTH + 3.0   # 1a visita ~3 mesos després de l'onset
        bulbar_third = h.bulbar / 3 if h.bulbar is not None else np.nan
        rows.append({
            "subject_id": req.patient_id,
            "months_from_onset": months,
            "days": (h.date - first).days,
            "q1_speech": bulbar_third, "q2_salivation": bulbar_third, "q3_swallowing": bulbar_third,
            "gastrostomy": False,   # anti-fuita: l'app no sap si té PEG
            "fvc_pct": h.fvc_pct, "weight_kg": h.weight_kg,
            "alsfrs_r_total": np.nan,   # l'app no recull el total; el pipeline del model imputa
            "age": req.baseline.age, "sex": req.baseline.sex,
            "site_of_onset": req.baseline.onset_site, "bmi": req.baseline.bmi_at_baseline,
        })
    v = pd.DataFrame(rows)
    for c in ["q4_handwriting", "q5_cutting", "q6_dressing", "q7_turning", "q8_walking",
              "q9_stairs", "q10_dyspnea", "q11_orthopnea", "q12_resp_insufficiency"]:
        v[c] = np.nan
    first_w = v["weight_kg"].iloc[0]
    v["weight_change_pct"] = np.where(first_w and first_w > 0,
                                      (v["weight_kg"] - first_w) / first_w * 100, np.nan)
    return v


class ArtifactProvider:
    """Provider real: carrega el joblib i crida ela.api.predict_patient."""

    def _predict(self, req: PredictRequest):
        from ela.api import predict_patient          # src/ela/api.py del repo
        from ela.features import prepare_visits
        v = prepare_visits(_request_to_visits(req))
        out = predict_patient(v, horizon=HORIZON, model_path=str(artifact_path()),
                              model_name="logistic")
        return out.iloc[-1]                          # predicció a l'últim landmark

    async def predict(self, request: PredictRequest) -> PredictResponse:
        row = self._predict(request)
        p_peg = float(np.clip(row["p_peg"], 0.01, 0.97))
        ci = 0.10
        band = "low" if p_peg < 0.2 else ("medium" if p_peg < 0.5 else "high")
        median_t = max(1.0, 12.0 * (1 - p_peg) + 2.0)
        n = len(request.history)
        reasons = [] if n >= 3 else ["menys de 3 punts d'historial"]
        if not any(h.fvc_pct is not None for h in request.history):
            reasons.append("cap mesura de FVC")
        # contribucions NUMÈRIQUES que retorna el model (ela.api feature_contribs)
        detail = row.get("feature_contribs") or []
        fcs = [FeatureContribution(feature=d["feature"], value=round(float(d["value"]), 3),
                                   contribution=f"{float(d['contribution']):+.3f}")
               for d in detail]
        if not fcs:   # fallback al format text (models antics)
            fcs = [FeatureContribution(feature=t.split(" (")[0], value=0.0,
                                       contribution="+0.10" if "→VNI" in t else "-0.10")
                   for t in (row["top_features"] or [])]
        window = str(row["window"])
        explanation = (f"Model {MODEL_VERSION} (riscos competitius a {HORIZON}m). "
                       f"P(PEG primer)={p_peg:.2f}, P(VNI abans que PEG)={float(row['p_niv_before_peg']):.2f}. "
                       f"Finestra de gastrostomia: {window}.")
        return PredictResponse(
            prediction_id=new_prediction_id(request.patient_id, request.landmark_date),
            model_version=MODEL_VERSION,
            prob_peg_6m=ProbPeg6m(value=round(p_peg, 3),
                                  ci_low=round(max(0.0, p_peg - ci), 3),
                                  ci_high=round(min(1.0, p_peg + ci), 3)),
            expected_time_to_peg_months=TimeToPegMonths(median=round(median_t, 1),
                                                        ci_low=round(median_t * 0.6, 1),
                                                        ci_high=round(median_t * 1.6, 1)),
            confidence=Confidence(level="high" if not reasons else "medium", reasons=reasons),
            feature_contributions=fcs,
            risk_band=band,
            explanation=explanation,
        )

    async def status(self) -> ModelStatus:
        try:
            p = artifact_path()
            return ModelStatus(operational=True, version=MODEL_VERSION,
                               detail=f"artefacte {p.name}")
        except FileNotFoundError as e:
            return ModelStatus(operational=False, version=MODEL_VERSION, detail=str(e))
