"""Emisión, vista previa en vivo, historial y envío de documentos (5 plantillas)."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path
from typing import Any

from PySide6.QtCore import QDate, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QImage, QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.componentes.impresion_documentos import (
    imprimir_documento_directo,
    mostrar_vista_previa_impresion,
)
from fdc_skema.interfaz.componentes.renderizador_documentos import (
    OPCIONES_TAMANO_PAPEL,
    PLANTILLAS_DOCUMENTO,
    RenderizadorDocumentos,
)
from fdc_skema.interfaz.vistas._ayudantes import (
    crear_tabla_sola_seleccion,
    obtener_decimales_monto_ui,
)
from fdc_skema.nucleo.base_datos import (
    convertir_tasa_decimal,
    formatear_monto_contable,
)
from fdc_skema.nucleo.mensajeria_web import (
    compartir_documento_mensajeria,
    construir_mensaje_resumen_documento,
    construir_uri_mailto,
    construir_uri_telegram,
    construir_uri_whatsapp,
)
from fdc_skema.nucleo.rutas_sistema import obtener_directorio_documentos
from fdc_skema.nucleo.servicio_documentos import (
    ETIQUETAS_ESTADO_DOCUMENTO,
    ETIQUETAS_TIPO_DOCUMENTO,
    ServicioDocumentos,
    TIPOS_POR_AMBITO,
    calcular_totales_lineas,
)
from fdc_skema.nucleo.servicio_plantillas import ServicioPlantillas


def _abrir_carpeta_pdf(ruta_pdf: Path | None = None) -> None:
    carpeta = ruta_pdf.parent if ruta_pdf is not None else obtener_directorio_documentos()
    carpeta.mkdir(parents=True, exist_ok=True, mode=0o700)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(carpeta)))


class PanelEmitirDocumento(QWidget):
    """Editor de documentos con 5 plantillas personalizables y vista previa 300 DPI."""

    documento_emitido = Signal()
    miniatura_documento_actualizada = Signal(object, str)
    alternar_miniatura_solicitado = Signal()

    def __init__(
        self,
        servicio_documentos: ServicioDocumentos,
        servicio_finanzas: Any,
        gestor_ajustes: Any = None,
        gestor_temas: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.servicio_documentos = servicio_documentos
        self.servicio_finanzas = servicio_finanzas
        self.gestor_ajustes = gestor_ajustes
        self.gestor_temas = gestor_temas
        self.renderizador = RenderizadorDocumentos()
        self._ambito = "negocio"
        self._lineas: list[dict[str, Any]] = []
        self._color_elegido = ""
        self._ultimo_pdf: Path | None = None
        self._ultimo_documento_id: int | None = None
        self._contactos_cache: dict[int, dict[str, Any]] = {}
        self._inventario_cache: dict[int, dict[str, Any]] = {}
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(6, 6, 6, 6)

        scroll_izq = QScrollArea()
        scroll_izq.setWidgetResizable(True)
        scroll_izq.setFrameShape(QFrame.Shape.NoFrame)
        cont_izq = QWidget()
        lay_izq = QVBoxLayout(cont_izq)
        lay_izq.setSpacing(6)

        form = QFormLayout()
        form.setSpacing(5)
        fila_tipo = QHBoxLayout()
        self.cmb_tipo = QComboBox()
        self.cmb_tipo.currentIndexChanged.connect(self._al_cambiar_tipo)
        self.ed_correlativo = QLineEdit()
        self.ed_correlativo.textChanged.connect(self.actualizar_vista_previa)
        fila_tipo.addWidget(self.cmb_tipo, 1)
        fila_tipo.addWidget(QLabel("#"))
        fila_tipo.addWidget(self.ed_correlativo, 1)
        form.addRow("Tipo / Correlativo:", fila_tipo)

        fila_fechas = QHBoxLayout()
        self.dt_emision = QDateEdit(QDate.currentDate())
        self.dt_emision.setCalendarPopup(True)
        self.dt_emision.setDisplayFormat("yyyy-MM-dd")
        self.dt_compromiso = QDateEdit(QDate.currentDate())
        self.dt_compromiso.setCalendarPopup(True)
        self.dt_compromiso.setDisplayFormat("yyyy-MM-dd")
        self.dt_emision.dateChanged.connect(self.actualizar_vista_previa)
        self.dt_compromiso.dateChanged.connect(self.actualizar_vista_previa)
        fila_fechas.addWidget(QLabel("Emisión:"))
        fila_fechas.addWidget(self.dt_emision)
        fila_fechas.addWidget(QLabel("Compromiso:"))
        fila_fechas.addWidget(self.dt_compromiso)
        form.addRow("Fechas:", fila_fechas)

        self.cmb_contacto = QComboBox()
        self.cmb_contacto.currentIndexChanged.connect(self._al_elegir_contacto)
        form.addRow("Contacto:", self.cmb_contacto)

        fila_rec = QHBoxLayout()
        self.ed_rec_nombre = QLineEdit()
        self.ed_rec_nombre.setPlaceholderText("Nombre o razón social del receptor")
        self.ed_rec_doc = QLineEdit()
        self.ed_rec_doc.setPlaceholderText("RIF / Cédula / ID")
        self.ed_rec_nombre.textChanged.connect(self.actualizar_vista_previa)
        self.ed_rec_doc.textChanged.connect(self.actualizar_vista_previa)
        fila_rec.addWidget(self.ed_rec_nombre, 2)
        fila_rec.addWidget(self.ed_rec_doc, 1)
        form.addRow("Receptor / ID:", fila_rec)

        fila_com = QHBoxLayout()
        self.ed_rec_tel = QLineEdit()
        self.ed_rec_tel.setPlaceholderText("Teléfono (+58...)")
        self.ed_rec_correo = QLineEdit()
        self.ed_rec_correo.setPlaceholderText("correo@dominio.com")
        self.ed_rec_telegram = QLineEdit()
        self.ed_rec_telegram.setPlaceholderText("@telegram")
        fila_com.addWidget(self.ed_rec_tel, 1)
        fila_com.addWidget(self.ed_rec_correo, 1)
        fila_com.addWidget(self.ed_rec_telegram, 1)
        form.addRow("Tel / Correo / TG:", fila_com)

        self.ed_rec_dir = QLineEdit()
        self.ed_rec_dir.setPlaceholderText("Dirección del receptor (opcional)")
        form.addRow("Dirección:", self.ed_rec_dir)

        fila_cta = QHBoxLayout()
        self.cmb_cuenta = QComboBox()
        self.cmb_categoria = QComboBox()
        self.chk_cobro_inmediato = QCheckBox("Cobro inmediato (pagado)")
        self.chk_mostrar_precios = QCheckBox("Mostrar valorización/precios")
        self.chk_mostrar_precios.setChecked(True)
        self.chk_mostrar_precios.toggled.connect(self.actualizar_vista_previa)
        fila_cta.addWidget(self.cmb_cuenta, 1)
        fila_cta.addWidget(self.cmb_categoria, 1)
        fila_cta.addWidget(self.chk_cobro_inmediato)
        fila_cta.addWidget(self.chk_mostrar_precios)
        form.addRow("Cuenta / Categoría:", fila_cta)

        fila_mon = QHBoxLayout()
        self.cmb_moneda = QComboBox()
        self.cmb_moneda.currentIndexChanged.connect(self.actualizar_vista_previa)
        self.ed_tasa = QLineEdit("1.00")
        self.cmb_moneda_sec = QComboBox()
        self.cmb_moneda_sec.currentIndexChanged.connect(self.actualizar_vista_previa)
        fila_mon.addWidget(self.cmb_moneda, 1)
        fila_mon.addWidget(QLabel("Tasa:"))
        fila_mon.addWidget(self.ed_tasa, 1)
        fila_mon.addWidget(QLabel("Equiv.:"))
        fila_mon.addWidget(self.cmb_moneda_sec, 1)
        form.addRow("Moneda / Tasa:", fila_mon)

        fila_diseno = QHBoxLayout()
        self.cmb_plantilla = QComboBox()
        for pid, nombre in PLANTILLAS_DOCUMENTO:
            self.cmb_plantilla.addItem(f"{pid}. {nombre}", str(pid))
        self.cmb_plantilla.currentIndexChanged.connect(self.actualizar_vista_previa)
        self.cmb_papel = QComboBox()
        for cod, nombre in OPCIONES_TAMANO_PAPEL:
            self.cmb_papel.addItem(nombre, cod)
        self.cmb_papel.currentIndexChanged.connect(self.actualizar_vista_previa)
        self.btn_color = QPushButton("Color…")
        self.btn_color.clicked.connect(self._elegir_color)
        self.btn_acento = QPushButton("Usar acento del tema")
        self.btn_acento.clicked.connect(self._usar_acento_tema)
        fila_diseno.addWidget(self.cmb_plantilla, 1)
        fila_diseno.addWidget(self.cmb_papel, 1)
        fila_diseno.addWidget(self.btn_color)
        fila_diseno.addWidget(self.btn_acento)
        form.addRow("Plantilla / Papel:", fila_diseno)

        self.ed_notas_pie = QLineEdit()
        self.ed_notas_pie.setPlaceholderText("Condiciones, validez o notas al pie del documento…")
        self.ed_notas_pie.textChanged.connect(self.actualizar_vista_previa)
        form.addRow("Notas al pie:", self.ed_notas_pie)
        lay_izq.addLayout(form)

        # Captura rápida de línea
        fila_linea = QHBoxLayout()
        self.cmb_inventario = QComboBox()
        self.cmb_inventario.currentIndexChanged.connect(self._al_elegir_articulo)
        self.ed_linea_desc = QLineEdit()
        self.ed_linea_desc.setPlaceholderText("Descripción del producto o servicio")
        dec = obtener_decimales_monto_ui()
        self.ed_linea_cant = CampoMontoContable(decimales=dec)
        self.ed_linea_cant.establecer_valor("1")
        self.ed_linea_precio = CampoMontoContable(decimales=dec)
        self.ed_linea_desc_pct = CampoMontoContable(decimales=dec)
        self.ed_linea_imp_pct = CampoMontoContable(decimales=dec)
        self.btn_agregar_linea = QPushButton("Agregar línea")
        self.btn_quitar_linea = QPushButton("Quitar línea")
        self.btn_agregar_linea.clicked.connect(self._agregar_linea)
        self.btn_quitar_linea.clicked.connect(self._quitar_linea)
        fila_linea.addWidget(self.cmb_inventario, 2)
        fila_linea.addWidget(self.ed_linea_desc, 3)
        fila_linea.addWidget(QLabel("Cant."))
        fila_linea.addWidget(self.ed_linea_cant, 1)
        fila_linea.addWidget(QLabel("Precio"))
        fila_linea.addWidget(self.ed_linea_precio, 1)
        fila_linea.addWidget(QLabel("Desc%"))
        fila_linea.addWidget(self.ed_linea_desc_pct, 1)
        fila_linea.addWidget(QLabel("Imp%"))
        fila_linea.addWidget(self.ed_linea_imp_pct, 1)
        fila_linea.addWidget(self.btn_agregar_linea)
        fila_linea.addWidget(self.btn_quitar_linea)
        lay_izq.addLayout(fila_linea)

        self.tabla_lineas = crear_tabla_sola_seleccion(
            ["SKU", "Descripción", "Cant.", "P. Unit.", "Desc.%", "Imp.%", "Total"]
        )
        self.tabla_lineas.setMinimumHeight(140)
        lay_izq.addWidget(self.tabla_lineas, 1)

        self.lbl_totales = QLabel("Subtotal: 0,00 · Descuento: 0,00 · Impuesto: 0,00 · Total: 0,00")
        self.lbl_totales.setStyleSheet("font-weight: 600;")
        lay_izq.addWidget(self.lbl_totales)

        fila_acciones = QHBoxLayout()
        self.btn_emitir = QPushButton("Emitir y guardar")
        self.btn_vista_previa = QPushButton("Vista previa (Ctrl+Alt+V)")
        self.btn_previa_impresion = QPushButton("Vista Previa de Impresión")
        self.btn_imprimir = QPushButton("Imprimir")
        self.btn_pdf = QPushButton("Exportar PDF")
        self.btn_wa = QPushButton("Enviar por WhatsApp")
        self.btn_tg = QPushButton("Enviar por Telegram")
        self.btn_mail = QPushButton("Enviar por Correo")
        self.btn_carpeta = QPushButton("Abrir carpeta del PDF")
        self.btn_emitir.clicked.connect(self._emitir_documento)
        self.btn_vista_previa.clicked.connect(self._solicitar_alternar_miniatura)
        self.btn_previa_impresion.clicked.connect(self._vista_previa_impresion_actual)
        self.btn_imprimir.clicked.connect(self._imprimir_actual)
        self.btn_pdf.clicked.connect(self._exportar_pdf_actual)
        self.btn_wa.clicked.connect(lambda: self._enviar_actual("whatsapp"))
        self.btn_tg.clicked.connect(lambda: self._enviar_actual("telegram"))
        self.btn_mail.clicked.connect(lambda: self._enviar_actual("correo"))
        self.btn_carpeta.clicked.connect(lambda: _abrir_carpeta_pdf(self._ultimo_pdf))
        for b in (
            self.btn_emitir,
            self.btn_vista_previa,
            self.btn_previa_impresion,
            self.btn_imprimir,
            self.btn_pdf,
            self.btn_wa,
            self.btn_tg,
            self.btn_mail,
            self.btn_carpeta,
        ):
            fila_acciones.addWidget(b)
        lay_izq.addLayout(fila_acciones)

        atajo_imprimir = QAction(self)
        atajo_imprimir.setShortcut(QKeySequence("Ctrl+P"))
        atajo_imprimir.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        atajo_imprimir.triggered.connect(self._imprimir_actual)
        self.addAction(atajo_imprimir)

        scroll_izq.setWidget(cont_izq)
        raiz.addWidget(scroll_izq, 1)

    def _color_acento_tema(self) -> str:
        if self.gestor_temas is not None:
            return self.gestor_temas.paleta_activa().acento
        return "#0F4C81"

    def _elegir_color(self) -> None:
        inicial = QColor(self._color_elegido or self._color_acento_tema())
        color = QColorDialog.getColor(
            inicial,
            parent=self,
            options=QColorDialog.ColorDialogOption.DontUseNativeDialog,
        )
        if color.isValid():
            self._color_elegido = color.name()
            self.actualizar_vista_previa()

    def _usar_acento_tema(self) -> None:
        self._color_elegido = ""
        self.actualizar_vista_previa()

    def _poblar_plantillas_tipo(self, tipo: str) -> None:
        self.cmb_plantilla.blockSignals(True)
        self.cmb_plantilla.clear()
        for pid, nombre in PLANTILLAS_DOCUMENTO:
            self.cmb_plantilla.addItem(f"{pid}. {nombre}", str(pid))
        gestor_bd = getattr(self.servicio_documentos, "gestor_bd", None)
        if gestor_bd is not None and (not gestor_bd.tiene_boveda or gestor_bd.boveda_desbloqueada):
            for item in ServicioPlantillas(gestor_bd).listar_plantillas(self._ambito, tipo):
                etiq = "Membrete" if item["modo"] == "membrete_imagen" else "HTML"
                self.cmb_plantilla.addItem(f"★ {item['nombre']} ({etiq})", f"personalizada:{item['id']}")
        if self.gestor_ajustes is not None:
            pref = self.gestor_ajustes.obtener_preferencia_plantilla(self._ambito, tipo)
            idx_p = self.cmb_plantilla.findData(pref["seleccion"])
            if idx_p >= 0:
                self.cmb_plantilla.setCurrentIndex(idx_p)
            idx_pap = self.cmb_papel.findData(pref["tamano_papel"])
            if idx_pap >= 0:
                self.cmb_papel.setCurrentIndex(idx_pap)
            if not self._color_elegido and pref["color_primario"]:
                self._color_elegido = pref["color_primario"]
            if not self.ed_notas_pie.text().strip() and pref["notas_pie"]:
                self.ed_notas_pie.setText(pref["notas_pie"])
            self.chk_mostrar_precios.setChecked(bool(pref["mostrar_precios"]))
        self.cmb_plantilla.blockSignals(False)

    def _seleccion_plantilla_actual(self) -> tuple[int, int | None, dict[str, Any] | None]:
        dato = str(self.cmb_plantilla.currentData() or "1")
        if dato.startswith("personalizada:"):
            pid_pers = int(dato.split(":", 1)[1])
            gestor_bd = getattr(self.servicio_documentos, "gestor_bd", None)
            if gestor_bd is not None and (not gestor_bd.tiene_boveda or gestor_bd.boveda_desbloqueada):
                pers = ServicioPlantillas(gestor_bd).obtener_plantilla(pid_pers)
                return 1, pid_pers, pers
            return 1, pid_pers, None
        return (int(dato) if dato.isdigit() else 1), None, None

    def _al_cambiar_tipo(self) -> None:
        tipo = str(self.cmb_tipo.currentData() or "")
        if not tipo:
            return
        self.ed_correlativo.blockSignals(True)
        self.ed_correlativo.setText(self.servicio_documentos.siguiente_correlativo(self._ambito, tipo))
        self.ed_correlativo.blockSignals(False)
        self.chk_cobro_inmediato.setVisible(tipo in ("factura", "recibo"))
        self.chk_mostrar_precios.setVisible(tipo == "nota_entrega")
        self._poblar_plantillas_tipo(tipo)
        self.actualizar_vista_previa()

    def _al_elegir_contacto(self) -> None:
        cid = self.cmb_contacto.currentData()
        if cid is None:
            return
        datos = self._contactos_cache.get(int(cid))
        if not datos:
            return
        self.ed_rec_nombre.setText(str(datos.get("nombre") or ""))
        self.ed_rec_doc.setText(str(datos.get("identificacion") or ""))
        self.ed_rec_tel.setText(str(datos.get("telefono") or ""))
        self.ed_rec_correo.setText(str(datos.get("correo") or ""))
        self.ed_rec_telegram.setText(str(datos.get("telegram") or ""))
        self.ed_rec_dir.setText(str(datos.get("direccion") or ""))
        self.actualizar_vista_previa()

    def _al_elegir_articulo(self) -> None:
        aid = self.cmb_inventario.currentData()
        if aid is None:
            return
        art = self._inventario_cache.get(int(aid))
        if not art:
            return
        self.ed_linea_desc.setText(str(art.get("nombre") or ""))
        self.ed_linea_precio.establecer_valor(str(art.get("precio_venta") or "0"))

    def _agregar_linea(self) -> None:
        desc = self.ed_linea_desc.text().strip()
        if not desc:
            QMessageBox.warning(self, "FDC-SKEMA", "Indica una descripción para la línea.")
            return
        aid = self.cmb_inventario.currentData()
        sku = ""
        if aid is not None and int(aid) in self._inventario_cache:
            sku = str(self._inventario_cache[int(aid)].get("codigo") or "")
        nueva = {
            "inventario_id": int(aid) if aid is not None else None,
            "codigo_sku": sku,
            "descripcion": desc,
            "cantidad": self.ed_linea_cant.texto_canonico(),
            "precio_unitario": self.ed_linea_precio.texto_canonico(),
            "descuento_pct": self.ed_linea_desc_pct.texto_canonico(),
            "impuesto_pct": self.ed_linea_imp_pct.texto_canonico(),
        }
        try:
            self._lineas.append(nueva)
            self._refrescar_tabla_lineas()
            self.ed_linea_desc.clear()
            self.ed_linea_cant.establecer_valor("1")
        except ValueError as error:
            self._lineas.pop()
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _quitar_linea(self) -> None:
        fila = self.tabla_lineas.currentRow()
        if 0 <= fila < len(self._lineas):
            self._lineas.pop(fila)
            self._refrescar_tabla_lineas()

    def _refrescar_tabla_lineas(self) -> None:
        dec = obtener_decimales_monto_ui()
        self.tabla_lineas.setRowCount(0)
        if not self._lineas:
            self.lbl_totales.setText("Subtotal: 0,00 · Descuento: 0,00 · Impuesto: 0,00 · Total: 0,00")
            self.actualizar_vista_previa()
            return
        lineas_calc, totales = calcular_totales_lineas(self._lineas, decimales=dec)
        for ln in lineas_calc:
            fila = self.tabla_lineas.rowCount()
            self.tabla_lineas.insertRow(fila)
            vals = (
                str(ln["codigo_sku"]),
                str(ln["descripcion"]),
                formatear_monto_contable(ln["cantidad"], dec),
                formatear_monto_contable(ln["precio_unitario"], dec),
                formatear_monto_contable(ln["descuento_pct"], dec),
                formatear_monto_contable(ln["impuesto_pct"], dec),
                formatear_monto_contable(ln["total_linea"], dec),
            )
            for col, txt in enumerate(vals):
                self.tabla_lineas.setItem(fila, col, QTableWidgetItem(txt))
        moneda = str(self.cmb_moneda.currentData() or "USD")
        self.lbl_totales.setText(
            f"Subtotal: {formatear_monto_contable(totales['subtotal'], dec)} · "
            f"Descuento: {formatear_monto_contable(totales['descuento_total'], dec)} · "
            f"Impuesto: {formatear_monto_contable(totales['impuesto_total'], dec)} · "
            f"Total: {formatear_monto_contable(totales['total'], dec)} {moneda}"
        )
        self.actualizar_vista_previa()

    def _construir_borrador_documento(self) -> dict[str, Any]:
        dec = obtener_decimales_monto_ui()
        lineas_fuente = self._lineas or [
            {
                "inventario_id": None,
                "codigo_sku": "",
                "descripcion": "Concepto de ejemplo",
                "cantidad": "1",
                "precio_unitario": "0",
                "descuento_pct": "0",
                "impuesto_pct": "0",
            }
        ]
        lineas_calc, totales = calcular_totales_lineas(lineas_fuente, decimales=dec)
        plantilla_id, plantilla_pers_id, plantilla_pers = self._seleccion_plantilla_actual()
        return {
            "ambito": self._ambito,
            "tipo": str(self.cmb_tipo.currentData() or "factura"),
            "numero_correlativo": self.ed_correlativo.text().strip() or "DOC-0001",
            "fecha_emision": self.dt_emision.date().toString("yyyy-MM-dd"),
            "fecha_compromiso": self.dt_compromiso.date().toString("yyyy-MM-dd"),
            "receptor_nombre": self.ed_rec_nombre.text().strip() or "Cliente / Receptor",
            "receptor_documento": self.ed_rec_doc.text().strip(),
            "receptor_telefono": self.ed_rec_tel.text().strip(),
            "receptor_correo": self.ed_rec_correo.text().strip(),
            "receptor_telegram": self.ed_rec_telegram.text().strip(),
            "receptor_direccion": self.ed_rec_dir.text().strip(),
            "moneda_codigo": str(self.cmb_moneda.currentData() or "USD"),
            "tasa_referencia": self.ed_tasa.text().strip() or "1",
            "subtotal": str(totales["subtotal"]),
            "descuento_total": str(totales["descuento_total"]),
            "impuesto_total": str(totales["impuesto_total"]),
            "total": str(totales["total"]),
            "estado": "pagado" if self.chk_cobro_inmediato.isChecked() else "pendiente",
            "plantilla_id": plantilla_id,
            "plantilla_personalizada_id": plantilla_pers_id,
            "plantilla_personalizada": plantilla_pers,
            "mostrar_precios": self.chk_mostrar_precios.isChecked(),
            "tamano_papel": str(self.cmb_papel.currentData() or "CARTA"),
            "color_primario": self._color_elegido,
            "notas_pie": self.ed_notas_pie.text().strip(),
            "lineas": lineas_calc,
        }

    def _datos_monedas_y_perfil(self) -> tuple[dict[str, str], str, str, str, Decimal | None]:
        perfil = (
            self.gestor_ajustes.obtener_datos_perfil(self._ambito)
            if self.gestor_ajustes is not None
            else {}
        )
        mapa = self.servicio_finanzas.obtener_mapa_monedas()
        moneda = str(self.cmb_moneda.currentData() or "USD")
        simb_p = str(mapa.get(moneda, {}).get("simbolo", moneda))
        mon_sec = str(self.cmb_moneda_sec.currentData() or "")
        simb_s = str(mapa.get(mon_sec, {}).get("simbolo", mon_sec)) if mon_sec else ""
        tasa_sec: Decimal | None = None
        if mon_sec and mon_sec != moneda:
            tasa_orig = convertir_tasa_decimal(mapa.get(moneda, {}).get("tasa_referencia", "1"))
            tasa_dest = convertir_tasa_decimal(mapa.get(mon_sec, {}).get("tasa_referencia", "1"))
            if tasa_orig > Decimal("0") and tasa_dest > Decimal("0"):
                tasa_sec = tasa_dest / tasa_orig
        return perfil, simb_p, mon_sec, simb_s, tasa_sec

    def obtener_imagenes_previa_actual(self) -> tuple[list[QImage], str]:
        doc = self._construir_borrador_documento()
        perfil, simb_p, mon_sec, simb_s, tasa_sec = self._datos_monedas_y_perfil()
        imagenes = self.renderizador.renderizar_documento_imagenes(
            doc,
            perfil_emisor=perfil,
            acento_tema=self._color_acento_tema(),
            decimales=obtener_decimales_monto_ui(),
            moneda_secundaria=mon_sec,
            tasa_secundaria=tasa_sec,
            simbolo_principal=simb_p,
            simbolo_secundario=simb_s,
        )
        titulo = f"{doc['numero_correlativo']} · {doc['receptor_nombre']}"
        return imagenes, titulo

    def _solicitar_alternar_miniatura(self) -> None:
        self.actualizar_vista_previa()
        self.alternar_miniatura_solicitado.emit()

    def actualizar_vista_previa(self) -> None:
        try:
            imagenes, titulo = self.obtener_imagenes_previa_actual()
            self.miniatura_documento_actualizada.emit(imagenes, titulo)
        except Exception:
            return

    def _emitir_documento(self) -> int | None:
        if not self._lineas:
            QMessageBox.warning(self, "FDC-SKEMA", "Agrega al menos una línea antes de emitir.")
            return None
        plantilla_id, plantilla_pers_id, _pers = self._seleccion_plantilla_actual()
        try:
            doc_id = self.servicio_documentos.emitir_documento(
                ambito=self._ambito,
                tipo=str(self.cmb_tipo.currentData()),
                receptor_nombre=self.ed_rec_nombre.text().strip(),
                lineas=self._lineas,
                moneda_codigo=str(self.cmb_moneda.currentData() or "USD"),
                fecha_emision=self.dt_emision.date().toString("yyyy-MM-dd"),
                fecha_compromiso=self.dt_compromiso.date().toString("yyyy-MM-dd"),
                numero_correlativo=self.ed_correlativo.text().strip(),
                contacto_id=self.cmb_contacto.currentData(),
                receptor_documento=self.ed_rec_doc.text().strip(),
                receptor_telefono=self.ed_rec_tel.text().strip(),
                receptor_correo=self.ed_rec_correo.text().strip(),
                receptor_telegram=self.ed_rec_telegram.text().strip(),
                receptor_direccion=self.ed_rec_dir.text().strip(),
                cuenta_id=self.cmb_cuenta.currentData(),
                categoria_id=self.cmb_categoria.currentData(),
                tasa_referencia=self.ed_tasa.text().strip() or "1",
                plantilla_id=plantilla_id,
                plantilla_personalizada_id=plantilla_pers_id,
                mostrar_precios=self.chk_mostrar_precios.isChecked(),
                tamano_papel=str(self.cmb_papel.currentData() or "CARTA"),
                color_primario=self._color_elegido,
                notas_pie=self.ed_notas_pie.text().strip(),
                cobro_inmediato=self.chk_cobro_inmediato.isChecked(),
                registrar_movimiento_recibo=self.cmb_cuenta.currentData() is not None,
                decimales=obtener_decimales_monto_ui(),
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return None

        self._ultimo_documento_id = doc_id
        self.documento_emitido.emit()
        QMessageBox.information(self, "FDC-SKEMA", "Documento emitido y sincronizado correctamente.")
        self._al_cambiar_tipo()
        return doc_id

    def _vista_previa_impresion_actual(self) -> None:
        doc = self._construir_borrador_documento()
        perfil, simb_p, mon_sec, simb_s, tasa_sec = self._datos_monedas_y_perfil()
        mostrar_vista_previa_impresion(
            self,
            self.renderizador,
            doc,
            perfil_emisor=perfil,
            acento_tema=self._color_acento_tema(),
            decimales=obtener_decimales_monto_ui(),
            moneda_secundaria=mon_sec,
            tasa_secundaria=tasa_sec,
            simbolo_principal=simb_p,
            simbolo_secundario=simb_s,
            plantilla_personalizada=doc.get("plantilla_personalizada"),
        )

    def _imprimir_actual(self) -> None:
        doc = self._construir_borrador_documento()
        perfil, simb_p, mon_sec, simb_s, tasa_sec = self._datos_monedas_y_perfil()
        imprimir_documento_directo(
            self,
            self.renderizador,
            doc,
            perfil_emisor=perfil,
            acento_tema=self._color_acento_tema(),
            decimales=obtener_decimales_monto_ui(),
            moneda_secundaria=mon_sec,
            tasa_secundaria=tasa_sec,
            simbolo_principal=simb_p,
            simbolo_secundario=simb_s,
            plantilla_personalizada=doc.get("plantilla_personalizada"),
        )

    def _exportar_pdf_actual(self) -> Path | None:
        doc = self._construir_borrador_documento()
        nombre_sug = f"{doc['numero_correlativo']}.pdf".replace("/", "_")
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar documento PDF",
            str(obtener_directorio_documentos() / nombre_sug),
            "PDF (*.pdf)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return None
        perfil, simb_p, mon_sec, simb_s, tasa_sec = self._datos_monedas_y_perfil()
        destino, paginas = self.renderizador.exportar_documento_pdf(
            Path(ruta),
            doc,
            perfil_emisor=perfil,
            acento_tema=self._color_acento_tema(),
            decimales=obtener_decimales_monto_ui(),
            moneda_secundaria=mon_sec,
            tasa_secundaria=tasa_sec,
            simbolo_principal=simb_p,
            simbolo_secundario=simb_s,
        )
        self._ultimo_pdf = destino
        QMessageBox.information(
            self, "FDC-SKEMA", f"PDF exportado ({paginas} pág.): {destino}"
        )
        return destino

    def _enviar_actual(self, canal: str) -> None:
        doc = self._construir_borrador_documento()
        perfil, simb_p, mon_sec, simb_s, tasa_sec = self._datos_monedas_y_perfil()
        dec = obtener_decimales_monto_ui()
        nombre_pdf = f"{doc['numero_correlativo']}.pdf".replace("/", "_")
        ruta_pdf = obtener_directorio_documentos() / nombre_pdf
        self.renderizador.exportar_documento_pdf(
            ruta_pdf,
            doc,
            perfil_emisor=perfil,
            acento_tema=self._color_acento_tema(),
            decimales=dec,
            moneda_secundaria=mon_sec,
            tasa_secundaria=tasa_sec,
            simbolo_principal=simb_p,
            simbolo_secundario=simb_s,
        )
        self._ultimo_pdf = ruta_pdf
        imagen = self.renderizador.renderizar_primera_pagina_imagen(
            doc,
            perfil_emisor=perfil,
            acento_tema=self._color_acento_tema(),
            decimales=dec,
            moneda_secundaria=mon_sec,
            tasa_secundaria=tasa_sec,
            simbolo_principal=simb_p,
            simbolo_secundario=simb_s,
        )
        total_fmt = formatear_monto_contable(doc["total"], dec)
        mensaje = construir_mensaje_resumen_documento(
            doc, total_fmt, emisor_nombre=perfil.get("nombre", "")
        )
        territorio = (
            self.gestor_ajustes.territorio if self.gestor_ajustes is not None else "VE"
        ) or "VE"

        if canal == "whatsapp":
            uri = construir_uri_whatsapp(doc["receptor_telefono"], mensaje, territorio)
        elif canal == "telegram":
            uri = construir_uri_telegram(
                doc["receptor_telegram"], doc["receptor_telefono"], mensaje, territorio
            )
            if uri is None:
                destino_tg, ok = QInputDialog.getText(
                    self,
                    "Enviar por Telegram",
                    "Indica @usuario o +teléfono (deja vacío para abrir Telegram Web):",
                )
                if not ok:
                    return
                limpio = destino_tg.strip()
                if limpio:
                    uri = construir_uri_telegram(limpio, limpio, mensaje, territorio) or "https://web.telegram.org/"
                else:
                    uri = "https://web.telegram.org/"
        else:
            asunto = f"{ETIQUETAS_TIPO_DOCUMENTO.get(doc['tipo'], 'Documento')} #{doc['numero_correlativo']}"
            uri = construir_uri_mailto(doc["receptor_correo"], asunto, mensaje)

        compartir_documento_mensajeria(uri, imagen_documento=imagen, ruta_pdf=ruta_pdf)

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = "personal" if ambito == "personal" else "negocio"
        dec = obtener_decimales_monto_ui()
        for campo in (
            self.ed_linea_cant,
            self.ed_linea_precio,
            self.ed_linea_desc_pct,
            self.ed_linea_imp_pct,
        ):
            campo.actualizar_decimales(dec)

        self.cmb_tipo.blockSignals(True)
        self.cmb_tipo.clear()
        for t in TIPOS_POR_AMBITO[self._ambito]:
            self.cmb_tipo.addItem(ETIQUETAS_TIPO_DOCUMENTO.get(t, t), t)
        self.cmb_tipo.blockSignals(False)

        self.cmb_contacto.blockSignals(True)
        self.cmb_contacto.clear()
        self.cmb_contacto.addItem("Receptor manual", None)
        self._contactos_cache.clear()
        for c in self.servicio_finanzas.listar_contactos():
            cid = int(c["id"])
            self._contactos_cache[cid] = dict(c)
            self.cmb_contacto.addItem(str(c["nombre"]), cid)
        self.cmb_contacto.blockSignals(False)

        self.cmb_cuenta.clear()
        for cta in self.servicio_finanzas.listar_cuentas(ambito=self._ambito, solo_activas=True):
            self.cmb_cuenta.addItem(f"{cta['nombre']} ({cta['codigo_moneda']})", int(cta["id"]))

        self.cmb_categoria.clear()
        self.cmb_categoria.addItem("Sin categoría", None)
        for cat in self.servicio_finanzas.listar_categorias(ambito=self._ambito):
            self.cmb_categoria.addItem(str(cat["nombre"]), int(cat["id"]))

        self.cmb_moneda.blockSignals(True)
        self.cmb_moneda_sec.blockSignals(True)
        self.cmb_moneda.clear()
        self.cmb_moneda_sec.clear()
        self.cmb_moneda_sec.addItem("Ninguna", "")
        for m in self.servicio_finanzas.listar_monedas():
            cod = str(m["codigo"])
            self.cmb_moneda.addItem(f"{cod} ({m['simbolo']})", cod)
            self.cmb_moneda_sec.addItem(f"{cod} ({m['simbolo']})", cod)
        self.cmb_moneda.blockSignals(False)
        self.cmb_moneda_sec.blockSignals(False)

        self.cmb_inventario.blockSignals(True)
        self.cmb_inventario.clear()
        self.cmb_inventario.addItem("Concepto libre", None)
        self._inventario_cache.clear()
        for art in self.servicio_finanzas.listar_inventario():
            aid = int(art["id"])
            self._inventario_cache[aid] = dict(art)
            self.cmb_inventario.addItem(f"{art['codigo'] or ''} {art['nombre']}".strip(), aid)
        self.cmb_inventario.blockSignals(False)

        self._al_cambiar_tipo()


class PanelHistorialDocumentos(QWidget):
    """Control, trazabilidad, conversión, aplazamiento, anulación y envío de documentos."""

    cambio_registrado = Signal()
    miniatura_documento_actualizada = Signal(object, str)
    alternar_miniatura_solicitado = Signal()

    def __init__(
        self,
        servicio_documentos: ServicioDocumentos,
        servicio_finanzas: Any,
        gestor_ajustes: Any = None,
        gestor_temas: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.servicio_documentos = servicio_documentos
        self.servicio_finanzas = servicio_finanzas
        self.gestor_ajustes = gestor_ajustes
        self.gestor_temas = gestor_temas
        self.renderizador = RenderizadorDocumentos()
        self._ambito = "negocio"
        self._ultimo_pdf: Path | None = None
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(6, 6, 6, 6)

        filtros = QHBoxLayout()
        self.cmb_filtro_tipo = QComboBox()
        self.cmb_filtro_tipo.addItem("Todos los tipos", "")
        for cod, lbl in ETIQUETAS_TIPO_DOCUMENTO.items():
            self.cmb_filtro_tipo.addItem(lbl, cod)
        self.cmb_filtro_estado = QComboBox()
        self.cmb_filtro_estado.addItem("Todos los estados", "")
        for cod, lbl in ETIQUETAS_ESTADO_DOCUMENTO.items():
            self.cmb_filtro_estado.addItem(lbl, cod)
        self.ed_buscar = QLineEdit()
        self.ed_buscar.setPlaceholderText("Buscar correlativo o receptor…")
        self.btn_filtrar = QPushButton("Aplicar filtros")
        self.btn_filtrar.clicked.connect(lambda: self.refrescar_datos(self._ambito))
        filtros.addWidget(self.cmb_filtro_tipo)
        filtros.addWidget(self.cmb_filtro_estado)
        filtros.addWidget(self.ed_buscar, 1)
        filtros.addWidget(self.btn_filtrar)
        raiz.addLayout(filtros)

        self.tabla = crear_tabla_sola_seleccion(
            ["ID", "Correlativo", "Tipo", "Receptor", "Emisión", "Compromiso", "Total", "Estado", "Aplaz."]
        )
        self.tabla.setColumnHidden(0, True)
        self.tabla.itemSelectionChanged.connect(self._emitir_miniatura_seleccionada)
        raiz.addWidget(self.tabla, 1)

        fila_op = QHBoxLayout()
        self.btn_convertir = QPushButton("Convertir a Factura")
        self.btn_nota = QPushButton("Generar Nota de Entrega")
        self.btn_liquidar = QPushButton("Liquidar / Cobrar")
        self.btn_aplazar = QPushButton("Aplazar fecha…")
        self.btn_anular = QPushButton("Anular documento")
        self.btn_convertir.clicked.connect(self._convertir_a_factura)
        self.btn_nota.clicked.connect(self._generar_nota_entrega)
        self.btn_liquidar.clicked.connect(self._liquidar)
        self.btn_aplazar.clicked.connect(self._aplazar)
        self.btn_anular.clicked.connect(self._anular)
        for b in (self.btn_convertir, self.btn_nota, self.btn_liquidar, self.btn_aplazar, self.btn_anular):
            fila_op.addWidget(b)
        raiz.addLayout(fila_op)

        fila_exp = QHBoxLayout()
        self.btn_vista_previa = QPushButton("Vista previa (Ctrl+Alt+V)")
        self.btn_previa_impresion = QPushButton("Vista Previa de Impresión")
        self.btn_imprimir = QPushButton("Imprimir")
        self.btn_pdf = QPushButton("Exportar PDF")
        self.btn_png = QPushButton("Exportar PNG")
        self.btn_wa = QPushButton("Enviar por WhatsApp")
        self.btn_tg = QPushButton("Enviar por Telegram")
        self.btn_mail = QPushButton("Enviar por Correo")
        self.btn_carpeta = QPushButton("Abrir carpeta del PDF")
        self.btn_vista_previa.clicked.connect(self._solicitar_miniatura_historial)
        self.btn_previa_impresion.clicked.connect(self._vista_previa_impresion_historial)
        self.btn_imprimir.clicked.connect(self._imprimir_historial)
        self.btn_pdf.clicked.connect(self._exportar_pdf)
        self.btn_png.clicked.connect(self._exportar_png)
        self.btn_wa.clicked.connect(lambda: self._compartir("whatsapp"))
        self.btn_tg.clicked.connect(lambda: self._compartir("telegram"))
        self.btn_mail.clicked.connect(lambda: self._compartir("correo"))
        self.btn_carpeta.clicked.connect(lambda: _abrir_carpeta_pdf(self._ultimo_pdf))
        for b in (
            self.btn_vista_previa,
            self.btn_previa_impresion,
            self.btn_imprimir,
            self.btn_pdf,
            self.btn_png,
            self.btn_wa,
            self.btn_tg,
            self.btn_mail,
            self.btn_carpeta,
        ):
            fila_exp.addWidget(b)
        raiz.addLayout(fila_exp)

        atajo_imp_h = QAction(self)
        atajo_imp_h.setShortcut(QKeySequence("Ctrl+P"))
        atajo_imp_h.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        atajo_imp_h.triggered.connect(self._imprimir_historial)
        self.addAction(atajo_imp_h)

    def obtener_imagenes_previa_seleccionada(self) -> tuple[list[QImage], str]:
        fila = self.tabla.currentRow()
        if fila < 0:
            return [], ""
        doc_id = int(self.tabla.item(fila, 0).text())
        doc = self.servicio_documentos.obtener_documento(doc_id)
        if doc is None:
            return [], ""
        perfil = (
            self.gestor_ajustes.obtener_datos_perfil(self._ambito)
            if self.gestor_ajustes is not None
            else {}
        )
        imagenes = self.renderizador.renderizar_documento_imagenes(
            doc,
            perfil_emisor=perfil,
            acento_tema=self._acento(),
            decimales=obtener_decimales_monto_ui(),
        )
        return imagenes, f"{doc['numero_correlativo']} · {doc['receptor_nombre']}"

    def _emitir_miniatura_seleccionada(self) -> None:
        imagenes, titulo = self.obtener_imagenes_previa_seleccionada()
        if imagenes:
            self.miniatura_documento_actualizada.emit(imagenes, titulo)

    def _documento_y_plantilla_historial(self) -> tuple[dict[str, Any], dict[str, Any] | None] | None:
        doc_id = self._id_seleccionado()
        if doc_id is None:
            return None
        doc = self.servicio_documentos.obtener_documento(doc_id)
        if doc is None:
            return None
        plantilla_pers = None
        pid_pers = doc.get("plantilla_personalizada_id")
        gestor_bd = getattr(self.servicio_documentos, "gestor_bd", None)
        if pid_pers and gestor_bd is not None and (not gestor_bd.tiene_boveda or gestor_bd.boveda_desbloqueada):
            plantilla_pers = ServicioPlantillas(gestor_bd).obtener_plantilla(int(pid_pers))
        return doc, plantilla_pers

    def _vista_previa_impresion_historial(self) -> None:
        res = self._documento_y_plantilla_historial()
        if res is None:
            return
        doc, plantilla_pers = res
        perfil = (
            self.gestor_ajustes.obtener_datos_perfil(self._ambito)
            if self.gestor_ajustes is not None
            else {}
        )
        mostrar_vista_previa_impresion(
            self,
            self.renderizador,
            doc,
            perfil_emisor=perfil,
            acento_tema=self._acento(),
            decimales=obtener_decimales_monto_ui(),
            plantilla_personalizada=plantilla_pers,
        )

    def _imprimir_historial(self) -> None:
        res = self._documento_y_plantilla_historial()
        if res is None:
            return
        doc, plantilla_pers = res
        perfil = (
            self.gestor_ajustes.obtener_datos_perfil(self._ambito)
            if self.gestor_ajustes is not None
            else {}
        )
        imprimir_documento_directo(
            self,
            self.renderizador,
            doc,
            perfil_emisor=perfil,
            acento_tema=self._acento(),
            decimales=obtener_decimales_monto_ui(),
            plantilla_personalizada=plantilla_pers,
        )

    def _solicitar_miniatura_historial(self) -> None:
        self._emitir_miniatura_seleccionada()
        self.alternar_miniatura_solicitado.emit()

    def _id_seleccionado(self) -> int | None:
        fila = self.tabla.currentRow()
        if fila < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona un documento de la tabla.")
            return None
        return int(self.tabla.item(fila, 0).text())

    def _acento(self) -> str:
        if self.gestor_temas is not None:
            return self.gestor_temas.paleta_activa().acento
        return "#0F4C81"

    def _convertir_a_factura(self) -> None:
        doc_id = self._id_seleccionado()
        if doc_id is None:
            return
        try:
            self.servicio_documentos.convertir_cotizacion_a_factura(
                doc_id, decimales=obtener_decimales_monto_ui()
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _generar_nota_entrega(self) -> None:
        doc_id = self._id_seleccionado()
        if doc_id is None:
            return
        try:
            self.servicio_documentos.generar_nota_entrega_desde_documento(
                doc_id, decimales=obtener_decimales_monto_ui()
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _liquidar(self) -> None:
        doc_id = self._id_seleccionado()
        if doc_id is None:
            return
        try:
            self.servicio_documentos.liquidar_documento(doc_id)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _aplazar(self) -> None:
        doc_id = self._id_seleccionado()
        if doc_id is None:
            return
        dialogo = QDialog(self)
        dialogo.setWindowTitle("Aplazar documento")
        lay = QVBoxLayout(dialogo)
        selector = QDateEdit(QDate.currentDate().addDays(7))
        selector.setCalendarPopup(True)
        selector.setDisplayFormat("yyyy-MM-dd")
        lay.addWidget(QLabel("Nueva fecha de compromiso:"))
        lay.addWidget(selector)
        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        botones.accepted.connect(dialogo.accept)
        botones.rejected.connect(dialogo.reject)
        lay.addWidget(botones)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.servicio_documentos.aplazar_documento(
                doc_id,
                selector.date().toString("yyyy-MM-dd"),
                decimales=obtener_decimales_monto_ui(),
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _anular(self) -> None:
        doc_id = self._id_seleccionado()
        if doc_id is None:
            return
        hay_pagos, abonado = self.servicio_documentos.tiene_pagos_registrados(doc_id)
        confirmar_rev = False
        if hay_pagos:
            resp = QMessageBox.question(
                self,
                "Confirmar reversión contable",
                f"Este documento registra cobros/abonos por {abonado}. "
                "¿Deseas revertir el asiento contable y anular el documento?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if resp != QMessageBox.StandardButton.Yes:
                return
            confirmar_rev = True
        try:
            self.servicio_documentos.anular_documento(
                doc_id, confirmar_reversion_pagos=confirmar_rev
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _exportar_pdf(self) -> None:
        doc_id = self._id_seleccionado()
        if doc_id is None:
            return
        doc = self.servicio_documentos.obtener_documento(doc_id)
        if doc is None:
            return
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar documento PDF",
            str(obtener_directorio_documentos() / f"{doc['numero_correlativo']}.pdf"),
            "PDF (*.pdf)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        perfil = (
            self.gestor_ajustes.obtener_datos_perfil(self._ambito)
            if self.gestor_ajustes is not None
            else {}
        )
        destino, paginas = self.renderizador.exportar_documento_pdf(
            Path(ruta),
            doc,
            perfil_emisor=perfil,
            acento_tema=self._acento(),
            decimales=obtener_decimales_monto_ui(),
        )
        self._ultimo_pdf = destino
        QMessageBox.information(self, "FDC-SKEMA", f"PDF exportado ({paginas} pág.): {destino}")

    def _exportar_png(self) -> None:
        doc_id = self._id_seleccionado()
        if doc_id is None:
            return
        doc = self.servicio_documentos.obtener_documento(doc_id)
        if doc is None:
            return
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar documento PNG",
            str(obtener_directorio_documentos() / f"{doc['numero_correlativo']}.png"),
            "PNG (*.png)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        perfil = (
            self.gestor_ajustes.obtener_datos_perfil(self._ambito)
            if self.gestor_ajustes is not None
            else {}
        )
        img = self.renderizador.renderizar_primera_pagina_imagen(
            doc,
            perfil_emisor=perfil,
            acento_tema=self._acento(),
            decimales=obtener_decimales_monto_ui(),
        )
        img.save(ruta, "PNG")
        try:
            os.chmod(ruta, 0o600)
        except OSError:
            pass
        QMessageBox.information(self, "FDC-SKEMA", f"Imagen PNG exportada en {ruta}.")

    def _compartir(self, canal: str) -> None:
        doc_id = self._id_seleccionado()
        if doc_id is None:
            return
        doc = self.servicio_documentos.obtener_documento(doc_id)
        if doc is None:
            return
        perfil = (
            self.gestor_ajustes.obtener_datos_perfil(self._ambito)
            if self.gestor_ajustes is not None
            else {}
        )
        dec = obtener_decimales_monto_ui()
        ruta_pdf = obtener_directorio_documentos() / f"{doc['numero_correlativo']}.pdf"
        self.renderizador.exportar_documento_pdf(
            ruta_pdf,
            doc,
            perfil_emisor=perfil,
            acento_tema=self._acento(),
            decimales=dec,
        )
        self._ultimo_pdf = ruta_pdf
        img = self.renderizador.renderizar_primera_pagina_imagen(
            doc,
            perfil_emisor=perfil,
            acento_tema=self._acento(),
            decimales=dec,
        )
        mensaje = construir_mensaje_resumen_documento(
            doc,
            formatear_monto_contable(doc["total"], dec),
            emisor_nombre=perfil.get("nombre", ""),
        )
        territorio = (
            self.gestor_ajustes.territorio if self.gestor_ajustes is not None else "VE"
        ) or "VE"
        if canal == "whatsapp":
            uri = construir_uri_whatsapp(str(doc["receptor_telefono"]), mensaje, territorio)
        elif canal == "telegram":
            uri = construir_uri_telegram(
                str(doc["receptor_telegram"]),
                str(doc["receptor_telefono"]),
                mensaje,
                territorio,
            ) or "https://web.telegram.org/"
        else:
            asunto = f"{ETIQUETAS_TIPO_DOCUMENTO.get(str(doc['tipo']), 'Documento')} #{doc['numero_correlativo']}"
            uri = construir_uri_mailto(str(doc["receptor_correo"]), asunto, mensaje)
        compartir_documento_mensajeria(uri, imagen_documento=img, ruta_pdf=ruta_pdf)

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = "personal" if ambito == "personal" else "negocio"
        dec = obtener_decimales_monto_ui()
        docs = self.servicio_documentos.listar_documentos(
            ambito=self._ambito,
            tipo=str(self.cmb_filtro_tipo.currentData() or ""),
            estado=str(self.cmb_filtro_estado.currentData() or ""),
            texto=self.ed_buscar.text().strip(),
        )
        self.tabla.setRowCount(0)
        for d in docs:
            fila = self.tabla.rowCount()
            self.tabla.insertRow(fila)
            aplaz = int(d["conteo_aplazamientos"] or 0)
            vals = (
                str(d["id"]),
                str(d["numero_correlativo"]),
                ETIQUETAS_TIPO_DOCUMENTO.get(str(d["tipo"]), str(d["tipo"])),
                str(d["receptor_nombre"]),
                str(d["fecha_emision"]),
                str(d["fecha_compromiso"]),
                f"{formatear_monto_contable(d['total'], dec)} {d['moneda_codigo']}",
                ETIQUETAS_ESTADO_DOCUMENTO.get(str(d["estado"]), str(d["estado"])),
                f"x{aplaz}" if aplaz > 0 else "",
            )
            for col, txt in enumerate(vals):
                self.tabla.setItem(fila, col, QTableWidgetItem(txt))


__all__ = ["PanelEmitirDocumento", "PanelHistorialDocumentos"]
