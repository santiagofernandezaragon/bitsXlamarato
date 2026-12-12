"""POST /users — només l'admin crea usuaris (Fase 3)."""
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import get_db, hash_password, require_roles
from ..db_models import User

router = APIRouter(prefix="/users", tags=["users"])


class CreateUserRequest(BaseModel):
    username: str
    password: str
    role: str                                   # 'doctor'|'patient'|'admin'
    patient_id: int | None = None               # obligatori si role='patient'


@router.post("", status_code=status.HTTP_201_CREATED)
def create_user(body: CreateUserRequest, db: Session = Depends(get_db),
                admin: User = Depends(require_roles("admin"))):
    if body.role not in ("doctor", "patient", "admin"):
        raise HTTPException(status_code=400, detail="rol no vàlid")
    if body.role == "patient" and body.patient_id is None:
        raise HTTPException(status_code=400, detail="un usuari pacient necessita patient_id")
    if db.query(User).filter(User.auth_ref == body.username).first():
        raise HTTPException(status_code=409, detail="l'usuari ja existeix")
    user = User(role=body.role, auth_ref=body.username,
                password_hash=hash_password(body.password), patient_id=body.patient_id)
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"id": user.id, "username": user.auth_ref, "role": user.role, "patient_id": user.patient_id}
