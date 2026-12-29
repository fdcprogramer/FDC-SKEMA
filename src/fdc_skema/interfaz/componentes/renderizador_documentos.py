"""Motor vectorial semántico (5 tipos × 5 plantillas + membrete/HTML) independiente de DPI."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from PySide6.QtCore import QByteArray, QMarginsF, QRect, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
    QPen,
    QPixmap,
)

from fdc_skema.interfaz.componentes.documento_html_seguro import (
    construir_documento_html_personalizado,
    renderizar_documento_html_imagenes,
)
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
    ESTILOS_PREDEFINIDOS_BASE,
    ETIQUETAS_TIPO_PLANTILLA,
)

RESOLUCION_DPI = 300
PUNTOS_POR_METRO_300DPI = 11811

PLANTILLAS_DOCUMENTO: tuple[tuple[int, str], ...] = ESTILOS_PREDEFINIDOS_BASE

OPCIONES_TAMANO_PAPEL: tuple[tuple[str, str], ...] = (
    ("CARTA", "Carta (Letter)"),
    ("A4", "A4"),
    ("OFICIO", "Oficio (Legal)"),
    ("MEDIA_CARTA", "Media Carta (Statement)"),
    ("A5", "A5"),
    ("TERMICO_80", "Térmico 80 mm"),
    ("TERMICO_58", "Térmico 58 mm"),
)


def mm_a_px(mm_entero: int, dpi: int) -> int:
    """Convierte milímetros enteros a píxeles exactos en el DPI indicado (cero float)."""
    return max(0, (int(mm_entero) * 10 * int(dpi)) // 254)


def escalar_px(px_base_300: int, dpi: int) -> int:
    """Escala una medida diseñada en base 300 DPI a cualquier DPI entero (300, 600, 1200)."""
    return max(1, (int(px_base_300) * max(72, int(dpi))) // 300)


def _es_papel_termico(tamano_papel: str) -> bool:
    return str(tamano_papel or "").strip().upper() in ("TERMICO_80", "TERMICO_58")


def construir_layout_pagina(
    tamano_papel: str,
    cantidad_lineas: int = 1,
    notas_pie: str = "",
    margenes_mm: tuple[int, int, int, int] | None = None,
) -> QPageLayout:
    """Construye el QPageLayout exacto con dimensiones y márgenes enteros."""
    clave = str(tamano_papel or "CARTA").strip().upper()
    if clave in ("TERMICO_80", "TERMICO_58"):
        ancho_mm = 80 if clave == "TERMICO_80" else 58
        nombre = "Termico 80mm" if clave == "TERMICO_80" else "Termico 58mm"
        lineas_notas = max(1, (len(str(notas_pie or "")) // 26) + 1) if notas_pie else 0
        alto_mm = max(130, 110 + (max(1, int(cantidad_lineas)) * 16) + (lineas_notas * 6))
        tamano = QPageSize(
            QSizeF(ancho_mm, alto_mm),
            QPageSize.Unit.Millimeter,
            nombre,
            QPageSize.SizeMatchPolicy.ExactMatch,
        )
        margenes = QMarginsF(4, 4, 4, 4)
    else:
        mapa_estandar = {
            "CARTA": QPageSize.PageSizeId.Letter,
            "A4": QPageSize.PageSizeId.A4,
            "OFICIO": QPageSize.PageSizeId.Legal,
            "MEDIA_CARTA": QPageSize.PageSizeId.Statement,
            "A5": QPageSize.PageSizeId.A5,
        }
        tamano = QPageSize(mapa_estandar.get(clave, QPageSize.PageSizeId.Letter))
        if margenes_mm is not None and len(margenes_mm) == 4:
            m_izq, m_sup, m_der, m_inf = (max(0, int(v)) for v in margenes_mm)
            margenes = QMarginsF(m_izq, m_sup, m_der, m_inf)
        else:
            margen_mm = 8 if clave in ("MEDIA_CARTA", "A5") else 12
            margenes = QMarginsF(margen_mm, margen_mm, margen_mm, margen_mm)

    return QPageLayout(
        tamano,
        QPageLayout.Orientation.Portrait,
        margenes,
        QPageLayout.Unit.Millimeter,
    )


def _fuente_dpi(
    tamano_base_300: int,
    dpi: int,
    negrita: bool = False,
    monoespaciada: bool = False,
) -> QFont:
    fuente = QFont("Monospace" if monoespaciada else "Sans Serif")
    fuente.setPixelSize(max(8, escalar_px(tamano_base_300, dpi)))
    fuente.setBold(negrita)
    return fuente


def _cargar_imagen_membrete(plantilla_pers: dict[str, Any] | None) -> QImage:
    if not isinstance(plantilla_pers, dict):
        return QImage()
    if str(plantilla_pers.get("modo") or "") != "membrete_imagen":
        return QImage()
    binario = plantilla_pers.get("contenido_binario")
    if isinstance(binario, (bytes, bytearray)) and binario:
        img = QImage()
        if img.loadFromData(QByteArray(bytes(binario))):
            return img
    svg_txt = str(plantilla_pers.get("contenido_texto") or "").strip()
    if svg_txt:
        img = QImage()
        if img.loadFromData(QByteArray(svg_txt.encode("utf-8"))):
            return img
    return QImage()


def _margenes_desde_plantilla(plantilla_pers: dict[str, Any] | None) -> tuple[int, int, int, int] | None:
    if not isinstance(plantilla_pers, dict):
        return None
    return (
        int(plantilla_pers.get("margen_izq_mm", 15)),
        int(plantilla_pers.get("margen_sup_mm", 35)),
        int(plantilla_pers.get("margen_der_mm", 15)),
        int(plantilla_pers.get("margen_inf_mm", 20)),
    )


class RenderizadorDocumentos:
    """Dibuja los 5 tipos de documentos en sus 5 plantillas o plantillas personalizadas en cualquier DPI."""

    def _color_primario(self, documento: dict[str, Any], acento_tema: str) -> QColor:
        color_txt = str(documento.get("color_primario") or "").strip() or acento_tema or "#0F4C81"
        color = QColor(color_txt)
        return color if color.isValid() else QColor("#0F4C81")

    def _color_secundario(self, documento: dict[str, Any], primario: QColor) -> QColor:
        sec_txt = str(documento.get("color_secundario") or "").strip()
        if sec_txt:
            color = QColor(sec_txt)
            if color.isValid():
                return color
        return primario.lighter(160)

    @staticmethod
    def _pintar_fondo_membrete(
        pintor: QPainter,
        rect_pagina_completa: QRect,
        imagen_membrete: QImage,
    ) -> None:
        if imagen_membrete.isNull():
            return
        pintor.drawImage(rect_pagina_completa, imagen_membrete)

    @staticmethod
    def _resolver_ruta_logo(perfil_emisor: dict[str, str]) -> str:
        return str(perfil_emisor.get("ruta_imagen") or perfil_emisor.get("imagen") or "").strip()

    @staticmethod
    def _titulo_semantico_documento(documento: dict[str, Any], idioma: str | None) -> str:
        tipo = str(documento.get("tipo") or "factura").strip().lower()
        if tipo == "reporte_financiero":
            custom = str(documento.get("titulo_reporte") or "").strip()
            return (custom or tr("Reporte Financiero", idioma)).upper()
        if tipo == "cotizacion":
            return tr("Cotización", idioma).upper()
        if tipo == "nota_entrega":
            return tr("Nota de Entrega", idioma).upper()
        if tipo == "recibo":
            return tr("Recibo", idioma).upper()
        return tr(
            ETIQUETAS_TIPO_DOCUMENTO.get(tipo, ETIQUETAS_TIPO_PLANTILLA.get(tipo, "Factura")),
            idioma,
        ).upper()

    def _definir_columnas_documento(
        self,
        documento: dict[str, Any],
        plantilla: int,
        es_termico: bool,
        idioma: str | None,
    ) -> tuple[tuple[str, int, Qt.AlignmentFlag], ...]:
        tipo = str(documento.get("tipo") or "factura").strip().lower()
        mostrar_precios = bool(documento.get("mostrar_precios", True))

        if es_termico or plantilla == 5:
            if tipo == "nota_entrega" and not mostrar_precios:
                return (
                    (tr("Descripción", idioma), 75, Qt.AlignmentFlag.AlignLeft),
                    (tr("Cant.", idioma), 25, Qt.AlignmentFlag.AlignRight),
                )
            return (
                (tr("Descripción", idioma), 58, Qt.AlignmentFlag.AlignLeft),
                (tr("Cant.", idioma), 16, Qt.AlignmentFlag.AlignRight),
                (tr("Total", idioma), 26, Qt.AlignmentFlag.AlignRight),
            )

        if tipo == "nota_entrega":
            if not mostrar_precios:
                return (
                    ("#", 7, Qt.AlignmentFlag.AlignCenter),
                    (tr("SKU", idioma), 16, Qt.AlignmentFlag.AlignLeft),
                    (tr("Descripción", idioma), 51, Qt.AlignmentFlag.AlignLeft),
                    (tr("Unidad", idioma), 12, Qt.AlignmentFlag.AlignCenter),
                    (tr("Cant. Entregada", idioma), 14, Qt.AlignmentFlag.AlignRight),
                )
            return (
                ("#", 6, Qt.AlignmentFlag.AlignCenter),
                (tr("SKU", idioma), 13, Qt.AlignmentFlag.AlignLeft),
                (tr("Descripción", idioma), 39, Qt.AlignmentFlag.AlignLeft),
                (tr("Unidad", idioma), 10, Qt.AlignmentFlag.AlignCenter),
                (tr("Cant.", idioma), 10, Qt.AlignmentFlag.AlignRight),
                (tr("P. Unit.", idioma), 11, Qt.AlignmentFlag.AlignRight),
                (tr("Subtotal", idioma), 11, Qt.AlignmentFlag.AlignRight),
            )

        if tipo == "cotizacion":
            return (
                (tr("Código", idioma), 12, Qt.AlignmentFlag.AlignLeft),
                (tr("Descripción de producto / servicio", idioma), 40, Qt.AlignmentFlag.AlignLeft),
                (tr("Cant.", idioma), 10, Qt.AlignmentFlag.AlignRight),
                (tr("Precio Unit.", idioma), 14, Qt.AlignmentFlag.AlignRight),
                (tr("% Desc.", idioma), 9, Qt.AlignmentFlag.AlignRight),
                (tr("Subtotal", idioma), 15, Qt.AlignmentFlag.AlignRight),
            )

        if tipo == "recibo":
            return (
                (tr("Concepto / Detalle del pago", idioma), 64, Qt.AlignmentFlag.AlignLeft),
                (tr("Cant.", idioma), 12, Qt.AlignmentFlag.AlignRight),
                (tr("Monto", idioma), 24, Qt.AlignmentFlag.AlignRight),
            )

        # Factura (fiscal detallada)
        if plantilla == 3:
            return (
                (tr("SKU", idioma), 11, Qt.AlignmentFlag.AlignLeft),
                (tr("Descripción", idioma), 35, Qt.AlignmentFlag.AlignLeft),
                (tr("Cant.", idioma), 9, Qt.AlignmentFlag.AlignRight),
                (tr("P. Unit.", idioma), 14, Qt.AlignmentFlag.AlignRight),
                (tr("Desc.%", idioma), 9, Qt.AlignmentFlag.AlignRight),
                (tr("Imp.%", idioma), 8, Qt.AlignmentFlag.AlignRight),
                (tr("Total", idioma), 14, Qt.AlignmentFlag.AlignRight),
            )
        return (
            (tr("Descripción", idioma), 46, Qt.AlignmentFlag.AlignLeft),
            (tr("Cant.", idioma), 10, Qt.AlignmentFlag.AlignRight),
            (tr("P. Unit.", idioma), 15, Qt.AlignmentFlag.AlignRight),
            (tr("Desc.%", idioma), 7, Qt.AlignmentFlag.AlignRight),
            (tr("Imp.%", idioma), 7, Qt.AlignmentFlag.AlignRight),
            (tr("Total", idioma), 15, Qt.AlignmentFlag.AlignRight),
        )

    def _extraer_celdas_fila(
        self,
        indice_uno: int,
        linea: dict[str, Any],
        documento: dict[str, Any],
        plantilla: int,
        es_termico: bool,
        decimales: int,
    ) -> list[str]:
        tipo = str(documento.get("tipo") or "factura").strip().lower()
        mostrar_precios = bool(documento.get("mostrar_precios", True))
        cant_txt = formatear_monto_contable(linea.get("cantidad", "1"), decimales)
        p_unit_txt = formatear_monto_contable(linea.get("precio_unitario", "0"), decimales)
        desc_txt = formatear_monto_contable(linea.get("descuento_pct", "0"), decimales)
        imp_txt = formatear_monto_contable(linea.get("impuesto_pct", "0"), decimales)
        tot_txt = formatear_monto_contable(linea.get("total_linea", "0"), decimales)
        sku = str(linea.get("codigo_sku") or "")
        desc = str(linea.get("descripcion") or "")
        unidad = str(linea.get("unidad") or "und.")

        if es_termico or plantilla == 5:
            if tipo == "nota_entrega" and not mostrar_precios:
                return [desc, cant_txt]
            return [desc, cant_txt, tot_txt]
        if tipo == "nota_entrega":
            if not mostrar_precios:
                return [str(indice_uno), sku, desc, unidad, cant_txt]
            return [str(indice_uno), sku, desc, unidad, cant_txt, p_unit_txt, tot_txt]
        if tipo == "cotizacion":
            return [sku, desc, cant_txt, p_unit_txt, desc_txt, tot_txt]
        if tipo == "recibo":
            return [desc, cant_txt, tot_txt]
        if plantilla == 3:
            return [sku, desc, cant_txt, p_unit_txt, desc_txt, imp_txt, tot_txt]
        return [desc, cant_txt, p_unit_txt, desc_txt, imp_txt, tot_txt]

    def _pintar_cabecera_tabla_generica(
        self,
        pintor: QPainter,
        rect: QRect,
        y: int,
        proporciones: tuple[tuple[str, int, Qt.AlignmentFlag], ...],
        plantilla: int,
        color_primario: QColor,
        es_termico: bool,
        dpi: int,
    ) -> tuple[int, list[tuple[str, int, int, Qt.AlignmentFlag]]]:
        ancho = rect.width()
        x0 = rect.left()
        alto_cab = escalar_px(52 if (es_termico or plantilla == 5) else 64, dpi)
        cols: list[tuple[str, int, int, Qt.AlignmentFlag]] = []
        cursor_x = x0
        for idx, (titulo, pct, alin) in enumerate(proporciones):
            cw = (ancho * pct) // 100 if idx < len(proporciones) - 1 else (x0 + ancho - cursor_x)
            cols.append((titulo, cursor_x, cw, alin))
            cursor_x += cw

        if es_termico or plantilla == 5:
            pintor.setPen(QPen(QColor("#1E293B"), escalar_px(2, dpi)))
            pintor.drawLine(x0, y + alto_cab, x0 + ancho, y + alto_cab)
            pintor.setPen(QColor("#0F172A"))
        elif plantilla in (1, 3, 4):
            pintor.fillRect(QRect(x0, y, ancho, alto_cab), color_primario)
            pintor.setPen(QColor("#FFFFFF"))
        else:
            pintor.setPen(QPen(QColor("#334155"), escalar_px(2, dpi)))
            pintor.drawLine(x0, y, x0 + ancho, y)
            pintor.drawLine(x0, y + alto_cab, x0 + ancho, y + alto_cab)
            pintor.setPen(QColor("#0F172A"))

        pintor.setFont(_fuente_dpi(24 if (es_termico or plantilla == 5) else 28, dpi, negrita=True))
        pad = escalar_px(8, dpi)
        for titulo, cx, cw, alin in cols:
            pintor.drawText(
                QRect(cx + pad, y, max(10, cw - pad * 2), alto_cab),
                alin | Qt.AlignmentFlag.AlignVCenter,
                titulo,
            )
        return y + alto_cab, cols

    def _pintar_encabezado_termico(
        self,
        pintor: QPainter,
        x0: int,
        y: int,
        ancho: int,
        documento: dict[str, Any],
        datos_emisor: tuple[str, str, str, str],
        tipo_lbl: str,
        correlativo: str,
        estado_lbl: str,
        color_primario: QColor,
        dpi: int,
        idioma: str | None,
        mostrar_cabecera_perfil: bool,
    ) -> int:
        emisor_nombre, emisor_id, emisor_contacto, emisor_dir = datos_emisor
        pintor.setPen(QColor("#0F172A"))
        if mostrar_cabecera_perfil:
            pintor.setFont(_fuente_dpi(32, dpi, negrita=True))
            pintor.drawText(QRect(x0, y, ancho, escalar_px(44, dpi)), Qt.AlignmentFlag.AlignCenter, emisor_nombre)
            y += escalar_px(42, dpi)
            pintor.setFont(_fuente_dpi(22, dpi))
            for dato_em in (emisor_id, emisor_contacto, emisor_dir):
                if dato_em:
                    pintor.drawText(QRect(x0, y, ancho, escalar_px(30, dpi)), Qt.AlignmentFlag.AlignCenter, dato_em)
                    y += escalar_px(28, dpi)
        pintor.setPen(QPen(color_primario, escalar_px(3, dpi)))
        pintor.drawLine(x0, y + escalar_px(4, dpi), x0 + ancho, y + escalar_px(4, dpi))
        y += escalar_px(14, dpi)
        pintor.setPen(QColor("#0F172A"))
        pintor.setFont(_fuente_dpi(28, dpi, negrita=True))
        titulo_comp = f"{tipo_lbl} #{correlativo}" if correlativo else tipo_lbl
        pintor.drawText(QRect(x0, y, ancho, escalar_px(38, dpi)), Qt.AlignmentFlag.AlignCenter, titulo_comp)
        y += escalar_px(38, dpi)
        pintor.setFont(_fuente_dpi(22, dpi))
        meta_txt = f"{tr('Emisión', idioma)}: {documento.get('fecha_emision', '')} · {estado_lbl}".strip(" ·")
        pintor.drawText(QRect(x0, y, ancho, escalar_px(32, dpi)), Qt.AlignmentFlag.AlignCenter, meta_txt)
        y += escalar_px(32, dpi)
        if documento.get("receptor_nombre"):
            pintor.drawText(
                QRect(x0, y, ancho, escalar_px(32, dpi)),
                Qt.AlignmentFlag.AlignLeft,
                f"{tr('Receptor', idioma)}: {documento.get('receptor_nombre', '')}",
            )
            y += escalar_px(32, dpi)
        return y + escalar_px(8, dpi)

    def _pintar_bloque_emisor_paginado(
        self,
        pintor: QPainter,
        x0: int,
        y: int,
        ancho_izq: int,
        datos_emisor: tuple[str, str, str, str],
        ruta_logo: str,
        plantilla: int,
        color_primario: QColor,
        dpi: int,
    ) -> int:
        emisor_nombre, emisor_id, emisor_contacto, emisor_dir = datos_emisor
        logo_offset = 0
        if ruta_logo and Path(ruta_logo).is_file():
            pix = QPixmap(ruta_logo)
            if not pix.isNull():
                lado = escalar_px(165, dpi)
                esc = pix.scaled(lado, lado, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                pintor.drawPixmap(x0, y, esc)
                logo_offset = esc.width() + escalar_px(22, dpi)
        pintor.setPen(color_primario if plantilla != 2 else QColor("#0F172A"))
        pintor.setFont(_fuente_dpi(46, dpi, negrita=True))
        pintor.drawText(
            QRect(x0 + logo_offset, y, max(40, ancho_izq - logo_offset), escalar_px(62, dpi)),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            emisor_nombre,
        )
        pintor.setPen(QColor("#334155"))
        pintor.setFont(_fuente_dpi(26, dpi))
        y_em = y + escalar_px(64, dpi)
        for texto_em in (emisor_id, emisor_contacto, emisor_dir):
            if texto_em:
                pintor.drawText(
                    QRect(x0 + logo_offset, y_em, max(40, ancho_izq - logo_offset), escalar_px(38, dpi)),
                    Qt.AlignmentFlag.AlignLeft,
                    texto_em,
                )
                y_em += escalar_px(36, dpi)
        return y_em

    def _pintar_caja_titulo_documento(
        self,
        pintor: QPainter,
        x_der: int,
        y: int,
        ancho_der: int,
        documento: dict[str, Any],
        tipo: str,
        tipo_lbl: str,
        correlativo: str,
        estado_lbl: str,
        plantilla: int,
        color_primario: QColor,
        dpi: int,
        idioma: str | None,
    ) -> int:
        alto_caja = escalar_px(188, dpi)
        caja_doc = QRect(x_der, y, ancho_der, alto_caja)
        if plantilla in (1, 3):
            pintor.setPen(QPen(color_primario, escalar_px(3, dpi)))
            pintor.drawRect(caja_doc)
        elif plantilla == 2:
            pintor.setPen(QPen(QColor("#94A3B8"), escalar_px(2, dpi)))
            pintor.drawLine(x_der, y + alto_caja, x_der + ancho_der, y + alto_caja)
        else:
            pintor.setBrush(QColor("#F1F5F9"))
            pintor.setPen(QPen(color_primario, escalar_px(2, dpi)))
            pintor.drawRoundedRect(caja_doc, escalar_px(12, dpi), escalar_px(12, dpi))
            pintor.setBrush(Qt.BrushStyle.NoBrush)

        pad_c = escalar_px(16, dpi)
        pintor.setPen(color_primario if plantilla != 2 else QColor("#0F172A"))
        pintor.setFont(_fuente_dpi(36, dpi, negrita=True))
        pintor.drawText(
            QRect(x_der + pad_c, y + escalar_px(10, dpi), ancho_der - pad_c * 2, escalar_px(48, dpi)),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            tipo_lbl,
        )
        pintor.setPen(QColor("#0F172A"))
        pintor.setFont(_fuente_dpi(30, dpi, negrita=True, monoespaciada=(plantilla == 3)))
        corr_txt = f"#{correlativo}" if (correlativo and tipo != "reporte_financiero") else correlativo
        pintor.drawText(QRect(x_der + pad_c, y + escalar_px(60, dpi), ancho_der - pad_c * 2, escalar_px(40, dpi)), Qt.AlignmentFlag.AlignRight, corr_txt)
        pintor.setFont(_fuente_dpi(24, dpi))
        pintor.setPen(QColor("#475569"))
        rot_comp = {
            "cotizacion": tr("Válida hasta", idioma),
            "factura": tr("Vencimiento", idioma),
            "nota_entrega": tr("Despacho", idioma),
            "recibo": tr("Fecha pago", idioma),
            "reporte_financiero": tr("Moneda base", idioma),
        }.get(tipo, tr("Compromiso", idioma))
        val_comp = str(documento.get("moneda_codigo", "USD")) if tipo == "reporte_financiero" else str(documento.get("fecha_compromiso", ""))
        pintor.drawText(
            QRect(x_der + pad_c, y + escalar_px(104, dpi), ancho_der - pad_c * 2, escalar_px(34, dpi)),
            Qt.AlignmentFlag.AlignRight,
            f"{tr('Emisión', idioma)}: {documento.get('fecha_emision', '')}",
        )
        linea_meta = f"{rot_comp}: {val_comp}" + (f" · {estado_lbl}" if estado_lbl else "")
        pintor.drawText(
            QRect(x_der + pad_c, y + escalar_px(140, dpi), ancho_der - pad_c * 2, escalar_px(34, dpi)),
            Qt.AlignmentFlag.AlignRight,
            linea_meta,
        )
        return alto_caja

    def _pintar_encabezado_documento(
        self,
        pintor: QPainter,
        rect: QRect,
        documento: dict[str, Any],
        perfil_emisor: dict[str, str],
        plantilla: int,
        color_primario: QColor,
        color_secundario: QColor,
        es_termico: bool,
        dpi: int,
        idioma: str | None,
        mostrar_cabecera_perfil: bool = True,
    ) -> int:
        x0 = rect.left()
        y = rect.top()
        ancho = rect.width()
        tipo = str(documento.get("tipo") or "factura").strip().lower()

        if plantilla == 4 and not es_termico:
            franja_w = escalar_px(26, dpi)
            pintor.fillRect(QRect(x0, y, franja_w, rect.height()), color_primario)
            x0 += franja_w + escalar_px(22, dpi)
            ancho -= franja_w + escalar_px(22, dpi)

        tipo_lbl = self._titulo_semantico_documento(documento, idioma)
        correlativo = str(documento.get("numero_correlativo") or documento.get("periodo_texto") or "")
        estado_lbl = tr(ETIQUETAS_ESTADO_DOCUMENTO.get(str(documento.get("estado", "")), ""), idioma)
        datos_emisor = (
            (perfil_emisor.get("nombre") or "FDC-SKEMA").strip(),
            (perfil_emisor.get("identificacion") or "").strip(),
            (perfil_emisor.get("contacto") or "").strip(),
            (perfil_emisor.get("direccion") or "").strip(),
        )
        if es_termico or plantilla == 5:
            return self._pintar_encabezado_termico(
                pintor, x0, y, ancho, documento, datos_emisor, tipo_lbl, correlativo,
                estado_lbl, color_primario, dpi, idioma, mostrar_cabecera_perfil,
            )

        ancho_izq = (ancho * 57) // 100
        ancho_der = ancho - ancho_izq - escalar_px(20, dpi)
        x_der = x0 + ancho_izq + escalar_px(20, dpi)
        y_em = (
            self._pintar_bloque_emisor_paginado(
                pintor, x0, y, ancho_izq, datos_emisor, self._resolver_ruta_logo(perfil_emisor),
                plantilla, color_primario, dpi,
            )
            if mostrar_cabecera_perfil
            else y
        )
        alto_caja = self._pintar_caja_titulo_documento(
            pintor, x_der, y, ancho_der, documento, tipo, tipo_lbl, correlativo,
            estado_lbl, plantilla, color_primario, dpi, idioma,
        )
        y = max(y + alto_caja + escalar_px(16, dpi), y_em + escalar_px(16, dpi))
        pintor.setPen(QPen(color_primario if plantilla != 2 else QColor("#CBD5E1"), escalar_px(2, dpi)))
        pintor.drawLine(x0, y, x0 + ancho, y)
        y += escalar_px(18, dpi)
        return self._pintar_bloque_semantico_superior(
            pintor, x0, y, ancho, documento, plantilla, color_primario, color_secundario, dpi, idioma
        )

    def _pintar_bloque_semantico_superior(
        self,
        pintor: QPainter,
        x0: int,
        y: int,
        ancho: int,
        documento: dict[str, Any],
        plantilla: int,
        color_primario: QColor,
        color_secundario: QColor,
        dpi: int,
        idioma: str | None,
    ) -> int:
        tipo = str(documento.get("tipo") or "factura").strip().lower()
        if tipo == "reporte_financiero":
            subtitulo = str(documento.get("subtitulo_reporte") or "").strip()
            if subtitulo:
                pintor.setFont(_fuente_dpi(25, dpi))
                pintor.setPen(QColor("#334155"))
                pintor.drawText(QRect(x0, y, ancho, escalar_px(36, dpi)), Qt.AlignmentFlag.AlignLeft, subtitulo)
                y += escalar_px(40, dpi)
            kpis = list(documento.get("kpis") or [])
            if kpis:
                y = self._pintar_franja_kpis(
                    pintor, x0, y, ancho, kpis, plantilla, color_primario, color_secundario, dpi
                )
            return y

        if tipo == "recibo":
            simb = str(documento.get("_simbolo_principal") or documento.get("moneda_codigo") or "USD")
            dec = int(documento.get("_decimales", 2))
            total_txt = f"{simb} {formatear_monto_contable(documento.get('total', '0'), dec)} ({documento.get('moneda_codigo', 'USD')})"
            alto_rec = escalar_px(150, dpi)
            if plantilla != 2:
                pintor.fillRect(QRect(x0, y, ancho, alto_rec), QColor("#F8FAFC"))
            pintor.setPen(QPen(color_primario if plantilla != 2 else QColor("#475569"), escalar_px(2, dpi)))
            pintor.drawRect(QRect(x0, y, ancho, alto_rec))
            pad = escalar_px(16, dpi)
            pintor.setFont(_fuente_dpi(28, dpi, negrita=True))
            pintor.setPen(QColor("#0F172A"))
            pintor.drawText(
                QRect(x0 + pad, y + escalar_px(12, dpi), (ancho * 62) // 100, escalar_px(38, dpi)),
                Qt.AlignmentFlag.AlignLeft,
                f"{tr('Recibí de / Entregado a', idioma)}: {documento.get('receptor_nombre', '')}",
            )
            pintor.setPen(color_primario if plantilla != 2 else QColor("#0F172A"))
            pintor.drawText(
                QRect(x0 + (ancho * 62) // 100, y + escalar_px(12, dpi), (ancho * 38) // 100 - pad, escalar_px(38, dpi)),
                Qt.AlignmentFlag.AlignRight,
                f"{tr('POR', idioma)}: {total_txt}",
            )
            pintor.setFont(_fuente_dpi(24, dpi))
            pintor.setPen(QColor("#334155"))
            medio = str(documento.get("medio_pago") or tr("Pago directo", idioma))
            ref = str(documento.get("referencia") or documento.get("numero_correlativo") or "")
            pintor.drawText(
                QRect(x0 + pad, y + escalar_px(58, dpi), ancho - pad * 2, escalar_px(36, dpi)),
                Qt.AlignmentFlag.AlignLeft,
                f"ID: {documento.get('receptor_documento', '—')}  |  {tr('Medio de pago', idioma)}: {medio}  |  {tr('Ref.', idioma)}: {ref}",
            )
            pintor.drawText(
                QRect(x0 + pad, y + escalar_px(100, dpi), ancho - pad * 2, escalar_px(36, dpi)),
                Qt.AlignmentFlag.AlignLeft,
                f"{tr('Por concepto de', idioma)}: {tr('Ver detalle de conceptos a continuación', idioma)}",
            )
            return y + alto_rec + escalar_px(16, dpi)

        # Cotización, Factura y Nota de Entrega
        etiqueta_rec = {
            "cotizacion": tr("Cliente / Destinatario de Oferta", idioma),
            "factura": tr("Cliente Fiscal / Receptor", idioma),
            "nota_entrega": tr("Destinatario de Despacho", idioma),
        }.get(tipo, tr("Receptor / Cliente", idioma))

        pintor.setFont(_fuente_dpi(27, dpi, negrita=True))
        pintor.setPen(QColor("#0F172A"))
        pintor.drawText(
            QRect(x0, y, ancho, escalar_px(36, dpi)),
            Qt.AlignmentFlag.AlignLeft,
            f"{etiqueta_rec}: {documento.get('receptor_nombre', '')}",
        )
        y += escalar_px(38, dpi)
        pintor.setFont(_fuente_dpi(24, dpi))
        pintor.setPen(QColor("#334155"))
        detalles = []
        if documento.get("receptor_documento"):
            detalles.append(f"ID/RIF: {documento['receptor_documento']}")
        if documento.get("receptor_telefono"):
            detalles.append(f"Tel: {documento['receptor_telefono']}")
        if documento.get("receptor_correo"):
            detalles.append(str(documento["receptor_correo"]))
        if tipo == "factura":
            cond = tr("Contado", idioma) if str(documento.get("estado")) == "pagado" else tr("Crédito / Por cobrar", idioma)
            detalles.append(f"{tr('Condición', idioma)}: {cond}")
        if detalles:
            pintor.drawText(QRect(x0, y, ancho, escalar_px(34, dpi)), Qt.AlignmentFlag.AlignLeft, "  |  ".join(detalles))
            y += escalar_px(36, dpi)
        if documento.get("receptor_direccion") or tipo == "nota_entrega":
            pref_dir = f"{tr('Dirección de Entrega', idioma)}: " if tipo == "nota_entrega" else f"{tr('Dirección', idioma)}: "
            val_dir = str(documento.get("receptor_direccion") or "—")
            pintor.drawText(QRect(x0, y, ancho, escalar_px(34, dpi)), Qt.AlignmentFlag.AlignLeft, f"{pref_dir}{val_dir}")
            y += escalar_px(36, dpi)
        return y + escalar_px(12, dpi)

    def _pintar_franja_kpis(
        self,
        pintor: QPainter,
        x0: int,
        y: int,
        ancho: int,
        kpis: list[dict[str, str]],
        plantilla: int,
        color_primario: QColor,
        color_secundario: QColor,
        dpi: int,
    ) -> int:
        n = min(len(kpis), 6)
        if n <= 0:
            return y
        sep = escalar_px(12, dpi)
        ancho_tarj = (ancho - sep * (n - 1)) // n
        alto_tarj = escalar_px(110, dpi)
        for idx, item in enumerate(kpis[:n]):
            tx = x0 + idx * (ancho_tarj + sep)
            rect_t = QRect(tx, y, ancho_tarj, alto_tarj)
            if plantilla != 2:
                pintor.fillRect(rect_t, QColor("#F8FAFC"))
            borde = color_primario if plantilla in (1, 4) else QColor("#CBD5E1")
            pintor.setPen(QPen(borde, escalar_px(2, dpi)))
            if plantilla == 4:
                pintor.drawRoundedRect(rect_t, escalar_px(10, dpi), escalar_px(10, dpi))
            else:
                pintor.drawRect(rect_t)
            pintor.setFont(_fuente_dpi(21, dpi))
            pintor.setPen(QColor("#475569"))
            pintor.drawText(
                QRect(tx + escalar_px(6, dpi), y + escalar_px(12, dpi), ancho_tarj - escalar_px(12, dpi), escalar_px(32, dpi)),
                Qt.AlignmentFlag.AlignCenter,
                str(item.get("etiqueta", "")),
            )
            pintor.setFont(_fuente_dpi(26, dpi, negrita=True, monoespaciada=(plantilla == 3)))
            pintor.setPen(color_primario if plantilla in (1, 4) else QColor("#0F172A"))
            pintor.drawText(
                QRect(tx + escalar_px(6, dpi), y + escalar_px(48, dpi), ancho_tarj - escalar_px(12, dpi), escalar_px(46, dpi)),
                Qt.AlignmentFlag.AlignCenter,
                str(item.get("valor", "")),
            )
        return y + alto_tarj + escalar_px(20, dpi)

    def _pintar_bloque_totales_y_pie(
        self,
        pintor: QPainter,
        rect: QRect,
        y: int,
        documento: dict[str, Any],
        plantilla: int,
        color_primario: QColor,
        es_termico: bool,
        dpi: int,
        decimales: int,
        moneda_secundaria: str,
        tasa_secundaria: Decimal | None,
        simbolo_principal: str,
        simbolo_secundario: str,
        idioma: str | None,
    ) -> int:
        x0 = rect.left()
        ancho = rect.width()
        if plantilla == 4 and not es_termico:
            despl = escalar_px(48, dpi)
            x0 += despl
            ancho -= despl

        tipo = str(documento.get("tipo") or "factura").strip().lower()
        mostrar_precios = bool(documento.get("mostrar_precios", True))
        lineas = list(documento.get("lineas") or [])
        y += escalar_px(14, dpi)

        if tipo == "reporte_financiero":
            sello = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")
            notas = str(documento.get("notas_pie") or "").strip()
            pie_txt = f"{notas}\n" if notas else ""
            pie_txt += f"{tr('Sello de integridad temporal FDC-SKEMA', idioma)}: {sello}"
            pintor.setFont(_fuente_dpi(22, dpi))
            pintor.setPen(QColor("#475569"))
            pintor.drawText(QRect(x0, y, ancho, escalar_px(80, dpi)), Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap, pie_txt)
            return y + escalar_px(80, dpi)

        if tipo == "nota_entrega":
            total_unid = sum((convertir_a_decimal(ln.get("cantidad", "1")) for ln in lineas), Decimal("0"))
            resumen_log = (
                f"{tr('Total de renglones', idioma)}: {len(lineas)}   |   "
                f"{tr('Unidades entregadas', idioma)}: {formatear_monto_contable(total_unid, decimales)}"
            )
            pintor.setFont(_fuente_dpi(26 if not es_termico else 22, dpi, negrita=True))
            pintor.setPen(QColor("#0F172A"))
            pintor.drawText(QRect(x0, y, ancho, escalar_px(38, dpi)), Qt.AlignmentFlag.AlignLeft, resumen_log)
            y += escalar_px(42, dpi)
            if mostrar_precios:
                y = self._pintar_caja_totales_monetarios(
                    pintor, x0, y, ancho, documento, plantilla, color_primario, es_termico, dpi,
                    decimales, moneda_secundaria, tasa_secundaria, simbolo_principal, simbolo_secundario, idioma,
                )
            y = self._pintar_doble_firma_entrega(pintor, x0, y, ancho, es_termico, dpi, idioma)
            return self._pintar_notas_pie(pintor, x0, y, ancho, documento, es_termico, dpi)

        if tipo == "recibo":
            y = self._pintar_caja_totales_monetarios(
                pintor, x0, y, ancho, documento, plantilla, color_primario, es_termico, dpi,
                decimales, moneda_secundaria, tasa_secundaria, simbolo_principal, simbolo_secundario, idioma,
            )
            y = self._pintar_firma_recibo(pintor, x0, y, ancho, es_termico, dpi, idioma)
            return self._pintar_notas_pie(pintor, x0, y, ancho, documento, es_termico, dpi)

        # Cotización y Factura
        y = self._pintar_caja_totales_monetarios(
            pintor, x0, y, ancho, documento, plantilla, color_primario, es_termico, dpi,
            decimales, moneda_secundaria, tasa_secundaria, simbolo_principal, simbolo_secundario, idioma,
        )
        y = self._pintar_notas_pie(pintor, x0, y, ancho, documento, es_termico, dpi)
        if tipo == "cotizacion" and not es_termico:
            y += escalar_px(14, dpi)
            alto_ac = escalar_px(110, dpi)
            pintor.setPen(QPen(QColor("#475569"), escalar_px(2, dpi)))
            pintor.drawRect(QRect(x0, y, ancho, alto_ac))
            pintor.setFont(_fuente_dpi(24, dpi, negrita=True))
            pintor.setPen(QColor("#0F172A"))
            pintor.drawText(
                QRect(x0 + escalar_px(12, dpi), y + escalar_px(8, dpi), ancho - escalar_px(24, dpi), escalar_px(32, dpi)),
                Qt.AlignmentFlag.AlignLeft,
                tr("Condiciones Comerciales y Aceptación del Presupuesto", idioma),
            )
            pintor.setFont(_fuente_dpi(22, dpi))
            pintor.setPen(QColor("#475569"))
            pintor.drawText(
                QRect(x0 + escalar_px(12, dpi), y + escalar_px(48, dpi), ancho - escalar_px(24, dpi), escalar_px(50, dpi)),
                Qt.AlignmentFlag.AlignLeft,
                f"{tr('Aceptado por', idioma)}: ________________________   {tr('Fecha', idioma)}: ____________   {tr('Firma', idioma)}: ____________________",
            )
            y += alto_ac
        elif plantilla == 3 and not es_termico:
            y = self._pintar_doble_firma_entrega(pintor, x0, y, ancho, False, dpi, idioma)
        return y

    def _pintar_caja_totales_monetarios(
        self,
        pintor: QPainter,
        x0: int,
        y: int,
        ancho: int,
        documento: dict[str, Any],
        plantilla: int,
        color_primario: QColor,
        es_termico: bool,
        dpi: int,
        decimales: int,
        moneda_secundaria: str,
        tasa_secundaria: Decimal | None,
        simbolo_principal: str,
        simbolo_secundario: str,
        idioma: str | None,
    ) -> int:
        moneda = str(documento.get("moneda_codigo", "USD"))
        simb = simbolo_principal or moneda
        subtotal_txt = f"{simb} {formatear_monto_contable(documento.get('subtotal', '0'), decimales)}"
        desc_txt = f"{simb} {formatear_monto_contable(documento.get('descuento_total', '0'), decimales)}"
        imp_txt = f"{simb} {formatear_monto_contable(documento.get('impuesto_total', '0'), decimales)}"
        total_dec = convertir_a_decimal(documento.get("total", "0"))
        total_txt = f"{simb} {formatear_monto_contable(total_dec, decimales)} ({moneda})"

        if es_termico or plantilla == 5:
            pintor.setPen(QPen(QColor("#1E293B"), escalar_px(2, dpi)))
            pintor.drawLine(x0, y, x0 + ancho, y)
            y += escalar_px(10, dpi)
            pintor.setFont(_fuente_dpi(24, dpi))
            pintor.setPen(QColor("#0F172A"))
            for rot, val in (
                (tr("Subtotal", idioma), subtotal_txt),
                (tr("Descuento", idioma), desc_txt),
                (tr("Impuesto", idioma), imp_txt),
            ):
                pintor.drawText(QRect(x0, y, ancho // 2, escalar_px(32, dpi)), Qt.AlignmentFlag.AlignLeft, rot)
                pintor.drawText(QRect(x0 + ancho // 2, y, ancho // 2, escalar_px(32, dpi)), Qt.AlignmentFlag.AlignRight, val)
                y += escalar_px(32, dpi)
            pintor.setFont(_fuente_dpi(28, dpi, negrita=True))
            pintor.drawText(QRect(x0, y, ancho // 3, escalar_px(40, dpi)), Qt.AlignmentFlag.AlignLeft, tr("TOTAL", idioma))
            pintor.drawText(QRect(x0 + ancho // 3, y, ancho - (ancho // 3), escalar_px(40, dpi)), Qt.AlignmentFlag.AlignRight, total_txt)
            y += escalar_px(44, dpi)
        else:
            caja_w = (ancho * 44) // 100
            caja_x = x0 + ancho - caja_w
            pintor.setFont(_fuente_dpi(26, dpi, monoespaciada=(plantilla == 3)))
            pintor.setPen(QColor("#334155"))
            pad = escalar_px(10, dpi)
            for rot, val in (
                (tr("Subtotal Base", idioma), subtotal_txt),
                (tr("Descuentos", idioma), desc_txt),
                (tr("Impuesto", idioma), imp_txt),
            ):
                pintor.drawText(QRect(caja_x + pad, y, (caja_w // 2) - pad, escalar_px(38, dpi)), Qt.AlignmentFlag.AlignLeft, rot)
                pintor.drawText(QRect(caja_x + (caja_w // 2), y, (caja_w // 2) - pad, escalar_px(38, dpi)), Qt.AlignmentFlag.AlignRight, val)
                y += escalar_px(38, dpi)
            alto_tot = escalar_px(54, dpi)
            rect_tot = QRect(caja_x, y + escalar_px(4, dpi), caja_w, alto_tot)
            if plantilla in (1, 3, 4):
                pintor.fillRect(rect_tot, color_primario)
                pintor.setPen(QColor("#FFFFFF"))
            else:
                pintor.setPen(QPen(QColor("#0F172A"), escalar_px(2, dpi)))
                pintor.drawLine(caja_x, y + escalar_px(4, dpi), caja_x + caja_w, y + escalar_px(4, dpi))
                pintor.setPen(QColor("#0F172A"))
            pintor.setFont(_fuente_dpi(30, dpi, negrita=True, monoespaciada=(plantilla == 3)))
            pintor.drawText(
                QRect(caja_x + pad, rect_tot.top(), (caja_w * 32) // 100, alto_tot),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                tr("TOTAL", idioma),
            )
            pintor.drawText(
                QRect(caja_x + (caja_w * 32) // 100, rect_tot.top(), caja_w - ((caja_w * 32) // 100) - pad, alto_tot),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                total_txt,
            )
            y += alto_tot + escalar_px(14, dpi)

        if moneda_secundaria and tasa_secundaria is not None and tasa_secundaria > Decimal("0"):
            paso = cuantizador_decimales(decimales)
            eq = (total_dec * tasa_secundaria).quantize(paso, rounding=ROUND_HALF_UP)
            simb_s = simbolo_secundario or moneda_secundaria
            pintor.setFont(_fuente_dpi(22 if es_termico else 24, dpi))
            pintor.setPen(QColor("#475569"))
            pintor.drawText(
                QRect(x0, y, ancho, escalar_px(34, dpi)),
                Qt.AlignmentFlag.AlignRight,
                f"{tr('Equivalente', idioma)} ({moneda_secundaria}): {simb_s} {formatear_monto_contable(eq, decimales)}",
            )
            y += escalar_px(36, dpi)
        return y

    @staticmethod
    def _pintar_doble_firma_entrega(
        pintor: QPainter,
        x0: int,
        y: int,
        ancho: int,
        es_termico: bool,
        dpi: int,
        idioma: str | None,
    ) -> int:
        y += escalar_px(16, dpi)
        if es_termico:
            pintor.setFont(_fuente_dpi(20, dpi))
            pintor.setPen(QColor("#334155"))
            pintor.drawText(
                QRect(x0, y, ancho, escalar_px(110, dpi)),
                Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
                f"{tr('ENTREGADO POR', idioma)}: ________________\n"
                f"{tr('RECIBIDO CONFORME', idioma)}: ____________\n"
                f"ID/RIF: ____________  {tr('Fecha', idioma)}: ________",
            )
            return y + escalar_px(115, dpi)
        sep = escalar_px(30, dpi)
        mitad = (ancho - sep) // 2
        alto_rec = escalar_px(150, dpi)
        pad = escalar_px(14, dpi)
        pintor.setPen(QPen(QColor("#334155"), escalar_px(2, dpi)))
        bloques = (
            (
                tr("ENTREGADO POR", idioma),
                f"{tr('Nombre', idioma)}: ________________________\n"
                f"{tr('Cédula', idioma)}: ________________________\n"
                f"{tr('Firma', idioma)}: ________________________",
            ),
            (
                tr("RECIBIDO CONFORME", idioma),
                f"{tr('Nombre', idioma)}: ________________________\n"
                f"ID/RIF: _______________   {tr('Fecha/Hora', idioma)}: ________\n"
                f"{tr('Firma', idioma)}: ________________________",
            ),
        )
        for idx, (titulo_f, cuerpo_f) in enumerate(bloques):
            rx = x0 + idx * (mitad + sep)
            pintor.drawRect(QRect(rx, y, mitad, alto_rec))
            pintor.setFont(_fuente_dpi(24, dpi, negrita=True))
            pintor.setPen(QColor("#0F172A"))
            pintor.drawText(QRect(rx + pad, y + escalar_px(10, dpi), mitad - pad * 2, escalar_px(32, dpi)), Qt.AlignmentFlag.AlignLeft, titulo_f)
            pintor.setFont(_fuente_dpi(21, dpi))
            pintor.setPen(QColor("#475569"))
            pintor.drawText(
                QRect(rx + pad, y + escalar_px(46, dpi), mitad - pad * 2, alto_rec - escalar_px(54, dpi)),
                Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
                cuerpo_f,
            )
        return y + alto_rec + escalar_px(12, dpi)

    @staticmethod
    def _pintar_firma_recibo(
        pintor: QPainter,
        x0: int,
        y: int,
        ancho: int,
        es_termico: bool,
        dpi: int,
        idioma: str | None,
    ) -> int:
        y += escalar_px(16, dpi)
        ancho_caja = ancho if es_termico else (ancho * 55) // 100
        alto_caja = escalar_px(120, dpi)
        pad = escalar_px(12, dpi)
        pintor.setPen(QPen(QColor("#334155"), escalar_px(2, dpi)))
        pintor.drawRect(QRect(x0, y, ancho_caja, alto_caja))
        pintor.setFont(_fuente_dpi(23, dpi, negrita=True))
        pintor.setPen(QColor("#0F172A"))
        pintor.drawText(QRect(x0 + pad, y + escalar_px(8, dpi), ancho_caja - pad * 2, escalar_px(30, dpi)), Qt.AlignmentFlag.AlignLeft, tr("FIRMA DE CONFORMIDAD", idioma))
        pintor.setFont(_fuente_dpi(20, dpi))
        pintor.setPen(QColor("#475569"))
        pintor.drawText(
            QRect(x0 + pad, y + escalar_px(42, dpi), ancho_caja - pad * 2, alto_caja - escalar_px(48, dpi)),
            Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
            f"{tr('Nombre y Cédula', idioma)}: ________________________\n"
            f"{tr('Firma', idioma)}: _______________________________",
        )
        return y + alto_caja + escalar_px(10, dpi)

    @staticmethod
    def _pintar_notas_pie(
        pintor: QPainter,
        x0: int,
        y: int,
        ancho: int,
        documento: dict[str, Any],
        es_termico: bool,
        dpi: int,
    ) -> int:
        notas = str(documento.get("notas_pie") or "").strip()
        if not notas:
            return y
        y += escalar_px(12, dpi)
        fuente = _fuente_dpi(21 if es_termico else 24, dpi)
        pintor.setFont(fuente)
        pintor.setPen(QColor("#475569"))
        metricas = QFontMetrics(fuente, pintor.device())
        alto_txt = max(escalar_px(40, dpi), metricas.boundingRect(QRect(0, 0, ancho, escalar_px(300, dpi)), Qt.TextFlag.TextWordWrap, notas).height() + escalar_px(12, dpi))
        pintor.drawText(QRect(x0, y, ancho, alto_txt), Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap, notas)
        return y + alto_txt

    def _iniciar_salto_pagina(
        self,
        iniciar_pagina_fn: Any,
        numero_pagina: int,
        rect_pagina_completa: QRect,
        rect_trabajo: QRect,
        rect_tabla: QRect,
        documento: dict[str, Any],
        plantilla: int,
        color_primario: QColor,
        imagen_membrete: QImage,
        proporciones: tuple[tuple[str, int, Qt.AlignmentFlag], ...] | None,
        dpi: int,
        idioma: str | None,
    ) -> tuple[QPainter, int, list[tuple[str, int, int, Qt.AlignmentFlag]]]:
        pintor = iniciar_pagina_fn(numero_pagina)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self._pintar_fondo_membrete(pintor, rect_pagina_completa, imagen_membrete)
        if plantilla == 4:
            pintor.fillRect(
                QRect(rect_trabajo.left(), rect_trabajo.top(), escalar_px(26, dpi), rect_trabajo.height()),
                color_primario,
            )
        if not proporciones:
            return pintor, rect_trabajo.top() + escalar_px(24, dpi), []
        pintor.setFont(_fuente_dpi(24, dpi, negrita=True))
        pintor.setPen(QColor("#475569"))
        pintor.drawText(
            QRect(rect_tabla.left(), rect_trabajo.top(), rect_tabla.width(), escalar_px(40, dpi)),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"#{documento.get('numero_correlativo', '')} · {tr('Página', idioma)} {numero_pagina}",
        )
        y_nuevo, cols = self._pintar_cabecera_tabla_generica(
            pintor, rect_tabla, rect_trabajo.top() + escalar_px(46, dpi), proporciones, plantilla, color_primario, False, dpi
        )
        return pintor, y_nuevo, cols

    def _pintar_tablas_reporte(
        self,
        pintor: QPainter,
        numero_pagina: int,
        y: int,
        rect_pagina_completa: QRect,
        rect_trabajo: QRect,
        rect_tabla: QRect,
        documento: dict[str, Any],
        plantilla: int,
        color_primario: QColor,
        imagen_membrete: QImage,
        iniciar_pagina_fn: Any,
        finalizar_pagina_fn: Any,
        dpi: int,
        idioma: str | None,
    ) -> tuple[QPainter, int, int]:
        secciones = list(documento.get("secciones_tablas") or [])
        alto_fila = escalar_px(46, dpi)
        limite = rect_trabajo.bottom() - escalar_px(80, dpi)

        for seccion in secciones:
            titulo_sec = str(seccion.get("titulo") or "").strip()
            columnas_raw = list(seccion.get("columnas") or [])
            filas = list(seccion.get("filas") or [])
            if not columnas_raw:
                continue
            pct_col = 100 // len(columnas_raw)
            proporciones = tuple(
                (
                    tr(str(col), idioma),
                    pct_col,
                    Qt.AlignmentFlag.AlignRight if str(col).strip().lower() in ("monto", "saldo actual", "saldo corrido", "presupuesto", "gastado", "%", "entrada (+)", "salida (−)", "clics", "impresiones", "ctr", "posición", "vistas", "usuarios") else Qt.AlignmentFlag.AlignLeft,
                )
                for col in columnas_raw
            )
            if y + escalar_px(130, dpi) > limite:
                finalizar_pagina_fn(pintor, numero_pagina)
                numero_pagina += 1
                pintor, y, _ = self._iniciar_salto_pagina(
                    iniciar_pagina_fn, numero_pagina, rect_pagina_completa, rect_trabajo, rect_tabla,
                    documento, plantilla, color_primario, imagen_membrete, None, dpi, idioma,
                )
            if titulo_sec:
                pintor.setFont(_fuente_dpi(28, dpi, negrita=True))
                pintor.setPen(color_primario if plantilla != 2 else QColor("#0F172A"))
                pintor.drawText(QRect(rect_tabla.left(), y, rect_tabla.width(), escalar_px(38, dpi)), Qt.AlignmentFlag.AlignLeft, titulo_sec)
                y += escalar_px(40, dpi)
            y, cols = self._pintar_cabecera_tabla_generica(
                pintor, rect_tabla, y, proporciones, plantilla, color_primario, False, dpi
            )
            for idx, fila in enumerate(filas):
                if y + alto_fila > limite:
                    finalizar_pagina_fn(pintor, numero_pagina)
                    numero_pagina += 1
                    pintor, y, cols = self._iniciar_salto_pagina(
                        iniciar_pagina_fn, numero_pagina, rect_pagina_completa, rect_trabajo, rect_tabla,
                        documento, plantilla, color_primario, imagen_membrete, proporciones, dpi, idioma,
                    )
                if plantilla == 4 and (idx % 2 == 1):
                    pintor.fillRect(QRect(rect_tabla.left(), y, rect_tabla.width(), alto_fila), QColor("#F8FAFC"))
                pintor.setFont(_fuente_dpi(22, dpi, monoespaciada=(plantilla == 3)))
                pintor.setPen(QColor("#0F172A"))
                pad = escalar_px(6, dpi)
                for (_tit, cx, cw, alin), celda in zip(cols, fila):
                    pintor.drawText(
                        QRect(cx + pad, y, max(10, cw - pad * 2), alto_fila),
                        alin | Qt.AlignmentFlag.AlignVCenter,
                        str(celda),
                    )
                pintor.setPen(QPen(QColor("#CBD5E1" if plantilla in (1, 3) else "#E2E8F0"), 1))
                pintor.drawLine(rect_tabla.left(), y + alto_fila, rect_tabla.right(), y + alto_fila)
                y += alto_fila
            y += escalar_px(22, dpi)
        return pintor, y, numero_pagina

    def _dibujar_documento_en_destino(
        self,
        documento: dict[str, Any],
        perfil_emisor: dict[str, str],
        rect_pagina_completa: QRect,
        rect_pintable: QRect,
        iniciar_pagina_fn: Any,
        finalizar_pagina_fn: Any,
        dpi: int = RESOLUCION_DPI,
        acento_tema: str = "#0F4C81",
        decimales: int = 2,
        moneda_secundaria: str = "",
        tasa_secundaria: Decimal | None = None,
        simbolo_principal: str = "",
        simbolo_secundario: str = "",
        idioma: str | None = None,
        plantilla_personalizada: dict[str, Any] | None = None,
    ) -> int:
        plantilla = max(1, min(int(documento.get("plantilla_id") or 1), 5))
        es_termico = _es_papel_termico(str(documento.get("tamano_papel") or "CARTA").upper())
        color_primario = self._color_primario(documento, acento_tema)
        color_secundario = self._color_secundario(documento, color_primario)
        imagen_membrete = _cargar_imagen_membrete(plantilla_personalizada)
        mostrar_cabecera = (
            bool(int(plantilla_personalizada.get("mostrar_cabecera_perfil", 1)))
            if isinstance(plantilla_personalizada, dict)
            else True
        )

        doc_trabajo = dict(documento)
        doc_trabajo["_simbolo_principal"] = simbolo_principal or str(documento.get("moneda_codigo", "USD"))
        doc_trabajo["_decimales"] = decimales

        rect_trabajo = QRect(rect_pintable)
        despl_p4 = escalar_px(48, dpi)
        rect_tabla = (
            QRect(rect_trabajo.left() + despl_p4, rect_trabajo.top(), rect_trabajo.width() - despl_p4, rect_trabajo.height())
            if (plantilla == 4 and not es_termico)
            else QRect(rect_trabajo)
        )

        numero_pagina = 1
        pintor = iniciar_pagina_fn(numero_pagina)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self._pintar_fondo_membrete(pintor, rect_pagina_completa, imagen_membrete)

        y = self._pintar_encabezado_documento(
            pintor, rect_trabajo, doc_trabajo, perfil_emisor, plantilla, color_primario, color_secundario,
            es_termico, dpi, idioma, mostrar_cabecera_perfil=mostrar_cabecera,
        )

        tipo = str(documento.get("tipo") or "factura").strip().lower()
        if tipo == "reporte_financiero":
            pintor, y, numero_pagina = self._pintar_tablas_reporte(
                pintor, numero_pagina, y, rect_pagina_completa, rect_trabajo, rect_tabla,
                doc_trabajo, plantilla, color_primario, imagen_membrete,
                iniciar_pagina_fn, finalizar_pagina_fn, dpi, idioma,
            )
        else:
            proporciones = self._definir_columnas_documento(doc_trabajo, plantilla, es_termico, idioma)
            y, cols = self._pintar_cabecera_tabla_generica(
                pintor, rect_tabla, y, proporciones, plantilla, color_primario, es_termico, dpi
            )
            lineas = list(documento.get("lineas") or [])
            alto_fila = escalar_px(44 if (es_termico or plantilla == 5) else 54, dpi)
            limite_pagina = rect_trabajo.bottom() - (escalar_px(90, dpi) if not es_termico else 0)
            pad = escalar_px(8, dpi)

            for idx, linea in enumerate(lineas):
                if not es_termico and (y + alto_fila > limite_pagina):
                    finalizar_pagina_fn(pintor, numero_pagina)
                    numero_pagina += 1
                    pintor, y, cols = self._iniciar_salto_pagina(
                        iniciar_pagina_fn, numero_pagina, rect_pagina_completa, rect_trabajo, rect_tabla,
                        doc_trabajo, plantilla, color_primario, imagen_membrete, proporciones, dpi, idioma,
                    )
                if plantilla == 4 and not es_termico and (idx % 2 == 1):
                    pintor.fillRect(QRect(rect_tabla.left(), y, rect_tabla.width(), alto_fila), QColor("#F8FAFC"))

                pintor.setFont(_fuente_dpi(22 if (es_termico or plantilla == 5) else 26, dpi, monoespaciada=(plantilla == 3)))
                pintor.setPen(QColor("#0F172A"))
                valores = self._extraer_celdas_fila(idx + 1, linea, doc_trabajo, plantilla, es_termico, decimales)
                for (_tit, cx, cw, alin), texto_celda in zip(cols, valores):
                    pintor.drawText(
                        QRect(cx + pad, y, max(10, cw - pad * 2), alto_fila),
                        alin | Qt.AlignmentFlag.AlignVCenter,
                        texto_celda,
                    )
                if plantilla in (1, 3) and not es_termico:
                    pintor.setPen(QPen(QColor("#CBD5E1"), 1))
                    pintor.drawRect(QRect(rect_tabla.left(), y, rect_tabla.width(), alto_fila))
                else:
                    pintor.setPen(QPen(QColor("#E2E8F0"), 1))
                    pintor.drawLine(rect_tabla.left(), y + alto_fila, rect_tabla.right(), y + alto_fila)
                y += alto_fila

        reserva_pie = escalar_px(380 if tipo in ("nota_entrega", "cotizacion") else 280, dpi) if not es_termico else 0
        if not es_termico and (y + reserva_pie > rect_trabajo.bottom()):
            finalizar_pagina_fn(pintor, numero_pagina)
            numero_pagina += 1
            pintor, y, _ = self._iniciar_salto_pagina(
                iniciar_pagina_fn, numero_pagina, rect_pagina_completa, rect_trabajo, rect_tabla,
                doc_trabajo, plantilla, color_primario, imagen_membrete, None, dpi, idioma,
            )

        self._pintar_bloque_totales_y_pie(
            pintor, rect_trabajo, y, doc_trabajo, plantilla, color_primario, es_termico, dpi, decimales,
            moneda_secundaria, tasa_secundaria, simbolo_principal, simbolo_secundario, idioma,
        )
        finalizar_pagina_fn(pintor, numero_pagina)
        return numero_pagina

    def dibujar_en_dispositivo_paginado(
        self,
        dispositivo: Any,
        documento: dict[str, Any],
        perfil_emisor: dict[str, str] | None = None,
        acento_tema: str = "#0F4C81",
        decimales: int = 2,
        moneda_secundaria: str = "",
        tasa_secundaria: Decimal | None = None,
        simbolo_principal: str = "",
        simbolo_secundario: str = "",
        idioma: str | None = None,
        plantilla_personalizada: dict[str, Any] | None = None,
    ) -> int:
        """Dibuja sobre QPdfWriter o QPrinter leyendo dinámicamente logicalDpiX()."""
        plantilla_p = plantilla_personalizada or documento.get("plantilla_personalizada")
        if isinstance(plantilla_p, dict) and str(plantilla_p.get("modo") or "") == "html_css":
            doc_html = construir_documento_html_personalizado(
                str(plantilla_p.get("contenido_texto") or ""),
                documento,
                perfil_emisor=perfil_emisor,
                decimales=decimales,
                moneda_secundaria=moneda_secundaria,
                tasa_secundaria=tasa_secundaria,
                simbolo_principal=simbolo_principal,
                simbolo_secundario=simbolo_secundario,
                idioma=idioma,
            )
            impresion_fn = getattr(doc_html, "print_", None) or getattr(doc_html, "print")
            impresion_fn(dispositivo)
            return max(1, int(doc_html.pageCount()))

        dpi = int(dispositivo.logicalDpiX()) if hasattr(dispositivo, "logicalDpiX") else RESOLUCION_DPI
        if dpi <= 0:
            dpi = RESOLUCION_DPI
        layout = dispositivo.pageLayout()
        rect_completa = layout.fullRectPixels(dpi)
        rect_pintable = layout.paintRectPixels(dpi)

        pintor = QPainter()
        if not pintor.begin(dispositivo):
            raise OSError("No se pudo inicializar el dispositivo de pintura/impresión.")

        def iniciar_pagina(num: int) -> QPainter:
            if num > 1:
                dispositivo.newPage()
            return pintor

        def finalizar_pagina(_p: QPainter, _num: int) -> None:
            return None

        try:
            return self._dibujar_documento_en_destino(
                documento=documento,
                perfil_emisor=perfil_emisor or {},
                rect_pagina_completa=rect_completa,
                rect_pintable=rect_pintable,
                iniciar_pagina_fn=iniciar_pagina,
                finalizar_pagina_fn=finalizar_pagina,
                dpi=dpi,
                acento_tema=acento_tema,
                decimales=decimales,
                moneda_secundaria=moneda_secundaria,
                tasa_secundaria=tasa_secundaria,
                simbolo_principal=simbolo_principal,
                simbolo_secundario=simbolo_secundario,
                idioma=idioma,
                plantilla_personalizada=plantilla_p if isinstance(plantilla_p, dict) else None,
            )
        finally:
            pintor.end()

    def exportar_documento_pdf(
        self,
        ruta_destino: Path,
        documento: dict[str, Any],
        perfil_emisor: dict[str, str] | None = None,
        acento_tema: str = "#0F4C81",
        decimales: int = 2,
        moneda_secundaria: str = "",
        tasa_secundaria: Decimal | None = None,
        simbolo_principal: str = "",
        simbolo_secundario: str = "",
        idioma: str | None = None,
        plantilla_personalizada: dict[str, Any] | None = None,
        resolucion_dpi: int = RESOLUCION_DPI,
    ) -> tuple[Path, int]:
        """Exporta el documento o reporte a PDF con resolución entera exacta y permisos 0o600."""
        ruta_destino.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        plantilla_p = plantilla_personalizada or documento.get("plantilla_personalizada")
        layout_pagina = construir_layout_pagina(
            str(documento.get("tamano_papel") or "CARTA"),
            cantidad_lineas=len(documento.get("lineas") or []),
            notas_pie=str(documento.get("notas_pie") or ""),
            margenes_mm=_margenes_desde_plantilla(plantilla_p if isinstance(plantilla_p, dict) else None),
        )
        dpi = max(72, int(resolucion_dpi))
        escritor = QPdfWriter(str(ruta_destino))
        escritor.setResolution(dpi)
        escritor.setPageSize(layout_pagina.pageSize())
        escritor.setPageMargins(layout_pagina.margins(), QPageLayout.Unit.Millimeter)
        escritor.setTitle(f"FDC-SKEMA · {documento.get('numero_correlativo', '')}")

        paginas = self.dibujar_en_dispositivo_paginado(
            escritor,
            documento=documento,
            perfil_emisor=perfil_emisor,
            acento_tema=acento_tema,
            decimales=decimales,
            moneda_secundaria=moneda_secundaria,
            tasa_secundaria=tasa_secundaria,
            simbolo_principal=simbolo_principal,
            simbolo_secundario=simbolo_secundario,
            idioma=idioma,
            plantilla_personalizada=plantilla_p if isinstance(plantilla_p, dict) else None,
        )
        try:
            os.chmod(ruta_destino, 0o600)
        except OSError:
            pass
        return ruta_destino, paginas

    def renderizar_documento_imagenes(
        self,
        documento: dict[str, Any],
        perfil_emisor: dict[str, str] | None = None,
        acento_tema: str = "#0F4C81",
        decimales: int = 2,
        moneda_secundaria: str = "",
        tasa_secundaria: Decimal | None = None,
        simbolo_principal: str = "",
        simbolo_secundario: str = "",
        idioma: str | None = None,
        plantilla_personalizada: dict[str, Any] | None = None,
        resolucion_dpi: int = RESOLUCION_DPI,
    ) -> list[QImage]:
        """Renderiza cada página del documento en QImage a la resolución entera solicitada (300/600 DPI)."""
        dpi = max(72, int(resolucion_dpi))
        plantilla_p = plantilla_personalizada or documento.get("plantilla_personalizada")
        layout_pagina = construir_layout_pagina(
            str(documento.get("tamano_papel") or "CARTA"),
            cantidad_lineas=len(documento.get("lineas") or []),
            notas_pie=str(documento.get("notas_pie") or ""),
            margenes_mm=_margenes_desde_plantilla(plantilla_p if isinstance(plantilla_p, dict) else None),
        )
        rect_completo = layout_pagina.fullRectPixels(dpi)
        rect_pintable = layout_pagina.paintRectPixels(dpi)

        if isinstance(plantilla_p, dict) and str(plantilla_p.get("modo") or "") == "html_css":
            doc_html = construir_documento_html_personalizado(
                str(plantilla_p.get("contenido_texto") or ""),
                documento,
                perfil_emisor=perfil_emisor,
                decimales=decimales,
                moneda_secundaria=moneda_secundaria,
                tasa_secundaria=tasa_secundaria,
                simbolo_principal=simbolo_principal,
                simbolo_secundario=simbolo_secundario,
                idioma=idioma,
            )
            return renderizar_documento_html_imagenes(
                doc_html,
                rect_completo.width(),
                rect_completo.height(),
                dpi=dpi,
            )

        dpm = (dpi * 10000) // 254
        imagenes: list[QImage] = []

        def iniciar_pagina(_num: int) -> QPainter:
            imagen = QImage(
                max(100, rect_completo.width()),
                max(100, rect_completo.height()),
                QImage.Format.Format_ARGB32,
            )
            imagen.setDotsPerMeterX(dpm)
            imagen.setDotsPerMeterY(dpm)
            imagen.fill(QColor("#FFFFFF"))
            imagenes.append(imagen)
            pintor = QPainter()
            pintor.begin(imagen)
            return pintor

        def finalizar_pagina(pintor: QPainter, _num: int) -> None:
            pintor.end()

        self._dibujar_documento_en_destino(
            documento=documento,
            perfil_emisor=perfil_emisor or {},
            rect_pagina_completa=rect_completo,
            rect_pintable=rect_pintable,
            iniciar_pagina_fn=iniciar_pagina,
            finalizar_pagina_fn=finalizar_pagina,
            dpi=dpi,
            acento_tema=acento_tema,
            decimales=decimales,
            moneda_secundaria=moneda_secundaria,
            tasa_secundaria=tasa_secundaria,
            simbolo_principal=simbolo_principal,
            simbolo_secundario=simbolo_secundario,
            idioma=idioma,
            plantilla_personalizada=plantilla_p if isinstance(plantilla_p, dict) else None,
        )
        return imagenes

    def renderizar_primera_pagina_imagen(
        self,
        documento: dict[str, Any],
        perfil_emisor: dict[str, str] | None = None,
        acento_tema: str = "#0F4C81",
        decimales: int = 2,
        moneda_secundaria: str = "",
        tasa_secundaria: Decimal | None = None,
        simbolo_principal: str = "",
        simbolo_secundario: str = "",
        idioma: str | None = None,
        plantilla_personalizada: dict[str, Any] | None = None,
        resolucion_dpi: int = RESOLUCION_DPI,
    ) -> QImage:
        paginas = self.renderizar_documento_imagenes(
            documento=documento,
            perfil_emisor=perfil_emisor,
            acento_tema=acento_tema,
            decimales=decimales,
            moneda_secundaria=moneda_secundaria,
            tasa_secundaria=tasa_secundaria,
            simbolo_principal=simbolo_principal,
            simbolo_secundario=simbolo_secundario,
            idioma=idioma,
            plantilla_personalizada=plantilla_personalizada,
            resolucion_dpi=resolucion_dpi,
        )
        return paginas[0] if paginas else QImage()


__all__ = [
    "OPCIONES_TAMANO_PAPEL",
    "PLANTILLAS_DOCUMENTO",
    "RESOLUCION_DPI",
    "RenderizadorDocumentos",
    "construir_layout_pagina",
    "escalar_px",
    "mm_a_px",
]
