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

CODIGOS_CRIPTOMONEDAS = (
    "USDT",
    "USDC",
    "BTC",
    "ETH",
    "BNB",
    "SOL",
    "XRP",
    "ADA",
    "DOGE",
    "TRX",
    "LTC",
    "TON",
)

MAPA_IDS_COINGECKO: dict[str, str] = {
    "tether": "USDT",
    "usd-coin": "USDC",
    "bitcoin": "BTC",
    "ethereum": "ETH",
    "binancecoin": "BNB",
    "solana": "SOL",
    "ripple": "XRP",
    "cardano": "ADA",
    "dogecoin": "DOGE",
    "tron": "TRX",
    "litecoin": "LTC",
}

CATALOGO_PORTALES_CRIPTO: tuple[PortalTasasCambio, ...] = (
    PortalTasasCambio(
        id_portal="cripto_global",
        nombre="Global Cripto (USDT, USDC, BTC, ETH frente a USD)",
        descripcion="Lee tasas globales de criptomonedas frente a USD.",
        url_principal="https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json",
        url_respaldo="https://latest.currency-api.pages.dev/v1/currencies/usd.json",
    ),
    PortalTasasCambio(
        id_portal="usdt_venezuela",
        nombre="USDT / Mercado Cripto Venezuela (Paralelo + BTC/ETH)",
        descripcion="Calcula USDT según el mercado paralelo VES sin alterar la tasa Fiat oficial.",
        url_principal="https://ve.dolarapi.com/v1/dolares/paralelo",
        url_respaldo="https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json",
    ),
    PortalTasasCambio(
        id_portal="coingecko_cripto",
        nombre="CoinGecko Cripto (USDT, USDC, BTC, ETH en USD)",
        descripcion="Consulta precios en USD desde la API pública de CoinGecko.",
        url_principal="https://api.coingecko.com/api/v3/simple/price?ids=tether,usd-coin,bitcoin,ethereum&vs_currencies=usd",
    ),
    PortalTasasCambio(
        id_portal="personalizado",
        nombre="URL JSON personalizada de Criptomonedas",
        descripcion="Consulta cualquier endpoint JSON de criptomonedas indicado por el usuario.",
        url_principal="",
    ),
    PortalTasasCambio(
        id_portal="ninguno",
        nombre="Sin fuente cripto adicional (usar solo fuente Fiat)",
        descripcion="No consulta un portal separado para criptomonedas.",
        url_principal="",
    ),
)

_MAPA_PORTALES_TASAS: dict[str, PortalTasasCambio] = {
    portal.id_portal: portal for portal in CATALOGO_PORTALES_TASAS
}
_MAPA_PORTALES_CRIPTO: dict[str, PortalTasasCambio] = {
    portal.id_portal: portal for portal in CATALOGO_PORTALES_CRIPTO
}


def listar_portales_tasas() -> list[PortalTasasCambio]:
    return list(CATALOGO_PORTALES_TASAS)


def obtener_portal_tasas(id_portal: str) -> PortalTasasCambio:
    clave = str(id_portal or "").strip().lower()
    return _MAPA_PORTALES_TASAS.get(clave, CATALOGO_PORTALES_TASAS[0])


def listar_portales_cripto() -> list[PortalTasasCambio]:
    return list(CATALOGO_PORTALES_CRIPTO)


def obtener_portal_cripto(id_portal: str) -> PortalTasasCambio:
    clave = str(id_portal or "").strip().lower()
    return _MAPA_PORTALES_CRIPTO.get(clave, CATALOGO_PORTALES_CRIPTO[0])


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

        # Formato lista de ve.dolarapi.com/v1/dolares o tickers Binance
        if isinstance(carga, list):
            quiere_paralelo = "paralelo" in url.strip().lower()
            fuente_objetivo = "paralelo" if quiere_paralelo else "oficial"
            primero_valido: Decimal | None = None
            for elemento in carga:
                if not isinstance(elemento, dict):
                    continue
                simbolo = str(elemento.get("symbol", "")).strip().upper()
                if simbolo and "price" in elemento and not isinstance(elemento.get("price"), bool):
                    for sufijo in ("USDT", "USD"):
                        if simbolo.endswith(sufijo):
                            base_c = simbolo[: -len(sufijo)]
                            if base_c in CODIGOS_CRIPTOMONEDAS:
                                precio = convertir_tasa_decimal(str(elemento["price"]))
                                if precio > Decimal("0.000000"):
                                    tasas[base_c] = (Decimal("1") / precio).quantize(
                                        SEIS_DECIMALES, rounding=ROUND_HALF_UP
                                    )
                            break
                    continue
                fuente = str(elemento.get("fuente", "")).strip().lower()
                crudo_val = elemento.get("promedio") or elemento.get("venta")
                if crudo_val is None or isinstance(crudo_val, bool):
                    continue
                tasa_ves = convertir_tasa_decimal(str(crudo_val))
                if tasa_ves <= Decimal("0.000000"):
                    continue
                if primero_valido is None:
                    primero_valido = tasa_ves
                if fuente == fuente_objetivo:
                    tasas["USD"] = Decimal("1.000000")
                    tasas["VES"] = tasa_ves
                    return tasas
            if not tasas and primero_valido is not None:
                tasas["USD"] = Decimal("1.000000")
                tasas["VES"] = primero_valido
            return tasas

        if not isinstance(carga, dict):
            return {}

        # Formato ticker individual estilo Binance ({"symbol": "BTCUSDT", "price": "95000.00"})
        if "symbol" in carga and "price" in carga and not isinstance(carga.get("price"), bool):
            simbolo = str(carga.get("symbol", "")).strip().upper()
            for sufijo in ("USDT", "USD"):
                if simbolo.endswith(sufijo):
                    base_c = simbolo[: -len(sufijo)]
                    if base_c in CODIGOS_CRIPTOMONEDAS:
                        precio = convertir_tasa_decimal(str(carga["price"]))
                        if precio > Decimal("0.000000"):
                            return {
                                "USD": Decimal("1.000000"),
                                base_c: (Decimal("1") / precio).quantize(
                                    SEIS_DECIMALES, rounding=ROUND_HALF_UP
                                ),
                            }
                    break

        # Formato CoinGecko simple/price ({"bitcoin": {"usd": 95000}, "tether": {"usd": 1.0}})
        tasas_cg: dict[str, Decimal] = {}
        for clave_cg, valor_cg in carga.items():
            if not isinstance(clave_cg, str) or not isinstance(valor_cg, dict):
                continue
            clave_norm = clave_cg.strip().lower()
            codigo_c = MAPA_IDS_COINGECKO.get(clave_norm)
            if codigo_c is None and clave_norm.upper() in CODIGOS_CRIPTOMONEDAS:
                codigo_c = clave_norm.upper()
            if codigo_c is None:
                continue
            precio_raw = valor_cg.get("usd")
            if precio_raw is None or isinstance(precio_raw, bool):
                continue
            precio_usd = convertir_tasa_decimal(str(precio_raw))
            if precio_usd > Decimal("0.000000"):
                tasas_cg[codigo_c] = (Decimal("1") / precio_usd).quantize(
                    SEIS_DECIMALES, rounding=ROUND_HALF_UP
                )
        if tasas_cg:
            tasas_cg.setdefault("USD", Decimal("1.000000"))
            return tasas_cg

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
        id_portal_cripto: str = "",
        url_cripto_personalizada: str = "",
    ) -> dict[str, Decimal]:
        portal = obtener_portal_tasas(id_portal)
        mapa_prueba = urls_prueba or {}
        tasas_base_usd: dict[str, Decimal] = {}
        url_fiat_manual = url_personalizada.strip()
        url_cripto_manual = url_cripto_personalizada.strip()

        # 1. Fuente Fiat (prioriza URL personalizada si el usuario escribió una)
        if portal.id_portal == "personalizado" or url_fiat_manual:
            url_objetivo = mapa_prueba.get("personalizado") or url_fiat_manual
            if not url_objetivo:
                raise ValueError("Indica la URL JSON para tasas de monedas Fiat.")
            tasas_fiat = self.obtener_tasas_remotas(url_objetivo, timeout=timeout)
            tasas_base_usd.update(tasas_fiat)
            if set(tasas_fiat.keys()).issubset({"USD", "VES"}) and not mapa_prueba:
                try:
                    global_resp = self.obtener_tasas_remotas(
                        CATALOGO_PORTALES_TASAS[0].url_principal, timeout=timeout
                    )
                    for cod_g, val_g in global_resp.items():
                        tasas_base_usd.setdefault(cod_g, val_g)
                except ErrorRedBloqueada:
                    raise
                except (ValueError, OSError):
                    pass
        elif portal.id_portal in ("bcv_venezuela", "paralelo_venezuela"):
            url_global = mapa_prueba.get("global_cripto") or portal.url_respaldo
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

        # 2. Fuente Cripto independiente (sin pisar tasas Fiat)
        portal_c_id = str(id_portal_cripto or "").strip().lower()
        debe_consultar_cripto = bool(url_cripto_manual) or (
            bool(portal_c_id) and portal_c_id != "ninguno"
        )
        if debe_consultar_cripto:
            portal_c = obtener_portal_cripto(portal_c_id or "personalizado")
            if url_cripto_manual or portal_c.id_portal == "personalizado":
                url_c = mapa_prueba.get("personalizado_cripto") or url_cripto_manual
                if not url_c:
                    raise ValueError("Indica la URL JSON para tasas de criptomonedas.")
                tasas_c = self.obtener_tasas_remotas(url_c, timeout=timeout)
                if (
                    "VES" in tasas_c
                    and set(tasas_c.keys()).issubset({"USD", "VES"})
                    and tasas_base_usd.get("VES", Decimal("0.000000")) > Decimal("0.000000")
                    and tasas_c["VES"] > Decimal("0.000000")
                ):
                    tasas_base_usd["USDT"] = (
                        tasas_base_usd["VES"] / tasas_c["VES"]
                    ).quantize(SEIS_DECIMALES, rounding=ROUND_HALF_UP)
                else:
                    for cod_c, val_c in tasas_c.items():
                        if cod_c in CODIGOS_CRIPTOMONEDAS:
                            tasas_base_usd[cod_c] = val_c
                        elif cod_c != "USD" and cod_c not in tasas_base_usd:
                            tasas_base_usd[cod_c] = val_c
            elif portal_c.id_portal == "usdt_venezuela":
                url_glob_c = mapa_prueba.get("cripto_global") or portal_c.url_respaldo
                if url_glob_c:
                    try:
                        tasas_gc = self.obtener_tasas_remotas(url_glob_c, timeout=timeout)
                        for cod_c, val_c in tasas_gc.items():
                            if cod_c in CODIGOS_CRIPTOMONEDAS:
                                tasas_base_usd[cod_c] = val_c
                    except ErrorRedBloqueada:
                        raise
                    except (ValueError, OSError):
                        pass
                url_par = mapa_prueba.get("usdt_venezuela") or portal_c.url_principal
                tasas_par = self.obtener_tasas_remotas(url_par, timeout=timeout)
                if (
                    "VES" in tasas_par
                    and tasas_par["VES"] > Decimal("0.000000")
                    and tasas_base_usd.get("VES", Decimal("0.000000")) > Decimal("0.000000")
                ):
                    tasas_base_usd["USDT"] = (
                        tasas_base_usd["VES"] / tasas_par["VES"]
                    ).quantize(SEIS_DECIMALES, rounding=ROUND_HALF_UP)
            elif portal_c.id_portal in ("cripto_global", "coingecko_cripto"):
                url_c = mapa_prueba.get(portal_c.id_portal) or portal_c.url_principal
                try:
                    tasas_c = self.obtener_tasas_remotas(url_c, timeout=timeout)
                except ErrorRedBloqueada:
                    raise
                except (ValueError, OSError):
                    if portal_c.url_respaldo and portal_c.id_portal not in mapa_prueba:
                        tasas_c = self.obtener_tasas_remotas(
                            portal_c.url_respaldo, timeout=timeout
                        )
                    else:
                        raise
                for cod_c, val_c in tasas_c.items():
                    if cod_c in CODIGOS_CRIPTOMONEDAS:
                        tasas_base_usd[cod_c] = val_c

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
    "CATALOGO_PORTALES_CRIPTO",
    "CATALOGO_PORTALES_TASAS",
    "CODIGOS_CRIPTOMONEDAS",
    "CompuertaRed",
    "ErrorRedBloqueada",
    "MAPA_IDS_COINGECKO",
    "PortalTasasCambio",
    "detectar_territorio_sistema",
    "listar_portales_cripto",
    "listar_portales_tasas",
    "obtener_compuerta_red",
    "obtener_portal_cripto",
    "obtener_portal_tasas",
]
