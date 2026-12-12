"""POST /auth/login (JWT) i GET /auth/me — Fase 3."""
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import create_access_token, get_current_user, get_db, hash_password, verify_password
from ..db_models import User
from ..schemas import PatientAccountRequest

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.auth_ref == body.username).first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="credencials incorrectes")
    return TokenResponse(access_token=create_access_token(user))


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(body: PatientAccountRequest, db: Session = Depends(get_db)):
    """El pacient es crea el compte. Sempre amb rol pacient i sense fitxa: no pot veure res fins que
    el seu metge el connecta amb el nom d'usuari."""
    if db.query(User).filter(User.auth_ref == body.username).first():
        raise HTTPException(status_code=409, detail="aquest nom d'usuari ja existeix: tria'n un altre")
    user = User(role="patient", auth_ref=body.username, password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    return TokenResponse(access_token=create_access_token(user))


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "username": user.auth_ref, "role": user.role, "patient_id": user.patient_id}
