"""Registro, filtros, abonos parciales y administración del libro de movimientos."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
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
from fdc_skema.interfaz.componentes.selector_recurrencia import SelectorRecurrenciaCategoria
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
    formatear_dinero_mapa,
    obtener_decimales_monto_ui,
)
from fdc_skema.nucleo.base_datos import convertir_a_decimal, formatear_monto_contable


class VistaMovimientos(QWidget):
    """Formulario de registro, filtros combinados, abonos parciales y liquidación."""

    cambio_registrado = Signal()

    def __init__(self, servicio_finanzas, servicio_agenda, gestor_ajustes=None) -> None:
        super().__init__()
        self.servicio_finanzas = servicio_finanzas
        self.servicio_agenda = servicio_agenda
        self.gestor_ajustes = gestor_ajustes
        self._ambito: str | None = None
        self._id_en_edicion: int | None = None
        self._moneda_por_cuenta: dict[int, str] = {}
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(10, 10, 10, 10)
        diseno.setSpacing(8)

        self.divisor_vertical = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "movimientos_divisor_vertical",
            [290, 360],
        )

        # Panel superior: formulario
        grupo_formulario = QGroupBox("Registrar movimiento")
        rejilla = QGridLayout(grupo_formulario)
        rejilla.setSpacing(6)

        self.campo_fecha = QDateEdit(QDate.currentDate())
        self.campo_fecha.setCalendarPopup(True)
        self.campo_fecha.setDisplayFormat("yyyy-MM-dd")
        self.selector_tipo = QComboBox()
        for valor, texto in OPCIONES_TIPO_MOVIMIENTO[1:]:
            self.selector_tipo.addItem(texto, valor)
        self.selector_estado = QComboBox()
        for valor, texto in OPCIONES_ESTADO_PAGO:
            self.selector_estado.addItem(texto, valor)
        self.selector_ambito = QComboBox()
        self.selector_ambito.addItem("Personal", "personal")
        self.selector_ambito.addItem("Negocio", "negocio")
        self.selector_cuenta_origen = QComboBox()
        self.selector_cuenta_destino = QComboBox()
        self.etiqueta_destino = QLabel("Cuenta destino")
        self.selector_categoria = QComboBox()
        self.boton_nueva_categoria = QPushButton("+")
        self.boton_nueva_categoria.setFixedWidth(30)
        self.boton_nueva_categoria.setToolTip("Crear nueva categoría libre con su moneda")
        self.boton_nueva_categoria.clicked.connect(self._crear_categoria_al_vuelo)
        fila_categoria = QHBoxLayout()
        fila_categoria.setContentsMargins(0, 0, 0, 0)
        fila_categoria.setSpacing(4)
        fila_categoria.addWidget(self.selector_categoria, 1)
        fila_categoria.addWidget(self.boton_nueva_categoria)
        contenedor_categoria = QWidget()
        contenedor_categoria.setLayout(fila_categoria)
        self.selector_contacto = QComboBox()
        self.selector_articulo = QComboBox()
        self.selector_moneda = QComboBox()
        dec = obtener_decimales_monto_ui()
        self.campo_monto = CampoMontoContable(decimales=dec)
        self.campo_cantidad = CampoMontoContable(decimales=dec)
        self.campo_cantidad.establecer_valor("1.00")
        self.campo_impuesto = CampoMontoContable(decimales=dec)
        self.campo_descuento = CampoMontoContable(decimales=dec)
        self.campo_tasa_cambio = QLineEdit("1.00")
        self.campo_medio_pago = QLineEdit()
        self.campo_medio_pago.setPlaceholderText("Ej. transferencia, efectivo, tarjeta")
        self.campo_referencia = QLineEdit()
        self.campo_referencia.setPlaceholderText("N.º recibo / factura")
        self.campo_cuota_actual = QSpinBox()
        self.campo_cuota_actual.setRange(0, 999)
        self.campo_cuota_actual.setSpecialValueText("—")
        self.campo_cuotas_totales = QSpinBox()
        self.campo_cuotas_totales.setRange(0, 999)
        self.campo_cuotas_totales.setSpecialValueText("—")
        self.campo_descripcion = QLineEdit()
        self.campo_etiqueta = QLineEdit()

        pares_izq = (
            ("Fecha", self.campo_fecha),
            ("Tipo", self.selector_tipo),
            ("Estado de pago", self.selector_estado),
            ("Ámbito", self.selector_ambito),
            ("Cuenta origen", self.selector_cuenta_origen),
            (self.etiqueta_destino, self.selector_cuenta_destino),
            ("Categoría", contenedor_categoria),
        )
        for fila, (rotulo, campo) in enumerate(pares_izq):
            rejilla.addWidget(rotulo if isinstance(rotulo, QLabel) else QLabel(rotulo), fila, 0)
            rejilla.addWidget(campo, fila, 1)

        rejilla.addWidget(QLabel("Contacto"), 0, 2)
        rejilla.addWidget(self.selector_contacto, 0, 3)
        rejilla.addWidget(QLabel("Artículo inventario"), 1, 2)
        rejilla.addWidget(self.selector_articulo, 1, 3)
        rejilla.addWidget(QLabel("Cantidad / Descuento %"), 2, 2)
        fila_cant_desc = QHBoxLayout()
        fila_cant_desc.addWidget(self.campo_cantidad)
        fila_cant_desc.addWidget(self.campo_descuento)
        rejilla.addLayout(fila_cant_desc, 2, 3)
        rejilla.addWidget(QLabel("Monto / Impuesto %"), 3, 2)
        fila_monto_imp = QHBoxLayout()
        fila_monto_imp.addWidget(self.campo_monto)
        fila_monto_imp.addWidget(self.campo_impuesto)
        rejilla.addLayout(fila_monto_imp, 3, 3)
        rejilla.addWidget(QLabel("Divisa / Tasa cambio"), 4, 2)
        fila_moneda = QHBoxLayout()
        fila_moneda.addWidget(self.selector_moneda, 1)
        fila_moneda.addWidget(self.campo_tasa_cambio, 1)
        rejilla.addLayout(fila_moneda, 4, 3)
        rejilla.addWidget(QLabel("Medio pago / Referencia"), 5, 2)
        fila_medio = QHBoxLayout()
        fila_medio.addWidget(self.campo_medio_pago, 1)
        fila_medio.addWidget(self.campo_referencia, 1)
        rejilla.addLayout(fila_medio, 5, 3)
        rejilla.addWidget(QLabel("Cuota actual / total"), 6, 2)
        fila_cuotas = QHBoxLayout()
        fila_cuotas.addWidget(self.campo_cuota_actual)
        fila_cuotas.addWidget(self.campo_cuotas_totales)
        rejilla.addLayout(fila_cuotas, 6, 3)

        rejilla.addWidget(QLabel("Descripción"), 7, 0)
        rejilla.addWidget(self.campo_descripcion, 7, 1)
        rejilla.addWidget(QLabel("Etiqueta"), 7, 2)
        rejilla.addWidget(self.campo_etiqueta, 7, 3)

        fila_botones = QHBoxLayout()
        self.boton_guardar = QPushButton("Registrar")
        self.boton_limpiar = QPushButton("Limpiar formulario")
        self.boton_guardar.clicked.connect(self._guardar)
        self.boton_limpiar.clicked.connect(self._limpiar_formulario)
        fila_botones.addStretch(1)
        fila_botones.addWidget(self.boton_limpiar)
        fila_botones.addWidget(self.boton_guardar)
        rejilla.addLayout(fila_botones, 8, 0, 1, 4)
        self.divisor_vertical.addWidget(grupo_formulario)

        # Panel inferior: filtros + tabla + acciones
        panel_inferior = QWidget()
        lay_inf = QVBoxLayout(panel_inferior)
        lay_inf.setContentsMargins(0, 0, 0, 0)
        lay_inf.setSpacing(6)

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
        self.boton_filtrar.clicked.connect(lambda: self.refrescar_datos(self._ambito))
        fila_filtros.addWidget(self.boton_filtrar)
        lay_inf.addWidget(grupo_filtros)

        self.tabla = crear_tabla_sola_seleccion(
            [
                "ID",
                "Fecha",
                "Tipo",
                "Cuenta origen",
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
        self.boton_abonar.clicked.connect(self._abonar_seleccionado)
        self.boton_liquidar.clicked.connect(self._liquidar_seleccionado)
        self.boton_editar.clicked.connect(self._editar_seleccionado)
        self.boton_eliminar.clicked.connect(self._eliminar_seleccionado)
        fila_acciones.addStretch(1)
        for boton in (
            self.boton_abonar,
            self.boton_liquidar,
            self.boton_editar,
            self.boton_eliminar,
        ):
            fila_acciones.addWidget(boton)
        lay_inf.addLayout(fila_acciones)
        self.divisor_vertical.addWidget(panel_inferior)
        diseno.addWidget(self.divisor_vertical, 1)

        self.selector_tipo.currentTextChanged.connect(self._ajustar_destino)
        self.selector_cuenta_origen.currentIndexChanged.connect(self._sincronizar_moneda_cuenta)
        self.filtro_texto.returnPressed.connect(lambda: self.refrescar_datos(self._ambito))
        self._ajustar_destino()

    def _ajustar_destino(self) -> None:
        es_transferencia = self.selector_tipo.currentData() == "transferencia"
        self.selector_cuenta_destino.setVisible(es_transferencia)
        self.etiqueta_destino.setVisible(es_transferencia)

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

    def _recargar_selectores(self) -> None:
        cuentas = self.servicio_finanzas.listar_cuentas(solo_activas=True)
        self._moneda_por_cuenta = {int(c["id"]): str(c["codigo_moneda"]) for c in cuentas}
        for selector in (self.selector_cuenta_origen, self.selector_cuenta_destino):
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

        self.selector_categoria.clear()
        self.selector_categoria.addItem("Sin categoría", None)
        for categoria in self.servicio_finanzas.listar_categorias(ambito=self._ambito):
            self.selector_categoria.addItem(str(categoria["nombre"]), int(categoria["id"]))

        self.selector_contacto.clear()
        self.selector_contacto.addItem("Sin contacto", None)
        for contacto in self.servicio_finanzas.listar_contactos():
            self.selector_contacto.addItem(str(contacto["nombre"]), int(contacto["id"]))

        self.selector_articulo.clear()
        self.selector_articulo.addItem("Sin artículo", None)
        for articulo in self.servicio_finanzas.listar_inventario():
            self.selector_articulo.addItem(str(articulo["nombre"]), int(articulo["id"]))

        moneda_previa = self.selector_moneda.currentData()
        self.selector_moneda.clear()
        for moneda in self.servicio_finanzas.listar_monedas():
            self.selector_moneda.addItem(
                f"{moneda['codigo']} ({moneda['simbolo']})",
                str(moneda["codigo"]),
            )
        if moneda_previa is not None:
            idx = self.selector_moneda.findData(moneda_previa)
            if idx >= 0:
                self.selector_moneda.setCurrentIndex(idx)

    def _datos_formulario(self) -> dict[str, object]:
        cuota_actual = self.campo_cuota_actual.value() or None
        cuotas_totales = self.campo_cuotas_totales.value() or None
        moneda_sel = self.selector_moneda.currentData()
        return {
            "fecha": self.campo_fecha.date().toString("yyyy-MM-dd"),
            "tipo": str(self.selector_tipo.currentData()),
            "ambito": str(self.selector_ambito.currentData()),
            "estado_pago": str(self.selector_estado.currentData()),
            "id_cuenta_origen": self.selector_cuenta_origen.currentData(),
            "id_cuenta_destino": self.selector_cuenta_destino.currentData()
            if self.selector_tipo.currentData() == "transferencia"
            else None,
            "id_categoria": self.selector_categoria.currentData(),
            "id_contacto": self.selector_contacto.currentData(),
            "id_articulo_inventario": self.selector_articulo.currentData(),
            "cantidad": self.campo_cantidad.texto_canonico(),
            "monto": self.campo_monto.texto_canonico(),
            "porcentaje_impuesto": self.campo_impuesto.texto_canonico(),
            "porcentaje_descuento": self.campo_descuento.texto_canonico(),
            "medio_pago": self.campo_medio_pago.text().strip(),
            "referencia": self.campo_referencia.text().strip(),
            "codigo_moneda": str(moneda_sel) if moneda_sel else None,
            "tasa_cambio": self.campo_tasa_cambio.text().strip() or "1.00",
            "cuota_actual": cuota_actual,
            "cuotas_totales": cuotas_totales,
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
                self.servicio_finanzas.agregar_movimiento(**datos)
            else:
                self.servicio_finanzas.editar_movimiento(self._id_en_edicion, datos)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self._limpiar_formulario()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _crear_categoria_al_vuelo(self) -> None:
        dialogo = QDialog(self.window())
        dialogo.setWindowTitle("Nueva categoría libre · FDC-SKEMA")
        lay = QVBoxLayout(dialogo)
        form = QFormLayout()
        ed_nombre = QLineEdit()
        ed_nombre.setPlaceholderText("Nombre libre de la categoría")
        cmb_flujo = QComboBox()
        for valor, texto in OPCIONES_FLUJO_CATEGORIA:
            cmb_flujo.addItem(texto, valor)
        tipo_actual = str(self.selector_tipo.currentData() or "gasto")
        idx_f = cmb_flujo.findData(tipo_actual)
        if idx_f >= 0:
            cmb_flujo.setCurrentIndex(idx_f)
        cmb_grupo = QComboBox()
        cmb_grupo.setEditable(True)
        for valor, texto in OPCIONES_GRUPO_PRESUPUESTO:
            cmb_grupo.addItem(texto, valor)
        cmb_moneda = QComboBox()
        for moneda in self.servicio_finanzas.listar_monedas():
            cod = str(moneda["codigo"])
            cmb_moneda.addItem(f"{cod} ({moneda['simbolo']})", cod)
        moneda_actual = self.selector_moneda.currentData()
        if moneda_actual is not None:
            idx_m = cmb_moneda.findData(moneda_actual)
            if idx_m >= 0:
                cmb_moneda.setCurrentIndex(idx_m)
        ed_presup = CampoMontoContable(decimales=obtener_decimales_monto_ui())
        sel_rec = SelectorRecurrenciaCategoria()
        form.addRow("Nombre:", ed_nombre)
        form.addRow("Flujo:", cmb_flujo)
        form.addRow("Clasificación libre:", cmb_grupo)
        form.addRow("Moneda:", cmb_moneda)
        form.addRow("Presupuesto:", ed_presup)
        form.addRow("Recurrencia:", sel_rec)
        lay.addLayout(form)
        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        botones.accepted.connect(dialogo.accept)
        botones.rejected.connect(dialogo.reject)
        lay.addWidget(botones)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            frec, dia, mes = sel_rec.obtener_recurrencia()
            grupo_txt = cmb_grupo.currentText().strip()
            idx_grp = cmb_grupo.findText(grupo_txt)
            grupo_val = (
                str(cmb_grupo.itemData(idx_grp)).lower()
                if idx_grp >= 0 and cmb_grupo.itemData(idx_grp)
                else (grupo_txt.lower() or "necesidad")
            )
            nuevo_id = self.servicio_finanzas.agregar_categoria(
                nombre=ed_nombre.text(),
                flujo=str(cmb_flujo.currentData()),
                ambito=str(self.selector_ambito.currentData() or self._ambito or "personal"),
                grupo_presupuesto=grupo_val,
                presupuesto_mensual=ed_presup.texto_canonico(),
                dia_vencimiento=dia,
                codigo_moneda=str(cmb_moneda.currentData() or "") or None,
                frecuencia_recurrencia=frec,
                mes_recurrencia=mes,
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self._recargar_selectores()
        idx_nuevo = self.selector_categoria.findData(nuevo_id)
        if idx_nuevo >= 0:
            self.selector_categoria.setCurrentIndex(idx_nuevo)
        self.cambio_registrado.emit()

    def _limpiar_formulario(self) -> None:
        self._id_en_edicion = None
        self.boton_guardar.setText("Registrar")
        self.campo_fecha.setDate(QDate.currentDate())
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
            estado = "liquidado totalmente" if resultado["liquidado"] else f"saldo restante {resultado['saldo_restante']}"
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
        self.boton_guardar.setText("Guardar cambios")
        self.campo_fecha.setDate(QDate.fromString(str(registro["fecha"]), "yyyy-MM-dd"))
        self.selector_tipo.setCurrentIndex(max(0, self.selector_tipo.findData(registro["tipo"])))
        self.selector_estado.setCurrentIndex(
            max(0, self.selector_estado.findData(registro["estado_pago"]))
        )
        self.selector_ambito.setCurrentIndex(
            max(0, self.selector_ambito.findData(registro["ambito"]))
        )
        self.selector_cuenta_origen.setCurrentIndex(
            max(0, self.selector_cuenta_origen.findData(registro["id_cuenta_origen"]))
        )
        if registro["id_cuenta_destino"]:
            self.selector_cuenta_destino.setCurrentIndex(
                max(0, self.selector_cuenta_destino.findData(registro["id_cuenta_destino"]))
            )
        self.selector_categoria.setCurrentIndex(
            max(0, self.selector_categoria.findData(registro["id_categoria"]))
        )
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

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = ambito
        if ambito in ("personal", "negocio") and self._id_en_edicion is None:
            idx_amb = self.selector_ambito.findData(ambito)
            if idx_amb >= 0:
                self.selector_ambito.setCurrentIndex(idx_amb)
        dec = obtener_decimales_monto_ui()
        self.campo_monto.actualizar_decimales(dec)
        self.campo_cantidad.actualizar_decimales(dec)
        self.campo_impuesto.actualizar_decimales(dec)
        self.campo_descuento.actualizar_decimales(dec)
        self._recargar_selectores()
        mapa_monedas = self.servicio_finanzas.obtener_mapa_monedas()

        filtros: dict[str, object] = {}
        if ambito:
            filtros["ambito"] = ambito
        if self.filtro_tipo.currentData() not in ("todos", None):
            filtros["tipo"] = self.filtro_tipo.currentData()
        if self.filtro_estado.currentData():
            filtros["estado_pago"] = self.filtro_estado.currentData()
        if self.filtro_texto.text().strip():
            filtros["texto"] = self.filtro_texto.text().strip()
        mes = int(self.filtro_mes.currentData() or 0)
        anio = self.filtro_anio.value()
        if mes and anio:
            filtros["desde"] = f"{anio:04d}-{mes:02d}-01"
            filtros["hasta"] = f"{anio:04d}-{mes:02d}-{dias_en_mes(anio, mes):02d}"
        elif anio:
            filtros["desde"] = f"{anio:04d}-01-01"
            filtros["hasta"] = f"{anio:04d}-12-31"

        self.tabla.setRowCount(0)
        for registro in self.servicio_finanzas.listar_movimientos(filtros or None):
            indice = self.tabla.rowCount()
            self.tabla.insertRow(indice)
            estado = str(registro["estado_pago"])
            estado_txt = ETIQUETAS_ESTADO.get(estado, estado)
            if estado == "pendiente":
                abonado = convertir_a_decimal(str(registro["monto_abonado"] or "0.00"))
                total = convertir_a_decimal(str(registro["monto"]))
                if abonado > Decimal("0.00"):
                    estado_txt = (
                        f"Pendiente ({formatear_monto_contable(abonado, dec)}/"
                        f"{formatear_monto_contable(total, dec)})"
                    )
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
                estado_txt,
                str(registro["referencia"] or ""),
                str(registro["descripcion"] or ""),
            )
            for columna, texto in enumerate(valores):
                self.tabla.setItem(indice, columna, QTableWidgetItem(texto))


__all__ = ["VistaMovimientos"]
