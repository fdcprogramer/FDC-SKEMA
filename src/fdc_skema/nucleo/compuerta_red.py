"""Control centralizado de acceso de red saliente, tasas y festivos regionales."""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from PySide6.QtCore import QLocale

from fdc_skema.nucleo.base_datos import SEIS_DECIMALES, convertir_tasa_decimal

ESQUEMAS_PERMITIDOS = ("http", "https")


@dataclass(frozen=True)
class PortalTasasCambio:
    id_portal: str
    nombre: str
    descripcion: str
    url_principal: str
    url_respaldo: str = ""


CATALOGO_PORTALES_TASAS: tuple[PortalTasasCambio, ...] = (
    PortalTasasCambio(
        id_portal="global_cripto",
        nombre="Global Multimoneda + Cripto (200+ divisas y USDT/BTC)",
        descripcion="Lee tasas globales frente a USD incluyendo divisas fiat y criptomonedas.",
        url_principal="https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json",
        url_respaldo="https://latest.currency-api.pages.dev/v1/currencies/usd.json",
    ),
    PortalTasasCambio(
        id_portal="bcv_venezuela",
        nombre="Venezuela Oficial (BCV) + Multimoneda y USDT",
        descripcion="Obtiene el tipo oficial BCV para VES y lo combina con tasas globales.",
        url_principal="https://ve.dolarapi.com/v1/dolares/oficial",
        url_respaldo="https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json",
    ),
    PortalTasasCambio(
        id_portal="paralelo_venezuela",
        nombre="Venezuela Mercado / USDT + Multimoneda",
        descripcion="Obtiene la referencia de mercado para VES y la combina con tasas globales.",
        url_principal="https://ve.dolarapi.com/v1/dolares/paralelo",
        url_respaldo="https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json",
    ),
    PortalTasasCambio(
        id_portal="open_er_api",
        nombre="Open Exchange Rates (165+ divisas mundiales)",
        descripcion="Fuente global oficial de referencia frente a USD sin clave API.",
        url_principal="https://open.er-api.com/v6/latest/USD",
    ),
    PortalTasasCambio(
        id_portal="bce_frankfurter",
        nombre="Banco Central Europeo (Frankfurter)",
        descripcion="Referencia oficial del BCE convertida a base USD.",
        url_principal="https://api.frankfurter.dev/v1/latest?base=USD",
    ),
    PortalTasasCambio(
        id_portal="personalizado",
        nombre="Portal / URL JSON personalizada",
        descripcion="Consulta cualquier endpoint JSON indicado manualmente por el usuario.",
        url_principal="",
    ),
)

_MAPA_PORTALES_TASAS: dict[str, PortalTasasCambio] = {
    portal.id_portal: portal for portal in CATALOGO_PORTALES_TASAS
}


def listar_portales_tasas() -> list[PortalTasasCambio]:
    return list(CATALOGO_PORTALES_TASAS)


def obtener_portal_tasas(id_portal: str) -> PortalTasasCambio:
    clave = str(id_portal or "").strip().lower()
    return _MAPA_PORTALES_TASAS.get(clave, CATALOGO_PORTALES_TASAS[0])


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
        tasas: dict[str, Decimal] = {}

        # Formato lista de ve.dolarapi.com/v1/dolares
        if isinstance(carga, list):
            for elemento in carga:
                if not isinstance(elemento, dict):
                    continue
                fuente = str(elemento.get("fuente", "")).strip().lower()
                if fuente == "oficial":
                    crudo_val = elemento.get("promedio") or elemento.get("venta")
                    if crudo_val is not None and not isinstance(crudo_val, bool):
                        tasa_ves = convertir_tasa_decimal(str(crudo_val))
                        if tasa_ves > Decimal("0.000000"):
                            tasas["USD"] = Decimal("1.000000")
                            tasas["VES"] = tasa_ves
                    break
            return tasas

        if not isinstance(carga, dict):
            return {}

        # Formato individual ve.dolarapi.com/v1/dolares/{oficial|paralelo}
        if "promedio" in carga and not isinstance(carga.get("promedio"), (bool, dict, list)):
            crudo_prom = carga.get("promedio")
            if crudo_prom is not None:
                tasa_ves = convertir_tasa_decimal(str(crudo_prom))
                if tasa_ves > Decimal("0.000000"):
                    return {"USD": Decimal("1.000000"), "VES": tasa_ves}

        origen: Any = carga
        for clave in ("rates", "conversion_rates", "tasas", "usd", "eur"):
            candidato = carga.get(clave)
            if isinstance(candidato, dict):
                origen = candidato
                break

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

    def obtener_tasas_portal(
        self,
        id_portal: str,
        url_personalizada: str = "",
        codigo_moneda_base: str = "USD",
        timeout: float = 10.0,
        urls_prueba: dict[str, str] | None = None,
    ) -> dict[str, Decimal]:
        portal = obtener_portal_tasas(id_portal)
        mapa_prueba = urls_prueba or {}
        tasas_base_usd: dict[str, Decimal] = {}

        if portal.id_portal == "personalizado":
            url_objetivo = (
                mapa_prueba.get("personalizado") or url_personalizada.strip()
            )
            if not url_objetivo:
                raise ValueError("Indica la URL JSON del portal personalizado.")
            tasas_base_usd = self.obtener_tasas_remotas(url_objetivo, timeout=timeout)
        elif portal.id_portal in ("bcv_venezuela", "paralelo_venezuela"):
            url_global = (
                mapa_prueba.get("global_cripto")
                or portal.url_respaldo
            )
            if url_global:
                try:
                    tasas_base_usd.update(
                        self.obtener_tasas_remotas(url_global, timeout=timeout)
                    )
                except ErrorRedBloqueada:
                    raise
                except (ValueError, OSError):
                    pass
            url_ve = mapa_prueba.get(portal.id_portal) or portal.url_principal
            tasas_ve = self.obtener_tasas_remotas(url_ve, timeout=timeout)
            tasas_base_usd.update(tasas_ve)
        elif portal.id_portal == "global_cripto":
            url_primaria = mapa_prueba.get("global_cripto") or portal.url_principal
            try:
                tasas_base_usd = self.obtener_tasas_remotas(url_primaria, timeout=timeout)
            except ErrorRedBloqueada:
                raise
            except (ValueError, OSError):
                if portal.url_respaldo and "global_cripto" not in mapa_prueba:
                    tasas_base_usd = self.obtener_tasas_remotas(
                        portal.url_respaldo, timeout=timeout
                    )
                else:
                    raise
        else:
            url_objetivo = mapa_prueba.get(portal.id_portal) or portal.url_principal
            tasas_base_usd = self.obtener_tasas_remotas(url_objetivo, timeout=timeout)

        if not tasas_base_usd:
            return {}

        tasas_base_usd.setdefault("USD", Decimal("1.000000"))
        tasas_base_usd.setdefault("USDT", Decimal("1.000000"))

        base = str(codigo_moneda_base or "USD").strip().upper()
        if base == "USD":
            return tasas_base_usd

        tasa_base = tasas_base_usd.get(base)
        if tasa_base is None or tasa_base <= Decimal("0.000000"):
            return tasas_base_usd

        rebaseadas: dict[str, Decimal] = {}
        for codigo, tasa_usd in tasas_base_usd.items():
            if tasa_usd <= Decimal("0.000000"):
                continue
            rebaseadas[codigo] = (tasa_usd / tasa_base).quantize(
                SEIS_DECIMALES, rounding=ROUND_HALF_UP
            )
        rebaseadas[base] = Decimal("1.000000")
        return rebaseadas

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
    "CATALOGO_PORTALES_TASAS",
    "CompuertaRed",
    "ErrorRedBloqueada",
    "PortalTasasCambio",
    "detectar_territorio_sistema",
    "listar_portales_tasas",
    "obtener_compuerta_red",
    "obtener_portal_tasas",
]
