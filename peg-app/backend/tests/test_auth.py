"""Fase 3: tests de login JWT, rols i control d'accés a pacients."""
from conftest import login


def test_login_ok_and_me(client):
    h = login(client, "dr-house", "docpw")
    r = client.get("/auth/me", headers=h)
    assert r.status_code == 200 and r.json()["role"] == "doctor"


def test_login_wrong_password(client):
    assert client.post("/auth/login", json={"username": "dr-house", "password": "malament"}).status_code == 401


def test_login_unknown_user(client):
    assert client.post("/auth/login", json={"username": "nadie", "password": "x"}).status_code == 401


def test_no_token_401(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/patients").status_code == 401


def test_only_admin_creates_users(client):
    h_admin = login(client, "admin", "adminpw")
    h_doc = login(client, "dr-house", "docpw")
    body = {"username": "nou", "password": "pw12345", "role": "doctor"}
    assert client.post("/users", json=body, headers=h_doc).status_code == 403
    r = client.post("/users", json=body, headers=h_admin)
    assert r.status_code == 201 and r.json()["role"] == "doctor"


def test_create_patient_user_requires_patient_id(client):
    h_admin = login(client, "admin", "adminpw")
    r = client.post("/users", json={"username": "p2", "password": "pw12345", "role": "patient"},
                    headers=h_admin)
    assert r.status_code == 400
    r = client.post("/users", json={"username": "p2", "password": "pw12345", "role": "patient", "patient_id": 2},
                    headers=h_admin)
    assert r.status_code == 201 and r.json()["patient_id"] == 2


def test_patient_list_scoped_by_role(client):
    h_admin = login(client, "admin", "adminpw")
    h_doc = login(client, "dr-house", "docpw")
    h_pat = login(client, "pac1", "patpw")
    assert len(client.get("/patients", headers=h_admin).json()) == 2
    assert [p["code"] for p in client.get("/patients", headers=h_doc).json()] == ["P-001"]
    assert [p["code"] for p in client.get("/patients", headers=h_pat).json()] == ["P-001"]


def test_patient_access_rules(client):
    h_admin = login(client, "admin", "adminpw")
    h_doc = login(client, "dr-house", "docpw")     # metge del pacient 1
    h_doc2 = login(client, "dr-who", "docpw")       # metge del pacient 2
    h_pat = login(client, "pac1", "patpw")          # vinculat al pacient 1
    assert client.get("/patients/1", headers=h_admin).status_code == 200
    assert client.get("/patients/1", headers=h_doc).status_code == 200
    assert client.get("/patients/1", headers=h_pat).status_code == 200
    # el metge 2 no pot veure el pacient 1
    assert client.get("/patients/1", headers=h_doc2).status_code == 403
    # el pacient no pot veure el pacient 2
    assert client.get("/patients/2", headers=h_pat).status_code == 403
    # el metge 1 no pot veure el pacient 2
    assert client.get("/patients/2", headers=h_doc).status_code == 403
