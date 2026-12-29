"""Barra de aviso y diálogo de actualización oficial para FDC-SKEMA."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.temas import GestorTemas, pintar_fondo_ventana
from fdc_skema.interfaz.traductor_ui import obtener_gestor_idioma
from fdc_skema.nucleo.servicio_actualizaciones import (
    InfoActualizacionDisponible,
    detectar_formato_instalacion_actual,
    es_url_lanzamiento_confiable,
    normalizar_etiqueta_version,
)


def _abrir_url_confiable_sistema(url: str) -> bool:
    """Abre una URL validada mediante el navegador del sistema."""
    if not es_url_lanzamiento_confiable(url):
        return False
    return bool(QDesktopServices.openUrl(QUrl(url, QUrl.ParsingMode.StrictMode)))


class BarraAvisoActualizacion(QFrame):
    """Barra compacta con estado 'Actualización disponible' y botones Actualizar / Descartar."""

    actualizar_solicitado = Signal()
    descartar_solicitado = Signal()

    def __init__(
        self,
        modo_compacto: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("barraAvisoActualizacion")
        self._modo_compacto = bool(modo_compacto)
        self._info_actual: InfoActualizacionDisponible | None = None

        diseno = QHBoxLayout(self)
        if self._modo_compacto:
            diseno.setContentsMargins(6, 2, 6, 2)
            diseno.setSpacing(4)
        else:
            diseno.setContentsMargins(8, 3, 8, 3)
            diseno.setSpacing(6)

        self.etiqueta_aviso = QLabel("Actualización disponible")
        self.etiqueta_aviso.setWordWrap(False)

        self.boton_actualizar = QPushButton("Actualizar")
        self.boton_actualizar.setObjectName("botonActualizarApp")
        self.boton_actualizar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_actualizar.clicked.connect(self.actualizar_solicitado.emit)

        self.boton_descartar = QPushButton("Descartar")
        self.boton_descartar.setObjectName("botonDescartarActualizacion")
        self.boton_descartar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_descartar.clicked.connect(self.descartar_solicitado.emit)

        diseno.addWidget(self.etiqueta_aviso, 1 if self._modo_compacto else 0)
        diseno.addWidget(self.boton_actualizar)
        diseno.addWidget(self.boton_descartar)
        self.setVisible(False)

    @property
    def info_actual(self) -> InfoActualizacionDisponible | None:
        return self._info_actual

    def establecer_actualizacion(
        self,
        info: InfoActualizacionDisponible | None,
        version_descartada: str = "",
    ) -> None:
        """Muestra u oculta la barra según la versión disponible y la versión descartada."""
        descartada_norm = normalizar_etiqueta_version(version_descartada)
        if info is None or (descartada_norm and descartada_norm == info.version_nueva):
            self._info_actual = None
            self.setVisible(False)
            return

        self._info_actual = info
        self.etiqueta_aviso.setText(f"Actualización disponible · v{info.version_nueva}")
        resumen_tip = f"{info.titulo} (v{info.version_actual} → v{info.version_nueva})"
        self.setToolTip(resumen_tip)
        self.etiqueta_aviso.setToolTip(resumen_tip)
        obtener_gestor_idioma().aplicar_a_widget(self)
        self.setVisible(True)


class DialogoActualizarAplicacion(QDialog):
    """Diálogo informativo para descargar o descartar una nueva versión de FDC-SKEMA."""

    descartar_version_solicitado = Signal(str)

    def __init__(
        self,
        info: InfoActualizacionDisponible,
        gestor_temas: GestorTemas | None = None,
        formato_instalacion: str | None = None,
        abridor_url: Callable[[str], bool] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.info = info
        self.gestor_temas = gestor_temas
        self.formato_instalacion = formato_instalacion or detectar_formato_instalacion_actual()
        self._abridor_url = abridor_url or _abrir_url_confiable_sistema

        self.setObjectName("dialogoActualizarAplicacion")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle(f"Actualización disponible · v{info.version_nueva}")
        self.setMinimumWidth(520)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(14, 14, 14, 14)
        raiz.setSpacing(10)

        self.lbl_titulo = QLabel(f"Actualización disponible · v{info.version_nueva}")
        self.lbl_titulo.setStyleSheet("font-size: 16px; font-weight: 700;")
        raiz.addWidget(self.lbl_titulo)

        self.lbl_comparacion = QLabel(
            f"Versión actual: v{info.version_actual}  →  Nueva versión: v{info.version_nueva}"
        )
        self.lbl_comparacion.setStyleSheet("font-weight: 600;")
        raiz.addWidget(self.lbl_comparacion)

        lbl_notas = QLabel("Notas de la versión:")
        raiz.addWidget(lbl_notas)

        self.txt_notas = QPlainTextEdit()
        self.txt_notas.setReadOnly(True)
        self.txt_notas.setMinimumHeight(140)
        self.txt_notas.setPlainText(info.notas or info.titulo)
        raiz.addWidget(self.txt_notas, 1)

        self.ed_comando_deb: QLineEdit | None = None
        self.boton_copiar_comando: QPushButton | None = None
        if info.url_deb:
            lbl_cmd = QLabel("Instalación rápida (.deb):")
            raiz.addWidget(lbl_cmd)
            fila_cmd = QHBoxLayout()
            self.ed_comando_deb = QLineEdit(
                f"sudo dpkg -i ~/Descargas/fdc-skema_{info.version_nueva}_amd64.deb"
            )
            self.ed_comando_deb.setReadOnly(True)
            self.boton_copiar_comando = QPushButton("Copiar comando")
            self.boton_copiar_comando.clicked.connect(self._copiar_comando_deb)
            fila_cmd.addWidget(self.ed_comando_deb, 1)
            fila_cmd.addWidget(self.boton_copiar_comando)
            raiz.addLayout(fila_cmd)

        fila_botones = QHBoxLayout()
        fila_botones.setSpacing(8)
        self.boton_descargar = QPushButton("Descargar paquete recomendado")
        self.boton_descargar.setObjectName("botonActualizarApp")
        self.boton_descargar.clicked.connect(self._abrir_descarga_recomendada)

        self.boton_ver_github = QPushButton("Ver lanzamiento en GitHub")
        self.boton_ver_github.clicked.connect(self._abrir_pagina_github)

        self.boton_descartar = QPushButton("Descartar esta versión")
        self.boton_descartar.clicked.connect(self._descartar_y_cerrar)

        self.boton_cerrar = QPushButton("Cerrar")
        self.boton_cerrar.clicked.connect(self.reject)

        fila_botones.addWidget(self.boton_descargar)
        fila_botones.addWidget(self.boton_ver_github)
        fila_botones.addStretch(1)
        fila_botones.addWidget(self.boton_descartar)
        fila_botones.addWidget(self.boton_cerrar)
        raiz.addLayout(fila_botones)

        obtener_gestor_idioma().aplicar_a_widget(self)

    def paintEvent(self, evento) -> None:
        if self.gestor_temas is None:
            super().paintEvent(evento)
            return
        pintar_fondo_ventana(
            self,
            self.gestor_temas.paleta_activa(),
            self.gestor_temas.usa_transparencia(),
            self.gestor_temas.opacidad_ventana(),
        )

    def _copiar_comando_deb(self) -> None:
        if self.ed_comando_deb is None or self.boton_copiar_comando is None:
            return
        portapapeles = QGuiApplication.clipboard()
        if portapapeles is not None:
            portapapeles.setText(self.ed_comando_deb.text())
        self.boton_copiar_comando.setText("Comando copiado")
        obtener_gestor_idioma().aplicar_a_widget(self.boton_copiar_comando)

    def _abrir_descarga_recomendada(self) -> bool:
        destino = self.info.url_descarga_recomendada(self.formato_instalacion)
        return bool(self._abridor_url(destino))

    def _abrir_pagina_github(self) -> bool:
        return bool(self._abridor_url(self.info.url_pagina))

    def _descartar_y_cerrar(self) -> None:
        self.descartar_version_solicitado.emit(self.info.version_nueva)
        self.accept()


__all__ = ["BarraAvisoActualizacion", "DialogoActualizarAplicacion"]
