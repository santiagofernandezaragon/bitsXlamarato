"""Dades d'un hospital: comprovar el fitxer, validar-hi el model de l'app i entrenar-ne un d'ampliat.

Només l'administrador. El fitxer es llegeix, es processa i s'esborra: no es desa cap dada de pacient ni
es crea cap fitxa. Entrenar desa un model a part (models/hospital/) i NO canvia el que l'app fa servir.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from ..auth import require_roles
from ..models.artifact import artifact_path

router = APIRouter(prefix="/hospital", tags=["hospital"], dependencies=[Depends(require_roles("admin"))])

MAX_BYTES = 20 * 1024 * 1024
APP_MODEL = "Model actual de l'app"
_training = threading.Lock()


def proact_dir() -> Path | None:
    """Carpeta amb els CSV de PRO-ACT (PROACT_DATA_DIR), si hi són. No van mai dins la imatge ni al git."""
    d = Path(os.environ.get("PROACT_DATA_DIR") or "/no-configurat")
    return d if d.is_dir() and any("alsfrs" in p.name.lower() for p in d.glob("*.csv")) else None


@lru_cache(maxsize=1)
def _proact(path: str):
    from ela.hospital import dataset
    from ela.proact import build_visits
    return dataset(build_visits(Path(path), verbose=False), "proact")


def _model_out() -> Path:
    return artifact_path().parent.parent / "hospital" / "competing_6m.joblib"


def _load(file: UploadFile, mapping: str):
    """Retorna (informe, visites o None). Els problemes amb les columnes van a l'informe, per poder-los corregir."""
    from ela.ingest import REPORT, IngestError, load_hospital

    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".csv", ".xlsx"):
        raise HTTPException(status_code=400, detail="Cal un fitxer .csv o .xlsx")
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="El fitxer passa de 20 MB")
    try:
        overrides = json.loads(mapping or "{}")
        assert isinstance(overrides, dict)
    except (ValueError, AssertionError):
        raise HTTPException(status_code=400, detail="El mapatge de columnes no és vàlid")

    report = {"ok": False, "error": None, "format": None, "mapping": [], "ignored": [], "missing": [], "warnings": []}
    token = REPORT.set(report)
    tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
    try:
        tmp.write(content)
        tmp.close()
        visits = load_hospital(tmp.name, overrides)
    except IngestError as e:
        report["error"] = ("Falten columnes obligatòries. Indica a la taula quines són." if report["missing"]
                           else str(e))
        return report, None
    except Exception:             # xlsx malmès, etc. Sense detalls: podrien contenir dades del fitxer
        raise HTTPException(status_code=400, detail="No s'ha pogut llegir el fitxer. Comprova que no estigui malmès.")
    finally:
        REPORT.reset(token)
        Path(tmp.name).unlink(missing_ok=True)
    report.update(ok=True, n_patients=int(visits["subject_id"].nunique()), n_visits=len(visits))
    return report, visits


def _check(file: UploadFile, mapping: str):
    """Informe + validació del model de l'app amb els pacients del fitxer."""
    from ela.api import _load as load_bundle
    from ela.hospital import MIN_EVENTS, dataset, evaluate_bundle, patients_by_outcome

    report, visits = _load(file, mapping)
    report["proact_available"] = proact_dir() is not None
    if visits is None:
        return report, None
    bundle = load_bundle(str(artifact_path()))
    hosp = dataset(visits, "hospital", bundle["features"])
    outcomes = patients_by_outcome(hosp)
    report.update(n_usable_patients=int(hosp["subject_id"].nunique()), outcomes=outcomes,
                  few_events=min(outcomes["peg"], outcomes["niv"]) < MIN_EVENTS,
                  results={APP_MODEL: evaluate_bundle(hosp, bundle)} if len(hosp) else {})
    return report, hosp


@router.post("/check")
def check(file: UploadFile = File(...), mapping: str = Form("{}")) -> dict:
    return _check(file, mapping)[0]


@router.post("/train")
def train(file: UploadFile = File(...), mapping: str = Form("{}")) -> dict:
    """Entrena amb PRO-ACT + hospital (o l'hospital sol, si el servidor no té PRO-ACT) i compara."""
    import joblib
    import pandas as pd
    from ela import hospital

    if not _training.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Ja hi ha un entrenament en marxa. Torna-ho a provar d'aquí a un minut.")
    try:
        report, hosp = _check(file, mapping)
        if hosp is None or hosp.empty:
            raise HTTPException(status_code=400, detail=report["error"] or "Cap pacient té prou seguiment per entrenar")
        base = proact_dir()
        proact = _proact(str(base)) if base else None
        name = "PRO-ACT + hospital" if base else "Hospital sol"
        feats = hospital.usable_features(hosp if proact is None else pd.concat([proact, hosp]))
        try:
            report["results"][name] = hospital.evaluate(hosp, hospital.out_of_fold(hosp, proact, feats))
            bundle, used = hospital.train(hosp, proact, feats, report["results"])
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"No es pot entrenar: {e}")
        out = _model_out()
        out.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(bundle, out)
        report["trained"] = {"name": name, "sources": bundle["sources"], "n_rows": len(used)}
        return report
    finally:
        _training.release()


@router.get("/model")
def download_model() -> FileResponse:
    out = _model_out()
    if not out.exists():
        raise HTTPException(status_code=404, detail="Encara no s'ha entrenat cap model amb dades d'hospital")
    return FileResponse(out, filename="competing_6m_hospital.joblib", media_type="application/octet-stream")
