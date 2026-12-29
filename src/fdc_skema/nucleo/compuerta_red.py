"""Control centralizado de acceso de red saliente, tasas y festivos regionales."""

from __future__ import annotations

import ipaddress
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
MAXIMO_BYTES_RESPUESTA_HTTP = 2 * 1024 * 1024
MAXIMO_REDIRECCIONES_HTTP = 3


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
    if partes.scheme.lower() not in ESQUEMAS_PERMITIDOS or not partes.netloc or not partes.hostname:
        raise ValueError(f"URL no permitida o sin esquema HTTP/HTTPS válido: {url}")
    anfitrion = partes.hostname.strip()
    try:
        direccion_ip = ipaddress.ip_address(anfitrion)
    except ValueError:
        return
    if direccion_ip.is_link_local or direccion_ip.is_unspecified or direccion_ip.is_multicast:
        raise ValueError(f"Destino de red bloqueado por seguridad: {url}")


class _ManejadorRedireccionSegura(urllib.request.HTTPRedirectHandler):
    """Revalida esquema y destino en redirecciones 3xx con límite estricto de saltos."""

    def http_error_302(self, req, fp, code, msg, headers):
        destino_crudo = headers.get("location") or headers.get("uri")
        if destino_crudo:
            saltos = int(getattr(req, "_saltos_redireccion", 0)) + 1
            if saltos > MAXIMO_REDIRECCIONES_HTTP:
                raise ValueError("Se superó el máximo de redirecciones HTTP permitidas.")
            destino = urllib.parse.urljoin(req.full_url, str(destino_crudo))
            _validar_esquema_url(destino)
        return super().http_error_302(req, fp, code, msg, headers)

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        saltos = int(getattr(req, "_saltos_redireccion", 0)) + 1
        if saltos > MAXIMO_REDIRECCIONES_HTTP:
            raise ValueError("Se superó el máximo de redirecciones HTTP permitidas.")
        destino = urllib.parse.urljoin(req.full_url, str(newurl))
        _validar_esquema_url(destino)
        nueva_peticion = super().redirect_request(req, fp, code, msg, headers, destino)
        if nueva_peticion is not None:
            setattr(nueva_peticion, "_saltos_redireccion", saltos)
        return nueva_peticion


def _leer_respuesta_acotada(
    respuesta: Any,
    maximo_bytes: int = MAXIMO_BYTES_RESPUESTA_HTTP,
) -> bytes:
    datos = respuesta.read(maximo_bytes + 1)
    if len(datos) > maximo_bytes:
        raise ValueError(
            f"La respuesta HTTP excede el límite seguro de {maximo_bytes} bytes."
        )
    return datos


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
        self.maximo_bytes_respuesta = MAXIMO_BYTES_RESPUESTA_HTTP
        self._abridor_http = urllib.request.build_opener(_ManejadorRedireccionSegura())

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
        peticion = urllib.request.Request(url.strip())
        with self._abridor_http.open(peticion, timeout=timeout) as respuesta:
            return _leer_respuesta_acotada(respuesta, self.maximo_bytes_respuesta)

    def solicitud(self, solicitud: urllib.request.Request, timeout: float = 10.0) -> bytes:
        self._verificar_acceso(solicitud.full_url)
        with self._abridor_http.open(solicitud, timeout=timeout) as respuesta:
            return _leer_respuesta_acotada(respuesta, self.maximo_bytes_respuesta)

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

    @staticmethod
    def _extraer_tasa_par_cripto(simbolo: str, precio_crudo: Any) -> tuple[str, Decimal] | None:
        """Convierte un ticker estilo Binance (p. ej. BTCUSDT) a tasa frente a USD."""
        if not simbolo or precio_crudo is None or isinstance(precio_crudo, bool):
            return None
        simb = simbolo.strip().upper()
        for sufijo in ("USDT", "USD"):
            if simb.endswith(sufijo):
                base_c = simb[: -len(sufijo)]
                if base_c in CODIGOS_CRIPTOMONEDAS:
                    precio = convertir_tasa_decimal(str(precio_crudo))
                    if precio > Decimal("0.000000"):
                        return base_c, (Decimal("1") / precio).quantize(
                            SEIS_DECIMALES, rounding=ROUND_HALF_UP
                        )
                return None
        return None

    @classmethod
    def _parsear_lista_tasas_remotas(cls, carga: list[Any], url: str) -> dict[str, Decimal]:
        """Interpreta respuestas en lista (ve.dolarapi.com o tickers Binance)."""
        tasas: dict[str, Decimal] = {}
        fuente_objetivo = "paralelo" if "paralelo" in url.strip().lower() else "oficial"
        primero_valido: Decimal | None = None
        for elemento in carga:
            if not isinstance(elemento, dict):
                continue
            par = cls._extraer_tasa_par_cripto(str(elemento.get("symbol", "")), elemento.get("price"))
            if par is not None:
                tasas[par[0]] = par[1]
                continue
            crudo_val = elemento.get("promedio") or elemento.get("venta")
            if crudo_val is None or isinstance(crudo_val, bool):
                continue
            tasa_ves = convertir_tasa_decimal(str(crudo_val))
            if tasa_ves <= Decimal("0.000000"):
                continue
            if primero_valido is None:
                primero_valido = tasa_ves
            if str(elemento.get("fuente", "")).strip().lower() == fuente_objetivo:
                return {"USD": Decimal("1.000000"), "VES": tasa_ves}
        if not tasas and primero_valido is not None:
            return {"USD": Decimal("1.000000"), "VES": primero_valido}
        return tasas

    @staticmethod
    def _parsear_tasas_coingecko(carga: dict[str, Any]) -> dict[str, Decimal]:
        """Interpreta respuestas CoinGecko simple/price frente a USD."""
        tasas_cg: dict[str, Decimal] = {}
        for clave_cg, valor_cg in carga.items():
            if not isinstance(clave_cg, str) or not isinstance(valor_cg, dict):
                continue
            clave_norm = clave_cg.strip().lower()
            codigo_c = MAPA_IDS_COINGECKO.get(clave_norm) or (
                clave_norm.upper() if clave_norm.upper() in CODIGOS_CRIPTOMONEDAS else None
            )
            precio_raw = valor_cg.get("usd") if codigo_c else None
            if not codigo_c or precio_raw is None or isinstance(precio_raw, bool):
                continue
            precio_usd = convertir_tasa_decimal(str(precio_raw))
            if precio_usd > Decimal("0.000000"):
                tasas_cg[codigo_c] = (Decimal("1") / precio_usd).quantize(
                    SEIS_DECIMALES, rounding=ROUND_HALF_UP
                )
        if tasas_cg:
            tasas_cg.setdefault("USD", Decimal("1.000000"))
        return tasas_cg

    @staticmethod
    def _parsear_diccionario_tasas_estandar(carga: dict[str, Any]) -> dict[str, Decimal]:
        """Extrae pares código→tasa desde respuestas JSON estándar (rates, usd, etc.)."""
        origen: Any = carga
        for clave in ("rates", "conversion_rates", "tasas", "usd", "eur"):
            candidato = carga.get(clave)
            if isinstance(candidato, dict):
                origen = candidato
                break
        tasas: dict[str, Decimal] = {}
        for codigo_bruto, valor_bruto in origen.items():
            if not isinstance(codigo_bruto, str) or isinstance(valor_bruto, bool):
                continue
            codigo = codigo_bruto.strip().upper()
            if not codigo or len(codigo) > 12 or not isinstance(valor_bruto, (int, float, str, Decimal)):
                continue
            tasa = convertir_tasa_decimal(str(valor_bruto))
            if tasa > Decimal("0.000000"):
                tasas[codigo] = tasa
        return tasas

    def obtener_tasas_remotas(self, url: str, timeout: float = 10.0) -> dict[str, Decimal]:
        """Consulta un endpoint JSON y normaliza su formato a un diccionario Decimal."""
        carga = self.obtener_json(url, timeout=timeout)
        if isinstance(carga, list):
            return self._parsear_lista_tasas_remotas(carga, url)
        if not isinstance(carga, dict):
            return {}

        par_individual = self._extraer_tasa_par_cripto(
            str(carga.get("symbol", "")), carga.get("price")
        )
        if par_individual is not None:
            return {"USD": Decimal("1.000000"), par_individual[0]: par_individual[1]}

        tasas_cg = self._parsear_tasas_coingecko(carga)
        if tasas_cg:
            return tasas_cg

        crudo_prom = carga.get("promedio")
        if crudo_prom is not None and not isinstance(crudo_prom, (bool, dict, list)):
            tasa_ves = convertir_tasa_decimal(str(crudo_prom))
            if tasa_ves > Decimal("0.000000"):
                return {"USD": Decimal("1.000000"), "VES": tasa_ves}

        return self._parsear_diccionario_tasas_estandar(carga)

    def _obtener_con_respaldo_opcional(
        self,
        url_primaria: str,
        url_respaldo: str,
        usar_respaldo: bool,
        timeout: float,
    ) -> dict[str, Decimal]:
        try:
            return self.obtener_tasas_remotas(url_primaria, timeout=timeout)
        except ErrorRedBloqueada:
            raise
        except (ValueError, OSError):
            if usar_respaldo and url_respaldo:
                return self.obtener_tasas_remotas(url_respaldo, timeout=timeout)
            raise

    def _obtener_tasas_fuente_fiat(
        self,
        portal: PortalTasasCambio,
        url_fiat_manual: str,
        mapa_prueba: dict[str, str],
        timeout: float,
    ) -> dict[str, Decimal]:
        """Consulta la fuente Fiat configurada (personalizada, Venezuela o global)."""
        tasas: dict[str, Decimal] = {}
        if portal.id_portal == "personalizado" or url_fiat_manual:
            url_objetivo = mapa_prueba.get("personalizado") or url_fiat_manual
            if not url_objetivo:
                raise ValueError("Indica la URL JSON para tasas de monedas Fiat.")
            tasas.update(self.obtener_tasas_remotas(url_objetivo, timeout=timeout))
            if set(tasas.keys()).issubset({"USD", "VES"}) and not mapa_prueba:
                try:
                    for cod_g, val_g in self.obtener_tasas_remotas(
                        CATALOGO_PORTALES_TASAS[0].url_principal, timeout=timeout
                    ).items():
                        tasas.setdefault(cod_g, val_g)
                except ErrorRedBloqueada:
                    raise
                except (ValueError, OSError):
                    pass
            return tasas

        if portal.id_portal in ("bcv_venezuela", "paralelo_venezuela"):
            url_global = mapa_prueba.get("global_cripto") or portal.url_respaldo
            if url_global:
                try:
                    tasas.update(self.obtener_tasas_remotas(url_global, timeout=timeout))
                except ErrorRedBloqueada:
                    raise
                except (ValueError, OSError):
                    pass
            url_ve = mapa_prueba.get(portal.id_portal) or portal.url_principal
            tasas.update(self.obtener_tasas_remotas(url_ve, timeout=timeout))
            return tasas

        url_primaria = mapa_prueba.get(portal.id_portal) or portal.url_principal
        return self._obtener_con_respaldo_opcional(
            url_primaria,
            portal.url_respaldo,
            portal.id_portal == "global_cripto" and "global_cripto" not in mapa_prueba,
            timeout,
        )

    def _aplicar_tasas_fuente_cripto(
        self,
        tasas_base_usd: dict[str, Decimal],
        portal_c_id: str,
        url_cripto_manual: str,
        mapa_prueba: dict[str, str],
        timeout: float,
    ) -> None:
        """Combina tasas cripto independientes sobre tasas_base_usd sin pisar divisas Fiat."""
        portal_c = obtener_portal_cripto(portal_c_id or "personalizado")
        if url_cripto_manual or portal_c.id_portal == "personalizado":
            url_c = mapa_prueba.get("personalizado_cripto") or url_cripto_manual
            if not url_c:
                raise ValueError("Indica la URL JSON para tasas de criptomonedas.")
            tasas_c = self.obtener_tasas_remotas(url_c, timeout=timeout)
            self._combinar_cripto_personalizado(tasas_base_usd, tasas_c)
            return

        if portal_c.id_portal == "usdt_venezuela":
            url_glob_c = mapa_prueba.get("cripto_global") or portal_c.url_respaldo
            if url_glob_c:
                try:
                    for cod_c, val_c in self.obtener_tasas_remotas(url_glob_c, timeout=timeout).items():
                        if cod_c in CODIGOS_CRIPTOMONEDAS:
                            tasas_base_usd[cod_c] = val_c
                except ErrorRedBloqueada:
                    raise
                except (ValueError, OSError):
                    pass
            url_par = mapa_prueba.get("usdt_venezuela") or portal_c.url_principal
            tasas_par = self.obtener_tasas_remotas(url_par, timeout=timeout)
            self._aplicar_usdt_desde_ves(tasas_base_usd, tasas_par)
            return

        if portal_c.id_portal in ("cripto_global", "coingecko_cripto"):
            url_c = mapa_prueba.get(portal_c.id_portal) or portal_c.url_principal
            tasas_c = self._obtener_con_respaldo_opcional(
                url_c, portal_c.url_respaldo, portal_c.id_portal not in mapa_prueba, timeout
            )
            for cod_c, val_c in tasas_c.items():
                if cod_c in CODIGOS_CRIPTOMONEDAS:
                    tasas_base_usd[cod_c] = val_c

    @staticmethod
    def _aplicar_usdt_desde_ves(
        tasas_base_usd: dict[str, Decimal],
        tasas_paralelo: dict[str, Decimal],
    ) -> None:
        ves_oficial = tasas_base_usd.get("VES", Decimal("0.000000"))
        ves_par = tasas_paralelo.get("VES", Decimal("0.000000"))
        if ves_oficial > Decimal("0.000000") and ves_par > Decimal("0.000000"):
            tasas_base_usd["USDT"] = (ves_oficial / ves_par).quantize(
                SEIS_DECIMALES, rounding=ROUND_HALF_UP
            )

    @classmethod
    def _combinar_cripto_personalizado(
        cls,
        tasas_base_usd: dict[str, Decimal],
        tasas_c: dict[str, Decimal],
    ) -> None:
        if "VES" in tasas_c and set(tasas_c.keys()).issubset({"USD", "VES"}):
            cls._aplicar_usdt_desde_ves(tasas_base_usd, tasas_c)
            return
        for cod_c, val_c in tasas_c.items():
            if cod_c in CODIGOS_CRIPTOMONEDAS or (cod_c != "USD" and cod_c not in tasas_base_usd):
                tasas_base_usd[cod_c] = val_c

    @staticmethod
    def _rebasear_tasas_moneda(
        tasas_base_usd: dict[str, Decimal],
        codigo_moneda_base: str,
    ) -> dict[str, Decimal]:
        """Rebasea un mapa de tasas en USD hacia la moneda base solicitada."""
        base = str(codigo_moneda_base or "USD").strip().upper()
        if base == "USD":
            return tasas_base_usd
        tasa_base = tasas_base_usd.get(base)
        if tasa_base is None or tasa_base <= Decimal("0.000000"):
            return tasas_base_usd
        rebaseadas = {
            codigo: (tasa_usd / tasa_base).quantize(SEIS_DECIMALES, rounding=ROUND_HALF_UP)
            for codigo, tasa_usd in tasas_base_usd.items()
            if tasa_usd > Decimal("0.000000")
        }
        rebaseadas[base] = Decimal("1.000000")
        return rebaseadas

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
        """Obtiene y combina tasas Fiat y Cripto desde los portales configurados."""
        portal = obtener_portal_tasas(id_portal)
        mapa_prueba = urls_prueba or {}
        url_fiat_manual = url_personalizada.strip()
        url_cripto_manual = url_cripto_personalizada.strip()

        tasas_base_usd = self._obtener_tasas_fuente_fiat(
            portal, url_fiat_manual, mapa_prueba, timeout
        )
        portal_c_id = str(id_portal_cripto or "").strip().lower()
        if url_cripto_manual or (portal_c_id and portal_c_id != "ninguno"):
            self._aplicar_tasas_fuente_cripto(
                tasas_base_usd, portal_c_id, url_cripto_manual, mapa_prueba, timeout
            )

        if not tasas_base_usd:
            return {}
        tasas_base_usd.setdefault("USD", Decimal("1.000000"))
        tasas_base_usd.setdefault("USDT", Decimal("1.000000"))
        return self._rebasear_tasas_moneda(tasas_base_usd, codigo_moneda_base)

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
    "MAXIMO_BYTES_RESPUESTA_HTTP",
    "MAXIMO_REDIRECCIONES_HTTP",
    "PortalTasasCambio",
    "detectar_territorio_sistema",
    "listar_portales_cripto",
    "listar_portales_tasas",
    "obtener_compuerta_red",
    "obtener_portal_cripto",
    "obtener_portal_tasas",
]
