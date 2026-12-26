"""Administración de monedas libres, cuentas, impuestos y categorías con vencimientos."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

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
)


class VistaCuentasCategorias(QWidget):
    """CRUD completo de monedas libres, cuentas (con saldo editable), impuestos y categorías."""

    cambio_registrado = Signal()

    def __init__(self, servicio_finanzas, gestor_ajustes=None) -> None:
        super().__init__()
        self.servicio_finanzas = servicio_finanzas
        self.gestor_ajustes = gestor_ajustes
        self._ambito: str | None = None
        self._construir_interfaz()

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

    def _cargar_moneda_seleccionada(self) -> None:
        fila = self.tabla_monedas.currentRow()
        if fila < 0:
            return
        self.moneda_codigo.setText(self.tabla_monedas.item(fila, 0).text())
        self.moneda_nombre.setText(self.tabla_monedas.item(fila, 1).text())
        self.moneda_simbolo.setText(self.tabla_monedas.item(fila, 2).text())
        self.moneda_tasa.setText(self.tabla_monedas.item(fila, 3).text())
        self.moneda_principal.setChecked(self.tabla_monedas.item(fila, 4).text() == "Sí")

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
        self.cuenta_saldo_inicial = QLineEdit("0.00")
        self.cuenta_activa = QCheckBox("Cuenta activa")
        self.cuenta_activa.setChecked(True)
        formulario.addRow("Nombre", self.cuenta_nombre)
        formulario.addRow("Tipo", self.cuenta_tipo)
        formulario.addRow("Ámbito", self.cuenta_ambito)
        formulario.addRow("Divisa", self.cuenta_moneda)
        formulario.addRow("Saldo inicial", self.cuenta_saldo_inicial)
        formulario.addRow("", self.cuenta_activa)
        lay_sup.addLayout(formulario)

        fila = QHBoxLayout()
        self.boton_cuenta_agregar = QPushButton("Crear cuenta")
        self.boton_cuenta_guardar = QPushButton("Guardar cambios")
        self.boton_cuenta_activar = QPushButton("Activar / desactivar")
        self.boton_cuenta_eliminar = QPushButton("Eliminar cuenta")
        self.boton_cuenta_agregar.clicked.connect(self._crear_cuenta)
        self.boton_cuenta_guardar.clicked.connect(self._guardar_cuenta)
        self.boton_cuenta_activar.clicked.connect(self._alternar_cuenta)
        self.boton_cuenta_eliminar.clicked.connect(self._eliminar_cuenta)
        fila.addStretch(1)
        for boton in (
            self.boton_cuenta_eliminar,
            self.boton_cuenta_activar,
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
        divisor.addWidget(superior)
        divisor.addWidget(self.tabla_cuentas)
        return divisor

    def _crear_cuenta(self) -> None:
        codigo_moneda = str(self.cuenta_moneda.currentData() or self.cuenta_moneda.currentText()).strip().upper() or None
        try:
            self.servicio_finanzas.agregar_cuenta(
                self.cuenta_nombre.text(),
                str(self.cuenta_tipo.currentData()),
                str(self.cuenta_ambito.currentData()),
                codigo_moneda,
                self.cuenta_saldo_inicial.text().strip() or "0.00",
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.cuenta_nombre.clear()
        self.cuenta_saldo_inicial.setText("0.00")
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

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
                saldo_inicial=self.cuenta_saldo_inicial.text().strip() or "0.00",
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
        self.cuenta_saldo_inicial.setText(self.tabla_cuentas.item(fila, 5).text())
        self.cuenta_activa.setChecked(self.tabla_cuentas.item(fila, 7).text() == "Activa")

    # ------------------------------------------------------------------
    # Categorías
    # ------------------------------------------------------------------
    def _construir_panel_categorias(self) -> QWidget:
        divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "cuentas_divisor_categorias",
            [220, 310],
        )
        superior = QWidget()
        lay_sup = QVBoxLayout(superior)
        formulario = QFormLayout()
        self.categoria_nombre = QLineEdit()
        self.categoria_flujo = QComboBox()
        for valor, texto in OPCIONES_FLUJO_CATEGORIA:
            self.categoria_flujo.addItem(texto, valor)
        self.categoria_ambito = QComboBox()
        self.categoria_ambito.addItem("Personal", "personal")
        self.categoria_ambito.addItem("Negocio", "negocio")
        self.categoria_grupo = QComboBox()
        for valor, texto in OPCIONES_GRUPO_PRESUPUESTO:
            self.categoria_grupo.addItem(texto, valor)
        self.categoria_presupuesto = QLineEdit("0.00")
        self.categoria_dia = QSpinBox()
        self.categoria_dia.setRange(0, 31)
        self.categoria_dia.setSpecialValueText("Sin vencimiento")
        formulario.addRow("Nombre", self.categoria_nombre)
        formulario.addRow("Flujo", self.categoria_flujo)
        formulario.addRow("Ámbito", self.categoria_ambito)
        formulario.addRow("Grupo de presupuesto", self.categoria_grupo)
        formulario.addRow("Presupuesto mensual", self.categoria_presupuesto)
        formulario.addRow("Día de vencimiento (pago fijo)", self.categoria_dia)
        lay_sup.addLayout(formulario)

        fila = QHBoxLayout()
        self.boton_categoria_agregar = QPushButton("Crear categoría")
        self.boton_categoria_guardar = QPushButton("Guardar cambios")
        self.boton_categoria_eliminar = QPushButton("Eliminar categoría")
        self.boton_categoria_agregar.clicked.connect(self._crear_categoria)
        self.boton_categoria_guardar.clicked.connect(self._guardar_categoria)
        self.boton_categoria_eliminar.clicked.connect(self._eliminar_categoria)
        fila.addStretch(1)
        for boton in (
            self.boton_categoria_eliminar,
            self.boton_categoria_guardar,
            self.boton_categoria_agregar,
        ):
            fila.addWidget(boton)
        lay_sup.addLayout(fila)

        self.tabla_categorias = crear_tabla_sola_seleccion(
            ["ID", "Nombre", "Flujo", "Ámbito", "Grupo", "Presupuesto mensual", "Día de vencimiento"]
        )
        self.tabla_categorias.setColumnHidden(0, True)
        self.tabla_categorias.itemSelectionChanged.connect(self._cargar_categoria_seleccionada)
        divisor.addWidget(superior)
        divisor.addWidget(self.tabla_categorias)
        return divisor

    def _crear_categoria(self) -> None:
        try:
            self.servicio_finanzas.agregar_categoria(
                self.categoria_nombre.text(),
                str(self.categoria_flujo.currentData()),
                str(self.categoria_ambito.currentData()),
                str(self.categoria_grupo.currentData()),
                self.categoria_presupuesto.text().strip() or "0.00",
                self.categoria_dia.value() or None,
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.categoria_nombre.clear()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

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
            self.servicio_finanzas.editar_categoria(
                id_categoria,
                self.categoria_nombre.text(),
                str(self.categoria_flujo.currentData()),
                str(self.categoria_ambito.currentData()),
                str(self.categoria_grupo.currentData()),
                self.categoria_presupuesto.text().strip() or "0.00",
                self.categoria_dia.value() or None,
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
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _cargar_categoria_seleccionada(self) -> None:
        fila = self.tabla_categorias.currentRow()
        if fila < 0:
            return
        self.categoria_nombre.setText(self.tabla_categorias.item(fila, 1).text())
        for selector, columna in (
            (self.categoria_flujo, 2),
            (self.categoria_grupo, 4),
        ):
            texto = self.tabla_categorias.item(fila, columna).text()
            for indice in range(selector.count()):
                if selector.itemText(indice) == texto:
                    selector.setCurrentIndex(indice)
                    break
        self.categoria_ambito.setCurrentIndex(
            0 if self.tabla_categorias.item(fila, 3).text() == "Personal" else 1
        )
        self.categoria_presupuesto.setText(self.tabla_categorias.item(fila, 5).text())
        dia_texto = self.tabla_categorias.item(fila, 6).text()
        self.categoria_dia.setValue(int(dia_texto) if dia_texto.isdigit() else 0)

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = ambito
        if ambito in ("personal", "negocio"):
            idx = self.cuenta_ambito.findData(ambito)
            if idx >= 0:
                self.cuenta_ambito.setCurrentIndex(idx)
                self.categoria_ambito.setCurrentIndex(idx)

        hoy = date.today()
        principal = self.servicio_finanzas.obtener_moneda_principal()
        simbolo_princ = str(principal["simbolo"])
        impuestos = self.servicio_finanzas.calcular_balance_impuestos(hoy.year, hoy.month, ambito)
        self.etiqueta_impuestos.setText(
            f"Balance de impuestos del mes ({hoy.month:02d}/{hoy.year}): "
            f"cobrado {formatear_dinero(impuestos['impuesto_cobrado'], simbolo_princ)} · "
            f"pagado {formatear_dinero(impuestos['impuesto_pagado'], simbolo_princ)} · "
            f"saldo {formatear_dinero(impuestos['saldo_impuesto'], simbolo_princ)}"
        )

        mapa_monedas = self.servicio_finanzas.obtener_mapa_monedas()
        self.cuenta_moneda.clear()
        self.tabla_monedas.setRowCount(0)
        for moneda in self.servicio_finanzas.listar_monedas():
            codigo = str(moneda["codigo"])
            self.cuenta_moneda.addItem(f"{codigo} ({moneda['simbolo']})", codigo)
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
                str(fila["saldo_inicial"]),
                formatear_dinero_mapa(
                    fila["saldo_actual"], str(fila["codigo_moneda"]), mapa_monedas
                ),
                "Activa" if fila["activa"] else "Inactiva",
            )
            for columna, texto in enumerate(valores):
                self.tabla_cuentas.setItem(indice, columna, QTableWidgetItem(texto))

        self.tabla_categorias.setRowCount(0)
        for categoria in self.servicio_finanzas.listar_categorias(ambito=ambito):
            indice = self.tabla_categorias.rowCount()
            self.tabla_categorias.insertRow(indice)
            valores = (
                str(categoria["id"]),
                str(categoria["nombre"]),
                ETIQUETAS_FLUJO.get(str(categoria["flujo"]), str(categoria["flujo"])),
                str(categoria["ambito"]).capitalize(),
                ETIQUETAS_GRUPO.get(str(categoria["grupo_presupuesto"]), str(categoria["grupo_presupuesto"])),
                str(categoria["presupuesto_mensual"]),
                str(categoria["dia_vencimiento"] or ""),
            )
            for columna, texto in enumerate(valores):
                self.tabla_categorias.setItem(indice, columna, QTableWidgetItem(texto))


__all__ = ["VistaCuentasCategorias"]
