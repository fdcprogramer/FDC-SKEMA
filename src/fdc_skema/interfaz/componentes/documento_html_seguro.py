"""Subclase segura de QTextDocument (anti-LFI/SSRF) para plantillas HTML/CSS personalizadas."""

from __future__ import annotations

import html
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from PySide6.QtCore import QRectF, QSizeF, Qt, QUrl
from PySide6.QtGui import QColor, QImage, QPainter, QTextDocument

from fdc_skema.interfaz.traductor_ui import tr
from fdc_skema.nucleo.base_datos import (
    convertir_a_decimal,
    cuantizador_decimales,
    formatear_monto_contable,
)
from fdc_skema.nucleo.servicio_documentos import (
    ETIQUETAS_ESTADO_DOCUMENTO,
    ETIQUETAS_TIPO_DOCUMENTO,
)
from fdc_skema.nucleo.servicio_plantillas import (
    ETIQUETAS_TIPO_PLANTILLA,
    sustituir_variables_html_seguro,
)


class DocumentoHtmlSeguro(QTextDocument):
    """QTextDocument endurecido que bloquea file://, http:// y https:// permitiendo solo skema://."""

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self._recursos_memoria: dict[str, QImage] = {}
        self.recursos_bloqueados: list[str] = []

    def registrar_imagen_memoria(self, uri_skema: str, imagen: QImage) -> bool:
        """Registra una imagen en memoria bajo el esquema interno exclusivo skema://."""
        uri = str(uri_skema or "").strip()
        if not uri.startswith("skema://") or imagen.isNull():
            return False
        self._recursos_memoria[uri] = imagen
        self.addResource(
            QTextDocument.ResourceType.ImageResource,
            QUrl(uri),
            imagen,
        )
        return True

    def loadResource(self, tipo: int, url: QUrl) -> Any:
        esquema = url.scheme().lower()
        uri = url.toString()
        if esquema != "skema" or uri not in self._recursos_memoria:
            self.recursos_bloqueados.append(uri)
            return None
        return self._recursos_memoria[uri]


def _construir_fragmentos_tabla_html(
    documento: dict[str, Any],
    decimales: int,
    idioma: str | None,
) -> tuple[str, str, int, Decimal]:
    tipo = str(documento.get("tipo", "factura")).strip().lower()
    mostrar_precios = bool(documento.get("mostrar_precios", True))

    if tipo == "reporte_financiero":
        secciones = list(documento.get("secciones_tablas") or [])
        if secciones:
            primera = secciones[0]
            encabezados = [str(c) for c in primera.get("columnas", [])]
            cab_html = "<tr>" + "".join(
                f"<th>{html.escape(tr(col, idioma))}</th>" for col in encabezados
            ) + "</tr>"
            filas_html = []
            for sec_idx, sec in enumerate(secciones):
                if sec_idx > 0 and sec.get("titulo"):
                    colspan = max(1, len(encabezados))
                    filas_html.append(
                        f"<tr><td colspan='{colspan}'><strong>{html.escape(str(sec['titulo']))}</strong></td></tr>"
                    )
                for fila in sec.get("filas", []):
                    celdas = "".join(f"<td>{html.escape(str(v))}</td>" for v in fila)
                    filas_html.append(f"<tr>{celdas}</tr>")
            return cab_html, "".join(filas_html), len(filas_html), Decimal("0")

    lineas = list(documento.get("lineas") or [])
    total_unidades = Decimal("0")
    if tipo == "nota_entrega" and not mostrar_precios:
        cab_html = (
            f"<tr><th>#</th><th>{html.escape(tr('SKU', idioma))}</th>"
            f"<th>{html.escape(tr('Descripción', idioma))}</th>"
            f"<th>{html.escape(tr('Unidad', idioma))}</th>"
            f"<th style='text-align:right;'>{html.escape(tr('Cant. Entregada', idioma))}</th></tr>"
        )
        filas_html = []
        for idx, ln in enumerate(lineas, start=1):
            cant = convertir_a_decimal(ln.get("cantidad", "1"))
            total_unidades += cant
            filas_html.append(
                "<tr>"
                f"<td>{idx}</td>"
                f"<td>{html.escape(str(ln.get('codigo_sku', '')))}</td>"
                f"<td>{html.escape(str(ln.get('descripcion', '')))}</td>"
                f"<td>{html.escape(str(ln.get('unidad', 'und.')))}</td>"
                f"<td style='text-align:right;'>{html.escape(formatear_monto_contable(cant, decimales))}</td>"
                "</tr>"
            )
        return cab_html, "".join(filas_html), len(lineas), total_unidades

    cab_html = (
        f"<tr><th>{html.escape(tr('SKU', idioma))}</th>"
        f"<th>{html.escape(tr('Descripción', idioma))}</th>"
        f"<th style='text-align:right;'>{html.escape(tr('Cant.', idioma))}</th>"
        f"<th style='text-align:right;'>{html.escape(tr('P. Unit.', idioma))}</th>"
        f"<th style='text-align:right;'>{html.escape(tr('Desc.%', idioma))}</th>"
        f"<th style='text-align:right;'>{html.escape(tr('Imp.%', idioma))}</th>"
        f"<th style='text-align:right;'>{html.escape(tr('Total', idioma))}</th></tr>"
    )
    filas_html = []
    for ln in lineas:
        cant = convertir_a_decimal(ln.get("cantidad", "1"))
        total_unidades += cant
        filas_html.append(
            "<tr>"
            f"<td>{html.escape(str(ln.get('codigo_sku', '')))}</td>"
            f"<td>{html.escape(str(ln.get('descripcion', '')))}</td>"
            f"<td style='text-align:right;'>{html.escape(formatear_monto_contable(cant, decimales))}</td>"
            f"<td style='text-align:right;'>{html.escape(formatear_monto_contable(ln.get('precio_unitario', '0'), decimales))}</td>"
            f"<td style='text-align:right;'>{html.escape(formatear_monto_contable(ln.get('descuento_pct', '0'), decimales))}</td>"
            f"<td style='text-align:right;'>{html.escape(formatear_monto_contable(ln.get('impuesto_pct', '0'), decimales))}</td>"
            f"<td style='text-align:right;'>{html.escape(formatear_monto_contable(ln.get('total_linea', '0'), decimales))}</td>"
            "</tr>"
        )
    return cab_html, "".join(filas_html), len(lineas), total_unidades


def _construir_bloque_firmas_html(tipo: str, idioma: str | None) -> str:
    if tipo == "nota_entrega":
        return (
            "<table style='width:100%; border-collapse:collapse; margin-top:16px;'><tr>"
            "<td style='width:50%; border:1px solid #334155; padding:8px;'>"
            f"<strong>{html.escape(tr('ENTREGADO POR', idioma))}</strong><br/>"
            f"{html.escape(tr('Nombre', idioma))}: ______________________<br/>"
            f"ID: _______________ &nbsp; {html.escape(tr('Firma', idioma))}: __________</td>"
            "<td style='width:50%; border:1px solid #334155; padding:8px;'>"
            f"<strong>{html.escape(tr('RECIBIDO CONFORME', idioma))}</strong><br/>"
            f"{html.escape(tr('Nombre', idioma))}: ______________________<br/>"
            f"ID/RIF: ____________ &nbsp; {html.escape(tr('Fecha/Hora', idioma))}: ________</td>"
            "</tr></table>"
        )
    if tipo == "recibo":
        return (
            "<div style='margin-top:18px; border:1px solid #334155; padding:8px; width:55%;'>"
            f"<strong>{html.escape(tr('FIRMA DE CONFORMIDAD', idioma))}</strong><br/>"
            f"{html.escape(tr('Nombre y Cédula', idioma))}: ___________________________<br/>"
            f"{html.escape(tr('Firma', idioma))}: ___________________________________</div>"
        )
    if tipo == "cotizacion":
        return (
            "<div style='margin-top:16px; border:1px solid #475569; padding:8px;'>"
            f"<strong>{html.escape(tr('CONDICIONES COMERCIALES Y ACEPTACIÓN DEL PRESUPUESTO', idioma))}</strong><br/>"
            f"{html.escape(tr('Aceptado por', idioma))}: ________________________ &nbsp; "
            f"{html.escape(tr('Fecha', idioma))}: ____________ &nbsp; "
            f"{html.escape(tr('Firma', idioma))}: ________________</div>"
        )
    return ""


def _construir_kpis_html(documento: dict[str, Any]) -> str:
    kpis = list(documento.get("kpis") or [])
    if not kpis:
        return ""
    celdas = "".join(
        "<td style='border:1px solid #cbd5e1; background:#f8fafc; text-align:center; padding:6px;'>"
        f"<span style='font-size:7.5pt; color:#475569;'>{html.escape(str(item.get('etiqueta', '')))}</span><br/>"
        f"<strong style='font-size:10pt; color:#0f172a;'>{html.escape(str(item.get('valor', '')))}</strong>"
        "</td>"
        for item in kpis
    )
    return f"<table style='width:100%; border-collapse:collapse; margin:8px 0;'><tr>{celdas}</tr></table>"


def _registrar_logo_perfil_en_documento(
    doc_seguro: DocumentoHtmlSeguro,
    perfil: dict[str, str],
) -> str:
    ruta_img = str(perfil.get("ruta_imagen") or perfil.get("imagen") or "").strip()
    if not ruta_img or not Path(ruta_img).is_file():
        return ""
    img = QImage(ruta_img)
    if img.isNull():
        return ""
    esc = img.scaled(
        96,
        96,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    if doc_seguro.registrar_imagen_memoria("skema://logo", esc):
        return "<img src='skema://logo' width='56' height='56' />"
    return ""


def _calcular_equivalente_html(
    total_dec: Decimal,
    moneda_secundaria: str,
    tasa_secundaria: Decimal | None,
    simbolo_secundario: str,
    decimales: int,
    idioma: str | None,
) -> str:
    if not moneda_secundaria or tasa_secundaria is None or tasa_secundaria <= Decimal("0"):
        return ""
    paso = cuantizador_decimales(decimales)
    eq = (total_dec * tasa_secundaria).quantize(paso, rounding=ROUND_HALF_UP)
    simb_s = simbolo_secundario or moneda_secundaria
    return f"{tr('Equivalente', idioma)} ({moneda_secundaria}): {simb_s} {formatear_monto_contable(eq, decimales)}"


def _construir_diccionario_variables_texto(
    documento: dict[str, Any],
    perfil: dict[str, str],
    titulo_doc: str,
    estado_lbl: str,
    simb: str,
    moneda: str,
    total_dec: Decimal,
    equiv_txt: str,
    total_reng: int,
    total_unid: Decimal,
    decimales: int,
) -> dict[str, str]:
    tel = str(documento.get("receptor_telefono") or "").strip()
    correo = str(documento.get("receptor_correo") or "").strip()
    contacto_rec = " | ".join(p for p in (tel, correo) if p)
    return {
        "emisor_nombre": str(perfil.get("nombre") or "FDC-SKEMA"),
        "emisor_documento": str(perfil.get("identificacion") or ""),
        "emisor_contacto": str(perfil.get("contacto") or ""),
        "emisor_direccion": str(perfil.get("direccion") or ""),
        "doc_titulo": titulo_doc,
        "doc_numero": str(documento.get("numero_correlativo") or documento.get("periodo_texto") or ""),
        "doc_estado": estado_lbl,
        "doc_fecha": str(documento.get("fecha_emision") or ""),
        "doc_compromiso": str(documento.get("fecha_compromiso") or ""),
        "receptor_nombre": str(documento.get("receptor_nombre") or ""),
        "receptor_documento": str(documento.get("receptor_documento") or ""),
        "receptor_contacto": contacto_rec,
        "receptor_direccion": str(documento.get("receptor_direccion") or ""),
        "subtotal": f"{simb} {formatear_monto_contable(documento.get('subtotal', '0'), decimales)}",
        "descuento": f"{simb} {formatear_monto_contable(documento.get('descuento_total', '0'), decimales)}",
        "impuesto": f"{simb} {formatear_monto_contable(documento.get('impuesto_total', '0'), decimales)}",
        "total": f"{simb} {formatear_monto_contable(total_dec, decimales)} ({moneda})",
        "equivalente_secundario": equiv_txt,
        "total_renglones": str(total_reng),
        "total_unidades": formatear_monto_contable(total_unid, decimales),
        "notas_pie": str(documento.get("notas_pie") or ""),
    }


def construir_documento_html_personalizado(
    plantilla_html: str,
    documento: dict[str, Any],
    perfil_emisor: dict[str, str] | None = None,
    decimales: int = 2,
    moneda_secundaria: str = "",
    tasa_secundaria: Decimal | None = None,
    simbolo_principal: str = "",
    simbolo_secundario: str = "",
    idioma: str | None = None,
) -> DocumentoHtmlSeguro:
    """Construye un DocumentoHtmlSeguro listo para imprimir o renderizar sin accesos externos."""
    perfil = perfil_emisor or {}
    doc_seguro = DocumentoHtmlSeguro()
    logo_html = _registrar_logo_perfil_en_documento(doc_seguro, perfil)

    tipo = str(documento.get("tipo", "factura")).strip().lower()
    titulo_doc = str(documento.get("titulo_reporte") or "").strip() or tr(
        ETIQUETAS_TIPO_DOCUMENTO.get(tipo, ETIQUETAS_TIPO_PLANTILLA.get(tipo, "Documento")),
        idioma,
    ).upper()
    estado_lbl = tr(ETIQUETAS_ESTADO_DOCUMENTO.get(str(documento.get("estado", "")), ""), idioma)
    moneda = str(documento.get("moneda_codigo", "USD"))
    simb = simbolo_principal or moneda
    total_dec = convertir_a_decimal(documento.get("total", "0"))
    equiv_txt = _calcular_equivalente_html(
        total_dec, moneda_secundaria, tasa_secundaria, simbolo_secundario, decimales, idioma
    )
    cab_html, filas_html, total_reng, total_unid = _construir_fragmentos_tabla_html(
        documento, decimales, idioma
    )
    valores_texto = _construir_diccionario_variables_texto(
        documento, perfil, titulo_doc, estado_lbl, simb, moneda, total_dec,
        equiv_txt, total_reng, total_unid, decimales,
    )
    fragmentos_internos = {
        "emisor_logo_img": logo_html,
        "kpis_reporte_html": _construir_kpis_html(documento),
        "tabla_cabecera_html": cab_html,
        "tabla_filas_html": filas_html,
        "bloque_firmas_html": _construir_bloque_firmas_html(tipo, idioma),
    }
    doc_seguro.setHtml(
        sustituir_variables_html_seguro(plantilla_html, valores_texto, fragmentos_internos)
    )
    return doc_seguro


def renderizar_documento_html_imagenes(
    doc_seguro: DocumentoHtmlSeguro,
    ancho_px: int,
    alto_px: int,
    dpi: int = 300,
) -> list[QImage]:
    """Rasteriza cada página de DocumentoHtmlSeguro a QImage respetando la resolución entera."""
    ancho = max(200, int(ancho_px))
    alto = max(200, int(alto_px))
    doc_seguro.setPageSize(QSizeF(ancho, alto))
    total_paginas = max(1, int(doc_seguro.pageCount()))
    dpm = (int(dpi) * 10000) // 254
    imagenes: list[QImage] = []
    for indice in range(total_paginas):
        imagen = QImage(ancho, alto, QImage.Format.Format_ARGB32)
        imagen.setDotsPerMeterX(dpm)
        imagen.setDotsPerMeterY(dpm)
        imagen.fill(QColor("#FFFFFF"))
        pintor = QPainter()
        if pintor.begin(imagen):
            try:
                pintor.translate(0, -(indice * alto))
                doc_seguro.drawContents(pintor, QRectF(0, indice * alto, ancho, alto))
            finally:
                pintor.end()
        imagenes.append(imagen)
    return imagenes


__all__ = [
    "DocumentoHtmlSeguro",
    "construir_documento_html_personalizado",
    "renderizar_documento_html_imagenes",
]
