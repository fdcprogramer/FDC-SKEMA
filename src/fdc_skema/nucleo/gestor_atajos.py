"""Gestión de atajos globales (KDE KGlobalAccel / Portal Wayland) e IPC de instancia única."""

from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

from PySide6.QtCore import QKeyCombination, QObject, SLOT, Qt, Signal, Slot
from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage, QDBusObjectPath
from PySide6.QtGui import QKeySequence
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from fdc_skema.nucleo.rutas_sistema import IDENTIFICADOR_DESKTOP, obtener_ruta_socket_ipc

COMANDO_ALTERNAR_AGENDA = "ALTERNAR_AGENDA"
COMANDO_TRAER_FRENTE = "TRAER_FRENTE"
COMANDO_ENVIAR_FONDO = "ENVIAR_FONDO"
COMANDO_PLEGAR_AGENDA = "PLEGAR_AGENDA"
COMANDO_BLOQUEAR_BOVEDA = "BLOQUEAR_BOVEDA"
COMANDO_ABRIR_PERSONAL = "ABRIR_PERSONAL"
COMANDO_ABRIR_NEGOCIO = "ABRIR_NEGOCIO"
COMANDO_DICTAR_VOZ = "DICTAR_VOZ"

SERVICIO_PORTAL = "org.freedesktop.portal.Desktop"
RUTA_PORTAL = "/org/freedesktop/portal/desktop"
INTERFAZ_REGISTRO = "org.freedesktop.host.portal.Registry"
INTERFAZ_ATAJOS = "org.freedesktop.portal.GlobalShortcuts"
INTERFAZ_SOLICITUD = "org.freedesktop.portal.Request"
INTERFAZ_SESION = "org.freedesktop.portal.Session"

SERVICIO_KGLOBALACCEL = "org.kde.kglobalaccel"
RUTA_KGLOBALACCEL = "/kglobalaccel"
INTERFAZ_KGLOBALACCEL = "org.kde.KGlobalAccel"
INTERFAZ_KGLOBAL_COMP = "org.kde.kglobalaccel.Component"
COMPONENTE_KDE = "fdc_skema"
RUTA_COMPONENTE_KDE = f"/component/{COMPONENTE_KDE}"
# SetPresent (2) | NoAutoloading (4) = 6: registra y activa grabKeys() en KWin/KGlobalAccel
BANDERAS_ATAJO_ACTIVO_KDE = "uint32 6"


class GestorAtajos(QObject):
    """Gestiona instancia única por socket local y atajos globales en Wayland/KDE."""

    agenda_solicitada = Signal()
    frente_solicitado = Signal()
    fondo_solicitado = Signal()
    repliegue_solicitado = Signal()
    bloqueo_solicitado = Signal()
    ambito_personal_solicitado = Signal()
    ambito_negocio_solicitado = Signal()
    dictado_voz_solicitado = Signal()

    def __init__(self, nombre_servidor: str = "fdc-skema.sock") -> None:
        super().__init__()
        self._nombre_servidor = nombre_servidor
        self._servidor_ipc: QLocalServer | None = None
        self._conexion_dbus = QDBusConnection.sessionBus()
        self._portal = QDBusInterface(
            SERVICIO_PORTAL,
            RUTA_PORTAL,
            INTERFAZ_ATAJOS,
            self._conexion_dbus,
        )
        self._kglobal = QDBusInterface(
            SERVICIO_KGLOBALACCEL,
            RUTA_KGLOBALACCEL,
            INTERFAZ_KGLOBALACCEL,
            self._conexion_dbus,
        )
        self._ruta_sesion_portal: str | None = None
        self._secuencia_pendiente: str = ""
        self._secuencia_voz_pendiente: str = "Ctrl+Alt+M"
        self._rutas_solicitud_conectadas: set[str] = set()
        self._senal_activado_conectada: bool = False
        self._senal_kde_conectada: bool = False

    @staticmethod
    def ruta_socket(nombre_servidor: str = "fdc-skema.sock") -> Path:
        return obtener_ruta_socket_ipc(nombre_servidor)

    @classmethod
    def enviar_comando_a_instancia_activa(
        cls,
        comando: str,
        nombre_servidor: str = "fdc-skema.sock",
    ) -> bool:
        socket = QLocalSocket()
        socket.connectToServer(str(cls.ruta_socket(nombre_servidor)))
        if not socket.waitForConnected(120):
            return False
        socket.write(comando.encode("utf-8"))
        socket.flush()
        socket.waitForBytesWritten(120)
        socket.disconnectFromServer()
        return True

    def iniciar_servidor_ipc(self) -> bool:
        ruta = str(self.ruta_socket(self._nombre_servidor))
        if Path(ruta).exists() and self.enviar_comando_a_instancia_activa("", self._nombre_servidor):
            return False
        QLocalServer.removeServer(ruta)
        self._servidor_ipc = QLocalServer(self)
        if not self._servidor_ipc.listen(ruta):
            return False
        try:
            os.chmod(ruta, 0o600)
        except OSError:
            pass
        self._servidor_ipc.newConnection.connect(self._leer_conexion_ipc)
        return True

    def _leer_conexion_ipc(self) -> None:
        if self._servidor_ipc is None:
            return
        conexion = self._servidor_ipc.nextPendingConnection()
        if conexion is None:
            return
        conexion.waitForReadyRead(200)
        comando = bytes(conexion.readAll()).decode("utf-8", errors="ignore").strip()
        conexion.disconnectFromServer()
        if comando == COMANDO_ALTERNAR_AGENDA:
            self.agenda_solicitada.emit()
        elif comando == COMANDO_TRAER_FRENTE:
            self.frente_solicitado.emit()
        elif comando == COMANDO_ENVIAR_FONDO:
            self.fondo_solicitado.emit()
        elif comando == COMANDO_PLEGAR_AGENDA:
            self.repliegue_solicitado.emit()
        elif comando == COMANDO_BLOQUEAR_BOVEDA:
            self.bloqueo_solicitado.emit()
        elif comando == COMANDO_ABRIR_PERSONAL:
            self.ambito_personal_solicitado.emit()
        elif comando == COMANDO_ABRIR_NEGOCIO:
            self.ambito_negocio_solicitado.emit()
        elif comando == COMANDO_DICTAR_VOZ:
            self.dictado_voz_solicitado.emit()

    # ------------------------------------------------------------------
    # Registro nativo KDE Plasma 6 (org.kde.kglobalaccel)
    # ------------------------------------------------------------------
    def _fijar_atajo_kde_gdbus(
        self,
        id_accion: str,
        descripcion: str,
        codigos_tecla: list[int],
    ) -> bool:
        ruta_gdbus = shutil.which("gdbus")
        if not ruta_gdbus:
            return False
        codigos_limpios = [int(c) for c in codigos_tecla if int(c) > 0]
        if not codigos_limpios:
            return False
        descripcion_limpia = descripcion.replace("'", "")
        arg_accion = f"['{COMPONENTE_KDE}', '{id_accion}', 'FDC-SKEMA', '{descripcion_limpia}']"
        arg_tecla = "[" + ", ".join(str(c) for c in codigos_limpios) + "]"
        try:
            resultado = subprocess.run(
                [
                    ruta_gdbus,
                    "call",
                    "--session",
                    "--dest",
                    SERVICIO_KGLOBALACCEL,
                    "--object-path",
                    RUTA_KGLOBALACCEL,
                    "--method",
                    f"{INTERFAZ_KGLOBALACCEL}.setShortcut",
                    arg_accion,
                    arg_tecla,
                    BANDERAS_ATAJO_ACTIVO_KDE,
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=2,
            )
            return resultado.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def registrar_atajos_globales_kde(
        self,
        secuencia_agenda: str = "Ctrl+Alt+A",
        secuencia_frente: str = "Ctrl+Alt+S",
        secuencia_fondo: str = "Ctrl+Alt+F",
        secuencia_voz: str = "Ctrl+Alt+M",
    ) -> bool:
        if (
            not os.environ.get("DBUS_SESSION_BUS_ADDRESS", "").strip()
            or not self._conexion_dbus.isConnected()
            or not self._kglobal.isValid()
        ):
            return False

        mods_ca = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
        codigos_personal = [
            int(QKeyCombination(mods_ca, Qt.Key.Key_1).toCombined()),
            int(
                QKeyCombination(
                    mods_ca | Qt.KeyboardModifier.KeypadModifier,
                    Qt.Key.Key_1,
                ).toCombined()
            ),
        ]
        codigos_negocio = [
            int(QKeyCombination(mods_ca, Qt.Key.Key_2).toCombined()),
            int(
                QKeyCombination(
                    mods_ca | Qt.KeyboardModifier.KeypadModifier,
                    Qt.Key.Key_2,
                ).toCombined()
            ),
        ]

        definiciones: list[tuple[str, str, list[int]]] = []
        for id_accion, descripcion, secuencia_texto in (
            ("alternar_agenda", "Alternar agenda FDC-SKEMA", secuencia_agenda or "Ctrl+Alt+A"),
            ("traer_frente", "Traer widget encima", secuencia_frente or "Ctrl+Alt+S"),
            ("enviar_fondo", "Enviar widget al fondo", secuencia_fondo or "Ctrl+Alt+F"),
            ("dictar_voz", "Comando de asistencia por voz", secuencia_voz or "Ctrl+Alt+M"),
        ):
            qs = QKeySequence(secuencia_texto.strip())
            if not qs.isEmpty():
                definiciones.append((id_accion, descripcion, [int(qs[0].toCombined())]))

        definiciones.append(("abrir_personal", "Abrir ambito Personal", codigos_personal))
        definiciones.append(("abrir_negocio", "Abrir ambito Negocio", codigos_negocio))

        registrado = False
        for id_accion, descripcion, codigos in definiciones:
            accion_id = [COMPONENTE_KDE, id_accion, "FDC-SKEMA", descripcion]
            self._kglobal.call("doRegister", accion_id)
            if self._fijar_atajo_kde_gdbus(id_accion, descripcion, codigos):
                registrado = True

        if registrado and not self._senal_kde_conectada:
            self._senal_kde_conectada = bool(
                self._conexion_dbus.connect(
                    SERVICIO_KGLOBALACCEL,
                    RUTA_COMPONENTE_KDE,
                    INTERFAZ_KGLOBAL_COMP,
                    "globalShortcutPressed",
                    self,
                    SLOT("_atajo_kde_presionado(QDBusMessage)"),
                )
            )
        return registrado

    @Slot(QDBusMessage)
    def _atajo_kde_presionado(self, mensaje: QDBusMessage) -> None:
        args = mensaje.arguments()
        if len(args) < 2:
            return
        componente = str(args[0])
        accion = str(args[1])
        if componente != COMPONENTE_KDE:
            return
        if accion == "alternar_agenda":
            self.agenda_solicitada.emit()
        elif accion == "traer_frente":
            self.frente_solicitado.emit()
        elif accion == "enviar_fondo":
            self.fondo_solicitado.emit()
        elif accion == "abrir_personal":
            self.ambito_personal_solicitado.emit()
        elif accion == "abrir_negocio":
            self.ambito_negocio_solicitado.emit()
        elif accion == "dictar_voz":
            self.dictado_voz_solicitado.emit()

    # ------------------------------------------------------------------
    # Respaldo Portal XDG Wayland (org.freedesktop.portal.GlobalShortcuts)
    # ------------------------------------------------------------------
    def _construir_ruta_solicitud(self, token: str) -> str:
        servicio = self._conexion_dbus.baseService().lstrip(":").replace(".", "_")
        return f"/org/freedesktop/portal/desktop/request/{servicio}/{token}"

    def _registrar_aplicacion_en_portal(self) -> None:
        registro = QDBusInterface(
            SERVICIO_PORTAL,
            RUTA_PORTAL,
            INTERFAZ_REGISTRO,
            self._conexion_dbus,
        )
        if not registro.isValid():
            return
        registro.call("Register", IDENTIFICADOR_DESKTOP, {})

    def _cerrar_sesion_portal_anterior(self) -> None:
        if not self._ruta_sesion_portal:
            return
        sesion = QDBusInterface(
            SERVICIO_PORTAL,
            self._ruta_sesion_portal,
            INTERFAZ_SESION,
            self._conexion_dbus,
        )
        if sesion.isValid():
            sesion.call("Close")
        self._ruta_sesion_portal = None

    def _conectar_respuesta_solicitud(self, ruta_solicitud: str) -> None:
        if not ruta_solicitud or ruta_solicitud in self._rutas_solicitud_conectadas:
            return
        self._conexion_dbus.connect(
            SERVICIO_PORTAL,
            ruta_solicitud,
            INTERFAZ_SOLICITUD,
            "Response",
            self,
            SLOT("_al_responder_crear_sesion(QDBusMessage)"),
        )
        self._rutas_solicitud_conectadas.add(ruta_solicitud)

    def registrar_atajo_global_portal(
        self,
        secuencia: str,
        secuencia_frente: str = "Ctrl+Alt+S",
        secuencia_fondo: str = "Ctrl+Alt+F",
        secuencia_voz: str = "Ctrl+Alt+M",
    ) -> None:
        if self.registrar_atajos_globales_kde(secuencia, secuencia_frente, secuencia_fondo, secuencia_voz):
            return
        if not self._conexion_dbus.isConnected() or not self._portal.isValid():
            return

        self._secuencia_pendiente = secuencia.strip() or "Ctrl+Alt+A"
        self._secuencia_voz_pendiente = secuencia_voz.strip() or "Ctrl+Alt+M"
        self._registrar_aplicacion_en_portal()
        self._cerrar_sesion_portal_anterior()

        token = f"fdc_skema_{uuid.uuid4().hex[:10]}"
        ruta_prevista = self._construir_ruta_solicitud(token)
        self._conectar_respuesta_solicitud(ruta_prevista)

        respuesta_sesion = self._portal.call(
            "CreateSession",
            {
                "handle_token": token,
                "session_handle_token": f"sesion_{token}",
            },
        )
        if respuesta_sesion.type() == QDBusMessage.MessageType.ErrorMessage:
            return

        argumentos = respuesta_sesion.arguments()
        if argumentos:
            ruta_devuelta = _extraer_ruta_objeto(argumentos[0])
            if ruta_devuelta and ruta_devuelta != ruta_prevista:
                self._conectar_respuesta_solicitud(ruta_devuelta)

    @Slot(QDBusMessage)
    def _al_responder_crear_sesion(self, mensaje: QDBusMessage) -> None:
        argumentos = mensaje.arguments()
        if len(argumentos) < 2:
            return
        try:
            codigo = int(argumentos[0])
        except (TypeError, ValueError):
            return
        if codigo != 0:
            return

        resultados = argumentos[1]
        ruta_sesion = ""
        if isinstance(resultados, dict):
            ruta_sesion = _extraer_ruta_objeto(resultados.get("session_handle", ""))
        if not ruta_sesion or ruta_sesion in ("/", "None"):
            return

        self._ruta_sesion_portal = ruta_sesion
        if not self._senal_activado_conectada:
            self._senal_activado_conectada = bool(
                self._conexion_dbus.connect(
                    SERVICIO_PORTAL,
                    RUTA_PORTAL,
                    INTERFAZ_ATAJOS,
                    "Activated",
                    self,
                    SLOT("_atajo_activado(QDBusMessage)"),
                )
            )

        token_enlace = f"bind_{uuid.uuid4().hex[:10]}"
        accesos = [
            {
                "id": "alternar_agenda",
                "description": "Alternar agenda FDC-SKEMA",
                "preferred_trigger": self._secuencia_pendiente or "Ctrl+Alt+A",
            },
            {
                "id": "dictar_voz",
                "description": "Comando de asistencia por voz",
                "preferred_trigger": self._secuencia_voz_pendiente or "Ctrl+Alt+M",
            },
        ]
        respuesta_enlace = self._portal.call(
            "BindShortcuts",
            QDBusObjectPath(self._ruta_sesion_portal),
            accesos,
            "",
            {"handle_token": token_enlace},
        )
        if respuesta_enlace.type() == QDBusMessage.MessageType.ErrorMessage:
            self._portal.call(
                "ListShortcuts",
                QDBusObjectPath(self._ruta_sesion_portal),
                {"handle_token": f"list_{token_enlace}"},
            )

    @Slot(QDBusMessage)
    def _atajo_activado(self, mensaje: QDBusMessage) -> None:
        for arg in mensaje.arguments():
            if isinstance(arg, str):
                if arg == "alternar_agenda":
                    self.agenda_solicitada.emit()
                    return
                if arg == "traer_frente":
                    self.frente_solicitado.emit()
                    return
                if arg == "enviar_fondo":
                    self.fondo_solicitado.emit()
                    return
                if arg == "abrir_personal":
                    self.ambito_personal_solicitado.emit()
                    return
                if arg == "abrir_negocio":
                    self.ambito_negocio_solicitado.emit()
                    return
                if arg == "dictar_voz":
                    self.dictado_voz_solicitado.emit()
                    return


def _extraer_ruta_objeto(valor: Any) -> str:
    if isinstance(valor, QDBusObjectPath):
        return valor.path()
    return str(valor).strip()


__all__ = [
    "BANDERAS_ATAJO_ACTIVO_KDE",
    "COMANDO_ABRIR_NEGOCIO",
    "COMANDO_ABRIR_PERSONAL",
    "COMANDO_ALTERNAR_AGENDA",
    "COMANDO_BLOQUEAR_BOVEDA",
    "COMANDO_DICTAR_VOZ",
    "COMANDO_ENVIAR_FONDO",
    "COMANDO_PLEGAR_AGENDA",
    "COMANDO_TRAER_FRENTE",
    "GestorAtajos",
]
