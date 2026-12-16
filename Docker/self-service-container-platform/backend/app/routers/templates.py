from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, require_roles
from ..models import Template, User
from ..schemas import TemplateIn, TemplateOut

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("", response_model=list[TemplateOut])
def list_templates(db: Session = Depends(get_db), _: User = Depends(current_user)):
    return db.query(Template).order_by(Template.category, Template.name).all()


@router.post("", response_model=TemplateOut, status_code=201)
def create_template(body: TemplateIn, db: Session = Depends(get_db), _: User = Depends(require_roles("admin"))):
    if db.query(Template).filter_by(slug=body.slug).first():
        raise HTTPException(409, "Template slug already exists")
    t = Template(**body.model_dump())
    db.add(t)
    db.commit()
    return t


@router.delete("/{slug}", status_code=204)
def delete_template(slug: str, db: Session = Depends(get_db), _: User = Depends(require_roles("admin"))):
    t = db.query(Template).filter_by(slug=slug).first()
    if not t:
        raise HTTPException(404, "Template not found")
    db.delete(t)
    db.commit()
