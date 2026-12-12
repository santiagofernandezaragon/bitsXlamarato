"""Visites amb els 12 ítems ALSFRS-R, dates clíniques del pacient i id de predicció per al feedback."""
from conftest import login

from app.db_models import Patient, Visit
from app.services.prediction import build_request

ITEMS = {"q1_speech": 3, "q2_salivation": 3, "q3_swallowing": 2, "q4_handwriting": 4,
         "q5_cutting": 4, "q6_dressing": 4, "q7_turning": 4, "q8_walking": 3, "q9_stairs": 3,
         "q10_dyspnea": 4, "q11_orthopnea": 4, "q12_resp_insufficiency": 4}


def test_visit_with_items_computes_bulbar_and_total(client, db):
    h = login(client, "dr-house", "docpw")
    r = client.post("/patients/1/visits", json={"date": "2027-01-10", "alsfrs_items": ITEMS,
                                                "fvc_pct": 80, "weight_kg": 72}, headers=h)
    assert r.status_code == 201, r.text
    v = db.query(Visit).filter(Visit.patient_id == 1).one()
    assert v.bulbar_alsfrs == 8 and v.alsfrs_total == 42 and v.alsfrs_items["q3_swallowing"] == 2
    ch = client.get("/patients/1/charts", headers=h).json()["series"][0]
    assert ch["respiratory"] == 12 and ch["alsfrs_total"] == 42


def test_visit_rejects_bad_items(client):
    h = login(client, "dr-house", "docpw")
    for bad in ({"q1_speech": 5}, {"q99": 3}, {"q1_speech": 2.5}):
        r = client.post("/patients/1/visits", json={"date": "2027-01-10", "alsfrs_items": bad}, headers=h)
        assert r.status_code == 422, bad
    r = client.post("/patients/1/visits", json={"date": "2027-01-10", "alsfrs_items": ITEMS,
                                                "bulbar_alsfrs": 12}, headers=h)
    assert r.status_code == 422 and "no quadra" in r.text


def test_patch_clinical_dates_reaches_the_model_request(client, db):
    h = login(client, "dr-house", "docpw")
    client.post("/patients/1/visits", json={"date": "2027-01-10", "alsfrs_items": ITEMS}, headers=h)
    r = client.patch("/patients/1", json={"onset_date": "2026-02-01", "diagnosis_date": "2026-08-01",
                                          "peg_date": "2027-02-01", "height_cm": 170}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["patient"]["onset_date"] == "2026-02-01" and r.json()["prediction"]
    db.expire_all()
    req = build_request(db.get(Patient, 1), db)
    assert str(req.baseline.onset_date) == "2026-02-01" and str(req.baseline.peg_date) == "2027-02-01"
    assert req.baseline.height_cm == 170
    assert req.history[0].items["q3_swallowing"] == 2
    bad = client.patch("/patients/1", json={"diagnosis_date": "2025-01-01"}, headers=h)
    assert bad.status_code == 422


def test_patient_cannot_patch_and_doctor_needs_access(client):
    assert client.patch("/patients/1", json={"age": 70}, headers=login(client, "pac1", "patpw")).status_code == 403
    assert client.patch("/patients/1", json={"age": 70}, headers=login(client, "dr-who", "docpw")).status_code == 403


def test_create_patient_with_dates(client):
    h = login(client, "dr-house", "docpw")
    r = client.post("/patients", json={"code": "P-200", "sex": "F", "onset_date": "2026-01-01",
                                       "diagnosis_date": "2026-05-01"}, headers=h)
    assert r.status_code == 201 and r.json()["diagnosis_date"] == "2026-05-01"
    r = client.post("/patients", json={"code": "P-201", "onset_date": "2026-05-01",
                                       "diagnosis_date": "2026-01-01"}, headers=h)
    assert r.status_code == 422


def test_summary_exposes_prediction_db_id_for_feedback(client):
    h = login(client, "dr-house", "docpw")
    client.post("/patients/1/visits", json={"date": "2027-01-10", "alsfrs_items": ITEMS}, headers=h)
    s = client.get("/patients/1/summary", headers=h).json()
    pid = s["latest_prediction_db_id"]
    assert isinstance(pid, int)
    r = client.post(f"/predictions/{pid}/feedback", json={"error_type": "sobreprediccio",
                                                         "severity": "lleu"}, headers=h)
    assert r.status_code == 201


def test_fvc_only_what_if_is_not_a_visit(client, db):
    h = login(client, "dr-house", "docpw")
    client.post("/patients/1/visits", json={"date": "2027-01-10", "alsfrs_items": ITEMS,
                                            "fvc_pct": 80}, headers=h)
    req = build_request(db.get(Patient, 1), db, sim={"fvc_pct": 60})
    assert [p.source for p in req.history] == ["visit", "patient"]
    assert req.history[-1].fvc_pct == 60
