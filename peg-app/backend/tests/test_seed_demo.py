"""Dades de demo: usuaris i pacients ficticis amb les prediccions del model real."""
import asyncio
from datetime import date, timedelta

import pytest
from conftest import login

from app.db_models import Feedback, Patient, PatientEntry, Prediction, User, Visit
from app.seed_demo import seed


@pytest.fixture()
def empty(client, db, monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "artifact")
    for m in (Feedback, Prediction, Visit, PatientEntry, User, Patient):
        db.query(m).delete()
    db.commit()
    return client


def test_seed_creates_the_demo_and_can_be_repeated(empty, db):
    assert asyncio.run(seed(db))
    counts = [db.query(m).count() for m in (User, Patient, Visit, Prediction)]
    assert counts == [3, 2, 6, 6]
    assert asyncio.run(seed(db))                                  # repetir no duplica res
    assert [db.query(m).count() for m in (User, Patient, Visit, Prediction)] == counts


def test_seeded_patients_show_the_expected_lights(empty, db):
    asyncio.run(seed(db))
    h = login(empty, "metge", "metge")
    pred = {}
    for p in empty.get("/patients", headers=h).json():
        s = empty.get(f"/patients/{p['id']}/summary", headers=h).json()
        assert s["latest_prediction_at"] == (date.today() - timedelta(days=1)).isoformat()
        pred[p["code"]] = s["latest_prediction"]
    assert pred["DEMO-BULBAR"]["window"]["label"] == "tancant-se"
    assert pred["DEMO-BULBAR"]["prob_peg_6m"]["value"] > 0.5
    assert pred["DEMO-ESTABLE"]["window"]["label"] == "oberta"
    assert pred["DEMO-ESTABLE"]["prob_peg_6m"]["value"] < 0.1


def test_demo_patient_user_sees_only_their_own_record(empty, db):
    asyncio.run(seed(db))
    own = empty.get("/patients", headers=login(empty, "pacient", "pacient")).json()
    assert [p["code"] for p in own] == ["DEMO-BULBAR"]
    assert empty.get("/users", headers=login(empty, "admin", "admin")).status_code == 405   # admin entra


def test_seed_reports_a_model_failure(empty, db, monkeypatch):
    import app.services.prediction as svc
    monkeypatch.setattr(svc, "get_provider", lambda: (_ for _ in ()).throw(RuntimeError("caigut")))
    assert asyncio.run(seed(db)) is False
