"""Fase 6: el pacient NO veu mai prediccions (punt 4 d'appspecs.md) — test de permisos."""
import json

from conftest import login


def test_patient_summary_has_no_prediction(client):
    h_doc = login(client, "dr-house", "docpw")
    h_pat = login(client, "pac1", "patpw")
    client.post("/patients/1/visits", json={"date": "2027-01-10", "bulbar_alsfrs": 9}, headers=h_doc)

    doc = client.get("/patients/1/summary", headers=h_doc).json()
    assert doc["latest_prediction"] is not None and "prob_peg_6m" in doc["latest_prediction"]

    pat = client.get("/patients/1/summary", headers=h_pat).json()
    assert pat["latest_prediction"] is None and pat["latest_prediction_at"] is None
    assert pat["feedback_pending"] == 0
    assert "prob_peg_6m" not in json.dumps(pat)   # ni rastre de la predicció


def test_patient_cannot_list_predictions_nor_recalculate(client):
    h_pat = login(client, "pac1", "patpw")
    assert client.get("/patients/1/predictions", headers=h_pat).status_code == 403
    r = client.post("/patients/1/predictions", headers=h_pat)
    assert r.status_code == 403


def test_patient_can_post_own_entry_but_not_others(client):
    h_pat = login(client, "pac1", "patpw")
    r = client.post("/patients/1/entries", json={"date": "2027-02-01", "weight_kg": 70}, headers=h_pat)
    assert r.status_code == 201
    assert client.post("/patients/2/entries", json={"date": "2027-02-01", "weight_kg": 60},
                       headers=h_pat).status_code == 403


def test_patient_sees_own_charts(client):
    h_doc = login(client, "dr-house", "docpw")
    h_pat = login(client, "pac1", "patpw")
    client.post("/patients/1/entries", json={"date": "2027-02-01", "weight_kg": 70}, headers=h_pat)
    ch = client.get("/patients/1/charts", headers=h_pat).json()
    assert len(ch["series"]) == 1 and ch["series"][0]["weight_kg"] == 70
    assert client.get("/patients/2/charts", headers=h_pat).status_code == 403
