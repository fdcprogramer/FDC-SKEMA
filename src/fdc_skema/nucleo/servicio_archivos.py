"""
Servicio de intercambio de archivos y reportes imprimibles de FDC-SKEMA.

Gestiona importación/exportación CSV con deduplicación SHA-256, calendarios
ICS (RFC 5545), reportes PDF vectoriales/imprimibles mediante QTextDocument y
QPrinter, y respaldos transaccionales compatibles con bóveda cifrada en RAM.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import html
import sqlite3
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPageSize, QPdfWriter, QTextDocument

try:
    from PySide6.QtPrintSupport import QPrinter
except ImportError:
    QPrinter = None

from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import (
    GestorBaseDatos,
    convertir_a_decimal,
    convertir_tasa_decimal,
    formatear_monto_contable,
    formatear_texto_moneda,
)
from fdc_skema.nucleo.servicio_agenda import ServicioAgenda
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

IDENTIFICADOR_PRODUCTO_ICS = "-//FDC Electronics Software//FDC-SKEMA//ES"
PREFIJOS_FORMULA_CSV = ("=", "+", "-", "@", "\t", "\r")
COLUMNAS_TEXTO_CSV_SANITIZABLES = frozenset(
    {
        "descripcion",
        "categoria",
        "cuenta_origen",
        "cuenta_destino",
        "contacto",
        "articulo",
        "etiqueta",
        "medio_pago",
        "referencia",
    }
)
COLUMNAS_CSV_REQUERIDAS = ("fecha", "tipo", "monto")
COLUMNAS_PLANTILLA_CSV_CUENTA = (
    "fecha",
    "tipo",
    "monto",
    "codigo_moneda",
    "descripcion",
    "categoria",
    "referencia",
    "medio_pago",
    "estado_pago",
    "conciliado",
)
COLUMNAS_ESTADO_CUENTA_CSV = (
    "fecha",
    "tipo",
    "monto",
    "codigo_moneda",
    "descripcion",
    "categoria",
    "referencia",
    "medio_pago",
    "estado_pago",
    "conciliado",
    "entrada_cuenta",
    "salida_cuenta",
    "saldo_corrido",
    "cuenta_origen",
    "cuenta_destino",
)
ALIAS_TIPO_INGRESO = ("ingreso", "entrada", "credito", "crédito", "abono", "+")
ALIAS_TIPO_GASTO = ("gasto", "egreso", "salida", "debito", "débito", "cargo", "-")
COLUMNAS_CSV_SOPORTADAS = (
    "fecha",
    "tipo",
    "monto",
    "codigo_moneda",
    "descripcion",
    "estado_pago",
    "ambito",
    "categoria",
    "cuenta_origen",
    "cuenta_destino",
    "contacto",
    "articulo",
    "cantidad",
    "porcentaje_impuesto",
    "tasa_cambio",
    "etiqueta",
    "fecha_pago",
    "monto_abonado",
    "porcentaje_descuento",
    "medio_pago",
    "referencia",
)

MESES_ES = (
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)


def _asegurar_aplicacion_qt() -> QGuiApplication:
    aplicacion = QGuiApplication.instance()
    if aplicacion is None:
        aplicacion = QGuiApplication([])
    return aplicacion


def _detectar_delimitador_csv(primera_linea: str) -> str:
    punto_y_coma = primera_linea.count(";")
    coma = primera_linea.count(",")
    if punto_y_coma >= coma and punto_y_coma > 0:
        return ";"
    return ","


class ServicioArchivos:
    """Convierte datos de la base de datos a PDF, CSV, ICS y respaldos SQLite."""

    def __init__(
        self,
        gestor_bd: GestorBaseDatos,
        servicio_finanzas: ServicioFinanzas | None = None,
        servicio_agenda: ServicioAgenda | None = None,
    ) -> None:
        self.gestor_bd = gestor_bd
        self.servicio_finanzas = servicio_finanzas or ServicioFinanzas(gestor_bd)
        self.servicio_agenda = servicio_agenda or ServicioAgenda(gestor_bd)

    # ------------------------------------------------------------------
    # Reportes PDF nativos con QTextDocument + QPrinter
    # ------------------------------------------------------------------
    @staticmethod
    def _renderizar_html_a_pdf(contenido_html: str, ruta_destino: Path) -> Path:
        _asegurar_aplicacion_qt()
        ruta = Path(ruta_destino)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        documento = QTextDocument()
        documento.setHtml(contenido_html)
        if QPrinter is not None:
            impresora = QPrinter(QPrinter.PrinterMode.HighResolution)
            impresora.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            impresora.setOutputFileName(str(ruta))
            impresora.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
            documento.print_(impresora)
        else:
            escritor = QPdfWriter(str(ruta))
            escritor.setResolution(300)
            escritor.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
            documento.print_(escritor)
        return ruta

    def construir_documento_reporte_ejecutivo(
        self,
        anio: int,
        mes: int,
        ambito: str | None = None,
        decimales: int = 2,
        plantilla_id: int = 1,
        tamano_papel: str = "A4",
    ) -> dict[str, object]:
        tablero = self.servicio_finanzas.obtener_resumen_tablero(anio, mes, ambito)
        saldos = self.servicio_finanzas.obtener_saldos_cuentas(ambito)
        mapa_monedas = self.servicio_finanzas.obtener_mapa_monedas()
        desde = f"{anio:04d}-{mes:02d}-01"
        hasta = f"{anio:04d}-{mes:02d}-31"
        filtros: dict[str, object] = {"desde": desde, "hasta": hasta}
        if ambito:
            filtros["ambito"] = ambito
        movimientos = self.servicio_finanzas.listar_movimientos(filtros)
        simbolo = str(tablero["simbolo_principal"])
        moneda = str(tablero["moneda_principal"])
        nombre_mes = MESES_ES[max(1, min(mes, 12)) - 1]
        etiqueta_ambito = (ambito or "Consolidado").capitalize()

        return {
            "ambito": ambito or "personal",
            "tipo": "reporte_financiero",
            "titulo_reporte": "Reporte Financiero Ejecutivo",
            "subtitulo_reporte": f"{nombre_mes} de {anio} · Ámbito: {etiqueta_ambito} · Moneda base: {moneda} ({simbolo})",
            "numero_correlativo": f"{anio:04d}-{mes:02d}",
            "fecha_emision": date.today().isoformat(),
            "moneda_codigo": moneda,
            "plantilla_id": max(1, min(int(plantilla_id or 1), 5)),
            "tamano_papel": tamano_papel,
            "kpis": [
                {"etiqueta": "Ingresos", "valor": f"{simbolo} {formatear_monto_contable(tablero['ingresos'], decimales)}"},
                {"etiqueta": "Gastos", "valor": f"{simbolo} {formatear_monto_contable(tablero['gastos'], decimales)}"},
                {"etiqueta": "Flujo neto", "valor": f"{simbolo} {formatear_monto_contable(tablero['ahorro_neto'], decimales)}"},
                {"etiqueta": "Liquidez", "valor": f"{simbolo} {formatear_monto_contable(tablero['liquidez_cuentas'], decimales)}"},
                {"etiqueta": "Patrimonio", "valor": f"{simbolo} {formatear_monto_contable(tablero['patrimonio_neto'], decimales)}"},
            ],
            "secciones_tablas": [
                {
                    "titulo": "Saldos por cuenta",
                    "columnas": ["Cuenta", "Tipo", "Moneda", "Saldo actual"],
                    "filas": [
                        [
                            str(s["nombre"]),
                            str(s["tipo"]).capitalize(),
                            str(s["codigo_moneda"]),
                            f"{s['simbolo_moneda']} {formatear_monto_contable(s['saldo_actual'], decimales)}",
                        ]
                        for s in saldos
                    ]
                    or [["Sin cuentas registradas", "—", "—", "—"]],
                },
                {
                    "titulo": "Ejecución presupuestaria",
                    "columnas": ["Categoría", "Presupuesto", "Gastado", "%"],
                    "filas": [
                        [
                            str(e["categoria"]),
                            f"{simbolo} {formatear_monto_contable(e['presupuesto'], decimales)}",
                            f"{simbolo} {formatear_monto_contable(e['gastado'], decimales)}",
                            f"{formatear_monto_contable(e['porcentaje'], 2)} %",
                        ]
                        for e in tablero["ejecucion_presupuestaria"]
                        if convertir_a_decimal(str(e["presupuesto"])) > Decimal("0.00")
                        or convertir_a_decimal(str(e["gastado"])) > Decimal("0.00")
                    ]
                    or [["Sin ejecución presupuestaria", "—", "—", "0,00 %"]],
                },
                {
                    "titulo": "Movimientos del periodo",
                    "columnas": ["Fecha", "Tipo", "Cuenta", "Categoría", "Monto", "Descripción"],
                    "filas": [
                        [
                            str(f["fecha"]),
                            str(f["tipo"]).capitalize(),
                            str(f["cuenta_origen_nombre"] or "—"),
                            str(f["categoria_nombre"] or "—"),
                            self._formatear_monto_con_simbolo(f["monto"], str(f["codigo_moneda"]), mapa_monedas, decimales=decimales),
                            str(f["descripcion"] or ""),
                        ]
                        for f in movimientos
                    ]
                    or [["—", "—", "—", "—", "—", "Sin movimientos en este periodo"]],
                },
            ],
        }

    def construir_documento_reporte_movimientos(
        self,
        ambito: str | None = None,
        filtros: dict[str, object] | None = None,
        decimales: int = 2,
        plantilla_id: int = 1,
        tamano_papel: str = "A4",
    ) -> tuple[dict[str, object], int]:
        criterios = dict(filtros or {})
        if ambito and "ambito" not in criterios:
            criterios["ambito"] = ambito
        filas = self.servicio_finanzas.listar_movimientos(criterios or None)
        mapa_monedas = self.servicio_finanzas.obtener_mapa_monedas()
        etiqueta_ambito = (ambito or "Consolidado").capitalize()
        doc = {
            "ambito": ambito or "personal",
            "tipo": "reporte_financiero",
            "titulo_reporte": "Libro de Movimientos",
            "subtitulo_reporte": f"Ámbito: {etiqueta_ambito} · Generado: {date.today().isoformat()} · Registros: {len(filas)}",
            "numero_correlativo": date.today().isoformat(),
            "fecha_emision": date.today().isoformat(),
            "moneda_codigo": "MULTI",
            "plantilla_id": max(1, min(int(plantilla_id or 1), 5)),
            "tamano_papel": tamano_papel,
            "kpis": [{"etiqueta": "Total registros", "valor": str(len(filas))}],
            "secciones_tablas": [
                {
                    "titulo": "Movimientos registrados",
                    "columnas": ["Fecha", "Tipo", "Estado", "Cuenta", "Categoría", "Monto", "Descripción"],
                    "filas": [
                        [
                            str(f["fecha"]),
                            str(f["tipo"]).capitalize(),
                            str(f["estado_pago"]).capitalize(),
                            str(f["cuenta_origen_nombre"] or "—"),
                            str(f["categoria_nombre"] or "—"),
                            self._formatear_monto_con_simbolo(f["monto"], str(f["codigo_moneda"]), mapa_monedas, decimales=decimales),
                            str(f["descripcion"] or ""),
                        ]
                        for f in filas
                    ]
                    or [["—", "—", "—", "—", "—", "—", "Sin movimientos registrados"]],
                }
            ],
        }
        return doc, len(filas)

    def construir_documento_estado_cuenta(
        self,
        id_cuenta: int,
        desde: str | None = None,
        hasta: str | None = None,
        incluir_pendientes: bool = False,
        decimales: int = 2,
        plantilla_id: int = 1,
        tamano_papel: str = "A4",
    ) -> dict[str, object]:
        estado = self.servicio_finanzas.obtener_estado_cuenta(
            id_cuenta,
            desde=desde,
            hasta=hasta,
            incluir_pendientes=incluir_pendientes,
        )
        cuenta = estado["cuenta"]
        simb = str(cuenta["simbolo_moneda"])
        cod = str(cuenta["codigo_moneda"])
        rango = (
            f"{estado['desde']} al {estado['hasta']}"
            if (estado["desde"] and estado["hasta"])
            else "Historial completo"
        )
        return {
            "ambito": str(cuenta["ambito"]),
            "tipo": "reporte_financiero",
            "titulo_reporte": f"Estado de Cuenta · {cuenta['nombre']}",
            "subtitulo_reporte": f"Cuenta {str(cuenta['tipo']).capitalize()} ({cod}) · Periodo: {rango}",
            "numero_correlativo": date.today().isoformat(),
            "fecha_emision": date.today().isoformat(),
            "moneda_codigo": cod,
            "plantilla_id": max(1, min(int(plantilla_id or 1), 5)),
            "tamano_papel": tamano_papel,
            "kpis": [
                {"etiqueta": "Apertura", "valor": f"{simb} {formatear_monto_contable(estado['saldo_apertura'], decimales)}"},
                {"etiqueta": "Entradas (+)", "valor": f"{simb} {formatear_monto_contable(estado['total_ingresos'], decimales)}"},
                {"etiqueta": "Salidas (−)", "valor": f"{simb} {formatear_monto_contable(estado['total_egresos'], decimales)}"},
                {"etiqueta": "Saldo final", "valor": f"{simb} {formatear_monto_contable(estado['saldo_final'], decimales)}"},
                {"etiqueta": "Conciliado", "valor": f"{simb} {formatear_monto_contable(estado['saldo_conciliado'], decimales)}"},
            ],
            "secciones_tablas": [
                {
                    "titulo": "Detalle con saldo corrido",
                    "columnas": ["Fecha", "✓", "Concepto", "Categoría", "Entrada (+)", "Salida (−)", "Saldo corrido"],
                    "filas": [
                        [
                            str(ln["fecha"]),
                            "✓" if ln["conciliado"] else "—",
                            str(ln["detalle_movimiento"]),
                            str(ln["categoria_nombre"] or "—"),
                            f"{simb} {formatear_monto_contable(ln['entrada'], decimales)}" if convertir_a_decimal(ln["entrada"]) > Decimal("0.00") else "—",
                            f"{simb} {formatear_monto_contable(ln['salida'], decimales)}" if convertir_a_decimal(ln["salida"]) > Decimal("0.00") else "—",
                            f"{simb} {formatear_monto_contable(ln['saldo_corrido'], decimales)}",
                        ]
                        for ln in estado["lineas"]
                    ]
                    or [["—", "—", "Sin movimientos en el periodo", "—", "—", "—", "—"]],
                }
            ],
        }

    @staticmethod
    def _formatear_monto_con_simbolo(
        valor: object,
        codigo_moneda: str,
        mapa_monedas: dict[str, dict[str, object]],
        decimales: int = 2,
    ) -> str:
        datos = mapa_monedas.get(codigo_moneda.strip().upper(), {})
        simbolo = str(datos.get("simbolo") or codigo_moneda)
        monto_txt = formatear_monto_contable(str(valor), decimales)
        return f"{simbolo} {monto_txt}"

    @staticmethod
    def _codificar_imagen_perfil_data_uri(ruta_imagen: str, lado_max: int = 88) -> str:
        texto_ruta = str(ruta_imagen or "").strip()
        if not texto_ruta:
            return ""
        archivo = Path(texto_ruta)
        if not archivo.is_file():
            return ""
        imagen = QImage(str(archivo))
        if imagen.isNull():
            return ""
        escalada = imagen.scaled(
            lado_max,
            lado_max,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        arreglo = QByteArray()
        buffer = QBuffer(arreglo)
        if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
            return ""
        ok = escalada.save(buffer, "PNG")
        buffer.close()
        if not ok or arreglo.isEmpty():
            return ""
        codificado = base64.b64encode(bytes(arreglo)).decode("ascii")
        return f"data:image/png;base64,{codificado}"

    @staticmethod
    def _resolver_datos_perfil(
        ambito: str | None,
        datos_perfil: dict[str, str] | None = None,
    ) -> dict[str, str]:
        if datos_perfil is not None:
            return {str(k): str(v or "") for k, v in datos_perfil.items()}
        if ambito in ("personal", "negocio"):
            try:
                return GestorAjustes().obtener_datos_perfil(ambito)
            except OSError:
                return {}
        return {}

    def _construir_encabezado_pdf_html(
        self,
        titulo_reporte: str,
        subtitulo: str,
        ambito: str | None = None,
        datos_perfil: dict[str, str] | None = None,
    ) -> str:
        perfil = self._resolver_datos_perfil(ambito, datos_perfil)
        nombre_perfil = perfil.get("nombre", "").strip()
        identificacion = perfil.get("identificacion", "").strip()
        contacto = perfil.get("contacto", "").strip()
        data_uri = self._codificar_imagen_perfil_data_uri(perfil.get("ruta_imagen", ""))

        if not nombre_perfil and not data_uri:
            return (
                f"<h1>{html.escape(titulo_reporte)}</h1>"
                f"<p class='sub'>{subtitulo}</p>"
            )

        celda_img = (
            f"<td style='border:none; width:58px; vertical-align:middle; padding:0 8px 0 0;'>"
            f"<img src='{data_uri}' width='52' height='52' /></td>"
            if data_uri
            else ""
        )
        detalles: list[str] = []
        if identificacion:
            detalles.append(html.escape(identificacion))
        if contacto:
            detalles.append(html.escape(contacto))
        bloque_detalles = (
            f"<br/><span style='font-size:8pt; color:#475569;'>{' &nbsp;|&nbsp; '.join(detalles)}</span>"
            if detalles
            else ""
        )
        etiqueta_tipo = html.escape(perfil.get("etiqueta_ambito", ""))
        etiqueta_sup = (
            f"<span style='font-size:7.5pt; color:#0284c7; font-weight:bold;'>{etiqueta_tipo.upper()}</span><br/>"
            if etiqueta_tipo
            else ""
        )
        return (
            "<table style='width:100%; border-collapse:collapse; border-bottom:1.5px solid #cbd5e1; margin-bottom:10px;'>"
            "<tr>"
            f"{celda_img}"
            "<td style='border:none; vertical-align:middle; padding:0 6px 6px 0;'>"
            f"{etiqueta_sup}"
            f"<span style='font-size:12pt; font-weight:bold; color:#0f172a;'>{html.escape(nombre_perfil)}</span>"
            f"{bloque_detalles}"
            "</td>"
            "<td style='border:none; text-align:right; vertical-align:middle; padding:0 0 6px 8px;'>"
            f"<span style='font-size:12.5pt; font-weight:bold; color:#0f172a;'>{html.escape(titulo_reporte)}</span><br/>"
            f"<span style='font-size:8pt; color:#475569;'>{subtitulo}</span>"
            "</td>"
            "</tr>"
            "</table>"
        )

    def exportar_movimientos_pdf(
        self,
        ruta_destino: Path,
        ambito: str | None = None,
        filtros: dict[str, object] | None = None,
        decimales: int = 2,
        datos_perfil: dict[str, str] | None = None,
    ) -> int:
        criterios = dict(filtros or {})
        if ambito and "ambito" not in criterios:
            criterios["ambito"] = ambito
        filas = self.servicio_finanzas.listar_movimientos(criterios or None)
        mapa_monedas = self.servicio_finanzas.obtener_mapa_monedas()
        etiqueta_ambito = html.escape((ambito or "Consolidado").capitalize())
        encabezado_html = self._construir_encabezado_pdf_html(
            "FDC-SKEMA · Reporte de Movimientos",
            f"Ámbito: {etiqueta_ambito} &nbsp;|&nbsp; Generado: {date.today().isoformat()} &nbsp;|&nbsp; Total registros: {len(filas)}",
            ambito=ambito,
            datos_perfil=datos_perfil,
        )

        filas_html: list[str] = []
        for fila in filas:
            moneda = str(fila["codigo_moneda"])
            monto_txt = self._formatear_monto_con_simbolo(
                fila["monto"], moneda, mapa_monedas, decimales=decimales
            )
            filas_html.append(
                "<tr>"
                f"<td>{html.escape(str(fila['fecha']))}</td>"
                f"<td>{html.escape(str(fila['tipo']).capitalize())}</td>"
                f"<td>{html.escape(str(fila['estado_pago']).capitalize())}</td>"
                f"<td>{html.escape(str(fila['cuenta_origen_nombre'] or '—'))}</td>"
                f"<td>{html.escape(str(fila['categoria_nombre'] or '—'))}</td>"
                f"<td style='text-align:right;'>{html.escape(monto_txt)}</td>"
                f"<td>{html.escape(str(fila['descripcion'] or ''))}</td>"
                "</tr>"
            )

        cuerpo_tabla = (
            "".join(filas_html)
            if filas_html
            else "<tr><td colspan='7' style='text-align:center;'>Sin movimientos registrados.</td></tr>"
        )
        contenido_html = f"""
        <html>
        <head>
        <style>
            body {{ font-family: sans-serif; font-size: 9pt; color: #111827; }}
            h1 {{ font-size: 14pt; margin-bottom: 2px; color: #0f172a; }}
            p.sub {{ font-size: 8.5pt; color: #475569; margin-top: 0; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 10px; }}
            th {{ background-color: #e2e8f0; color: #0f172a; text-align: left; padding: 5px; border: 1px solid #cbd5e1; font-size: 8pt; }}
            td {{ padding: 4px 5px; border: 1px solid #e2e8f0; font-size: 8pt; }}
        </style>
        </head>
        <body>
            {encabezado_html}
            <table>
                <thead>
                    <tr>
                        <th>Fecha</th>
                        <th>Tipo</th>
                        <th>Estado</th>
                        <th>Cuenta origen</th>
                        <th>Categoría</th>
                        <th style='text-align:right;'>Monto</th>
                        <th>Descripción</th>
                    </tr>
                </thead>
                <tbody>{cuerpo_tabla}</tbody>
            </table>
        </body>
        </html>
        """
        self._renderizar_html_a_pdf(contenido_html, Path(ruta_destino))
        return len(filas)

    def exportar_reporte_financiero_pdf(
        self,
        ruta_destino: Path,
        anio: int,
        mes: int,
        ambito: str | None = None,
        decimales: int = 2,
        datos_perfil: dict[str, str] | None = None,
    ) -> Path:
        tablero = self.servicio_finanzas.obtener_resumen_tablero(anio, mes, ambito)
        saldos = self.servicio_finanzas.obtener_saldos_cuentas(ambito)
        mapa_monedas = self.servicio_finanzas.obtener_mapa_monedas()
        desde = f"{anio:04d}-{mes:02d}-01"
        hasta = f"{anio:04d}-{mes:02d}-31"
        filtros: dict[str, object] = {"desde": desde, "hasta": hasta}
        if ambito:
            filtros["ambito"] = ambito
        movimientos = self.servicio_finanzas.listar_movimientos(filtros)

        simbolo = html.escape(str(tablero["simbolo_principal"]))
        moneda = html.escape(str(tablero["moneda_principal"]))
        nombre_mes = MESES_ES[max(1, min(mes, 12)) - 1]
        etiqueta_ambito = html.escape((ambito or "Consolidado").capitalize())

        filas_saldos = "".join(
            "<tr>"
            f"<td>{html.escape(str(s['nombre']))}</td>"
            f"<td>{html.escape(str(s['tipo']).capitalize())}</td>"
            f"<td>{html.escape(str(s['codigo_moneda']))}</td>"
            f"<td style='text-align:right;'>{html.escape(str(s['simbolo_moneda']))} {html.escape(formatear_monto_contable(s['saldo_actual'], decimales))}</td>"
            "</tr>"
            for s in saldos
        ) or "<tr><td colspan='4'>Sin cuentas registradas.</td></tr>"

        filas_presupuesto = "".join(
            "<tr>"
            f"<td>{html.escape(str(e['categoria']))}</td>"
            f"<td style='text-align:right;'>{simbolo} {html.escape(formatear_monto_contable(e['presupuesto'], decimales))}</td>"
            f"<td style='text-align:right;'>{simbolo} {html.escape(formatear_monto_contable(e['gastado'], decimales))}</td>"
            f"<td style='text-align:right;'>{html.escape(formatear_monto_contable(e['porcentaje'], 2))} %</td>"
            "</tr>"
            for e in tablero["ejecucion_presupuestaria"]
            if convertir_a_decimal(str(e["presupuesto"])) > Decimal("0.00")
            or convertir_a_decimal(str(e["gastado"])) > Decimal("0.00")
        ) or "<tr><td colspan='4'>Sin ejecución presupuestaria en el periodo.</td></tr>"

        filas_mov = "".join(
            "<tr>"
            f"<td>{html.escape(str(f['fecha']))}</td>"
            f"<td>{html.escape(str(f['tipo']).capitalize())}</td>"
            f"<td>{html.escape(str(f['cuenta_origen_nombre'] or '—'))}</td>"
            f"<td>{html.escape(str(f['categoria_nombre'] or '—'))}</td>"
            f"<td style='text-align:right;'>{html.escape(self._formatear_monto_con_simbolo(f['monto'], str(f['codigo_moneda']), mapa_monedas, decimales=decimales))}</td>"
            f"<td>{html.escape(str(f['descripcion'] or ''))}</td>"
            "</tr>"
            for f in movimientos
        ) or "<tr><td colspan='6'>Sin movimientos en este periodo.</td></tr>"

        encabezado_html = self._construir_encabezado_pdf_html(
            "FDC-SKEMA · Reporte Financiero",
            f"{nombre_mes} de {anio} &nbsp;|&nbsp; Ámbito: {etiqueta_ambito} &nbsp;|&nbsp; Moneda base: {moneda} ({simbolo})",
            ambito=ambito,
            datos_perfil=datos_perfil,
        )
        contenido_html = f"""
        <html>
        <head>
        <style>
            body {{ font-family: sans-serif; font-size: 9pt; color: #111827; }}
            h1 {{ font-size: 15pt; margin-bottom: 2px; color: #0f172a; }}
            h2 {{ font-size: 11pt; margin-top: 14px; margin-bottom: 4px; color: #1e293b; border-bottom: 1px solid #cbd5e1; padding-bottom: 2px; }}
            p.sub {{ font-size: 8.5pt; color: #475569; margin-top: 0; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 6px; }}
            th {{ background-color: #e2e8f0; color: #0f172a; text-align: left; padding: 4px; border: 1px solid #cbd5e1; font-size: 8pt; }}
            td {{ padding: 4px; border: 1px solid #e2e8f0; font-size: 8pt; }}
            table.resumen td {{ text-align: center; padding: 8px; background-color: #f8fafc; }}
            .kpi {{ font-size: 11pt; font-weight: bold; color: #0f172a; }}
        </style>
        </head>
        <body>
            {encabezado_html}

            <table class="resumen">
                <tr>
                    <td>Ingresos<br/><span class="kpi">{simbolo} {html.escape(formatear_monto_contable(tablero['ingresos'], decimales))}</span></td>
                    <td>Gastos<br/><span class="kpi">{simbolo} {html.escape(formatear_monto_contable(tablero['gastos'], decimales))}</span></td>
                    <td>Flujo neto<br/><span class="kpi">{simbolo} {html.escape(formatear_monto_contable(tablero['ahorro_neto'], decimales))}</span></td>
                    <td>Liquidez cuentas<br/><span class="kpi">{simbolo} {html.escape(formatear_monto_contable(tablero['liquidez_cuentas'], decimales))}</span></td>
                    <td>Patrimonio neto<br/><span class="kpi">{simbolo} {html.escape(formatear_monto_contable(tablero['patrimonio_neto'], decimales))}</span></td>
                </tr>
            </table>

            <p class="sub" style="margin-top:8px;">
                Pendientes por cobrar: {simbolo} {html.escape(formatear_monto_contable(tablero['pendientes_cobrar'], decimales))} &nbsp;|&nbsp;
                Pendientes por pagar: {simbolo} {html.escape(formatear_monto_contable(tablero['pendientes_pagar'], decimales))} &nbsp;|&nbsp;
                Registros pendientes: {tablero['cantidad_pendientes']}
            </p>

            <h2>Saldos por cuenta</h2>
            <table>
                <thead><tr><th>Cuenta</th><th>Tipo</th><th>Moneda</th><th style='text-align:right;'>Saldo actual</th></tr></thead>
                <tbody>{filas_saldos}</tbody>
            </table>

            <h2>Ejecución presupuestaria</h2>
            <table>
                <thead><tr><th>Categoría</th><th style='text-align:right;'>Presupuesto</th><th style='text-align:right;'>Gastado</th><th style='text-align:right;'>%</th></tr></thead>
                <tbody>{filas_presupuesto}</tbody>
            </table>

            <h2>Movimientos del periodo</h2>
            <table>
                <thead><tr><th>Fecha</th><th>Tipo</th><th>Cuenta</th><th>Categoría</th><th style='text-align:right;'>Monto</th><th>Descripción</th></tr></thead>
                <tbody>{filas_mov}</tbody>
            </table>
        </body>
        </html>
        """
        return self._renderizar_html_a_pdf(contenido_html, Path(ruta_destino))

    def exportar_estado_cuenta_pdf(
        self,
        ruta_destino: Path,
        id_cuenta: int,
        desde: str | None = None,
        hasta: str | None = None,
        incluir_pendientes: bool = False,
        decimales: int = 2,
        datos_perfil: dict[str, str] | None = None,
    ) -> Path:
        estado = self.servicio_finanzas.obtener_estado_cuenta(
            id_cuenta,
            desde=desde,
            hasta=hasta,
            incluir_pendientes=incluir_pendientes,
        )
        cuenta = estado["cuenta"]
        simbolo = html.escape(str(cuenta["simbolo_moneda"]))
        codigo = html.escape(str(cuenta["codigo_moneda"]))
        nombre_cuenta = html.escape(str(cuenta["nombre"]))
        ambito_cuenta = str(cuenta["ambito"])
        rango = (
            f"{estado['desde']} al {estado['hasta']}"
            if (estado["desde"] and estado["hasta"])
            else (
                f"Desde {estado['desde']}"
                if estado["desde"]
                else (f"Hasta {estado['hasta']}" if estado["hasta"] else "Historial completo")
            )
        )
        encabezado_html = self._construir_encabezado_pdf_html(
            f"Estado de Cuenta · {str(cuenta['nombre'])}",
            f"Cuenta {str(cuenta['tipo']).capitalize()} ({str(cuenta['codigo_moneda'])}) &nbsp;|&nbsp; Periodo: {rango} &nbsp;|&nbsp; Generado: {date.today().isoformat()}",
            ambito=ambito_cuenta,
            datos_perfil=datos_perfil,
        )

        filas_html: list[str] = []
        for linea in estado["lineas"]:
            entrada = convertir_a_decimal(linea["entrada"])
            salida = convertir_a_decimal(linea["salida"])
            txt_entrada = (
                f"{simbolo} {html.escape(formatear_monto_contable(entrada, decimales))}"
                if entrada > Decimal("0.00")
                else "—"
            )
            txt_salida = (
                f"{simbolo} {html.escape(formatear_monto_contable(salida, decimales))}"
                if salida > Decimal("0.00")
                else "—"
            )
            marca_conc = "✓" if linea["conciliado"] else "—"
            filas_html.append(
                "<tr>"
                f"<td>{html.escape(str(linea['fecha']))}</td>"
                f"<td style='text-align:center;'>{marca_conc}</td>"
                f"<td>{html.escape(str(linea['detalle_movimiento']))}</td>"
                f"<td>{html.escape(str(linea['categoria_nombre'] or '—'))}</td>"
                f"<td>{html.escape(str(linea['referencia'] or '—'))}</td>"
                f"<td style='text-align:right; color:#065f46;'>{txt_entrada}</td>"
                f"<td style='text-align:right; color:#991b1b;'>{txt_salida}</td>"
                f"<td style='text-align:right; font-weight:bold;'>{simbolo} {html.escape(formatear_monto_contable(linea['saldo_corrido'], decimales))}</td>"
                "</tr>"
            )
        cuerpo = (
            "".join(filas_html)
            if filas_html
            else "<tr><td colspan='8' style='text-align:center;'>Sin movimientos en el periodo seleccionado.</td></tr>"
        )
        contenido_html = f"""
        <html>
        <head>
        <style>
            body {{ font-family: sans-serif; font-size: 8.5pt; color: #111827; }}
            h1 {{ font-size: 14pt; margin-bottom: 2px; color: #0f172a; }}
            p.sub {{ font-size: 8pt; color: #475569; margin-top: 0; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 8px; }}
            th {{ background-color: #e2e8f0; color: #0f172a; text-align: left; padding: 4px; border: 1px solid #cbd5e1; font-size: 7.5pt; }}
            td {{ padding: 3.5px 4px; border: 1px solid #e2e8f0; font-size: 7.5pt; }}
            table.resumen td {{ text-align: center; padding: 6px; background-color: #f8fafc; }}
            .kpi {{ font-size: 10pt; font-weight: bold; color: #0f172a; }}
        </style>
        </head>
        <body>
            {encabezado_html}
            <table class="resumen">
                <tr>
                    <td>Saldo apertura<br/><span class="kpi">{simbolo} {html.escape(formatear_monto_contable(estado['saldo_apertura'], decimales))}</span></td>
                    <td>Ingresos / Entradas (+)<br/><span class="kpi" style="color:#065f46;">{simbolo} {html.escape(formatear_monto_contable(estado['total_ingresos'], decimales))}</span></td>
                    <td>Egresos / Salidas (−)<br/><span class="kpi" style="color:#991b1b;">{simbolo} {html.escape(formatear_monto_contable(estado['total_egresos'], decimales))}</span></td>
                    <td>Saldo final en libros<br/><span class="kpi">{simbolo} {html.escape(formatear_monto_contable(estado['saldo_final'], decimales))}</span></td>
                    <td>Saldo conciliado<br/><span class="kpi">{simbolo} {html.escape(formatear_monto_contable(estado['saldo_conciliado'], decimales))}</span></td>
                </tr>
            </table>
            <p class="sub" style="margin-top:6px;">
                Cuenta: {nombre_cuenta} ({codigo}) &nbsp;|&nbsp;
                Conciliados: {estado['cantidad_conciliados']} &nbsp;|&nbsp;
                Por conciliar: {estado['cantidad_sin_conciliar']} ({simbolo} {html.escape(formatear_monto_contable(estado['neto_sin_conciliar'], decimales))})
            </p>
            <table>
                <thead>
                    <tr>
                        <th>Fecha</th>
                        <th style='text-align:center;'>✓</th>
                        <th>Concepto</th>
                        <th>Categoría</th>
                        <th>Referencia</th>
                        <th style='text-align:right;'>Entrada (+)</th>
                        <th style='text-align:right;'>Salida (−)</th>
                        <th style='text-align:right;'>Saldo corrido</th>
                    </tr>
                </thead>
                <tbody>{cuerpo}</tbody>
            </table>
        </body>
        </html>
        """
        return self._renderizar_html_a_pdf(contenido_html, Path(ruta_destino))

    @staticmethod
    def _normalizar_fecha_csv(texto: str) -> str:
        limpio = str(texto or "").strip()
        if not limpio:
            raise ValueError("La fecha está vacía.")
        for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(limpio[:10], formato).date().isoformat()
            except ValueError:
                continue
        raise ValueError(f"Formato de fecha inválido: {limpio}")

    @staticmethod
    def _normalizar_tipo_csv(texto: str) -> str:
        limpio = str(texto or "").strip().lower()
        if limpio in ALIAS_TIPO_INGRESO:
            return "ingreso"
        if limpio in ALIAS_TIPO_GASTO:
            return "gasto"
        if limpio == "transferencia":
            return "transferencia"
        return limpio

    @staticmethod
    def _valor_conciliado_csv(texto: str) -> bool:
        return str(texto or "").strip().lower() in ("1", "si", "sí", "true", "conciliado", "✓")

    @staticmethod
    def _sanitizar_celda_csv(valor: object) -> str:
        texto = str(valor if valor is not None else "")
        if not texto:
            return ""
        if texto[0] in PREFIJOS_FORMULA_CSV or texto.lstrip(" ").startswith(("=", "+", "-", "@")):
            return f"'{texto}"
        return texto

    @staticmethod
    def _deshacer_escape_celda_csv(valor: str) -> str:
        texto = str(valor or "")
        if len(texto) >= 2 and texto[0] == "'" and (
            texto[1] in PREFIJOS_FORMULA_CSV
            or texto[1:].lstrip(" ").startswith(("=", "+", "-", "@"))
        ):
            return texto[1:]
        return texto

    # ------------------------------------------------------------------
    # Deduplicación SHA-256 para CSV
    # ------------------------------------------------------------------
    @staticmethod
    def _calcular_huella(
        fecha: str,
        tipo: str,
        monto: str | Decimal,
        codigo_moneda: str,
        descripcion: str,
    ) -> str:
        monto_normalizado = formatear_texto_moneda(monto)
        contenido = "|".join(
            [
                fecha.strip(),
                tipo.strip().lower(),
                monto_normalizado,
                codigo_moneda.strip().upper(),
                descripcion.strip(),
            ]
        )
        return hashlib.sha256(contenido.encode("utf-8")).hexdigest()

    def _existe_huella(self, huella: str) -> bool:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT 1 FROM movimientos WHERE huella_importacion = ? LIMIT 1;",
                (huella,),
            ).fetchone()
        return fila is not None

    def _existe_movimiento_equivalente(
        self,
        fecha: str,
        tipo: str,
        monto: str,
        codigo_moneda: str,
        descripcion: str,
    ) -> bool:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                """
                SELECT 1 FROM movimientos
                WHERE fecha = ? AND tipo = ? AND monto = ?
                  AND codigo_moneda = ?
                  AND TRIM(COALESCE(descripcion, '')) = TRIM(?)
                LIMIT 1;
                """,
                (fecha, tipo, monto, codigo_moneda, descripcion.strip()),
            ).fetchone()
        return fila is not None

    # ------------------------------------------------------------------
    # Mapas de resolución de nombres
    # ------------------------------------------------------------------
    def _mapa_cuentas(self) -> tuple[dict[str, int], dict[int, str]]:
        por_nombre: dict[str, int] = {}
        moneda_por_id: dict[int, str] = {}
        for fila in self.servicio_finanzas.listar_cuentas(solo_activas=False):
            ident = int(fila["id"])
            por_nombre[str(fila["nombre"]).strip().lower()] = ident
            moneda_por_id[ident] = str(fila["codigo_moneda"]).strip().upper()
        return por_nombre, moneda_por_id

    def _mapa_categorias(self) -> dict[str, int]:
        return {
            str(fila["nombre"]).strip().lower(): int(fila["id"])
            for fila in self.servicio_finanzas.listar_categorias()
        }

    def _mapa_contactos(self) -> dict[str, int]:
        return {
            str(fila["nombre"]).strip().lower(): int(fila["id"])
            for fila in self.servicio_finanzas.listar_contactos()
        }

    def _mapa_inventario(self) -> dict[str, int]:
        mapa: dict[str, int] = {}
        for fila in self.servicio_finanzas.listar_inventario():
            mapa[str(fila["nombre"]).strip().lower()] = int(fila["id"])
            if fila["codigo"]:
                mapa.setdefault(str(fila["codigo"]).strip().lower(), int(fila["id"]))
        return mapa

    # ------------------------------------------------------------------
    # Importación / exportación CSV
    # ------------------------------------------------------------------
    def exportar_movimientos_csv(self, ruta_destino: Path, ambito: str | None = None) -> int:
        return self.exportar_movimientos_a_csv(
            ruta_destino, {"ambito": ambito} if ambito else None
        )

    def importar_movimientos_csv(
        self,
        ruta_origen: Path,
        id_cuenta_por_defecto: int,
    ) -> dict[str, int]:
        resultado = self.importar_movimientos_desde_csv(
            ruta_origen,
            id_cuenta_por_defecto=id_cuenta_por_defecto,
        )
        return {
            "insertados": int(resultado["importados"]),
            "omitidos": int(resultado["duplicados"]) + int(resultado["omitidos"]),
        }

    def generar_plantilla_csv_cuenta(
        self,
        ruta_destino: Path,
        id_cuenta: int | None = None,
    ) -> Path:
        codigo_moneda = str(self.servicio_finanzas.obtener_moneda_principal()["codigo"]).upper()
        if id_cuenta is not None:
            for fila_cta in self.servicio_finanzas.listar_cuentas(solo_activas=False):
                if int(fila_cta["id"]) == int(id_cuenta):
                    codigo_moneda = str(fila_cta["codigo_moneda"]).strip().upper()
                    break
        hoy = date.today().isoformat()
        destino = Path(ruta_destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        with destino.open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.writer(archivo, delimiter=";")
            escritor.writerow(COLUMNAS_PLANTILLA_CSV_CUENTA)
            escritor.writerow(
                [hoy, "ingreso", "1000.00", codigo_moneda, "Ejemplo depósito recibido", "Ingresos", "REF-001", "transferencia", "pagado", "no"]
            )
            escritor.writerow(
                [hoy, "gasto", "125.50", codigo_moneda, "Ejemplo comisión o pago", "Operación", "REF-002", "transferencia", "pagado", "no"]
            )
        return destino

    def exportar_estado_cuenta_csv(
        self,
        ruta_destino: Path,
        id_cuenta: int,
        desde: str | None = None,
        hasta: str | None = None,
        incluir_pendientes: bool = False,
    ) -> int:
        estado = self.servicio_finanzas.obtener_estado_cuenta(
            id_cuenta,
            desde=desde,
            hasta=hasta,
            incluir_pendientes=incluir_pendientes,
        )
        codigo_cta = str(estado["cuenta"]["codigo_moneda"])
        destino = Path(ruta_destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        with destino.open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.writer(archivo, delimiter=";")
            escritor.writerow(COLUMNAS_ESTADO_CUENTA_CSV)
            for linea in estado["lineas"]:
                escritor.writerow(
                    [
                        linea["fecha"],
                        linea["tipo"],
                        formatear_texto_moneda(linea["monto_original"]),
                        linea["codigo_moneda_original"] or codigo_cta,
                        self._sanitizar_celda_csv(linea["descripcion"] or linea["detalle_movimiento"]),
                        self._sanitizar_celda_csv(linea["categoria_nombre"]),
                        self._sanitizar_celda_csv(linea["referencia"]),
                        self._sanitizar_celda_csv(linea["medio_pago"]),
                        linea["estado_pago"],
                        "si" if linea["conciliado"] else "no",
                        formatear_texto_moneda(linea["entrada"]),
                        formatear_texto_moneda(linea["salida"]),
                        formatear_texto_moneda(linea["saldo_corrido"]),
                        self._sanitizar_celda_csv(linea["cuenta_origen_nombre"]),
                        self._sanitizar_celda_csv(linea["cuenta_destino_nombre"]),
                    ]
                )
        return len(estado["lineas"])

    @staticmethod
    def _validar_encabezados_csv(
        encabezados: dict[str, str],
        forzar_cuenta_destino: bool,
    ) -> None:
        """Verifica que existan las columnas mínimas requeridas en el archivo CSV."""
        if forzar_cuenta_destino:
            tiene_fecha = "fecha" in encabezados
            tiene_monto = "monto" in encabezados or (
                ("entrada" in encabezados or "ingreso" in encabezados)
                and ("salida" in encabezados or "egreso" in encabezados)
            )
            if not tiene_fecha or not tiene_monto:
                raise ValueError(
                    "El extracto CSV debe incluir 'fecha' y 'monto' (o columnas entrada/salida)."
                )
            return
        faltantes = [col for col in COLUMNAS_CSV_REQUERIDAS if col not in encabezados]
        if faltantes:
            raise ValueError("Faltan columnas obligatorias en el CSV: " + ", ".join(faltantes))

    def _extraer_tipo_y_monto_fila_csv(
        self,
        datos: dict[str, str],
        forzar_cuenta_destino: bool,
    ) -> tuple[str, Decimal]:
        """Normaliza el tipo contable y el monto Decimal positivo de una fila CSV."""
        if datos.get("monto"):
            monto_crudo = convertir_a_decimal(datos.get("monto"))
            tipo_bruto = datos.get("tipo", "")
            if not tipo_bruto and forzar_cuenta_destino:
                tipo = "gasto" if monto_crudo < Decimal("0.00") else "ingreso"
                monto = abs(monto_crudo)
            else:
                tipo = self._normalizar_tipo_csv(tipo_bruto)
                monto = (
                    abs(monto_crudo)
                    if (forzar_cuenta_destino and tipo in ("ingreso", "gasto"))
                    else monto_crudo
                )
        elif forzar_cuenta_destino:
            ent_val = convertir_a_decimal(datos.get("entrada") or datos.get("ingreso") or "0")
            sal_val = convertir_a_decimal(datos.get("salida") or datos.get("egreso") or "0")
            if ent_val > Decimal("0.00"):
                tipo, monto = "ingreso", ent_val
            elif sal_val > Decimal("0.00"):
                tipo, monto = "gasto", sal_val
            else:
                raise ValueError("La fila no tiene monto en entrada ni salida.")
        else:
            tipo = self._normalizar_tipo_csv(datos.get("tipo", ""))
            monto = convertir_a_decimal(datos.get("monto") or "0.00")

        if monto <= Decimal("0.00"):
            raise ValueError("El monto debe ser mayor que cero.")
        return tipo, monto

    @staticmethod
    def _resolver_cuentas_fila_csv(
        datos: dict[str, str],
        tipo: str,
        mapa_cuentas: dict[str, int],
        id_cuenta_por_defecto: int | None,
        forzar_cuenta_destino: bool,
    ) -> tuple[str, int, int | None]:
        """Resuelve cuenta origen y destino (en transferencias) para una fila CSV."""
        nombre_cuenta = datos.get("cuenta_origen", "")
        if forzar_cuenta_destino and id_cuenta_por_defecto is not None:
            id_cuenta = int(id_cuenta_por_defecto)
        elif nombre_cuenta:
            id_cuenta = mapa_cuentas.get(nombre_cuenta.lower())
            if id_cuenta is None:
                raise ValueError(f"cuenta de origen «{nombre_cuenta}» no encontrada.")
        elif id_cuenta_por_defecto is not None:
            id_cuenta = int(id_cuenta_por_defecto)
        else:
            raise ValueError("Falta la cuenta de origen.")

        if tipo != "transferencia":
            return tipo, id_cuenta, None

        nombre_destino = datos.get("cuenta_destino", "")
        if forzar_cuenta_destino and id_cuenta_por_defecto is not None:
            id_dest_map = mapa_cuentas.get(nombre_destino.lower()) if nombre_destino else None
            id_orig_map = mapa_cuentas.get(nombre_cuenta.lower()) if nombre_cuenta else None
            if id_dest_map == int(id_cuenta_por_defecto) and id_orig_map is not None:
                return tipo, id_orig_map, int(id_cuenta_por_defecto)
            if id_dest_map is not None and id_dest_map != id_cuenta:
                return tipo, id_cuenta, id_dest_map
            return "gasto", id_cuenta, None

        if not nombre_destino:
            raise ValueError("Una transferencia requiere cuenta de destino.")
        id_cuenta_destino = mapa_cuentas.get(nombre_destino.lower())
        if id_cuenta_destino is None:
            raise ValueError(f"cuenta de destino «{nombre_destino}» no encontrada.")
        return tipo, id_cuenta, id_cuenta_destino

    def _resolver_categoria_fila_csv(
        self,
        nombre_categoria: str,
        tipo: str,
        ambito: str,
        codigo_moneda: str,
        mapa_categorias: dict[str, int],
        mapa_categorias_ambito: dict[tuple[str, str, str], int],
        crear_categorias_faltantes: bool,
    ) -> int | None:
        """Busca o crea (si está habilitado) la categoría indicada en una fila CSV."""
        if not nombre_categoria:
            return None
        flujo_cat = tipo if tipo in ("ingreso", "gasto", "transferencia") else "gasto"
        clave_cat = nombre_categoria.lower()
        id_categoria = mapa_categorias_ambito.get(
            (clave_cat, ambito, flujo_cat)
        ) or mapa_categorias.get(clave_cat)
        if id_categoria is not None:
            return id_categoria
        if not crear_categorias_faltantes:
            raise ValueError(f"categoría «{nombre_categoria}» no encontrada.")
        id_nueva = self.servicio_finanzas.agregar_categoria(
            nombre=nombre_categoria,
            flujo=flujo_cat,
            ambito=ambito,
            codigo_moneda=codigo_moneda,
        )
        mapa_categorias[clave_cat] = id_nueva
        mapa_categorias_ambito[(clave_cat, ambito, flujo_cat)] = id_nueva
        return id_nueva

    @staticmethod
    def _resolver_referencias_fila_csv(
        datos: dict[str, str],
        mapa_contactos: dict[str, int],
        mapa_inventario: dict[str, int],
    ) -> tuple[int | None, int | None]:
        """Resuelve contacto y artículo de inventario opcionales desde la fila CSV."""
        id_contacto = None
        nombre_contacto = datos.get("contacto", "")
        if nombre_contacto:
            id_contacto = mapa_contactos.get(nombre_contacto.lower())
            if id_contacto is None:
                raise ValueError(f"contacto «{nombre_contacto}» no encontrado.")

        id_articulo = None
        nombre_articulo = datos.get("articulo", "")
        if nombre_articulo:
            id_articulo = mapa_inventario.get(nombre_articulo.lower())
            if id_articulo is None:
                raise ValueError(f"artículo «{nombre_articulo}» no encontrado.")
        return id_contacto, id_articulo

    def _importar_fila_csv(
        self,
        datos: dict[str, str],
        contexto: dict[str, object],
    ) -> bool:
        """Procesa e inserta una fila CSV validada; devuelve False si ya existe duplicado."""
        forzar_cta = bool(contexto["forzar_cuenta_destino"])
        fecha = self._normalizar_fecha_csv(datos.get("fecha", ""))
        tipo, monto = self._extraer_tipo_y_monto_fila_csv(datos, forzar_cta)
        tipo, id_cuenta, id_cuenta_destino = self._resolver_cuentas_fila_csv(
            datos,
            tipo,
            contexto["mapa_cuentas"],
            contexto["id_cuenta_por_defecto"],
            forzar_cta,
        )

        moneda_por_cuenta = contexto["moneda_por_cuenta"]
        ambito_por_cuenta = contexto["ambito_por_cuenta"]
        codigo_moneda = (
            datos.get("codigo_moneda", "").upper()
            or moneda_por_cuenta.get(id_cuenta, "")
            or str(contexto["moneda_principal"])
        )
        descripcion = datos.get("descripcion", "")
        estado_pago = datos.get("estado_pago", "").lower() or "pagado"
        ambito_def = ambito_por_cuenta.get(id_cuenta, "personal") if forzar_cta else "personal"
        ambito = datos.get("ambito", "").lower() or ambito_def
        cantidad = convertir_a_decimal(datos.get("cantidad") or "1.00")
        porcentaje_impuesto = convertir_a_decimal(datos.get("porcentaje_impuesto") or "0.00")
        porcentaje_descuento = convertir_a_decimal(datos.get("porcentaje_descuento") or "0.00")
        tasa_cambio = convertir_tasa_decimal(datos.get("tasa_cambio") or "1.00")
        if tasa_cambio <= Decimal("0.000000"):
            tasa_cambio = Decimal("1.000000")

        id_categoria = self._resolver_categoria_fila_csv(
            datos.get("categoria", ""),
            tipo,
            ambito,
            codigo_moneda,
            contexto["mapa_categorias"],
            contexto["mapa_categorias_ambito"],
            bool(contexto["crear_categorias_faltantes"]),
        )
        id_contacto, id_articulo = self._resolver_referencias_fila_csv(
            datos,
            contexto["mapa_contactos"],
            contexto["mapa_inventario"],
        )

        huella = self._calcular_huella(fecha, tipo, monto, codigo_moneda, descripcion)
        if self._existe_huella(huella) or self._existe_movimiento_equivalente(
            fecha, tipo, formatear_texto_moneda(monto), codigo_moneda, descripcion
        ):
            return False

        id_mov = self.servicio_finanzas.agregar_movimiento(
            fecha=fecha,
            tipo=tipo,
            id_cuenta_origen=id_cuenta,
            id_cuenta_destino=id_cuenta_destino,
            monto=monto,
            ambito=ambito,
            estado_pago=estado_pago,
            id_categoria=id_categoria,
            id_contacto=id_contacto,
            id_articulo_inventario=id_articulo,
            cantidad=cantidad,
            porcentaje_impuesto=porcentaje_impuesto,
            codigo_moneda=codigo_moneda,
            tasa_cambio=tasa_cambio,
            descripcion=descripcion,
            etiqueta=datos.get("etiqueta", ""),
            huella_importacion=huella,
            fecha_pago=datos.get("fecha_pago", ""),
            monto_abonado=datos.get("monto_abonado") or None,
            porcentaje_descuento=porcentaje_descuento,
            medio_pago=datos.get("medio_pago", ""),
            referencia=datos.get("referencia", ""),
        )
        if self._valor_conciliado_csv(datos.get("conciliado", "")):
            self.servicio_finanzas.cambiar_conciliacion_movimiento(id_mov, True)
        return True

    def importar_movimientos_desde_csv(
        self,
        ruta: Path,
        id_cuenta_por_defecto: int | None = None,
        forzar_cuenta_destino: bool = False,
        crear_categorias_faltantes: bool = False,
    ) -> dict[str, object]:
        """Importa movimientos desde CSV con deduplicación SHA-256 y sanitización inversa."""
        ruta_csv = Path(ruta)
        if not ruta_csv.exists():
            raise FileNotFoundError(f"No existe el archivo CSV: {ruta_csv}")

        mapa_cuentas, moneda_por_cuenta = self._mapa_cuentas()
        contexto: dict[str, object] = {
            "mapa_cuentas": mapa_cuentas,
            "moneda_por_cuenta": moneda_por_cuenta,
            "ambito_por_cuenta": {
                int(f["id"]): str(f["ambito"]).strip().lower()
                for f in self.servicio_finanzas.listar_cuentas(solo_activas=False)
            },
            "mapa_categorias_ambito": {
                (
                    str(f["nombre"]).strip().lower(),
                    str(f["ambito"]).strip().lower(),
                    str(f["flujo"]).strip().lower(),
                ): int(f["id"])
                for f in self.servicio_finanzas.listar_categorias()
            },
            "mapa_categorias": self._mapa_categorias(),
            "mapa_contactos": self._mapa_contactos(),
            "mapa_inventario": self._mapa_inventario(),
            "moneda_principal": str(self.servicio_finanzas.obtener_moneda_principal()["codigo"]),
            "id_cuenta_por_defecto": id_cuenta_por_defecto,
            "forzar_cuenta_destino": forzar_cuenta_destino,
            "crear_categorias_faltantes": crear_categorias_faltantes,
        }

        importados = 0
        duplicados = 0
        omitidos = 0
        errores: list[str] = []

        with ruta_csv.open("r", encoding="utf-8-sig", newline="") as archivo:
            primera_linea = archivo.readline()
            if not primera_linea:
                raise ValueError("El archivo CSV está vacío o no tiene encabezados.")
            delimitador = _detectar_delimitador_csv(primera_linea)
            archivo.seek(0)

            lector = csv.DictReader(archivo, delimiter=delimitador)
            if lector.fieldnames is None:
                raise ValueError("El archivo CSV está vacío o no tiene encabezados.")
            encabezados = {
                str(clave).strip().lower().lstrip("\ufeff"): str(clave)
                for clave in lector.fieldnames
            }
            self._validar_encabezados_csv(encabezados, forzar_cuenta_destino)

            for numero_fila, fila in enumerate(lector, start=2):
                datos = {
                    columna: (
                        self._deshacer_escape_celda_csv(str(fila.get(clave_real, "") or "").strip())
                        if columna in COLUMNAS_TEXTO_CSV_SANITIZABLES
                        else str(fila.get(clave_real, "") or "").strip()
                    )
                    for columna, clave_real in encabezados.items()
                }
                try:
                    if self._importar_fila_csv(datos, contexto):
                        importados += 1
                    else:
                        duplicados += 1
                except (ValueError, sqlite3.Error) as error:
                    omitidos += 1
                    errores.append(f"Fila {numero_fila}: {error}")

        return {
            "importados": importados,
            "duplicados": duplicados,
            "omitidos": omitidos,
            "errores": errores,
        }

    def exportar_movimientos_a_csv(
        self,
        ruta: Path,
        filtros: dict[str, object] | None = None,
    ) -> int:
        ruta_csv = Path(ruta)
        ruta_csv.parent.mkdir(parents=True, exist_ok=True)
        filas = self.servicio_finanzas.listar_movimientos(filtros)
        with ruta_csv.open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.writer(archivo, delimiter=";")
            escritor.writerow(COLUMNAS_CSV_SOPORTADAS)
            for fila in filas:
                escritor.writerow(
                    [
                        fila["fecha"],
                        fila["tipo"],
                        fila["monto"],
                        fila["codigo_moneda"],
                        self._sanitizar_celda_csv(fila["descripcion"] or ""),
                        fila["estado_pago"],
                        fila["ambito"],
                        self._sanitizar_celda_csv(fila["categoria_nombre"] or ""),
                        self._sanitizar_celda_csv(fila["cuenta_origen_nombre"] or ""),
                        self._sanitizar_celda_csv(fila["cuenta_destino_nombre"] or ""),
                        self._sanitizar_celda_csv(fila["contacto_nombre"] or ""),
                        self._sanitizar_celda_csv(fila["articulo_nombre"] or ""),
                        fila["cantidad"],
                        fila["porcentaje_impuesto"],
                        fila["tasa_cambio"],
                        self._sanitizar_celda_csv(fila["etiqueta"] or ""),
                        fila["fecha_pago"] or "",
                        fila["monto_abonado"] or "0.00",
                        fila["porcentaje_descuento"] or "0.00",
                        self._sanitizar_celda_csv(fila["medio_pago"] or ""),
                        self._sanitizar_celda_csv(fila["referencia"] or ""),
                    ]
                )
        return len(filas)

    # ------------------------------------------------------------------
    # Calendario ICS (RFC 5545)
    # ------------------------------------------------------------------
    def importar_agenda_ics(self, ruta_origen: Path) -> dict[str, int]:
        resultado = self.importar_eventos_desde_ics(ruta_origen)
        return {
            "insertados": int(resultado.get("importados", 0)),
            "omitidos": int(resultado.get("duplicados", 0))
            + int(resultado.get("omitidos", 0)),
        }

    def exportar_agenda_ics(self, ruta_destino: Path) -> int:
        return self.exportar_agenda_a_ics(ruta_destino)

    @staticmethod
    def _escapar_texto_ics(texto: str) -> str:
        return (
            str(texto)
            .replace("\\", "\\\\")
            .replace(";", "\\;")
            .replace(",", "\\,")
            .replace("\r\n", "\\n")
            .replace("\n", "\\n")
        )

    @staticmethod
    def _desescapar_texto_ics(texto: str) -> str:
        resultado: list[str] = []
        escape = False
        for caracter in str(texto):
            if escape:
                resultado.append("\n" if caracter in ("n", "N") else caracter)
                escape = False
            elif caracter == "\\":
                escape = True
            else:
                resultado.append(caracter)
        return "".join(resultado)

    @staticmethod
    def _plegar_linea_ics(linea: str) -> str:
        if len(linea.encode("utf-8")) <= 75:
            return linea
        partes: list[str] = []
        restante = linea
        primera = True
        while restante:
            limite = 75 if primera else 74
            trozo = restante[:limite]
            while len(trozo.encode("utf-8")) > limite:
                trozo = trozo[:-1]
            partes.append(("" if primera else " ") + trozo)
            restante = restante[len(trozo) :]
            primera = False
        return "\r\n".join(partes)

    @staticmethod
    def _formatear_datetime_ics(valor: str) -> str:
        fecha = str(valor).strip()
        if not fecha:
            return ""
        if "T" in fecha:
            limpio = fecha.replace("Z", "").split(".")[0].replace("-", "").replace(":", "")
            return limpio[:15].ljust(15, "0")
        return fecha.replace("-", "") + "T000000"

    def exportar_agenda_a_ics(self, ruta: Path, ambito: str | None = None) -> int:
        sql = "SELECT * FROM eventos_agenda"
        parametros: list[object] = []
        if ambito:
            sql += " WHERE ambito = ?"
            parametros.append(ambito.strip().lower())
        sql += " ORDER BY fecha_inicio ASC, hora_inicio ASC;"

        lineas: list[str] = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            f"PRODID:{IDENTIFICADOR_PRODUCTO_ICS}",
            "CALSCALE:GREGORIAN",
            "METHOD:PUBLISH",
        ]

        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(sql, parametros).fetchall()
            for fila in filas:
                uid = fila["codigo_externo"]
                if not uid:
                    uid = f"skema-{int(fila['id'])}-{uuid.uuid4().hex[:12]}"
                    conexion.execute(
                        "UPDATE eventos_agenda SET codigo_externo = ? WHERE id = ?;",
                        (uid, int(fila["id"])),
                    )

                tipo_registro = str(fila["tipo_registro"] or "evento")
                hora_inicio = str(fila["hora_inicio"] or "").strip()
                fecha_inicio = str(fila["fecha_inicio"])
                fecha_fin = str(fila["fecha_fin"] or fecha_inicio)
                hora_fin = str(fila["hora_fin"] or hora_inicio).strip()

                lineas.append("BEGIN:VEVENT")
                lineas.append(f"UID:{uid}")
                lineas.append(f"X-FDC-TIPO:{tipo_registro}")

                if tipo_registro == "fecha" and not hora_inicio:
                    lineas.append(f"DTSTART;VALUE=DATE:{fecha_inicio.replace('-', '')}")
                    lineas.append(f"DTEND;VALUE=DATE:{fecha_fin.replace('-', '')}")
                else:
                    dt_inicio = self._formatear_datetime_ics(
                        fecha_inicio + (f"T{hora_inicio}" if hora_inicio else "")
                    )
                    dt_fin = self._formatear_datetime_ics(
                        fecha_fin + (f"T{hora_fin}" if hora_fin else "")
                    )
                    lineas.append(f"DTSTART:{dt_inicio}")
                    lineas.append(f"DTEND:{dt_fin}")

                lineas.append("DTSTAMP:" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
                lineas.append("SUMMARY:" + self._escapar_texto_ics(str(fila["titulo"])))
                notas = str(fila["notas"] or "")
                if notas:
                    lineas.append("DESCRIPTION:" + self._escapar_texto_ics(notas))
                lineas.append("CATEGORIES:" + self._escapar_texto_ics(str(fila["ambito"])))
                if int(fila["minutos_aviso"] or 0) > 0:
                    lineas.append("BEGIN:VALARM")
                    lineas.append("ACTION:DISPLAY")
                    lineas.append("DESCRIPTION:Recordatorio")
                    lineas.append(f"TRIGGER:-PT{int(fila['minutos_aviso'])}M")
                    lineas.append("END:VALARM")
                lineas.append("END:VEVENT")

        lineas.append("END:VCALENDAR")
        cuerpo = "\r\n".join(self._plegar_linea_ics(linea) for linea in lineas) + "\r\n"
        destino = Path(ruta)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(cuerpo, encoding="utf-8")
        return len(filas)

    def importar_eventos_desde_ics(self, ruta: Path) -> dict[str, object]:
        ruta_ics = Path(ruta)
        if not ruta_ics.exists():
            raise FileNotFoundError(f"No existe el archivo ICS: {ruta_ics}")

        contenido = ruta_ics.read_text(encoding="utf-8-sig", errors="replace")
        contenido = contenido.replace("\r\n", "\n").replace("\r", "\n")
        lineas_desplegadas: list[str] = []
        for linea in contenido.split("\n"):
            if linea[:1] in (" ", "\t") and lineas_desplegadas:
                lineas_desplegadas[-1] += linea[1:]
            else:
                lineas_desplegadas.append(linea)

        importados = 0
        duplicados = 0
        omitidos = 0
        errores: list[str] = []

        bloque: dict[str, str] = {}
        en_evento = False
        bloques: list[dict[str, str]] = []
        for linea in lineas_desplegadas:
            linea_limpia = linea.strip().upper()
            if linea_limpia == "BEGIN:VEVENT":
                en_evento = True
                bloque = {}
                continue
            if linea_limpia == "END:VEVENT":
                en_evento = False
                if bloque:
                    bloques.append(bloque)
                continue
            if en_evento and ":" in linea:
                clave, valor = linea.split(":", 1)
                clave_limpia = clave.split(";", 1)[0].strip().upper()
                bloque[clave_limpia] = valor.strip()

        with self.gestor_bd.conectar() as conexion:
            filas_existentes = {
                str(fila[0])
                for fila in conexion.execute(
                    "SELECT codigo_externo FROM eventos_agenda WHERE codigo_externo IS NOT NULL;"
                ).fetchall()
            }

        for bloque_evento in bloques:
            uid = bloque_evento.get("UID", "").strip()
            titulo = self._desescapar_texto_ics(bloque_evento.get("SUMMARY", "")).strip()
            dt_inicio = bloque_evento.get("DTSTART", "").strip()
            if not uid:
                uid = f"skema-ics-{uuid.uuid4().hex[:16]}"
            if not titulo:
                omitidos += 1
                errores.append("VEVENT sin SUMMARY ignorado.")
                continue
            if uid in filas_existentes:
                duplicados += 1
                continue
            try:
                fecha_inicio, hora_inicio = self._parsear_datetime_ics(dt_inicio)
                fecha_fin, hora_fin = self._parsear_datetime_ics(
                    bloque_evento.get("DTEND", "")
                )
                notas = self._desescapar_texto_ics(bloque_evento.get("DESCRIPTION", ""))
                ambito = bloque_evento.get("CATEGORIES", "").strip().lower()
                if ambito not in ("personal", "negocio"):
                    ambito = "personal"
                tipo_registro = bloque_evento.get("X-FDC-TIPO", "").strip().lower()
                if tipo_registro not in ("tarea", "evento", "fecha"):
                    tipo_registro = "fecha" if not hora_inicio else "evento"

                self.servicio_agenda.agregar_evento(
                    titulo=titulo,
                    fecha_inicio=fecha_inicio,
                    hora_inicio=hora_inicio,
                    fecha_fin=fecha_fin,
                    hora_fin=hora_fin,
                    ambito=ambito,
                    minutos_aviso=0 if tipo_registro == "fecha" else 15,
                    notas=notas,
                    codigo_externo=uid,
                    tipo_registro=tipo_registro,
                )
                filas_existentes.add(uid)
                importados += 1
            except (ValueError, sqlite3.Error) as error:
                omitidos += 1
                errores.append(f"Evento «{titulo}»: {error}")

        return {
            "importados": importados,
            "duplicados": duplicados,
            "omitidos": omitidos,
            "errores": errores,
        }

    @staticmethod
    def _parsear_datetime_ics(valor: str) -> tuple[str, str]:
        limpio = valor.strip().replace("Z", "")
        if not limpio:
            return "", ""
        if "T" in limpio:
            fecha_texto, hora_texto = limpio.split("T", 1)
            fecha_iso = f"{fecha_texto[:4]}-{fecha_texto[4:6]}-{fecha_texto[6:8]}"
            hora_iso = f"{hora_texto[:2]}:{hora_texto[2:4]}" if len(hora_texto) >= 4 else ""
            return fecha_iso, hora_iso
        fecha_iso = f"{limpio[:4]}-{limpio[4:6]}-{limpio[6:8]}"
        return fecha_iso, ""

    # ------------------------------------------------------------------
    # Respaldo y restauración compatibles con bóveda en RAM (anti-WAL)
    # ------------------------------------------------------------------
    def crear_respaldo_bd(self, ruta_destino: Path) -> Path:
        return self.respaldar_base_datos(ruta_destino)

    def restaurar_respaldo_bd(self, ruta_origen: Path) -> None:
        self.restaurar_base_datos(ruta_origen)

    def respaldar_base_datos(self, ruta_destino: Path) -> Path:
        return self.gestor_bd.respaldar_a_archivo(Path(ruta_destino))

    def restaurar_base_datos(self, ruta_respaldo: Path) -> None:
        self.gestor_bd.restaurar_desde_archivo(Path(ruta_respaldo))


__all__ = [
    "COLUMNAS_CSV_REQUERIDAS",
    "COLUMNAS_CSV_SOPORTADAS",
    "COLUMNAS_ESTADO_CUENTA_CSV",
    "COLUMNAS_PLANTILLA_CSV_CUENTA",
    "IDENTIFICADOR_PRODUCTO_ICS",
    "ServicioArchivos",
]
