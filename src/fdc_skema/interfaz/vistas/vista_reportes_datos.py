"""Reportes PDF, portabilidad CSV/ICS, respaldos SQLite, agenda completa y asistente IA."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.impresion_documentos import (
    imprimir_documento_directo,
    mostrar_vista_previa_impresion,
)
from fdc_skema.interfaz.componentes.renderizador_documentos import (
    PLANTILLAS_DOCUMENTO,
    RenderizadorDocumentos,
)
from fdc_skema.interfaz.vistas._ayudantes import (
    MESES_LARGOS_ES,
    crear_divisor_vista,
    crear_tabla_sola_seleccion,
    fecha_corta,
    formatear_hora_12,
    obtener_decimales_monto_ui,
)
from fdc_skema.interfaz.vistas.vista_documentos import (
    PanelEmitirDocumento,
    PanelHistorialDocumentos,
)
from fdc_skema.nucleo.compuerta_red import ErrorRedBloqueada, obtener_compuerta_red
from fdc_skema.nucleo.servicio_documentos import ServicioDocumentos
from fdc_skema.nucleo.servicio_plantillas import ServicioPlantillas
from fdc_skema.nucleo.servicio_ia import (
    ConfiguracionIA,
    ErrorEsquemaIA,
    ErrorPermisoIA,
    ServicioIA,
)


class VistaReportesDatos(QWidget):
    """Reportes PDF, CSV/ICS, respaldos, gestión de agenda y panel contextual IA."""

    cambio_registrado = Signal()
    miniatura_documento_actualizada = Signal(object, str)
    alternar_miniatura_solicitado = Signal()

    def __init__(
        self,
        servicio_agenda,
        servicio_archivos,
        servicio_finanzas,
        gestor_ajustes=None,
        gestor_bd=None,
        gestor_temas=None,
    ) -> None:
        super().__init__()
        self.servicio_agenda = servicio_agenda
        self.servicio_archivos = servicio_archivos
        self.servicio_finanzas = servicio_finanzas
        self.gestor_ajustes = gestor_ajustes
        self.gestor_bd = gestor_bd or getattr(servicio_finanzas, "gestor_bd", None)
        self.gestor_temas = gestor_temas
        self.servicio_documentos = ServicioDocumentos(
            self.gestor_bd,
            servicio_finanzas=self.servicio_finanzas,
            servicio_agenda=self.servicio_agenda,
        )
        self._ambito: str | None = None
        self._id_en_edicion: int | None = None
        self._acciones_ia_propuestas: list[dict[str, object]] = []
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(10, 10, 10, 10)
        self.pestanas = QTabWidget()
        diseno.addWidget(self.pestanas, 1)
        self.panel_emitir_documento = PanelEmitirDocumento(
            self.servicio_documentos,
            self.servicio_finanzas,
            gestor_ajustes=self.gestor_ajustes,
            gestor_temas=self.gestor_temas,
        )
        self.panel_historial_documentos = PanelHistorialDocumentos(
            self.servicio_documentos,
            self.servicio_finanzas,
            gestor_ajustes=self.gestor_ajustes,
            gestor_temas=self.gestor_temas,
        )
        self.panel_emitir_documento.documento_emitido.connect(self._al_cambiar_documentos)
        self.panel_historial_documentos.cambio_registrado.connect(self._al_cambiar_documentos)
        self.panel_emitir_documento.miniatura_documento_actualizada.connect(
            self.miniatura_documento_actualizada.emit
        )
        self.panel_historial_documentos.miniatura_documento_actualizada.connect(
            self.miniatura_documento_actualizada.emit
        )
        self.panel_emitir_documento.alternar_miniatura_solicitado.connect(
            self.alternar_miniatura_solicitado.emit
        )
        self.panel_historial_documentos.alternar_miniatura_solicitado.connect(
            self.alternar_miniatura_solicitado.emit
        )
        self.pestanas.addTab(self.panel_emitir_documento, "Emitir Documento")
        self.pestanas.addTab(self.panel_historial_documentos, "Historial y Control de Documentos")
        self.pestanas.addTab(self._construir_panel_reportes(), "Reportes Financieros y Datos")
        self.pestanas.addTab(self._construir_panel_agenda(), "Agenda Completa")
        self.pestanas.addTab(self._construir_panel_ia(), "Asistente IA")

    def _al_cambiar_documentos(self) -> None:
        self.panel_historial_documentos.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def obtener_imagenes_previa_activa(self) -> tuple[list[object], str]:
        if self.pestanas.currentIndex() == 1:
            imagenes, titulo = self.panel_historial_documentos.obtener_imagenes_previa_seleccionada()
            if imagenes:
                return imagenes, titulo
        return self.panel_emitir_documento.obtener_imagenes_previa_actual()

    def abrir_subpanel_ia(self) -> None:
        self.pestanas.setCurrentIndex(4)
        self._actualizar_estado_ia()

    # ------------------------------------------------------------------
    # Pestaña 1: Reportes PDF, CSV, ICS y Respaldos
    # ------------------------------------------------------------------
    def _construir_panel_reportes(self) -> QWidget:
        divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "reportes_divisor_datos",
            [240, 260],
        )
        superior = QWidget()
        lay = QVBoxLayout(superior)

        grupo_pdf = QGroupBox("Reportes imprimibles PDF y directa (QtPrintSupport)")
        lay_pdf = QVBoxLayout(grupo_pdf)
        fila_pdf = QHBoxLayout()
        hoy = date.today()
        self.cmb_rep_mes = QComboBox()
        for num, nombre in enumerate(MESES_LARGOS_ES, start=1):
            self.cmb_rep_mes.addItem(nombre.capitalize(), num)
        self.cmb_rep_mes.setCurrentIndex(hoy.month - 1)
        self.spn_rep_anio = QSpinBox()
        self.spn_rep_anio.setRange(2000, 2100)
        self.spn_rep_anio.setValue(hoy.year)
        self.cmb_plantilla_reporte = QComboBox()
        for pid, nombre_p in PLANTILLAS_DOCUMENTO:
            self.cmb_plantilla_reporte.addItem(f"{pid}. {nombre_p}", str(pid))
        self.boton_pdf_ejecutivo = QPushButton("Reporte financiero ejecutivo PDF")
        self.boton_exportar_pdf = QPushButton("Listado de movimientos PDF")
        self.boton_previa_impresion_rep = QPushButton("Vista Previa de Impresión")
        self.boton_imprimir_rep = QPushButton("Imprimir")
        self.boton_pdf_ejecutivo.clicked.connect(self._exportar_pdf_ejecutivo)
        self.boton_exportar_pdf.clicked.connect(self._exportar_pdf_movimientos)
        self.boton_previa_impresion_rep.clicked.connect(self._vista_previa_impresion_reporte)
        self.boton_imprimir_rep.clicked.connect(self._imprimir_reporte_directo)
        fila_pdf.addWidget(QLabel("Mes:"))
        fila_pdf.addWidget(self.cmb_rep_mes)
        fila_pdf.addWidget(QLabel("Año:"))
        fila_pdf.addWidget(self.spn_rep_anio)
        fila_pdf.addWidget(QLabel("Plantilla:"))
        fila_pdf.addWidget(self.cmb_plantilla_reporte, 1)
        lay_pdf.addLayout(fila_pdf)

        fila_pdf_btn = QHBoxLayout()
        fila_pdf_btn.addWidget(self.boton_pdf_ejecutivo)
        fila_pdf_btn.addWidget(self.boton_exportar_pdf)
        fila_pdf_btn.addWidget(self.boton_previa_impresion_rep)
        fila_pdf_btn.addWidget(self.boton_imprimir_rep)
        fila_pdf_btn.addStretch(1)
        lay_pdf.addLayout(fila_pdf_btn)
        lay.addWidget(grupo_pdf)

        atajo_imp_rep = QAction(superior)
        atajo_imp_rep.setShortcut(QKeySequence("Ctrl+P"))
        atajo_imp_rep.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        atajo_imp_rep.triggered.connect(self._imprimir_reporte_directo)
        superior.addAction(atajo_imp_rep)

        grupo_archivos = QGroupBox("Intercambio CSV (SHA-256) e iCalendar ICS (RFC 5545)")
        lay_arch = QVBoxLayout(grupo_archivos)
        fila_csv = QHBoxLayout()
        fila_csv.addWidget(QLabel("Cuenta por defecto al importar CSV:"))
        self.cmb_cuenta_csv = QComboBox()
        fila_csv.addWidget(self.cmb_cuenta_csv, 1)
        self.boton_exportar_csv = QPushButton("Exportar CSV")
        self.boton_importar_csv = QPushButton("Importar CSV")
        self.boton_exportar_csv.clicked.connect(self._exportar_csv)
        self.boton_importar_csv.clicked.connect(self._importar_csv)
        fila_csv.addWidget(self.boton_exportar_csv)
        fila_csv.addWidget(self.boton_importar_csv)
        lay_arch.addLayout(fila_csv)

        fila_ics = QHBoxLayout()
        self.boton_exportar_ics = QPushButton("Exportar agenda ICS")
        self.boton_importar_ics = QPushButton("Importar agenda ICS")
        self.boton_exportar_ics.clicked.connect(self._exportar_ics)
        self.boton_importar_ics.clicked.connect(self._importar_ics)
        fila_ics.addWidget(self.boton_exportar_ics)
        fila_ics.addWidget(self.boton_importar_ics)
        fila_ics.addStretch(1)
        lay_arch.addLayout(fila_ics)
        lay.addWidget(grupo_archivos)

        grupo_respaldo = QGroupBox("Respaldos SQLite (compatibles con bóveda en RAM)")
        fila_resp = QHBoxLayout(grupo_respaldo)
        self.boton_respaldo = QPushButton("Crear respaldo")
        self.boton_restaurar = QPushButton("Restaurar respaldo")
        self.boton_respaldo.clicked.connect(self._respaldo)
        self.boton_restaurar.clicked.connect(self._restaurar)
        fila_resp.addWidget(self.boton_respaldo)
        fila_resp.addWidget(self.boton_restaurar)
        fila_resp.addStretch(1)
        lay.addWidget(grupo_respaldo)

        self.registro_operaciones = QPlainTextEdit()
        self.registro_operaciones.setReadOnly(True)
        self.registro_operaciones.setPlaceholderText(
            "Historial de exportaciones, importaciones y respaldos de la sesión…"
        )
        divisor.addWidget(superior)
        divisor.addWidget(self.registro_operaciones)
        return divisor

    def _anotar(self, mensaje: str) -> None:
        self.registro_operaciones.appendPlainText(mensaje)

    def _seleccion_plantilla_reporte(self) -> tuple[int, dict[str, object] | None]:
        dato = str(self.cmb_plantilla_reporte.currentData() or "1")
        if dato.startswith("personalizada:") and self.gestor_bd is not None:
            if not self.gestor_bd.tiene_boveda or self.gestor_bd.boveda_desbloqueada:
                pid = int(dato.split(":", 1)[1])
                return 1, ServicioPlantillas(self.gestor_bd).obtener_plantilla(pid)
        return (int(dato) if dato.isdigit() else 1), None

    def _poblar_plantillas_reporte(self) -> None:
        ambito_rep = "negocio" if self._ambito == "negocio" else "personal"
        self.cmb_plantilla_reporte.blockSignals(True)
        self.cmb_plantilla_reporte.clear()
        for pid, nombre_p in PLANTILLAS_DOCUMENTO:
            self.cmb_plantilla_reporte.addItem(f"{pid}. {nombre_p}", str(pid))
        if self.gestor_bd is not None and (not self.gestor_bd.tiene_boveda or self.gestor_bd.boveda_desbloqueada):
            for item in ServicioPlantillas(self.gestor_bd).listar_plantillas(ambito_rep, "reporte_financiero"):
                etiq = "Membrete" if item["modo"] == "membrete_imagen" else "HTML"
                self.cmb_plantilla_reporte.addItem(f"★ {item['nombre']} ({etiq})", f"personalizada:{item['id']}")
        if self.gestor_ajustes is not None:
            pref = self.gestor_ajustes.obtener_preferencia_plantilla(ambito_rep, "reporte_financiero")
            idx = self.cmb_plantilla_reporte.findData(pref["seleccion"])
            if idx >= 0:
                self.cmb_plantilla_reporte.setCurrentIndex(idx)
        self.cmb_plantilla_reporte.blockSignals(False)

    def _vista_previa_impresion_reporte(self) -> None:
        mes = int(self.cmb_rep_mes.currentData() or date.today().month)
        anio = self.spn_rep_anio.value()
        pid, plantilla_pers = self._seleccion_plantilla_reporte()
        doc = self.servicio_archivos.construir_documento_reporte_ejecutivo(
            anio, mes, self._ambito, decimales=obtener_decimales_monto_ui(), plantilla_id=pid
        )
        perfil = (
            self.gestor_ajustes.obtener_datos_perfil(self._ambito)
            if self.gestor_ajustes is not None
            else {}
        )
        acento = self.gestor_temas.paleta_activa().acento if self.gestor_temas is not None else "#0F4C81"
        mostrar_vista_previa_impresion(
            self,
            RenderizadorDocumentos(),
            doc,
            perfil_emisor=perfil,
            acento_tema=acento,
            decimales=obtener_decimales_monto_ui(),
            plantilla_personalizada=plantilla_pers,
        )

    def _imprimir_reporte_directo(self) -> None:
        mes = int(self.cmb_rep_mes.currentData() or date.today().month)
        anio = self.spn_rep_anio.value()
        pid, plantilla_pers = self._seleccion_plantilla_reporte()
        doc = self.servicio_archivos.construir_documento_reporte_ejecutivo(
            anio, mes, self._ambito, decimales=obtener_decimales_monto_ui(), plantilla_id=pid
        )
        perfil = (
            self.gestor_ajustes.obtener_datos_perfil(self._ambito)
            if self.gestor_ajustes is not None
            else {}
        )
        acento = self.gestor_temas.paleta_activa().acento if self.gestor_temas is not None else "#0F4C81"
        imprimir_documento_directo(
            self,
            RenderizadorDocumentos(),
            doc,
            perfil_emisor=perfil,
            acento_tema=acento,
            decimales=obtener_decimales_monto_ui(),
            plantilla_personalizada=plantilla_pers,
        )

    def _exportar_pdf_ejecutivo(self) -> None:
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar reporte financiero PDF",
            "reporte_financiero.pdf",
            "PDF (*.pdf)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        mes = int(self.cmb_rep_mes.currentData() or date.today().month)
        anio = self.spn_rep_anio.value()
        try:
            perfil = (
                self.gestor_ajustes.obtener_datos_perfil(self._ambito)
                if self.gestor_ajustes is not None
                else {}
            )
            pid, plantilla_pers = self._seleccion_plantilla_reporte()
            doc = self.servicio_archivos.construir_documento_reporte_ejecutivo(
                anio, mes, self._ambito, decimales=obtener_decimales_monto_ui(), plantilla_id=pid
            )
            acento = self.gestor_temas.paleta_activa().acento if self.gestor_temas is not None else "#0F4C81"
            destino, _ = RenderizadorDocumentos().exportar_documento_pdf(
                Path(ruta),
                doc,
                perfil_emisor=perfil,
                acento_tema=acento,
                decimales=obtener_decimales_monto_ui(),
                plantilla_personalizada=plantilla_pers,
            )
            self._anotar(f"PDF ejecutivo generado: {destino}")
            QMessageBox.information(self, "FDC-SKEMA", f"Reporte PDF generado en {destino}.")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _exportar_pdf_movimientos(self) -> None:
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar listado PDF",
            "movimientos.pdf",
            "PDF (*.pdf)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        try:
            perfil = (
                self.gestor_ajustes.obtener_datos_perfil(self._ambito)
                if self.gestor_ajustes is not None
                else None
            )
            cantidad = self.servicio_archivos.exportar_movimientos_pdf(
                Path(ruta),
                self._ambito,
                decimales=obtener_decimales_monto_ui(),
                datos_perfil=perfil,
            )
            self._anotar(f"PDF de movimientos ({cantidad} filas): {ruta}")
            QMessageBox.information(self, "FDC-SKEMA", f"Reporte PDF generado con {cantidad} movimientos.")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _exportar_csv(self) -> None:
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar movimientos",
            "movimientos.csv",
            "CSV (*.csv)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        try:
            cantidad = self.servicio_archivos.exportar_movimientos_csv(Path(ruta), self._ambito)
            self._anotar(f"CSV exportado ({cantidad} filas): {ruta}")
            QMessageBox.information(self, "FDC-SKEMA", f"Se exportaron {cantidad} movimientos a CSV.")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _importar_csv(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(
            self,
            "Importar movimientos",
            "",
            "CSV (*.csv)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        id_cuenta = self.cmb_cuenta_csv.currentData()
        if id_cuenta is None:
            QMessageBox.warning(
                self, "FDC-SKEMA", "Crea al menos una cuenta activa antes de importar movimientos."
            )
            return
        try:
            resultado = self.servicio_archivos.importar_movimientos_desde_csv(
                Path(ruta), id_cuenta_por_defecto=int(id_cuenta)
            )
            mensaje = (
                f"Importación CSV: {resultado['importados']} importados, "
                f"{resultado['duplicados']} duplicados, {resultado['omitidos']} omitidos."
            )
            self._anotar(mensaje)
            QMessageBox.information(self, "FDC-SKEMA", mensaje)
            self.refrescar_datos(self._ambito)
            self.cambio_registrado.emit()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _exportar_ics(self) -> None:
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar agenda",
            "agenda.ics",
            "ICS (*.ics)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        try:
            cantidad = self.servicio_archivos.exportar_agenda_ics(Path(ruta))
            self._anotar(f"ICS exportado ({cantidad} registros): {ruta}")
            QMessageBox.information(self, "FDC-SKEMA", f"Se exportaron {cantidad} eventos al archivo ICS.")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _importar_ics(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(
            self,
            "Importar agenda",
            "",
            "ICS (*.ics)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        try:
            resultado = self.servicio_archivos.importar_agenda_ics(Path(ruta))
            mensaje = (
                f"Importación ICS: {resultado['insertados']} insertados, "
                f"{resultado['omitidos']} omitidos/duplicados."
            )
            self._anotar(mensaje)
            QMessageBox.information(self, "FDC-SKEMA", mensaje)
            self.refrescar_datos(self._ambito)
            self.cambio_registrado.emit()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _respaldo(self) -> None:
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Crear respaldo",
            "fdc_skema_respaldo.sqlite3",
            "SQLite (*.sqlite3)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        try:
            destino = self.servicio_archivos.crear_respaldo_bd(Path(ruta))
            self._anotar(f"Respaldo creado: {destino}")
            QMessageBox.information(self, "FDC-SKEMA", f"Respaldo creado en {destino}.")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _restaurar(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(
            self,
            "Restaurar respaldo",
            "",
            "SQLite (*.sqlite3)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        respuesta = QMessageBox.question(
            self,
            "FDC-SKEMA",
            "Restaurar reemplaza los datos actuales por los del respaldo. ¿Continuar?",
        )
        if respuesta != QMessageBox.StandardButton.Yes:
            return
        try:
            self.servicio_archivos.restaurar_respaldo_bd(Path(ruta))
            self._anotar(f"Respaldo restaurado desde: {ruta}")
            QMessageBox.information(self, "FDC-SKEMA", "Respaldo restaurado correctamente.")
            self.refrescar_datos(self._ambito)
            self.cambio_registrado.emit()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    # ------------------------------------------------------------------
    # Pestaña 2: Agenda Completa (Tarea / Evento / Fecha)
    # ------------------------------------------------------------------
    def _construir_panel_agenda(self) -> QWidget:
        divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "reportes_divisor_agenda",
            [270, 310],
        )
        grupo_evento = QGroupBox("Registro de agenda")
        formulario = QFormLayout(grupo_evento)
        self.campo_titulo = QLineEdit()
        self.selector_tipo_registro = QComboBox()
        self.selector_tipo_registro.addItem("Tarea", "tarea")
        self.selector_tipo_registro.addItem("Evento", "evento")
        self.selector_tipo_registro.addItem("Fecha", "fecha")
        self.campo_fecha_inicio = QDateEdit(QDate.currentDate())
        self.campo_fecha_inicio.setCalendarPopup(True)
        self.campo_fecha_inicio.setDisplayFormat("yyyy-MM-dd")
        self.campo_hora_inicio = QLineEdit()
        self.campo_hora_inicio.setPlaceholderText("HH:MM (opcional)")
        self.campo_fecha_fin = QDateEdit(QDate.currentDate())
        self.campo_fecha_fin.setCalendarPopup(True)
        self.campo_fecha_fin.setDisplayFormat("yyyy-MM-dd")
        self.campo_hora_fin = QLineEdit()
        self.campo_hora_fin.setPlaceholderText("HH:MM (opcional)")
        self.selector_ambito = QComboBox()
        self.selector_ambito.addItem("Personal", "personal")
        self.selector_ambito.addItem("Negocio", "negocio")
        self.campo_aviso = QSpinBox()
        self.campo_aviso.setRange(0, 10080)
        self.campo_aviso.setValue(15)
        self.campo_aviso.setSuffix(" minutos antes")
        self.campo_notas = QLineEdit()

        formulario.addRow("Título", self.campo_titulo)
        formulario.addRow("Tipo", self.selector_tipo_registro)
        formulario.addRow("Fecha de inicio", self.campo_fecha_inicio)
        formulario.addRow("Hora de inicio", self.campo_hora_inicio)
        formulario.addRow("Fecha de fin", self.campo_fecha_fin)
        formulario.addRow("Hora de fin", self.campo_hora_fin)
        formulario.addRow("Ámbito", self.selector_ambito)
        formulario.addRow("Aviso", self.campo_aviso)
        formulario.addRow("Notas", self.campo_notas)

        fila_botones = QHBoxLayout()
        self.boton_guardar = QPushButton("Crear registro")
        self.boton_limpiar = QPushButton("Limpiar formulario")
        self.boton_guardar.clicked.connect(self._guardar_evento)
        self.boton_limpiar.clicked.connect(self._limpiar_formulario)
        fila_botones.addStretch(1)
        fila_botones.addWidget(self.boton_limpiar)
        fila_botones.addWidget(self.boton_guardar)
        formulario.addRow(fila_botones)

        inferior = QWidget()
        lay_inf = QVBoxLayout(inferior)
        lay_inf.setContentsMargins(0, 0, 0, 0)
        self.tabla = crear_tabla_sola_seleccion(
            ["ID", "Tipo", "Título", "Inicio", "Hora", "Fin", "Ámbito", "Aviso (min)", "Estado", "Notas"]
        )
        self.tabla.setColumnHidden(0, True)
        lay_inf.addWidget(self.tabla, 1)

        fila_acciones = QHBoxLayout()
        self.boton_editar = QPushButton("Editar")
        self.boton_completar = QPushButton("Completado / pendiente")
        self.boton_eliminar = QPushButton("Eliminar")
        self.boton_editar.clicked.connect(self._editar_seleccionado)
        self.boton_completar.clicked.connect(self._alternar_completado)
        self.boton_eliminar.clicked.connect(self._eliminar_seleccionado)
        fila_acciones.addStretch(1)
        for boton in (self.boton_eliminar, self.boton_completar, self.boton_editar):
            fila_acciones.addWidget(boton)
        lay_inf.addLayout(fila_acciones)

        divisor.addWidget(grupo_evento)
        divisor.addWidget(inferior)
        return divisor

    def _guardar_evento(self) -> None:
        datos = {
            "titulo": self.campo_titulo.text().strip(),
            "tipo_registro": str(self.selector_tipo_registro.currentData() or "evento"),
            "fecha_inicio": self.campo_fecha_inicio.date().toString("yyyy-MM-dd"),
            "hora_inicio": self.campo_hora_inicio.text().strip(),
            "fecha_fin": self.campo_fecha_fin.date().toString("yyyy-MM-dd"),
            "hora_fin": self.campo_hora_fin.text().strip(),
            "ambito": str(self.selector_ambito.currentData()),
            "minutos_aviso": self.campo_aviso.value(),
            "notas": self.campo_notas.text().strip(),
        }
        try:
            if self._id_en_edicion is None:
                self.servicio_agenda.agregar_evento(**datos)
            else:
                self.servicio_agenda.editar_evento(self._id_en_edicion, **datos)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self._limpiar_formulario()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _limpiar_formulario(self) -> None:
        self._id_en_edicion = None
        self.boton_guardar.setText("Crear registro")
        self.campo_titulo.clear()
        self.campo_hora_inicio.clear()
        self.campo_hora_fin.clear()
        self.campo_notas.clear()
        self.campo_fecha_inicio.setDate(QDate.currentDate())
        self.campo_fecha_fin.setDate(QDate.currentDate())
        self.campo_aviso.setValue(15)

    def _evento_seleccionado(self):
        fila = self.tabla.currentRow()
        if fila < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona un registro de la tabla.")
            return None
        id_evento = int(self.tabla.item(fila, 0).text())
        eventos = self.servicio_agenda.listar_eventos(ambito=self._ambito)
        return next((e for e in eventos if e.id == id_evento), None)

    def _editar_seleccionado(self) -> None:
        evento = self._evento_seleccionado()
        if evento is None:
            return
        self._id_en_edicion = evento.id
        self.boton_guardar.setText("Guardar cambios")
        self.campo_titulo.setText(evento.titulo)
        idx_tipo = self.selector_tipo_registro.findData(evento.tipo_registro)
        if idx_tipo >= 0:
            self.selector_tipo_registro.setCurrentIndex(idx_tipo)
        self.campo_fecha_inicio.setDate(QDate.fromString(evento.fecha_inicio, "yyyy-MM-dd"))
        self.campo_hora_inicio.setText(evento.hora_inicio)
        self.campo_fecha_fin.setDate(
            QDate.fromString(evento.fecha_fin or evento.fecha_inicio, "yyyy-MM-dd")
        )
        self.campo_hora_fin.setText(evento.hora_fin)
        self.selector_ambito.setCurrentIndex(0 if evento.ambito == "personal" else 1)
        self.campo_aviso.setValue(evento.minutos_aviso)
        self.campo_notas.setText(evento.notas)

    def _alternar_completado(self) -> None:
        evento = self._evento_seleccionado()
        if evento is None:
            return
        self.servicio_agenda.cambiar_estado_evento(evento.id, not evento.completado)
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _eliminar_seleccionado(self) -> None:
        evento = self._evento_seleccionado()
        if evento is None:
            return
        respuesta = QMessageBox.question(
            self, "FDC-SKEMA", f"¿Eliminar «{evento.titulo}»?"
        )
        if respuesta != QMessageBox.StandardButton.Yes:
            return
        self.servicio_agenda.eliminar_evento(evento.id)
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    # ------------------------------------------------------------------
    # Pestaña 3: Asistente IA (gobernado por 3 permisos independientes)
    # ------------------------------------------------------------------
    def _construir_panel_ia(self) -> QWidget:
        divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "reportes_divisor_ia",
            [250, 270],
        )

        grupo_analisis = QGroupBox("Análisis financiero IA (solo agregados numéricos del ámbito activo)")
        lay_an = QVBoxLayout(grupo_analisis)
        self.etiqueta_estado_ia = QLabel("")
        self.etiqueta_estado_ia.setWordWrap(True)
        lay_an.addWidget(self.etiqueta_estado_ia)
        fila_an = QHBoxLayout()
        self.ed_consulta_ia = QLineEdit()
        self.ed_consulta_ia.setPlaceholderText("Ej. Resume mi flujo del mes y posibles ahorros…")
        self.boton_consultar_ia = QPushButton("Consultar análisis")
        self.boton_consultar_ia.clicked.connect(self._ejecutar_analisis_ia)
        fila_an.addWidget(self.ed_consulta_ia, 1)
        fila_an.addWidget(self.boton_consultar_ia)
        lay_an.addLayout(fila_an)
        self.salida_ia = QPlainTextEdit()
        self.salida_ia.setReadOnly(True)
        lay_an.addWidget(self.salida_ia, 1)

        grupo_agenda = QGroupBox("Propuestas de agenda IA (esquema JSON estricto)")
        lay_ag = QVBoxLayout(grupo_agenda)
        fila_ag = QHBoxLayout()
        self.ed_instruccion_agenda_ia = QLineEdit()
        self.ed_instruccion_agenda_ia.setPlaceholderText("Ej. Agenda una tarea de cierre el viernes a las 10:00…")
        self.boton_proponer_ia = QPushButton("Proponer acciones")
        self.boton_aplicar_ia = QPushButton("Aplicar acciones validadas")
        self.boton_proponer_ia.clicked.connect(self._proponer_agenda_ia)
        self.boton_aplicar_ia.clicked.connect(self._aplicar_agenda_ia)
        fila_ag.addWidget(self.ed_instruccion_agenda_ia, 1)
        fila_ag.addWidget(self.boton_proponer_ia)
        fila_ag.addWidget(self.boton_aplicar_ia)
        lay_ag.addLayout(fila_ag)

        self.tabla_propuestas_ia = crear_tabla_sola_seleccion(
            ["Tipo", "Título", "Fecha", "Inicio", "Fin", "Aviso (min)", "Notas"]
        )
        lay_ag.addWidget(self.tabla_propuestas_ia, 1)

        divisor.addWidget(grupo_analisis)
        divisor.addWidget(grupo_agenda)
        return divisor

    def _configuracion_ia_actual(self) -> ConfiguracionIA:
        if self.gestor_ajustes is None or self.gestor_bd is None:
            return ConfiguracionIA(url="", modelo="")
        return ConfiguracionIA.desde_entorno(self.gestor_ajustes, self.gestor_bd)

    def _actualizar_estado_ia(self) -> None:
        compuerta = obtener_compuerta_red()
        cfg = self._configuracion_ia_actual()
        self.etiqueta_estado_ia.setText(
            f"Red: {'Habilitada' if compuerta.habilitada else 'Bloqueada'} · "
            f"Análisis: {'Sí' if cfg.permitir_analisis else 'No'} · "
            f"Agenda: {'Sí' if cfg.permitir_agenda else 'No'} · "
            f"Notificaciones: {'Sí' if cfg.permitir_notificaciones else 'No'}"
        )

    def _ejecutar_analisis_ia(self) -> None:
        consulta = self.ed_consulta_ia.text().strip()
        if not consulta:
            return
        hoy = date.today()
        ambito = self._ambito if self._ambito in ("personal", "negocio") else "personal"
        try:
            servicio = ServicioIA(obtener_compuerta_red())
            respuesta = servicio.solicitar_analisis_financiero(
                self._configuracion_ia_actual(),
                self.servicio_finanzas,
                hoy.year,
                hoy.month,
                ambito,
                consulta,
            )
            self.salida_ia.setPlainText(respuesta)
        except (ErrorPermisoIA, ErrorRedBloqueada, ErrorEsquemaIA, ValueError, OSError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _proponer_agenda_ia(self) -> None:
        instruccion = self.ed_instruccion_agenda_ia.text().strip()
        if not instruccion:
            return
        ambito = self._ambito if self._ambito in ("personal", "negocio") else "personal"
        try:
            servicio = ServicioIA(obtener_compuerta_red())
            self._acciones_ia_propuestas = servicio.proponer_acciones_agenda(
                self._configuracion_ia_actual(),
                instruccion,
                ambito,
            )
        except (ErrorPermisoIA, ErrorRedBloqueada, ErrorEsquemaIA, ValueError, OSError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return

        self.tabla_propuestas_ia.setRowCount(0)
        for item in self._acciones_ia_propuestas:
            i = self.tabla_propuestas_ia.rowCount()
            self.tabla_propuestas_ia.insertRow(i)
            valores = (
                str(item["tipo_registro"]),
                str(item["titulo"]),
                str(item["fecha_inicio"]),
                str(item["hora_inicio"]),
                str(item["hora_fin"]),
                str(item["minutos_aviso"]),
                str(item["notas"]),
            )
            for col, texto in enumerate(valores):
                self.tabla_propuestas_ia.setItem(i, col, QTableWidgetItem(texto))

    def _aplicar_agenda_ia(self) -> None:
        if not self._acciones_ia_propuestas:
            QMessageBox.information(self, "FDC-SKEMA", "No hay propuestas pendientes para aplicar.")
            return
        ambito = self._ambito if self._ambito in ("personal", "negocio") else "personal"
        try:
            servicio = ServicioIA(obtener_compuerta_red())
            ids = servicio.aplicar_acciones_agenda(
                self._configuracion_ia_actual(),
                self.servicio_agenda,
                self._acciones_ia_propuestas,
                ambito,
            )
            self._acciones_ia_propuestas.clear()
            self.tabla_propuestas_ia.setRowCount(0)
            self._anotar(f"Acciones IA aplicadas en agenda: {len(ids)} registros.")
            self.refrescar_datos(self._ambito)
            self.cambio_registrado.emit()
        except (ErrorPermisoIA, ErrorEsquemaIA, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = ambito
        if ambito in ("personal", "negocio"):
            self.selector_ambito.setCurrentIndex(0 if ambito == "personal" else 1)

        prev_cta = self.cmb_cuenta_csv.currentData()
        self.cmb_cuenta_csv.clear()
        for cuenta in self.servicio_finanzas.listar_cuentas(solo_activas=True):
            self.cmb_cuenta_csv.addItem(
                f"{cuenta['nombre']} ({cuenta['codigo_moneda']})",
                int(cuenta["id"]),
            )
        if prev_cta is not None:
            idx = self.cmb_cuenta_csv.findData(prev_cta)
            if idx >= 0:
                self.cmb_cuenta_csv.setCurrentIndex(idx)

        self.tabla.setRowCount(0)
        for evento in self.servicio_agenda.listar_eventos(ambito=ambito):
            indice = self.tabla.rowCount()
            self.tabla.insertRow(indice)
            valores = (
                str(evento.id),
                evento.tipo_registro.capitalize(),
                evento.titulo,
                fecha_corta(evento.fecha_inicio),
                formatear_hora_12(evento.hora_inicio),
                fecha_corta(evento.fecha_fin),
                evento.ambito.capitalize(),
                str(evento.minutos_aviso),
                "Completado" if evento.completado else "Pendiente",
                evento.notas,
            )
            for columna, texto in enumerate(valores):
                self.tabla.setItem(indice, columna, QTableWidgetItem(texto))

        self.panel_emitir_documento.refrescar_datos(ambito)
        self.panel_historial_documentos.refrescar_datos(ambito)
        self._poblar_plantillas_reporte()
        self._actualizar_estado_ia()


__all__ = ["VistaReportesDatos"]
