"""Panel de configuración de plantillas por tipo de documento con vista previa en vivo."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.renderizador_documentos import (
    OPCIONES_TAMANO_PAPEL,
    RenderizadorDocumentos,
)
from fdc_skema.interfaz.vistas._ayudantes import crear_divisor_vista
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import GestorBaseDatos
from fdc_skema.nucleo.servicio_plantillas import (
    ESTILOS_PREDEFINIDOS_BASE,
    ETIQUETAS_TIPO_PLANTILLA,
    ServicioPlantillas,
    TIPOS_PLANTILLA_POR_AMBITO,
    generar_plantilla_html_ejemplo,
)


def _construir_muestra_documento(
    ambito: str,
    tipo_documento: str,
    plantilla_id: int,
    tamano_papel: str,
    color_primario: str,
    color_secundario: str,
    notas_pie: str,
    mostrar_precios: bool,
) -> dict[str, Any]:
    """Construye un documento de muestra realista para la miniatura en vivo de Configuración."""
    base: dict[str, Any] = {
        "ambito": ambito,
        "tipo": tipo_documento,
        "numero_correlativo": {
            "cotizacion": "COT-0042",
            "factura": "FAC-0128",
            "nota_entrega": "NDE-0085",
            "recibo": "REC-0019",
            "reporte_financiero": "2026-12",
        }.get(tipo_documento, "DOC-0001"),
        "fecha_emision": "2026-12-29",
        "fecha_compromiso": "2027-01-12",
        "receptor_nombre": "Cliente Ejemplo S.A." if ambito == "negocio" else "Carlos Méndez",
        "receptor_documento": "J-30123456-7" if ambito == "negocio" else "V-18.450.210",
        "receptor_telefono": "+58 412 555 0199",
        "receptor_correo": "contacto@ejemplo.com",
        "receptor_direccion": "Av. Principal, Edif. Centro, Piso 2",
        "moneda_codigo": "USD",
        "subtotal": "250.00",
        "descuento_total": "10.00",
        "impuesto_total": "38.40",
        "total": "278.40",
        "estado": "por_confirmar" if tipo_documento == "cotizacion" else "pendiente",
        "plantilla_id": plantilla_id,
        "tamano_papel": tamano_papel,
        "color_primario": color_primario,
        "color_secundario": color_secundario,
        "notas_pie": notas_pie or "Gracias por su preferencia.",
        "mostrar_precios": mostrar_precios,
        "medio_pago": "Transferencia Bancaria",
        "referencia": "REF-99812",
        "lineas": [
            {
                "codigo_sku": "SRV-01",
                "descripcion": "Servicio técnico especializado",
                "unidad": "serv.",
                "cantidad": "2",
                "precio_unitario": "100.00",
                "descuento_pct": "5",
                "impuesto_pct": "16",
                "total_linea": "220.40",
            },
            {
                "codigo_sku": "REP-14",
                "descripcion": "Repuesto certificado estándar",
                "unidad": "und.",
                "cantidad": "1",
                "precio_unitario": "50.00",
                "descuento_pct": "0",
                "impuesto_pct": "16",
                "total_linea": "58.00",
            },
        ],
    }
    if tipo_documento == "reporte_financiero":
        base.update(
            {
                "titulo_reporte": "Reporte Financiero Ejecutivo",
                "subtitulo_reporte": "Periodo auditado: Diciembre 2026 · Moneda base: USD ($)",
                "kpis": [
                    {"etiqueta": "Ingresos", "valor": "$ 4.250,00"},
                    {"etiqueta": "Gastos", "valor": "$ 2.180,00"},
                    {"etiqueta": "Flujo neto", "valor": "$ 2.070,00"},
                    {"etiqueta": "Liquidez", "valor": "$ 8.940,00"},
                ],
                "secciones_tablas": [
                    {
                        "titulo": "Saldos por cuenta",
                        "columnas": ["Cuenta", "Tipo", "Moneda", "Saldo actual"],
                        "filas": [
                            ["Banco Principal", "Banco", "USD", "$ 6.500,00"],
                            ["Caja Operativa", "Efectivo", "USD", "$ 2.440,00"],
                        ],
                    }
                ],
            }
        )
    return base


class DialogoSubirPlantillaPersonalizada(QDialog):
    """Permite subir un membrete gráfico (PNG/JPG/SVG) o una plantilla HTML/CSS segura a la bóveda."""

    def __init__(
        self,
        servicio_plantillas: ServicioPlantillas,
        ambito: str,
        tipo_documento: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.servicio_plantillas = servicio_plantillas
        self.ambito = ambito
        self.tipo_documento = tipo_documento
        self.plantilla_creada_id: int | None = None
        self._ruta_archivo: Path | None = None

        self.setWindowTitle("Subir plantilla personalizada")
        self.setMinimumWidth(480)
        raiz = QVBoxLayout(self)
        form = QFormLayout()

        self.ed_nombre = QLineEdit()
        self.ed_nombre.setPlaceholderText("Ej. Membrete corporativo 2026")
        form.addRow("Nombre:", self.ed_nombre)

        fila_modo = QHBoxLayout()
        self.rb_membrete = QRadioButton("Membrete gráfico (PNG / JPG / SVG)")
        self.rb_html = QRadioButton("Plantilla HTML / CSS (.html)")
        self.rb_membrete.setChecked(True)
        self.rb_membrete.toggled.connect(self._actualizar_controles_modo)
        fila_modo.addWidget(self.rb_membrete)
        fila_modo.addWidget(self.rb_html)
        form.addRow("Modo:", fila_modo)

        fila_arch = QHBoxLayout()
        self.ed_archivo = QLineEdit()
        self.ed_archivo.setReadOnly(True)
        self.btn_elegir = QPushButton("Elegir archivo…")
        self.btn_elegir.clicked.connect(self._elegir_archivo)
        fila_arch.addWidget(self.ed_archivo, 1)
        fila_arch.addWidget(self.btn_elegir)
        form.addRow("Archivo:", fila_arch)

        fila_marg = QHBoxLayout()
        self.spn_sup = QSpinBox()
        self.spn_sup.setRange(0, 120)
        self.spn_sup.setValue(35)
        self.spn_inf = QSpinBox()
        self.spn_inf.setRange(0, 120)
        self.spn_inf.setValue(20)
        self.spn_izq = QSpinBox()
        self.spn_izq.setRange(0, 80)
        self.spn_izq.setValue(15)
        self.spn_der = QSpinBox()
        self.spn_der.setRange(0, 80)
        self.spn_der.setValue(15)
        for rot, spn in (("Sup", self.spn_sup), ("Inf", self.spn_inf), ("Izq", self.spn_izq), ("Der", self.spn_der)):
            spn.setSuffix(" mm")
            fila_marg.addWidget(QLabel(rot))
            fila_marg.addWidget(spn)
        form.addRow("Márgenes:", fila_marg)

        self.chk_membrete_trae_cabecera = QCheckBox(
            "Mi membrete ya incluye logo y datos de cabecera"
        )
        form.addRow("", self.chk_membrete_trae_cabecera)
        raiz.addLayout(form)

        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        botones.accepted.connect(self._guardar)
        botones.rejected.connect(self.reject)
        raiz.addWidget(botones)
        self._actualizar_controles_modo()

    def _actualizar_controles_modo(self) -> None:
        es_membrete = self.rb_membrete.isChecked()
        self.chk_membrete_trae_cabecera.setVisible(es_membrete)

    def _elegir_archivo(self) -> None:
        filtro = (
            "Imágenes de membrete (*.png *.jpg *.jpeg *.svg)"
            if self.rb_membrete.isChecked()
            else "Plantillas HTML (*.html *.htm)"
        )
        ruta, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar plantilla",
            str(Path.home()),
            filtro,
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        self._ruta_archivo = Path(ruta)
        self.ed_archivo.setText(str(self._ruta_archivo))
        if not self.ed_nombre.text().strip():
            self.ed_nombre.setText(self._ruta_archivo.stem)

    def _guardar(self) -> None:
        if self._ruta_archivo is None or not self._ruta_archivo.is_file():
            QMessageBox.warning(self, "FDC-SKEMA", "Selecciona un archivo válido antes de guardar.")
            return
        nombre = self.ed_nombre.text().strip() or self._ruta_archivo.stem
        try:
            if self.rb_membrete.isChecked():
                datos = self._ruta_archivo.read_bytes()
                self.plantilla_creada_id = self.servicio_plantillas.crear_plantilla_membrete(
                    ambito=self.ambito,
                    tipo_documento=self.tipo_documento,
                    nombre=nombre,
                    datos_binarios=datos,
                    nombre_archivo=self._ruta_archivo.name,
                    margen_sup_mm=self.spn_sup.value(),
                    margen_inf_mm=self.spn_inf.value(),
                    margen_izq_mm=self.spn_izq.value(),
                    margen_der_mm=self.spn_der.value(),
                    mostrar_cabecera_perfil=not self.chk_membrete_trae_cabecera.isChecked(),
                )
            else:
                codigo = self._ruta_archivo.read_text(encoding="utf-8")
                self.plantilla_creada_id = self.servicio_plantillas.crear_plantilla_html(
                    ambito=self.ambito,
                    tipo_documento=self.tipo_documento,
                    nombre=nombre,
                    codigo_html=codigo,
                    margen_sup_mm=self.spn_sup.value(),
                    margen_inf_mm=self.spn_inf.value(),
                    margen_izq_mm=self.spn_izq.value(),
                    margen_der_mm=self.spn_der.value(),
                )
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.accept()


class PanelConfiguracionPlantillasAmbito(QWidget):
    """Subsección 'Plantillas y Formato de Documentos' para Personal y Negocio."""

    plantillas_modificadas = Signal()

    def __init__(
        self,
        ambito: str,
        gestor_ajustes: GestorAjustes,
        gestor_bd: GestorBaseDatos | None = None,
        gestor_temas: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.ambito = "negocio" if ambito == "negocio" else "personal"
        self.gestor_ajustes = gestor_ajustes
        self.gestor_bd = gestor_bd
        self.gestor_temas = gestor_temas
        self.renderizador = RenderizadorDocumentos()
        self._color_primario = ""
        self._color_secundario = ""
        self._cargando = False
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(4, 4, 4, 4)

        divisor = crear_divisor_vista(
            Qt.Orientation.Horizontal,
            self.gestor_ajustes,
            f"config_plantillas_{self.ambito}",
            [470, 390],
        )

        izq = QWidget()
        lay_izq = QVBoxLayout(izq)
        form = QFormLayout()
        form.setSpacing(6)

        self.cmb_tipo_doc = QComboBox()
        for tipo in TIPOS_PLANTILLA_POR_AMBITO[self.ambito]:
            self.cmb_tipo_doc.addItem(ETIQUETAS_TIPO_PLANTILLA.get(tipo, tipo), tipo)
        self.cmb_tipo_doc.currentIndexChanged.connect(self._cargar_preferencia_tipo_actual)

        self.cmb_plantilla = QComboBox()
        self.cmb_plantilla.currentIndexChanged.connect(self._al_editar_preferencia)

        self.cmb_papel = QComboBox()
        for cod, nombre in OPCIONES_TAMANO_PAPEL:
            self.cmb_papel.addItem(nombre, cod)
        self.cmb_papel.currentIndexChanged.connect(self._al_editar_preferencia)

        fila_colores = QHBoxLayout()
        self.btn_color_primario = QPushButton("Color primario…")
        self.btn_color_secundario = QPushButton("Color secundario…")
        self.btn_color_tema = QPushButton("Usar acento del tema")
        self.btn_color_primario.clicked.connect(lambda: self._elegir_color("primario"))
        self.btn_color_secundario.clicked.connect(lambda: self._elegir_color("secundario"))
        self.btn_color_tema.clicked.connect(self._usar_color_tema)
        fila_colores.addWidget(self.btn_color_primario)
        fila_colores.addWidget(self.btn_color_secundario)
        fila_colores.addWidget(self.btn_color_tema)

        self.chk_mostrar_precios = QCheckBox(
            "Mostrar valorización/precios en Nota de Entrega"
        )
        self.chk_mostrar_precios.toggled.connect(self._al_editar_preferencia)

        self.ed_notas_pie = QLineEdit()
        self.ed_notas_pie.setPlaceholderText("Pie de página o condiciones predeterminadas…")
        self.ed_notas_pie.textChanged.connect(self._al_editar_preferencia)

        form.addRow("Tipo de documento:", self.cmb_tipo_doc)
        form.addRow("Plantilla predeterminada:", self.cmb_plantilla)
        form.addRow("Tamaño de papel:", self.cmb_papel)
        form.addRow("Colores:", fila_colores)
        form.addRow("", self.chk_mostrar_precios)
        form.addRow("Pie de página:", self.ed_notas_pie)
        lay_izq.addLayout(form)

        fila_pers = QHBoxLayout()
        self.btn_subir_plantilla = QPushButton("Subir plantilla personalizada…")
        self.btn_descargar_html = QPushButton("Descargar HTML base")
        self.btn_eliminar_plantilla = QPushButton("Eliminar personalizada")
        self.btn_subir_plantilla.clicked.connect(self._subir_plantilla)
        self.btn_descargar_html.clicked.connect(self._descargar_html_base)
        self.btn_eliminar_plantilla.clicked.connect(self._eliminar_plantilla_actual)
        fila_pers.addWidget(self.btn_subir_plantilla)
        fila_pers.addWidget(self.btn_descargar_html)
        fila_pers.addWidget(self.btn_eliminar_plantilla)
        lay_izq.addLayout(fila_pers)
        lay_izq.addStretch(1)

        der = QWidget()
        lay_der = QVBoxLayout(der)
        lbl_prev_tit = QLabel("Vista previa en vivo (cabecera automática del perfil)")
        lbl_prev_tit.setStyleSheet("font-weight: 600;")
        lay_der.addWidget(lbl_prev_tit)
        self.lbl_miniatura = QLabel("")
        self.lbl_miniatura.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_miniatura.setMinimumSize(240, 280)
        lay_der.addWidget(self.lbl_miniatura, 1)

        divisor.addWidget(izq)
        divisor.addWidget(der)
        raiz.addWidget(divisor, 1)

    def _bd_disponible(self) -> bool:
        return self.gestor_bd is not None and (
            not self.gestor_bd.tiene_boveda or self.gestor_bd.boveda_desbloqueada
        )

    def _tipo_actual(self) -> str:
        return str(self.cmb_tipo_doc.currentData() or TIPOS_PLANTILLA_POR_AMBITO[self.ambito][0])

    def _acento_tema(self) -> str:
        if self.gestor_temas is not None:
            return self.gestor_temas.paleta_activa().acento
        return "#0F4C81"

    def _poblar_combo_plantillas(self, tipo: str) -> None:
        self.cmb_plantilla.blockSignals(True)
        self.cmb_plantilla.clear()
        for pid, nombre in ESTILOS_PREDEFINIDOS_BASE:
            self.cmb_plantilla.addItem(f"{pid}. {nombre}", str(pid))
        if self._bd_disponible() and self.gestor_bd is not None:
            srv = ServicioPlantillas(self.gestor_bd)
            for item in srv.listar_plantillas(self.ambito, tipo):
                etiq_modo = "Membrete" if item["modo"] == "membrete_imagen" else "HTML"
                self.cmb_plantilla.addItem(
                    f"★ {item['nombre']} ({etiq_modo})",
                    f"personalizada:{item['id']}",
                )
        self.cmb_plantilla.blockSignals(False)

    def cargar_datos(self) -> None:
        self._cargar_preferencia_tipo_actual()

    def _cargar_preferencia_tipo_actual(self) -> None:
        self._cargando = True
        try:
            tipo = self._tipo_actual()
            self._poblar_combo_plantillas(tipo)
            pref = self.gestor_ajustes.obtener_preferencia_plantilla(self.ambito, tipo)
            idx_p = self.cmb_plantilla.findData(pref["seleccion"])
            self.cmb_plantilla.setCurrentIndex(idx_p if idx_p >= 0 else 0)
            idx_pap = self.cmb_papel.findData(pref["tamano_papel"])
            self.cmb_papel.setCurrentIndex(idx_pap if idx_pap >= 0 else 0)
            self._color_primario = pref["color_primario"]
            self._color_secundario = pref["color_secundario"]
            self.chk_mostrar_precios.setChecked(bool(pref["mostrar_precios"]))
            self.chk_mostrar_precios.setVisible(tipo == "nota_entrega")
            self.ed_notas_pie.setText(pref["notas_pie"])
            self._actualizar_estado_eliminar()
        finally:
            self._cargando = False
        self.actualizar_miniatura()

    def _actualizar_estado_eliminar(self) -> None:
        sel = str(self.cmb_plantilla.currentData() or "1")
        self.btn_eliminar_plantilla.setEnabled(sel.startswith("personalizada:"))

    def _al_editar_preferencia(self) -> None:
        if self._cargando:
            return
        self._actualizar_estado_eliminar()
        self.gestor_ajustes.guardar_preferencia_plantilla(
            self.ambito,
            self._tipo_actual(),
            {
                "seleccion": str(self.cmb_plantilla.currentData() or "1"),
                "tamano_papel": str(self.cmb_papel.currentData() or "CARTA"),
                "color_primario": self._color_primario,
                "color_secundario": self._color_secundario,
                "notas_pie": self.ed_notas_pie.text().strip(),
                "mostrar_precios": self.chk_mostrar_precios.isChecked(),
            },
        )
        self.actualizar_miniatura()
        self.plantillas_modificadas.emit()

    def _elegir_color(self, cual: str) -> None:
        actual = self._color_primario if cual == "primario" else self._color_secundario
        color = QColorDialog.getColor(
            QColor(actual or self._acento_tema()),
            parent=self,
            options=QColorDialog.ColorDialogOption.DontUseNativeDialog,
        )
        if not color.isValid():
            return
        if cual == "primario":
            self._color_primario = color.name()
        else:
            self._color_secundario = color.name()
        self._al_editar_preferencia()

    def _usar_color_tema(self) -> None:
        self._color_primario = ""
        self._color_secundario = ""
        self._al_editar_preferencia()

    def _subir_plantilla(self) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            QMessageBox.information(
                self, "FDC-SKEMA", "Desbloquea la bóveda para guardar plantillas personalizadas."
            )
            return
        srv = ServicioPlantillas(self.gestor_bd)
        dlg = DialogoSubirPlantillaPersonalizada(srv, self.ambito, self._tipo_actual(), parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.plantilla_creada_id is None:
            return
        self._poblar_combo_plantillas(self._tipo_actual())
        idx = self.cmb_plantilla.findData(f"personalizada:{dlg.plantilla_creada_id}")
        if idx >= 0:
            self.cmb_plantilla.setCurrentIndex(idx)
        self._al_editar_preferencia()

    def _descargar_html_base(self) -> None:
        tipo = self._tipo_actual()
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar plantilla base HTML de ejemplo",
            str(Path.home() / f"plantilla_{tipo}_fdc_skema.html"),
            "HTML (*.html)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        destino = Path(ruta)
        destino.write_text(generar_plantilla_html_ejemplo(tipo), encoding="utf-8")
        try:
            os.chmod(destino, 0o600)
        except OSError:
            pass
        QMessageBox.information(self, "FDC-SKEMA", f"Plantilla HTML base guardada en {destino}.")

    def _eliminar_plantilla_actual(self) -> None:
        sel = str(self.cmb_plantilla.currentData() or "")
        if not sel.startswith("personalizada:") or not self._bd_disponible() or self.gestor_bd is None:
            return
        pid = int(sel.split(":", 1)[1])
        ServicioPlantillas(self.gestor_bd).eliminar_plantilla(pid)
        self._poblar_combo_plantillas(self._tipo_actual())
        self.cmb_plantilla.setCurrentIndex(0)
        self._al_editar_preferencia()

    def actualizar_miniatura(self) -> None:
        sel = str(self.cmb_plantilla.currentData() or "1")
        plantilla_id = 1
        plantilla_pers: dict[str, Any] | None = None
        if sel.startswith("personalizada:") and self._bd_disponible() and self.gestor_bd is not None:
            pid = int(sel.split(":", 1)[1])
            plantilla_pers = ServicioPlantillas(self.gestor_bd).obtener_plantilla(pid)
        elif sel.isdigit():
            plantilla_id = int(sel)

        muestra = _construir_muestra_documento(
            ambito=self.ambito,
            tipo_documento=self._tipo_actual(),
            plantilla_id=plantilla_id,
            tamano_papel=str(self.cmb_papel.currentData() or "CARTA"),
            color_primario=self._color_primario,
            color_secundario=self._color_secundario,
            notas_pie=self.ed_notas_pie.text().strip(),
            mostrar_precios=self.chk_mostrar_precios.isChecked(),
        )
        perfil = self.gestor_ajustes.obtener_datos_perfil(self.ambito)
        imagen = self.renderizador.renderizar_primera_pagina_imagen(
            muestra,
            perfil_emisor=perfil,
            acento_tema=self._acento_tema(),
            simbolo_principal="$",
            plantilla_personalizada=plantilla_pers,
            resolucion_dpi=150,
        )
        if not imagen.isNull():
            pix = QPixmap.fromImage(imagen).scaled(
                max(220, self.lbl_miniatura.width() - 8),
                max(260, self.lbl_miniatura.height() - 8),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.lbl_miniatura.setPixmap(pix)


__all__ = [
    "DialogoSubirPlantillaPersonalizada",
    "PanelConfiguracionPlantillasAmbito",
]
