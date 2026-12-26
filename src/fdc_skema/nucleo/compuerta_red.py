"""Control centralizado de acceso de red saliente, tasas y festivos regionales."""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from decimal import Decimal
from typing import Any

from PySide6.QtCore import QLocale

from fdc_skema.nucleo.base_datos import convertir_tasa_decimal

ESQUEMAS_PERMITIDOS = ("http", "https")


class ErrorRedBloqueada(PermissionError):
    """Señala intento de salida a red sin permiso o con bóveda bloqueada."""


def _validar_esquema_url(url: str) -> None:
    partes = urllib.parse.urlparse(url.strip())
    if partes.scheme.lower() not in ESQUEMAS_PERMITIDOS or not partes.netloc:
        raise ValueError(f"URL no permitida o sin esquema HTTP/HTTPS válido: {url}")


def detectar_territorio_sistema() -> str:
    try:
        codigo = QLocale.territoryToCode(QLocale.system().territory()).strip().upper()
        if len(codigo) == 2 and codigo.isalpha():
            return codigo
    except (AttributeError, TypeError):
        pass

    idioma = os.environ.get("LANG", "").split(".", 1)[0]
    if "_" in idioma:
        pais = idioma.split("_", 1)[1].strip().upper()
        if len(pais) == 2 and pais.isalpha():
            return pais
    return ""


class CompuertaRed:
    """Envuelve `urllib.request` y bloquea salidas cuando no hay permiso."""

    def __init__(self) -> None:
        self.permiso_internet = False
        self.boveda_desbloqueada = False

    @property
    def habilitada(self) -> bool:
        return self.permiso_internet and self.boveda_desbloqueada

    def configurar(self, permiso_internet: bool, boveda_desbloqueada: bool) -> None:
        self.permiso_internet = bool(permiso_internet)
        self.boveda_desbloqueada = bool(boveda_desbloqueada)

    def _verificar_acceso(self, url: str) -> None:
        if not self.habilitada:
            raise ErrorRedBloqueada("La compuerta de red está cerrada")
        _validar_esquema_url(url)

    def abrir(self, url: str, timeout: float = 10.0) -> bytes:
        self._verificar_acceso(url)
        with urllib.request.urlopen(url, timeout=timeout) as respuesta:
            return respuesta.read()

    def solicitud(self, solicitud: urllib.request.Request, timeout: float = 10.0) -> bytes:
        self._verificar_acceso(solicitud.full_url)
        with urllib.request.urlopen(solicitud, timeout=timeout) as respuesta:
            return respuesta.read()

    def obtener_json(
        self,
        url: str,
        timeout: float = 10.0,
        encabezados: dict[str, str] | None = None,
    ) -> Any:
        self._verificar_acceso(url)
        cabeceras = {"Accept": "application/json", "User-Agent": "FDC-SKEMA"}
        if encabezados:
            cabeceras.update(encabezados)
        peticion = urllib.request.Request(url, headers=cabeceras, method="GET")
        crudo = self.solicitud(peticion, timeout=timeout)
        return json.loads(crudo.decode("utf-8"))

    def obtener_tasas_remotas(self, url: str, timeout: float = 10.0) -> dict[str, Decimal]:
        carga = self.obtener_json(url, timeout=timeout)
        if not isinstance(carga, dict):
            return {}

        origen: Any = carga
        for clave in ("rates", "conversion_rates", "tasas"):
            candidato = carga.get(clave)
            if isinstance(candidato, dict):
                origen = candidato
                break

        tasas: dict[str, Decimal] = {}
        for codigo_bruto, valor_bruto in origen.items():
            if not isinstance(codigo_bruto, str):
                continue
            codigo = codigo_bruto.strip().upper()
            if not codigo or len(codigo) > 12:
                continue
            if isinstance(valor_bruto, bool):
                continue
            if not isinstance(valor_bruto, (int, float, str, Decimal)):
                continue
            tasa = convertir_tasa_decimal(str(valor_bruto))
            if tasa > Decimal("0.000000"):
                tasas[codigo] = tasa
        return tasas

    def obtener_festivos_regionales(
        self,
        anio: int,
        codigo_pais: str,
        url_base: str = "https://date.nager.at/api/v3/PublicHolidays",
        timeout: float = 10.0,
    ) -> list[dict[str, str]]:
        pais = codigo_pais.strip().upper()
        if len(pais) != 2 or not pais.isalpha():
            raise ValueError(f"Código de país inválido: {codigo_pais}")
        base = url_base.rstrip("/")
        url = f"{base}/{int(anio)}/{pais}"
        carga = self.obtener_json(url, timeout=timeout)
        if not isinstance(carga, list):
            return []

        festivos: list[dict[str, str]] = []
        for elemento in carga:
            if not isinstance(elemento, dict):
                continue
            fecha = str(elemento.get("date", "")).strip()
            titulo = str(elemento.get("localName") or elemento.get("name") or "").strip()
            if not fecha or not titulo:
                continue
            nombre_internacional = str(elemento.get("name", "")).strip()
            festivos.append(
                {
                    "fecha": fecha,
                    "titulo": titulo,
                    "nombre_oficial": nombre_internacional,
                    "pais": pais,
                    "codigo_externo": f"festivo-{pais}-{fecha}-{titulo.lower().replace(' ', '-')[:40]}",
                }
            )
        return festivos


compuerta_global = CompuertaRed()


def obtener_compuerta_red() -> CompuertaRed:
    return compuerta_global


__all__ = [
    "CompuertaRed",
    "ErrorRedBloqueada",
    "detectar_territorio_sistema",
    "obtener_compuerta_red",
]
