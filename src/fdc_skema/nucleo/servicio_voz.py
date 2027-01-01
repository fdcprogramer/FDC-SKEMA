"""Asistencia por voz en RAM (PCM entero, STT/TTS) y alertas habladas proactivas."""

from __future__ import annotations

import array
import base64
import json
import os
import re
import shlex
import struct
import subprocess
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QBuffer,
    QIODevice,
    QObject,
    QProcess,
    QRunnable,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtGui import QGuiApplication

QAudio: Any = None
QAudioFormat: Any = None
QAudioSink: Any = None
QAudioSource: Any = None
QMediaDevices: Any = None
QtAudio: Any = None
QTextToSpeech: Any = None

try:
    from PySide6.QtMultimedia import (
        QAudio,
        QAudioFormat,
        QAudioSink,
        QAudioSource,
        QMediaDevices,
        QtAudio,
    )

    MULTIMEDIA_DISPONIBLE = True
except ImportError:
    MULTIMEDIA_DISPONIBLE = False

try:
    from PySide6.QtTextToSpeech import QTextToSpeech

    TTS_QT_DISPONIBLE = True
except ImportError:
    TTS_QT_DISPONIBLE = False

from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import ErrorBovedaBloqueada, GestorBaseDatos
from fdc_skema.nucleo.compuerta_red import CompuertaRed, ErrorRedBloqueada
from fdc_skema.nucleo.servicio_agenda import ServicioAgenda

ESTADO_AUDIO = getattr(QtAudio, "State", getattr(QAudio, "State", None))

# Tabla entera de cuarto de onda sinusoidal (65 puntos, 0..32767; cero coma flotante)
TABLA_CUARTO_SENO_ENTERA: tuple[int, ...] = (
    0, 804, 1608, 2410, 3212, 4011, 4808, 5602,
    6393, 7179, 7962, 8739, 9512, 10278, 11039, 11793,
    12539, 13279, 14010, 14732, 15446, 16151, 16846, 17530,
    18204, 18868, 19519, 20159, 20787, 21403, 22005, 22594,
    23170, 23731, 24279, 24811, 25329, 25832, 26319, 26790,
    27245, 27683, 28105, 28510, 28898, 29268, 29621, 29956,
    30273, 30571, 30852, 31113, 31356, 31580, 31785, 31971,
    32137, 32285, 32412, 32521, 32609, 32678, 32728, 32757,
    32767,
)

UMBRAL_ENERGIA_SILENCIO_ENTERO = 180_000
MS_SILENCIO_CORTE = 1500
MS_MAXIMO_DICTADO = 20000
SEGUNDOS_DESHACER_DICTADO = 15
TIMEOUT_SUBPROCESO_SEG = 15
MAXIMO_BYTES_WAV_STT_HTTP = 1_400_000


def _seno_entero(indice_fase: int, periodo_muestras: int) -> int:
    """Evaluación sinusoidal 100 % entera en [-32767, 32767]."""
    if periodo_muestras <= 0:
        return 0
    pos = (indice_fase % periodo_muestras) * 256 // periodo_muestras
    cuadrante = pos // 64
    offset = pos % 64
    if cuadrante == 0:
        return TABLA_CUARTO_SENO_ENTERA[offset]
    if cuadrante == 1:
        return TABLA_CUARTO_SENO_ENTERA[64 - offset]
    if cuadrante == 2:
        return -TABLA_CUARTO_SENO_ENTERA[offset]
    return -TABLA_CUARTO_SENO_ENTERA[64 - offset]


def generar_tono_pcm_entero(
    perfil: str,
    frecuencia_muestreo: int = 16000,
    canales: int = 1,
) -> bytes:
    """Sintetiza tonos cortos PCM Int16 LE en RAM usando aritmética entera pura."""
    fs = max(8000, int(frecuencia_muestreo))
    ch = max(1, min(int(canales), 2))
    nombre = str(perfil or "confirmacion").strip().lower()

    if nombre == "apertura":
        segmentos = ((520, 0, 70, 9500), (780, 0, 80, 10500))
    elif nombre == "rechazo":
        segmentos = ((280, 0, 100, 11000), (210, 0, 120, 11000))
    elif nombre == "campanilla":
        segmentos = ((880, 1320, 140, 10000), (1174, 1760, 160, 9000))
    else:
        segmentos = ((660, 0, 80, 10000), (880, 0, 110, 10500))

    muestras = array.array("h")
    for freq_a, freq_b, dur_ms, amplitud in segmentos:
        total_m = max(1, (fs * dur_ms) // 1000)
        periodo_a = max(1, fs // max(1, freq_a))
        periodo_b = max(1, fs // freq_b) if freq_b > 0 else 0
        ataque = max(1, total_m // 10)
        caida = max(1, total_m // 3)
        for i in range(total_m):
            env = 1000
            if i < ataque:
                env = (i * 1000) // ataque
            elif i > total_m - caida:
                env = ((total_m - i) * 1000) // caida
            onda = _seno_entero(i, periodo_a)
            if periodo_b > 0:
                onda = (onda * 2 + _seno_entero(i, periodo_b)) // 3
            valor = (onda * amplitud * env) // (32767 * 1000)
            valor = max(-32767, min(32767, valor))
            for _ in range(ch):
                muestras.append(valor)

    return muestras.tobytes()


def empaquetar_wav_pcm16_en_memoria(
    pcm_bytes: bytes,
    frecuencia_muestreo: int = 16000,
    canales: int = 1,
) -> bytes:
    """Construye un archivo WAV PCM 16-bit completo en RAM (sin tocar disco)."""
    fs = max(8000, int(frecuencia_muestreo))
    ch = max(1, int(canales))
    bits = 16
    byte_rate = fs * ch * (bits // 8)
    block_align = ch * (bits // 8)
    tam_datos = len(pcm_bytes)
    cabecera = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + tam_datos,
        b"WAVE",
        b"fmt ",
        16,
        1,
        ch,
        fs,
        byte_rate,
        block_align,
        bits,
        b"data",
        tam_datos,
    )
    return cabecera + pcm_bytes


def energia_cuadratica_pcm16_entera(fragmento: bytes) -> int:
    """Calcula energía cuadrática media en enteros puros para detección de silencio."""
    n_muestras = len(fragmento) // 2
    if n_muestras <= 0:
        return 0
    datos = array.array("h")
    datos.frombytes(fragmento[: n_muestras * 2])
    suma = 0
    for muestra in datos:
        suma += int(muestra) * int(muestra)
    return suma // n_muestras


def _submuestrear_pcm16_entero(
    pcm_bytes: bytes,
    fs_origen: int,
    canales_origen: int,
    fs_destino: int = 16000,
) -> bytes:
    """Convierte PCM Int16 en RAM a mono 16000 Hz mediante decimación entera."""
    if fs_origen == fs_destino and canales_origen == 1:
        return pcm_bytes
    n_total = len(pcm_bytes) // 2
    if n_total <= 0:
        return b""
    entrada = array.array("h")
    entrada.frombytes(pcm_bytes[: n_total * 2])
    ch = max(1, int(canales_origen))
    n_frames = n_total // ch
    if n_frames <= 0:
        return b""

    salida = array.array("h")
    total_dest = max(1, (n_frames * fs_destino) // max(1, fs_origen))
    for i in range(total_dest):
        idx_frame = min(n_frames - 1, (i * fs_origen) // fs_destino)
        base = idx_frame * ch
        if ch == 1:
            salida.append(entrada[base])
        else:
            acum = 0
            for c in range(ch):
                acum += int(entrada[base + c])
            salida.append(acum // ch)
    return salida.tobytes()


def validar_binario_local_ejecutable(ruta_texto: str) -> Path | None:
    """Valida estrictamente que la ruta sea absoluta, existente y ejecutable."""
    limpia = str(ruta_texto or "").strip()
    if not limpia:
        return None
    ruta = Path(limpia)
    if not ruta.is_absolute():
        return None
    if not ruta.is_file() or not os.access(ruta, os.X_OK):
        return None
    return ruta


def _hora_a_minutos(hhmm: str, respaldo: int) -> int:
    partes = str(hhmm or "").strip().split(":")
    if len(partes) != 2:
        return respaldo
    try:
        horas = int(partes[0])
        minutos = int(partes[1])
    except ValueError:
        return respaldo
    if not (0 <= horas <= 23 and 0 <= minutos <= 59):
        return respaldo
    return horas * 60 + minutos


def en_horario_silencioso(
    hora_actual_hhmm: str,
    inicio_hhmm: str = "21:00",
    fin_hhmm: str = "07:30",
) -> bool:
    """Determina si la hora actual cae en Horario Silencioso (soporta cruce de medianoche)."""
    actual = _hora_a_minutos(hora_actual_hhmm, 12 * 60)
    inicio = _hora_a_minutos(inicio_hhmm, 21 * 60)
    fin = _hora_a_minutos(fin_hhmm, 7 * 60 + 30)
    if inicio == fin:
        return False
    if inicio < fin:
        return inicio <= actual < fin
    return actual >= inicio or actual < fin


def interpretar_dictado_agenda(texto: str, fecha_base: date | None = None) -> dict[str, str]:
    """Extrae fecha, hora opcional y título limpio desde una frase dictada."""
    limpio = re.sub(r"\s+", " ", str(texto or "")).strip()
    if not limpio:
        raise ValueError("No se detectó texto en el dictado.")
    base = fecha_base or date.today()
    fecha_obj = base
    minuscula = limpio.lower()
    if "mañana" in minuscula or "tomorrow" in minuscula:
        fecha_obj = base + timedelta(days=1)

    hora_inicio = ""
    coincidencia = re.search(r"\b(\d{1,2}):(\d{2})\b", limpio)
    if coincidencia:
        hh = int(coincidencia.group(1))
        mm = int(coincidencia.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            hora_inicio = f"{hh:02d}:{mm:02d}"
    else:
        coinc_h = re.search(r"\b(?:a las|at)\s+(\d{1,2})\b", minuscula)
        if coinc_h:
            hh = int(coinc_h.group(1))
            if 0 <= hh <= 23:
                hora_inicio = f"{hh:02d}:00"

    return {
        "titulo": limpio[:140],
        "fecha_inicio": fecha_obj.isoformat(),
        "hora_inicio": hora_inicio,
        "tipo_registro": "evento" if hora_inicio else "tarea",
    }


def _es_entorno_offscreen() -> bool:
    try:
        return QGuiApplication.platformName().strip().lower() == "offscreen"
    except Exception:
        return False


class ReproductorTonosRAM(QObject):
    """Reproduce tonos PCM sintetizados en RAM con limpieza segura en IdleState."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._sink_activo: Any = None
        self._buffer_activo: QBuffer | None = None

    def reproducir_perfil(self, perfil: str) -> bool:
        if (
            not MULTIMEDIA_DISPONIBLE
            or _es_entorno_offscreen()
            or QMediaDevices is None
            or QAudioFormat is None
            or QAudioSink is None
        ):
            return False
        try:
            dispositivo = QMediaDevices.defaultAudioOutput()
            if dispositivo is None or dispositivo.isNull():
                return False
            fmt = QAudioFormat()
            fmt.setSampleRate(16000)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            if not dispositivo.isFormatSupported(fmt):
                pref = dispositivo.preferredFormat()
                fs = int(pref.sampleRate()) if int(pref.sampleRate()) > 0 else 48000
                ch = max(1, min(int(pref.channelCount()), 2))
                fmt.setSampleRate(fs)
                fmt.setChannelCount(ch)
                fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
                if not dispositivo.isFormatSupported(fmt):
                    return False

            pcm = generar_tono_pcm_entero(
                perfil,
                frecuencia_muestreo=int(fmt.sampleRate()),
                canales=int(fmt.channelCount()),
            )
            self.detener()
            buf = QBuffer(self)
            buf.setData(pcm)
            buf.open(QIODevice.OpenModeFlag.ReadOnly)
            sink = QAudioSink(dispositivo, fmt, self)
            sink.stateChanged.connect(self._al_cambiar_estado_sink)
            self._buffer_activo = buf
            self._sink_activo = sink
            sink.start(buf)
            return True
        except Exception:
            self.detener()
            return False

    def _al_cambiar_estado_sink(self, estado: Any) -> None:
        if ESTADO_AUDIO is None:
            return
        if estado in (ESTADO_AUDIO.IdleState, ESTADO_AUDIO.StoppedState):
            self.detener()

    def detener(self) -> None:
        if self._sink_activo is not None:
            try:
                self._sink_activo.stop()
            except Exception:
                pass
            self._sink_activo = None
        if self._buffer_activo is not None:
            try:
                self._buffer_activo.close()
            except Exception:
                pass
            self._buffer_activo = None


class MotorTTS(QObject):
    """Sintetizador hablado persistente (QTextToSpeech + fallback binario CLI local)."""

    def __init__(self, gestor_ajustes: GestorAjustes, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.gestor_ajustes = gestor_ajustes
        self._tts: Any = None
        self._cola_pendiente: list[str] = []
        self._proceso_cli: QProcess | None = None
        self._inicializar_motor_qt()

    def _inicializar_motor_qt(self) -> None:
        if not TTS_QT_DISPONIBLE or _es_entorno_offscreen() or QTextToSpeech is None:
            return
        try:
            motores = [str(m) for m in QTextToSpeech.availableEngines()]
            motores_reales = [m for m in motores if m != "mock"]
            if not motores_reales:
                return
            self._tts = QTextToSpeech(motores_reales[0], self)
            self._tts.stateChanged.connect(self._al_cambiar_estado_tts)
        except Exception:
            self._tts = None

    def _al_cambiar_estado_tts(self, estado: Any) -> None:
        if QTextToSpeech is None or self._tts is None:
            return
        if estado == QTextToSpeech.State.Ready and self._cola_pendiente:
            siguiente = self._cola_pendiente.pop(0)
            try:
                self._tts.say(siguiente)
            except Exception:
                self._hablar_cli_local(siguiente)
        elif estado == QTextToSpeech.State.Error and self._cola_pendiente:
            siguiente = self._cola_pendiente.pop(0)
            self._hablar_cli_local(siguiente)

    def _detener_proceso_cli(self) -> None:
        if self._proceso_cli is None:
            return
        proceso = self._proceso_cli
        self._proceso_cli = None
        try:
            if proceso.state() != QProcess.ProcessState.NotRunning:
                proceso.kill()
                proceso.waitForFinished(300)
            proceso.deleteLater()
        except Exception:
            return

    def _hablar_cli_local(self, texto: str) -> bool:
        ruta_conf = self.gestor_ajustes.voz_ruta_binario_tts
        ruta = validar_binario_local_ejecutable(ruta_conf)
        if ruta is None and not ruta_conf:
            ruta = validar_binario_local_ejecutable("/usr/bin/spd-say")
        if ruta is None:
            return False
        self._detener_proceso_cli()
        try:
            proceso = QProcess(self)
            nombre = ruta.name.lower()
            if "spd-say" in nombre:
                proceso.start(str(ruta), ["--", texto])
            else:
                proceso.start(str(ruta), [])
                if proceso.waitForStarted(2000):
                    proceso.write(texto.encode("utf-8"))
                    proceso.closeWriteChannel()
            self._proceso_cli = proceso
            return True
        except Exception:
            return False

    def hablar(self, texto: str) -> bool:
        limpio = str(texto or "").strip()
        if not limpio:
            return False
        if self.gestor_ajustes.voz_motor_tts == "cli_local":
            return self._hablar_cli_local(limpio)
        if self._tts is not None and QTextToSpeech is not None:
            try:
                estado = self._tts.state()
                if estado == QTextToSpeech.State.Error:
                    return self._hablar_cli_local(limpio)
                if estado == QTextToSpeech.State.Ready:
                    self._tts.say(limpio)
                    return True
                self._cola_pendiente.append(limpio)
                return True
            except Exception:
                return self._hablar_cli_local(limpio)
        return self._hablar_cli_local(limpio)

    def cerrar(self) -> None:
        self._cola_pendiente.clear()
        if self._tts is not None:
            try:
                self._tts.stop()
                self._tts.deleteLater()
            except Exception:
                pass
            self._tts = None
        self._detener_proceso_cli()


class CapturadorVozRAM(QObject):
    """Captura micrófono en RAM con corte por silencio (1500 ms) y tope de 20 s."""

    captura_finalizada = Signal(bytes)
    captura_fallida = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._source: Any = None
        self._io: Any = None
        self._buffer_ram = bytearray()
        self._fs_activo = 16000
        self._canales_activos = 1
        self._ms_silencio = 0
        self._detecto_voz = False
        self._ms_totales = 0
        self._activo = False
        self._reloj_tope = QTimer(self)
        self._reloj_tope.setSingleShot(True)
        self._reloj_tope.timeout.connect(self.detener_y_emitir)

    @property
    def esta_capturando(self) -> bool:
        return self._activo

    def iniciar(self) -> bool:
        if (
            not MULTIMEDIA_DISPONIBLE
            or _es_entorno_offscreen()
            or QMediaDevices is None
            or QAudioFormat is None
            or QAudioSource is None
        ):
            self.captura_fallida.emit("Subsistema QtMultimedia no disponible.")
            return False
        try:
            disp = QMediaDevices.defaultAudioInput()
            if disp is None or disp.isNull():
                self.captura_fallida.emit("No se detectó micrófono disponible.")
                return False
            fmt = QAudioFormat()
            fmt.setSampleRate(16000)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            if not disp.isFormatSupported(fmt):
                pref = disp.preferredFormat()
                fs = int(pref.sampleRate()) if int(pref.sampleRate()) > 0 else 48000
                ch = max(1, min(int(pref.channelCount()), 2))
                fmt.setSampleRate(fs)
                fmt.setChannelCount(ch)
                fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
                if not disp.isFormatSupported(fmt):
                    self.captura_fallida.emit("Formato de micrófono no soportado.")
                    return False

            self._fs_activo = int(fmt.sampleRate())
            self._canales_activos = int(fmt.channelCount())
            self._buffer_ram.clear()
            self._ms_silencio = 0
            self._detecto_voz = False
            self._ms_totales = 0
            self._source = QAudioSource(disp, fmt, self)
            self._io = self._source.start()
            if self._io is None:
                self.captura_fallida.emit("No se pudo iniciar la captura de audio.")
                return False
            self._io.readyRead.connect(self._leer_fragmento)
            self._activo = True
            self._reloj_tope.start(MS_MAXIMO_DICTADO)
            return True
        except Exception as error:
            self.cancelar()
            self.captura_fallida.emit(str(error))
            return False

    def _leer_fragmento(self) -> None:
        if not self._activo or self._io is None:
            return
        datos = bytes(self._io.readAll())
        if not datos:
            return
        self._buffer_ram.extend(datos)
        bytes_por_seg = max(1, self._fs_activo * self._canales_activos * 2)
        dur_ms = max(10, (len(datos) * 1000) // bytes_por_seg)
        self._ms_totales += dur_ms
        energia = energia_cuadratica_pcm16_entera(datos)
        if energia >= UMBRAL_ENERGIA_SILENCIO_ENTERO:
            self._detecto_voz = True
            self._ms_silencio = 0
        else:
            self._ms_silencio += dur_ms
            if (self._detecto_voz and self._ms_silencio >= MS_SILENCIO_CORTE) or (
                self._ms_totales >= 3500 and self._ms_silencio >= MS_SILENCIO_CORTE
            ):
                self.detener_y_emitir()

    def detener_y_emitir(self) -> None:
        if not self._activo:
            return
        self._activo = False
        self._reloj_tope.stop()
        if self._source is not None:
            try:
                self._source.stop()
            except Exception:
                pass
            self._source = None
        self._io = None
        pcm_16k = _submuestrear_pcm16_entero(
            bytes(self._buffer_ram), self._fs_activo, self._canales_activos, 16000
        )
        self._buffer_ram.clear()
        wav = empaquetar_wav_pcm16_en_memoria(pcm_16k, 16000, 1)
        self.captura_finalizada.emit(wav)

    def cancelar(self) -> None:
        self._activo = False
        self._reloj_tope.stop()
        if self._source is not None:
            try:
                self._source.stop()
            except Exception:
                pass
            self._source = None
        self._io = None
        self._buffer_ram.clear()


class _SenalesTareaSTT(QObject):
    """Señales Qt para entregar el resultado STT al hilo principal sin bloquear la UI."""

    completado = Signal(str)
    fallido = Signal(str)


class _TareaTranscripcionSTT(QRunnable):
    """Ejecuta la transcripción STT en QThreadPool fuera del hilo GUI de Qt."""

    def __init__(self, transcribidor: "TranscribidorSTT", wav_bytes: bytes) -> None:
        super().__init__()
        self._transcribidor = transcribidor
        self._wav_bytes = wav_bytes
        self.senales = _SenalesTareaSTT()

    def run(self) -> None:
        try:
            texto = self._transcribidor.transcribir_wav_en_ram(self._wav_bytes)
            if not texto:
                raise ValueError("No se obtuvo transcripción de voz.")
            self.senales.completado.emit(texto)
        except Exception as error:
            self.senales.fallido.emit(str(error))


class TranscribidorSTT:
    """Transcribe bytes WAV en RAM mediante binario CLI local (stdin) o CompuertaRed."""

    def __init__(self, gestor_ajustes: GestorAjustes, compuerta: CompuertaRed) -> None:
        self.gestor_ajustes = gestor_ajustes
        self.compuerta = compuerta

    def transcribir_wav_en_ram(self, wav_bytes: bytes) -> str:
        if self.gestor_ajustes.voz_motor_stt == "http_remoto":
            if not self.gestor_ajustes.permiso_internet:
                raise ErrorRedBloqueada("Activa el permiso de Internet para usar STT HTTP.")
            url = self.gestor_ajustes.voz_url_stt_http.strip()
            if not url:
                raise ValueError("Configura la URL del endpoint STT en Integración.")
            if len(wav_bytes) > MAXIMO_BYTES_WAV_STT_HTTP:
                raise ValueError("El audio WAV excede el límite seguro en RAM para STT HTTP.")
            audio_b64 = base64.b64encode(wav_bytes).decode("ascii")
            cuerpo = json.dumps(
                {
                    "formato": "wav_pcm16",
                    "frecuencia_hz": 16000,
                    "canales": 1,
                    "tamano_bytes": len(wav_bytes),
                    "audio_wav_base64": audio_b64,
                }
            ).encode("utf-8")
            peticion = urllib.request.Request(
                url,
                data=cuerpo,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "FDC-SKEMA",
                },
                method="POST",
            )
            crudo = self.compuerta.solicitud(peticion, timeout=TIMEOUT_SUBPROCESO_SEG)
            respuesta = json.loads(crudo.decode("utf-8", errors="ignore") or "{}")
            if isinstance(respuesta, dict):
                return str(respuesta.get("texto") or respuesta.get("text") or "").strip()
            return ""

        ruta_bin = validar_binario_local_ejecutable(self.gestor_ajustes.voz_ruta_binario_stt)
        if ruta_bin is None:
            raise ValueError("Configura una ruta absoluta ejecutable válida para el motor STT local.")

        args = shlex.split(self.gestor_ajustes.voz_argumentos_stt) if self.gestor_ajustes.voz_argumentos_stt else []
        try:
            resultado = subprocess.run(
                [str(ruta_bin), *args],
                input=wav_bytes,
                capture_output=True,
                timeout=TIMEOUT_SUBPROCESO_SEG,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise TimeoutError("El motor STT local superó el límite de 15 segundos.") from error
        except OSError as error:
            raise OSError("No se pudo iniciar el binario local de transcripción STT.") from error

        salida = resultado.stdout.decode("utf-8", errors="ignore").strip()
        if resultado.returncode != 0 and not salida:
            detalle = resultado.stderr.decode("utf-8", errors="ignore").strip()
            raise OSError(detalle or "El motor STT local finalizó con error.")
        if salida.startswith("{"):
            try:
                datos = json.loads(salida)
                if isinstance(datos, dict):
                    return str(datos.get("text") or datos.get("texto") or "").strip()
            except json.JSONDecodeError:
                pass
        return salida


class ServicioVoz(QObject):
    """Orquesta comandos por voz en segundo plano, alertas proactivas habladas y candado de bóveda."""

    estado_visual_cambiado = Signal(str, bool)
    actividad_dictada = Signal(int, str)
    accion_control_solicitada = Signal(str)

    def __init__(
        self,
        gestor_ajustes: GestorAjustes,
        gestor_bd: GestorBaseDatos,
        compuerta: CompuertaRed,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.gestor_ajustes = gestor_ajustes
        self.gestor_bd = gestor_bd
        self.compuerta = compuerta
        self.reproductor = ReproductorTonosRAM(self)
        self.motor_tts = MotorTTS(gestor_ajustes, self)
        self.capturador = CapturadorVozRAM(self)
        self.transcribidor = TranscribidorSTT(gestor_ajustes, compuerta)
        self.capturador.captura_finalizada.connect(self._procesar_wav_dictado)
        self.capturador.captura_fallida.connect(self._al_fallar_captura)
        self._anuncios_emitidos: set[str] = set()
        self._ultimo_evento_dictado_id: int | None = None
        self._expiracion_deshacer_mono: int = 0
        self._tarea_stt_activa: _TareaTranscripcionSTT | None = None

    def _boveda_bloqueada(self) -> bool:
        return bool(self.gestor_bd.tiene_boveda and not self.gestor_bd.boveda_desbloqueada)

    def puede_emitir_voz_ahora(self, momento: datetime | None = None) -> bool:
        if not self.gestor_ajustes.voz_habilitada or self.gestor_ajustes.voz_silenciada_temporal:
            return False
        if self.gestor_ajustes.voz_horario_silencioso_activo:
            ahora = momento or datetime.now(timezone.utc).astimezone()
            if en_horario_silencioso(
                ahora.strftime("%H:%M"),
                self.gestor_ajustes.voz_silencio_inicio,
                self.gestor_ajustes.voz_silencio_fin,
            ):
                return False
        return True

    def probar_sonido_y_voz(self) -> dict[str, bool]:
        tono_ok = self.reproductor.reproducir_perfil("campanilla")
        voz_ok = self.motor_tts.hablar("Prueba de asistencia por voz de FDC-SKEMA activa.")
        return {"tono": tono_ok, "voz": voz_ok}

    def alternar_dictado_rapido(self) -> bool:
        """Atiende --dictar-voz / Ctrl+Alt+M incluso con la app minimizada u oculta."""
        if not self.gestor_ajustes.voz_habilitada or not self.gestor_ajustes.voz_dictado_habilitado:
            self.estado_visual_cambiado.emit(
                "Activa Asistencia por Voz en Configuración → Integración",
                False,
            )
            return False
        if self._boveda_bloqueada():
            self.reproductor.reproducir_perfil("rechazo")
            if self.puede_emitir_voz_ahora():
                self.motor_tts.hablar("Bóveda bloqueada")
            self.estado_visual_cambiado.emit("Bóveda bloqueada", False)
            return False
        if self.capturador.esta_capturando:
            self.capturador.detener_y_emitir()
            return True
        self.reproductor.reproducir_perfil("apertura")
        iniciado = self.capturador.iniciar()
        if iniciado:
            self.estado_visual_cambiado.emit("Escuchando comando de voz…", False)
        return iniciado

    def _al_fallar_captura(self, motivo: str) -> None:
        self.reproductor.reproducir_perfil("rechazo")
        self.estado_visual_cambiado.emit(motivo, False)

    def _procesar_wav_dictado(self, wav_bytes: bytes) -> None:
        if self._boveda_bloqueada():
            self.reproductor.reproducir_perfil("rechazo")
            return
        tarea = _TareaTranscripcionSTT(self.transcribidor, wav_bytes)
        self._tarea_stt_activa = tarea
        tarea.senales.completado.connect(self._al_completar_transcripcion_stt)
        tarea.senales.fallido.connect(self._al_fallar_transcripcion_stt)
        QThreadPool.globalInstance().start(tarea)

    def _al_completar_transcripcion_stt(self, texto: str) -> None:
        self._tarea_stt_activa = None
        if self._boveda_bloqueada():
            self.reproductor.reproducir_perfil("rechazo")
            return
        try:
            self.ejecutar_comando_voz(texto)
        except Exception as error:
            self.reproductor.reproducir_perfil("rechazo")
            self.estado_visual_cambiado.emit(str(error), False)

    def _responder_por_voz(self, mensaje: str, permitir_deshacer: bool = False) -> None:
        self.reproductor.reproducir_perfil("confirmacion")
        if self.gestor_ajustes.voz_confirmacion_hablada and self.puede_emitir_voz_ahora():
            QTimer.singleShot(250, lambda msg=mensaje: self.motor_tts.hablar(msg))
        self.estado_visual_cambiado.emit(mensaje, permitir_deshacer)

    def ejecutar_comando_voz(
        self,
        texto: str,
        ambito_defecto: str = "personal",
    ) -> dict[str, Any]:
        """Interpreta y ejecuta comandos de asistencia por voz incluso con la app minimizada."""
        if self._boveda_bloqueada():
            self.reproductor.reproducir_perfil("rechazo")
            raise ErrorBovedaBloqueada("Bóveda bloqueada")

        limpio = re.sub(r"\s+", " ", str(texto or "")).strip()
        if not limpio:
            raise ValueError("No se detectó texto en el comando de voz.")
        bajo = limpio.lower()
        ambito_cmd = (
            "negocio"
            if any(p in bajo for p in ("negocio", "empresa", "business"))
            else ambito_defecto
        )

        # 1. Control de ventanas y seguridad por voz
        if any(p in bajo for p in ("abrir personal", "open personal")):
            self.accion_control_solicitada.emit("abrir_personal")
            self._responder_por_voz("Abriendo ámbito Personal")
            return {"accion": "control", "objetivo": "abrir_personal"}
        if any(p in bajo for p in ("abrir negocio", "abrir empresa", "open business")):
            self.accion_control_solicitada.emit("abrir_negocio")
            self._responder_por_voz("Abriendo ámbito Negocio")
            return {"accion": "control", "objetivo": "abrir_negocio"}
        if any(p in bajo for p in ("mostrar agenda", "traer agenda", "show calendar")):
            self.accion_control_solicitada.emit("mostrar_agenda")
            self._responder_por_voz("Mostrando agenda")
            return {"accion": "control", "objetivo": "mostrar_agenda"}
        if any(p in bajo for p in ("enviar al fondo", "minimizar", "ocultar agenda", "minimize")):
            self.accion_control_solicitada.emit("enviar_fondo")
            self._responder_por_voz("Aplicación enviada al fondo")
            return {"accion": "control", "objetivo": "enviar_fondo"}
        if any(p in bajo for p in ("bloquear bóveda", "bloquear boveda", "lock vault")):
            self.accion_control_solicitada.emit("bloquear_boveda")
            self._responder_por_voz("Bloqueando bóveda")
            return {"accion": "control", "objetivo": "bloquear_boveda"}

        # 2. Consultas habladas en segundo plano (sin abrir ventana)
        if any(p in bajo for p in ("pendiente hoy", "pendientes hoy", "agenda de hoy", "resumen de hoy", "schedule today")):
            hoy = date.today().isoformat()
            resumen = ServicioAgenda(self.gestor_bd).obtener_resumen_dia(hoy)
            n_ev = len(resumen.eventos)
            n_comp = len(resumen.compromisos)
            msg = f"Hoy tienes {n_ev} actividades y {n_comp} compromisos financieros."
            if resumen.eventos:
                msg += f" Próximo: {resumen.eventos[0].titulo}."
            self._responder_por_voz(msg)
            return {"accion": "consulta_agenda", "eventos": n_ev, "compromisos": n_comp, "mensaje": msg}

        if any(p in bajo for p in ("cuál es mi saldo", "cual es mi saldo", "mi saldo", "liquidez", "my balance")):
            from fdc_skema.nucleo.base_datos import formatear_monto_contable
            from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

            sf = ServicioFinanzas(self.gestor_bd)
            saldos = sf.obtener_saldos_cuentas(ambito=ambito_cmd)
            if not saldos:
                msg = "No hay cuentas activas registradas en este ámbito."
            else:
                partes = [
                    f"{s['nombre']}: {formatear_monto_contable(s['saldo_actual'])} {s['codigo_moneda']}"
                    for s in saldos[:3]
                ]
                msg = "Saldos disponibles: " + "; ".join(partes)
            self._responder_por_voz(msg)
            return {"accion": "consulta_saldo", "cuentas": len(saldos), "mensaje": msg}

        # 3. Registro rápido financiero (Decimal puro)
        m_fin = re.search(
            r"\b(?:registrar|anotar|agregar)\s+(gasto|ingreso)\s+(?:de\s+)?([0-9]+(?:[.,][0-9]+)?)\s*(?:(?:en|por|de)\s+(.+))?$",
            bajo,
        )
        if m_fin:
            from fdc_skema.nucleo.base_datos import convertir_a_decimal, formatear_monto_contable
            from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

            tipo_mov = m_fin.group(1)
            monto_dec = convertir_a_decimal(m_fin.group(2))
            concepto = (m_fin.group(3) or f"{tipo_mov.capitalize()} por voz").strip().capitalize()
            sf = ServicioFinanzas(self.gestor_bd)
            cuentas = sf.listar_cuentas(ambito=ambito_cmd, solo_activas=True) or sf.listar_cuentas(solo_activas=True)
            if not cuentas:
                raise ValueError("Crea al menos una cuenta activa para registrar movimientos por voz.")
            cta = cuentas[0]
            id_mov = sf.agregar_movimiento(
                fecha=date.today().isoformat(),
                tipo=tipo_mov,
                id_cuenta_origen=int(cta["id"]),
                monto=monto_dec,
                ambito=str(cta["ambito"]),
                estado_pago="pagado",
                codigo_moneda=str(cta["codigo_moneda"]),
                descripcion=concepto,
                etiqueta="voz",
            )
            msg = f"Registrado {tipo_mov} de {formatear_monto_contable(monto_dec)} {cta['codigo_moneda']} ({concepto})"
            self._responder_por_voz(msg)
            self.actividad_dictada.emit(id_mov, msg)
            return {"accion": "movimiento", "id": id_mov, "tipo": tipo_mov, "monto": str(monto_dec)}

        # 4. Captura rápida en Tablero Kanban
        m_kan = re.match(r"^(?:kanban|tablero)\s+(.+)$", limpio, flags=re.IGNORECASE)
        if m_kan:
            from fdc_skema.nucleo.servicio_kanban import ServicioKanban

            titulo_k = m_kan.group(1).strip()
            id_k = ServicioKanban(self.gestor_bd).crear_tarjeta(ambito=ambito_cmd, titulo=titulo_k)
            msg = f"Añadido a Kanban ({ambito_cmd}): {titulo_k}"
            self._responder_por_voz(msg)
            self.actividad_dictada.emit(id_k, msg)
            return {"accion": "kanban", "id": id_k, "titulo": titulo_k}

        # 5. Por defecto: anotar actividad/evento en agenda
        id_ev = self.anotar_texto_dictado(limpio, ambito=ambito_cmd)
        return {"accion": "agenda", "id": id_ev, "titulo": limpio}

    def _al_fallar_transcripcion_stt(self, motivo: str) -> None:
        self._tarea_stt_activa = None
        self.reproductor.reproducir_perfil("rechazo")
        self.estado_visual_cambiado.emit(motivo, False)

    def anotar_texto_dictado(self, texto: str, ambito: str = "personal") -> int:
        """Registra en agenda una actividad dictada y habilita deshacer por 15 s."""
        if self._boveda_bloqueada():
            self.reproductor.reproducir_perfil("rechazo")
            raise ErrorBovedaBloqueada("Bóveda bloqueada")
        datos = interpretar_dictado_agenda(texto)
        servicio = ServicioAgenda(self.gestor_bd)
        id_evento = servicio.agregar_evento(
            titulo=datos["titulo"],
            fecha_inicio=datos["fecha_inicio"],
            hora_inicio=datos["hora_inicio"],
            tipo_registro=datos["tipo_registro"],
            ambito=ambito,
            notas="Anotado mediante dictado rápido por voz",
        )
        self._ultimo_evento_dictado_id = id_evento
        self._expiracion_deshacer_mono = int(time.monotonic()) + SEGUNDOS_DESHACER_DICTADO
        if self.gestor_ajustes.voz_confirmacion_hablada:
            self.reproductor.reproducir_perfil("confirmacion")
            if self.puede_emitir_voz_ahora():
                QTimer.singleShot(
                    250,
                    lambda msg=f"Anotado: {datos['titulo']}": self.motor_tts.hablar(msg),
                )
        self.estado_visual_cambiado.emit(f"Anotado: {datos['titulo']}", True)
        self.actividad_dictada.emit(id_evento, datos["titulo"])
        return id_evento

    def puede_deshacer_ultimo_dictado(self) -> bool:
        return (
            self._ultimo_evento_dictado_id is not None
            and int(time.monotonic()) <= self._expiracion_deshacer_mono
        )

    def deshacer_ultimo_dictado(self) -> bool:
        if not self.puede_deshacer_ultimo_dictado() or self._boveda_bloqueada():
            return False
        id_objetivo = self._ultimo_evento_dictado_id
        self._ultimo_evento_dictado_id = None
        self._expiracion_deshacer_mono = 0
        if id_objetivo is None:
            return False
        try:
            ServicioAgenda(self.gestor_bd).eliminar_evento(id_objetivo)
            self.estado_visual_cambiado.emit("Último dictado deshecho.", False)
            return True
        except ErrorBovedaBloqueada:
            return False

    def revisar_alertas_proactivas(self, momento: datetime | None = None) -> list[str]:
        """Detecta compromisos próximos y dispara campanilla + voz tras 400 ms."""
        if self._boveda_bloqueada():
            return []
        if not self.gestor_ajustes.voz_alertas_proactivas:
            return []
        ahora = momento or datetime.now(timezone.utc).astimezone()
        if not self.puede_emitir_voz_ahora(ahora):
            return []

        hoy_iso = ahora.date().isoformat()
        ventana_min = self.gestor_ajustes.voz_minutos_anticipacion
        minuto_actual = ahora.hour * 60 + ahora.minute
        anuncios_nuevos: list[str] = []

        try:
            with self.gestor_bd.conectar() as conexion:
                filas_ev = conexion.execute(
                    """
                    SELECT id, titulo, hora_inicio
                    FROM eventos_agenda
                    WHERE fecha_inicio = ? AND completado = 0;
                    """,
                    (hoy_iso,),
                ).fetchall()
                for fila in filas_ev:
                    clave = f"ev:{int(fila['id'])}:{hoy_iso}"
                    if clave in self._anuncios_emitidos:
                        continue
                    hora_txt = str(fila["hora_inicio"] or "").strip()
                    if hora_txt:
                        min_ev = _hora_a_minutos(hora_txt, -9999)
                        if not (0 <= (min_ev - minuto_actual) <= ventana_min):
                            continue
                        frase = f"Recordatorio a las {hora_txt}: {fila['titulo']}"
                    else:
                        if "Cotización por confirmar" not in str(fila["titulo"]) and "Facturación por cobrar" not in str(fila["titulo"]):
                            continue
                        frase = f"Compromiso de hoy: {fila['titulo']}"
                    self._anuncios_emitidos.add(clave)
                    anuncios_nuevos.append(frase)
        except ErrorBovedaBloqueada:
            return []

        if anuncios_nuevos:
            self.reproductor.reproducir_perfil("campanilla")
            texto_combinado = ". ".join(anuncios_nuevos)
            QTimer.singleShot(400, lambda msg=texto_combinado: self.motor_tts.hablar(msg))
        return anuncios_nuevos

    def cerrar(self) -> None:
        self.reproductor.detener()
        self.capturador.cancelar()
        self.motor_tts.cerrar()


__all__ = [
    "CapturadorVozRAM",
    "ESTADO_AUDIO",
    "MULTIMEDIA_DISPONIBLE",
    "MotorTTS",
    "ReproductorTonosRAM",
    "ServicioVoz",
    "TABLA_CUARTO_SENO_ENTERA",
    "TTS_QT_DISPONIBLE",
    "TranscribidorSTT",
    "empaquetar_wav_pcm16_en_memoria",
    "en_horario_silencioso",
    "energia_cuadratica_pcm16_entera",
    "generar_tono_pcm_entero",
    "interpretar_dictado_agenda",
    "validar_binario_local_ejecutable",
]
