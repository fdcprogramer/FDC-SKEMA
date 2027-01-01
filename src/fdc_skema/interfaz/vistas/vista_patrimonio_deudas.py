"""Metas de ahorro, deudas (Avalancha vs. Bola de Nieve vs. Pago Mínimo) y patrimonio consolidado."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.componentes.selector_recurrencia import SelectorRecurrenciaCategoria
from fdc_skema.interfaz.vistas._ayudantes import (
    ETIQUETAS_NATURALEZA,
    OPCIONES_NATURALEZA,
    crear_divisor_vista,
    crear_tabla_sola_seleccion,
    fecha_actual_iso,
    fecha_corta,
    formatear_dinero,
    formatear_dinero_mapa,
    obtener_decimales_monto_ui,
    VistaPanelFinancieroBase,
)
from fdc_skema.nucleo.base_datos import convertir_a_decimal, formatear_monto_contable
from fdc_skema.nucleo.catalogo_monedas import describir_recurrencia_categoria


class VistaPatrimonioDeudas(VistaPanelFinancieroBase):
    """Metas con progreso real, simulador de deudas y patrimonio consolidado."""

    def _construir_interfaz(self) -> None:
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(10, 10, 10, 10)
        self.pestanas = QTabWidget()
        diseno.addWidget(self.pestanas)
        self.pestanas.addTab(self._construir_panel_metas(), "Metas de ahorro")
        self.pestanas.addTab(self._construir_panel_deudas(), "Deudas")
        self.pestanas.addTab(self._construir_panel_patrimonio(), "Patrimonio")

    def _selector_ambito(self) -> QComboBox:
        selector = QComboBox()
        selector.addItem("Personal", "personal")
        selector.addItem("Negocio", "negocio")
        return selector

    # ------------------------------------------------------------------
    # Metas de ahorro
    # ------------------------------------------------------------------
    def _construir_panel_metas(self) -> QWidget:
        divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "patrimonio_divisor_metas",
            [200, 340],
        )
        superior = QWidget()
        lay_sup = QVBoxLayout(superior)
        formulario = QFormLayout()
        self.meta_nombre = QLineEdit()
        self.meta_objetivo = CampoMontoContable(decimales=obtener_decimales_monto_ui())
        self.meta_fecha = QLineEdit()
        self.meta_fecha.setPlaceholderText("AAAA-MM-DD (opcional)")
        self.meta_cuenta = QComboBox()
        self.meta_moneda = QComboBox()
        formulario.addRow("Nombre", self.meta_nombre)
        formulario.addRow("Monto objetivo", self.meta_objetivo)
        formulario.addRow("Fecha meta", self.meta_fecha)
        formulario.addRow("Cuenta asociada", self.meta_cuenta)
        formulario.addRow("Divisa", self.meta_moneda)
        lay_sup.addLayout(formulario)

        fila = QHBoxLayout()
        self.boton_meta_agregar = QPushButton("Crear meta")
        self.boton_meta_guardar = QPushButton("Guardar cambios")
        self.boton_meta_abonar = QPushButton("Registrar abono")
        self.boton_meta_eliminar = QPushButton("Eliminar meta")
        self.boton_meta_agregar.clicked.connect(self._crear_meta)
        self.boton_meta_guardar.clicked.connect(self._guardar_meta)
        self.boton_meta_abonar.clicked.connect(self._abonar_meta)
        self.boton_meta_eliminar.clicked.connect(self._eliminar_meta)
        fila.addStretch(1)
        for boton in (
            self.boton_meta_eliminar,
            self.boton_meta_abonar,
            self.boton_meta_guardar,
            self.boton_meta_agregar,
        ):
            fila.addWidget(boton)
        lay_sup.addLayout(fila)

        inferior = QWidget()
        lay_inf = QVBoxLayout(inferior)
        lay_inf.setContentsMargins(0, 0, 0, 0)
        self.tabla_metas = crear_tabla_sola_seleccion(
            ["ID", "Nombre", "Objetivo", "Acumulado", "Divisa", "Fecha meta", "Cuenta"]
        )
        self.tabla_metas.setColumnHidden(0, True)
        self.tabla_metas.itemSelectionChanged.connect(self._cargar_meta_seleccionada)
        lay_inf.addWidget(self.tabla_metas, 1)

        self.barra_meta = QProgressBar()
        self.barra_meta.setRange(0, 100)
        self.barra_meta.setFormat("Progreso de la meta seleccionada: %p%")
        lay_inf.addWidget(self.barra_meta)
        self.etiqueta_detalle_meta = QLabel("")
        lay_inf.addWidget(self.etiqueta_detalle_meta)

        divisor.addWidget(superior)
        divisor.addWidget(inferior)
        return divisor

    def _datos_meta(self) -> dict[str, object]:
        codigo_moneda = str(self.meta_moneda.currentData() or self.meta_moneda.currentText()).strip().upper() or None
        return {
            "nombre": self.meta_nombre.text().strip(),
            "monto_objetivo": self.meta_objetivo.texto_canonico(),
            "fecha_meta": self.meta_fecha.text().strip(),
            "id_cuenta": self.meta_cuenta.currentData(),
            "ambito": self._ambito or "personal",
            "codigo_moneda": codigo_moneda,
        }

    def _crear_meta(self) -> None:
        try:
            self.servicio_finanzas.agregar_meta(**self._datos_meta())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.meta_nombre.clear()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _id_meta_seleccionada(self) -> int | None:
        fila = self.tabla_metas.currentRow()
        if fila < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona una meta de la tabla.")
            return None
        return int(self.tabla_metas.item(fila, 0).text())

    def _guardar_meta(self) -> None:
        id_meta = self._id_meta_seleccionada()
        if id_meta is None:
            return
        try:
            self.servicio_finanzas.editar_meta(id_meta, **self._datos_meta())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _abonar_meta(self) -> None:
        id_meta = self._id_meta_seleccionada()
        if id_meta is None:
            return
        texto, aceptado = QInputDialog.getText(
            self, "Registrar abono", "Monto del abono a la meta:"
        )
        if not aceptado or not texto.strip():
            return
        try:
            self.servicio_finanzas.aportar_a_meta(id_meta, texto.strip())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _eliminar_meta(self) -> None:
        id_meta = self._id_meta_seleccionada()
        if id_meta is None:
            return
        try:
            self.servicio_finanzas.eliminar_meta(id_meta)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _cargar_meta_seleccionada(self) -> None:
        fila = self.tabla_metas.currentRow()
        if fila < 0:
            return
        id_meta = int(self.tabla_metas.item(fila, 0).text())
        self.meta_nombre.setText(self.tabla_metas.item(fila, 1).text())
        self.meta_objetivo.setText(self.tabla_metas.item(fila, 2).text())
        idx_mon = self.meta_moneda.findData(self.tabla_metas.item(fila, 4).text())
        if idx_mon >= 0:
            self.meta_moneda.setCurrentIndex(idx_mon)
        self.meta_fecha.setText(self.tabla_metas.item(fila, 5).text())
        try:
            progreso = self.servicio_finanzas.calcular_progreso_meta(id_meta)
            mapa = self.servicio_finanzas.obtener_mapa_monedas()
            cod = str(progreso["codigo_moneda"])
            self.barra_meta.setValue(min(100, int(progreso["porcentaje"])))
            detalle = (
                f"Avance: {progreso['porcentaje']}% · "
                f"Faltante: {formatear_dinero_mapa(progreso['faltante'], cod, mapa)}"
            )
            if progreso["meses_restantes"] is not None:
                detalle += (
                    f" · Meses restantes: {progreso['meses_restantes']} · "
                    f"Ahorro mensual requerido: {formatear_dinero_mapa(progreso['ahorro_mensual_requerido'], cod, mapa)}"
                )
            self.etiqueta_detalle_meta.setText(detalle)
        except ValueError:
            self.etiqueta_detalle_meta.clear()

    # ------------------------------------------------------------------
    # Deudas y comparador de estrategias
    # ------------------------------------------------------------------
    def _construir_panel_deudas(self) -> QWidget:
        divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "patrimonio_divisor_deudas",
            [230, 340],
        )
        superior = QWidget()
        lay_sup = QVBoxLayout(superior)
        formulario = QFormLayout()
        dec = obtener_decimales_monto_ui()
        self.deuda_nombre = QLineEdit()
        self.deuda_saldo = CampoMontoContable(decimales=dec)
        self.deuda_tasa = CampoMontoContable(decimales=dec)
        self.deuda_minimo = CampoMontoContable(decimales=dec)
        self.deuda_ambito = self._selector_ambito()
        self.deuda_programacion = SelectorRecurrenciaCategoria()
        self.deuda_programacion.establecer_proveedor_monto_referencia(
            lambda: self.deuda_saldo.valor_decimal()
        )
        self.deuda_moneda = QComboBox()
        formulario.addRow("Nombre", self.deuda_nombre)
        formulario.addRow("Saldo pendiente", self.deuda_saldo)
        formulario.addRow("Tasa de interés anual (%)", self.deuda_tasa)
        formulario.addRow("Pago mínimo mensual", self.deuda_minimo)
        formulario.addRow("Ámbito", self.deuda_ambito)
        formulario.addRow("Agendamiento / Cuotas", self.deuda_programacion)
        formulario.addRow("Divisa", self.deuda_moneda)
        lay_sup.addLayout(formulario)

        fila = QHBoxLayout()
        self.boton_deuda_agregar = QPushButton("Crear deuda")
        self.boton_deuda_guardar = QPushButton("Guardar cambios")
        self.boton_deuda_simular = QPushButton("Amortizar seleccionada")
        self.boton_deuda_eliminar = QPushButton("Eliminar deuda")
        self.boton_deuda_agregar.clicked.connect(self._crear_deuda)
        self.boton_deuda_guardar.clicked.connect(self._guardar_deuda)
        self.boton_deuda_simular.clicked.connect(self._simular_deuda_seleccionada)
        self.boton_deuda_eliminar.clicked.connect(self._eliminar_deuda)
        fila.addStretch(1)
        for boton in (
            self.boton_deuda_eliminar,
            self.boton_deuda_simular,
            self.boton_deuda_guardar,
            self.boton_deuda_agregar,
        ):
            fila.addWidget(boton)
        lay_sup.addLayout(fila)

        inferior = QWidget()
        lay_inf = QVBoxLayout(inferior)
        lay_inf.setContentsMargins(0, 0, 0, 0)
        self.tabla_deudas = crear_tabla_sola_seleccion(
            [
                "ID",
                "Nombre",
                "Saldo pendiente",
                "Tasa anual (%)",
                "Mínimo mensual",
                "Ámbito",
                "Divisa",
                "Agendamiento / Cuotas",
            ]
        )
        self.tabla_deudas.setColumnHidden(0, True)
        self.tabla_deudas.itemSelectionChanged.connect(self._cargar_deuda_seleccionada)
        lay_inf.addWidget(self.tabla_deudas, 1)

        grupo_comparador = QGroupBox("Comparador: Pago Mínimo vs. Avalancha vs. Bola de Nieve")
        lay_comp = QVBoxLayout(grupo_comparador)
        fila_comparador = QHBoxLayout()
        fila_comparador.addWidget(QLabel("Aporte extra mensual:"))
        self.campo_aporte_extra = CampoMontoContable(decimales=dec)
        fila_comparador.addWidget(self.campo_aporte_extra)
        self.boton_comparar = QPushButton("Comparar estrategias")
        self.boton_comparar.clicked.connect(self._comparar_estrategias)
        fila_comparador.addWidget(self.boton_comparar)
        lay_comp.addLayout(fila_comparador)
        self.etiqueta_comparacion = QLabel(
            "Ingresa un aporte extra y compara meses e intereses totales."
        )
        self.etiqueta_comparacion.setWordWrap(True)
        lay_comp.addWidget(self.etiqueta_comparacion)
        lay_inf.addWidget(grupo_comparador)

        divisor.addWidget(superior)
        divisor.addWidget(inferior)
        return divisor

    def _datos_deuda(self) -> dict[str, object]:
        frec, dia, mes, fechas_pers = self.deuda_programacion.obtener_programacion()
        codigo_moneda = str(self.deuda_moneda.currentData() or self.deuda_moneda.currentText()).strip().upper() or None
        return {
            "nombre": self.deuda_nombre.text().strip(),
            "saldo_pendiente": self.deuda_saldo.texto_canonico(),
            "tasa_interes_anual": self.deuda_tasa.texto_canonico(),
            "pago_minimo_mensual": self.deuda_minimo.texto_canonico(),
            "ambito": str(self.deuda_ambito.currentData()),
            "dia_corte": dia,
            "codigo_moneda": codigo_moneda,
            "frecuencia_recurrencia": frec,
            "mes_recurrencia": mes,
            "fechas_personalizadas": fechas_pers,
        }

    def _crear_deuda(self) -> None:
        try:
            self.servicio_finanzas.agregar_deuda(**self._datos_deuda())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.deuda_nombre.clear()
        self.deuda_programacion.limpiar()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _id_deuda_seleccionada(self) -> int | None:
        fila = self.tabla_deudas.currentRow()
        if fila < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona una deuda de la tabla.")
            return None
        return int(self.tabla_deudas.item(fila, 0).text())

    def _guardar_deuda(self) -> None:
        id_deuda = self._id_deuda_seleccionada()
        if id_deuda is None:
            return
        try:
            self.servicio_finanzas.editar_deuda(id_deuda, **self._datos_deuda())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _simular_deuda_seleccionada(self) -> None:
        id_deuda = self._id_deuda_seleccionada()
        if id_deuda is None:
            return
        extra = self.campo_aporte_extra.valor_decimal()
        try:
            tabla = self.servicio_finanzas.simular_amortizacion(id_deuda, extra)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        if not tabla:
            self.etiqueta_comparacion.setText("La deuda seleccionada ya tiene saldo cero.")
            return
        total_int = sum((fila["interes"] for fila in tabla), convertir_a_decimal("0.00"))
        simbolo = str(self.servicio_finanzas.obtener_moneda_principal()["simbolo"])
        self.etiqueta_comparacion.setText(
            f"Amortización de la deuda seleccionada: {len(tabla)} meses · "
            f"Intereses totales estimados: {formatear_dinero(total_int, simbolo)}."
        )

    def _eliminar_deuda(self) -> None:
        id_deuda = self._id_deuda_seleccionada()
        if id_deuda is None:
            return
        try:
            self.servicio_finanzas.eliminar_deuda(id_deuda)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _cargar_deuda_seleccionada(self) -> None:
        fila = self.tabla_deudas.currentRow()
        if fila < 0:
            return
        self.deuda_nombre.setText(self.tabla_deudas.item(fila, 1).text())
        self.deuda_saldo.establecer_valor(self.tabla_deudas.item(fila, 2).text())
        self.deuda_tasa.establecer_valor(self.tabla_deudas.item(fila, 3).text())
        self.deuda_minimo.establecer_valor(self.tabla_deudas.item(fila, 4).text())
        self.deuda_ambito.setCurrentIndex(
            0 if self.tabla_deudas.item(fila, 5).text() == "Personal" else 1
        )
        indice_moneda = self.deuda_moneda.findData(self.tabla_deudas.item(fila, 6).text())
        if indice_moneda >= 0:
            self.deuda_moneda.setCurrentIndex(indice_moneda)
        registros = self.servicio_finanzas.listar_deudas()
        registro = next(
            (d for d in registros if int(d["id"]) == int(self.tabla_deudas.item(fila, 0).text())),
            None,
        )
        if registro is not None:
            self.deuda_programacion.establecer_recurrencia(
                str(registro["frecuencia_recurrencia"] or "ninguna"),
                int(registro["dia_corte"]) if registro["dia_corte"] else None,
                int(registro["mes_recurrencia"]) if registro["mes_recurrencia"] else None,
                str(registro["fechas_personalizadas"] or ""),
            )
        else:
            self.deuda_programacion.limpiar()

    def _comparar_estrategias(self) -> None:
        aporte = self.campo_aporte_extra.valor_decimal()
        plan = self.servicio_finanzas.calcular_plan_deudas(aporte, ambito=self._ambito)
        simbolo = str(self.servicio_finanzas.obtener_moneda_principal()["simbolo"])
        minimo = plan["pago_minimo"]
        avalancha = plan["avalancha"]
        nieve = plan["bola_de_nieve"]
        texto = (
            f"Pago Mínimo: {minimo['meses']} meses ({formatear_dinero(minimo['intereses'], simbolo)}) · "
            f"Avalancha: {avalancha['meses']} meses ({formatear_dinero(avalancha['intereses'], simbolo)}) · "
            f"Bola de Nieve: {nieve['meses']} meses ({formatear_dinero(nieve['intereses'], simbolo)})"
        )
        if minimo.get("advertencia"):
            texto += f"\nAdvertencia: {minimo['advertencia']}"
        self.etiqueta_comparacion.setText(texto)

    # ------------------------------------------------------------------
    # Patrimonio consolidado
    # ------------------------------------------------------------------
    def _construir_panel_patrimonio(self) -> QWidget:
        divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "patrimonio_divisor_elementos",
            [220, 340],
        )
        superior = QWidget()
        lay_sup = QVBoxLayout(superior)
        formulario = QFormLayout()
        self.patrimonio_nombre = QLineEdit()
        self.patrimonio_naturaleza = QComboBox()
        for valor, texto in OPCIONES_NATURALEZA:
            self.patrimonio_naturaleza.addItem(texto, valor)
        self.patrimonio_valor = CampoMontoContable(decimales=obtener_decimales_monto_ui())
        self.patrimonio_ambito = self._selector_ambito()
        self.patrimonio_moneda = QComboBox()
        self.patrimonio_fecha = QLineEdit(fecha_actual_iso())
        formulario.addRow("Nombre", self.patrimonio_nombre)
        formulario.addRow("Naturaleza", self.patrimonio_naturaleza)
        formulario.addRow("Valor estimado", self.patrimonio_valor)
        formulario.addRow("Ámbito", self.patrimonio_ambito)
        formulario.addRow("Divisa", self.patrimonio_moneda)
        formulario.addRow("Fecha de actualización", self.patrimonio_fecha)
        lay_sup.addLayout(formulario)

        fila = QHBoxLayout()
        self.boton_patrimonio_agregar = QPushButton("Crear elemento")
        self.boton_patrimonio_guardar = QPushButton("Guardar cambios")
        self.boton_patrimonio_eliminar = QPushButton("Eliminar elemento")
        self.boton_patrimonio_agregar.clicked.connect(self._crear_patrimonio)
        self.boton_patrimonio_guardar.clicked.connect(self._guardar_patrimonio)
        self.boton_patrimonio_eliminar.clicked.connect(self._eliminar_patrimonio)
        fila.addStretch(1)
        for boton in (
            self.boton_patrimonio_eliminar,
            self.boton_patrimonio_guardar,
            self.boton_patrimonio_agregar,
        ):
            fila.addWidget(boton)
        lay_sup.addLayout(fila)

        inferior = QWidget()
        lay_inf = QVBoxLayout(inferior)
        lay_inf.setContentsMargins(0, 0, 0, 0)
        self.tabla_patrimonio = crear_tabla_sola_seleccion(
            ["ID", "Nombre", "Naturaleza", "Valor estimado", "Ámbito", "Divisa", "Actualizado"]
        )
        self.tabla_patrimonio.setColumnHidden(0, True)
        self.tabla_patrimonio.itemSelectionChanged.connect(self._cargar_patrimonio_seleccionado)
        lay_inf.addWidget(self.tabla_patrimonio, 1)

        self.etiqueta_patrimonio_neto = QLabel("")
        self.etiqueta_patrimonio_neto.setWordWrap(True)
        self.etiqueta_patrimonio_neto.setStyleSheet("font-weight: 600;")
        lay_inf.addWidget(self.etiqueta_patrimonio_neto)

        divisor.addWidget(superior)
        divisor.addWidget(inferior)
        return divisor

    def _datos_patrimonio(self) -> dict[str, object]:
        codigo_moneda = str(self.patrimonio_moneda.currentData() or self.patrimonio_moneda.currentText()).strip().upper() or None
        return {
            "nombre": self.patrimonio_nombre.text().strip(),
            "naturaleza": str(self.patrimonio_naturaleza.currentData()),
            "valor_estimado": self.patrimonio_valor.texto_canonico(),
            "ambito": str(self.patrimonio_ambito.currentData()),
            "codigo_moneda": codigo_moneda,
            "fecha_actualizacion": self.patrimonio_fecha.text().strip() or fecha_actual_iso(),
        }

    def _crear_patrimonio(self) -> None:
        try:
            self.servicio_finanzas.agregar_elemento_patrimonio(**self._datos_patrimonio())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.patrimonio_nombre.clear()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _id_patrimonio_seleccionado(self) -> int | None:
        fila = self.tabla_patrimonio.currentRow()
        if fila < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona un elemento de la tabla.")
            return None
        return int(self.tabla_patrimonio.item(fila, 0).text())

    def _guardar_patrimonio(self) -> None:
        id_elemento = self._id_patrimonio_seleccionado()
        if id_elemento is None:
            return
        try:
            self.servicio_finanzas.editar_elemento_patrimonio(id_elemento, **self._datos_patrimonio())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _eliminar_patrimonio(self) -> None:
        id_elemento = self._id_patrimonio_seleccionado()
        if id_elemento is None:
            return
        try:
            self.servicio_finanzas.eliminar_elemento_patrimonio(id_elemento)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _cargar_patrimonio_seleccionado(self) -> None:
        fila = self.tabla_patrimonio.currentRow()
        if fila < 0:
            return
        self.patrimonio_nombre.setText(self.tabla_patrimonio.item(fila, 1).text())
        texto_naturaleza = self.tabla_patrimonio.item(fila, 2).text()
        for indice in range(self.patrimonio_naturaleza.count()):
            if self.patrimonio_naturaleza.itemText(indice) == texto_naturaleza:
                self.patrimonio_naturaleza.setCurrentIndex(indice)
                break
        self.patrimonio_valor.establecer_valor(self.tabla_patrimonio.item(fila, 3).text())
        self.patrimonio_ambito.setCurrentIndex(
            0 if self.tabla_patrimonio.item(fila, 4).text() == "Personal" else 1
        )
        indice_moneda = self.patrimonio_moneda.findData(self.tabla_patrimonio.item(fila, 5).text())
        if indice_moneda >= 0:
            self.patrimonio_moneda.setCurrentIndex(indice_moneda)
        registros = self.servicio_finanzas.listar_elementos_patrimonio()
        registro = next(
            (p for p in registros if int(p["id"]) == int(self.tabla_patrimonio.item(fila, 0).text())),
            None,
        )
        self.patrimonio_fecha.setText(
            str(registro["fecha_actualizacion"] or "") if registro else ""
        )

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = ambito
        dec = obtener_decimales_monto_ui()
        for campo in (
            self.meta_objetivo,
            self.deuda_saldo,
            self.deuda_tasa,
            self.deuda_minimo,
            self.campo_aporte_extra,
            self.patrimonio_valor,
        ):
            campo.actualizar_decimales(dec)
        if ambito in ("personal", "negocio"):
            idx = self.deuda_ambito.findData(ambito)
            if idx >= 0:
                self.deuda_ambito.setCurrentIndex(idx)
                self.patrimonio_ambito.setCurrentIndex(idx)

        seleccion_cuenta = self.meta_cuenta.currentData()
        self.meta_cuenta.clear()
        self.meta_cuenta.addItem("Sin cuenta asociada", None)
        for cuenta in self.servicio_finanzas.listar_cuentas(solo_activas=False):
            self.meta_cuenta.addItem(str(cuenta["nombre"]), int(cuenta["id"]))
        if seleccion_cuenta is not None:
            indice = self.meta_cuenta.findData(seleccion_cuenta)
            if indice >= 0:
                self.meta_cuenta.setCurrentIndex(indice)

        monedas = self.servicio_finanzas.listar_monedas()
        for selector in (self.meta_moneda, self.deuda_moneda, self.patrimonio_moneda):
            seleccion = selector.currentData()
            selector.clear()
            for moneda in monedas:
                codigo = str(moneda["codigo"])
                selector.addItem(f"{codigo} ({moneda['simbolo']})", codigo)
            if seleccion is not None:
                indice = selector.findData(seleccion)
                if indice >= 0:
                    selector.setCurrentIndex(indice)

        cuentas_por_id = {
            int(c["id"]): str(c["nombre"])
            for c in self.servicio_finanzas.listar_cuentas(solo_activas=False)
        }
        self.tabla_metas.setRowCount(0)
        for meta in self.servicio_finanzas.listar_metas(ambito=ambito):
            indice = self.tabla_metas.rowCount()
            self.tabla_metas.insertRow(indice)
            valores = (
                str(meta["id"]),
                str(meta["nombre"]),
                formatear_monto_contable(meta["monto_objetivo"], dec),
                formatear_monto_contable(meta["monto_acumulado"], dec),
                str(meta["codigo_moneda"]),
                str(meta["fecha_meta"] or ""),
                cuentas_por_id.get(int(meta["id_cuenta"]), "—") if meta["id_cuenta"] else "—",
            )
            for columna, texto in enumerate(valores):
                self.tabla_metas.setItem(indice, columna, QTableWidgetItem(texto))

        self.tabla_deudas.setRowCount(0)
        for deuda in self.servicio_finanzas.listar_deudas(ambito):
            indice = self.tabla_deudas.rowCount()
            self.tabla_deudas.insertRow(indice)
            valores = (
                str(deuda["id"]),
                str(deuda["nombre"]),
                formatear_monto_contable(deuda["saldo_pendiente"], dec),
                formatear_monto_contable(deuda["tasa_interes_anual"], dec),
                formatear_monto_contable(deuda["pago_minimo_mensual"], dec),
                str(deuda["ambito"]).capitalize(),
                str(deuda["codigo_moneda"]),
                describir_recurrencia_categoria(
                    str(deuda["frecuencia_recurrencia"] or "ninguna"),
                    int(deuda["dia_corte"]) if deuda["dia_corte"] else None,
                    int(deuda["mes_recurrencia"]) if deuda["mes_recurrencia"] else None,
                    str(deuda["fechas_personalizadas"] or ""),
                ),
            )
            for columna, texto in enumerate(valores):
                self.tabla_deudas.setItem(indice, columna, QTableWidgetItem(texto))

        self.tabla_patrimonio.setRowCount(0)
        for elemento in self.servicio_finanzas.listar_elementos_patrimonio(ambito):
            indice = self.tabla_patrimonio.rowCount()
            self.tabla_patrimonio.insertRow(indice)
            valores = (
                str(elemento["id"]),
                str(elemento["nombre"]),
                ETIQUETAS_NATURALEZA.get(str(elemento["naturaleza"]), str(elemento["naturaleza"])),
                formatear_monto_contable(elemento["valor_estimado"], dec),
                str(elemento["ambito"]).capitalize(),
                str(elemento["codigo_moneda"]),
                fecha_corta(str(elemento["fecha_actualizacion"] or "")),
            )
            for columna, texto in enumerate(valores):
                self.tabla_patrimonio.setItem(indice, columna, QTableWidgetItem(texto))

        consolidado = self.servicio_finanzas.calcular_patrimonio_consolidado(ambito)
        simbolo = str(consolidado["simbolo_principal"])
        self.etiqueta_patrimonio_neto.setText(
            f"Liquidez cuentas: {formatear_dinero(consolidado['liquidez_cuentas'], simbolo)} · "
            f"Activos: {formatear_dinero(consolidado['activos_patrimonio'], simbolo)} · "
            f"Pasivos: {formatear_dinero(consolidado['pasivos_patrimonio'], simbolo)} · "
            f"Deudas: {formatear_dinero(consolidado['deudas_pendientes'], simbolo)} · "
            f"Patrimonio consolidado: {formatear_dinero(consolidado['patrimonio_neto'], simbolo)}"
        )


__all__ = ["VistaPatrimonioDeudas"]
