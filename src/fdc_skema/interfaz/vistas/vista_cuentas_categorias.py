"""Administración de monedas libres, cuentas, impuestos y categorías con vencimientos."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.componentes.dialogo_movimiento_cuenta import DialogoMovimientoCuenta
from fdc_skema.interfaz.componentes.panel_tasas_conversor import DialogoTasasConversorMundial
from fdc_skema.interfaz.componentes.selector_recurrencia import SelectorRecurrenciaCategoria
from fdc_skema.interfaz.vistas._ayudantes import (
    ETIQUETAS_FLUJO,
    ETIQUETAS_GRUPO,
    ETIQUETAS_TIPO_CUENTA,
    OPCIONES_FLUJO_CATEGORIA,
    OPCIONES_GRUPO_PRESUPUESTO,
    OPCIONES_TIPO_CUENTA,
    crear_divisor_vista,
    crear_tabla_sola_seleccion,
    formatear_dinero,
    formatear_dinero_mapa,
    obtener_decimales_monto_ui,
    VistaPanelFinancieroBase,
)
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import formatear_monto_contable
from fdc_skema.nucleo.catalogo_monedas import (
    buscar_moneda_catalogo,
    describir_recurrencia_categoria,
    listar_catalogo_monedas,
    listar_plantillas_categorias,
)


class VistaCuentasCategorias(VistaPanelFinancieroBase):
    """CRUD completo de monedas libres, cuentas (con saldo editable), impuestos y categorías."""

    def _construir_interfaz(self) -> None:
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(10, 10, 10, 10)
        self.etiqueta_impuestos = QLabel("")
        diseno.addWidget(self.etiqueta_impuestos)
        self.pestanas = QTabWidget()
        diseno.addWidget(self.pestanas, 1)
        self.pestanas.addTab(self._construir_panel_monedas(), "Monedas")
        self.pestanas.addTab(self._construir_panel_cuentas(), "Cuentas")
        self.pestanas.addTab(self._construir_panel_categorias(), "Categorías")

    # ------------------------------------------------------------------
    # Monedas 100 % libres
    # ------------------------------------------------------------------
    def _construir_panel_monedas(self) -> QWidget:
        divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "cuentas_divisor_monedas",
            [190, 320],
        )
        superior = QWidget()
        lay_sup = QVBoxLayout(superior)
        formulario = QFormLayout()
        fila_cat_mon = QHBoxLayout()
        self.selector_catalogo_monedas = QComboBox()
        self.selector_catalogo_monedas.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        for moneda_cat in listar_catalogo_monedas():
            self.selector_catalogo_monedas.addItem(
                f"{moneda_cat.codigo} · {moneda_cat.nombre} ({moneda_cat.simbolo}) — {moneda_cat.region}",
                moneda_cat.codigo,
            )
        self.boton_cargar_catalogo = QPushButton("Cargar moneda")
        self.boton_cargar_catalogo.clicked.connect(self._cargar_desde_catalogo_mundial)
        self.boton_abrir_conversor = QPushButton("Tabla mundial y conversor…")
        self.boton_abrir_conversor.clicked.connect(self._abrir_conversor_mundial)
        fila_cat_mon.addWidget(self.selector_catalogo_monedas, 1)
        fila_cat_mon.addWidget(self.boton_cargar_catalogo)
        fila_cat_mon.addWidget(self.boton_abrir_conversor)
        formulario.addRow("Catálogo mundial (+160):", fila_cat_mon)

        self.moneda_codigo = QLineEdit()
        self.moneda_nombre = QLineEdit()
        self.moneda_simbolo = QLineEdit()
        self.moneda_tasa = QLineEdit("1.00")
        self.moneda_principal = QCheckBox("Usar como moneda principal")
        formulario.addRow("Código libre (ej. EUR, VES, BTC)", self.moneda_codigo)
        formulario.addRow("Nombre", self.moneda_nombre)
        formulario.addRow("Símbolo visible", self.moneda_simbolo)
        formulario.addRow("Tasa de referencia hacia principal", self.moneda_tasa)
        formulario.addRow("", self.moneda_principal)
        lay_sup.addLayout(formulario)

        fila = QHBoxLayout()
        self.boton_moneda_guardar = QPushButton("Agregar / actualizar moneda")
        self.boton_moneda_eliminar = QPushButton("Eliminar moneda")
        self.boton_moneda_guardar.clicked.connect(self._guardar_moneda)
        self.boton_moneda_eliminar.clicked.connect(self._eliminar_moneda)
        fila.addStretch(1)
        fila.addWidget(self.boton_moneda_eliminar)
        fila.addWidget(self.boton_moneda_guardar)
        lay_sup.addLayout(fila)

        self.tabla_monedas = crear_tabla_sola_seleccion(
            ["Código", "Nombre", "Símbolo", "Tasa de referencia", "Principal"]
        )
        self.tabla_monedas.itemSelectionChanged.connect(self._cargar_moneda_seleccionada)
        divisor.addWidget(superior)
        divisor.addWidget(self.tabla_monedas)
        return divisor

    def _guardar_moneda(self) -> None:
        codigo = self.moneda_codigo.text().strip().upper()
        if not codigo or not self.moneda_nombre.text().strip():
            QMessageBox.warning(self, "FDC-SKEMA", "Indica el código y el nombre de la moneda.")
            return
        try:
            self.servicio_finanzas.agregar_moneda(
                codigo,
                self.moneda_nombre.text().strip(),
                self.moneda_simbolo.text().strip() or codigo,
                self.moneda_tasa.text().strip() or "1.00",
                self.moneda_principal.isChecked(),
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _cargar_desde_catalogo_mundial(self) -> None:
        codigo = str(self.selector_catalogo_monedas.currentData() or "").strip().upper()
        meta = buscar_moneda_catalogo(codigo)
        if meta is None:
            return
        self.moneda_codigo.setText(meta.codigo)
        self.moneda_nombre.setText(meta.nombre)
        self.moneda_simbolo.setText(meta.simbolo)
        if self.gestor_ajustes is not None:
            cache = self.gestor_ajustes.cache_tasas_mundiales
            principal = str(self.servicio_finanzas.obtener_moneda_principal()["codigo"]).upper()
            try:
                tasa = self.servicio_finanzas.convertir_entre_monedas(
                    "1", meta.codigo, principal, cache_tasas_usd=cache, decimales=6
                )
                self.moneda_tasa.setText(str(tasa))
            except ValueError:
                self.moneda_tasa.setText("1.00")

    def _abrir_conversor_mundial(self) -> None:
        ajustes = self.gestor_ajustes if self.gestor_ajustes is not None else GestorAjustes()
        dialogo = DialogoTasasConversorMundial(
            self.servicio_finanzas,
            ajustes,
            parent=self.window(),
        )
        dialogo.tasas_o_visor_modificados.connect(lambda: self.refrescar_datos(self._ambito))
        dialogo.tasas_o_visor_modificados.connect(self.cambio_registrado.emit)
        dialogo.exec()

    def _cargar_moneda_seleccionada(self) -> None:
        fila = self.tabla_monedas.currentRow()
        if fila < 0:
            return
        self.moneda_codigo.setText(self.tabla_monedas.item(fila, 0).text())
        self.moneda_nombre.setText(self.tabla_monedas.item(fila, 1).text())
        self.moneda_simbolo.setText(self.tabla_monedas.item(fila, 2).text())
        self.moneda_tasa.setText(self.tabla_monedas.item(fila, 3).text())
        self.moneda_principal.setChecked(self.tabla_monedas.item(fila, 4).text() in ("Sí", "Yes"))

    def _eliminar_moneda(self) -> None:
        fila = self.tabla_monedas.currentRow()
        if fila < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona una moneda de la tabla.")
            return
        try:
            self.servicio_finanzas.eliminar_moneda(self.tabla_monedas.item(fila, 0).text())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    # ------------------------------------------------------------------
    # Cuentas
    # ------------------------------------------------------------------
    def _construir_panel_cuentas(self) -> QWidget:
        divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "cuentas_divisor_cuentas",
            [220, 310],
        )
        superior = QWidget()
        lay_sup = QVBoxLayout(superior)
        formulario = QFormLayout()
        self.cuenta_nombre = QLineEdit()
        self.cuenta_tipo = QComboBox()
        for valor, texto in OPCIONES_TIPO_CUENTA:
            self.cuenta_tipo.addItem(texto, valor)
        self.cuenta_ambito = QComboBox()
        self.cuenta_ambito.addItem("Personal", "personal")
        self.cuenta_ambito.addItem("Negocio", "negocio")
        self.cuenta_moneda = QComboBox()
        self.cuenta_saldo_inicial = CampoMontoContable(decimales=obtener_decimales_monto_ui())
        self.cuenta_activa = QCheckBox("Cuenta activa")
        self.cuenta_activa.setChecked(True)
        formulario.addRow("Nombre", self.cuenta_nombre)
        formulario.addRow("Tipo", self.cuenta_tipo)
        formulario.addRow("Ámbito", self.cuenta_ambito)
        formulario.addRow("Divisa", self.cuenta_moneda)
        formulario.addRow("Saldo inicial", self.cuenta_saldo_inicial)
        formulario.addRow("", self.cuenta_activa)
        lay_sup.addLayout(formulario)

        self.etiqueta_modo_cuenta = QLabel("Modo: Crear nueva cuenta")
        self.etiqueta_modo_cuenta.setStyleSheet("font-size: 11px; font-weight: 600;")
        lay_sup.addWidget(self.etiqueta_modo_cuenta)

        fila = QHBoxLayout()
        self.boton_cuenta_ingreso = QPushButton("+ Ingreso / Cobro")
        self.boton_cuenta_ingreso.setToolTip(
            "Sumar saldo a la cuenta seleccionada registrando un ingreso o cobro"
        )
        self.boton_cuenta_egreso = QPushButton("− Egreso / Salida")
        self.boton_cuenta_egreso.setToolTip(
            "Restar saldo de la cuenta seleccionada registrando un egreso o pago"
        )
        self.boton_cuenta_agregar = QPushButton("Crear cuenta")
        self.boton_cuenta_editar = QPushButton("Editar seleccionada")
        self.boton_cuenta_cancelar = QPushButton("Cancelar edición")
        self.boton_cuenta_guardar = QPushButton("Guardar cambios")
        self.boton_cuenta_activar = QPushButton("Activar / desactivar")
        self.boton_cuenta_eliminar = QPushButton("Eliminar cuenta")
        self.boton_cuenta_ingreso.clicked.connect(
            lambda: self._abrir_movimiento_rapido_cuenta("ingreso")
        )
        self.boton_cuenta_egreso.clicked.connect(
            lambda: self._abrir_movimiento_rapido_cuenta("gasto")
        )
        self.boton_cuenta_agregar.clicked.connect(self._crear_cuenta)
        self.boton_cuenta_editar.clicked.connect(self._iniciar_edicion_cuenta)
        self.boton_cuenta_cancelar.clicked.connect(self._cancelar_edicion_cuenta)
        self.boton_cuenta_guardar.clicked.connect(self._guardar_cuenta)
        self.boton_cuenta_activar.clicked.connect(self._alternar_cuenta)
        self.boton_cuenta_eliminar.clicked.connect(self._eliminar_cuenta)
        fila.addWidget(self.boton_cuenta_ingreso)
        fila.addWidget(self.boton_cuenta_egreso)
        fila.addWidget(self.boton_cuenta_eliminar)
        fila.addWidget(self.boton_cuenta_activar)
        fila.addStretch(1)
        for boton in (
            self.boton_cuenta_editar,
            self.boton_cuenta_cancelar,
            self.boton_cuenta_guardar,
            self.boton_cuenta_agregar,
        ):
            fila.addWidget(boton)
        lay_sup.addLayout(fila)

        self.tabla_cuentas = crear_tabla_sola_seleccion(
            ["ID", "Nombre", "Tipo", "Ámbito", "Divisa", "Saldo inicial", "Saldo actual", "Estado"]
        )
        self.tabla_cuentas.setColumnHidden(0, True)
        self.tabla_cuentas.itemSelectionChanged.connect(self._cargar_cuenta_seleccionada)
        self.tabla_cuentas.cellDoubleClicked.connect(lambda _f, _c: self._iniciar_edicion_cuenta())
        divisor.addWidget(superior)
        divisor.addWidget(self.tabla_cuentas)
        return divisor

    def _abrir_movimiento_rapido_cuenta(self, tipo: str) -> None:
        fila = self.tabla_cuentas.currentRow()
        id_cuenta: int | None = None
        if fila >= 0 and self.tabla_cuentas.item(fila, 0) is not None:
            id_cuenta = int(self.tabla_cuentas.item(fila, 0).text())
        else:
            activas = self.servicio_finanzas.listar_cuentas(solo_activas=True, ambito=self._ambito)
            if activas:
                id_cuenta = int(activas[0]["id"])
        if id_cuenta is None:
            QMessageBox.information(self, "FDC-SKEMA", "Primero crea una cuenta.")
            return
        dialogo = DialogoMovimientoCuenta(
            self.servicio_finanzas,
            ambito=self._ambito or "personal",
            id_cuenta_inicial=id_cuenta,
            tipo_inicial=tipo,
            parent=self.window(),
        )
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self.refrescar_datos(self._ambito)
            self.cambio_registrado.emit()

    def _crear_cuenta(self) -> None:
        codigo_moneda = str(self.cuenta_moneda.currentData() or self.cuenta_moneda.currentText()).strip().upper() or None
        try:
            self.servicio_finanzas.agregar_cuenta(
                self.cuenta_nombre.text(),
                str(self.cuenta_tipo.currentData()),
                str(self.cuenta_ambito.currentData()),
                codigo_moneda,
                self.cuenta_saldo_inicial.texto_canonico(),
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self._cancelar_edicion_cuenta()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _iniciar_edicion_cuenta(self) -> None:
        if self._id_cuenta_seleccionada() is None:
            return
        self._cargar_cuenta_seleccionada()
        self.cuenta_nombre.setFocus()
        self.cuenta_nombre.selectAll()

    def _cancelar_edicion_cuenta(self) -> None:
        self.tabla_cuentas.clearSelection()
        self.tabla_cuentas.setCurrentCell(-1, -1)
        self.cuenta_nombre.clear()
        self.cuenta_saldo_inicial.limpiar_monto()
        self.cuenta_activa.setChecked(True)
        self.etiqueta_modo_cuenta.setText("Modo: Crear nueva cuenta")

    def _id_cuenta_seleccionada(self) -> int | None:
        fila = self.tabla_cuentas.currentRow()
        if fila < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona una cuenta de la tabla.")
            return None
        return int(self.tabla_cuentas.item(fila, 0).text())

    def _guardar_cuenta(self) -> None:
        id_cuenta = self._id_cuenta_seleccionada()
        if id_cuenta is None:
            return
        codigo_moneda = str(self.cuenta_moneda.currentData() or self.cuenta_moneda.currentText()).strip().upper()
        try:
            self.servicio_finanzas.editar_cuenta(
                id_cuenta,
                self.cuenta_nombre.text(),
                str(self.cuenta_tipo.currentData()),
                str(self.cuenta_ambito.currentData()),
                codigo_moneda,
                self.cuenta_activa.isChecked(),
                saldo_inicial=self.cuenta_saldo_inicial.texto_canonico(),
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _alternar_cuenta(self) -> None:
        id_cuenta = self._id_cuenta_seleccionada()
        if id_cuenta is None:
            return
        fila = self.tabla_cuentas.currentRow()
        activa = self.tabla_cuentas.item(fila, 7).text() != "Activa"
        try:
            self.servicio_finanzas.editar_cuenta(
                id_cuenta,
                self.tabla_cuentas.item(fila, 1).text(),
                str(self.cuenta_tipo.currentData()),
                self.tabla_cuentas.item(fila, 3).text().lower(),
                self.tabla_cuentas.item(fila, 4).text(),
                activa,
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _eliminar_cuenta(self) -> None:
        id_cuenta = self._id_cuenta_seleccionada()
        if id_cuenta is None:
            return
        try:
            self.servicio_finanzas.eliminar_cuenta(id_cuenta)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _cargar_cuenta_seleccionada(self) -> None:
        fila = self.tabla_cuentas.currentRow()
        if fila < 0:
            return
        self.cuenta_nombre.setText(self.tabla_cuentas.item(fila, 1).text())
        tipo_texto = self.tabla_cuentas.item(fila, 2).text()
        for indice in range(self.cuenta_tipo.count()):
            if self.cuenta_tipo.itemText(indice) == tipo_texto:
                self.cuenta_tipo.setCurrentIndex(indice)
                break
        self.cuenta_ambito.setCurrentIndex(
            0 if self.tabla_cuentas.item(fila, 3).text() == "Personal" else 1
        )
        indice_moneda = self.cuenta_moneda.findData(self.tabla_cuentas.item(fila, 4).text())
        if indice_moneda >= 0:
            self.cuenta_moneda.setCurrentIndex(indice_moneda)
        self.cuenta_saldo_inicial.establecer_valor(self.tabla_cuentas.item(fila, 5).text())
        self.cuenta_activa.setChecked(self.tabla_cuentas.item(fila, 7).text() in ("Activa", "Active"))
        self.etiqueta_modo_cuenta.setText(f"✎ Editando cuenta: {self.tabla_cuentas.item(fila, 1).text()}")

    # ------------------------------------------------------------------
    # Categorías
    # ------------------------------------------------------------------
    def _construir_panel_categorias(self) -> QWidget:
        divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "cuentas_divisor_categorias",
            [270, 290],
        )
        superior = QWidget()
        lay_sup = QVBoxLayout(superior)
        formulario = QFormLayout()
        self.categoria_plantilla = QComboBox()
        self.categoria_plantilla.addItem("— Escribir libremente o elegir sugerencia —", None)
        for plantilla in listar_plantillas_categorias():
            self.categoria_plantilla.addItem(
                f"{plantilla.nombre} ({plantilla.ambito.capitalize()} · {plantilla.flujo.capitalize()})",
                plantilla,
            )
        self.categoria_plantilla.currentIndexChanged.connect(self._aplicar_plantilla_categoria)

        self.categoria_nombre = QLineEdit()
        self.categoria_nombre.setPlaceholderText("Cualquier nombre de categoría que desees…")
        self.categoria_flujo = QComboBox()
        for valor, texto in OPCIONES_FLUJO_CATEGORIA:
            self.categoria_flujo.addItem(texto, valor)
        self.categoria_ambito = QComboBox()
        self.categoria_ambito.addItem("Personal", "personal")
        self.categoria_ambito.addItem("Negocio", "negocio")
        self.categoria_grupo = QComboBox()
        self.categoria_grupo.setEditable(True)
        for valor, texto in OPCIONES_GRUPO_PRESUPUESTO:
            self.categoria_grupo.addItem(texto, valor)
        self.categoria_moneda = QComboBox()
        self.categoria_presupuesto = CampoMontoContable(decimales=obtener_decimales_monto_ui())
        self.categoria_recurrencia = SelectorRecurrenciaCategoria()
        self.categoria_recurrencia.establecer_proveedor_monto_referencia(
            lambda: self.categoria_presupuesto.valor_decimal()
        )

        formulario.addRow("Sugerencia rápida", self.categoria_plantilla)
        formulario.addRow("Nombre libre", self.categoria_nombre)
        formulario.addRow("Flujo", self.categoria_flujo)
        formulario.addRow("Ámbito", self.categoria_ambito)
        formulario.addRow("Grupo / clasificación libre", self.categoria_grupo)
        formulario.addRow("Divisa asignada", self.categoria_moneda)
        formulario.addRow("Presupuesto mensual", self.categoria_presupuesto)
        formulario.addRow("Agendamiento / Pagos", self.categoria_recurrencia)
        lay_sup.addLayout(formulario)

        self.etiqueta_modo_categoria = QLabel("Modo: Crear nueva categoría")
        self.etiqueta_modo_categoria.setStyleSheet("font-size: 11px; font-weight: 600;")
        lay_sup.addWidget(self.etiqueta_modo_categoria)

        fila = QHBoxLayout()
        self.boton_categoria_agregar = QPushButton("Crear categoría")
        self.boton_categoria_editar = QPushButton("Editar seleccionada")
        self.boton_categoria_cancelar = QPushButton("Cancelar edición")
        self.boton_categoria_guardar = QPushButton("Guardar cambios")
        self.boton_categoria_eliminar = QPushButton("Eliminar categoría")
        self.boton_categoria_agregar.clicked.connect(self._crear_categoria)
        self.boton_categoria_editar.clicked.connect(self._iniciar_edicion_categoria)
        self.boton_categoria_cancelar.clicked.connect(self._cancelar_edicion_categoria)
        self.boton_categoria_guardar.clicked.connect(self._guardar_categoria)
        self.boton_categoria_eliminar.clicked.connect(self._eliminar_categoria)
        fila.addWidget(self.boton_categoria_eliminar)
        fila.addStretch(1)
        for boton in (
            self.boton_categoria_editar,
            self.boton_categoria_cancelar,
            self.boton_categoria_guardar,
            self.boton_categoria_agregar,
        ):
            fila.addWidget(boton)
        lay_sup.addLayout(fila)

        self.tabla_categorias = crear_tabla_sola_seleccion(
            [
                "ID",
                "Nombre",
                "Flujo",
                "Ámbito",
                "Grupo",
                "Divisa",
                "Presupuesto mensual",
                "Recurrencia",
            ]
        )
        self.tabla_categorias.setColumnHidden(0, True)
        self.tabla_categorias.itemSelectionChanged.connect(self._cargar_categoria_seleccionada)
        self.tabla_categorias.cellDoubleClicked.connect(lambda _f, _c: self._iniciar_edicion_categoria())
        divisor.addWidget(superior)
        divisor.addWidget(self.tabla_categorias)
        return divisor

    def _aplicar_plantilla_categoria(self) -> None:
        plantilla = self.categoria_plantilla.currentData()
        if plantilla is None:
            return
        self.categoria_nombre.setText(plantilla.nombre)
        idx_flujo = self.categoria_flujo.findData(plantilla.flujo)
        if idx_flujo >= 0:
            self.categoria_flujo.setCurrentIndex(idx_flujo)
        idx_amb = self.categoria_ambito.findData(plantilla.ambito)
        if idx_amb >= 0:
            self.categoria_ambito.setCurrentIndex(idx_amb)
        idx_grp = self.categoria_grupo.findData(plantilla.grupo_presupuesto)
        if idx_grp >= 0:
            self.categoria_grupo.setCurrentIndex(idx_grp)
        else:
            self.categoria_grupo.setCurrentText(plantilla.grupo_presupuesto)

    def _valor_grupo_categoria(self) -> str:
        texto = self.categoria_grupo.currentText().strip()
        indice = self.categoria_grupo.findText(texto)
        if indice >= 0:
            dato = self.categoria_grupo.itemData(indice)
            if dato:
                return str(dato).strip().lower()
        return texto.lower() or "necesidad"

    def _crear_categoria(self) -> None:
        try:
            frec, dia, mes, fechas_pers = self.categoria_recurrencia.obtener_programacion()
            codigo_moneda = (
                str(self.categoria_moneda.currentData() or self.categoria_moneda.currentText())
                .strip()
                .upper()
                or None
            )
            self.servicio_finanzas.agregar_categoria(
                self.categoria_nombre.text(),
                str(self.categoria_flujo.currentData()),
                str(self.categoria_ambito.currentData()),
                self._valor_grupo_categoria(),
                self.categoria_presupuesto.texto_canonico(),
                dia,
                codigo_moneda=codigo_moneda,
                frecuencia_recurrencia=frec,
                mes_recurrencia=mes,
                fechas_personalizadas=fechas_pers,
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self._cancelar_edicion_categoria()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _iniciar_edicion_categoria(self) -> None:
        if self._id_categoria_seleccionada() is None:
            return
        self._cargar_categoria_seleccionada()
        self.categoria_nombre.setFocus()
        self.categoria_nombre.selectAll()

    def _cancelar_edicion_categoria(self) -> None:
        self.tabla_categorias.clearSelection()
        self.tabla_categorias.setCurrentCell(-1, -1)
        self.categoria_plantilla.setCurrentIndex(0)
        self.categoria_nombre.clear()
        self.categoria_presupuesto.limpiar_monto()
        self.categoria_recurrencia.limpiar()
        self.etiqueta_modo_categoria.setText("Modo: Crear nueva categoría")

    def _id_categoria_seleccionada(self) -> int | None:
        fila = self.tabla_categorias.currentRow()
        if fila < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona una categoría de la tabla.")
            return None
        return int(self.tabla_categorias.item(fila, 0).text())

    def _guardar_categoria(self) -> None:
        id_categoria = self._id_categoria_seleccionada()
        if id_categoria is None:
            return
        try:
            frec, dia, mes, fechas_pers = self.categoria_recurrencia.obtener_programacion()
            codigo_moneda = (
                str(self.categoria_moneda.currentData() or self.categoria_moneda.currentText())
                .strip()
                .upper()
                or None
            )
            self.servicio_finanzas.editar_categoria(
                id_categoria,
                self.categoria_nombre.text(),
                str(self.categoria_flujo.currentData()),
                str(self.categoria_ambito.currentData()),
                self._valor_grupo_categoria(),
                self.categoria_presupuesto.texto_canonico(),
                dia,
                codigo_moneda=codigo_moneda,
                frecuencia_recurrencia=frec,
                mes_recurrencia=mes,
                fechas_personalizadas=fechas_pers,
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _eliminar_categoria(self) -> None:
        id_categoria = self._id_categoria_seleccionada()
        if id_categoria is None:
            return
        try:
            self.servicio_finanzas.eliminar_categoria(id_categoria)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self._cancelar_edicion_categoria()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _cargar_categoria_seleccionada(self) -> None:
        fila = self.tabla_categorias.currentRow()
        if fila < 0 or self.tabla_categorias.item(fila, 0) is None:
            return
        meta = self.tabla_categorias.item(fila, 0).data(Qt.ItemDataRole.UserRole)
        if not isinstance(meta, tuple) or len(meta) < 7:
            return
        flujo_val, ambito_val, grupo_val, moneda_val, frec_val, dia_val, mes_val = meta[:7]
        fechas_pers_val = str(meta[7]) if len(meta) >= 8 else ""
        self.categoria_nombre.setText(self.tabla_categorias.item(fila, 1).text())
        idx_flujo = self.categoria_flujo.findData(flujo_val)
        if idx_flujo >= 0:
            self.categoria_flujo.setCurrentIndex(idx_flujo)
        idx_amb = self.categoria_ambito.findData(ambito_val)
        if idx_amb >= 0:
            self.categoria_ambito.setCurrentIndex(idx_amb)
        idx_grp = self.categoria_grupo.findData(grupo_val)
        if idx_grp >= 0:
            self.categoria_grupo.setCurrentIndex(idx_grp)
        else:
            self.categoria_grupo.setCurrentText(str(grupo_val))
        idx_mon = self.categoria_moneda.findData(moneda_val)
        if idx_mon >= 0:
            self.categoria_moneda.setCurrentIndex(idx_mon)
        else:
            self.categoria_moneda.setCurrentText(str(moneda_val))
        self.categoria_presupuesto.establecer_valor(self.tabla_categorias.item(fila, 6).text())
        self.categoria_recurrencia.establecer_recurrencia(
            str(frec_val),
            int(dia_val) or None,
            int(mes_val) or None,
            fechas_pers_val,
        )
        self.etiqueta_modo_categoria.setText(
            f"✎ Editando categoría: {self.tabla_categorias.item(fila, 1).text()}"
        )

    def _actualizar_resumen_impuestos(
        self,
        ambito: str | None,
        simbolo_princ: str,
    ) -> None:
        hoy = date.today()
        impuestos = self.servicio_finanzas.calcular_saldo_impuestos(hoy.year, hoy.month, ambito)
        self.etiqueta_impuestos.setText(
            f"Balance de impuestos del mes ({hoy.month:02d}/{hoy.year}): "
            f"cobrado {formatear_dinero(impuestos['impuesto_cobrado'], simbolo_princ)} · "
            f"pagado {formatear_dinero(impuestos['impuesto_pagado'], simbolo_princ)} · "
            f"saldo {formatear_dinero(impuestos['saldo_impuesto'], simbolo_princ)}"
        )

    def _poblar_monedas_y_selectores(self) -> None:
        self.cuenta_moneda.clear()
        self.categoria_moneda.clear()
        self.tabla_monedas.setRowCount(0)
        for moneda in self.servicio_finanzas.listar_monedas():
            codigo = str(moneda["codigo"])
            etiqueta = f"{codigo} ({moneda['simbolo']})"
            self.cuenta_moneda.addItem(etiqueta, codigo)
            self.categoria_moneda.addItem(etiqueta, codigo)
            indice = self.tabla_monedas.rowCount()
            self.tabla_monedas.insertRow(indice)
            valores = (
                codigo,
                str(moneda["nombre"]),
                str(moneda["simbolo"]),
                str(moneda["tasa_referencia"]),
                "Sí" if moneda["es_principal"] else "No",
            )
            for columna, texto in enumerate(valores):
                self.tabla_monedas.setItem(indice, columna, QTableWidgetItem(texto))

    def _poblar_tabla_cuentas(
        self,
        ambito: str | None,
        dec: int,
        mapa_monedas: dict[str, dict[str, object]],
    ) -> None:
        self.tabla_cuentas.setRowCount(0)
        for fila in self.servicio_finanzas.obtener_saldos_cuentas(ambito):
            indice = self.tabla_cuentas.rowCount()
            self.tabla_cuentas.insertRow(indice)
            valores = (
                str(fila["id"]),
                str(fila["nombre"]),
                ETIQUETAS_TIPO_CUENTA.get(str(fila["tipo"]), str(fila["tipo"])),
                str(fila["ambito"]).capitalize(),
                str(fila["codigo_moneda"]),
                formatear_monto_contable(fila["saldo_inicial"], dec),
                formatear_dinero_mapa(
                    fila["saldo_actual"], str(fila["codigo_moneda"]), mapa_monedas
                ),
                "Activa" if fila["activa"] else "Inactiva",
            )
            for columna, texto in enumerate(valores):
                self.tabla_cuentas.setItem(indice, columna, QTableWidgetItem(texto))

    def _poblar_tabla_categorias(
        self,
        ambito: str | None,
        dec: int,
        codigo_princ: str,
    ) -> None:
        self.tabla_categorias.setRowCount(0)
        for categoria in self.servicio_finanzas.listar_categorias(ambito=ambito):
            indice = self.tabla_categorias.rowCount()
            self.tabla_categorias.insertRow(indice)
            flujo_raw = str(categoria["flujo"])
            ambito_raw = str(categoria["ambito"])
            grupo_raw = str(categoria["grupo_presupuesto"])
            moneda_raw = str(categoria["codigo_moneda"] or codigo_princ).strip().upper()
            frec_raw = str(categoria["frecuencia_recurrencia"] or "ninguna")
            dia_raw = int(categoria["dia_vencimiento"] or 0)
            mes_raw = int(categoria["mes_recurrencia"] or 0)
            fechas_raw = str(categoria["fechas_personalizadas"] or "")
            valores = (
                str(categoria["id"]),
                str(categoria["nombre"]),
                ETIQUETAS_FLUJO.get(flujo_raw, flujo_raw.capitalize()),
                ambito_raw.capitalize(),
                ETIQUETAS_GRUPO.get(grupo_raw, grupo_raw.capitalize()),
                moneda_raw,
                formatear_monto_contable(categoria["presupuesto_mensual"], dec),
                describir_recurrencia_categoria(frec_raw, dia_raw or None, mes_raw or None, fechas_raw),
            )
            for columna, texto in enumerate(valores):
                item = QTableWidgetItem(texto)
                if columna == 0:
                    item.setData(
                        Qt.ItemDataRole.UserRole,
                        (flujo_raw, ambito_raw, grupo_raw, moneda_raw, frec_raw, dia_raw, mes_raw, fechas_raw),
                    )
                self.tabla_categorias.setItem(indice, columna, item)

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = ambito
        if ambito in ("personal", "negocio"):
            idx = self.cuenta_ambito.findData(ambito)
            if idx >= 0:
                self.cuenta_ambito.setCurrentIndex(idx)
                self.categoria_ambito.setCurrentIndex(idx)

        principal = self.servicio_finanzas.obtener_moneda_principal()
        self._actualizar_resumen_impuestos(ambito, str(principal["simbolo"]))

        dec = obtener_decimales_monto_ui()
        self.cuenta_saldo_inicial.actualizar_decimales(dec)
        self.categoria_presupuesto.actualizar_decimales(dec)

        mapa_monedas = self.servicio_finanzas.obtener_mapa_monedas()
        self._poblar_monedas_y_selectores()
        self._poblar_tabla_cuentas(ambito, dec, mapa_monedas)
        self._poblar_tabla_categorias(ambito, dec, str(principal["codigo"]).upper())


__all__ = ["VistaCuentasCategorias"]
