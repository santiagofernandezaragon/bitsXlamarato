"""MockProvider — desenvolupament i demo (punt 5.4 d'appspecs.md).

Retorna valors plausibles deterministes: probabilitats coherents amb la
gravetat del cas i contribucions de features que sumin sentit. Implementa
exactament el contracte 5.1–5.2.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

from .base import (
    Confidence, FeatureContribution, ModelStatus, PredictRequest, PredictResponse,
    ProbPeg6m, TimeToPegMonths, new_prediction_id,
)

MODEL_VERSION = "mock-v0.1"


def _slope_3m(points: list, attr: str, landmark: date) -> float | None:
    """Pendent lineal (per mes) de l'atribut sobre la finestra dels últims 3 mesos."""
    window = [( (landmark - p.date).days, getattr(p, attr)) for p in points
              if getattr(p, attr) is not None and (landmark - p.date).days <= 92]
    if len(window) < 2:
        return None
    window.sort()
    xs = [-w[0] / 30.44 for w in window]     # eix temporal: 0 = landmark, negatiu = passat
    ys = [w[1] for w in window]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom   # punts/mes (negatiu = cau)


def _current(points: list, attr: str, landmark: date):
    valid = [((landmark - p.date).days, getattr(p, attr)) for p in points
             if getattr(p, attr) is not None and p.date <= landmark]
    if not valid:
        return None
    return min(valid)[1]


class MockProvider:
    """Provider de mentida amb comportament plausible (no és un model real)."""

    async def predict(self, request: PredictRequest) -> PredictResponse:
        pts = sorted(request.history, key=lambda p: p.date)
        landmark = request.landmark_date

        bulbar_now = _current(pts, "bulbar", landmark)
        fvc_now = _current(pts, "fvc_pct", landmark)
        weight_now = _current(pts, "weight_kg", landmark)
        bulbar_slope = _slope_3m(pts, "bulbar", landmark)
        weight_slope = _slope_3m(pts, "weight_kg", landmark)   # %/mes aprox

        # ---- risc base: combinació lineal + sigmoide (més gravetat -> més prob)
        score = 0.0
        contribs: list[tuple[str, float, float]] = []           # (feature, value, pes)
        if bulbar_now is not None:
            score += (12 - bulbar_now) * 0.045
            contribs.append(("bulbar_current", bulbar_now, (12 - bulbar_now) * 0.045))
        if bulbar_slope is not None:
            score += -bulbar_slope * 0.35                        # pendent negatiu puja el risc
            contribs.append(("bulbar_slope_3m", round(bulbar_slope, 2), -bulbar_slope * 0.35))
        if fvc_now is not None:
            score += max(0.0, (80 - fvc_now)) * 0.006
            contribs.append(("fvc_pct_current", fvc_now, max(0.0, (80 - fvc_now)) * 0.006))
        if weight_slope is not None and weight_now:
            pct_slope = weight_slope / weight_now * 100
            score += max(0.0, -pct_slope) * 0.08
            contribs.append(("weight_slope_3m", round(pct_slope, 2), max(0.0, -pct_slope) * 0.08))
        if request.baseline.onset_site == "bulbar":
            score += 0.35
            contribs.append(("onset_site_bulbar", 1.0, 0.35))

        prob = 1 / (1 + math.exp(-(score - 1.6)))
        prob = min(0.97, max(0.01, prob))
        ci = 0.09 if prob < 0.5 else 0.13
        ci_low, ci_high = max(0.0, prob - ci), min(1.0, prob + ci)

        # ---- temps estimat fins a PEG (mesos): més risc -> menys temps
        median_t = max(1.0, 14.0 * (1 - prob) + 1.5)
        time = TimeToPegMonths(median=round(median_t, 1),
                               ci_low=round(median_t * 0.55, 1),
                               ci_high=round(median_t * 1.7, 1))

        # ---- confiança: quantitat i frescor de les dades
        n_visits = sum(1 for p in pts if p.source == "visit")
        days_since_last = min(((landmark - p.date).days for p in pts if p.date <= landmark),
                              default=9999)
        n_fvc = sum(1 for p in pts if p.fvc_pct is not None)
        reasons: list[str] = []
        if days_since_last > 90:
            reasons.append("dades recents < 90 dies")
        if n_fvc <= 1:
            reasons.append("1 sola mesura de FVC" if n_fvc == 1 else "cap mesura de FVC")
        if n_visits < 3:
            reasons.append("menys de 3 visites")
        level = "high" if not reasons else ("medium" if len(reasons) <= 1 else "low")

        # ---- contribucions (signed string, com al contracte) + explicació per regles
        total = sum(c[2] for c in contribs) or 1.0
        fcs = [FeatureContribution(feature=f, value=v,
                                   contribution=f"{c / total * 0.5:+.2f}")
               for f, v, c in sorted(contribs, key=lambda x: -abs(x[2]))[:5]
               if round(c / total * 0.5, 2) != 0.0]   # no llistem contribucions nul·les

        parts: list[str] = []
        if bulbar_slope is not None and bulbar_slope < -0.2:
            parts.append(f"la puntuació bulbar ha caigut {-bulbar_slope:.1f} punts/mes en 3 mesos; "
                         "això és el principal motor del risc")
        if fvc_now is not None and fvc_now < 70:
            parts.append(f"la FVC està al {fvc_now:.0f}% del previst, per sota del llindar de 70%")
        if weight_slope is not None and weight_now and weight_slope / weight_now * 100 < -0.5:
            parts.append("el pes està caient de forma sostinguda")
        if request.baseline.onset_site == "bulbar":
            parts.append("l'inici bulbar afegeix risc de disfàgia precoç")
        if not parts:
            parts.append("cap senyal de deteriorament ràpid a les darreres visites")
        explanation = "; ".join(parts) + "."

        band = "low" if prob < 0.2 else ("medium" if prob < 0.5 else "high")

        return PredictResponse(
            prediction_id=new_prediction_id(request.patient_id, landmark),
            model_version=MODEL_VERSION,
            prob_peg_6m=ProbPeg6m(value=round(prob, 3), ci_low=round(ci_low, 3), ci_high=round(ci_high, 3)),
            expected_time_to_peg_months=time,
            confidence=Confidence(level=level, reasons=reasons),
            feature_contributions=fcs,
            risk_band=band,
            explanation=explanation,
        )

    async def status(self) -> ModelStatus:
        return ModelStatus(operational=True, version=MODEL_VERSION,
                           detail="provider de mentida (Fase 2); el real arriba amb l'artefacte de MN5")
