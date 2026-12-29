"""Mensajería web no invasiva (WhatsApp Web, Telegram Web y correo RFC 6068)."""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtGui import QClipboard, QDesktopServices, QGuiApplication, QImage

PREFIJOS_TELEFONICOS_ISO2: dict[str, str] = {
    "VE": "58",
    "CO": "57",
    "MX": "52",
    "AR": "54",
    "CL": "56",
    "PE": "51",
    "EC": "593",
    "PA": "507",
    "CR": "506",
    "DO": "1",
    "UY": "598",
    "PY": "595",
    "BO": "591",
    "GT": "502",
    "SV": "503",
    "HN": "504",
    "NI": "505",
    "BR": "55",
    "US": "1",
    "CA": "1",
    "ES": "34",
    "PT": "351",
    "IT": "39",
    "FR": "33",
    "DE": "49",
    "GB": "44",
}

_PATRON_USUARIO_TELEGRAM = re.compile(r"^[A-Za-z0-9_]{5,32}$")
_CONTROLES_CABECERA = re.compile(r"[\r\n\x00\t\x0b\x0c\x85\u2028\u2029]+")
_LIMITE_CARACTERES_TELEGRAM = 4096


def normalizar_telefono_e164(telefono: str, territorio_iso2: str = "VE") -> str:
    """Devuelve solo dígitos E.164 (sin '+') o cadena vacía si no es válido."""
    crudo = str(telefono or "").strip()
    if not crudo:
        return ""
    compacto = re.sub(r"[\s\-\.\(\)/]+", "", crudo)
    tiene_mas = compacto.startswith("+")
    if tiene_mas:
        digitos = re.sub(r"\D+", "", compacto[1:])
    elif compacto.startswith("00"):
        digitos = re.sub(r"\D+", "", compacto[2:])
    else:
        digitos = re.sub(r"\D+", "", compacto)
        if digitos.startswith("0") and not digitos.startswith("00") and len(digitos) >= 8:
            prefijo = PREFIJOS_TELEFONICOS_ISO2.get(
                str(territorio_iso2 or "VE").strip().upper(),
                "",
            )
            if prefijo:
                digitos = prefijo + digitos[1:]
    if 7 <= len(digitos) <= 15 and digitos.isdigit():
        return digitos
    return ""


def normalizar_usuario_telegram(valor: str) -> str:
    """Limpia prefijos t.me/ y '@' y valida el nombre de usuario de Telegram."""
    limpio = str(valor or "").strip()
    if not limpio:
        return ""
    for prefijo in ("https://t.me/", "http://t.me/", "https://telegram.me/", "t.me/"):
        if limpio.lower().startswith(prefijo):
            limpio = limpio[len(prefijo) :]
            break
    limpio = limpio.split("?", 1)[0].split("/", 1)[0].strip()
    if limpio.startswith("@"):
        limpio = limpio[1:].strip()
    return limpio if _PATRON_USUARIO_TELEGRAM.match(limpio) else ""


def construir_uri_whatsapp(
    telefono: str,
    mensaje: str,
    territorio_iso2: str = "VE",
) -> str:
    """Construye enlace oficial https://wa.me con codificación estricta percent-encoding."""
    digitos = normalizar_telefono_e164(telefono, territorio_iso2=territorio_iso2)
    texto_q = urllib.parse.quote(str(mensaje or ""), safe="")
    if digitos:
        return f"https://wa.me/{digitos}?text={texto_q}"
    return f"https://wa.me/?text={texto_q}"


def construir_uri_telegram(
    usuario_telegram: str,
    telefono: str,
    mensaje: str,
    territorio_iso2: str = "VE",
) -> str | None:
    """Construye enlace oficial https://t.me según core.telegram.org/api/links."""
    borrador = str(mensaje or "")
    if borrador.startswith("@"):
        borrador = " " + borrador
    borrador = borrador[:_LIMITE_CARACTERES_TELEGRAM]
    texto_q = urllib.parse.quote(borrador, safe="")

    usuario = normalizar_usuario_telegram(usuario_telegram)
    if usuario:
        return f"https://t.me/{usuario}?text={texto_q}"

    digitos = normalizar_telefono_e164(telefono, territorio_iso2=territorio_iso2)
    if digitos:
        return f"https://t.me/+{digitos}?text={texto_q}"

    return None


def _purgar_controles_cabecera(texto: str) -> str:
    return _CONTROLES_CABECERA.sub("", str(texto or "")).strip()


def construir_uri_mailto(correo: str, asunto: str, cuerpo: str) -> str:
    """Construye URI mailto: conforme a RFC 6068 sin inyección de cabeceras."""
    correo_limpio = _purgar_controles_cabecera(correo).replace(" ", "")
    correo_q = urllib.parse.quote(correo_limpio, safe="@.+_-")
    asunto_limpio = _purgar_controles_cabecera(asunto)
    asunto_q = urllib.parse.quote(asunto_limpio, safe="")

    cuerpo_limpio = str(cuerpo or "").replace("\x00", "")
    cuerpo_lf = cuerpo_limpio.replace("\r\n", "\n").replace("\r", "\n")
    cuerpo_crlf = cuerpo_lf.replace("\n", "\r\n")
    cuerpo_q = urllib.parse.quote(cuerpo_crlf, safe="")
    return f"mailto:{correo_q}?subject={asunto_q}&body={cuerpo_q}"


def construir_mensaje_resumen_documento(
    documento: dict[str, Any],
    total_formateado: str,
    emisor_nombre: str = "",
) -> str:
    """Genera un resumen limpio y directo del documento para mensajería."""
    etiquetas = {
        "cotizacion": "Cotización",
        "factura": "Factura",
        "nota_entrega": "Nota de Entrega",
        "recibo": "Recibo",
    }
    tipo_txt = etiquetas.get(str(documento.get("tipo", "")), "Documento")
    correlativo = str(documento.get("numero_correlativo", ""))
    receptor = str(documento.get("receptor_nombre", ""))
    moneda = str(documento.get("moneda_codigo", "USD"))
    fecha_emision = str(documento.get("fecha_emision", ""))
    fecha_comp = str(documento.get("fecha_compromiso", ""))
    lineas = [
        f"Hola {receptor},",
        f"Comparto {tipo_txt} #{correlativo} por {total_formateado} {moneda}.",
        f"Emisión: {fecha_emision} | Compromiso: {fecha_comp}.",
    ]
    if emisor_nombre.strip():
        lineas.append(f"Emitido por: {emisor_nombre.strip()}")
    lineas.append("Puedes pegar la imagen del documento (Ctrl+V) o adjuntar el PDF generado.")
    return "\n".join(lineas)


def copiar_imagen_portapapeles_wayland(imagen: QImage) -> bool:
    """Fija únicamente QImage en QClipboard sincrónicamente antes de ceder el foco."""
    if imagen.isNull():
        return False
    portapapeles = QGuiApplication.clipboard()
    if portapapeles is None:
        return False
    mime = QMimeData()
    mime.setImageData(imagen)
    portapapeles.setMimeData(mime, QClipboard.Mode.Clipboard)
    return True


def abrir_uri_mensajeria_segura(
    uri: str,
    abridor_url_fn: Callable[[QUrl], bool] | None = None,
) -> bool:
    """Valida estrictamente el esquema ('https' o 'mailto') y abre la URI en el sistema."""
    qurl = QUrl(str(uri or ""), QUrl.ParsingMode.StrictMode)
    if not qurl.isValid() or qurl.scheme().lower() not in ("https", "mailto"):
        raise ValueError("URI de mensajería inválida o esquema no permitido.")
    abridor = abridor_url_fn or QDesktopServices.openUrl
    return bool(abridor(qurl))


def compartir_documento_mensajeria(
    uri: str,
    imagen_documento: QImage | None = None,
    ruta_pdf: Path | None = None,
    abridor_url_fn: Callable[[QUrl], bool] | None = None,
) -> dict[str, Any]:
    """Ejecuta la secuencia Wayland estricta: portapapeles primero, openUrl después."""
    imagen_copiada = False
    if imagen_documento is not None and not imagen_documento.isNull():
        imagen_copiada = copiar_imagen_portapapeles_wayland(imagen_documento)
    abierto = abrir_uri_mensajeria_segura(uri, abridor_url_fn=abridor_url_fn)
    return {
        "uri": uri,
        "imagen_copiada": imagen_copiada,
        "abierto": abierto,
        "ruta_pdf": str(ruta_pdf) if ruta_pdf is not None else "",
    }


__all__ = [
    "PREFIJOS_TELEFONICOS_ISO2",
    "abrir_uri_mensajeria_segura",
    "compartir_documento_mensajeria",
    "construir_mensaje_resumen_documento",
    "construir_uri_mailto",
    "construir_uri_telegram",
    "construir_uri_whatsapp",
    "copiar_imagen_portapapeles_wayland",
    "normalizar_telefono_e164",
    "normalizar_usuario_telegram",
]
