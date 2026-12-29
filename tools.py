import json
import secrets
import string
import threading
from datetime import date, datetime
from pathlib import Path

from langchain_core.tools import tool

# Lock global para evitar colisiones al leer/escribir citas.json
_citas_lock = threading.Lock()
ARCHIVO_CITAS = Path(__file__).resolve().parent / "citas.json"
BLOQUES_HORARIOS = ["09:00", "10:00", "11:00", "12:00", "14:00", "15:00", "16:00", "17:00", "18:00"]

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

POLITICAS_FODTECH = {
    "garantia": "Todos los servicios de formateo e instalación tienen 30 días de garantía por fallas de software.",
    "horario": "Atendemos de lunes a sábado, de 09:00 a 19:00 hrs.",
    "pago": "Aceptamos transferencia bancaria, efectivo y pago al momento de entregar el equipo.",
    "respaldo": "El respaldo de archivos personales debe solicitarse antes del formateo; FodTech no se responsabiliza por datos no respaldados.",
}


# --- Helpers internos ---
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


def _generar_codigo_cita(citas_existentes: list[dict]) -> str:
    """Genera un código único no secuencial, ej: FT-A9F2."""
    alfabeto = string.ascii_uppercase + string.digits
    usados = {c["id"] for c in citas_existentes}
    while True:
        codigo = "FT-" + "".join(secrets.choice(alfabeto) for _ in range(4))
        if codigo not in usados:
            return codigo


def _enmascarar_telefono(tel: str) -> str:
    """Oculta dígitos del medio del teléfono para proteger privacidad."""
    limpio = tel.strip().replace(" ", "")
    if len(limpio) <= 4:
        return "****"
    if len(limpio) > 7:
        return limpio[:3] + "****" + limpio[-4:]
    return "****" + limpio[-4:]


def _ultimos_digitos(tel: str, n: int = 8) -> str:
    """Normaliza comparaciones de teléfono quitando espacios, + y guiones."""
    solo_num = "".join(ch for ch in tel if ch.isdigit())
    return solo_num[-n:] if len(solo_num) >= n else solo_num


# --- Herramientas de catálogo y políticas ---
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


# --- Herramientas de agenda (protegidas para clientes) ---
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
    Requiere: nombre_cliente, telefono, servicio, fecha (YYYY-MM-DD) y hora (HH:MM).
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
    if len("".join(ch for ch in telefono if ch.isdigit())) < 8:
        return "Número de teléfono inválido. Debe tener al menos 8 dígitos."

    with _citas_lock:
        citas = _cargar_citas()
        if any(c["fecha"] == fecha and c["hora"] == hora and c["estado"] == "confirmada" for c in citas):
            return f"La hora {hora} del {fecha} ya está reservada. Usa ver_horarios_disponibles para elegir otra."

        id_cita = _generar_codigo_cita(citas)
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
        f"Telefono: {_enmascarar_telefono(nueva_cita['telefono'])}\n"
        f"Servicio: {nueva_cita['servicio']}\n"
        f"Fecha: {fecha} a las {hora} hrs.\n"
        f"Guarda tu codigo {id_cita}, lo necesitaras junto con tu telefono si quieres consultar o cancelar."
    )


@tool
def buscar_cita(
    telefono: str,
    id_cita: str = "",
    nombre_cliente: str = "",
) -> str:
    """Busca una cita en FodTech. Por seguridad exige el teléfono del cliente más el código (ej. FT-A9F2) o el nombre."""
    tel_in = _ultimos_digitos(telefono)
    codigo = id_cita.strip().upper()
    nombre = nombre_cliente.strip().lower()

    if len(tel_in) < 8:
        return "Por seguridad, necesito tu número de teléfono completo (al menos 8 dígitos) para consultar una cita."
    if not codigo and not nombre:
        return "Por seguridad, además del teléfono necesito tu código de cita (ej. FT-A9F2) o el nombre con el que agendaste."

    citas = _cargar_citas()
    encontradas = []
    for c in citas:
        if _ultimos_digitos(c["telefono"]) != tel_in:
            continue
        if (codigo and c["id"].upper() == codigo) or (nombre and nombre in c["nombre_cliente"].lower()):
            encontradas.append(c)

    if not encontradas:
        return "No se encontró ninguna cita que coincida con esos datos."

    lineas = ["Citas encontradas:"]
    for i, c in enumerate(encontradas, start=1):
        lineas.append(
            f"Cita {i}: Código: {c['id']} | Cliente: {c['nombre_cliente']} | "
            f"Teléfono: {_enmascarar_telefono(c['telefono'])} | "
            f"Servicio: {c['servicio']} | Fecha: {c['fecha']} {c['hora']} | Estado: {c['estado']}"
        )
    return "\n".join(lineas)


@tool
def cancelar_hora(id_cita: str, telefono: str) -> str:
    """Cancela una cita existente exigiendo su código (ej. FT-A9F2) y el teléfono con el que fue registrada."""
    codigo = id_cita.strip().upper()
    tel_in = _ultimos_digitos(telefono)

    if len(tel_in) < 8:
        return "Por seguridad, para cancelar necesito el código de la cita y el teléfono con el que se agendó."

    with _citas_lock:
        citas = _cargar_citas()
        for c in citas:
            if c["id"].upper() == codigo:
                if _ultimos_digitos(c["telefono"]) != tel_in:
                    return "Los datos no coinciden con la reserva. Verifica el código y el teléfono."
                if c["estado"] == "cancelada":
                    return f"La cita {codigo} ya estaba cancelada."
                c["estado"] = "cancelada"
                _guardar_citas(citas)
                return f"La cita {codigo} del {c['fecha']} a las {c['hora']} ha sido cancelada."
    return f"No se encontró ninguna cita con el código {codigo}."


# --- Herramientas exclusivas para Stephanie (dueño de FodTech) ---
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
