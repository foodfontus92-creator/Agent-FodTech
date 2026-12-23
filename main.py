import os
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from agent import consultar_agente

limiter = Limiter(key_func=get_remote_address)
app = FastAPI(title="Asistente FodTech API")
app.state.limiter = limiter

@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={"respuesta": "Has enviado muchos mensajes seguidos. Espera un minuto y vuelve a intentarlo."},
    )

# En local permite localhost/127.0.0.1. En producción agrega a tu .env:
# ALLOWED_ORIGINS=https://fodtech.cl,https://www.fodtech.cl
orig_env = os.getenv("ALLOWED_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000")
ORIGINS = [o.strip() for o in orig_env.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

class ConsultaRequest(BaseModel):
    pregunta: str = Field(..., min_length=1, max_length=500)
    session_id: str = Field(default="cliente_local", min_length=1, max_length=100)

@app.get("/")
def inicio():
    return FileResponse("index.html")

@app.post("/preguntar")
@limiter.limit("10/minute")
def preguntar(request: Request, datos: ConsultaRequest):
    respuesta = consultar_agente(datos.pregunta, session_id=datos.session_id)
    return {
        "session_id": datos.session_id,
        "pregunta": datos.pregunta,
        "respuesta": respuesta,
    }
