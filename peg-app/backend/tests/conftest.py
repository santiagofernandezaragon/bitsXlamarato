import os
import sys
import tempfile
from pathlib import Path

# BD temporal abans d'importar l'app
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkstemp(suffix='.db')[1]}"
os.environ.setdefault("JWT_SECRET", "test-secret")
# el paquet `ela` viu a src/ del repo (pare de peg-app)
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))

import pytest
from fastapi.testclient import TestClient

from app.db import Base, SessionLocal, engine
from app.main import app as api
from app.db_models import Feedback, Patient, PatientEntry, Prediction, User, Visit
from app.auth import hash_password

Base.metadata.create_all(bind=engine)


@pytest.fixture()
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture()
def client(db):
    # usuaris: admin, metge (id 2) amb un pacient (id 1), altre metge (id 3), pacient (id 4)
    for m in (Feedback, Prediction, Visit, PatientEntry, User, Patient):
        db.query(m).delete()
    db.commit()
    admin = User(role="admin", auth_ref="admin", password_hash=hash_password("adminpw"))
    doc = User(role="doctor", auth_ref="dr-house", password_hash=hash_password("docpw"))
    doc2 = User(role="doctor", auth_ref="dr-who", password_hash=hash_password("docpw"))
    db.add_all([admin, doc, doc2]); db.commit()
    p1 = Patient(code="P-001", age=60, sex="M", onset_site="limb", doctor_id=doc.id)
    p2 = Patient(code="P-002", age=55, sex="F", onset_site="bulbar", doctor_id=doc2.id)
    db.add_all([p1, p2]); db.commit()
    pat_user = User(role="patient", auth_ref="pac1", password_hash=hash_password("patpw"), patient_id=p1.id)
    db.add(pat_user); db.commit()
    with TestClient(api) as c:
        yield c


def login(client, username, password):
    r = client.post("/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
