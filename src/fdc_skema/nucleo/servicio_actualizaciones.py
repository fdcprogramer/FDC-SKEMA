"""Verificación asíncrona de actualizaciones oficiales a través de CompuertaRed."""

from __future__ import annotations

import os
import sys
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Signal

from fdc_skema.nucleo.compuerta_red import CompuertaRed, ErrorRedBloqueada

URL_API_ULTIMO_LANZAMIENTO = (
    "https://api.github.com/repos/fdcprogramer/FDC-SKEMA/releases/latest"
)
URL_PAGINA_LANZAMIENTOS = "https://github.com/fdcprogramer/FDC-SKEMA/releases/latest"

ANFITRIONES_DESCARGA_CONFIABLES = (
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
)


@dataclass(frozen=True)
class InfoActualizacionDisponible:
    """Metadatos validados de una nueva versión oficial de FDC-SKEMA."""

    version_actual: str
    version_nueva: str
    etiqueta: str
    titulo: str
    notas: str
    fecha_publicacion: str
    url_pagina: str
    url_deb: str = ""
    url_appimage: str = ""
    url_tarball: str = ""
    url_sha256: str = ""

    def url_descarga_recomendada(self, formato_instalacion: str) -> str:
        """Devuelve la URL de descarga directa más adecuada para el formato instalado."""
        formato = str(formato_instalacion or "").strip().lower()
        if formato == "deb" and self.url_deb:
            return self.url_deb
        if formato == "appimage" and self.url_appimage:
            return self.url_appimage
        if self.url_deb:
            return self.url_deb
        if self.url_appimage:
            return self.url_appimage
        return self.url_pagina


def parsear_version_semantica(texto: str) -> tuple[int, int, int]:
    """Convierte una etiqueta semántica (p. ej. 'v0.2.1') en tupla entera (mayor, menor, parche)."""
    limpio = str(texto or "").strip()
    if limpio.lower().startswith("v"):
        limpio = limpio[1:].strip()
    for separador in ("-", "+"):
        if separador in limpio:
            limpio = limpio.split(separador, 1)[0].strip()
    if not limpio:
        raise ValueError("Etiqueta de versión vacía.")
    partes = limpio.split(".")
    if len(partes) > 3:
        partes = partes[:3]
    numeros: list[int] = []
    for parte in partes:
        segmento = parte.strip()
        if not segmento.isdigit():
            raise ValueError(f"Segmento de versión no numérico: {texto!r}")
        numeros.append(int(segmento))
    while len(numeros) < 3:
        numeros.append(0)
    return (numeros[0], numeros[1], numeros[2])


def normalizar_etiqueta_version(texto: str) -> str:
    """Normaliza una versión semántica a formato canónico 'X.Y.Z' o cadena vacía si no es válida."""
    if not str(texto or "").strip():
        return ""
    try:
        mayor, menor, parche = parsear_version_semantica(texto)
    except ValueError:
        return ""
    return f"{mayor}.{menor}.{parche}"


def es_version_mas_reciente(version_remota: str, version_local: str) -> bool:
    """Indica si la versión remota es estrictamente superior a la versión local."""
    try:
        tupla_remota = parsear_version_semantica(version_remota)
        tupla_local = parsear_version_semantica(version_local)
    except ValueError:
        return False
    return tupla_remota > tupla_local


def es_url_lanzamiento_confiable(url: str) -> bool:
    """Valida que una URL de lanzamiento/paquete pertenezca a GitHub oficial o bucle local de pruebas."""
    texto = str(url or "").strip()
    if not texto or any(c in texto for c in ("\r", "\n", "\x00")):
        return False
    try:
        analizada = urllib.parse.urlsplit(texto)
    except ValueError:
        return False
    esquema = analizada.scheme.lower()
    anfitrion = (analizada.hostname or "").lower()
    if not anfitrion:
        return False
    if esquema == "http" and anfitrion in ("127.0.0.1", "localhost"):
        return True
    if esquema != "https":
        return False
    if anfitrion in ANFITRIONES_DESCARGA_CONFIABLES:
        return True
    return anfitrion.endswith(".githubusercontent.com")


def detectar_formato_instalacion_actual() -> str:
    """Detecta si la instancia actual corre como AppImage, paquete .deb en /opt o portable."""
    if str(os.environ.get("APPIMAGE", "")).strip():
        return "appimage"
    try:
        ruta_ej = Path(sys.executable).resolve().as_posix()
    except OSError:
        ruta_ej = str(sys.executable)
    if ruta_ej.startswith("/opt/fdc-skema/"):
        return "deb"
    return "portable"


def _extraer_activos_confiables(activos: Any) -> dict[str, str]:
    """Recorre los archivos adjuntos de un lanzamiento y retiene solo URLs oficiales confiables."""
    encontrados = {"deb": "", "appimage": "", "tarball": "", "sha256": ""}
    if not isinstance(activos, list):
        return encontrados
    for elemento in activos:
        if not isinstance(elemento, dict):
            continue
        nombre = str(elemento.get("name") or "").strip().lower()
        url_descarga = str(elemento.get("browser_download_url") or "").strip()
        if not nombre or not es_url_lanzamiento_confiable(url_descarga):
            continue
        if nombre.endswith(".deb") and not encontrados["deb"]:
            encontrados["deb"] = url_descarga
        elif nombre.endswith(".appimage") and not encontrados["appimage"]:
            encontrados["appimage"] = url_descarga
        elif nombre.endswith(".tar.gz") and not encontrados["tarball"]:
            encontrados["tarball"] = url_descarga
        elif "sha256" in nombre and nombre.endswith(".txt") and not encontrados["sha256"]:
            encontrados["sha256"] = url_descarga
    return encontrados


def extraer_info_actualizacion_json(
    carga: Any,
    version_actual: str,
) -> InfoActualizacionDisponible | None:
    """Interpreta la respuesta JSON de GitHub Releases y devuelve InfoActualizacionDisponible si es más nueva."""
    if not isinstance(carga, dict):
        return None
    if bool(carga.get("draft")) or bool(carga.get("prerelease")):
        return None
    etiqueta_cruda = str(carga.get("tag_name") or carga.get("name") or "").strip()
    if not etiqueta_cruda or not es_version_mas_reciente(etiqueta_cruda, version_actual):
        return None
    version_nueva = normalizar_etiqueta_version(etiqueta_cruda)
    version_local_norm = normalizar_etiqueta_version(version_actual) or str(version_actual).strip()
    url_pagina_cruda = str(carga.get("html_url") or "").strip()
    url_pagina = (
        url_pagina_cruda
        if es_url_lanzamiento_confiable(url_pagina_cruda)
        else URL_PAGINA_LANZAMIENTOS
    )
    activos = _extraer_activos_confiables(carga.get("assets"))
    titulo = str(carga.get("name") or f"FDC-SKEMA v{version_nueva}").strip()
    notas = str(carga.get("body") or "").strip()
    fecha_pub = str(carga.get("published_at") or "").strip()[:10]
    return InfoActualizacionDisponible(
        version_actual=version_local_norm,
        version_nueva=version_nueva,
        etiqueta=etiqueta_cruda,
        titulo=titulo,
        notas=notas,
        fecha_publicacion=fecha_pub,
        url_pagina=url_pagina,
        url_deb=activos["deb"],
        url_appimage=activos["appimage"],
        url_tarball=activos["tarball"],
        url_sha256=activos["sha256"],
    )


def consultar_actualizacion_remota(
    compuerta: CompuertaRed,
    version_actual: str,
    url_api: str = "",
) -> InfoActualizacionDisponible | None:
    """Consulta la última versión publicada pasando estrictamente por CompuertaRed."""
    destino = str(url_api or "").strip() or URL_API_ULTIMO_LANZAMIENTO
    if not es_url_lanzamiento_confiable(destino):
        raise ValueError("La URL de comprobación de actualizaciones no pertenece a un origen confiable.")
    carga = compuerta.obtener_json(
        destino,
        timeout=10,
        encabezados={"Accept": "application/vnd.github+json"},
    )
    return extraer_info_actualizacion_json(carga, version_actual)


class SenalesComprobacionActualizacion(QObject):
    """Señales Qt emitidas al completar la comprobación asíncrona de versiones."""

    finalizado = Signal(object, str)


class TareaComprobacionActualizacion(QRunnable):
    """Ejecuta la consulta de versión en QThreadPool sin bloquear el hilo de interfaz."""

    def __init__(
        self,
        compuerta: CompuertaRed,
        version_actual: str,
        url_api: str = "",
    ) -> None:
        super().__init__()
        self._compuerta = compuerta
        self._version_actual = version_actual
        self._url_api = url_api
        self.senales = SenalesComprobacionActualizacion()

    def run(self) -> None:
        try:
            info = consultar_actualizacion_remota(
                self._compuerta,
                self._version_actual,
                url_api=self._url_api,
            )
            self.senales.finalizado.emit(info, "")
        except (ErrorRedBloqueada, ValueError, OSError) as error:
            self.senales.finalizado.emit(None, str(error))


__all__ = [
    "ANFITRIONES_DESCARGA_CONFIABLES",
    "InfoActualizacionDisponible",
    "SenalesComprobacionActualizacion",
    "TareaComprobacionActualizacion",
    "URL_API_ULTIMO_LANZAMIENTO",
    "URL_PAGINA_LANZAMIENTOS",
    "consultar_actualizacion_remota",
    "detectar_formato_instalacion_actual",
    "es_url_lanzamiento_confiable",
    "es_version_mas_reciente",
    "extraer_info_actualizacion_json",
    "normalizar_etiqueta_version",
    "parsear_version_semantica",
]
