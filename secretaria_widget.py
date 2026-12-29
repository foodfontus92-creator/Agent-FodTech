import sys
from pathlib import Path
import speech_recognition as sr
import sounddevice as sd
import numpy as np
import asyncio
import ctypes
import os
import tempfile
import edge_tts
import re

from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QTextEdit, QLineEdit, QLabel
)
from PyQt6.QtCore import Qt, QPoint, QThread, pyqtSignal
from PyQt6.QtGui import QFont, QPixmap, QPainter, QPainterPath

from agent import consultar_secretaria, cargar_historial

BASE_DIR = Path(__file__).resolve().parent
AVATAR_PATH = next(
    (BASE_DIR / f"stephanie{ext}" for ext in (".png", ".jpg", ".jpeg") if (BASE_DIR / f"stephanie{ext}").exists()),
    BASE_DIR / "stephanie.png"
)

_voz_activa_id = 0


def detener_voz_actual():
    global _voz_activa_id
    _voz_activa_id += 1


def debe_hablar(texto: str) -> bool:
    t = texto.lower()
    # Si es una lista o ficha de datos de agenda, no lo lee en voz alta
    patrones_silencio = [
        "cita 1:",
        "todas las citas registradas",
        "citas encontradas",
        "citas para hoy",
        "horarios disponibles para el",
        "cita confirmada",
        "código: ft-",
        "codigo: ft-",
    ]
    if any(p in t for p in patrones_silencio):
        return False
    return True


def limpiar_texto_para_voz(texto: str) -> str:
    # Quita emojis y símbolos que no deben leerse en voz alta
    texto = re.sub(r"[^\w\sáéíóúÁÉÍÓÚñÑüÜ.,;:!?¿¡()\-+$/]", "", texto)

    # Reemplaza claves y formatos técnicos por texto natural
    texto = texto.replace("YYYY-MM-DD", "año, mes y día")
    texto = texto.replace("HH:MM", "hora y minutos")
    texto = texto.replace("formateo_pc", "formateo de PC")
    texto = texto.replace("formateo_celular", "formateo de celular")
    texto = texto.replace("recuperacion_datos", "recuperación de datos")
    texto = texto.replace("|", ", ")
    texto = texto.replace("_", " ")
    texto = re.sub(r"^\s*-\s*", "", texto, flags=re.MULTILINE)
    return texto.strip()


def crear_avatar_circular(ruta: Path, size: int = 64) -> QPixmap:
    pixmap = QPixmap(str(ruta))
    if pixmap.isNull():
        return QPixmap()
    pixmap = pixmap.scaled(
        size, size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation
    )
    resultado = QPixmap(size, size)
    resultado.fill(Qt.GlobalColor.transparent)
    painter = QPainter(resultado)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addEllipse(0, 0, size, size)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, pixmap)
    painter.end()
    return resultado


class VozHablarWorker(QThread):
    def __init__(self, texto: str):
        super().__init__()
        self.texto = texto
        # Voces suaves y naturales recomendadas:
        # "es-CL-CatalinaNeural" (Chile)
        # "es-MX-DaliaNeural" (México)
        # "es-CO-SalomeNeural" (Colombia)
        self.voz = "es-CL-CatalinaNeural"
        self.mi_id = _voz_activa_id

    def run(self):
        tmp_path = None
        alias = f"stephanie_voz_{self.mi_id}"
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as tmp:
                tmp_path = tmp.name

            async def _generar():
                communicate = edge_tts.Communicate(self.texto, self.voz, rate="+8%", pitch="+0Hz")
                await communicate.save(tmp_path)

            asyncio.run(_generar())

            # Si ya llegó un mensaje nuevo mientras se descargaba el audio, no lo reproduce
            if self.mi_id != _voz_activa_id:
                return

            mci = ctypes.windll.winmm.mciSendStringW
            mci(f'open "{tmp_path}" type mpegvideo alias {alias}', None, 0, None)
            mci(f"play {alias}", None, 0, None)

            estado = ctypes.create_unicode_buffer(64)
            while self.mi_id == _voz_activa_id:
                mci(f"status {alias} mode", estado, 64, None)
                if estado.value != "playing":
                    break
                self.msleep(80)

            mci(f"stop {alias}", None, 0, None)
            mci(f"close {alias}", None, 0, None)
        except Exception as e:
            print(f"Error de voz: {e}")
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass


class MicrofonoWorker(QThread):
    texto_reconocido = pyqtSignal(str)
    error_audio = pyqtSignal(str)

    def run(self):
        recognizer = sr.Recognizer()
        sample_rate = 16000
        duracion = 5  # segundos que graba al pulsar el micrófono
        try:
            grabacion = sd.rec(
                int(duracion * sample_rate),
                samplerate=sample_rate,
                channels=1,
                dtype="int16"
            )
            sd.wait()
            audio = sr.AudioData(grabacion.tobytes(), sample_rate, 2)
            texto = recognizer.recognize_google(audio, language="es-CL")
            self.texto_reconocido.emit(texto)
        except sr.UnknownValueError:
            self.error_audio.emit("No alcancé a entender el audio, boss.")
        except Exception as e:
            self.error_audio.emit(f"Error de micrófono: {e}")


class AgentWorker(QThread):
    respuesta_lista = pyqtSignal(str)

    def __init__(self, pregunta: str, session_id: str = "secretaria_desktop"):
        super().__init__()
        self.pregunta = pregunta
        self.session_id = session_id

    def run(self):
        try:
            resp = consultar_secretaria(self.pregunta, session_id=self.session_id)
        except Exception as e:
            resp = f"Error al consultar a Stephanie: {e}"
        self.respuesta_lista.emit(resp)


class ChatWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Stephanie · Secretaria FodTech")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.resize(390, 500)
        self.voz_activa = True
        self.setStyleSheet("""
            QWidget { background-color: #1e1e2e; color: #f8f8f2; font-family: 'Segoe UI'; }
            QTextEdit {
                background-color: #282a36; border: 1px solid #44475a;
                border-radius: 8px; padding: 8px; font-size: 10pt;
            }
            QLineEdit {
                background-color: #282a36; border: 1px solid #6272a4;
                border-radius: 8px; padding: 6px; font-size: 10pt;
            }
            QPushButton {
                background-color: #3b82f6; color: white; font-weight: bold;
                border-radius: 8px; padding: 6px 10px;
            }
            QPushButton:hover { background-color: #2563eb; }
            QPushButton:disabled { background-color: #44475a; }
        """)

        layout = QVBoxLayout(self)

        # Cabecera con avatar pequeño y botón de voz
        top_row = QHBoxLayout()
        avatar_mini = QLabel()
        pix = crear_avatar_circular(AVATAR_PATH, 32)
        if not pix.isNull():
            avatar_mini.setPixmap(pix)
        top_row.addWidget(avatar_mini)

        header = QLabel("Stephanie · Secretaria FodTech")
        header.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        top_row.addWidget(header)
        top_row.addStretch()

        self.voz_btn = QPushButton("🔊")
        self.voz_btn.setFixedWidth(40)
        self.voz_btn.setToolTip("Activar / desactivar voz de Stephanie")
        self.voz_btn.clicked.connect(self.alternar_voz)
        top_row.addWidget(self.voz_btn)

        layout.addLayout(top_row)

        self.chat_area = QTextEdit()
        self.chat_area.setReadOnly(True)
        layout.addWidget(self.chat_area)

        # Bienvenida limpia manteniendo la memoria en segundo plano
        self._cargar_historial_en_pantalla()

        input_row = QHBoxLayout()
        self.mic_btn = QPushButton("🎤")
        self.mic_btn.setFixedWidth(40)
        self.mic_btn.setToolTip("Hablar por micrófono")
        self.mic_btn.clicked.connect(self.escuchar_microfono)

        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("Escribe o usa el micrófono...")
        self.input_box.returnPressed.connect(self.enviar_mensaje)

        self.send_btn = QPushButton("Enviar")
        self.send_btn.clicked.connect(self.enviar_mensaje)

        input_row.addWidget(self.mic_btn)
        input_row.addWidget(self.input_box)
        input_row.addWidget(self.send_btn)
        layout.addLayout(input_row)

        self.worker = None
        self.mic_worker = None
        self.voz_worker = None

    def _cargar_historial_en_pantalla(self):
        historial = cargar_historial()
        if not historial:
            self.chat_area.append(
                "<b>Stephanie:</b> ¡Hola boss! ¿Cómo estás hoy? "
                "¿Revisamos tu agenda o quieres conversar un rato?<br>"
            )
            return
        self.chat_area.append(
            "<i style='color:#888;'>— Sesión anterior cargada en memoria —</i><br>"
            "<b>Stephanie:</b> ¡Hola de nuevo, boss! Seguimos donde lo dejamos. "
            "¿En qué te ayudo ahora?<br>"
        )

    def alternar_voz(self):
        self.voz_activa = not self.voz_activa
        if not self.voz_activa:
            detener_voz_actual()
        self.voz_btn.setText("🔊" if self.voz_activa else "🔇")

    def escuchar_microfono(self):
        self.mic_btn.setEnabled(False)
        self.mic_btn.setText("...")
        self.input_box.setPlaceholderText("Escuchando...")
        self.mic_worker = MicrofonoWorker()
        self.mic_worker.texto_reconocido.connect(self._on_audio_ok)
        self.mic_worker.error_audio.connect(self._on_audio_error)
        self.mic_worker.start()

    def _on_audio_ok(self, texto: str):
        self.mic_btn.setEnabled(True)
        self.mic_btn.setText("🎤")
        self.input_box.setPlaceholderText("Escribe o usa el micrófono...")
        self.input_box.setText(texto)
        self.enviar_mensaje()

    def _on_audio_error(self, msg: str):
        self.mic_btn.setEnabled(True)
        self.mic_btn.setText("🎤")
        self.input_box.setPlaceholderText("Escribe o usa el micrófono...")
        self.chat_area.append(f"<i>{msg}</i><br>")

    def enviar_mensaje(self):
        texto = self.input_box.text().strip()
        if not texto:
            return
        self.chat_area.append(f"<b>Tú:</b> {texto}")
        self.input_box.clear()
        self.send_btn.setEnabled(False)
        self.mic_btn.setEnabled(False)
        self.input_box.setEnabled(False)

        self.worker = AgentWorker(texto)
        self.worker.respuesta_lista.connect(self.mostrar_respuesta)
        self.worker.start()

    def mostrar_respuesta(self, respuesta: str):
        texto_html = respuesta.replace("\n", "<br>")
        self.chat_area.append(f"<b>Stephanie:</b> {texto_html}<br>")
        self.send_btn.setEnabled(True)
        self.mic_btn.setEnabled(True)
        self.input_box.setEnabled(True)
        self.input_box.setFocus()

        if self.voz_activa and not respuesta.startswith("Error al consultar") and debe_hablar(respuesta):
            detener_voz_actual()
            self.voz_worker = VozHablarWorker(limpiar_texto_para_voz(respuesta))
            self.voz_worker.start()


class SecretariaIcono(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.drag_pos = QPoint()
        self.moved = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.avatar_label = QLabel()
        self.avatar_label.setFixedSize(68, 68)
        self.avatar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar_label.setToolTip("Stephanie · FodTech (Clic: chatear | Doble clic derecho: salir)")

        pix = crear_avatar_circular(AVATAR_PATH, 64)
        if not pix.isNull():
            self.avatar_label.setPixmap(pix)
            self.avatar_label.setStyleSheet("""
                QLabel {
                    border: 2px solid #93c5fd;
                    border-radius: 34px;
                    background-color: transparent;
                }
            """)
        else:
            self.avatar_label.setText("S")
            self.avatar_label.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
            self.avatar_label.setStyleSheet("""
                QLabel {
                    background-color: #2563eb;
                    color: white;
                    border: 3px solid #93c5fd;
                    border-radius: 34px;
                }
            """)

        layout.addWidget(self.avatar_label)
        self.chat_win = ChatWindow()

        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.width() - 95, screen.height() - 105)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.moved = False
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton:
            self.moved = True
            self.move(event.globalPosition().toPoint() - self.drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.moved:
            if self.chat_win.isVisible():
                self.chat_win.hide()
            else:
                self.chat_win.show()
                self.chat_win.raise_()
                self.chat_win.activateWindow()
        event.accept()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            detener_voz_actual()
            QApplication.instance().quit()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    icono = SecretariaIcono()
    icono.show()
    sys.exit(app.exec())
