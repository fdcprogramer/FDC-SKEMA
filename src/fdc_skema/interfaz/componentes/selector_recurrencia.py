"""Selector desplegable visual de frecuencia y día para pagos recurrentes."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QWidget

from fdc_skema.nucleo.catalogo_monedas import (
    NOMBRES_DIAS_SEMANA,
    normalizar_recurrencia_categoria,
)

OPCIONES_FRECUENCIA = (
    ("Puntual (sin recurrencia)", "ninguna"),
    ("Mensual", "mensual"),
    ("Quincenal", "quincenal"),
    ("Semanal", "semanal"),
    ("Bimestral", "bimestral"),
    ("Trimestral", "trimestral"),
    ("Anual", "anual"),
)

OPCIONES_QUINCENAL = (
    ("Días 1 y 15 de cada mes", 1),
    ("Días 5 y 20 de cada mes", 5),
    ("Días 10 y 25 de cada mes", 10),
    ("Día 15 y fin de mes", 15),
)


class SelectorRecurrenciaCategoria(QWidget):
    """Combina frecuencia, día/quincena/día-semana y mes de inicio sin SpinBox crudo."""

    recurrencia_cambiada = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._actualizando = False

        diseno = QHBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        diseno.setSpacing(6)

        self.combo_frecuencia = QComboBox()
        for etiqueta, clave in OPCIONES_FRECUENCIA:
            self.combo_frecuencia.addItem(etiqueta, clave)

        self.combo_dia = QComboBox()
        self.combo_mes = QComboBox()
        from fdc_skema.interfaz.vistas._ayudantes import MESES_LARGOS_ES

        for num, nombre in enumerate(MESES_LARGOS_ES, start=1):
            self.combo_mes.addItem(nombre.capitalize(), num)

        diseno.addWidget(self.combo_frecuencia, 2)
        diseno.addWidget(self.combo_dia, 2)
        diseno.addWidget(self.combo_mes, 1)

        self.combo_frecuencia.currentIndexChanged.connect(self._al_cambiar_frecuencia)
        self.combo_dia.currentIndexChanged.connect(lambda _i: self._emitir_si_activo())
        self.combo_mes.currentIndexChanged.connect(lambda _i: self._emitir_si_activo())
        self._reconstruir_dias("ninguna")

    def _emitir_si_activo(self) -> None:
        if not self._actualizando:
            self.recurrencia_cambiada.emit()

    def _reconstruir_dias(self, frecuencia: str, dia_objetivo: int | None = None) -> None:
        self._actualizando = True
        try:
            self.combo_dia.clear()
            if frecuencia == "ninguna":
                self.combo_dia.setVisible(False)
                self.combo_mes.setVisible(False)
                return

            if frecuencia == "semanal":
                for indice, nombre in enumerate(NOMBRES_DIAS_SEMANA, start=1):
                    self.combo_dia.addItem(f"Cada {nombre}", indice)
                self.combo_dia.setVisible(True)
                self.combo_mes.setVisible(False)
            elif frecuencia == "quincenal":
                valores_presentes: set[int] = set()
                for etiqueta, dia in OPCIONES_QUINCENAL:
                    self.combo_dia.addItem(etiqueta, dia)
                    valores_presentes.add(dia)
                if dia_objetivo is not None and 1 <= int(dia_objetivo) <= 15:
                    dia_int = int(dia_objetivo)
                    if dia_int not in valores_presentes:
                        d2 = 15 if dia_int == 1 else (30 if dia_int == 15 else dia_int + 15)
                        self.combo_dia.addItem(f"Días {dia_int} y {d2} de cada mes", dia_int)
                self.combo_dia.setVisible(True)
                self.combo_mes.setVisible(False)
            else:
                for dia in range(1, 32):
                    if dia == 1:
                        etiqueta = "Todos los 1.º de mes"
                    elif dia == 31:
                        etiqueta = "Todos los días 31 (o fin de mes)"
                    else:
                        etiqueta = f"Todos los días {dia}"
                    self.combo_dia.addItem(etiqueta, dia)
                self.combo_dia.setVisible(True)
                self.combo_mes.setVisible(frecuencia in ("bimestral", "trimestral", "anual"))

            if dia_objetivo is not None:
                indice = self.combo_dia.findData(int(dia_objetivo))
                if indice >= 0:
                    self.combo_dia.setCurrentIndex(indice)
        finally:
            self._actualizando = False

    def _al_cambiar_frecuencia(self) -> None:
        if self._actualizando:
            return
        frecuencia = str(self.combo_frecuencia.currentData() or "ninguna")
        self._reconstruir_dias(frecuencia, 1 if frecuencia != "ninguna" else None)
        self.recurrencia_cambiada.emit()

    def obtener_recurrencia(self) -> tuple[str, int | None, int | None]:
        frecuencia = str(self.combo_frecuencia.currentData() or "ninguna")
        dia = self.combo_dia.currentData() if self.combo_dia.isVisible() else None
        mes = self.combo_mes.currentData() if self.combo_mes.isVisible() else None
        return normalizar_recurrencia_categoria(
            frecuencia,
            int(dia) if dia is not None else None,
            int(mes) if mes is not None else None,
        )

    def establecer_recurrencia(
        self,
        frecuencia: str | None,
        dia_vencimiento: int | None,
        mes_recurrencia: int | None = None,
    ) -> None:
        try:
            frec_norm, dia_norm, mes_norm = normalizar_recurrencia_categoria(
                frecuencia,
                dia_vencimiento,
                mes_recurrencia,
            )
        except ValueError:
            frec_norm, dia_norm, mes_norm = "ninguna", None, None

        self._actualizando = True
        try:
            idx_frec = self.combo_frecuencia.findData(frec_norm)
            self.combo_frecuencia.setCurrentIndex(max(0, idx_frec))
        finally:
            self._actualizando = False

        self._reconstruir_dias(frec_norm, dia_norm)
        if mes_norm is not None and self.combo_mes.isVisible():
            self._actualizando = True
            try:
                idx_mes = self.combo_mes.findData(int(mes_norm))
                if idx_mes >= 0:
                    self.combo_mes.setCurrentIndex(idx_mes)
            finally:
                self._actualizando = False

    def limpiar(self) -> None:
        self.establecer_recurrencia("ninguna", None, None)


__all__ = ["SelectorRecurrenciaCategoria"]
