"""Micro-indicador visual de asistencia por voz sin robar foco al escritorio."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget


class IndicadorVozFlotante(QFrame):
    """HUD compacto sin foco (WindowDoesNotAcceptFocus + WA_ShowWithoutActivating)."""

    deshacer_solicitado = Signal()
    comando_texto_enviado = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("indicadorVozFlotante")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFrameShape(QFrame.Shape.StyledPanel)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(8)
        self.lbl_estado = QLabel("🎙 FDC-SKEMA")
        self.lbl_estado.setStyleSheet("font-weight: 600;")
        self.ed_comando = QLineEdit()
        self.ed_comando.setPlaceholderText("Comando rápido…")
        self.ed_comando.setVisible(False)
        self.ed_comando.setFixedWidth(220)
        self.ed_comando.returnPressed.connect(self._enviar_comando_manual)
        self.btn_teclado = QPushButton("⌨")
        self.btn_teclado.setFixedWidth(28)
        self.btn_teclado.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_teclado.setToolTip("Escribir comando de asistencia manualmente")
        self.btn_teclado.clicked.connect(self._alternar_entrada_manual)
        self.btn_deshacer = QPushButton("Deshacer (15s)")
        self.btn_deshacer.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_deshacer.setVisible(False)
        self.btn_deshacer.clicked.connect(self._al_deshacer)
        lay.addWidget(self.lbl_estado)
        lay.addWidget(self.ed_comando)
        lay.addWidget(self.btn_teclado)
        lay.addWidget(self.btn_deshacer)

        self._reloj_ocultar = QTimer(self)
        self._reloj_ocultar.setSingleShot(True)
        self._reloj_ocultar.timeout.connect(self.hide)

    def _alternar_entrada_manual(self) -> None:
        mostrar = not self.ed_comando.isVisible()
        self.ed_comando.setVisible(mostrar)
        self.adjustSize()
        if mostrar:
            self._reloj_ocultar.stop()
            self.ed_comando.setFocus()
        else:
            self._reloj_ocultar.start(4000)

    def _enviar_comando_manual(self) -> None:
        texto = self.ed_comando.text().strip()
        self.ed_comando.clear()
        self.ed_comando.setVisible(False)
        if texto:
            self.comando_texto_enviado.emit(texto)

    def _al_deshacer(self) -> None:
        self.deshacer_solicitado.emit()
        self.btn_deshacer.setVisible(False)
        self.hide()

    def mostrar_mensaje(self, texto: str, permitir_deshacer: bool = False) -> None:
        self.lbl_estado.setText(f"🎙 {texto}")
        self.btn_deshacer.setVisible(permitir_deshacer)
        self.ed_comando.setVisible(False)
        self.adjustSize()
        pantalla = QGuiApplication.primaryScreen()
        if pantalla is not None:
            area = pantalla.availableGeometry()
            x = area.right() - self.width() - 18
            y = area.bottom() - self.height() - 18
            self.move(max(area.left() + 8, x), max(area.top() + 8, y))
        self.show()
        duracion = 15000 if permitir_deshacer else 4500
        self._reloj_ocultar.start(duracion)


__all__ = ["IndicadorVozFlotante"]
