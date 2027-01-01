"""Diálogo directo para registrar un ingreso/cobro o egreso en una cuenta específica."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.componentes.selector_recurrencia import SelectorProgramacionMovimiento
from fdc_skema.nucleo.base_datos import (
    convertir_tasa_decimal,
    formatear_monto_contable,
)

CERO_MONEDA = Decimal("0.00")


def _cuantizar_centavos(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _decimales_ui() -> int:
    from fdc_skema.interfaz.vistas._ayudantes import obtener_decimales_monto_ui

    return obtener_decimales_monto_ui()


def _formatear_dinero_local(valor: Decimal, simbolo: str = "") -> str:
    texto = formatear_monto_contable(valor, _decimales_ui())
    prefijo = str(simbolo or "").strip()
    return f"{prefijo} {texto}" if prefijo else texto


class DialogoMovimientoCuenta(QDialog):
    """Permite sumar saldo (ingreso/cobro) o restar saldo (egreso) directo en una cuenta."""

    def __init__(
        self,
        servicio_finanzas,
        ambito: str = "personal",
        id_cuenta_inicial: int | None = None,
        tipo_inicial: str = "ingreso",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.servicio_finanzas = servicio_finanzas
        self._ambito_base = "negocio" if str(ambito or "").strip().lower() == "negocio" else "personal"
        self._id_cuenta_inicial = int(id_cuenta_inicial) if id_cuenta_inicial is not None else None
        self._tipo_activo = "gasto" if str(tipo_inicial or "").strip().lower() == "gasto" else "ingreso"
        self.id_movimiento_creado: int | None = None

        self._saldos_por_cuenta: dict[int, Decimal] = {}
        self._moneda_por_cuenta: dict[int, str] = {}
        self._ambito_por_cuenta: dict[int, str] = {}
        self._simbolo_por_moneda: dict[str, str] = {}

        self.resize(520, 480)
        self._construir_interfaz()
        self._cargar_catalogos()
        self._establecer_modo(self._tipo_activo)
        self._conectar_senales()
        self._sincronizar_moneda_cuenta()
        self._actualizar_impacto_saldo()
        self.campo_monto.setFocus()

    def _construir_interfaz(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setSpacing(10)

        barra_modo = QHBoxLayout()
        barra_modo.setSpacing(8)
        self.boton_ingreso = QPushButton("+ Ingreso / Cobro (Sumar saldo)")
        self.boton_ingreso.setCheckable(True)
        self.boton_ingreso.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_egreso = QPushButton("− Egreso / Salida (Restar saldo)")
        self.boton_egreso.setCheckable(True)
        self.boton_egreso.setCursor(Qt.CursorShape.PointingHandCursor)
        barra_modo.addWidget(self.boton_ingreso, 1)
        barra_modo.addWidget(self.boton_egreso, 1)
        raiz.addLayout(barra_modo)

        self.marco_impacto = QFrame()
        self.marco_impacto.setFrameShape(QFrame.Shape.StyledPanel)
        lay_impacto = QVBoxLayout(self.marco_impacto)
        lay_impacto.setContentsMargins(10, 8, 10, 8)
        self.etiqueta_impacto_saldo = QLabel("")
        self.etiqueta_impacto_saldo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.etiqueta_impacto_saldo.setWordWrap(True)
        self.etiqueta_impacto_saldo.setStyleSheet("font-size: 13px; font-weight: 600;")
        lay_impacto.addWidget(self.etiqueta_impacto_saldo)
        raiz.addWidget(self.marco_impacto)

        formulario = QFormLayout()
        formulario.setSpacing(8)
        dec = _decimales_ui()

        self.lbl_cuenta = QLabel("Cuenta receptora (suma saldo):")
        self.selector_cuenta = QComboBox()
        self.lbl_fecha = QLabel("Fecha del cobro:")
        self.campo_fecha = QDateEdit(QDate.currentDate())
        self.campo_fecha.setCalendarPopup(True)
        self.campo_fecha.setDisplayFormat("yyyy-MM-dd")
        self.lbl_programacion = QLabel("Modalidad de agenda:")
        self.selector_programacion = SelectorProgramacionMovimiento()

        self.lbl_monto = QLabel("Monto recibido:")
        self.campo_monto = CampoMontoContable(decimales=dec)

        self.selector_moneda = QComboBox()
        self.campo_tasa = QLineEdit("1.00")
        self.campo_tasa.setMaximumWidth(100)
        fila_divisa = QHBoxLayout()
        fila_divisa.addWidget(self.selector_moneda, 1)
        fila_divisa.addWidget(QLabel("Tasa:"))
        fila_divisa.addWidget(self.campo_tasa)

        self.lbl_estado = QLabel("Estado del cobro:")
        self.selector_estado = QComboBox()

        self.lbl_descripcion = QLabel("Concepto del cobro / ingreso:")
        self.campo_descripcion = QLineEdit()

        self.lbl_categoria = QLabel("Categoría de ingreso:")
        self.selector_categoria = QComboBox()
        self.boton_nueva_categoria = QPushButton("+")
        self.boton_nueva_categoria.setFixedWidth(30)
        self.boton_nueva_categoria.setToolTip("Crear nueva categoría rápida")
        fila_cat = QHBoxLayout()
        fila_cat.setContentsMargins(0, 0, 0, 0)
        fila_cat.setSpacing(4)
        fila_cat.addWidget(self.selector_categoria, 1)
        fila_cat.addWidget(self.boton_nueva_categoria)
        cont_cat = QWidget()
        cont_cat.setLayout(fila_cat)

        self.lbl_contacto = QLabel("Pagador / Cliente:")
        self.selector_contacto = QComboBox()

        self.lbl_medio = QLabel("Medio de cobro / Referencia:")
        self.campo_medio = QLineEdit()
        self.campo_referencia = QLineEdit()
        fila_medio = QHBoxLayout()
        fila_medio.addWidget(self.campo_medio, 1)
        fila_medio.addWidget(self.campo_referencia, 1)

        formulario.addRow(self.lbl_cuenta, self.selector_cuenta)
        formulario.addRow(self.lbl_fecha, self.campo_fecha)
        formulario.addRow(self.lbl_programacion, self.selector_programacion)
        formulario.addRow(self.lbl_monto, self.campo_monto)
        formulario.addRow("Divisa / Tasa de cambio:", fila_divisa)
        formulario.addRow(self.lbl_estado, self.selector_estado)
        formulario.addRow(self.lbl_descripcion, self.campo_descripcion)
        formulario.addRow(self.lbl_categoria, cont_cat)
        formulario.addRow(self.lbl_contacto, self.selector_contacto)
        formulario.addRow(self.lbl_medio, fila_medio)
        raiz.addLayout(formulario)
        raiz.addStretch(1)

        fila_botones = QHBoxLayout()
        self.boton_cancelar = QPushButton("Cancelar")
        self.boton_confirmar = QPushButton("+ Sumar ingreso a la cuenta")
        self.boton_confirmar.setDefault(True)
        fila_botones.addStretch(1)
        fila_botones.addWidget(self.boton_cancelar)
        fila_botones.addWidget(self.boton_confirmar)
        raiz.addLayout(fila_botones)

    def _conectar_senales(self) -> None:
        self.boton_ingreso.clicked.connect(lambda: self._establecer_modo("ingreso"))
        self.boton_egreso.clicked.connect(lambda: self._establecer_modo("gasto"))
        self.selector_cuenta.currentIndexChanged.connect(self._sincronizar_moneda_cuenta)
        self.selector_cuenta.currentIndexChanged.connect(self._al_cambiar_cuenta)
        self.selector_estado.currentIndexChanged.connect(self._actualizar_texto_boton_confirmar)
        self.selector_estado.currentIndexChanged.connect(self._actualizar_impacto_saldo)
        self.selector_moneda.currentIndexChanged.connect(self._actualizar_impacto_saldo)
        self.campo_tasa.textChanged.connect(self._actualizar_impacto_saldo)
        self.campo_monto.valor_cambiado.connect(lambda _v: self._actualizar_impacto_saldo())
        self.selector_programacion.establecer_proveedores(
            lambda: self.campo_monto.valor_decimal(),
            lambda: date(
                self.campo_fecha.date().year(),
                self.campo_fecha.date().month(),
                self.campo_fecha.date().day(),
            ),
        )
        self.selector_programacion.programacion_cambiada.connect(self._actualizar_texto_boton_confirmar)
        self.selector_programacion.programacion_cambiada.connect(self._actualizar_impacto_saldo)
        self.boton_nueva_categoria.clicked.connect(self._crear_categoria_rapida)
        self.boton_cancelar.clicked.connect(self.reject)
        self.boton_confirmar.clicked.connect(self.registrar)

    def _poblar_selector_monedas(self) -> None:
        self._simbolo_por_moneda.clear()
        self.selector_moneda.blockSignals(True)
        self.selector_moneda.clear()
        for mon in self.servicio_finanzas.listar_monedas():
            cod = str(mon["codigo"]).strip().upper()
            sim = str(mon["simbolo"] or cod)
            self._simbolo_por_moneda[cod] = sim
            self.selector_moneda.addItem(f"{cod} ({sim})", cod)
        self.selector_moneda.blockSignals(False)

    def _obtener_cuentas_disponibles(self) -> list[dict[str, object]]:
        cuentas_ambito = [
            c for c in self.servicio_finanzas.obtener_saldos_cuentas(self._ambito_base) if c["activa"]
        ]
        if not cuentas_ambito:
            cuentas_ambito = [
                c for c in self.servicio_finanzas.obtener_saldos_cuentas(None) if c["activa"]
            ]
        if self._id_cuenta_inicial is None or any(
            int(c["id"]) == self._id_cuenta_inicial for c in cuentas_ambito
        ):
            return cuentas_ambito
        todas = self.servicio_finanzas.obtener_saldos_cuentas(None)
        encontrada = next((c for c in todas if int(c["id"]) == self._id_cuenta_inicial), None)
        if encontrada is not None:
            cuentas_ambito.insert(0, encontrada)
        return cuentas_ambito

    def _poblar_selector_cuentas(self, cuentas: list[dict[str, object]]) -> None:
        self._saldos_por_cuenta.clear()
        self._moneda_por_cuenta.clear()
        self._ambito_por_cuenta.clear()
        self.selector_cuenta.blockSignals(True)
        self.selector_cuenta.clear()
        for cta in cuentas:
            cid = int(cta["id"])
            cod_m = str(cta["codigo_moneda"]).strip().upper()
            self._saldos_por_cuenta[cid] = Decimal(str(cta["saldo_actual"]))
            self._moneda_por_cuenta[cid] = cod_m
            self._ambito_por_cuenta[cid] = str(cta["ambito"])
            self.selector_cuenta.addItem(f"{cta['nombre']} ({cod_m})", cid)
        if self._id_cuenta_inicial is not None:
            idx = self.selector_cuenta.findData(self._id_cuenta_inicial)
            if idx >= 0:
                self.selector_cuenta.setCurrentIndex(idx)
        self.selector_cuenta.blockSignals(False)

    def _poblar_selector_contactos(self) -> None:
        self.selector_contacto.clear()
        self.selector_contacto.addItem("Sin contacto", None)
        for contacto in self.servicio_finanzas.listar_contactos():
            self.selector_contacto.addItem(str(contacto["nombre"]), int(contacto["id"]))

    def _cargar_catalogos(self) -> None:
        self._poblar_selector_monedas()
        self._poblar_selector_cuentas(self._obtener_cuentas_disponibles())
        self._poblar_selector_contactos()

    def _ambito_cuenta_actual(self) -> str:
        cid = self.selector_cuenta.currentData()
        if cid is not None and int(cid) in self._ambito_por_cuenta:
            return self._ambito_por_cuenta[int(cid)]
        return self._ambito_base

    def _recargar_categorias_por_modo(self) -> None:
        id_previo = self.selector_categoria.currentData()
        flujos_ok = ("ingreso",) if self._tipo_activo == "ingreso" else ("gasto", "ahorro")
        self.selector_categoria.clear()
        self.selector_categoria.addItem("Sin categoría", None)
        ambito_cta = self._ambito_cuenta_actual()
        for cat in self.servicio_finanzas.listar_categorias(ambito=ambito_cta):
            if str(cat["flujo"]).strip().lower() in flujos_ok:
                self.selector_categoria.addItem(str(cat["nombre"]), int(cat["id"]))
        if id_previo is not None:
            idx = self.selector_categoria.findData(id_previo)
            if idx >= 0:
                self.selector_categoria.setCurrentIndex(idx)

    def _al_cambiar_cuenta(self) -> None:
        self._recargar_categorias_por_modo()
        self._actualizar_impacto_saldo()

    def _establecer_modo(self, tipo: str) -> None:
        self._tipo_activo = "gasto" if tipo == "gasto" else "ingreso"
        es_ingreso = self._tipo_activo == "ingreso"
        self.boton_ingreso.setChecked(es_ingreso)
        self.boton_egreso.setChecked(not es_ingreso)
        self.setWindowTitle(
            "Registrar ingreso / cobro en cuenta · FDC-SKEMA"
            if es_ingreso
            else "Registrar egreso / salida en cuenta · FDC-SKEMA"
        )
        self.lbl_cuenta.setText(
            "Cuenta receptora (suma saldo):" if es_ingreso else "Cuenta de origen (resta saldo):"
        )
        self.lbl_fecha.setText("Fecha del cobro:" if es_ingreso else "Fecha del pago:")
        self.lbl_monto.setText("Monto recibido:" if es_ingreso else "Monto de salida:")
        self.lbl_estado.setText("Estado del cobro:" if es_ingreso else "Estado del pago:")
        self.lbl_descripcion.setText(
            "Concepto del cobro / ingreso:" if es_ingreso else "Concepto del egreso:"
        )
        self.lbl_categoria.setText(
            "Categoría de ingreso:" if es_ingreso else "Categoría de egreso:"
        )
        self.lbl_contacto.setText(
            "Pagador / Cliente:" if es_ingreso else "Proveedor / Beneficiario:"
        )
        self.lbl_medio.setText(
            "Medio de cobro / Referencia:" if es_ingreso else "Medio de pago / Referencia:"
        )
        self.campo_descripcion.setPlaceholderText(
            "Ej. Cobro de factura, venta al contado, honorarios…"
            if es_ingreso
            else "Ej. Pago de proveedor, servicio, compra…"
        )
        self.campo_medio.setPlaceholderText("Ej. transferencia, pago móvil, efectivo")
        self.campo_referencia.setPlaceholderText(
            "N.º recibo / comprobante" if es_ingreso else "N.º factura / pago"
        )

        estado_prev = str(self.selector_estado.currentData() or "pagado")
        self.selector_estado.blockSignals(True)
        self.selector_estado.clear()
        if es_ingreso:
            self.selector_estado.addItem("Cobrado (sumar al saldo ahora)", "pagado")
            self.selector_estado.addItem("Por cobrar (pendiente)", "pendiente")
        else:
            self.selector_estado.addItem("Pagado (restar del saldo ahora)", "pagado")
            self.selector_estado.addItem("Por pagar (pendiente)", "pendiente")
        idx_est = self.selector_estado.findData(estado_prev)
        self.selector_estado.setCurrentIndex(max(0, idx_est))
        self.selector_estado.blockSignals(False)

        self._aplicar_estilo_visual_modo(es_ingreso)
        self._recargar_categorias_por_modo()
        self._actualizar_texto_boton_confirmar()
        self._actualizar_impacto_saldo()

    def _aplicar_estilo_visual_modo(self, es_ingreso: bool) -> None:
        estilo_inactivo = "padding: 6px 10px;"
        if es_ingreso:
            self.boton_ingreso.setStyleSheet(
                "border: 2px solid #10B981; background-color: rgba(16, 185, 129, 38); font-weight: 700; padding: 6px 10px;"
            )
            self.boton_egreso.setStyleSheet(estilo_inactivo)
            self.marco_impacto.setStyleSheet(
                "border-left: 4px solid #10B981; background-color: rgba(16, 185, 129, 22);"
            )
            self.boton_confirmar.setStyleSheet(
                "border: 1px solid #10B981; background-color: rgba(16, 185, 129, 42); font-weight: 700; padding: 6px 14px;"
            )
            return
        self.boton_egreso.setStyleSheet(
            "border: 2px solid #EF4444; background-color: rgba(239, 68, 68, 38); font-weight: 700; padding: 6px 10px;"
        )
        self.boton_ingreso.setStyleSheet(estilo_inactivo)
        self.marco_impacto.setStyleSheet(
            "border-left: 4px solid #EF4444; background-color: rgba(239, 68, 68, 22);"
        )
        self.boton_confirmar.setStyleSheet(
            "border: 1px solid #EF4444; background-color: rgba(239, 68, 68, 42); font-weight: 700; padding: 6px 14px;"
        )

    def _actualizar_texto_boton_confirmar(self) -> None:
        es_ingreso = self._tipo_activo == "ingreso"
        es_pagado = str(self.selector_estado.currentData() or "pagado") == "pagado"
        if self.selector_programacion.es_multiple():
            self.boton_confirmar.setText("Agendar cuotas / pagos")
            return
        if es_ingreso:
            texto = "+ Sumar ingreso a la cuenta" if es_pagado else "Registrar cuenta por cobrar"
        else:
            texto = "− Restar egreso de la cuenta" if es_pagado else "Registrar cuenta por pagar"
        self.boton_confirmar.setText(texto)

    def _sincronizar_moneda_cuenta(self) -> None:
        cid = self.selector_cuenta.currentData()
        if cid is None:
            return
        moneda = self._moneda_por_cuenta.get(int(cid))
        if not moneda:
            return
        idx = self.selector_moneda.findData(moneda)
        if idx >= 0:
            self.selector_moneda.setCurrentIndex(idx)

    def _calcular_monto_en_moneda_cuenta(self, moneda_cuenta: str) -> Decimal:
        monto = self.campo_monto.valor_decimal()
        moneda_mov = str(self.selector_moneda.currentData() or moneda_cuenta).strip().upper()
        if moneda_mov == moneda_cuenta:
            return _cuantizar_centavos(monto)
        try:
            tasa = convertir_tasa_decimal(self.campo_tasa.text().strip() or "1.00")
        except ValueError:
            tasa = Decimal("1.000000")
        if tasa <= Decimal("0"):
            tasa = Decimal("1.000000")
        return _cuantizar_centavos(monto * tasa)

    def _actualizar_impacto_saldo(self) -> None:
        cid = self.selector_cuenta.currentData()
        if cid is None:
            self.etiqueta_impacto_saldo.setText("Primero crea una cuenta activa.")
            return
        id_cuenta = int(cid)
        saldo_actual = self._saldos_por_cuenta.get(id_cuenta, CERO_MONEDA)
        moneda_cta = self._moneda_por_cuenta.get(id_cuenta, "")
        simbolo = self._simbolo_por_moneda.get(moneda_cta, moneda_cta)
        actual_txt = _formatear_dinero_local(saldo_actual, simbolo)
        es_ingreso = self._tipo_activo == "ingreso"
        es_pagado = str(self.selector_estado.currentData() or "pagado") == "pagado"
        if self.selector_programacion.es_multiple():
            cuotas = self.selector_programacion.obtener_cuotas()
            if cuotas:
                self.etiqueta_impacto_saldo.setText(
                    f"Saldo actual: {actual_txt} · Se agendarán {len(cuotas)} pago(s) "
                    f"({cuotas[0]['fecha']} → {cuotas[-1]['fecha']})"
                )
                return
        if not es_pagado:
            cola = "por cobrar" if es_ingreso else "por pagar"
            self.etiqueta_impacto_saldo.setText(
                f"Saldo actual: {actual_txt} (quedará pendiente {cola})"
            )
            return
        delta = self._calcular_monto_en_moneda_cuenta(moneda_cta)
        nuevo = _cuantizar_centavos(saldo_actual + delta if es_ingreso else saldo_actual - delta)
        nuevo_txt = _formatear_dinero_local(nuevo, simbolo)
        if es_ingreso:
            self.etiqueta_impacto_saldo.setText(
                f"Saldo actual: {actual_txt} → Nuevo saldo tras ingreso (+): {nuevo_txt}"
            )
        else:
            self.etiqueta_impacto_saldo.setText(
                f"Saldo actual: {actual_txt} → Nuevo saldo tras egreso (−): {nuevo_txt}"
            )

    def _crear_categoria_rapida(self) -> None:
        etiqueta = "ingreso" if self._tipo_activo == "ingreso" else "egreso"
        nombre, aceptado = QInputDialog.getText(
            self,
            f"Nueva categoría de {etiqueta}",
            "Nombre de la categoría:",
        )
        if not aceptado or not nombre.strip():
            return
        cid = self.selector_cuenta.currentData()
        moneda = self._moneda_por_cuenta.get(int(cid)) if cid is not None else None
        try:
            nuevo_id = self.servicio_finanzas.agregar_categoria(
                nombre=nombre.strip(),
                flujo=self._tipo_activo,
                ambito=self._ambito_cuenta_actual(),
                grupo_presupuesto="operativo",
                presupuesto_mensual="0.00",
                codigo_moneda=moneda,
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self._recargar_categorias_por_modo()
        idx = self.selector_categoria.findData(nuevo_id)
        if idx >= 0:
            self.selector_categoria.setCurrentIndex(idx)

    def registrar(self) -> int | None:
        cid = self.selector_cuenta.currentData()
        if cid is None:
            QMessageBox.warning(self, "FDC-SKEMA", "Primero crea al menos una cuenta activa.")
            return None
        if self.campo_monto.valor_decimal() <= Decimal("0.00"):
            QMessageBox.warning(self, "FDC-SKEMA", "Indica un monto mayor que cero.")
            self.campo_monto.setFocus()
            return None
        id_cuenta = int(cid)
        moneda_sel = self.selector_moneda.currentData()
        datos_mov: dict[str, object] = {
            "fecha": self.campo_fecha.date().toString("yyyy-MM-dd"),
            "tipo": self._tipo_activo,
            "id_cuenta_origen": id_cuenta,
            "monto": self.campo_monto.texto_canonico(),
            "ambito": self._ambito_cuenta_actual(),
            "estado_pago": str(self.selector_estado.currentData() or "pagado"),
            "id_categoria": self.selector_categoria.currentData(),
            "id_contacto": self.selector_contacto.currentData(),
            "codigo_moneda": str(moneda_sel) if moneda_sel else None,
            "tasa_cambio": self.campo_tasa.text().strip() or "1.00",
            "medio_pago": self.campo_medio.text().strip(),
            "referencia": self.campo_referencia.text().strip(),
            "descripcion": self.campo_descripcion.text().strip(),
        }
        try:
            if self.selector_programacion.es_multiple():
                cuotas = self.selector_programacion.obtener_cuotas()
                if not cuotas:
                    QMessageBox.warning(
                        self,
                        "FDC-SKEMA",
                        "Configura al menos una cuota con su fecha en el plan personalizado.",
                    )
                    return None
                ids_creados = self.servicio_finanzas.agregar_movimientos_programados(datos_mov, cuotas)
                nuevo_id = ids_creados[0] if ids_creados else None
            else:
                nuevo_id = self.servicio_finanzas.agregar_movimiento(**datos_mov)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return None
        self.id_movimiento_creado = nuevo_id
        self.accept()
        return nuevo_id


__all__ = ["DialogoMovimientoCuenta"]
