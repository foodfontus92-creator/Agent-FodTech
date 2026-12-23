from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from agent import consultar_agente

app = FastAPI(title="Asistente FodTech API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ConsultaRequest(BaseModel):
    pregunta: str
    session_id: str = "cliente_local"  # Si no envían uno, usa este por defecto

@app.get("/")
def inicio():
    return FileResponse("index.html")

@app.post("/preguntar")
def preguntar(datos: ConsultaRequest):
    respuesta = consultar_agente(datos.pregunta, session_id=datos.session_id)
    return {
        "session_id": datos.session_id,
        "pregunta": datos.pregunta,
        "respuesta": respuesta,
    }
