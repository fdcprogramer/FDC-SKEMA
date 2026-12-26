"""Campo de entrada monetaria inteligente con formato español y decimales configurables."""

from __future__ import annotations

from decimal import Decimal

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QFocusEvent, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget

from fdc_skema.nucleo.base_datos import (
    convertir_a_decimal_precision,
    cuantizador_decimales,
    formatear_monto_contable,
    parsear_monto_es,
)

MAXIMO_DIGITOS_ENTEROS = 15


class CampoMontoContable(QLineEdit):
    """Entrada contable que desplaza enteros (1.000.000,00) y separa decimales solo con ','."""

    valor_cambiado = Signal(Decimal)

    def __init__(
        self,
        decimales: int = 2,
        permitir_negativos: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("campoMontoContable")
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._decimales: int = max(0, min(6, int(decimales)))
        self._permitir_negativos: bool = bool(permitir_negativos)
        self._negativo: bool = False
        self._digitos_enteros: str = ""
        self._digitos_decimales: str = ""
        self._editando_decimales: bool = False
        self._reemplazar_al_escribir: bool = False
        self._actualizando_texto: bool = False
        self._renderizar(posicionar_cursor=True, emitir=False)

    def decimales_activos(self) -> int:
        return self._decimales

    def actualizar_decimales(self, decimales: int) -> None:
        actual = self.valor_decimal()
        self._decimales = max(0, min(6, int(decimales)))
        self.establecer_valor(actual)

    def valor_decimal(self) -> Decimal:
        entero = self._digitos_enteros or "0"
        cuantizador = cuantizador_decimales(self._decimales)
        if self._decimales == 0:
            texto = f"-{entero}" if (self._negativo and entero != "0") else entero
            return Decimal(texto).quantize(cuantizador)
        fraccion = self._digitos_decimales.ljust(self._decimales, "0")[: self._decimales]
        es_cero = entero == "0" and all(digito == "0" for digito in fraccion)
        prefijo = "-" if (self._negativo and not es_cero) else ""
        return Decimal(f"{prefijo}{entero}.{fraccion}").quantize(cuantizador)

    def texto_canonico(self) -> str:
        precision_salida = max(2, self._decimales)
        return format(self.valor_decimal(), f".{precision_salida}f")

    def limpiar_monto(self) -> None:
        self._negativo = False
        self._digitos_enteros = ""
        self._digitos_decimales = ""
        self._editando_decimales = False
        self._renderizar(posicionar_cursor=True, emitir=True)

    def establecer_valor(self, valor: str | int | Decimal | None) -> None:
        if isinstance(valor, str):
            texto = valor.strip()
            es_espanol = (
                "," in texto
                or texto.count(".") > 1
                or (
                    self._decimales == 0
                    and texto.count(".") == 1
                    and len(texto.split(".", 1)[1]) == 3
                )
            )
            numero = (
                parsear_monto_es(texto, self._decimales)
                if es_espanol
                else convertir_a_decimal_precision(texto, self._decimales)
            )
        else:
            numero = convertir_a_decimal_precision(valor, self._decimales)

        if not self._permitir_negativos and numero < Decimal("0"):
            numero = abs(numero)

        plano = format(numero, f".{self._decimales}f")
        self._negativo = plano.startswith("-") and numero != Decimal("0")
        if plano.startswith("-"):
            plano = plano[1:]
        entero, _sep, fraccion = plano.partition(".")
        self._digitos_enteros = entero.lstrip("0")
        if self._decimales > 0 and any(digito != "0" for digito in fraccion):
            self._digitos_decimales = fraccion.rstrip("0")
        else:
            self._digitos_decimales = ""
        self._editando_decimales = False
        self._reemplazar_al_escribir = False
        self._renderizar(posicionar_cursor=True, emitir=True)

    def setText(self, texto: str) -> None:  # noqa: N802
        if self._actualizando_texto:
            super().setText(texto)
            return
        self.establecer_valor(texto)

    def _posicion_cursor_ideal(self, texto: str) -> int:
        if self._decimales == 0:
            return len(texto)
        pos_coma = texto.find(",")
        if pos_coma < 0:
            return len(texto)
        if self._editando_decimales:
            return min(len(texto), pos_coma + 1 + len(self._digitos_decimales))
        return pos_coma

    def _renderizar(self, posicionar_cursor: bool = True, emitir: bool = True) -> None:
        numero = self.valor_decimal()
        formateado = formatear_monto_contable(numero, self._decimales)
        self._actualizando_texto = True
        try:
            super().setText(formateado)
            if posicionar_cursor:
                self.setCursorPosition(self._posicion_cursor_ideal(formateado))
        finally:
            self._actualizando_texto = False
        if emitir:
            self.valor_cambiado.emit(numero)

    def focusInEvent(self, evento: QFocusEvent) -> None:  # noqa: N802
        super().focusInEvent(evento)
        self._reemplazar_al_escribir = True
        QTimer.singleShot(0, self.selectAll)

    def mousePressEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        super().mousePressEvent(evento)
        self._reemplazar_al_escribir = False
        texto = self.text()
        pos_coma = texto.find(",")
        if self._decimales > 0 and pos_coma >= 0 and self.cursorPosition() > pos_coma:
            self._editando_decimales = True
        else:
            self._editando_decimales = False

    def keyPressEvent(self, evento: QKeyEvent) -> None:  # noqa: N802
        tecla = evento.key()
        if tecla in (
            Qt.Key.Key_Tab,
            Qt.Key.Key_Backtab,
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Escape,
        ):
            super().keyPressEvent(evento)
            return

        modificadores = evento.modifiers()
        if modificadores & Qt.KeyboardModifier.ControlModifier:
            if tecla == Qt.Key.Key_C:
                self.copy()
                return
            if tecla == Qt.Key.Key_A:
                self.selectAll()
                self._reemplazar_al_escribir = True
                return
            if tecla == Qt.Key.Key_V:
                portapapeles = QApplication.clipboard()
                if portapapeles is not None:
                    self.establecer_valor(portapapeles.text())
                self._reemplazar_al_escribir = False
                return
            super().keyPressEvent(evento)
            return

        if tecla in (
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Home,
            Qt.Key.Key_End,
        ):
            self._reemplazar_al_escribir = False
            super().keyPressEvent(evento)
            texto = self.text()
            pos_coma = texto.find(",")
            self._editando_decimales = (
                self._decimales > 0 and pos_coma >= 0 and self.cursorPosition() > pos_coma
            )
            return

        texto_tecla = evento.text()
        if texto_tecla == ",":
            if self._decimales == 0:
                evento.accept()
                return
            if self._reemplazar_al_escribir or self.hasSelectedText():
                self._negativo = False
                self._digitos_enteros = ""
                self._reemplazar_al_escribir = False
            self._editando_decimales = True
            self._digitos_decimales = ""
            self._renderizar(posicionar_cursor=True, emitir=True)
            return

        if texto_tecla == ".":
            evento.accept()
            return

        if texto_tecla == "-" and self._permitir_negativos:
            self._negativo = not self._negativo
            self._reemplazar_al_escribir = False
            self._renderizar(posicionar_cursor=True, emitir=True)
            return

        if len(texto_tecla) == 1 and texto_tecla.isdigit():
            if self._reemplazar_al_escribir or self.hasSelectedText():
                self._negativo = False
                self._digitos_enteros = ""
                self._digitos_decimales = ""
                self._editando_decimales = False
                self._reemplazar_al_escribir = False

            if not self._editando_decimales:
                if len(self._digitos_enteros) < MAXIMO_DIGITOS_ENTEROS:
                    self._digitos_enteros = (self._digitos_enteros + texto_tecla).lstrip("0")
                    self._renderizar(posicionar_cursor=True, emitir=True)
            elif self._decimales > 0:
                if len(self._digitos_decimales) < self._decimales:
                    self._digitos_decimales += texto_tecla
                    self._renderizar(posicionar_cursor=True, emitir=True)
            evento.accept()
            return

        if tecla == Qt.Key.Key_Backspace:
            if self.hasSelectedText() or self._reemplazar_al_escribir:
                self._reemplazar_al_escribir = False
                self.limpiar_monto()
                return
            if self._editando_decimales:
                if self._digitos_decimales:
                    self._digitos_decimales = self._digitos_decimales[:-1]
                    self._renderizar(posicionar_cursor=True, emitir=True)
                else:
                    self._editando_decimales = False
                    self._renderizar(posicionar_cursor=True, emitir=False)
                return
            self._digitos_enteros = self._digitos_enteros[:-1]
            if not self._digitos_enteros and not self._digitos_decimales:
                self._negativo = False
            self._renderizar(posicionar_cursor=True, emitir=True)
            return

        if tecla == Qt.Key.Key_Delete:
            self._reemplazar_al_escribir = False
            self.limpiar_monto()
            return

        evento.accept()


__all__ = ["CampoMontoContable"]
