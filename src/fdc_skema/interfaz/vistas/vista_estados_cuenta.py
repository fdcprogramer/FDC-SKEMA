"""Estados de cuenta por cuenta individual, conciliación bancaria e intercambio CSV/PDF."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.componentes.dialogo_movimiento_cuenta import DialogoMovimientoCuenta
from fdc_skema.interfaz.componentes.impresion_documentos import (
    imprimir_documento_directo,
    mostrar_vista_previa_impresion,
)
from fdc_skema.interfaz.componentes.renderizador_documentos import RenderizadorDocumentos
from fdc_skema.interfaz.vistas._ayudantes import (
    crear_divisor_vista,
    crear_tabla_sola_seleccion,
    fecha_corta,
    formatear_dinero,
    obtener_decimales_monto_ui,
)
from fdc_skema.nucleo.base_datos import convertir_a_decimal


class VistaEstadosCuenta(QWidget):
    """Consulta detallada por cuenta individual con saldo corrido, conciliación y CSV/PDF."""

    cambio_registrado = Signal()

    def __init__(
        self,
        servicio_finanzas,
        servicio_archivos,
        gestor_ajustes=None,
    ) -> None:
        super().__init__()
        self.servicio_finanzas = servicio_finanzas
        self.servicio_archivos = servicio_archivos
        self.gestor_ajustes = gestor_ajustes
        self._ambito: str | None = None
        self._estado_actual: dict[str, object] | None = None
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(10, 10, 10, 10)
        raiz.setSpacing(6)

        self.divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "estados_cuenta_divisor",
            [250, 380],
        )

        superior = QWidget()
        lay_sup = QVBoxLayout(superior)
        lay_sup.setContentsMargins(0, 0, 0, 0)
        lay_sup.setSpacing(8)

        # Barra de selección de cuenta y periodo
        barra_filtros = QHBoxLayout()
        barra_filtros.setSpacing(6)
        barra_filtros.addWidget(QLabel("Cuenta:"))
        self.selector_cuenta = QComboBox()
        self.selector_cuenta.setMinimumWidth(130)
        self.selector_cuenta.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.selector_cuenta.currentIndexChanged.connect(self._consultar_estado)
        barra_filtros.addWidget(self.selector_cuenta, 1)

        barra_filtros.addWidget(QLabel("Periodo:"))
        self.selector_periodo = QComboBox()
        self.selector_periodo.addItem("Mes actual", "mes_actual")
        self.selector_periodo.addItem("Todo el historial", "todo")
        self.selector_periodo.addItem("Rango personalizado", "personalizado")
        self.selector_periodo.currentIndexChanged.connect(self._al_cambiar_periodo)
        barra_filtros.addWidget(self.selector_periodo)

        hoy = QDate.currentDate()
        inicio_mes = QDate(hoy.year(), hoy.month(), 1)
        self.fecha_desde = QDateEdit(inicio_mes)
        self.fecha_desde.setCalendarPopup(True)
        self.fecha_desde.setDisplayFormat("yyyy-MM-dd")
        self.fecha_hasta = QDateEdit(hoy)
        self.fecha_hasta.setCalendarPopup(True)
        self.fecha_hasta.setDisplayFormat("yyyy-MM-dd")
        self.fecha_desde.setEnabled(False)
        self.fecha_hasta.setEnabled(False)
        barra_filtros.addWidget(QLabel("Desde:"))
        barra_filtros.addWidget(self.fecha_desde)
        barra_filtros.addWidget(QLabel("Hasta:"))
        barra_filtros.addWidget(self.fecha_hasta)

        self.chk_mostrar_pendientes = QCheckBox("Incluir pendientes")
        self.chk_mostrar_pendientes.toggled.connect(self._consultar_estado)
        barra_filtros.addWidget(self.chk_mostrar_pendientes)

        self.boton_actualizar = QPushButton("Consultar")
        self.boton_actualizar.clicked.connect(self._consultar_estado)
        barra_filtros.addWidget(self.boton_actualizar)
        lay_sup.addLayout(barra_filtros)

        # Tarjetas resumen de la cuenta seleccionada
        rejilla = QGridLayout()
        rejilla.setSpacing(6)
        self.tarjetas: dict[str, QLabel] = {}
        definiciones = (
            ("apertura", "Saldo apertura"),
            ("ingresos", "Ingresos / Entradas (+)"),
            ("egresos", "Egresos / Salidas (−)"),
            ("cierre", "Saldo final en libros"),
            ("conciliado", "Saldo conciliado"),
        )
        for col, (clave, titulo) in enumerate(definiciones):
            marco = QFrame()
            marco.setFrameShape(QFrame.Shape.StyledPanel)
            interno = QVBoxLayout(marco)
            interno.setContentsMargins(8, 5, 8, 5)
            rotulo = QLabel(titulo)
            rotulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            valor = QLabel("0,00")
            valor.setAlignment(Qt.AlignmentFlag.AlignCenter)
            valor.setStyleSheet("font-size: 13px; font-weight: 600;")
            interno.addWidget(rotulo)
            interno.addWidget(valor)
            rejilla.addWidget(marco, 0, col)
            self.tarjetas[clave] = valor
        lay_sup.addLayout(rejilla)

        # Panel de conciliación y portabilidad CSV / PDF
        grupo_acciones = QGroupBox("Conciliación bancaria e intercambio CSV / PDF de la cuenta")
        lay_acc = QVBoxLayout(grupo_acciones)
        lay_acc.setSpacing(6)

        fila_conc_datos = QHBoxLayout()
        fila_conc_datos.addWidget(QLabel("Saldo extracto bancario:"))
        self.campo_saldo_banco = CampoMontoContable(decimales=obtener_decimales_monto_ui())
        self.campo_saldo_banco.setMinimumWidth(120)
        self.campo_saldo_banco.valor_cambiado.connect(lambda _v: self._actualizar_diferencia_conciliacion())
        fila_conc_datos.addWidget(self.campo_saldo_banco)

        self.etiqueta_estado_conciliacion = QLabel("Selecciona una cuenta para conciliar.")
        self.etiqueta_estado_conciliacion.setWordWrap(True)
        fila_conc_datos.addWidget(self.etiqueta_estado_conciliacion, 1)
        lay_acc.addLayout(fila_conc_datos)

        fila_conc_botones = QHBoxLayout()
        self.boton_alternar_conciliado = QPushButton("Marcar / Desmarcar ✓")
        self.boton_alternar_conciliado.clicked.connect(self._alternar_conciliacion_seleccionado)
        self.boton_conciliar_periodo = QPushButton("Conciliar todo el periodo")
        self.boton_conciliar_periodo.clicked.connect(self._conciliar_todo_periodo)
        self.boton_ajuste_conciliacion = QPushButton("Registrar ajuste por diferencia")
        self.boton_ajuste_conciliacion.clicked.connect(self._registrar_ajuste_conciliacion)
        for boton in (
            self.boton_alternar_conciliado,
            self.boton_conciliar_periodo,
            self.boton_ajuste_conciliacion,
        ):
            fila_conc_botones.addWidget(boton)
        fila_conc_botones.addStretch(1)
        lay_acc.addLayout(fila_conc_botones)

        fila_port = QHBoxLayout()
        self.boton_plantilla_csv = QPushButton("Descargar plantilla CSV")
        self.boton_plantilla_csv.clicked.connect(self._descargar_plantilla_csv)
        self.boton_importar_csv_cuenta = QPushButton("Subir CSV a esta cuenta")
        self.boton_importar_csv_cuenta.clicked.connect(self._importar_csv_cuenta)
        self.boton_exportar_csv_cuenta = QPushButton("Exportar CSV de esta cuenta")
        self.boton_exportar_csv_cuenta.clicked.connect(self._exportar_csv_cuenta)
        self.boton_exportar_csv_ambito = QPushButton("Exportar CSV global")
        self.boton_exportar_csv_ambito.clicked.connect(self._exportar_csv_global)
        self.boton_pdf_estado_cuenta = QPushButton("Estado de Cuenta PDF")
        self.boton_pdf_estado_cuenta.clicked.connect(self._exportar_pdf_estado_cuenta)
        self.boton_previa_estado_cuenta = QPushButton("Vista Previa de Impresión")
        self.boton_previa_estado_cuenta.clicked.connect(self._vista_previa_impresion_estado)
        self.boton_imprimir_estado_cuenta = QPushButton("Imprimir")
        self.boton_imprimir_estado_cuenta.clicked.connect(self._imprimir_estado_cuenta)
        for boton in (
            self.boton_plantilla_csv,
            self.boton_importar_csv_cuenta,
            self.boton_exportar_csv_cuenta,
            self.boton_exportar_csv_ambito,
            self.boton_pdf_estado_cuenta,
            self.boton_previa_estado_cuenta,
            self.boton_imprimir_estado_cuenta,
        ):
            fila_port.addWidget(boton)
        atajo_imp_ec = QAction(self)
        atajo_imp_ec.setShortcut(QKeySequence("Ctrl+P"))
        atajo_imp_ec.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        atajo_imp_ec.triggered.connect(self._imprimir_estado_cuenta)
        self.addAction(atajo_imp_ec)
        fila_port.addStretch(1)
        lay_acc.addLayout(fila_port)
        lay_sup.addWidget(grupo_acciones)
        lay_sup.addStretch(1)

        # Tabla cronológica con saldo corrido
        inferior = QWidget()
        lay_inf = QVBoxLayout(inferior)
        lay_inf.setContentsMargins(0, 0, 0, 0)
        cab_movs = QHBoxLayout()
        cab_movs.setSpacing(6)
        cab_movs.addWidget(
            QLabel("Movimientos de la cuenta (doble clic para marcar / desmarcar como conciliado ✓)"),
            1,
        )
        self.boton_registrar_ingreso_cuenta = QPushButton("+ Ingreso / Cobro")
        self.boton_registrar_ingreso_cuenta.setToolTip(
            "Sumar saldo a esta cuenta registrando un ingreso o cobro"
        )
        self.boton_registrar_ingreso_cuenta.clicked.connect(
            lambda: self._registrar_movimiento_en_cuenta("ingreso")
        )
        self.boton_registrar_egreso_cuenta = QPushButton("− Egreso / Salida")
        self.boton_registrar_egreso_cuenta.setToolTip(
            "Restar saldo de esta cuenta registrando un egreso o salida"
        )
        self.boton_registrar_egreso_cuenta.clicked.connect(
            lambda: self._registrar_movimiento_en_cuenta("gasto")
        )
        cab_movs.addWidget(self.boton_registrar_ingreso_cuenta)
        cab_movs.addWidget(self.boton_registrar_egreso_cuenta)
        lay_inf.addLayout(cab_movs)
        self.tabla_estado = crear_tabla_sola_seleccion(
            [
                "ID",
                "✓",
                "Fecha",
                "Concepto / Movimiento",
                "Categoría",
                "Referencia",
                "Entrada (+)",
                "Salida (−)",
                "Saldo corrido",
                "Estado",
            ]
        )
        self.tabla_estado.setColumnHidden(0, True)
        cabecera = self.tabla_estado.horizontalHeader()
        cabecera.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        cabecera.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setSectionResizeMode(8, QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setSectionResizeMode(9, QHeaderView.ResizeMode.ResizeToContents)
        self.tabla_estado.cellDoubleClicked.connect(lambda _f, _c: self._alternar_conciliacion_seleccionado())
        lay_inf.addWidget(self.tabla_estado, 1)

        self.divisor.addWidget(superior)
        self.divisor.addWidget(inferior)
        raiz.addWidget(self.divisor, 1)

    def _al_cambiar_periodo(self) -> None:
        modo = str(self.selector_periodo.currentData() or "mes_actual")
        personalizado = modo == "personalizado"
        self.fecha_desde.setEnabled(personalizado)
        self.fecha_hasta.setEnabled(personalizado)
        self._consultar_estado()

    def _rango_fechas_actual(self) -> tuple[str | None, str | None]:
        modo = str(self.selector_periodo.currentData() or "mes_actual")
        if modo == "todo":
            return None, None
        if modo == "mes_actual":
            hoy = date.today()
            return f"{hoy.year:04d}-{hoy.month:02d}-01", f"{hoy.year:04d}-{hoy.month:02d}-31"
        return (
            self.fecha_desde.date().toString("yyyy-MM-dd"),
            self.fecha_hasta.date().toString("yyyy-MM-dd"),
        )

    def _id_cuenta_actual(self) -> int | None:
        dato = self.selector_cuenta.currentData()
        return int(dato) if dato is not None else None

    def _datos_perfil_para_pdf(self) -> dict[str, str] | None:
        if self.gestor_ajustes is None:
            return None
        ambito = self._ambito
        if self._estado_actual is not None:
            ambito = str(self._estado_actual["cuenta"]["ambito"])
        return self.gestor_ajustes.obtener_datos_perfil(ambito)

    def _limpiar_vista_vacia(self) -> None:
        self._estado_actual = None
        for etiqueta in self.tarjetas.values():
            etiqueta.setText(formatear_dinero("0.00"))
        self.tabla_estado.setRowCount(0)
        self.etiqueta_estado_conciliacion.setText(
            "No hay cuentas registradas en este ámbito. Crea una en «Cuentas» o «Configuración»."
        )

    def _consultar_estado(self) -> None:
        id_cuenta = self._id_cuenta_actual()
        if id_cuenta is None:
            self._limpiar_vista_vacia()
            return

        desde, hasta = self._rango_fechas_actual()
        try:
            estado = self.servicio_finanzas.obtener_estado_cuenta(
                id_cuenta,
                desde=desde,
                hasta=hasta,
                incluir_pendientes=self.chk_mostrar_pendientes.isChecked(),
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return

        self._estado_actual = estado
        cuenta = estado["cuenta"]
        simbolo = str(cuenta["simbolo_moneda"])

        self.tarjetas["apertura"].setText(formatear_dinero(estado["saldo_apertura"], simbolo))
        self.tarjetas["ingresos"].setText(formatear_dinero(estado["total_ingresos"], simbolo))
        self.tarjetas["egresos"].setText(formatear_dinero(estado["total_egresos"], simbolo))
        self.tarjetas["cierre"].setText(formatear_dinero(estado["saldo_final"], simbolo))
        self.tarjetas["conciliado"].setText(formatear_dinero(estado["saldo_conciliado"], simbolo))

        self.tabla_estado.setRowCount(0)
        color_entrada = QColor("#10B981")
        color_salida = QColor("#EF4444")
        for linea in estado["lineas"]:
            fila = self.tabla_estado.rowCount()
            self.tabla_estado.insertRow(fila)

            item_id = QTableWidgetItem(str(linea["id"]))
            item_id.setData(Qt.ItemDataRole.UserRole, (bool(linea["conciliado"]), str(linea["estado_pago"])))
            self.tabla_estado.setItem(fila, 0, item_id)

            item_conc = QTableWidgetItem("✓" if linea["conciliado"] else "—")
            item_conc.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tabla_estado.setItem(fila, 1, item_conc)
            self.tabla_estado.setItem(fila, 2, QTableWidgetItem(fecha_corta(str(linea["fecha"]))))
            self.tabla_estado.setItem(fila, 3, QTableWidgetItem(str(linea["detalle_movimiento"])))
            self.tabla_estado.setItem(fila, 4, QTableWidgetItem(str(linea["categoria_nombre"] or "—")))
            self.tabla_estado.setItem(fila, 5, QTableWidgetItem(str(linea["referencia"] or "—")))

            entrada = convertir_a_decimal(linea["entrada"])
            salida = convertir_a_decimal(linea["salida"])
            item_ent = QTableWidgetItem(formatear_dinero(entrada, simbolo) if entrada > Decimal("0.00") else "—")
            item_ent.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if entrada > Decimal("0.00"):
                item_ent.setForeground(color_entrada)
            self.tabla_estado.setItem(fila, 6, item_ent)

            item_sal = QTableWidgetItem(formatear_dinero(salida, simbolo) if salida > Decimal("0.00") else "—")
            item_sal.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if salida > Decimal("0.00"):
                item_sal.setForeground(color_salida)
            self.tabla_estado.setItem(fila, 7, item_sal)

            item_saldo = QTableWidgetItem(formatear_dinero(linea["saldo_corrido"], simbolo))
            item_saldo.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.tabla_estado.setItem(fila, 8, item_saldo)

            estado_txt = (
                "Conciliado"
                if (linea["estado_pago"] == "pagado" and linea["conciliado"])
                else str(linea["estado_pago"]).capitalize()
            )
            self.tabla_estado.setItem(fila, 9, QTableWidgetItem(estado_txt))

        self._actualizar_diferencia_conciliacion()

    def _actualizar_diferencia_conciliacion(self) -> None:
        if self._estado_actual is None:
            return
        simbolo = str(self._estado_actual["cuenta"]["simbolo_moneda"])
        saldo_conc = convertir_a_decimal(self._estado_actual["saldo_conciliado"])
        saldo_banco = self.campo_saldo_banco.valor_decimal()
        diferencia = (saldo_banco - saldo_conc).quantize(Decimal("0.01"))
        sin_conc = int(self._estado_actual["cantidad_sin_conciliar"])
        conc = int(self._estado_actual["cantidad_conciliados"])
        if diferencia == Decimal("0.00"):
            texto_dif = f"Cuadrado ✓ (0,00)"
        else:
            texto_dif = f"Diferencia: {formatear_dinero(diferencia, simbolo)}"
        self.etiqueta_estado_conciliacion.setText(
            f"{texto_dif} · {conc} conciliados · {sin_conc} por conciliar"
        )

    def _registrar_movimiento_en_cuenta(self, tipo: str) -> None:
        id_cuenta = self._id_cuenta_actual()
        if id_cuenta is None:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona una cuenta primero.")
            return
        dialogo = DialogoMovimientoCuenta(
            self.servicio_finanzas,
            ambito=self._ambito or "personal",
            id_cuenta_inicial=id_cuenta,
            tipo_inicial=tipo,
            parent=self.window(),
        )
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self._consultar_estado()
            self.cambio_registrado.emit()

    def _alternar_conciliacion_seleccionado(self) -> None:
        fila = self.tabla_estado.currentRow()
        if fila < 0 or self.tabla_estado.item(fila, 0) is None:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona un movimiento de la tabla.")
            return
        item_id = self.tabla_estado.item(fila, 0)
        id_mov = int(item_id.text())
        datos = item_id.data(Qt.ItemDataRole.UserRole)
        conciliado_actual = bool(datos[0]) if isinstance(datos, tuple) else False
        estado_pago = str(datos[1]) if isinstance(datos, tuple) and len(datos) > 1 else "pagado"
        if estado_pago != "pagado":
            QMessageBox.information(
                self, "FDC-SKEMA", "Solo se pueden conciliar movimientos ya pagados."
            )
            return
        self.servicio_finanzas.cambiar_conciliacion_movimiento(id_mov, not conciliado_actual)
        self._consultar_estado()
        self.cambio_registrado.emit()

    def _conciliar_todo_periodo(self) -> None:
        if self._estado_actual is None:
            return
        ids_pagados = [
            int(linea["id"])
            for linea in self._estado_actual["lineas"]
            if linea["estado_pago"] == "pagado" and not linea["conciliado"]
        ]
        if not ids_pagados:
            QMessageBox.information(
                self, "FDC-SKEMA", "Todos los movimientos pagados del periodo ya están conciliados."
            )
            return
        self.servicio_finanzas.conciliar_movimientos_lote(ids_pagados, True)
        self._consultar_estado()
        self.cambio_registrado.emit()

    def _registrar_ajuste_conciliacion(self) -> None:
        if self._estado_actual is None:
            return
        id_cuenta = int(self._estado_actual["cuenta"]["id"])
        simbolo = str(self._estado_actual["cuenta"]["simbolo_moneda"])
        saldo_conc = convertir_a_decimal(self._estado_actual["saldo_conciliado"])
        diferencia = (self.campo_saldo_banco.valor_decimal() - saldo_conc).quantize(Decimal("0.01"))
        if diferencia == Decimal("0.00"):
            QMessageBox.information(
                self, "FDC-SKEMA", "La cuenta ya está conciliada (diferencia 0,00)."
            )
            return
        respuesta = QMessageBox.question(
            self,
            "FDC-SKEMA",
            f"¿Registrar un movimiento de ajuste por {formatear_dinero(diferencia, simbolo)} y marcarlo conciliado?",
        )
        if respuesta != QMessageBox.StandardButton.Yes:
            return
        self.servicio_finanzas.registrar_ajuste_conciliacion(id_cuenta, diferencia)
        self._consultar_estado()
        self.cambio_registrado.emit()

    def _descargar_plantilla_csv(self) -> None:
        id_cuenta = self._id_cuenta_actual()
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Guardar plantilla CSV de cuenta",
            "plantilla_estado_cuenta_fdc_skema.csv",
            "CSV (*.csv)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        try:
            destino = self.servicio_archivos.generar_plantilla_csv_cuenta(
                Path(ruta), id_cuenta=id_cuenta
            )
            QMessageBox.information(
                self,
                "FDC-SKEMA",
                f"Plantilla CSV guardada en:\n{destino}\n\n"
                "Columnas: fecha;tipo;monto;codigo_moneda;descripcion;categoria;referencia;medio_pago;estado_pago;conciliado",
            )
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _importar_csv_cuenta(self) -> None:
        id_cuenta = self._id_cuenta_actual()
        if id_cuenta is None:
            QMessageBox.warning(self, "FDC-SKEMA", "Selecciona una cuenta antes de importar CSV.")
            return
        ruta, _ = QFileDialog.getOpenFileName(
            self,
            "Subir extracto CSV a la cuenta",
            "",
            "CSV (*.csv)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        try:
            resultado = self.servicio_archivos.importar_movimientos_desde_csv(
                Path(ruta),
                id_cuenta_por_defecto=id_cuenta,
                forzar_cuenta_destino=True,
                crear_categorias_faltantes=True,
            )
            mensaje = (
                f"Importación completada: {resultado['importados']} importados, "
                f"{resultado['duplicados']} duplicados, {resultado['omitidos']} omitidos."
            )
            errores = resultado.get("errores", [])
            if isinstance(errores, list) and errores:
                mensaje += "\n\nObservaciones:\n" + "\n".join(str(e) for e in errores[:5])
            QMessageBox.information(self, "FDC-SKEMA", mensaje)
            self._consultar_estado()
            self.cambio_registrado.emit()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _exportar_csv_cuenta(self) -> None:
        id_cuenta = self._id_cuenta_actual()
        if id_cuenta is None or self._estado_actual is None:
            QMessageBox.warning(self, "FDC-SKEMA", "Selecciona una cuenta para exportar.")
            return
        nombre_limpio = str(self._estado_actual["cuenta"]["nombre"]).replace(" ", "_").lower()
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar CSV de la cuenta",
            f"estado_cuenta_{nombre_limpio}.csv",
            "CSV (*.csv)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        desde, hasta = self._rango_fechas_actual()
        try:
            cantidad = self.servicio_archivos.exportar_estado_cuenta_csv(
                Path(ruta),
                id_cuenta,
                desde=desde,
                hasta=hasta,
                incluir_pendientes=self.chk_mostrar_pendientes.isChecked(),
            )
            QMessageBox.information(
                self, "FDC-SKEMA", f"Se exportaron {cantidad} movimientos de esta cuenta a CSV."
            )
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _exportar_csv_global(self) -> None:
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar CSV global",
            "movimientos_fdc_skema.csv",
            "CSV (*.csv)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        try:
            cantidad = self.servicio_archivos.exportar_movimientos_csv(Path(ruta), self._ambito)
            QMessageBox.information(
                self, "FDC-SKEMA", f"Se exportaron {cantidad} movimientos globales a CSV."
            )
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _documento_imprimible_estado(self) -> dict[str, object] | None:
        id_cuenta = self._id_cuenta_actual()
        if id_cuenta is None or self._estado_actual is None:
            QMessageBox.warning(self, "FDC-SKEMA", "Selecciona una cuenta primero.")
            return None
        desde, hasta = self._rango_fechas_actual()
        return self.servicio_archivos.construir_documento_estado_cuenta(
            id_cuenta,
            desde=desde,
            hasta=hasta,
            incluir_pendientes=self.chk_mostrar_pendientes.isChecked(),
            decimales=obtener_decimales_monto_ui(),
        )

    def _vista_previa_impresion_estado(self) -> None:
        doc = self._documento_imprimible_estado()
        if doc is None:
            return
        mostrar_vista_previa_impresion(
            self,
            RenderizadorDocumentos(),
            doc,
            perfil_emisor=self._datos_perfil_para_pdf(),
            decimales=obtener_decimales_monto_ui(),
        )

    def _imprimir_estado_cuenta(self) -> None:
        doc = self._documento_imprimible_estado()
        if doc is None:
            return
        imprimir_documento_directo(
            self,
            RenderizadorDocumentos(),
            doc,
            perfil_emisor=self._datos_perfil_para_pdf(),
            decimales=obtener_decimales_monto_ui(),
        )

    def _exportar_pdf_estado_cuenta(self) -> None:
        id_cuenta = self._id_cuenta_actual()
        if id_cuenta is None or self._estado_actual is None:
            QMessageBox.warning(self, "FDC-SKEMA", "Selecciona una cuenta para generar el PDF.")
            return
        nombre_limpio = str(self._estado_actual["cuenta"]["nombre"]).replace(" ", "_").lower()
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar Estado de Cuenta PDF",
            f"estado_cuenta_{nombre_limpio}.pdf",
            "PDF (*.pdf)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        desde, hasta = self._rango_fechas_actual()
        try:
            destino = self.servicio_archivos.exportar_estado_cuenta_pdf(
                Path(ruta),
                id_cuenta,
                desde=desde,
                hasta=hasta,
                incluir_pendientes=self.chk_mostrar_pendientes.isChecked(),
                decimales=obtener_decimales_monto_ui(),
                datos_perfil=self._datos_perfil_para_pdf(),
            )
            QMessageBox.information(
                self, "FDC-SKEMA", f"Estado de cuenta PDF generado en:\n{destino}"
            )
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = ambito
        self.campo_saldo_banco.actualizar_decimales(obtener_decimales_monto_ui())
        id_prev = self._id_cuenta_actual()
        self.selector_cuenta.blockSignals(True)
        self.selector_cuenta.clear()
        for cta in self.servicio_finanzas.listar_cuentas(solo_activas=False, ambito=ambito):
            estado_txt = "" if cta["activa"] else " [inactiva]"
            self.selector_cuenta.addItem(
                f"{cta['nombre']} ({cta['codigo_moneda']}){estado_txt}",
                int(cta["id"]),
            )
        if id_prev is not None:
            idx = self.selector_cuenta.findData(id_prev)
            if idx >= 0:
                self.selector_cuenta.setCurrentIndex(idx)
        self.selector_cuenta.blockSignals(False)
        self._consultar_estado()


__all__ = ["VistaEstadosCuenta"]
