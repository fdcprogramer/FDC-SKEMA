"""Gestión cifrada de plantillas personalizadas (membretes gráficos y HTML/CSS seguro)."""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QImageReader

from fdc_skema.nucleo.base_datos import GestorBaseDatos

AMBITOS_PLANTILLA = ("personal", "negocio")
TIPOS_DOCUMENTO_SOPORTADOS = (
    "cotizacion",
    "factura",
    "nota_entrega",
    "recibo",
    "reporte_financiero",
)
TIPOS_PLANTILLA_POR_AMBITO: dict[str, tuple[str, ...]] = {
    "negocio": ("cotizacion", "factura", "nota_entrega", "reporte_financiero"),
    "personal": ("recibo", "nota_entrega", "reporte_financiero"),
}
MODOS_PLANTILLA_VALIDOS = ("membrete_imagen", "html_css")
MAXIMO_BYTES_MEMBRETE = 5 * 1024 * 1024
MAXIMO_BYTES_HTML = 512 * 1024

ESTILOS_PREDEFINIDOS_BASE: tuple[tuple[int, str], ...] = (
    (1, "Ejecutiva Clásica"),
    (2, "Minimalista Ahorro de Tinta"),
    (3, "Técnica / Operativa"),
    (4, "Moderna con Franja de Identidad"),
    (5, "Compacta / Media Carta y Térmica POS"),
)

ETIQUETAS_TIPO_PLANTILLA: dict[str, str] = {
    "cotizacion": "Cotización",
    "factura": "Factura",
    "nota_entrega": "Nota de Entrega",
    "recibo": "Recibo",
    "reporte_financiero": "Reportes Financieros",
}

VARIABLES_HTML_DOCUMENTADAS: tuple[tuple[str, str], ...] = (
    ("{{emisor_nombre}}", "Razón social o nombre completo del perfil activo"),
    ("{{emisor_documento}}", "RIF, NIT, RUC o cédula del perfil activo"),
    ("{{emisor_contacto}}", "Teléfono y correo del perfil activo"),
    ("{{emisor_direccion}}", "Dirección configurada en el perfil activo"),
    ("{{emisor_logo_img}}", "Etiqueta <img> apuntando a skema://logo en memoria"),
    ("{{doc_titulo}}", "Título del documento o reporte"),
    ("{{doc_numero}}", "Número correlativo o periodo"),
    ("{{doc_estado}}", "Estado actual del documento"),
    ("{{doc_fecha}}", "Fecha de emisión"),
    ("{{doc_compromiso}}", "Fecha de validez / vencimiento / despacho"),
    ("{{receptor_nombre}}", "Nombre o razón social del receptor"),
    ("{{receptor_documento}}", "Documento fiscal o de identidad del receptor"),
    ("{{receptor_contacto}}", "Teléfono / correo del receptor"),
    ("{{receptor_direccion}}", "Dirección del receptor / entrega"),
    ("{{kpis_reporte_html}}", "Tarjetas KPI del reporte financiero"),
    ("{{tabla_cabecera_html}}", "Cabecera de columnas de la tabla principal"),
    ("{{tabla_filas_html}}", "Filas HTML escapadas del documento o reporte"),
    ("{{subtotal}}", "Subtotal formateado"),
    ("{{descuento}}", "Descuento total formateado"),
    ("{{impuesto}}", "Impuesto total formateado"),
    ("{{total}}", "Total general formateado"),
    ("{{equivalente_secundario}}", "Total equivalente en moneda secundaria"),
    ("{{total_renglones}}", "Cantidad total de renglones"),
    ("{{total_unidades}}", "Suma total de unidades entregadas"),
    ("{{bloque_firmas_html}}", "Bloque de firmas de entrega/conformidad"),
    ("{{notas_pie}}", "Notas, condiciones comerciales o sello de integridad"),
)

_RE_BLOQUES_PELIGROSOS = re.compile(
    r"<\s*(script|iframe|object|embed|applet|meta|link)\b[^>]*>.*?<\s*/\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_RE_ETIQUETAS_PELIGROSAS = re.compile(
    r"<\s*/?\s*(script|iframe|object|embed|applet|meta|link|base)\b[^>]*>",
    re.IGNORECASE,
)
_RE_EVENTOS_INLINE = re.compile(
    r"""\son[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
    re.IGNORECASE,
)
_RE_ESQUEMA_JS = re.compile(r"(?:javascript|vbscript)\s*:", re.IGNORECASE)


def _ahora_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def validar_bytes_membrete(datos: bytes, nombre_archivo: str = "") -> str:
    """Valida extensión, tamaño <= 5 MiB, firma mágica y decodificación segura en memoria."""
    if not datos:
        raise ValueError("El archivo de membrete está vacío.")
    if len(datos) > MAXIMO_BYTES_MEMBRETE:
        raise ValueError("El membrete excede el límite máximo permitido de 5 MiB.")

    ext = Path(nombre_archivo).suffix.lower() if nombre_archivo else ""
    if ext and ext not in (".png", ".jpg", ".jpeg", ".svg"):
        raise ValueError("Formato de membrete no permitido. Usa PNG, JPG o SVG.")

    if datos.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif datos.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif b"<svg" in datos[:1024].lower():
        texto_svg = datos.decode("utf-8", errors="ignore").lower()
        if "<script" in texto_svg or "<!entity" in texto_svg or "javascript:" in texto_svg:
            raise ValueError("El archivo SVG contiene elementos no permitidos por seguridad.")
        mime = "image/svg+xml"
    else:
        raise ValueError("La firma binaria del archivo no corresponde a una imagen PNG, JPG o SVG válida.")

    if mime in ("image/png", "image/jpeg"):
        arreglo = QByteArray(datos)
        buf = QBuffer(arreglo)
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        try:
            lector = QImageReader(buf)
            if not lector.canRead() or lector.size().isEmpty():
                raise ValueError("No se pudo validar la imagen con QImageReader.")
        finally:
            buf.close()

    return mime


def sanear_html_plantilla(codigo_html: str) -> str:
    """Elimina scripts, marcos externos y manejadores de eventos manteniendo HTML/CSS limpio."""
    texto = str(codigo_html or "")
    if not texto.strip():
        raise ValueError("La plantilla HTML está vacía.")
    if len(texto.encode("utf-8")) > MAXIMO_BYTES_HTML:
        raise ValueError("La plantilla HTML excede el tamaño máximo permitido (512 KiB).")
    limpio = _RE_BLOQUES_PELIGROSOS.sub("", texto)
    limpio = _RE_ETIQUETAS_PELIGROSAS.sub("", limpio)
    limpio = _RE_EVENTOS_INLINE.sub("", limpio)
    limpio = _RE_ESQUEMA_JS.sub("", limpio)
    return limpio.strip()


def sustituir_variables_html_seguro(
    plantilla_html: str,
    valores_texto: dict[str, str],
    fragmentos_html_internos: dict[str, str] | None = None,
) -> str:
    """Reemplaza marcadores {{variable}} escapando todos los valores de datos (sin eval)."""
    salida = sanear_html_plantilla(plantilla_html)
    for clave, valor in valores_texto.items():
        marcador = clave if clave.startswith("{{") else f"{{{{{clave}}}}}"
        salida = salida.replace(marcador, html.escape(str(valor or ""), quote=True))
    if fragmentos_html_internos:
        for clave, fragmento in fragmentos_html_internos.items():
            marcador = clave if clave.startswith("{{") else f"{{{{{clave}}}}}"
            salida = salida.replace(marcador, str(fragmento or ""))
    return salida


def generar_plantilla_html_ejemplo(tipo_documento: str) -> str:
    """Genera una plantilla base HTML/CSS lista para personalizar según el tipo de documento."""
    tipo = str(tipo_documento or "factura").strip().lower()
    etiqueta = ETIQUETAS_TIPO_PLANTILLA.get(tipo, "Documento")
    doc_vars = "\n".join(f"  {var} : {desc}" for var, desc in VARIABLES_HTML_DOCUMENTADAS)

    if tipo == "nota_entrega":
        cuerpo_especifico = """
        <p class="meta"><strong>Dirección de entrega:</strong> {{receptor_direccion}}</p>
        <table><thead>{{tabla_cabecera_html}}</thead><tbody>{{tabla_filas_html}}</tbody></table>
        <p class="resumen">Renglones: <strong>{{total_renglones}}</strong> &nbsp;|&nbsp; Unidades entregadas: <strong>{{total_unidades}}</strong></p>
        {{bloque_firmas_html}}
        """
    elif tipo == "recibo":
        cuerpo_especifico = """
        <div class="caja-recibo">
            <p><strong>Recibí de / Entregado a:</strong> {{receptor_nombre}} ({{receptor_documento}})</p>
            <p><strong>Monto exacto:</strong> <span class="monto">{{total}}</span></p>
            <p><strong>Detalle / Concepto:</strong></p>
            <table><thead>{{tabla_cabecera_html}}</thead><tbody>{{tabla_filas_html}}</tbody></table>
        </div>
        {{bloque_firmas_html}}
        """
    elif tipo == "reporte_financiero":
        cuerpo_especifico = """
        {{kpis_reporte_html}}
        <table><thead>{{tabla_cabecera_html}}</thead><tbody>{{tabla_filas_html}}</tbody></table>
        """
    elif tipo == "cotizacion":
        cuerpo_especifico = """
        <p class="meta"><strong>Válida hasta:</strong> {{doc_compromiso}} &nbsp;|&nbsp; <strong>Estado:</strong> {{doc_estado}}</p>
        <table><thead>{{tabla_cabecera_html}}</thead><tbody>{{tabla_filas_html}}</tbody></table>
        <div class="totales">
            <div>Subtotal: {{subtotal}}</div>
            <div>Descuento: {{descuento}}</div>
            <div>Impuesto: {{impuesto}}</div>
            <div class="total-final">TOTAL PRESUPUESTADO: {{total}}</div>
            <div>{{equivalente_secundario}}</div>
        </div>
        {{bloque_firmas_html}}
        """
    else:
        cuerpo_especifico = """
        <p class="meta"><strong>Vencimiento:</strong> {{doc_compromiso}} &nbsp;|&nbsp; <strong>Estado:</strong> {{doc_estado}}</p>
        <table><thead>{{tabla_cabecera_html}}</thead><tbody>{{tabla_filas_html}}</tbody></table>
        <div class="totales">
            <div>Subtotal Base: {{subtotal}}</div>
            <div>Descuento: {{descuento}}</div>
            <div>Impuesto: {{impuesto}}</div>
            <div class="total-final">TOTAL A PAGAR: {{total}}</div>
            <div>{{equivalente_secundario}}</div>
        </div>
        """

    return f"""<!-- Plantilla base FDC-SKEMA ({etiqueta})
Variables disponibles:
{doc_vars}
-->
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8" />
<style>
  body {{ font-family: sans-serif; color: #0f172a; font-size: 9pt; margin: 0; }}
  .cab {{ width: 100%; border-collapse: collapse; border-bottom: 2px solid #0f4c81; margin-bottom: 10px; }}
  .cab td {{ border: none; vertical-align: middle; padding: 4px; }}
  .titulo {{ font-size: 14pt; font-weight: bold; color: #0f4c81; text-align: right; }}
  .meta {{ font-size: 8.5pt; color: #334155; margin: 6px 0; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 8px; }}
  th {{ background: #0f4c81; color: #ffffff; padding: 5px; font-size: 8pt; text-align: left; }}
  td {{ border: 1px solid #cbd5e1; padding: 4px 5px; font-size: 8pt; }}
  .totales {{ margin-top: 10px; text-align: right; font-size: 9pt; }}
  .total-final {{ font-size: 11pt; font-weight: bold; color: #0f4c81; margin-top: 4px; }}
  .caja-recibo {{ border: 1px solid #94a3b8; padding: 8px; margin-top: 8px; }}
  .monto {{ font-size: 11pt; font-weight: bold; color: #0f4c81; }}
  .pie {{ margin-top: 14px; font-size: 8pt; color: #475569; border-top: 1px solid #cbd5e1; padding-top: 6px; }}
</style>
</head>
<body>
  <table class="cab">
    <tr>
      <td style="width: 64px;">{{emisor_logo_img}}</td>
      <td>
        <strong>{{emisor_nombre}}</strong><br/>
        <span>{{emisor_documento}}</span><br/>
        <span>{{emisor_contacto}} {{emisor_direccion}}</span>
      </td>
      <td class="titulo">
        {{doc_titulo}}<br/>
        <span style="font-size: 10pt; color: #0f172a;">#{{doc_numero}}</span><br/>
        <span style="font-size: 8pt; color: #475569;">Fecha: {{doc_fecha}}</span>
      </td>
    </tr>
  </table>
  <p class="meta"><strong>Receptor:</strong> {{receptor_nombre}} &nbsp;|&nbsp; {{receptor_documento}} &nbsp;|&nbsp; {{receptor_contacto}}</p>
  {cuerpo_especifico.strip()}
  <div class="pie">{{notas_pie}}</div>
</body>
</html>
"""


class ServicioPlantillas:
    """Administra plantillas personalizadas almacenadas dentro de la bóveda SQLite cifrada."""

    def __init__(self, gestor_bd: GestorBaseDatos) -> None:
        self.gestor_bd = gestor_bd

    @staticmethod
    def _validar_ambito_tipo(ambito: str, tipo_documento: str) -> tuple[str, str]:
        amb = str(ambito or "").strip().lower()
        if amb not in AMBITOS_PLANTILLA:
            raise ValueError("El ámbito de la plantilla debe ser 'personal' o 'negocio'.")
        tipo = str(tipo_documento or "").strip().lower()
        if tipo not in TIPOS_DOCUMENTO_SOPORTADOS:
            raise ValueError(f"Tipo de documento no soportado para plantillas: {tipo!r}")
        return amb, tipo

    def crear_plantilla_membrete(
        self,
        ambito: str,
        tipo_documento: str,
        nombre: str,
        datos_binarios: bytes,
        nombre_archivo: str = "membrete.png",
        margen_sup_mm: int = 35,
        margen_inf_mm: int = 20,
        margen_izq_mm: int = 15,
        margen_der_mm: int = 15,
        mostrar_cabecera_perfil: bool = True,
    ) -> int:
        amb, tipo = self._validar_ambito_tipo(ambito, tipo_documento)
        titulo = str(nombre or "").strip()
        if not titulo:
            raise ValueError("Indica un nombre para la plantilla personalizada.")
        mime = validar_bytes_membrete(datos_binarios, nombre_archivo)
        m_sup = max(0, min(int(margen_sup_mm), 120))
        m_inf = max(0, min(int(margen_inf_mm), 120))
        m_izq = max(0, min(int(margen_izq_mm), 80))
        m_der = max(0, min(int(margen_der_mm), 80))
        texto_svg = datos_binarios.decode("utf-8", errors="ignore") if mime == "image/svg+xml" else ""
        blob = None if mime == "image/svg+xml" else bytes(datos_binarios)
        with self.gestor_bd.conectar() as conexion:
            cur = conexion.execute(
                """
                INSERT INTO plantillas_personalizadas (
                    ambito, tipo_documento, nombre, modo, contenido_texto, contenido_binario,
                    mime_type, margen_sup_mm, margen_inf_mm, margen_izq_mm, margen_der_mm,
                    mostrar_cabecera_perfil, creado_en
                ) VALUES (?, ?, ?, 'membrete_imagen', ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    amb,
                    tipo,
                    titulo,
                    texto_svg,
                    blob,
                    mime,
                    m_sup,
                    m_inf,
                    m_izq,
                    m_der,
                    1 if mostrar_cabecera_perfil else 0,
                    _ahora_iso(),
                ),
            )
            return int(cur.lastrowid or 0)

    def crear_plantilla_html(
        self,
        ambito: str,
        tipo_documento: str,
        nombre: str,
        codigo_html: str,
        margen_sup_mm: int = 12,
        margen_inf_mm: int = 12,
        margen_izq_mm: int = 12,
        margen_der_mm: int = 12,
    ) -> int:
        amb, tipo = self._validar_ambito_tipo(ambito, tipo_documento)
        titulo = str(nombre or "").strip()
        if not titulo:
            raise ValueError("Indica un nombre para la plantilla HTML.")
        html_saneado = sanear_html_plantilla(codigo_html)
        with self.gestor_bd.conectar() as conexion:
            cur = conexion.execute(
                """
                INSERT INTO plantillas_personalizadas (
                    ambito, tipo_documento, nombre, modo, contenido_texto, contenido_binario,
                    mime_type, margen_sup_mm, margen_inf_mm, margen_izq_mm, margen_der_mm,
                    mostrar_cabecera_perfil, creado_en
                ) VALUES (?, ?, ?, 'html_css', ?, NULL, 'text/html', ?, ?, ?, ?, 1, ?);
                """,
                (
                    amb,
                    tipo,
                    titulo,
                    html_saneado,
                    max(0, min(int(margen_sup_mm), 60)),
                    max(0, min(int(margen_inf_mm), 60)),
                    max(0, min(int(margen_izq_mm), 60)),
                    max(0, min(int(margen_der_mm), 60)),
                    _ahora_iso(),
                ),
            )
            return int(cur.lastrowid or 0)

    def listar_plantillas(
        self,
        ambito: str | None = None,
        tipo_documento: str | None = None,
    ) -> list[dict[str, Any]]:
        amb_filtro = str(ambito or "").strip().lower()
        tipo_filtro = str(tipo_documento or "").strip().lower()
        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(
                """
                SELECT id, ambito, tipo_documento, nombre, modo, mime_type,
                       margen_sup_mm, margen_inf_mm, margen_izq_mm, margen_der_mm,
                       mostrar_cabecera_perfil, creado_en
                FROM plantillas_personalizadas
                WHERE (? = '' OR ambito = ?)
                  AND (? = '' OR tipo_documento = ?)
                ORDER BY id DESC;
                """,
                (amb_filtro, amb_filtro, tipo_filtro, tipo_filtro),
            ).fetchall()
        return [dict(fila) for fila in filas]

    def obtener_plantilla(self, plantilla_id: int) -> dict[str, Any] | None:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM plantillas_personalizadas WHERE id = ?;",
                (int(plantilla_id),),
            ).fetchone()
        return dict(fila) if fila is not None else None

    def eliminar_plantilla(self, plantilla_id: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            conexion.execute(
                "DELETE FROM plantillas_personalizadas WHERE id = ?;",
                (int(plantilla_id),),
            )


__all__ = [
    "AMBITOS_PLANTILLA",
    "ESTILOS_PREDEFINIDOS_BASE",
    "ETIQUETAS_TIPO_PLANTILLA",
    "MAXIMO_BYTES_MEMBRETE",
    "MODOS_PLANTILLA_VALIDOS",
    "ServicioPlantillas",
    "TIPOS_DOCUMENTO_SOPORTADOS",
    "TIPOS_PLANTILLA_POR_AMBITO",
    "VARIABLES_HTML_DOCUMENTADAS",
    "generar_plantilla_html_ejemplo",
    "sanear_html_plantilla",
    "sustituir_variables_html_seguro",
    "validar_bytes_membrete",
]
