import base64
import binascii
import csv
import hashlib
import hmac
import io
import json
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Column, Integer, JSON, LargeBinary, MetaData, String, Table, create_engine, insert, select
from sqlalchemy.exc import IntegrityError

STATIC = Path(__file__).parent / "static"
MAX_BODY = 1_650_000
ACCURACY = 20
metadata = MetaData()
visits = Table("hidro_campo_visitas", metadata,
    Column("n", Integer, primary_key=True),
    Column("visita", String(36), nullable=False, unique=True),
    Column("predio", String(100), nullable=False, index=True),
    Column("recibida", String(40), nullable=False), Column("huella", String(64), nullable=False),
    Column("respuestas", JSON, nullable=False), Column("fachada", LargeBinary, nullable=False))
engine = None
keys = {}

@asynccontextmanager
async def lifespan(app):
    global engine
    for role, env in [("campo", "CLAVE_CAMPO"), ("revision", "CLAVE_REVISION")]:
        keys[role] = os.environ.get(env, "")
        if len(keys[role]) < 16:
            raise RuntimeError(f"Configura {env} con al menos 16 caracteres.")
    if keys["campo"] == keys["revision"]:
        raise RuntimeError("Usa claves distintas para campo y revisión.")
    url = os.environ.get("DATABASE_URL", "")
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    if not url or (os.environ.get("RENDER") and not url.startswith("postgresql+psycopg://")):
        raise RuntimeError("Configura DATABASE_URL. En Render se requiere PostgreSQL persistente.")
    engine = create_engine(url, pool_pre_ping=True)
    metadata.create_all(engine)
    try:
        yield
    finally:
        engine.dispose()

app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")

@app.middleware("http")
async def privacy(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(self), camera=(self)"
    response.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    return response

@app.get("/")
def home():
    return FileResponse(STATIC / "campo.html")

@app.get("/revision")
def review():
    return FileResponse(STATIC / "revision.html")

@app.get("/salud")
def health():
    with engine.connect() as conn:
        conn.execute(select(1))
    return {"estado": "disponible"}

def access(role):
    def check(authorization: str = Header(default="")):
        if not hmac.compare_digest(authorization.encode(), ("Bearer " + keys[role]).encode()):
            raise HTTPException(401, "Verifica la clave de " + ("campo." if role == "campo" else "revisión."))
    return check

RequiredText = Annotated[str, Field(min_length=1, max_length=150)]
ShortText = Annotated[str, Field(max_length=200)]
Answer = Literal["Sí", "No", "Sin información"]

class Survey(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid", allow_inf_nan=False)
    visita: UUID
    predio: Annotated[str, Field(max_length=100)] = ""
    brigada: RequiredText
    municipio: RequiredText
    barrio: RequiredText
    direccion: RequiredText
    uso: Literal["Residencial","Comercial","Mixto","Industrial","Oficial","Multiusuario","Multiuso"]
    actividad: ShortText = ""
    habitantes: Annotated[int, Field(ge=0, le=200)] | None = None
    pisos: Annotated[int, Field(ge=1, le=200)]
    material: Literal["Ladrillo a la vista","Pañete o estuco","Concreto","Enchape","Vidrio","Metal","Madera","Mixto","Otro"]
    estado: Literal["Bueno","Regular","Malo","En construcción"]
    descripcion: Annotated[str, Field(min_length=1, max_length=500)]
    agua: Answer
    medidor: Answer
    tanque: Answer
    cajilla: Answer
    horas: Annotated[float, Field(ge=0, le=24)] | None = None
    observaciones: Annotated[str, Field(max_length=800)] = ""
    lat: Annotated[float, Field(ge=-90, le=90)]
    lng: Annotated[float, Field(ge=-180, le=180)]
    precision_m: Annotated[float, Field(gt=0, le=ACCURACY)]
    captura: datetime
    foto: Annotated[str, Field(min_length=4, max_length=1_600_000)]

def normalized_photo(encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
        with Image.open(io.BytesIO(raw), formats=["JPEG"]) as original:
            if max(original.size) > 2400 or min(original.size) < 1:
                raise ValueError()
            clean = ImageOps.exif_transpose(original).convert("RGB")
            clean.thumbnail((1400, 1400))
            result = io.BytesIO()
            clean.save(result, format="JPEG", quality=82)
            return result.getvalue()
    except (ValueError, binascii.Error, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise HTTPException(422, "La foto no se pudo leer. Vuelve a tomarla o elige otra imagen.")

def receipt(row, digest):
    if row.huella != digest:
        raise HTTPException(409, "Esta visita ya se guardó con otras respuestas. Inicia una nueva visita.")
    return {"visita": row.visita, "predio": row.predio, "recibida": row.recibida}

def save(body):
    try:
        survey = Survey.model_validate_json(body)
    except ValidationError as exc:
        field = str(exc.errors(include_input=False)[0]["loc"] or "formulario")
        raise HTTPException(422, f"Revisa el valor del campo {field}.")
    values = survey.model_dump(mode="json")
    digest = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
    visit_id = values.pop("visita")
    lookup = select(visits.c.visita, visits.c.predio, visits.c.huella, visits.c.recibida).where(visits.c.visita == visit_id)
    with engine.connect() as conn:
        previous = conn.execute(lookup).first()
    if previous:
        return receipt(previous, digest)
    now = datetime.now(UTC)
    if survey.captura.tzinfo is None or not -timedelta(seconds=30) <= now - survey.captura <= timedelta(minutes=15):
        raise HTTPException(422, "La ubicación venció o la hora del equipo es incorrecta. Captúrala de nuevo.")
    if survey.horas is not None and survey.agua != "Sí":
        raise HTTPException(422, "Las horas de suministro requieren una respuesta afirmativa en agua de red.")
    photo = normalized_photo(values.pop("foto"))
    parcel = values.pop("predio") or "CAM-" + visit_id.upper()
    stamp = now.isoformat()
    try:
        with engine.begin() as conn:
            conn.execute(insert(visits).values(visita=visit_id, predio=parcel, huella=digest,
                         recibida=stamp, respuestas=values, fachada=photo))
    except IntegrityError:
        with engine.connect() as conn:
            previous = conn.execute(lookup).first()
        if previous:
            return receipt(previous, digest)
        raise
    return {"visita": visit_id, "predio": parcel, "recibida": stamp}

@app.post("/api/visitas", dependencies=[Depends(access("campo"))])
async def submit(request: Request):
    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) + len(body) > MAX_BODY:
            raise HTTPException(413, "La foto supera el tamaño permitido.")
        body.extend(chunk)
    return await run_in_threadpool(save, bytes(body))

@app.get("/api/visitas", dependencies=[Depends(access("revision"))])
def listing(antes: int | None = Query(None, gt=0), predio: str = Query("", max_length=100)):
    q = select(visits.c.n, visits.c.visita, visits.c.predio, visits.c.recibida, visits.c.respuestas)
    if predio.strip():
        q = q.where(visits.c.predio == predio.strip())
    if antes is not None:
        q = q.where(visits.c.n < antes)
    with engine.connect() as conn:
        rows = conn.execute(q.order_by(visits.c.n.desc()).limit(26)).all()
    return {"visitas":[dict(r._mapping) for r in rows[:25]], "siguiente":rows[24].n if len(rows)>25 else None}

def fetch_visit(uid, *cols):
    with engine.connect() as conn:
        row = conn.execute(select(*cols).where(visits.c.visita == str(uid))).first()
    if row is None:
        raise HTTPException(404, "No se encontró la visita.")
    return row

@app.delete("/api/visitas/{uid}", status_code=204, dependencies=[Depends(access("revision"))])
def delete_visit(uid: UUID):
    with engine.begin() as conn:
        conn.execute(visits.delete().where(visits.c.visita == str(uid)))
    return Response(status_code=204)


@app.get("/api/visitas/{uid}/foto", dependencies=[Depends(access("revision"))])
def photograph(uid: UUID):
    row = fetch_visit(uid, visits.c.fachada)
    return Response(row.fachada, media_type="image/jpeg")

FIELDS = "id_predio_demo id_usuario fecha_censo plano zona barrio manzana municipio direccion clase_uso tipo_actividad tipo_punto unidades_habitacionales unidades_no_habitacionales total_unidades numero_familias numero_habitantes tiene_agua horas_servicio tanque_reserva disponibilidad_cajilla clasificacion tiene_medidor lat lng dato_simulado".split()

@app.get("/api/visitas/{uid}/hidro.csv", dependencies=[Depends(access("revision"))])
def export_hidro(uid: UUID):
    row = fetch_visit(uid, visits.c.predio, visits.c.respuestas, visits.c.fachada)
    r = row.respuestas
    missing = [name for name in ("agua","medidor","tanque","cajilla") if r[name] == "Sin información"]
    if missing:
        raise HTTPException(422, "El importador de HIDRO exige Sí o No para " + ", ".join(missing) + ". La visita permanece guardada.")
    census = dict(id_predio_demo=row.predio, id_usuario=r["brigada"], fecha_censo=datetime.fromisoformat(r["captura"]).astimezone(ZoneInfo("America/Bogota")).date(),
        municipio=r["municipio"], barrio=r["barrio"], direccion=r["direccion"], clase_uso=r["uso"], tipo_actividad=r["actividad"],
        numero_habitantes=r["habitantes"], tiene_agua=r["agua"], horas_servicio=r["horas"], tanque_reserva=r["tanque"],
        disponibilidad_cajilla=r["cajilla"], tiene_medidor=r["medidor"], lat=r["lat"], lng=r["lng"], dato_simulado="No")
    out = io.StringIO(newline="")
    census["foto_fachada_jpeg"] = base64.b64encode(row.fachada).decode("ascii")
    writer = csv.DictWriter(out, fieldnames=[*FIELDS, "foto_fachada_jpeg"], delimiter=";", quoting=csv.QUOTE_ALL)
    writer.writeheader()
    writer.writerow(census)
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="HIDRO-{uid}.csv"'})
