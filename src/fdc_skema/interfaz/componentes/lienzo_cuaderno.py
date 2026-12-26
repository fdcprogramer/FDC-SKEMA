"""Hoja diaria con notas de texto y calculadora contable profesional integrada."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.calculadora_contable import CalculadoraContable
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes


class LienzoCuaderno(QWidget):
    """Hoja diaria con QSplitter vertical entre notas rápidas y calculadora contable."""

    guardado_solicitado = Signal(str, str, str)

    def __init__(
        self,
        parent: QWidget | None = None,
        gestor_ajustes: GestorAjustes | None = None,
    ) -> None:
        super().__init__(parent)
        self.gestor_ajustes = gestor_ajustes
        self._fecha = ""
        self._ambito = "personal"
        self._cambio_pendiente = False

        self._temporizador_guardado = QTimer(self)
        self._temporizador_guardado.setSingleShot(True)
        self._temporizador_guardado.setInterval(300)
        self._temporizador_guardado.timeout.connect(self.forzar_autoguardado)

        contenedor = QVBoxLayout(self)
        contenedor.setContentsMargins(0, 0, 0, 0)
        contenedor.setSpacing(4)

        cabecera = QHBoxLayout()
        self.etiqueta = QLabel("Hoja del --/--/----")
        self.etiqueta.setStyleSheet("font-weight: 600;")
        cabecera.addWidget(self.etiqueta, 1)
        contenedor.addLayout(cabecera)

        self.divisor_interno = QSplitter(Qt.Orientation.Vertical)
        self.divisor_interno.setChildrenCollapsible(False)

        self.editor_texto = QPlainTextEdit()
        self.editor_texto.setPlaceholderText("Notas rápidas del día…")
        self.editor_texto.setMinimumHeight(42)

        self.calculadora = CalculadoraContable(gestor_ajustes=self.gestor_ajustes)
        self.calculadora.texto_para_nota.connect(self._insertar_linea_en_notas)

        self.divisor_interno.addWidget(self.editor_texto)
        self.divisor_interno.addWidget(self.calculadora)
        tamanos = (
            self.gestor_ajustes.obtener_tamanos_divisor("cuaderno_divisor_interno")
            if self.gestor_ajustes is not None
            else None
        )
        self.divisor_interno.setSizes(tamanos if tamanos else [95, 360])
        if self.gestor_ajustes is not None:
            self.divisor_interno.splitterMoved.connect(self._guardar_divisor)
        contenedor.addWidget(self.divisor_interno, 1)

        self.editor_texto.textChanged.connect(self.autoguardar)

    def _insertar_linea_en_notas(self, linea: str) -> None:
        actual = self.editor_texto.toPlainText()
        if actual and not actual.endswith("\n"):
            self.editor_texto.appendPlainText(linea)
        else:
            self.editor_texto.insertPlainText(f"{linea}\n")
        self.autoguardar()

    def _guardar_divisor(self) -> None:
        if self.gestor_ajustes is not None:
            self.gestor_ajustes.guardar_tamanos_divisor(
                "cuaderno_divisor_interno",
                self.divisor_interno.sizes(),
            )

    def cargar_hoja(
        self,
        fecha_iso: str,
        ambito: str,
        texto: str,
        trazos_json: str = "[]",
    ) -> None:
        self.forzar_autoguardado()
        self._fecha = fecha_iso
        self._ambito = ambito
        fecha = (
            datetime.fromisoformat(fecha_iso).strftime("%d/%m/%Y")
            if fecha_iso
            else "--/--/----"
        )
        self.etiqueta.setText(f"Hoja del {fecha}")
        self.editor_texto.blockSignals(True)
        self.editor_texto.setPlainText(texto)
        self.editor_texto.blockSignals(False)
        self._cambio_pendiente = False

    def autoguardar(self) -> None:
        if not self._fecha:
            return
        self._cambio_pendiente = True
        self._temporizador_guardado.start()

    def forzar_autoguardado(self) -> None:
        if self._temporizador_guardado.isActive():
            self._temporizador_guardado.stop()
        if not self._fecha or not self._cambio_pendiente:
            return
        self._cambio_pendiente = False
        self.guardado_solicitado.emit(
            self._fecha,
            self.editor_texto.toPlainText(),
            "[]",
        )


__all__ = ["LienzoCuaderno"]