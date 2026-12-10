import csv
import io
import re

import psycopg
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import get_conn

router = APIRouter()

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CATEGORIES = ("VIP", "Important", "Regular")
MAX_BYTES = 2_000_000
MAX_ROWS = 5000

NAME_COLS = ["name", "full name", "display name", "fullname"]
FIRST_COLS = ["first name", "given name", "firstname"]
LAST_COLS = ["last name", "family name", "surname", "lastname"]
EMAIL_COLS = ["email", "e-mail", "email address", "e-mail address",
              "e-mail 1 - value", "email 1 - value", "primary email"]
CATEGORY_COLS = ["category", "type", "group"]


class ContactIn(BaseModel):
    name: str = ""
    email: str
    category: str = "Regular"
    auto_schedule: bool = False


class ContactPatch(BaseModel):
    name: str | None = None
    category: str | None = None
    auto_schedule: bool | None = None


class ImportIn(BaseModel):
    filename: str = ""
    content: str
    default_category: str = "Regular"
    auto_schedule: bool = False


def _db_error() -> HTTPException:
    return HTTPException(status_code=503, detail="Database unavailable.")


def _all(conn):
    return conn.execute(
        "SELECT id, name, email, category, auto_schedule FROM contacts ORDER BY id"
    ).fetchall()


def _cat(value: str, default: str) -> str:
    first = re.split(r"[,;:]", value or "")[0].strip().lower()
    return {"vip": "VIP", "important": "Important", "regular": "Regular"}.get(first, default)


def _parse_csv(text: str, default: str) -> list[dict]:
    try:
        dialect = csv.Sniffer().sniff(text[:2000], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        raise ValueError("The CSV file has no header row.")
    fields = {f.strip().lower(): f for f in reader.fieldnames if f}
    if not any(n in fields for n in EMAIL_COLS):
        raise ValueError("No email column found. Add a column named email.")

    def pick(row: dict, names: list[str]) -> str:
        for n in names:
            col = fields.get(n)
            if col and (row.get(col) or "").strip():
                return row[col].strip()
        return ""

    rows = []
    for row in reader:
        name = pick(row, NAME_COLS) or f"{pick(row, FIRST_COLS)} {pick(row, LAST_COLS)}".strip()
        rows.append({
            "name": name,
            "email": pick(row, EMAIL_COLS),
            "category": _cat(pick(row, CATEGORY_COLS), default),
        })
    return rows


def _parse_vcard(text: str, default: str) -> list[dict]:
    rows = []
    for block in re.split(r"BEGIN:VCARD", text, flags=re.I)[1:]:
        name = email = cat = ""
        for line in block.splitlines():
            if ":" not in line:
                continue
            up = line.upper()
            value = line.split(":", 1)[1].strip()
            if up.startswith(("FN:", "FN;")):
                name = value
            elif up.startswith("EMAIL") and not email:
                email = value
            elif up.startswith("CATEGORIES"):
                cat = value
        rows.append({"name": name, "email": email, "category": _cat(cat, default)})
    return rows


@router.get("/contacts")
def list_contacts():
    try:
        with get_conn() as conn:
            return {"contacts": _all(conn)}
    except psycopg.Error:
        raise _db_error()


@router.post("/contacts")
def add_contact(c: ContactIn):
    email = c.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Invalid email address.")
    category = c.category if c.category in CATEGORIES else "Regular"
    name = c.name.strip() or email.split("@")[0]
    try:
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO contacts (name, email, category, auto_schedule) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (email) DO UPDATE SET name = EXCLUDED.name, "
                "category = EXCLUDED.category, auto_schedule = EXCLUDED.auto_schedule",
                (name, email, category, c.auto_schedule),
            )
            return {"contacts": _all(conn)}
    except psycopg.Error:
        raise _db_error()


@router.patch("/contacts/{contact_id}")
def patch_contact(contact_id: int, p: ContactPatch):
    sets, vals = [], []
    if p.name is not None and p.name.strip():
        sets.append("name = %s")
        vals.append(p.name.strip())
    if p.category is not None and p.category in CATEGORIES:
        sets.append("category = %s")
        vals.append(p.category)
    if p.auto_schedule is not None:
        sets.append("auto_schedule = %s")
        vals.append(p.auto_schedule)
    if not sets:
        raise HTTPException(status_code=400, detail="Nothing to update.")
    try:
        with get_conn() as conn:
            conn.execute(f"UPDATE contacts SET {', '.join(sets)} WHERE id = %s", (*vals, contact_id))
            return {"contacts": _all(conn)}
    except psycopg.Error:
        raise _db_error()


@router.delete("/contacts/{contact_id}")
def delete_contact(contact_id: int):
    try:
        with get_conn() as conn:
            conn.execute("DELETE FROM contacts WHERE id = %s", (contact_id,))
            return {"contacts": _all(conn)}
    except psycopg.Error:
        raise _db_error()


@router.post("/contacts/import")
def import_contacts(req: ImportIn):
    if len(req.content.encode("utf-8", "ignore")) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="File is too large.")
    default = req.default_category if req.default_category in CATEGORIES else "Regular"
    text = req.content.lstrip("﻿")
    try:
        if "BEGIN:VCARD" in text.upper():
            rows = _parse_vcard(text, default)
        else:
            rows = _parse_csv(text, default)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if len(rows) > MAX_ROWS:
        raise HTTPException(status_code=400, detail=f"Too many rows (max {MAX_ROWS}).")

    imported = skipped = 0
    try:
        with get_conn() as conn:
            for r in rows:
                email = r["email"].strip().lower()
                if not EMAIL_RE.match(email):
                    skipped += 1
                    continue
                name = r["name"].strip() or email.split("@")[0]
                cur = conn.execute(
                    "INSERT INTO contacts (name, email, category, auto_schedule) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (email) DO NOTHING RETURNING id",
                    (name, email, r["category"], req.auto_schedule),
                )
                if cur.fetchone():
                    imported += 1
                else:
                    skipped += 1
            return {"imported": imported, "skipped": skipped, "contacts": _all(conn)}
    except psycopg.Error:
        raise _db_error()
