"""Diálogo de creación y desbloqueo de bóveda cifrada Modo Búnker con 2FA TOTP."""

from __future__ import annotations

import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.temas import GestorTemas, pintar_fondo_ventana
from fdc_skema.nucleo.base_datos import GestorBaseDatos
from fdc_skema.nucleo.seguridad_boveda import InvalidTag, verificar_codigo_totp

LONGITUD_MINIMA_CONTRASENA = 8
MAXIMO_INTENTOS_2FA_SESION = 5
UMBRAL_RETARDO_INTENTOS = 3


class DialogoDesbloqueo(QDialog):
    """Gestiona el acceso cifrado (Argon2id + AES-256-GCM) y segundo factor TOTP."""

    def __init__(
        self,
        gestor_bd: GestorBaseDatos,
        parent: QWidget | None = None,
        modo_creacion: bool = False,
        gestor_temas: GestorTemas | None = None,
    ) -> None:
        super().__init__(parent)
        self.gestor_bd = gestor_bd
        self.modo_creacion = bool(modo_creacion)
        self.gestor_temas = gestor_temas
        self._pendiente_2fa = False
        self._intentos_fallidos = 0
        self._intentos_2fa_sesion = 0
        self._bloqueo_temporal_hasta = 0.0
        self._mostrando_contrasena = False
        self._temporizador_retardo = QTimer(self)
        self._temporizador_retardo.setSingleShot(True)
        self._temporizador_retardo.timeout.connect(self._restaurar_tras_retardo)

        self.setObjectName("dialogoDesbloqueo")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        if self.gestor_temas is not None:
            self.gestor_temas.tema_cambiado.connect(self.update)
        self.setModal(True)
        self.setMinimumWidth(420)
        self.setWindowTitle(
            "Crear bóveda cifrada · FDC-SKEMA"
            if self.modo_creacion
            else "Desbloquear bóveda · FDC-SKEMA"
        )
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(20, 18, 20, 18)
        raiz.setSpacing(12)

        titulo = QLabel(
            "Proteger datos con bóveda cifrada"
            if self.modo_creacion
            else "Bóveda cifrada bloqueada"
        )
        titulo.setStyleSheet("font-size: 16px; font-weight: 600;")
        raiz.addWidget(titulo)

        descripcion = QLabel(
            "Define una contraseña maestra (mínimo 8 caracteres). "
            "Se derivará con Argon2id y cifrará tus datos con AES-256-GCM."
            if self.modo_creacion
            else "Introduce tu contraseña maestra para abrir la bóveda local en memoria."
        )
        descripcion.setWordWrap(True)
        raiz.addWidget(descripcion)

        formulario = QFormLayout()
        formulario.setSpacing(8)

        fila_clave = QHBoxLayout()
        self.campo_contrasena = QLineEdit()
        self.campo_contrasena.setEchoMode(QLineEdit.EchoMode.Password)
        self.campo_contrasena.setPlaceholderText("Contraseña maestra")
        self.boton_mostrar = QPushButton("Mostrar")
        self.boton_mostrar.setCheckable(True)
        self.boton_mostrar.toggled.connect(self._alternar_visibilidad_clave)
        fila_clave.addWidget(self.campo_contrasena, 1)
        fila_clave.addWidget(self.boton_mostrar)
        formulario.addRow("Contraseña:", fila_clave)

        self.campo_confirmacion = QLineEdit()
        self.campo_confirmacion.setEchoMode(QLineEdit.EchoMode.Password)
        self.campo_confirmacion.setPlaceholderText("Repite la contraseña maestra")
        self.etiqueta_confirmacion = QLabel("Confirmar:")
        formulario.addRow(self.etiqueta_confirmacion, self.campo_confirmacion)
        self.etiqueta_confirmacion.setVisible(self.modo_creacion)
        self.campo_confirmacion.setVisible(self.modo_creacion)

        self.etiqueta_totp = QLabel("Código 2FA:")
        self.campo_totp = QLineEdit()
        self.campo_totp.setMaxLength(6)
        self.campo_totp.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.campo_totp.setPlaceholderText("000000")
        self.etiqueta_totp.setVisible(False)
        self.campo_totp.setVisible(False)
        formulario.addRow(self.etiqueta_totp, self.campo_totp)

        raiz.addLayout(formulario)

        self.etiqueta_estado = QLabel("")
        self.etiqueta_estado.setWordWrap(True)
        raiz.addWidget(self.etiqueta_estado)

        fila_botones = QHBoxLayout()
        if not self.modo_creacion:
            self.boton_base_nueva = QPushButton("Iniciar base nueva…")
            self.boton_base_nueva.setToolTip(
                "Archiva la bóveda actual en una carpeta de respaldo y abre una base limpia."
            )
            self.boton_base_nueva.clicked.connect(self._confirmar_base_nueva)
            fila_botones.addWidget(self.boton_base_nueva)
        fila_botones.addStretch(1)
        self.boton_cancelar = QPushButton("Cancelar")
        self.boton_confirmar = QPushButton(
            "Crear bóveda" if self.modo_creacion else "Desbloquear"
        )
        self.boton_confirmar.setDefault(True)
        self.boton_cancelar.clicked.connect(self.reject)
        self.boton_confirmar.clicked.connect(self._procesar_envio)
        fila_botones.addWidget(self.boton_cancelar)
        fila_botones.addWidget(self.boton_confirmar)
        raiz.addLayout(fila_botones)

        self.campo_contrasena.returnPressed.connect(self._procesar_envio)
        self.campo_confirmacion.returnPressed.connect(self._procesar_envio)
        self.campo_totp.returnPressed.connect(self._procesar_envio)

    def _alternar_visibilidad_clave(self, visible: bool) -> None:
        self._mostrando_contrasena = visible
        modo = QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password
        self.campo_contrasena.setEchoMode(modo)
        self.campo_confirmacion.setEchoMode(modo)
        self.boton_mostrar.setText("Ocultar" if visible else "Mostrar")

    def _mostrar_error(self, mensaje: str) -> None:
        self.etiqueta_estado.setText(mensaje)
        self.etiqueta_estado.setStyleSheet("color: #EF4444; font-weight: 500;")

    def _mostrar_info(self, mensaje: str) -> None:
        self.etiqueta_estado.setText(mensaje)
        self.etiqueta_estado.setStyleSheet("color: #38BDF8; font-weight: 500;")

    def _crear_boveda(self, contrasena: str, confirmacion: str) -> tuple[bool, str]:
        if len(contrasena) < LONGITUD_MINIMA_CONTRASENA:
            return (
                False,
                f"La contraseña maestra debe tener al menos {LONGITUD_MINIMA_CONTRASENA} caracteres.",
            )
        if contrasena != confirmacion:
            return False, "Las contraseñas introducidas no coinciden."
        try:
            if self.gestor_bd.ruta_bd.exists():
                self.gestor_bd.migrar_a_boveda(contrasena)
                self.gestor_bd.desbloquear_boveda(contrasena)
            else:
                self.gestor_bd.crear_boveda_nueva(contrasena)
        except (OSError, ValueError, InvalidTag) as error:
            return False, f"No se pudo crear la bóveda cifrada: {error}"
        return True, "Bóveda cifrada creada y desbloqueada."

    def esta_en_espera_seguridad(self) -> bool:
        return time.monotonic() < self._bloqueo_temporal_hasta

    def segundos_espera_restantes(self) -> int:
        if not self.esta_en_espera_seguridad():
            return 0
        restante = self._bloqueo_temporal_hasta - time.monotonic()
        return max(1, int(restante + 0.999))

    def _calcular_segundos_retardo(self) -> int:
        if self._intentos_fallidos < UMBRAL_RETARDO_INTENTOS:
            return 0
        if self._intentos_fallidos == 3:
            return 2
        if self._intentos_fallidos == 4:
            return 5
        return 10

    def _aplicar_retardo_seguridad(self, segundos: int) -> None:
        if segundos <= 0:
            return
        self._bloqueo_temporal_hasta = time.monotonic() + segundos
        self.boton_confirmar.setEnabled(False)
        self._temporizador_retardo.start(segundos * 1000)

    def _restaurar_tras_retardo(self) -> None:
        self._bloqueo_temporal_hasta = 0.0
        self.boton_confirmar.setEnabled(True)

    def _reiniciar_estado_2fa_por_bloqueo(self) -> None:
        self.gestor_bd.bloquear_boveda()
        self._pendiente_2fa = False
        self._intentos_2fa_sesion = 0
        self.campo_totp.clear()
        self.campo_contrasena.clear()
        self.etiqueta_totp.setVisible(False)
        self.campo_totp.setVisible(False)
        self.campo_contrasena.setEnabled(True)
        self.boton_mostrar.setEnabled(True)
        self.boton_confirmar.setText("Desbloquear")
        self.campo_contrasena.setFocus()

    def intentar_desbloqueo(self, contrasena: str, codigo_totp: str = "") -> tuple[bool, str]:
        """Valida contraseña y 2FA de forma determinista; bloquea si falla el 2FA."""
        if self.esta_en_espera_seguridad():
            return (
                False,
                f"Demasiados intentos fallidos. Espera {self.segundos_espera_restantes()} s.",
            )
        if not contrasena:
            return False, "Introduce la contraseña maestra."
        if not self.gestor_bd.tiene_boveda:
            return False, "No existe ninguna bóveda cifrada para desbloquear."

        try:
            self.gestor_bd.desbloquear_boveda(contrasena)
        except (InvalidTag, ValueError):
            self._intentos_fallidos += 1
            espera = self._calcular_segundos_retardo()
            self._aplicar_retardo_seguridad(espera)
            return (
                False,
                f"Contraseña incorrecta o archivo de bóveda alterado (intento {self._intentos_fallidos}).",
            )
        except OSError as error:
            return False, f"No se pudo leer la bóveda cifrada: {error}"

        if self.gestor_bd.totp_habilitado():
            secreto = self.gestor_bd.obtener_secreto_totp()
            if not codigo_totp.strip() or not verificar_codigo_totp(secreto, codigo_totp):
                self._intentos_fallidos += 1
                espera = self._calcular_segundos_retardo()
                self._aplicar_retardo_seguridad(espera)
                self.gestor_bd.bloquear_boveda()
                return (
                    False,
                    "Código 2FA (TOTP) requerido o inválido. Introduce los 6 dígitos de tu autenticador.",
                )

        self._pendiente_2fa = False
        self._intentos_fallidos = 0
        self._intentos_2fa_sesion = 0
        self._bloqueo_temporal_hasta = 0.0
        return True, "Bóveda desbloqueada."

    def _procesar_envio(self) -> None:
        if self.modo_creacion:
            ok, mensaje = self._crear_boveda(
                self.campo_contrasena.text(),
                self.campo_confirmacion.text(),
            )
            if ok:
                self.campo_contrasena.clear()
                self.campo_confirmacion.clear()
                self.accept()
            else:
                self._mostrar_error(mensaje)
            return

        if self.esta_en_espera_seguridad():
            self._mostrar_error(
                f"Espera {self.segundos_espera_restantes()} s antes de volver a intentar."
            )
            return

        if self._pendiente_2fa:
            codigo = self.campo_totp.text().strip()
            secreto = self.gestor_bd.obtener_secreto_totp()
            if verificar_codigo_totp(secreto, codigo):
                self._pendiente_2fa = False
                self._intentos_fallidos = 0
                self._intentos_2fa_sesion = 0
                self._bloqueo_temporal_hasta = 0.0
                self.campo_contrasena.clear()
                self.campo_totp.clear()
                self.accept()
                return
            self._intentos_fallidos += 1
            self._intentos_2fa_sesion += 1
            espera = self._calcular_segundos_retardo()
            if self._intentos_2fa_sesion >= MAXIMO_INTENTOS_2FA_SESION:
                self._reiniciar_estado_2fa_por_bloqueo()
                self._aplicar_retardo_seguridad(espera)
                self._mostrar_error(
                    f"Bóveda bloqueada por seguridad tras {MAXIMO_INTENTOS_2FA_SESION} códigos 2FA inválidos. "
                    f"Vuelve a introducir tu contraseña maestra"
                    + (f" en {espera} s." if espera > 0 else ".")
                )
                return
            self._aplicar_retardo_seguridad(espera)
            self.campo_totp.clear()
            self.campo_totp.setFocus()
            sufijo_espera = f" Espera {espera} s." if espera > 0 else ""
            self._mostrar_error(
                f"Código 2FA inválido (intento {self._intentos_2fa_sesion}/{MAXIMO_INTENTOS_2FA_SESION}).{sufijo_espera}"
            )
            return

        contrasena = self.campo_contrasena.text()
        if not contrasena:
            self._mostrar_error("Introduce la contraseña maestra.")
            return

        try:
            self.gestor_bd.desbloquear_boveda(contrasena)
        except (InvalidTag, ValueError):
            self._intentos_fallidos += 1
            espera = self._calcular_segundos_retardo()
            self._aplicar_retardo_seguridad(espera)
            self.campo_contrasena.clear()
            self.campo_contrasena.setFocus()
            sufijo_espera = f" Espera {espera} s." if espera > 0 else ""
            self._mostrar_error(
                f"Contraseña incorrecta (intento {self._intentos_fallidos}).{sufijo_espera}"
            )
            return
        except OSError as error:
            self._mostrar_error(f"No se pudo abrir la bóveda: {error}")
            return

        if self.gestor_bd.totp_habilitado():
            self._pendiente_2fa = True
            self._intentos_2fa_sesion = 0
            self.campo_contrasena.setEnabled(False)
            self.boton_mostrar.setEnabled(False)
            self.etiqueta_totp.setVisible(True)
            self.campo_totp.setVisible(True)
            self.boton_confirmar.setText("Verificar 2FA")
            self.campo_totp.setFocus()
            self._mostrar_info("Contraseña válida. Introduce tu código 2FA de 6 dígitos.")
            return

        self._intentos_fallidos = 0
        self._intentos_2fa_sesion = 0
        self._bloqueo_temporal_hasta = 0.0
        self.campo_contrasena.clear()
        self.accept()

    def restablecer_a_base_limpia(self) -> Path:
        """Archiva la bóveda/base actual en una carpeta de respaldo e inicializa una base limpia."""
        if self.gestor_bd.boveda_desbloqueada:
            self.gestor_bd.bloquear_boveda()
        self._pendiente_2fa = False

        marca_tiempo = datetime.now(timezone.utc).astimezone().strftime("%Y%m%d_%H%M%S")
        carpeta_respaldo = self.gestor_bd.ruta_boveda.parent / f"respaldo_boveda_{marca_tiempo}"
        carpeta_respaldo.mkdir(parents=True, exist_ok=True, mode=0o700)

        candidatos = (
            self.gestor_bd.ruta_boveda,
            self.gestor_bd.ruta_bd,
            Path(f"{self.gestor_bd.ruta_bd}-wal"),
            Path(f"{self.gestor_bd.ruta_bd}-shm"),
        )
        for ruta in candidatos:
            if ruta.exists():
                shutil.move(str(ruta), str(carpeta_respaldo / ruta.name))

        self.gestor_bd.inicializar_esquema()
        return carpeta_respaldo

    def _confirmar_base_nueva(self) -> None:
        respuesta = QMessageBox.question(
            self,
            "Iniciar base nueva · FDC-SKEMA",
            "Se archivará la bóveda actual en una carpeta de respaldo "
            "(respaldo_boveda_<fecha>) y FDC-SKEMA se abrirá con una base local "
            "limpia sin cifrar.\n\n¿Deseas continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if respuesta != QMessageBox.StandardButton.Yes:
            return
        try:
            self.restablecer_a_base_limpia()
        except OSError as error:
            self._mostrar_error(f"No se pudo archivar la bóveda actual: {error}")
            return
        self.campo_contrasena.clear()
        self.campo_confirmacion.clear()
        self.campo_totp.clear()
        self.accept()

    def reject(self) -> None:
        if self._pendiente_2fa:
            self._pendiente_2fa = False
            self.gestor_bd.bloquear_boveda()
        self.campo_contrasena.clear()
        self.campo_confirmacion.clear()
        self.campo_totp.clear()
        super().reject()

    def paintEvent(self, evento) -> None:  # noqa: N802
        if self.gestor_temas is None:
            super().paintEvent(evento)
            return
        pintar_fondo_ventana(
            self,
            self.gestor_temas.paleta_activa(),
            self.gestor_temas.usa_transparencia(),
            self.gestor_temas.opacidad_ventana(),
        )

    def closeEvent(self, evento: QCloseEvent) -> None:  # noqa: N802
        if self._pendiente_2fa:
            self._pendiente_2fa = False
            self.gestor_bd.bloquear_boveda()
        super().closeEvent(evento)


__all__ = [
    "DialogoDesbloqueo",
    "LONGITUD_MINIMA_CONTRASENA",
    "MAXIMO_INTENTOS_2FA_SESION",
    "UMBRAL_RETARDO_INTENTOS",
]
