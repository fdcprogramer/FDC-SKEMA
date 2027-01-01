"""Diálogo dedicado para programar cuotas y fechas de pago personalizadas o intermitentes."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.nucleo.base_datos import formatear_monto_contable
from fdc_skema.nucleo.catalogo_monedas import (
    generar_fechas_frecuencia,
    normalizar_cuotas_personalizadas,
    repartir_monto_en_cuotas,
    serializar_cuotas_personalizadas,
)

OPCIONES_INTERVALO_ASISTENTE: tuple[tuple[str, tuple[str, int | None]], ...] = (
    ("Todos los 1.º de cada mes", ("mensual", 1)),
    ("Todos los últimos de cada mes (fin de mes)", ("mensual", 31)),
    ("Mensual (mismo día)", ("mensual", None)),
    ("Quincenal (cada 15 días)", ("quincenal", 1)),
    ("Semanal", ("semanal", None)),
    ("Bimestral", ("bimestral", None)),
    ("Trimestral", ("trimestral", None)),
)


def _decimales_activos() -> int:
    from fdc_skema.interfaz.vistas._ayudantes import obtener_decimales_monto_ui

    return obtener_decimales_monto_ui()


def _qdate_a_date(valor: QDate) -> date:
    return date(valor.year(), valor.month(), valor.day())


def _date_a_qdate(valor: date) -> QDate:
    return QDate(valor.year, valor.month, valor.day)


def _sumar_un_mes_seguro(fecha_base: date) -> date:
    generadas = generar_fechas_frecuencia("mensual", fecha_base.day, None, fecha_base, 2)
    return generadas[1] if len(generadas) >= 2 else fecha_base


class DialogoFechasCuotasPersonalizadas(QDialog):
    """Permite definir N cuotas exactas (3, 4, 6, 10...) con fechas y montos individuales."""

    def __init__(
        self,
        cuotas_iniciales: str | list[dict[str, object]] | None = None,
        monto_referencia: Decimal | str | None = None,
        parent: QWidget | None = None,
        titulo: str = "Plan personalizado de cuotas y fechas · FDC-SKEMA",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.resize(650, 510)
        self._decimales = _decimales_activos()
        self._cuotas_resultado: list[dict[str, object]] = []
        self._editores_fecha: list[QDateEdit] = []
        self._editores_monto: list[CampoMontoContable] = []

        iniciales = self._cargar_iniciales(cuotas_iniciales)
        self._construir_interfaz(iniciales, monto_referencia)
        self._poblar_filas(iniciales)
        self._actualizar_resumen()

        from fdc_skema.interfaz.traductor_ui import obtener_gestor_idioma

        obtener_gestor_idioma().aplicar_a_widget(self)

    @staticmethod
    def _cargar_iniciales(
        cuotas_iniciales: str | list[dict[str, object]] | None,
    ) -> list[dict[str, object]]:
        try:
            cargadas = normalizar_cuotas_personalizadas(cuotas_iniciales)
        except ValueError:
            cargadas = []
        if cargadas:
            return cargadas
        hoy = date.today()
        fechas = generar_fechas_frecuencia("mensual", hoy.day, None, hoy, 3)
        return [{"cuota": i, "fecha": f.isoformat(), "monto": ""} for i, f in enumerate(fechas, start=1)]

    def _construir_interfaz(
        self,
        iniciales: list[dict[str, object]],
        monto_referencia: Decimal | str | None,
    ) -> None:
        raiz = QVBoxLayout(self)
        raiz.setSpacing(8)

        aviso = QLabel(
            "Define la cantidad exacta de cuotas y elige la fecha de pago de cada una "
            "(útil para pagos intermitentes o planes de 3, 4, 6, 10 cuotas). "
            "Los montos por cuota son opcionales."
        )
        aviso.setWordWrap(True)
        raiz.addWidget(aviso)

        raiz.addWidget(self._construir_barra_cantidad_y_asistente(iniciales))
        raiz.addLayout(self._construir_barra_monto_referencia(monto_referencia))

        self.tabla_cuotas = QTableWidget(0, 3)
        self.tabla_cuotas.setHorizontalHeaderLabels(["Cuota", "Fecha de pago", "Monto (opcional)"])
        self.tabla_cuotas.verticalHeader().setVisible(False)
        self.tabla_cuotas.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tabla_cuotas.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        cabecera = self.tabla_cuotas.horizontalHeader()
        cabecera.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        cabecera.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        raiz.addWidget(self.tabla_cuotas, 1)

        self.etiqueta_resumen = QLabel("")
        self.etiqueta_resumen.setStyleSheet("font-weight: 600;")
        raiz.addWidget(self.etiqueta_resumen)

        self.botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.botones.button(QDialogButtonBox.StandardButton.Ok).setText("Guardar fechas")
        self.botones.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.botones.accepted.connect(self._validar_y_aceptar)
        self.botones.rejected.connect(self.reject)
        raiz.addWidget(self.botones)

    def _construir_barra_cantidad_y_asistente(
        self,
        iniciales: list[dict[str, object]],
    ) -> QFrame:
        marco = QFrame()
        marco.setFrameShape(QFrame.Shape.StyledPanel)
        fila = QHBoxLayout(marco)
        fila.setContentsMargins(8, 6, 8, 6)
        fila.setSpacing(6)

        self.spin_cantidad = QSpinBox()
        self.spin_cantidad.setRange(1, 120)
        self.spin_cantidad.setValue(len(iniciales))
        self.spin_cantidad.valueChanged.connect(self._ajustar_cantidad_filas)

        primera_fecha = date.fromisoformat(str(iniciales[0]["fecha"]))
        self.campo_fecha_inicio = QDateEdit(_date_a_qdate(primera_fecha))
        self.campo_fecha_inicio.setCalendarPopup(True)
        self.campo_fecha_inicio.setDisplayFormat("yyyy-MM-dd")

        self.combo_intervalo = QComboBox()
        for etiqueta, dato in OPCIONES_INTERVALO_ASISTENTE:
            self.combo_intervalo.addItem(etiqueta, dato)

        self.boton_autocompletar = QPushButton("Autocompletar fechas")
        self.boton_autocompletar.clicked.connect(self._autocompletar_fechas)

        fila.addWidget(QLabel("Cantidad de cuotas:"))
        fila.addWidget(self.spin_cantidad)
        fila.addWidget(QLabel("Desde:"))
        fila.addWidget(self.campo_fecha_inicio)
        fila.addWidget(self.combo_intervalo, 1)
        fila.addWidget(self.boton_autocompletar)
        return marco

    def _construir_barra_monto_referencia(
        self,
        monto_referencia: Decimal | str | None,
    ) -> QHBoxLayout:
        fila = QHBoxLayout()
        fila.setSpacing(6)
        self.campo_monto_referencia = CampoMontoContable(decimales=self._decimales)
        if monto_referencia is not None:
            try:
                valor = Decimal(str(monto_referencia))
                if valor > Decimal("0"):
                    self.campo_monto_referencia.establecer_valor(str(valor))
            except ValueError:
                self.campo_monto_referencia.limpiar_monto()
        self.boton_repartir = QPushButton("Repartir entre las cuotas")
        self.boton_repartir.clicked.connect(self._repartir_monto_total)
        self.boton_repetir = QPushButton("Repetir en cada cuota")
        self.boton_repetir.clicked.connect(self._repetir_monto_en_cuotas)

        fila.addWidget(QLabel("Monto de referencia:"))
        fila.addWidget(self.campo_monto_referencia, 1)
        fila.addWidget(self.boton_repartir)
        fila.addWidget(self.boton_repetir)
        return fila

    def _crear_fila_cuota(self, indice: int, total: int, fecha_iso: str, monto_txt: str) -> None:
        item_num = QTableWidgetItem(f"Cuota {indice + 1} de {total}")
        item_num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tabla_cuotas.setItem(indice, 0, item_num)

        try:
            f_obj = date.fromisoformat(str(fecha_iso)[:10])
        except ValueError:
            f_obj = date.today()
        editor_fecha = QDateEdit(_date_a_qdate(f_obj))
        editor_fecha.setCalendarPopup(True)
        editor_fecha.setDisplayFormat("yyyy-MM-dd")
        editor_fecha.dateChanged.connect(lambda _d: self._actualizar_resumen())
        self.tabla_cuotas.setCellWidget(indice, 1, editor_fecha)

        editor_monto = CampoMontoContable(decimales=self._decimales)
        if monto_txt:
            editor_monto.establecer_valor(monto_txt)
        editor_monto.valor_cambiado.connect(lambda _v: self._actualizar_resumen())
        self.tabla_cuotas.setCellWidget(indice, 2, editor_monto)

        self._editores_fecha.append(editor_fecha)
        self._editores_monto.append(editor_monto)

    def _poblar_filas(self, filas: list[dict[str, object]]) -> None:
        self._editores_fecha.clear()
        self._editores_monto.clear()
        self.tabla_cuotas.setRowCount(len(filas))
        total = len(filas)
        for idx, item in enumerate(filas):
            self._crear_fila_cuota(idx, total, str(item["fecha"]), str(item.get("monto") or ""))

    def _capturar_filas_actuales(self) -> list[dict[str, object]]:
        resultado: list[dict[str, object]] = []
        for idx, (ed_f, ed_m) in enumerate(zip(self._editores_fecha, self._editores_monto), start=1):
            monto_dec = ed_m.valor_decimal()
            resultado.append(
                {
                    "cuota": idx,
                    "fecha": _qdate_a_date(ed_f.date()).isoformat(),
                    "monto": str(monto_dec) if monto_dec > Decimal("0") else "",
                }
            )
        return resultado

    def _ajustar_cantidad_filas(self, nueva_cantidad: int) -> None:
        filas = self._capturar_filas_actuales()
        if nueva_cantidad <= len(filas):
            filas = filas[:nueva_cantidad]
        else:
            ultima_fecha = (
                date.fromisoformat(str(filas[-1]["fecha"]))
                if filas
                else _qdate_a_date(self.campo_fecha_inicio.date())
            )
            while len(filas) < nueva_cantidad:
                ultima_fecha = _sumar_un_mes_seguro(ultima_fecha)
                filas.append({"cuota": len(filas) + 1, "fecha": ultima_fecha.isoformat(), "monto": ""})
        self._poblar_filas(filas)
        self._actualizar_resumen()

    def _autocompletar_fechas(self) -> None:
        frec, dia_fijo = self.combo_intervalo.currentData() or ("mensual", None)
        fecha_inicio = _qdate_a_date(self.campo_fecha_inicio.date())
        cantidad = self.spin_cantidad.value()
        fechas = generar_fechas_frecuencia(str(frec), dia_fijo, fecha_inicio.month, fecha_inicio, cantidad)
        actuales = self._capturar_filas_actuales()
        nuevas: list[dict[str, object]] = []
        for idx, f_obj in enumerate(fechas):
            monto_prev = str(actuales[idx]["monto"]) if idx < len(actuales) else ""
            nuevas.append({"cuota": idx + 1, "fecha": f_obj.isoformat(), "monto": monto_prev})
        self._poblar_filas(nuevas)
        self._actualizar_resumen()

    def _repartir_monto_total(self) -> None:
        total = self.campo_monto_referencia.valor_decimal()
        if total <= Decimal("0"):
            QMessageBox.information(self, "FDC-SKEMA", "Indica un monto de referencia mayor que cero.")
            return
        partes = repartir_monto_en_cuotas(total, len(self._editores_monto), self._decimales)
        for editor, parte in zip(self._editores_monto, partes):
            editor.establecer_valor(str(parte))
        self._actualizar_resumen()

    def _repetir_monto_en_cuotas(self) -> None:
        monto = self.campo_monto_referencia.valor_decimal()
        if monto <= Decimal("0"):
            QMessageBox.information(self, "FDC-SKEMA", "Indica un monto de referencia mayor que cero.")
            return
        for editor in self._editores_monto:
            editor.establecer_valor(str(monto))
        self._actualizar_resumen()

    def _actualizar_resumen(self) -> None:
        total_filas = len(self._editores_fecha)
        if total_filas == 0:
            self.etiqueta_resumen.setText("Sin cuotas configuradas.")
            return
        fechas = sorted(_qdate_a_date(ed.date()) for ed in self._editores_fecha)
        suma = sum((ed.valor_decimal() for ed in self._editores_monto), Decimal("0.00"))
        suma_txt = formatear_monto_contable(
            suma.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            self._decimales,
        )
        rango = f"{fechas[0].isoformat()} → {fechas[-1].isoformat()}"
        if suma > Decimal("0"):
            self.etiqueta_resumen.setText(
                f"{total_filas} cuota(s) · Fechas: {rango} · Suma total: {suma_txt}"
            )
            return
        self.etiqueta_resumen.setText(f"{total_filas} cuota(s) · Fechas: {rango}")

    def _validar_y_aceptar(self) -> None:
        try:
            self._cuotas_resultado = normalizar_cuotas_personalizadas(self._capturar_filas_actuales())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        if not self._cuotas_resultado:
            QMessageBox.warning(self, "FDC-SKEMA", "Configura al menos una cuota con su fecha.")
            return
        self.accept()

    def obtener_cuotas(self) -> list[dict[str, object]]:
        return list(self._cuotas_resultado)

    def obtener_json_cuotas(self) -> str:
        return serializar_cuotas_personalizadas(self._cuotas_resultado)


__all__ = ["DialogoFechasCuotasPersonalizadas"]
