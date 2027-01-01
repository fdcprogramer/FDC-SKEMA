"""Registro con formularios diferenciados (Ingreso, Egreso, Transferencia), filtros y abonos."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.componentes.dialogo_completar_incompleto import (
    DialogoCompletarRegistroIncompleto,
)
from fdc_skema.interfaz.componentes.selector_recurrencia import (
    SelectorProgramacionMovimiento,
    SelectorRecurrenciaCategoria,
)
from fdc_skema.interfaz.vistas._ayudantes import (
    ETIQUETAS_ESTADO,
    ETIQUETAS_TIPO,
    MESES_LARGOS_ES,
    OPCIONES_ESTADO_PAGO,
    OPCIONES_FLUJO_CATEGORIA,
    OPCIONES_GRUPO_PRESUPUESTO,
    OPCIONES_TIPO_MOVIMIENTO,
    crear_divisor_vista,
    crear_tabla_sola_seleccion,
    dias_en_mes,
    fecha_actual_iso,
    fecha_corta,
    formatear_dinero,
    formatear_dinero_mapa,
    obtener_decimales_monto_ui,
)
from fdc_skema.nucleo.base_datos import (
    convertir_a_decimal,
    convertir_tasa_decimal,
    formatear_monto_contable,
)

CERO_MONEDA = Decimal("0.00")


def _cuantizar_centavos(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class VistaMovimientos(QWidget):
    """Formularios diferenciados para Ingreso/Cobro, Egreso/Salida y Transferencia."""

    cambio_registrado = Signal()

    def __init__(self, servicio_finanzas, servicio_agenda, gestor_ajustes=None) -> None:
        super().__init__()
        self.servicio_finanzas = servicio_finanzas
        self.servicio_agenda = servicio_agenda
        self.gestor_ajustes = gestor_ajustes
        self._ambito: str | None = None
        self._id_en_edicion: int | None = None
        self._moneda_por_cuenta: dict[int, str] = {}
        self._saldo_por_cuenta: dict[int, Decimal] = {}
        self._simbolo_por_moneda: dict[str, str] = {}
        self._categoria_pendiente_edicion: int | None = None
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(10, 10, 10, 10)
        diseno.setSpacing(8)

        self.divisor_vertical = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "movimientos_divisor_vertical_v2",
            [325, 340],
        )
        self.divisor_vertical.addWidget(self._construir_panel_formulario())
        self.divisor_vertical.addWidget(self._construir_panel_inferior())
        diseno.addWidget(self.divisor_vertical, 1)

        self._conectar_senales()
        self._actualizar_formato_por_tipo()

    def _construir_panel_formulario(self) -> QWidget:
        panel = QWidget()
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        lay.addLayout(self._construir_barra_modos())

        self.marco_identidad_formulario = QFrame()
        self.marco_identidad_formulario.setFrameShape(QFrame.Shape.StyledPanel)
        fila_id = QHBoxLayout(self.marco_identidad_formulario)
        fila_id.setContentsMargins(10, 5, 10, 5)
        self.etiqueta_titulo_estilo = QLabel("")
        self.etiqueta_titulo_estilo.setStyleSheet("font-size: 12px; font-weight: 700;")
        self.etiqueta_vista_previa_saldo = QLabel("")
        self.etiqueta_vista_previa_saldo.setStyleSheet("font-size: 12px; font-weight: 600;")
        self.etiqueta_vista_previa_saldo.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        fila_id.addWidget(self.etiqueta_titulo_estilo, 1)
        fila_id.addWidget(self.etiqueta_vista_previa_saldo, 1)
        lay.addWidget(self.marco_identidad_formulario)

        fila_tarjetas = QHBoxLayout()
        fila_tarjetas.setSpacing(8)
        fila_tarjetas.addWidget(self._construir_tarjeta_cuenta(), 1)
        fila_tarjetas.addWidget(self._construir_tarjeta_detalle(), 1)
        lay.addLayout(fila_tarjetas, 1)

        fila_botones = QHBoxLayout()
        self.boton_limpiar = QPushButton("Limpiar formulario")
        self.boton_guardar = QPushButton("+ Sumar ingreso a la cuenta")
        fila_botones.addStretch(1)
        fila_botones.addWidget(self.boton_limpiar)
        fila_botones.addWidget(self.boton_guardar)
        lay.addLayout(fila_botones)
        return panel

    def _construir_barra_modos(self) -> QHBoxLayout:
        barra = QHBoxLayout()
        barra.setSpacing(6)

        self.boton_modo_ingreso = QPushButton("+ Ingreso / Cobro (Entrada a cuenta)")
        self.boton_modo_ingreso.setCheckable(True)
        self.boton_modo_ingreso.setCursor(Qt.CursorShape.PointingHandCursor)

        self.boton_modo_gasto = QPushButton("− Egreso / Salida (Pago desde cuenta)")
        self.boton_modo_gasto.setCheckable(True)
        self.boton_modo_gasto.setCursor(Qt.CursorShape.PointingHandCursor)

        self.boton_modo_transferencia = QPushButton("⇄ Transferencia entre cuentas")
        self.boton_modo_transferencia.setCheckable(True)
        self.boton_modo_transferencia.setCursor(Qt.CursorShape.PointingHandCursor)

        self.selector_tipo = QComboBox()
        for valor, texto in OPCIONES_TIPO_MOVIMIENTO[1:]:
            self.selector_tipo.addItem(texto, valor)
        self.selector_tipo.setVisible(False)

        self.selector_ambito = QComboBox()
        self.selector_ambito.addItem("Personal", "personal")
        self.selector_ambito.addItem("Negocio", "negocio")

        barra.addWidget(self.boton_modo_ingreso, 1)
        barra.addWidget(self.boton_modo_gasto, 1)
        barra.addWidget(self.boton_modo_transferencia, 1)
        barra.addWidget(QLabel("Ámbito:"))
        barra.addWidget(self.selector_ambito)
        barra.addWidget(self.selector_tipo)
        return barra

    def _construir_tarjeta_cuenta(self) -> QGroupBox:
        self.caja_bloque_cuenta = QGroupBox("1. Cuenta Receptora y Monto Cobrado")
        self.form_cuenta = QFormLayout(self.caja_bloque_cuenta)
        self.form_cuenta.setSpacing(6)

        self.etiqueta_cuenta_principal = QLabel("Cuenta donde ingresa (+):")
        self.selector_cuenta_origen = QComboBox()
        self.etiqueta_destino = QLabel("Cuenta destino (entra +):")
        self.selector_cuenta_destino = QComboBox()
        self.etiqueta_fecha = QLabel("Fecha del cobro:")
        self.campo_fecha = QDateEdit(QDate.currentDate())
        self.campo_fecha.setCalendarPopup(True)
        self.campo_fecha.setDisplayFormat("yyyy-MM-dd")
        self.etiqueta_modalidad_agenda = QLabel("Modalidad de agenda:")
        self.selector_programacion = SelectorProgramacionMovimiento()
        self.etiqueta_estado_pago = QLabel("Estado del cobro:")
        self.selector_estado = QComboBox()
        for valor, texto in OPCIONES_ESTADO_PAGO:
            self.selector_estado.addItem(texto, valor)

        dec = obtener_decimales_monto_ui()
        self.etiqueta_monto_imp = QLabel("Monto recibido:")
        self.campo_monto = CampoMontoContable(decimales=dec)
        self.campo_impuesto = CampoMontoContable(decimales=dec)
        self.etiqueta_sep_imp = QLabel("Imp. %:")
        fila_monto_imp = QHBoxLayout()
        fila_monto_imp.setContentsMargins(0, 0, 0, 0)
        fila_monto_imp.setSpacing(4)
        fila_monto_imp.addWidget(self.campo_monto, 1)
        fila_monto_imp.addWidget(self.etiqueta_sep_imp)
        fila_monto_imp.addWidget(self.campo_impuesto, 1)
        self.contenedor_monto_imp = QWidget()
        self.contenedor_monto_imp.setLayout(fila_monto_imp)

        self.etiqueta_divisa = QLabel("Divisa / Tasa cambio:")
        self.selector_moneda = QComboBox()
        self.campo_tasa_cambio = QLineEdit("1.00")
        fila_moneda = QHBoxLayout()
        fila_moneda.setContentsMargins(0, 0, 0, 0)
        fila_moneda.setSpacing(4)
        fila_moneda.addWidget(self.selector_moneda, 1)
        fila_moneda.addWidget(self.campo_tasa_cambio, 1)
        self.contenedor_moneda = QWidget()
        self.contenedor_moneda.setLayout(fila_moneda)

        self.form_cuenta.addRow(self.etiqueta_cuenta_principal, self.selector_cuenta_origen)
        self.form_cuenta.addRow(self.etiqueta_destino, self.selector_cuenta_destino)
        self.form_cuenta.addRow(self.etiqueta_fecha, self.campo_fecha)
        self.form_cuenta.addRow(self.etiqueta_modalidad_agenda, self.selector_programacion)
        self.form_cuenta.addRow(self.etiqueta_estado_pago, self.selector_estado)
        self.form_cuenta.addRow(self.etiqueta_monto_imp, self.contenedor_monto_imp)
        self.form_cuenta.addRow(self.etiqueta_divisa, self.contenedor_moneda)
        return self.caja_bloque_cuenta

    def _construir_tarjeta_detalle(self) -> QGroupBox:
        self.caja_bloque_detalle = QGroupBox("2. Origen del Ingreso y Comprobante")
        self.form_detalle = QFormLayout(self.caja_bloque_detalle)
        self.form_detalle.setSpacing(6)

        dec = obtener_decimales_monto_ui()
        self.etiqueta_categoria = QLabel("Categoría de ingreso:")
        self.selector_categoria = QComboBox()
        self.boton_nueva_categoria = QPushButton("+")
        self.boton_nueva_categoria.setFixedWidth(30)
        self.boton_nueva_categoria.setToolTip("Crear nueva categoría libre con su moneda")
        fila_categoria = QHBoxLayout()
        fila_categoria.setContentsMargins(0, 0, 0, 0)
        fila_categoria.setSpacing(4)
        fila_categoria.addWidget(self.selector_categoria, 1)
        fila_categoria.addWidget(self.boton_nueva_categoria)
        self.contenedor_categoria = QWidget()
        self.contenedor_categoria.setLayout(fila_categoria)

        self.etiqueta_contacto = QLabel("Pagador / Cliente:")
        self.selector_contacto = QComboBox()

        self.etiqueta_articulo = QLabel("Artículo inventario:")
        self.selector_articulo = QComboBox()

        self.etiqueta_cant_desc = QLabel("Cantidad / Descuento %:")
        self.campo_cantidad = CampoMontoContable(decimales=dec)
        self.campo_cantidad.establecer_valor("1.00")
        self.campo_descuento = CampoMontoContable(decimales=dec)
        fila_cant_desc = QHBoxLayout()
        fila_cant_desc.setContentsMargins(0, 0, 0, 0)
        fila_cant_desc.setSpacing(4)
        fila_cant_desc.addWidget(self.campo_cantidad, 1)
        fila_cant_desc.addWidget(self.campo_descuento, 1)
        self.contenedor_cant_desc = QWidget()
        self.contenedor_cant_desc.setLayout(fila_cant_desc)

        self.etiqueta_medio_ref = QLabel("Medio de cobro / Referencia:")
        self.campo_medio_pago = QLineEdit()
        self.campo_referencia = QLineEdit()
        fila_medio = QHBoxLayout()
        fila_medio.setContentsMargins(0, 0, 0, 0)
        fila_medio.setSpacing(4)
        fila_medio.addWidget(self.campo_medio_pago, 1)
        fila_medio.addWidget(self.campo_referencia, 1)
        self.contenedor_medio_ref = QWidget()
        self.contenedor_medio_ref.setLayout(fila_medio)

        self.etiqueta_cuotas = QLabel("Plan de cuotas (actual / total):")
        self.campo_cuota_actual = QSpinBox()
        self.campo_cuota_actual.setRange(0, 999)
        self.campo_cuota_actual.setSpecialValueText("—")
        self.campo_cuotas_totales = QSpinBox()
        self.campo_cuotas_totales.setRange(0, 999)
        self.campo_cuotas_totales.setSpecialValueText("—")
        fila_cuotas = QHBoxLayout()
        fila_cuotas.setContentsMargins(0, 0, 0, 0)
        fila_cuotas.setSpacing(4)
        fila_cuotas.addWidget(self.campo_cuota_actual, 1)
        fila_cuotas.addWidget(self.campo_cuotas_totales, 1)
        self.contenedor_cuotas = QWidget()
        self.contenedor_cuotas.setLayout(fila_cuotas)

        self.etiqueta_descripcion = QLabel("Concepto del cobro:")
        self.campo_descripcion = QLineEdit()
        self.campo_etiqueta = QLineEdit()
        fila_desc_eti = QHBoxLayout()
        fila_desc_eti.setContentsMargins(0, 0, 0, 0)
        fila_desc_eti.setSpacing(4)
        fila_desc_eti.addWidget(self.campo_descripcion, 2)
        fila_desc_eti.addWidget(self.campo_etiqueta, 1)
        self.contenedor_desc_eti = QWidget()
        self.contenedor_desc_eti.setLayout(fila_desc_eti)
        self.campo_etiqueta.setPlaceholderText("Etiqueta")

        self.form_detalle.addRow(self.etiqueta_categoria, self.contenedor_categoria)
        self.form_detalle.addRow(self.etiqueta_contacto, self.selector_contacto)
        self.form_detalle.addRow(self.etiqueta_articulo, self.selector_articulo)
        self.form_detalle.addRow(self.etiqueta_cant_desc, self.contenedor_cant_desc)
        self.form_detalle.addRow(self.etiqueta_medio_ref, self.contenedor_medio_ref)
        self.form_detalle.addRow(self.etiqueta_cuotas, self.contenedor_cuotas)
        self.form_detalle.addRow(self.etiqueta_descripcion, self.contenedor_desc_eti)
        return self.caja_bloque_detalle

    def _construir_panel_inferior(self) -> QWidget:
        panel_inferior = QWidget()
        lay_inf = QVBoxLayout(panel_inferior)
        lay_inf.setContentsMargins(0, 0, 0, 0)
        lay_inf.setSpacing(6)

        self.marco_incompletos = QFrame()
        self.marco_incompletos.setStyleSheet(
            "border-left: 4px solid #F59E0B; background-color: rgba(245, 158, 11, 24);"
        )
        fila_inc = QHBoxLayout(self.marco_incompletos)
        fila_inc.setContentsMargins(8, 5, 8, 5)
        fila_inc.setSpacing(8)
        self.lbl_aviso_incompletos = QLabel("")
        self.lbl_aviso_incompletos.setStyleSheet("font-weight: 600;")
        self.cmb_incompletos = QComboBox()
        self.btn_completar_incompleto = QPushButton("Completar cuenta…")
        self.btn_completar_incompleto.clicked.connect(self._completar_incompleto_seleccionado)
        fila_inc.addWidget(self.lbl_aviso_incompletos)
        fila_inc.addWidget(self.cmb_incompletos, 1)
        fila_inc.addWidget(self.btn_completar_incompleto)
        self.marco_incompletos.setVisible(False)
        lay_inf.addWidget(self.marco_incompletos)

        grupo_filtros = QGroupBox("Filtros")
        fila_filtros = QHBoxLayout(grupo_filtros)
        self.filtro_mes = QComboBox()
        self.filtro_mes.addItem("Todos los meses", 0)
        for numero, nombre in enumerate(MESES_LARGOS_ES, start=1):
            self.filtro_mes.addItem(nombre.capitalize(), numero)
        self.filtro_anio = QSpinBox()
        self.filtro_anio.setRange(0, 2100)
        self.filtro_anio.setSpecialValueText("Todos")
        self.filtro_anio.setValue(date.today().year)
        self.filtro_tipo = QComboBox()
        for valor, texto in OPCIONES_TIPO_MOVIMIENTO:
            self.filtro_tipo.addItem(texto, valor)
        self.filtro_estado = QComboBox()
        self.filtro_estado.addItem("Todos", "")
        for valor, texto in OPCIONES_ESTADO_PAGO:
            self.filtro_estado.addItem(texto, valor)
        self.filtro_texto = QLineEdit()
        self.filtro_texto.setPlaceholderText("Buscar descripción, etiqueta, categoría o referencia…")
        for rotulo, campo in (
            ("Mes", self.filtro_mes),
            ("Año", self.filtro_anio),
            ("Tipo", self.filtro_tipo),
            ("Estado", self.filtro_estado),
        ):
            fila_filtros.addWidget(QLabel(rotulo))
            fila_filtros.addWidget(campo)
        fila_filtros.addWidget(self.filtro_texto, 1)
        self.boton_filtrar = QPushButton("Aplicar filtros")
        fila_filtros.addWidget(self.boton_filtrar)
        lay_inf.addWidget(grupo_filtros)

        self.tabla = crear_tabla_sola_seleccion(
            [
                "ID",
                "Fecha",
                "Tipo",
                "Cuenta",
                "Destino",
                "Categoría",
                "Monto",
                "Divisa",
                "Estado / Abonos",
                "Referencia",
                "Descripción",
            ]
        )
        self.tabla.setColumnHidden(0, True)
        lay_inf.addWidget(self.tabla, 1)

        fila_acciones = QHBoxLayout()
        self.boton_abonar = QPushButton("Abonar pendiente")
        self.boton_liquidar = QPushButton("Liquidar pendiente")
        self.boton_editar = QPushButton("Editar")
        self.boton_eliminar = QPushButton("Eliminar")
        fila_acciones.addStretch(1)
        for boton in (
            self.boton_abonar,
            self.boton_liquidar,
            self.boton_editar,
            self.boton_eliminar,
        ):
            fila_acciones.addWidget(boton)
        lay_inf.addLayout(fila_acciones)
        return panel_inferior

    def _conectar_senales(self) -> None:
        self.boton_modo_ingreso.clicked.connect(lambda: self._seleccionar_tipo("ingreso"))
        self.boton_modo_gasto.clicked.connect(lambda: self._seleccionar_tipo("gasto"))
        self.boton_modo_transferencia.clicked.connect(
            lambda: self._seleccionar_tipo("transferencia")
        )
        self.selector_tipo.currentIndexChanged.connect(self._actualizar_formato_por_tipo)
        self.selector_ambito.currentIndexChanged.connect(self._al_cambiar_ambito_formulario)
        self.selector_estado.currentIndexChanged.connect(self._actualizar_boton_guardar)
        self.selector_estado.currentIndexChanged.connect(self._actualizar_vista_previa_saldo)
        self.selector_cuenta_origen.currentIndexChanged.connect(self._sincronizar_moneda_cuenta)
        self.selector_cuenta_origen.currentIndexChanged.connect(self._actualizar_vista_previa_saldo)
        self.selector_cuenta_destino.currentIndexChanged.connect(self._actualizar_vista_previa_saldo)
        self.selector_moneda.currentIndexChanged.connect(self._actualizar_vista_previa_saldo)
        self.campo_tasa_cambio.textChanged.connect(self._actualizar_vista_previa_saldo)
        self.campo_monto.valor_cambiado.connect(lambda _v: self._actualizar_vista_previa_saldo())
        self.selector_programacion.establecer_proveedores(
            lambda: self.campo_monto.valor_decimal(),
            lambda: date(
                self.campo_fecha.date().year(),
                self.campo_fecha.date().month(),
                self.campo_fecha.date().day(),
            ),
        )
        self.selector_programacion.programacion_cambiada.connect(self._actualizar_vista_previa_saldo)
        self.selector_programacion.programacion_cambiada.connect(self._actualizar_boton_guardar)
        self.boton_nueva_categoria.clicked.connect(self._crear_categoria_al_vuelo)
        self.boton_guardar.clicked.connect(self._guardar)
        self.boton_limpiar.clicked.connect(self._limpiar_formulario)
        self.boton_filtrar.clicked.connect(lambda: self.refrescar_datos(self._ambito))
        self.filtro_texto.returnPressed.connect(lambda: self.refrescar_datos(self._ambito))
        self.boton_abonar.clicked.connect(self._abonar_seleccionado)
        self.boton_liquidar.clicked.connect(self._liquidar_seleccionado)
        self.boton_editar.clicked.connect(self._editar_seleccionado)
        self.boton_eliminar.clicked.connect(self._eliminar_seleccionado)

    def _seleccionar_tipo(self, tipo: str) -> None:
        idx = self.selector_tipo.findData(tipo)
        if idx >= 0 and self.selector_tipo.currentIndex() != idx:
            self.selector_tipo.setCurrentIndex(idx)
        else:
            self._actualizar_formato_por_tipo()

    def _al_cambiar_ambito_formulario(self) -> None:
        if self._id_en_edicion is None:
            self._recargar_selectores()
        self._actualizar_formato_por_tipo()

    def _ajustar_visibilidad_fila_detalle(self, pareja: tuple[QWidget, QWidget], visible: bool) -> None:
        etiqueta, campo = pareja
        etiqueta.setVisible(visible)
        campo.setVisible(visible)

    def _establecer_opciones_estado(self, texto_pagado: str, texto_pendiente: str) -> None:
        prev = str(self.selector_estado.currentData() or "pagado")
        self.selector_estado.blockSignals(True)
        self.selector_estado.clear()
        self.selector_estado.addItem(texto_pagado, "pagado")
        self.selector_estado.addItem(texto_pendiente, "pendiente")
        idx = self.selector_estado.findData(prev)
        self.selector_estado.setCurrentIndex(max(0, idx))
        self.selector_estado.blockSignals(False)

    def _aplicar_estilo_botones_modo(self, tipo: str) -> None:
        inactivo = "padding: 6px 10px;"
        estilos = {
            "ingreso": "border: 2px solid #10B981; background-color: rgba(16, 185, 129, 38); font-weight: 700; padding: 6px 10px;",
            "gasto": "border: 2px solid #EF4444; background-color: rgba(239, 68, 68, 38); font-weight: 700; padding: 6px 10px;",
            "transferencia": "border: 2px solid #0284C7; background-color: rgba(2, 132, 199, 38); font-weight: 700; padding: 6px 10px;",
        }
        self.boton_modo_ingreso.setChecked(tipo == "ingreso")
        self.boton_modo_gasto.setChecked(tipo == "gasto")
        self.boton_modo_transferencia.setChecked(tipo == "transferencia")
        self.boton_modo_ingreso.setStyleSheet(estilos["ingreso"] if tipo == "ingreso" else inactivo)
        self.boton_modo_gasto.setStyleSheet(estilos["gasto"] if tipo == "gasto" else inactivo)
        self.boton_modo_transferencia.setStyleSheet(
            estilos["transferencia"] if tipo == "transferencia" else inactivo
        )

    def _aplicar_estilo_ingreso(self, es_negocio: bool) -> None:
        self.marco_identidad_formulario.setStyleSheet(
            "border-left: 4px solid #10B981; background-color: rgba(16, 185, 129, 22);"
        )
        self.caja_bloque_cuenta.setStyleSheet("QGroupBox { border-top: 2px solid #10B981; }")
        self.caja_bloque_detalle.setStyleSheet("QGroupBox { border-top: 2px solid #10B981; }")
        self.etiqueta_titulo_estilo.setText(
            "ENTRADA DE FONDOS (+) · Formulario de Ingreso / Cobro"
        )
        self.caja_bloque_cuenta.setTitle("1. Cuenta Receptora y Monto Cobrado")
        self.caja_bloque_detalle.setTitle("2. Origen del Ingreso y Comprobante")
        self.etiqueta_cuenta_principal.setText("Cuenta donde ingresa (+):")
        self.etiqueta_fecha.setText("Fecha del cobro:")
        self.etiqueta_estado_pago.setText("Estado del cobro:")
        self.etiqueta_monto_imp.setText("Monto recibido / % Imp.:" if es_negocio else "Monto recibido:")
        self.etiqueta_divisa.setText("Divisa / Tasa cambio:")
        self.etiqueta_categoria.setText("Categoría de ingreso:")
        self.etiqueta_contacto.setText("Pagador / Cliente:")
        self.etiqueta_articulo.setText("Artículo vendido:")
        self.etiqueta_medio_ref.setText("Medio de cobro / Referencia:")
        self.etiqueta_descripcion.setText("Concepto del cobro:")
        self.campo_medio_pago.setPlaceholderText(
            "Ej. Transferencia recibida, Pago Móvil, Efectivo, Zelle"
        )
        self.campo_referencia.setPlaceholderText("N.º recibo / comprobante")
        self.campo_descripcion.setPlaceholderText("Ej. Cobro de servicio, venta, honorarios…")
        self._establecer_opciones_estado("Cobrado (sumar al saldo ahora)", "Por cobrar (pendiente)")
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_destino, self.selector_cuenta_destino), False)
        self._ajustar_visibilidad_fila_detalle(
            (self.etiqueta_modalidad_agenda, self.selector_programacion),
            self._id_en_edicion is None,
        )
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_sep_imp, self.campo_impuesto), es_negocio)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_categoria, self.contenedor_categoria), True)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_contacto, self.selector_contacto), True)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_articulo, self.selector_articulo), es_negocio)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_cant_desc, self.contenedor_cant_desc), es_negocio)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_cuotas, self.contenedor_cuotas), False)

    def _aplicar_estilo_egreso(self, es_negocio: bool) -> None:
        self.marco_identidad_formulario.setStyleSheet(
            "border-left: 4px solid #EF4444; background-color: rgba(239, 68, 68, 22);"
        )
        self.caja_bloque_cuenta.setStyleSheet("QGroupBox { border-top: 2px solid #EF4444; }")
        self.caja_bloque_detalle.setStyleSheet("QGroupBox { border-top: 2px solid #EF4444; }")
        self.etiqueta_titulo_estilo.setText(
            "SALIDA DE FONDOS (−) · Formulario de Egreso / Pago"
        )
        self.caja_bloque_cuenta.setTitle("1. Cuenta Pagadora e Importe de Salida")
        self.caja_bloque_detalle.setTitle("2. Destino del Gasto, Proveedor y Cuotas")
        self.etiqueta_cuenta_principal.setText("Cuenta de donde sale (−):")
        self.etiqueta_fecha.setText("Fecha del pago / gasto:")
        self.etiqueta_estado_pago.setText("Estado de pago:")
        self.etiqueta_monto_imp.setText("Monto de salida / % Imp.:")
        self.etiqueta_divisa.setText("Divisa / Tasa cambio:")
        self.etiqueta_categoria.setText("Categoría de egreso:")
        self.etiqueta_contacto.setText("Proveedor / Beneficiario:")
        self.etiqueta_articulo.setText("Artículo / Insumo:")
        self.etiqueta_medio_ref.setText("Medio de pago / N.º factura:")
        self.etiqueta_descripcion.setText("Descripción del gasto:")
        self.campo_medio_pago.setPlaceholderText(
            "Ej. Tarjeta, transferencia enviada, efectivo, débito"
        )
        self.campo_referencia.setPlaceholderText("N.º factura / recibo")
        self.campo_descripcion.setPlaceholderText("Ej. Compra, servicio, pago a proveedor…")
        self._establecer_opciones_estado("Pagado (restar del saldo ahora)", "Por pagar (pendiente)")
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_destino, self.selector_cuenta_destino), False)
        self._ajustar_visibilidad_fila_detalle(
            (self.etiqueta_modalidad_agenda, self.selector_programacion),
            self._id_en_edicion is None,
        )
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_sep_imp, self.campo_impuesto), True)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_categoria, self.contenedor_categoria), True)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_contacto, self.selector_contacto), True)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_articulo, self.selector_articulo), es_negocio)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_cant_desc, self.contenedor_cant_desc), es_negocio)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_cuotas, self.contenedor_cuotas), True)

    def _aplicar_estilo_transferencia(self) -> None:
        self.marco_identidad_formulario.setStyleSheet(
            "border-left: 4px solid #0284C7; background-color: rgba(2, 132, 199, 22);"
        )
        self.caja_bloque_cuenta.setStyleSheet("QGroupBox { border-top: 2px solid #0284C7; }")
        self.caja_bloque_detalle.setStyleSheet("QGroupBox { border-top: 2px solid #0284C7; }")
        self.etiqueta_titulo_estilo.setText(
            "TRASPASO INTERNO (⇄) · Entre Cuentas Propias"
        )
        self.caja_bloque_cuenta.setTitle("1. Cuentas del Traspaso (Origen → Destino)")
        self.caja_bloque_detalle.setTitle("2. Monto, Conversión y Referencia")
        self.etiqueta_cuenta_principal.setText("Cuenta de origen (sale −):")
        self.etiqueta_destino.setText("Cuenta destino (entra +):")
        self.etiqueta_fecha.setText("Fecha del traspaso:")
        self.etiqueta_estado_pago.setText("Estado del traspaso:")
        self.etiqueta_monto_imp.setText("Monto a transferir:")
        self.etiqueta_divisa.setText("Divisa / Tasa hacia destino:")
        self.etiqueta_medio_ref.setText("Medio / Referencia:")
        self.etiqueta_descripcion.setText("Motivo del traspaso:")
        self.campo_medio_pago.setPlaceholderText("Ej. Transferencia bancaria, cambio P2P")
        self.campo_referencia.setPlaceholderText("N.º operación")
        self.campo_descripcion.setPlaceholderText("Ej. Fondeo de caja, cambio de divisa…")
        self._establecer_opciones_estado("Ejecutada (mover saldo ahora)", "Programada (pendiente)")
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_destino, self.selector_cuenta_destino), True)
        self._ajustar_visibilidad_fila_detalle(
            (self.etiqueta_modalidad_agenda, self.selector_programacion),
            False,
        )
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_sep_imp, self.campo_impuesto), False)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_categoria, self.contenedor_categoria), False)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_contacto, self.selector_contacto), False)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_articulo, self.selector_articulo), False)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_cant_desc, self.contenedor_cant_desc), False)
        self._ajustar_visibilidad_fila_detalle((self.etiqueta_cuotas, self.contenedor_cuotas), False)

    def _actualizar_formato_por_tipo(self) -> None:
        tipo = str(self.selector_tipo.currentData() or "ingreso")
        es_negocio = str(self.selector_ambito.currentData() or self._ambito or "personal") == "negocio"
        self._aplicar_estilo_botones_modo(tipo)
        if tipo == "ingreso":
            self._aplicar_estilo_ingreso(es_negocio)
        elif tipo == "transferencia":
            self._aplicar_estilo_transferencia()
        else:
            self._aplicar_estilo_egreso(es_negocio)
        self._recargar_categorias_segun_tipo()
        self._actualizar_boton_guardar()
        self._actualizar_vista_previa_saldo()

    def _actualizar_boton_guardar(self) -> None:
        tipo = str(self.selector_tipo.currentData() or "ingreso")
        es_pagado = str(self.selector_estado.currentData() or "pagado") == "pagado"
        if tipo == "ingreso":
            estilo = "border: 1px solid #10B981; background-color: rgba(16, 185, 129, 42); font-weight: 700; padding: 6px 14px;"
            texto = "+ Sumar ingreso a la cuenta" if es_pagado else "Registrar cuenta por cobrar"
        elif tipo == "transferencia":
            estilo = "border: 1px solid #0284C7; background-color: rgba(2, 132, 199, 42); font-weight: 700; padding: 6px 14px;"
            texto = "⇄ Ejecutar transferencia"
        else:
            estilo = "border: 1px solid #EF4444; background-color: rgba(239, 68, 68, 42); font-weight: 700; padding: 6px 14px;"
            texto = "− Registrar salida de cuenta" if es_pagado else "Registrar cuenta por pagar"
        self.boton_guardar.setStyleSheet(estilo)
        if self._id_en_edicion is not None:
            self.boton_guardar.setText("Guardar cambios")
        elif tipo != "transferencia" and self.selector_programacion.es_multiple():
            self.boton_guardar.setText("Agendar cuotas / pagos")
        else:
            self.boton_guardar.setText(texto)

    def _tasa_segura(self) -> Decimal:
        try:
            tasa = convertir_tasa_decimal(self.campo_tasa_cambio.text().strip() or "1.00")
        except ValueError:
            tasa = Decimal("1.000000")
        return tasa if tasa > Decimal("0") else Decimal("1.000000")

    def _monto_en_moneda_cuenta(self, moneda_cuenta: str) -> Decimal:
        monto = self.campo_monto.valor_decimal()
        moneda_mov = str(self.selector_moneda.currentData() or moneda_cuenta).strip().upper()
        if moneda_mov == moneda_cuenta:
            return _cuantizar_centavos(monto)
        return _cuantizar_centavos(monto * self._tasa_segura())

    def _actualizar_vista_previa_saldo(self) -> None:
        id_orig = self.selector_cuenta_origen.currentData()
        if id_orig is None:
            self.etiqueta_vista_previa_saldo.setText("Sin cuenta activa seleccionada")
            return
        cid = int(id_orig)
        saldo_act = self._saldo_por_cuenta.get(cid, CERO_MONEDA)
        mon_cta = self._moneda_por_cuenta.get(cid, "")
        sim_cta = self._simbolo_por_moneda.get(mon_cta, mon_cta)
        actual_txt = formatear_dinero(saldo_act, sim_cta)
        tipo = str(self.selector_tipo.currentData() or "ingreso")
        es_pagado = str(self.selector_estado.currentData() or "pagado") == "pagado"
        if tipo == "transferencia":
            self._actualizar_vista_previa_transferencia(cid, saldo_act, mon_cta, sim_cta, es_pagado)
            return
        if tipo != "transferencia" and self._id_en_edicion is None and self.selector_programacion.es_multiple():
            cuotas = self.selector_programacion.obtener_cuotas()
            if cuotas:
                self.etiqueta_vista_previa_saldo.setText(
                    f"Saldo actual: {actual_txt} · Se agendarán {len(cuotas)} pago(s) "
                    f"({cuotas[0]['fecha']} → {cuotas[-1]['fecha']})"
                )
                return
        if not es_pagado:
            cola = "Cuentas por Cobrar" if tipo == "ingreso" else "Cuentas por Pagar"
            self.etiqueta_vista_previa_saldo.setText(
                f"Saldo actual: {actual_txt} (quedará en {cola})"
            )
            return
        delta = self._monto_en_moneda_cuenta(mon_cta)
        nuevo = _cuantizar_centavos(saldo_act + delta if tipo == "ingreso" else saldo_act - delta)
        nuevo_txt = formatear_dinero(nuevo, sim_cta)
        signo = "+" if tipo == "ingreso" else "−"
        self.etiqueta_vista_previa_saldo.setText(
            f"Saldo actual: {actual_txt} → Nuevo saldo ({signo}): {nuevo_txt}"
        )

    def _actualizar_vista_previa_transferencia(
        self,
        id_orig: int,
        saldo_orig: Decimal,
        mon_orig: str,
        sim_orig: str,
        es_pagado: bool,
    ) -> None:
        id_dst = self.selector_cuenta_destino.currentData()
        if id_dst is None:
            self.etiqueta_vista_previa_saldo.setText("Selecciona la cuenta destino")
            return
        if not es_pagado:
            self.etiqueta_vista_previa_saldo.setText(
                f"Origen actual: {formatear_dinero(saldo_orig, sim_orig)} (traspaso programado)"
            )
            return
        cid_dst = int(id_dst)
        mon_dst = self._moneda_por_cuenta.get(cid_dst, mon_orig)
        sim_dst = self._simbolo_por_moneda.get(mon_dst, mon_dst)
        saldo_dst = self._saldo_por_cuenta.get(cid_dst, CERO_MONEDA)
        monto_orig = _cuantizar_centavos(self.campo_monto.valor_decimal())
        monto_dst = (
            monto_orig
            if mon_orig == mon_dst
            else _cuantizar_centavos(monto_orig * self._tasa_segura())
        )
        orig_nvo = formatear_dinero(_cuantizar_centavos(saldo_orig - monto_orig), sim_orig)
        dst_nvo = formatear_dinero(_cuantizar_centavos(saldo_dst + monto_dst), sim_dst)
        self.etiqueta_vista_previa_saldo.setText(
            f"Origen (−): {formatear_dinero(saldo_orig, sim_orig)} → {orig_nvo}  |  "
            f"Destino (+): {formatear_dinero(saldo_dst, sim_dst)} → {dst_nvo}"
        )

    def _sincronizar_moneda_cuenta(self) -> None:
        if self._id_en_edicion is not None:
            return
        id_cuenta = self.selector_cuenta_origen.currentData()
        if id_cuenta is None:
            return
        moneda = self._moneda_por_cuenta.get(int(id_cuenta))
        if not moneda:
            return
        indice = self.selector_moneda.findData(moneda)
        if indice >= 0:
            self.selector_moneda.setCurrentIndex(indice)

    def _recargar_categorias_segun_tipo(self) -> None:
        tipo = str(self.selector_tipo.currentData() or "ingreso")
        ambito_sel = str(self.selector_ambito.currentData() or self._ambito or "") or None
        id_previo = (
            self._categoria_pendiente_edicion
            if self._categoria_pendiente_edicion is not None
            else self.selector_categoria.currentData()
        )
        self.selector_categoria.blockSignals(True)
        self.selector_categoria.clear()
        self.selector_categoria.addItem("Sin categoría", None)
        flujos_ok = ("ingreso",) if tipo == "ingreso" else ("gasto", "ahorro")
        for categoria in self.servicio_finanzas.listar_categorias(ambito=ambito_sel):
            cid = int(categoria["id"])
            flujo_cat = str(categoria["flujo"]).strip().lower()
            if flujo_cat in flujos_ok or (self._id_en_edicion is not None and cid == id_previo):
                self.selector_categoria.addItem(str(categoria["nombre"]), cid)
        if id_previo is not None:
            idx = self.selector_categoria.findData(id_previo)
            if idx >= 0:
                self.selector_categoria.setCurrentIndex(idx)
        self.selector_categoria.blockSignals(False)

    def _cargar_combo_cuentas(
        self,
        selector: QComboBox,
        cuentas: list[dict[str, object]],
    ) -> None:
        seleccion = selector.currentData()
        selector.blockSignals(True)
        selector.clear()
        for cuenta in cuentas:
            selector.addItem(
                f"{cuenta['nombre']} ({cuenta['codigo_moneda']})",
                int(cuenta["id"]),
            )
        if seleccion is not None:
            indice = selector.findData(seleccion)
            if indice >= 0:
                selector.setCurrentIndex(indice)
        selector.blockSignals(False)

    def _recargar_cuentas_formulario(self) -> None:
        todas_activas = [
            c for c in self.servicio_finanzas.obtener_saldos_cuentas(None) if c["activa"]
        ]
        ambito_sel = str(self.selector_ambito.currentData() or self._ambito or "")
        cuentas_origen = (
            [c for c in todas_activas if str(c["ambito"]) == ambito_sel]
            if ambito_sel in ("personal", "negocio")
            else todas_activas
        )
        if not cuentas_origen:
            cuentas_origen = todas_activas
        self._moneda_por_cuenta = {
            int(c["id"]): str(c["codigo_moneda"]).strip().upper() for c in todas_activas
        }
        self._saldo_por_cuenta = {
            int(c["id"]): Decimal(str(c["saldo_actual"])) for c in todas_activas
        }
        self._cargar_combo_cuentas(self.selector_cuenta_origen, cuentas_origen)
        self._cargar_combo_cuentas(self.selector_cuenta_destino, todas_activas)

    def _recargar_contactos_y_articulos(self) -> None:
        self.selector_contacto.clear()
        self.selector_contacto.addItem("Sin contacto", None)
        for contacto in self.servicio_finanzas.listar_contactos():
            self.selector_contacto.addItem(str(contacto["nombre"]), int(contacto["id"]))

        self.selector_articulo.clear()
        self.selector_articulo.addItem("Sin artículo", None)
        for articulo in self.servicio_finanzas.listar_inventario():
            self.selector_articulo.addItem(str(articulo["nombre"]), int(articulo["id"]))

    def _recargar_monedas_formulario(self) -> None:
        moneda_previa = self.selector_moneda.currentData()
        self._simbolo_por_moneda.clear()
        self.selector_moneda.blockSignals(True)
        self.selector_moneda.clear()
        for moneda in self.servicio_finanzas.listar_monedas():
            cod = str(moneda["codigo"]).strip().upper()
            sim = str(moneda["simbolo"] or cod)
            self._simbolo_por_moneda[cod] = sim
            self.selector_moneda.addItem(f"{cod} ({sim})", cod)
        if moneda_previa is not None:
            idx = self.selector_moneda.findData(moneda_previa)
            if idx >= 0:
                self.selector_moneda.setCurrentIndex(idx)
        self.selector_moneda.blockSignals(False)

    def _recargar_selectores(self) -> None:
        self._recargar_cuentas_formulario()
        self._recargar_contactos_y_articulos()
        self._recargar_monedas_formulario()
        self._recargar_categorias_segun_tipo()

    @staticmethod
    def _valor_campo_condicional(omitir: bool, valor: object, respaldo: object) -> object:
        return respaldo if omitir else valor

    def _valor_cuota_visible(self, control: object) -> int | None:
        if self.contenedor_cuotas.isHidden():
            return None
        return control.value() or None

    def _datos_formulario(self) -> dict[str, object]:
        tipo = str(self.selector_tipo.currentData() or "ingreso")
        es_transf = tipo == "transferencia"
        moneda_sel = self.selector_moneda.currentData()
        return {
            "fecha": self.campo_fecha.date().toString("yyyy-MM-dd"),
            "tipo": tipo,
            "ambito": str(self.selector_ambito.currentData()),
            "estado_pago": str(self.selector_estado.currentData()),
            "id_cuenta_origen": self.selector_cuenta_origen.currentData(),
            "id_cuenta_destino": self._valor_campo_condicional(
                not es_transf, self.selector_cuenta_destino.currentData(), None
            ),
            "id_categoria": self._valor_campo_condicional(
                es_transf, self.selector_categoria.currentData(), None
            ),
            "id_contacto": self._valor_campo_condicional(
                es_transf, self.selector_contacto.currentData(), None
            ),
            "id_articulo_inventario": self._valor_campo_condicional(
                es_transf or self.selector_articulo.isHidden(),
                self.selector_articulo.currentData(),
                None,
            ),
            "cantidad": self.campo_cantidad.texto_canonico(),
            "monto": self.campo_monto.texto_canonico(),
            "porcentaje_impuesto": self._valor_campo_condicional(
                es_transf or self.campo_impuesto.isHidden(),
                self.campo_impuesto.texto_canonico(),
                "0.00",
            ),
            "porcentaje_descuento": self._valor_campo_condicional(
                es_transf or self.contenedor_cant_desc.isHidden(),
                self.campo_descuento.texto_canonico(),
                "0.00",
            ),
            "medio_pago": self.campo_medio_pago.text().strip(),
            "referencia": self.campo_referencia.text().strip(),
            "codigo_moneda": str(moneda_sel) if moneda_sel else None,
            "tasa_cambio": self.campo_tasa_cambio.text().strip() or "1.00",
            "cuota_actual": self._valor_cuota_visible(self.campo_cuota_actual),
            "cuotas_totales": self._valor_cuota_visible(self.campo_cuotas_totales),
            "descripcion": self.campo_descripcion.text().strip(),
            "etiqueta": self.campo_etiqueta.text().strip(),
        }

    def _guardar(self) -> None:
        datos = self._datos_formulario()
        if datos["id_cuenta_origen"] is None:
            QMessageBox.warning(self, "FDC-SKEMA", "Primero crea al menos una cuenta activa.")
            return
        try:
            if self._id_en_edicion is None:
                if datos["tipo"] != "transferencia" and self.selector_programacion.es_multiple():
                    cuotas = self.selector_programacion.obtener_cuotas()
                    if not cuotas:
                        QMessageBox.warning(
                            self,
                            "FDC-SKEMA",
                            "Configura al menos una cuota con su fecha en el plan personalizado.",
                        )
                        return
                    self.servicio_finanzas.agregar_movimientos_programados(datos, cuotas)
                else:
                    self.servicio_finanzas.agregar_movimiento(**datos)
            else:
                self.servicio_finanzas.editar_movimiento(self._id_en_edicion, datos)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self._limpiar_formulario()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    @staticmethod
    def _extraer_grupo_categoria(cmb_grupo: QComboBox) -> str:
        grupo_txt = cmb_grupo.currentText().strip()
        idx_grp = cmb_grupo.findText(grupo_txt)
        if idx_grp >= 0 and cmb_grupo.itemData(idx_grp):
            return str(cmb_grupo.itemData(idx_grp)).lower()
        return grupo_txt.lower() or "necesidad"

    def _construir_dialogo_nueva_categoria(
        self,
    ) -> tuple[QDialog, QLineEdit, QComboBox, QComboBox, QComboBox, CampoMontoContable, SelectorRecurrenciaCategoria]:
        dialogo = QDialog(self.window())
        dialogo.setWindowTitle("Nueva categoría libre · FDC-SKEMA")
        lay = QVBoxLayout(dialogo)
        form = QFormLayout()
        ed_nombre = QLineEdit()
        ed_nombre.setPlaceholderText("Nombre libre de la categoría")
        cmb_flujo = QComboBox()
        for valor, texto in OPCIONES_FLUJO_CATEGORIA:
            cmb_flujo.addItem(texto, valor)
        cmb_flujo.setCurrentIndex(max(0, cmb_flujo.findData(str(self.selector_tipo.currentData() or "gasto"))))
        cmb_grupo = QComboBox()
        cmb_grupo.setEditable(True)
        for valor, texto in OPCIONES_GRUPO_PRESUPUESTO:
            cmb_grupo.addItem(texto, valor)
        cmb_moneda = QComboBox()
        for moneda in self.servicio_finanzas.listar_monedas():
            cod = str(moneda["codigo"])
            cmb_moneda.addItem(f"{cod} ({moneda['simbolo']})", cod)
        cmb_moneda.setCurrentIndex(max(0, cmb_moneda.findData(self.selector_moneda.currentData())))
        ed_presup = CampoMontoContable(decimales=obtener_decimales_monto_ui())
        sel_rec = SelectorRecurrenciaCategoria()
        sel_rec.establecer_proveedor_monto_referencia(lambda: ed_presup.valor_decimal())
        form.addRow("Nombre:", ed_nombre)
        form.addRow("Flujo:", cmb_flujo)
        form.addRow("Clasificación libre:", cmb_grupo)
        form.addRow("Moneda:", cmb_moneda)
        form.addRow("Presupuesto:", ed_presup)
        form.addRow("Agendamiento:", sel_rec)
        lay.addLayout(form)
        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        botones.accepted.connect(dialogo.accept)
        botones.rejected.connect(dialogo.reject)
        lay.addWidget(botones)
        return dialogo, ed_nombre, cmb_flujo, cmb_grupo, cmb_moneda, ed_presup, sel_rec

    def _crear_categoria_al_vuelo(self) -> None:
        dialogo, ed_nombre, cmb_flujo, cmb_grupo, cmb_moneda, ed_presup, sel_rec = (
            self._construir_dialogo_nueva_categoria()
        )
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            frec, dia, mes, fechas_pers = sel_rec.obtener_programacion()
            nuevo_id = self.servicio_finanzas.agregar_categoria(
                nombre=ed_nombre.text(),
                flujo=str(cmb_flujo.currentData()),
                ambito=str(self.selector_ambito.currentData() or self._ambito or "personal"),
                grupo_presupuesto=self._extraer_grupo_categoria(cmb_grupo),
                presupuesto_mensual=ed_presup.texto_canonico(),
                dia_vencimiento=dia,
                codigo_moneda=str(cmb_moneda.currentData() or "") or None,
                frecuencia_recurrencia=frec,
                mes_recurrencia=mes,
                fechas_personalizadas=fechas_pers,
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self._recargar_categorias_segun_tipo()
        idx_nuevo = self.selector_categoria.findData(nuevo_id)
        if idx_nuevo >= 0:
            self.selector_categoria.setCurrentIndex(idx_nuevo)
        self.cambio_registrado.emit()

    def _limpiar_formulario(self) -> None:
        self._id_en_edicion = None
        self._categoria_pendiente_edicion = None
        self.campo_fecha.setDate(QDate.currentDate())
        self.selector_programacion.limpiar()
        self.campo_monto.limpiar_monto()
        self.campo_cantidad.establecer_valor("1.00")
        self.campo_impuesto.limpiar_monto()
        self.campo_descuento.limpiar_monto()
        self.campo_tasa_cambio.setText("1.00")
        self.campo_medio_pago.clear()
        self.campo_referencia.clear()
        self.campo_cuota_actual.setValue(0)
        self.campo_cuotas_totales.setValue(0)
        self.campo_descripcion.clear()
        self.campo_etiqueta.clear()
        self._actualizar_boton_guardar()
        self._actualizar_vista_previa_saldo()

    def _id_seleccionado(self) -> int | None:
        fila = self.tabla.currentRow()
        if fila < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona un movimiento de la tabla.")
            return None
        return int(self.tabla.item(fila, 0).text())

    def _abonar_seleccionado(self) -> None:
        id_movimiento = self._id_seleccionado()
        if id_movimiento is None:
            return
        texto, aceptado = QInputDialog.getText(
            self, "Registrar abono parcial", "Monto del abono:"
        )
        if not aceptado or not texto.strip():
            return
        try:
            resultado = self.servicio_finanzas.registrar_abono_pendiente(
                id_movimiento, texto.strip(), fecha_actual_iso()
            )
            estado = (
                "liquidado totalmente"
                if resultado["liquidado"]
                else f"saldo restante {resultado['saldo_restante']}"
            )
            QMessageBox.information(self, "FDC-SKEMA", f"Abono registrado: {estado}.")
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _liquidar_seleccionado(self) -> None:
        id_movimiento = self._id_seleccionado()
        if id_movimiento is None:
            return
        try:
            self.servicio_finanzas.liquidar_movimiento_pendiente(id_movimiento, fecha_actual_iso())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _editar_seleccionado(self) -> None:
        id_movimiento = self._id_seleccionado()
        if id_movimiento is None:
            return
        filas = self.servicio_finanzas.listar_movimientos(
            {"ambito": self._ambito} if self._ambito else None
        )
        registro = next((f for f in filas if int(f["id"]) == id_movimiento), None)
        if registro is None:
            return
        self._id_en_edicion = id_movimiento
        self._categoria_pendiente_edicion = (
            int(registro["id_categoria"]) if registro["id_categoria"] else None
        )
        self.campo_fecha.setDate(QDate.fromString(str(registro["fecha"]), "yyyy-MM-dd"))
        self.selector_ambito.setCurrentIndex(
            max(0, self.selector_ambito.findData(registro["ambito"]))
        )
        self.selector_tipo.setCurrentIndex(max(0, self.selector_tipo.findData(registro["tipo"])))
        self._actualizar_formato_por_tipo()
        self.selector_estado.setCurrentIndex(
            max(0, self.selector_estado.findData(registro["estado_pago"]))
        )
        self.selector_cuenta_origen.setCurrentIndex(
            max(0, self.selector_cuenta_origen.findData(registro["id_cuenta_origen"]))
        )
        if registro["id_cuenta_destino"]:
            self.selector_cuenta_destino.setCurrentIndex(
                max(0, self.selector_cuenta_destino.findData(registro["id_cuenta_destino"]))
            )
        self._recargar_categorias_segun_tipo()
        self.selector_contacto.setCurrentIndex(
            max(0, self.selector_contacto.findData(registro["id_contacto"]))
        )
        self.selector_articulo.setCurrentIndex(
            max(0, self.selector_articulo.findData(registro["id_articulo_inventario"]))
        )
        self.selector_moneda.setCurrentIndex(
            max(0, self.selector_moneda.findData(registro["codigo_moneda"]))
        )
        self.campo_monto.setText(str(registro["monto"]))
        self.campo_cantidad.setText(str(registro["cantidad"]))
        self.campo_impuesto.setText(str(registro["porcentaje_impuesto"]))
        self.campo_descuento.setText(str(registro["porcentaje_descuento"] or "0.00"))
        self.campo_medio_pago.setText(str(registro["medio_pago"] or ""))
        self.campo_referencia.setText(str(registro["referencia"] or ""))
        self.campo_tasa_cambio.setText(str(registro["tasa_cambio"]))
        self.campo_cuota_actual.setValue(int(registro["cuota_actual"] or 0))
        self.campo_cuotas_totales.setValue(int(registro["cuotas_totales"] or 0))
        self.campo_descripcion.setText(str(registro["descripcion"] or ""))
        self.campo_etiqueta.setText(str(registro["etiqueta"] or ""))
        self._categoria_pendiente_edicion = None
        self._actualizar_boton_guardar()
        self._actualizar_vista_previa_saldo()

    def _eliminar_seleccionado(self) -> None:
        id_movimiento = self._id_seleccionado()
        if id_movimiento is None:
            return
        respuesta = QMessageBox.question(
            self,
            "FDC-SKEMA",
            "¿Eliminar el movimiento seleccionado? Se revertirá su ajuste de inventario si aplica.",
        )
        if respuesta != QMessageBox.StandardButton.Yes:
            return
        try:
            self.servicio_finanzas.eliminar_movimiento(id_movimiento)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _sincronizar_ambito_formulario(self, ambito: str | None) -> None:
        if ambito not in ("personal", "negocio") or self._id_en_edicion is not None:
            return
        idx_amb = self.selector_ambito.findData(ambito)
        if idx_amb >= 0:
            self.selector_ambito.blockSignals(True)
            self.selector_ambito.setCurrentIndex(idx_amb)
            self.selector_ambito.blockSignals(False)

    def _construir_filtros_movimientos(self, ambito: str | None) -> dict[str, object]:
        filtros: dict[str, object] = {}
        if ambito:
            filtros["ambito"] = ambito
        if self.filtro_tipo.currentData() not in ("todos", None):
            filtros["tipo"] = self.filtro_tipo.currentData()
        if self.filtro_estado.currentData():
            filtros["estado_pago"] = self.filtro_estado.currentData()
        texto_filtro = self.filtro_texto.text().strip()
        if texto_filtro:
            filtros["texto"] = texto_filtro
        mes = int(self.filtro_mes.currentData() or 0)
        anio = self.filtro_anio.value()
        if mes and anio:
            filtros["desde"] = f"{anio:04d}-{mes:02d}-01"
            filtros["hasta"] = f"{anio:04d}-{mes:02d}-{dias_en_mes(anio, mes):02d}"
        elif anio:
            filtros["desde"] = f"{anio:04d}-01-01"
            filtros["hasta"] = f"{anio:04d}-12-31"
        return filtros

    @staticmethod
    def _formatear_estado_fila_movimiento(registro: object, dec: int) -> str:
        estado = str(registro["estado_pago"])
        if estado != "pendiente":
            return ETIQUETAS_ESTADO.get(estado, estado)
        abonado = convertir_a_decimal(str(registro["monto_abonado"] or "0.00"))
        if abonado <= Decimal("0.00"):
            return ETIQUETAS_ESTADO.get(estado, estado)
        total = convertir_a_decimal(str(registro["monto"]))
        return (
            f"Pendiente ({formatear_monto_contable(abonado, dec)}/"
            f"{formatear_monto_contable(total, dec)})"
        )

    def _poblar_tabla_movimientos(
        self,
        filtros: dict[str, object],
        dec: int,
        mapa_monedas: dict[str, dict[str, object]],
    ) -> None:
        self.tabla.setRowCount(0)
        for registro in self.servicio_finanzas.listar_movimientos(filtros or None):
            indice = self.tabla.rowCount()
            self.tabla.insertRow(indice)
            valores = (
                str(registro["id"]),
                fecha_corta(str(registro["fecha"])),
                ETIQUETAS_TIPO.get(str(registro["tipo"]), str(registro["tipo"])),
                str(registro["cuenta_origen_nombre"] or ""),
                str(registro["cuenta_destino_nombre"] or "—"),
                str(registro["categoria_nombre"] or "—"),
                formatear_dinero_mapa(
                    registro["monto"], str(registro["codigo_moneda"]), mapa_monedas
                ),
                str(registro["codigo_moneda"]),
                self._formatear_estado_fila_movimiento(registro, dec),
                str(registro["referencia"] or ""),
                str(registro["descripcion"] or ""),
            )
            for columna, texto in enumerate(valores):
                self.tabla.setItem(indice, columna, QTableWidgetItem(texto))

    def _refrescar_banner_incompletos(self, ambito: str | None, dec: int) -> None:
        pendientes = self.servicio_finanzas.listar_registros_incompletos(
            ambito=ambito, solo_pendientes=True
        )
        self.cmb_incompletos.clear()
        if not pendientes:
            self.marco_incompletos.setVisible(False)
            return
        self.lbl_aviso_incompletos.setText(
            f"⚠ Sin cuenta asignada ({len(pendientes)}):"
        )
        for fila in pendientes:
            monto_txt = formatear_monto_contable(str(fila["monto"]), dec)
            tipo_txt = "Egreso" if str(fila["tipo"]) == "gasto" else "Ingreso"
            nota = str(fila["destinatario_nota"] or "").strip() or "Sin detalle"
            self.cmb_incompletos.addItem(
                f"{fila['fecha']} · {tipo_txt} {monto_txt} {fila['codigo_moneda']} — {nota}",
                int(fila["id"]),
            )
        self.marco_incompletos.setVisible(True)

    def _completar_incompleto_seleccionado(self) -> None:
        id_inc = self.cmb_incompletos.currentData()
        if id_inc is None:
            return
        dialogo = DialogoCompletarRegistroIncompleto(
            self.servicio_finanzas,
            id_registro=int(id_inc),
            gestor_ajustes=self.gestor_ajustes,
            parent=self,
        )
        if dialogo.exec() == DialogoCompletarRegistroIncompleto.DialogCode.Accepted:
            self.refrescar_datos(self._ambito)
            self.cambio_registrado.emit()

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = ambito
        self._sincronizar_ambito_formulario(ambito)
        dec = obtener_decimales_monto_ui()
        self.campo_monto.actualizar_decimales(dec)
        self.campo_cantidad.actualizar_decimales(dec)
        self.campo_impuesto.actualizar_decimales(dec)
        self.campo_descuento.actualizar_decimales(dec)
        self._recargar_selectores()
        self._actualizar_formato_por_tipo()
        self._refrescar_banner_incompletos(ambito, dec)
        mapa_monedas = self.servicio_finanzas.obtener_mapa_monedas()
        self._poblar_tabla_movimientos(
            self._construir_filtros_movimientos(ambito),
            dec,
            mapa_monedas,
        )


__all__ = ["VistaMovimientos"]
