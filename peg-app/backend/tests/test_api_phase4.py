"""Fase 4: endpoints del punt 7 — visita/entrada disparen predicció, fallback stale, feedback."""
from datetime import date

import pytest
from conftest import login

from app.db import SessionLocal
from app.db_models import Feedback, Prediction


def test_create_patient_and_visit_triggers_prediction(client, db):
    h_doc = login(client, "dr-house", "docpw")
    r = client.post("/patients", json={"code": "P-100", "age": 61, "sex": "M",
                                        "onset_site": "limb", "height_cm": 178}, headers=h_doc)
    assert r.status_code == 201 and r.json()["doctor_id"] == 2
    pid = r.json()["id"]

    r = client.post(f"/patients/{pid}/visits",
                    json={"date": "2027-01-10", "bulbar_alsfrs": 10, "fvc_pct": 80, "weight_kg": 72},
                    headers=h_doc)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["prediction"]["model_version"] == "mock-v0.1"
    assert body["prediction_stale"] is False
    row = db.query(Prediction).filter(Prediction.patient_id == pid).one()
    assert row.triggered_by == "visit" and row.response["prob_peg_6m"]["value"] > 0
    assert row.payload_enviat["patient_id"] == str(pid)


def test_patient_entry_triggers_prediction(client, db):
    h_pat = login(client, "pac1", "patpw")
    r = client.post("/patients/1/entries", json={"date": "2027-02-01", "weight_kg": 70.5},
                    headers=h_pat)
    assert r.status_code == 201 and r.json()["prediction"]["model_version"] == "mock-v0.1"
    row = db.query(Prediction).filter(Prediction.patient_id == 1).order_by(Prediction.id.desc()).first()
    assert row.triggered_by == "patient_entry"


def test_patient_cannot_create_visit(client):
    h_pat = login(client, "pac1", "patpw")
    r = client.post("/patients/1/visits", json={"date": "2027-02-01", "bulbar_alsfrs": 9}, headers=h_pat)
    assert r.status_code == 403


def test_manual_recalculate_and_simulation(client):
    h_doc = login(client, "dr-house", "docpw")
    r = client.post("/patients/1/predictions", headers=h_doc)
    assert r.status_code == 200 and r.json()["triggered_by"] == "manual"
    r = client.post("/patients/1/predictions",
                    json={"date": "2027-03-12", "fvc_pct": 40, "bulbar": 3}, headers=h_doc)
    assert r.json()["triggered_by"] == "simulation"
    sim = r.json()["prediction"]
    plain = client.post("/patients/1/predictions", headers=h_doc).json()["prediction"]
    assert sim["prob_peg_6m"]["value"] > plain["prob_peg_6m"]["value"]   # what-if més greu -> més risc


def test_provider_failure_returns_stale_not_error(client, monkeypatch, db):
    import app.services.prediction as svc
    h_doc = login(client, "dr-house", "docpw")
    client.post("/patients/1/visits", json={"date": "2027-01-10", "bulbar_alsfrs": 10}, headers=h_doc)
    monkeypatch.setattr(svc, "get_provider", lambda: (_ for _ in ()).throw(RuntimeError("caigut")))
    r = client.post("/patients/1/visits", json={"date": "2027-02-10", "bulbar_alsfrs": 9}, headers=h_doc)
    assert r.status_code == 201                       # l'endpoint respon igualment
    assert r.json()["prediction_stale"] is True
    assert "caigut" in r.json()["prediction_error"]
    assert r.json()["prediction"]["prob_peg_6m"]       # última predicció marcada stale


def test_summary_charts_and_feedback(client, db):
    h_doc = login(client, "dr-house", "docpw")
    h_admin = login(client, "admin", "adminpw")
    client.post("/patients/1/visits", json={"date": "2027-01-10", "bulbar_alsfrs": 10,
                                            "fvc_pct": 80, "weight_kg": 72}, headers=h_doc)
    s = client.get("/patients/1/summary", headers=h_doc).json()
    assert s["latest_prediction"] and s["n_visits"] == 1
    ch = client.get("/patients/1/charts", headers=h_doc).json()
    assert len(ch["series"]) == 1 and ch["series"][0]["source"] == "visit"

    pred_id = db.query(Prediction).filter(Prediction.patient_id == 1).order_by(Prediction.id.desc()).first().id
    r = client.post(f"/predictions/{pred_id}/feedback",
                    json={"error_type": "sobreprediccio", "severity": "lleu",
                          "reason_text": "el pacient menja bé"}, headers=h_doc)
    assert r.status_code == 201
    pend = client.get("/feedback?reviewed=false", headers=h_admin).json()
    assert any(f["prediction_id"] == pred_id for f in pend)
    fid = pend[0]["id"]
    assert client.patch(f"/feedback/{fid}", headers=h_admin).json()["reviewed"] is True
    assert client.get("/feedback?reviewed=false", headers=h_admin).json() == []


def test_patient_cannot_read_others_summary(client):
    h_pat = login(client, "pac1", "patpw")
    assert client.get("/patients/2/summary", headers=h_pat).status_code == 403


def test_predictions_history_endpoint(client):
    h_doc = login(client, "dr-house", "docpw")
    client.post("/patients/1/visits", json={"date": "2027-01-10", "bulbar_alsfrs": 10}, headers=h_doc)
    client.post("/patients/1/visits", json={"date": "2027-02-10", "bulbar_alsfrs": 9}, headers=h_doc)
    rows = client.get("/patients/1/predictions", headers=h_doc).json()
    assert len(rows) == 2 and rows[0]["prob_peg_6m"]["value"] > 0
    h_pat = login(client, "pac1", "patpw")
    assert client.get("/patients/2/predictions", headers=h_pat).status_code == 403
