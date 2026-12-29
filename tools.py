import json
import threading
from datetime import date, datetime
from pathlib import Path
from langchain_core.tools import tool

ARCHIVO_CITAS = Path(__file__).resolve().parent / "citas.json"
BLOQUES_HORARIOS = ["09:00", "10:00", "11:00", "12:00", "14:00", "15:00", "16:00", "17:00", "18:00"]
_citas_lock = threading.Lock()

# Catálogo de servicios técnicos de FodTech, precios en CLP y tiempos estimados.
CATALOGO_SERVICIOS = {
    "formateo_pc": {
        "nombre": "Formateo e instalación de Windows (PC/Notebook)",
        "precio": 25000,
        "detalle": "Incluye drivers actualizados y programas básicos.",
        "tiempo": "2 a 4 horas",
    },
    "formateo_celular": {
        "nombre": "Formateo y configuración de smartphone",
        "precio": 15000,
        "detalle": "Restauración de fábrica y configuración inicial.",
        "tiempo": "1 a 2 horas",
    },
    "antivirus": {
        "nombre": "Instalación y configuración de antivirus",
        "precio": 10000,
        "detalle": "Limpieza básica de malware y protección en tiempo real.",
        "tiempo": "1 hora",
    },
    "recuperacion_datos": {
        "nombre": "Recuperación de datos (disco o pendrive)",
        "precio": 30000,
        "detalle": "Evaluación y rescate de archivos borrados (sujeto a daño físico).",
        "tiempo": "24 a 48 horas",
    },
}


@tool
def consultar_catalogo(servicio: str = "todos") -> str:
    """Consulta el catálogo de servicios técnicos, precios en CLP y tiempos estimados.
    Usa servicio='todos' para listar todo, o una clave como 'formateo_pc', 'formateo_celular', 'antivirus' o 'recuperacion_datos'.
    """
    clave = servicio.lower().strip()
    if clave in ("todos", "todo", ""):
        lineas = ["Servicios disponibles:"]
        for k, v in CATALOGO_SERVICIOS.items():
            lineas.append(f"- [{k}] {v['nombre']}: ${v['precio']:,} CLP | Tiempo: {v['tiempo']} ({v['detalle']})")
        return "\n".join(lineas)

    for k, v in CATALOGO_SERVICIOS.items():
        if clave in k or clave in v["nombre"].lower():
            return f"{v['nombre']}: ${v['precio']:,} CLP. Tiempo estimado: {v['tiempo']}. Detalle: {v['detalle']}"

    return "Servicio no encontrado. Claves válidas: formateo_pc, formateo_celular, antivirus, recuperacion_datos."


@tool
def calcular_presupuesto(claves_servicios: str) -> str:
    """Calcula el precio total en CLP de uno o varios servicios separados por coma.
    Ejemplo: 'formateo_pc, antivirus'.
    """
    items = [x.strip().lower() for x in claves_servicios.split(",") if x.strip()]
    total = 0
    detalle = []
    no_encontrados = []

    for item in items:
        if item in CATALOGO_SERVICIOS:
            srv = CATALOGO_SERVICIOS[item]
            total += srv["precio"]
            detalle.append(f"- {srv['nombre']}: ${srv['precio']:,} CLP")
        else:
            no_encontrados.append(item)

    if not detalle:
        return "No se encontraron servicios válidos. Usa: formateo_pc, formateo_celular, antivirus, recuperacion_datos."

    respuesta = "Resumen del presupuesto:\n" + "\n".join(detalle) + f"\nTotal estimado: ${total:,} CLP."
    if no_encontrados:
        respuesta += f"\n(No se reconocieron: {', '.join(no_encontrados)})"
    return respuesta


# Políticas de FodTech
POLITICAS_FODTECH = {
    "garantia": "Todos los servicios de formateo e instalación tienen 30 días de garantía por fallas de software.",
    "horario": "Atendemos de lunes a sábado, de 09:00 a 19:00 hrs.",
    "pago": "Aceptamos transferencia bancaria, efectivo y pago al momento de entregar el equipo.",
    "respaldo": "El respaldo de archivos personales debe solicitarse antes del formateo; FodTech no se responsabiliza por datos no respaldados.",
}


@tool
def consultar_politicas(consulta: str) -> str:
    """Consulta las políticas, garantías, horarios y medios de pago de FodTech."""
    texto = consulta.lower()
    encontrados = [
        f"- {k.capitalize()}: {v}"
        for k, v in POLITICAS_FODTECH.items()
        if k in texto or any(p in v.lower() for p in texto.split() if len(p) > 3)
    ]
    if not encontrados:
        return "Políticas disponibles:\n" + "\n".join(f"- {k.capitalize()}: {v}" for k, v in POLITICAS_FODTECH.items())
    return "\n".join(encontrados)


def _cargar_citas() -> list[dict]:
    if not ARCHIVO_CITAS.exists():
        return []
    try:
        return json.loads(ARCHIVO_CITAS.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def _guardar_citas(citas: list[dict]) -> None:
    ARCHIVO_CITAS.write_text(
        json.dumps(citas, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


@tool
def ver_horarios_disponibles(fecha: str) -> str:
    """Consulta los bloques horarios disponibles para una fecha en formato YYYY-MM-DD."""
    try:
        f = date.fromisoformat(fecha.strip())
    except ValueError:
        return "Formato de fecha inválido. Usa YYYY-MM-DD (por ejemplo 2026-12-26)."

    if f < date.today():
        return f"La fecha {fecha} ya pasó. Elige desde hoy ({date.today().isoformat()}) en adelante."
    if f.weekday() == 6:  # 6 = domingo
        return f"El {fecha} es domingo y FodTech atiende de lunes a sábado (09:00 a 19:00)."

    citas = _cargar_citas()
    ocupados = {c["hora"] for c in citas if c["fecha"] == fecha.strip() and c["estado"] == "confirmada"}
    libres = [h for h in BLOQUES_HORARIOS if h not in ocupados]

    if not libres:
        return f"No quedan horas disponibles para el {fecha}."
    return f"Horarios disponibles para el {fecha}: {', '.join(libres)}."


@tool
def agendar_hora(
    nombre_cliente: str,
    telefono: str,
    servicio: str,
    fecha: str,
    hora: str,
) -> str:
    """Agenda una hora de soporte técnico en FodTech.
    Requiere: nombre_cliente, telefono, servicio (clave del catálogo o nombre), fecha (YYYY-MM-DD) y hora (HH:MM).
    """
    fecha = fecha.strip()
    hora = hora.strip()

    try:
        f = date.fromisoformat(fecha)
    except ValueError:
        return "Formato de fecha inválido. Usa YYYY-MM-DD."

    if f < date.today():
        return f"No se puede agendar en una fecha pasada ({fecha})."
    if f.weekday() == 6:
        return "No se puede agendar los domingos. Atendemos de lunes a sábado."
    if hora not in BLOQUES_HORARIOS:
        return f"Hora '{hora}' no válida. Bloques disponibles: {', '.join(BLOQUES_HORARIOS)}."

    with _citas_lock:
        citas = _cargar_citas()
        if any(c["fecha"] == fecha and c["hora"] == hora and c["estado"] == "confirmada" for c in citas):
            return f"La hora {hora} del {fecha} ya está reservada. Usa ver_horarios_disponibles para elegir otra."

        id_cita = f"FT-{len(citas) + 1:03d}"
        nueva_cita = {
            "id": id_cita,
            "nombre_cliente": nombre_cliente.strip(),
            "telefono": telefono.strip(),
            "servicio": servicio.strip(),
            "fecha": fecha,
            "hora": hora,
            "estado": "confirmada",
            "creada_en": datetime.now().isoformat(timespec="seconds"),
        }
        citas.append(nueva_cita)
        _guardar_citas(citas)

    return (
        f"Cita confirmada.\n"
        f"Codigo: {id_cita}\n"
        f"Cliente: {nueva_cita['nombre_cliente']}\n"
        f"Telefono: {nueva_cita['telefono']}\n"
        f"Servicio: {nueva_cita['servicio']}\n"
        f"Fecha: {fecha} a las {hora} hrs."
    )


@tool
def cancelar_hora(id_cita: str) -> str:
    """Cancela una cita existente usando su código (por ejemplo FT-001)."""
    codigo = id_cita.strip().upper()
    with _citas_lock:
        citas = _cargar_citas()
        for c in citas:
            if c["id"] == codigo:
                if c["estado"] == "cancelada":
                    return f"La cita {codigo} ya estaba cancelada."
                c["estado"] = "cancelada"
                _guardar_citas(citas)
                return f"La cita {codigo} del {c['fecha']} a las {c['hora']} ha sido cancelada."
    return f"No se encontró ninguna cita con el código {codigo}."


@tool
def buscar_cita(
    id_cita: str = "",
    nombre_cliente: str = "",
    telefono: str = "",
    fecha: str = "",
) -> str:
    """Busca citas confirmadas en FodTech usando el código (ej. FT-001), nombre, teléfono o fecha (YYYY-MM-DD)."""
    citas = _cargar_citas()
    if not citas:
        return "No hay ninguna cita registrada en el sistema."

    codigo = id_cita.strip().upper()
    nombre = nombre_cliente.strip().lower()
    tel = telefono.strip().replace(" ", "")
    f = fecha.strip()

    encontradas = []
    for c in citas:
        if codigo and c["id"].upper() == codigo:
            encontradas.append(c)
            continue
        coincide = False
        if nombre and nombre in c["nombre_cliente"].lower():
            coincide = True
        if tel and tel in c["telefono"].replace(" ", ""):
            coincide = True
        if f and c["fecha"] == f:
            coincide = True
        if coincide:
            encontradas.append(c)

    if not encontradas:
        return "No se encontró ninguna cita registrada con esos datos."

    lineas = ["Citas encontradas:"]
    for i, c in enumerate(encontradas, start=1):
        lineas.append(
            f"Cita {i}: Código: {c['id']} | Cliente: {c['nombre_cliente']} | Teléfono: {c['telefono']} | "
            f"Servicio: {c['servicio']} | Fecha: {c['fecha']} {c['hora']} | Estado: {c['estado']}"
        )
    return "\n".join(lineas)


@tool
def listar_todas_las_citas() -> str:
    """Devuelve todas las citas registradas en citas.json (confirmadas y canceladas)."""
    citas = _cargar_citas()
    if not citas:
        return "No hay ninguna cita registrada en el sistema."
    lineas = ["Todas las citas registradas:"]
    for i, c in enumerate(citas, start=1):
        lineas.append(
            f"Cita {i}: Código: {c['id']} | Cliente: {c['nombre_cliente']} | Teléfono: {c['telefono']} | "
            f"Servicio: {c['servicio']} | Fecha: {c['fecha']} {c['hora']} | Estado: {c['estado']}"
        )
    return "\n".join(lineas)


@tool
def resumen_citas_hoy() -> str:
    """Devuelve las citas agendadas para el día de hoy."""
    hoy = date.today().isoformat()
    citas = _cargar_citas()
    de_hoy = [c for c in citas if c["fecha"] == hoy]
    if not de_hoy:
        return f"Hoy ({hoy}) no tienes citas agendadas."
    lineas = [f"Citas para hoy ({hoy}):"]
    for i, c in enumerate(de_hoy, start=1):
        lineas.append(
            f"Cita {i}: Código: {c['id']} | Cliente: {c['nombre_cliente']} | Teléfono: {c['telefono']} | "
            f"Servicio: {c['servicio']} | Hora: {c['hora']} | Estado: {c['estado']}"
        )
    return "\n".join(lineas)
