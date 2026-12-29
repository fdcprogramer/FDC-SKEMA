"""Hoja diaria con notas, calculadora contable y vista previa miniatura de documentos."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.calculadora_contable import CalculadoraContable
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes


class _LienzoMiniaturaPagina(QWidget):
    """Pinta una QImage de documento escalada en miniatura proporcional (aritmética entera)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._imagen: QImage | None = None
        self.setMinimumHeight(140)

    def establecer_imagen(self, imagen: QImage | None) -> None:
        self._imagen = imagen
        self.update()

    def paintEvent(self, evento) -> None:
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = self.rect().adjusted(6, 4, -6, -4)
        if self._imagen is None or self._imagen.isNull() or area.width() <= 10 or area.height() <= 10:
            pintor.setPen(QColor("#94A3B8"))
            pintor.drawText(
                area,
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                "Sin vista previa de documento.\nAbre Documentos y Reportes para emitir o seleccionar uno.",
            )
            pintor.end()
            return

        pix = QPixmap.fromImage(self._imagen).scaled(
            area.width(),
            area.height(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = area.left() + (area.width() - pix.width()) // 2
        y = area.top() + (area.height() - pix.height()) // 2
        rect_hoja = QRect(x, y, pix.width(), pix.height())
        pintor.fillRect(rect_hoja.adjusted(2, 2, 2, 2), QColor(0, 0, 0, 45))
        pintor.drawPixmap(rect_hoja, pix)
        pintor.setPen(QPen(QColor("#64748B"), 1))
        pintor.drawRect(rect_hoja)
        pintor.end()


class VisorMiniaturaDocumento(QFrame):
    """Visor compacto de miniatura de documento integrado en el área de la calculadora."""

    volver_calculadora_solicitado = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("visorMiniaturaDocumento")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self._imagenes: list[QImage] = []
        self._indice_pagina = 0
        self._titulo = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)

        cab = QHBoxLayout()
        cab.setContentsMargins(0, 0, 0, 0)
        cab.setSpacing(4)
        self.lbl_titulo = QLabel("Vista previa en miniatura")
        self.lbl_titulo.setStyleSheet("font-weight: 600; font-size: 11px;")
        self.btn_pag_ant = QPushButton("‹")
        self.btn_pag_ant.setFixedWidth(24)
        self.lbl_pag = QLabel("0/0")
        self.lbl_pag.setStyleSheet("font-size: 11px;")
        self.btn_pag_sig = QPushButton("›")
        self.btn_pag_sig.setFixedWidth(24)
        self.btn_ampliar = QPushButton("🔍")
        self.btn_ampliar.setFixedWidth(28)
        self.btn_ampliar.setToolTip("Ampliar vista previa del documento")
        self.btn_calculadora = QPushButton("Calculadora")
        self.btn_calculadora.setToolTip("Volver a la calculadora contable (Ctrl+Alt+V)")

        self.btn_pag_ant.clicked.connect(lambda: self._cambiar_pagina(-1))
        self.btn_pag_sig.clicked.connect(lambda: self._cambiar_pagina(+1))
        self.btn_ampliar.clicked.connect(self._abrir_dialogo_ampliado)
        self.btn_calculadora.clicked.connect(self.volver_calculadora_solicitado.emit)

        cab.addWidget(self.lbl_titulo, 1)
        cab.addWidget(self.btn_pag_ant)
        cab.addWidget(self.lbl_pag)
        cab.addWidget(self.btn_pag_sig)
        cab.addWidget(self.btn_ampliar)
        cab.addWidget(self.btn_calculadora)
        lay.addLayout(cab)

        self.lienzo_pagina = _LienzoMiniaturaPagina(self)
        lay.addWidget(self.lienzo_pagina, 1)
        self._actualizar_controles()

    @property
    def tiene_paginas(self) -> bool:
        return bool(self._imagenes)

    def establecer_documento(self, imagenes: list[QImage], titulo: str = "") -> None:
        self._imagenes = [img for img in imagenes if isinstance(img, QImage) and not img.isNull()]
        self._titulo = str(titulo or "").strip()
        if self._indice_pagina >= len(self._imagenes):
            self._indice_pagina = 0
        self._actualizar_controles()

    def _cambiar_pagina(self, delta: int) -> None:
        if not self._imagenes:
            return
        self._indice_pagina = max(0, min(len(self._imagenes) - 1, self._indice_pagina + int(delta)))
        self._actualizar_controles()

    def _actualizar_controles(self) -> None:
        total = len(self._imagenes)
        rotulo = f"Vista previa · {self._titulo}" if self._titulo else "Vista previa en miniatura"
        self.lbl_titulo.setText(rotulo)
        if total == 0:
            self.lbl_pag.setText("0/0")
            self.btn_pag_ant.setEnabled(False)
            self.btn_pag_sig.setEnabled(False)
            self.btn_ampliar.setEnabled(False)
            self.lienzo_pagina.establecer_imagen(None)
            return
        self.lbl_pag.setText(f"{self._indice_pagina + 1}/{total}")
        self.btn_pag_ant.setEnabled(self._indice_pagina > 0)
        self.btn_pag_sig.setEnabled(self._indice_pagina < total - 1)
        self.btn_ampliar.setEnabled(True)
        self.lienzo_pagina.establecer_imagen(self._imagenes[self._indice_pagina])

    def _abrir_dialogo_ampliado(self) -> None:
        if not self._imagenes:
            return
        dialogo = QDialog(self.window())
        dialogo.setWindowTitle(self.lbl_titulo.text())
        dialogo.resize(760, 920)
        lay = QVBoxLayout(dialogo)
        scroll = QScrollArea(dialogo)
        scroll.setWidgetResizable(True)
        lbl = QLabel()
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix = QPixmap.fromImage(self._imagenes[self._indice_pagina]).scaledToWidth(
            700, Qt.TransformationMode.SmoothTransformation
        )
        lbl.setPixmap(pix)
        scroll.setWidget(lbl)
        lay.addWidget(scroll, 1)
        dialogo.exec()


class LienzoCuaderno(QWidget):
    """Hoja diaria con notas arriba y calculadora / vista previa miniatura abajo."""

    guardado_solicitado = Signal(str, str, str)
    alternar_foco_calculadora_solicitado = Signal()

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
        self.boton_atajo_calculadora = QPushButton("Calculadora · Ctrl+Alt+C")
        self.boton_atajo_calculadora.setCheckable(True)
        self.boton_atajo_calculadora.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.boton_atajo_calculadora.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_atajo_calculadora.setStyleSheet("font-size: 11px; padding: 2px 8px;")
        self.boton_atajo_calculadora.setToolTip(
            "Saltar entre el panel activo y la calculadora sin usar el ratón"
        )
        self.boton_atajo_calculadora.clicked.connect(
            self.alternar_foco_calculadora_solicitado.emit
        )
        cabecera.addWidget(self.etiqueta, 1)
        cabecera.addWidget(self.boton_atajo_calculadora, 0)
        contenedor.addLayout(cabecera)

        self.divisor_interno = QSplitter(Qt.Orientation.Vertical)
        self.divisor_interno.setChildrenCollapsible(False)

        self.editor_texto = QPlainTextEdit()
        self.editor_texto.setPlaceholderText("Notas rápidas del día…")
        self.editor_texto.setMinimumHeight(42)

        self.calculadora = CalculadoraContable(gestor_ajustes=self.gestor_ajustes)
        self.calculadora.texto_para_nota.connect(self._insertar_linea_en_notas)

        self.visor_documento_miniatura = VisorMiniaturaDocumento(self)
        self.visor_documento_miniatura.volver_calculadora_solicitado.connect(
            lambda: self.mostrar_vista_previa_documento(False)
        )

        self.pila_inferior = QStackedWidget()
        self.pila_inferior.addWidget(self.calculadora)
        self.pila_inferior.addWidget(self.visor_documento_miniatura)

        self.divisor_interno.addWidget(self.editor_texto)
        self.divisor_interno.addWidget(self.pila_inferior)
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

    def actualizar_miniatura_documento(self, imagenes: list[QImage], titulo: str = "") -> None:
        self.visor_documento_miniatura.establecer_documento(imagenes, titulo)

    def vista_previa_documento_activa(self) -> bool:
        return self.pila_inferior.currentIndex() == 1

    def mostrar_vista_previa_documento(self, mostrar: bool = True) -> None:
        self.pila_inferior.setCurrentIndex(1 if mostrar else 0)

    def alternar_vista_previa_documento(self) -> bool:
        nuevo = not self.vista_previa_documento_activa()
        self.mostrar_vista_previa_documento(nuevo)
        return nuevo

    def enfocar_calculadora(self) -> None:
        if self.vista_previa_documento_activa():
            self.mostrar_vista_previa_documento(False)
        self.calculadora.pantalla_expresion.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.calculadora.pantalla_expresion.selectAll()

    def actualizar_indicador_calculadora(
        self, en_calculadora: bool, atajo: str = "Ctrl+Alt+C"
    ) -> None:
        texto_atajo = str(atajo or "Ctrl+Alt+C").strip() or "Ctrl+Alt+C"
        self.boton_atajo_calculadora.blockSignals(True)
        self.boton_atajo_calculadora.setChecked(bool(en_calculadora))
        self.boton_atajo_calculadora.blockSignals(False)
        self.boton_atajo_calculadora.setText(
            f"Volver al panel · {texto_atajo}"
            if en_calculadora
            else f"Calculadora · {texto_atajo}"
        )
        self.calculadora.pantalla_expresion.setToolTip(
            f"Escribe la operación y pulsa Enter. Pulsa {texto_atajo} para volver al panel activo."
        )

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


__all__ = ["LienzoCuaderno", "VisorMiniaturaDocumento"]
