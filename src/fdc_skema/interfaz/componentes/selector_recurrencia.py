"""Selector unificado de fecha fija, frecuencia constante o cuotas personalizadas."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal

from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QHBoxLayout,
    QPushButton,
    QSpinBox,
    QWidget,
)

from fdc_skema.interfaz.componentes.dialogo_cuotas_personalizadas import (
    DialogoFechasCuotasPersonalizadas,
)
from fdc_skema.nucleo.catalogo_monedas import (
    NOMBRES_DIAS_SEMANA,
    generar_fechas_frecuencia,
    normalizar_cuotas_personalizadas,
    normalizar_programacion_pago,
    serializar_cuotas_personalizadas,
)

OPCIONES_FRECUENCIA = (
    ("Sin fecha agendada", "ninguna"),
    ("Fecha fija única", "fecha_unica"),
    ("Frecuencia: Mensual", "mensual"),
    ("Frecuencia: Quincenal", "quincenal"),
    ("Frecuencia: Semanal", "semanal"),
    ("Frecuencia: Bimestral", "bimestral"),
    ("Frecuencia: Trimestral", "trimestral"),
    ("Frecuencia: Anual", "anual"),
)

OPCIONES_QUINCENAL = (
    ("Días 1 y 15 de cada mes", 1),
    ("Días 5 y 20 de cada mes", 5),
    ("Días 10 y 25 de cada mes", 10),
    ("Día 15 y fin de mes", 15),
)


class SelectorRecurrenciaCategoria(QWidget):
    """Permite elegir fecha fija, frecuencia constante o casilla Personalizado por cuotas."""

    recurrencia_cambiada = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._actualizando = False
        self._cuotas_personalizadas: list[dict[str, object]] = []
        self._proveedor_monto: Callable[[], Decimal] | None = None

        diseno = QHBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        diseno.setSpacing(6)

        self.combo_frecuencia = QComboBox()
        for etiqueta, clave in OPCIONES_FRECUENCIA:
            self.combo_frecuencia.addItem(etiqueta, clave)

        self.campo_fecha_unica = QDateEdit(QDate.currentDate())
        self.campo_fecha_unica.setCalendarPopup(True)
        self.campo_fecha_unica.setDisplayFormat("yyyy-MM-dd")

        self.combo_dia = QComboBox()
        self.combo_mes = QComboBox()
        from fdc_skema.interfaz.vistas._ayudantes import MESES_LARGOS_ES

        for num, nombre in enumerate(MESES_LARGOS_ES, start=1):
            self.combo_mes.addItem(nombre.capitalize(), num)

        self.chk_personalizado = QCheckBox("Personalizado")
        self.chk_personalizado.setToolTip(
            "Activa un plan con cantidad exacta de cuotas y fechas personalizadas."
        )
        self.boton_editar_cuotas = QPushButton("Cuotas / fechas…")
        self.boton_editar_cuotas.setToolTip(
            "Abrir ventana para configurar la cantidad de cuotas y sus fechas de pago."
        )

        diseno.addWidget(self.combo_frecuencia, 2)
        diseno.addWidget(self.campo_fecha_unica, 2)
        diseno.addWidget(self.combo_dia, 2)
        diseno.addWidget(self.combo_mes, 1)
        diseno.addWidget(self.chk_personalizado, 0)
        diseno.addWidget(self.boton_editar_cuotas, 0)

        self.combo_frecuencia.currentIndexChanged.connect(self._al_cambiar_frecuencia)
        self.campo_fecha_unica.dateChanged.connect(lambda _d: self._emitir_si_activo())
        self.combo_dia.currentIndexChanged.connect(lambda _i: self._emitir_si_activo())
        self.combo_mes.currentIndexChanged.connect(lambda _i: self._emitir_si_activo())
        self.chk_personalizado.toggled.connect(self._al_alternar_personalizado)
        self.boton_editar_cuotas.clicked.connect(self._abrir_dialogo_cuotas)

        self._actualizar_visibilidad_controles("ninguna")

    def establecer_proveedor_monto_referencia(
        self,
        proveedor: Callable[[], Decimal] | None,
    ) -> None:
        self._proveedor_monto = proveedor

    def _emitir_si_activo(self) -> None:
        if not self._actualizando:
            self.recurrencia_cambiada.emit()

    def _poblar_dias_semanal(self) -> None:
        for indice, nombre in enumerate(NOMBRES_DIAS_SEMANA, start=1):
            self.combo_dia.addItem(f"Cada {nombre}", indice)

    def _poblar_dias_quincenal(self, dia_objetivo: int | None) -> None:
        valores_presentes: set[int] = set()
        for etiqueta, dia in OPCIONES_QUINCENAL:
            self.combo_dia.addItem(etiqueta, dia)
            valores_presentes.add(dia)
        if dia_objetivo is not None and 1 <= int(dia_objetivo) <= 15 and int(dia_objetivo) not in valores_presentes:
            dia_int = int(dia_objetivo)
            d2 = 15 if dia_int == 1 else (30 if dia_int == 15 else dia_int + 15)
            self.combo_dia.addItem(f"Días {dia_int} y {d2} de cada mes", dia_int)

    def _poblar_dias_mensuales(self) -> None:
        self.combo_dia.addItem("Todos los 1.º de cada mes", 1)
        self.combo_dia.addItem("Todos los últimos de cada mes (fin de mes)", 31)
        for dia in range(2, 31):
            self.combo_dia.addItem(f"Todos los días {dia}", dia)

    def _reconstruir_dias(self, frecuencia: str, dia_objetivo: int | None = None) -> None:
        self._actualizando = True
        try:
            self.combo_dia.clear()
            if frecuencia == "semanal":
                self._poblar_dias_semanal()
            elif frecuencia == "quincenal":
                self._poblar_dias_quincenal(dia_objetivo)
            elif frecuencia not in ("ninguna", "fecha_unica", "personalizado"):
                self._poblar_dias_mensuales()
            if dia_objetivo is not None:
                indice = self.combo_dia.findData(int(dia_objetivo))
                if indice >= 0:
                    self.combo_dia.setCurrentIndex(indice)
        finally:
            self._actualizando = False

    def _actualizar_texto_boton_cuotas(self) -> None:
        total = len(self._cuotas_personalizadas)
        if total == 0:
            self.boton_editar_cuotas.setText("Cuotas / fechas…")
        elif total == 1:
            self.boton_editar_cuotas.setText("1 fecha (Editar…)")
        else:
            self.boton_editar_cuotas.setText(f"{total} cuotas (Editar…)")

    def _actualizar_visibilidad_controles(self, frecuencia: str) -> None:
        es_personalizado = self.chk_personalizado.isChecked()
        self.combo_frecuencia.setEnabled(not es_personalizado)
        self.campo_fecha_unica.setVisible(not es_personalizado and frecuencia == "fecha_unica")
        self.combo_dia.setVisible(
            not es_personalizado and frecuencia not in ("ninguna", "fecha_unica", "personalizado")
        )
        self.combo_mes.setVisible(
            not es_personalizado and frecuencia in ("bimestral", "trimestral", "anual")
        )
        self.boton_editar_cuotas.setVisible(es_personalizado)
        self._actualizar_texto_boton_cuotas()

    def _al_cambiar_frecuencia(self) -> None:
        if self._actualizando:
            return
        frecuencia = str(self.combo_frecuencia.currentData() or "ninguna")
        self._reconstruir_dias(frecuencia, 1 if frecuencia not in ("ninguna", "fecha_unica") else None)
        self._actualizar_visibilidad_controles(frecuencia)
        self.recurrencia_cambiada.emit()

    def _obtener_monto_referencia(self) -> Decimal | None:
        if self._proveedor_monto is None:
            return None
        try:
            valor = self._proveedor_monto()
        except ValueError:
            return None
        return valor if valor > Decimal("0") else None

    def _abrir_dialogo_cuotas(self) -> bool:
        dialogo = DialogoFechasCuotasPersonalizadas(
            cuotas_iniciales=self._cuotas_personalizadas,
            monto_referencia=self._obtener_monto_referencia(),
            parent=self.window(),
        )
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return False
        self._cuotas_personalizadas = dialogo.obtener_cuotas()
        self._actualizar_texto_boton_cuotas()
        self._emitir_si_activo()
        return True

    def _al_alternar_personalizado(self, marcado: bool) -> None:
        if self._actualizando:
            return
        if marcado:
            if not self._abrir_dialogo_cuotas() and not self._cuotas_personalizadas:
                self._actualizando = True
                try:
                    self.chk_personalizado.setChecked(False)
                finally:
                    self._actualizando = False
        frecuencia = str(self.combo_frecuencia.currentData() or "ninguna")
        self._actualizar_visibilidad_controles(frecuencia)
        self.recurrencia_cambiada.emit()

    def obtener_cuotas_personalizadas(self) -> list[dict[str, object]]:
        return list(self._cuotas_personalizadas)

    def obtener_programacion(self) -> tuple[str, int | None, int | None, str]:
        if self.chk_personalizado.isChecked():
            return normalizar_programacion_pago(
                "personalizado",
                None,
                None,
                self._cuotas_personalizadas,
            )
        frecuencia = str(self.combo_frecuencia.currentData() or "ninguna")
        if frecuencia == "fecha_unica":
            qd = self.campo_fecha_unica.date()
            fecha_iso = date(qd.year(), qd.month(), qd.day()).isoformat()
            return normalizar_programacion_pago(
                "fecha_unica",
                None,
                None,
                [{"cuota": 1, "fecha": fecha_iso, "monto": ""}],
            )
        dia = self.combo_dia.currentData() if not self.combo_dia.isHidden() else None
        mes = self.combo_mes.currentData() if not self.combo_mes.isHidden() else None
        return normalizar_programacion_pago(
            frecuencia,
            int(dia) if dia is not None else None,
            int(mes) if mes is not None else None,
            "",
        )

    def obtener_recurrencia(self) -> tuple[str, int | None, int | None]:
        frec, dia, mes, _fechas = self.obtener_programacion()
        return frec, dia, mes

    def establecer_recurrencia(
        self,
        frecuencia: str | None,
        dia_vencimiento: int | None,
        mes_recurrencia: int | None = None,
        fechas_personalizadas: str | list[dict[str, object]] | None = "",
    ) -> None:
        try:
            frec_norm, dia_norm, mes_norm, fechas_norm = normalizar_programacion_pago(
                frecuencia,
                dia_vencimiento,
                mes_recurrencia,
                fechas_personalizadas,
            )
        except ValueError:
            frec_norm, dia_norm, mes_norm, fechas_norm = "ninguna", None, None, ""

        self._actualizando = True
        try:
            if frec_norm == "personalizado":
                self._cuotas_personalizadas = normalizar_cuotas_personalizadas(fechas_norm)
                self.chk_personalizado.setChecked(True)
            else:
                self._cuotas_personalizadas = []
                self.chk_personalizado.setChecked(False)
                if frec_norm == "fecha_unica":
                    lista = normalizar_cuotas_personalizadas(fechas_norm)
                    if lista:
                        f_obj = date.fromisoformat(str(lista[0]["fecha"]))
                        self.campo_fecha_unica.setDate(QDate(f_obj.year, f_obj.month, f_obj.day))
                idx_frec = self.combo_frecuencia.findData(frec_norm)
                self.combo_frecuencia.setCurrentIndex(max(0, idx_frec))
        finally:
            self._actualizando = False

        self._reconstruir_dias(frec_norm, dia_norm)
        if mes_norm is not None and not self.chk_personalizado.isChecked():
            self._actualizando = True
            try:
                idx_mes = self.combo_mes.findData(int(mes_norm))
                if idx_mes >= 0:
                    self.combo_mes.setCurrentIndex(idx_mes)
            finally:
                self._actualizando = False
        self._actualizar_visibilidad_controles(frec_norm)

    def obtener_json_cuotas(self) -> str:
        return serializar_cuotas_personalizadas(self._cuotas_personalizadas)

    def limpiar(self) -> None:
        self.establecer_recurrencia("ninguna", None, None, "")


OPCIONES_FRECUENCIA_MOVIMIENTO: tuple[tuple[str, tuple[str, int | None]], ...] = (
    ("Todos los 1.º de cada mes", ("mensual", 1)),
    ("Todos los últimos de cada mes", ("mensual", 31)),
    ("Mensual (mismo día)", ("mensual", None)),
    ("Quincenal", ("quincenal", 1)),
    ("Semanal", ("semanal", None)),
    ("Bimestral", ("bimestral", None)),
    ("Trimestral", ("trimestral", None)),
    ("Anual", ("anual", None)),
)


class SelectorProgramacionMovimiento(QWidget):
    """Selector compacto para agendar un movimiento: fecha única, constante o personalizado."""

    programacion_cambiada = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._actualizando = False
        self._cuotas_personalizadas: list[dict[str, object]] = []
        self._proveedor_monto: Callable[[], Decimal] | None = None
        self._proveedor_fecha: Callable[[], date] | None = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)

        self.combo_modalidad = QComboBox()
        self.combo_modalidad.addItem("Fecha fija única (1 pago)", "unica")
        self.combo_modalidad.addItem("Frecuencia constante", "constante")

        self.combo_frecuencia = QComboBox()
        for etiqueta, dato in OPCIONES_FRECUENCIA_MOVIMIENTO:
            self.combo_frecuencia.addItem(etiqueta, dato)

        self.spin_pagos = QSpinBox()
        self.spin_pagos.setRange(2, 60)
        self.spin_pagos.setValue(6)
        self.spin_pagos.setSuffix(" pagos")

        self.chk_personalizado = QCheckBox("Personalizado")
        self.chk_personalizado.setToolTip(
            "Permite elegir la cantidad exacta de cuotas y la fecha de cada pago."
        )
        self.boton_editar_cuotas = QPushButton("Cuotas / fechas…")

        lay.addWidget(self.combo_modalidad, 2)
        lay.addWidget(self.combo_frecuencia, 2)
        lay.addWidget(self.spin_pagos, 0)
        lay.addWidget(self.chk_personalizado, 0)
        lay.addWidget(self.boton_editar_cuotas, 0)

        self.combo_modalidad.currentIndexChanged.connect(self._al_cambiar_modalidad)
        self.combo_frecuencia.currentIndexChanged.connect(lambda _i: self._emitir_si_activo())
        self.spin_pagos.valueChanged.connect(lambda _v: self._emitir_si_activo())
        self.chk_personalizado.toggled.connect(self._al_alternar_personalizado)
        self.boton_editar_cuotas.clicked.connect(self._abrir_dialogo_cuotas)
        self._actualizar_visibilidad()

    def establecer_proveedores(
        self,
        proveedor_monto: Callable[[], Decimal] | None,
        proveedor_fecha: Callable[[], date] | None,
    ) -> None:
        self._proveedor_monto = proveedor_monto
        self._proveedor_fecha = proveedor_fecha

    def _emitir_si_activo(self) -> None:
        if not self._actualizando:
            self.programacion_cambiada.emit()

    def _actualizar_visibilidad(self) -> None:
        es_pers = self.chk_personalizado.isChecked()
        es_const = (not es_pers) and (str(self.combo_modalidad.currentData() or "unica") == "constante")
        self.combo_modalidad.setEnabled(not es_pers)
        self.combo_frecuencia.setVisible(es_const)
        self.spin_pagos.setVisible(es_const)
        self.boton_editar_cuotas.setVisible(es_pers)
        total = len(self._cuotas_personalizadas)
        self.boton_editar_cuotas.setText(
            f"{total} cuotas (Editar…)" if total > 1 else ("1 fecha (Editar…)" if total == 1 else "Cuotas / fechas…")
        )

    def _al_cambiar_modalidad(self) -> None:
        if not self._actualizando:
            self._actualizar_visibilidad()
            self.programacion_cambiada.emit()

    def _abrir_dialogo_cuotas(self) -> bool:
        monto_ref: Decimal | None = None
        if self._proveedor_monto is not None:
            try:
                val = self._proveedor_monto()
                monto_ref = val if val > Decimal("0") else None
            except ValueError:
                monto_ref = None
        dialogo = DialogoFechasCuotasPersonalizadas(
            cuotas_iniciales=self._cuotas_personalizadas,
            monto_referencia=monto_ref,
            parent=self.window(),
        )
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return False
        self._cuotas_personalizadas = dialogo.obtener_cuotas()
        self._actualizar_visibilidad()
        self._emitir_si_activo()
        return True

    def _al_alternar_personalizado(self, marcado: bool) -> None:
        if self._actualizando:
            return
        if marcado and not self._abrir_dialogo_cuotas() and not self._cuotas_personalizadas:
            self._actualizando = True
            try:
                self.chk_personalizado.setChecked(False)
            finally:
                self._actualizando = False
        self._actualizar_visibilidad()
        self.programacion_cambiada.emit()

    def es_multiple(self) -> bool:
        return self.chk_personalizado.isChecked() or str(self.combo_modalidad.currentData() or "unica") == "constante"

    def obtener_cuotas(self, fecha_base: date | None = None) -> list[dict[str, object]]:
        if self.chk_personalizado.isChecked():
            return normalizar_cuotas_personalizadas(self._cuotas_personalizadas)
        if str(self.combo_modalidad.currentData() or "unica") != "constante":
            return []
        inicio = fecha_base or (self._proveedor_fecha() if self._proveedor_fecha is not None else date.today())
        frec, dia_fijo = self.combo_frecuencia.currentData() or ("mensual", None)
        fechas = generar_fechas_frecuencia(str(frec), dia_fijo, inicio.month, inicio, self.spin_pagos.value())
        return [{"cuota": i, "fecha": f.isoformat(), "monto": ""} for i, f in enumerate(fechas, start=1)]

    def establecer_cuotas_personalizadas(self, cuotas: str | list[dict[str, object]]) -> None:
        self._actualizando = True
        try:
            self._cuotas_personalizadas = normalizar_cuotas_personalizadas(cuotas)
            self.chk_personalizado.setChecked(bool(self._cuotas_personalizadas))
        finally:
            self._actualizando = False
        self._actualizar_visibilidad()

    def limpiar(self) -> None:
        self._actualizando = True
        try:
            self._cuotas_personalizadas = []
            self.chk_personalizado.setChecked(False)
            self.combo_modalidad.setCurrentIndex(0)
            self.spin_pagos.setValue(6)
        finally:
            self._actualizando = False
        self._actualizar_visibilidad()


__all__ = ["SelectorProgramacionMovimiento", "SelectorRecurrenciaCategoria"]
