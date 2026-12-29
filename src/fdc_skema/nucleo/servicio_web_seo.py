"""Cliente Google OAuth2 (RS256 JWT), GA4, Search Console, PageSpeed y Análisis SEO con IA."""

from __future__ import annotations

import base64
import json
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Signal
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import GestorBaseDatos
from fdc_skema.nucleo.compuerta_red import CompuertaRed, ErrorRedBloqueada
from fdc_skema.nucleo.servicio_ia import ConfiguracionIA, ServicioIA

AVISO_CANDADO_INTERNET = (
    "Para activar esta característica tienes que tener activada la opción de conexión a Internet "
    "en el apartado Integración."
)
AVISO_CANDADO_MODELO_IA = (
    "Para ejecutar el análisis de SEO y generar recomendaciones debes configurar primero tu modelo "
    "de IA (local o mediante clave API) en Configuración → Integración."
)

CLAVE_SEO_URL_SITIO = "web_seo_url_sitio"
CLAVE_SEO_CUENTA_SERVICIO = "web_seo_google_sa_json"
CLAVE_SEO_GA4_ID = "web_seo_ga4_property_id"
CLAVE_SEO_GSC_SITE = "web_seo_gsc_site_url"
CLAVE_SEO_API_KEY = "web_seo_google_api_key"

ALCANCES_GOOGLE_SEO = (
    "https://www.googleapis.com/auth/analytics.readonly "
    "https://www.googleapis.com/auth/webmasters.readonly"
)
URL_TOKEN_OAUTH2_DEFECTO = "https://oauth2.googleapis.com/token"
GRANT_TYPE_JWT_BEARER = "urn:ietf:params:oauth:grant-type:jwt-bearer"


def ahora_unix_entero() -> int:
    """Devuelve la marca de tiempo Unix actual en segundos enteros (cero float)."""
    return time.time_ns() // 1_000_000_000


def cargar_json_decimal(texto: str) -> Any:
    """Parsea JSON convirtiendo cualquier número decimal a Decimal exacto (cero float)."""
    return json.loads(texto, parse_float=Decimal)


def _b64url_sin_relleno(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode("ascii")


def validar_json_cuenta_servicio(texto_json: str) -> dict[str, str]:
    """Valida el JSON de Cuenta de Servicio de Google Cloud y su clave privada RSA PEM."""
    limpio = str(texto_json or "").strip()
    if not limpio:
        raise ValueError("La credencial JSON de Cuenta de Servicio está vacía.")
    try:
        datos = cargar_json_decimal(limpio)
    except json.JSONDecodeError as error:
        raise ValueError("El archivo de Cuenta de Servicio no contiene JSON válido.") from error
    if not isinstance(datos, dict):
        raise ValueError("La credencial de Cuenta de Servicio debe ser un objeto JSON.")

    correo = str(datos.get("client_email") or "").strip()
    clave_pem = str(datos.get("private_key") or "").strip()
    token_uri = str(datos.get("token_uri") or URL_TOKEN_OAUTH2_DEFECTO).strip()
    kid = str(datos.get("private_key_id") or "").strip()

    if not correo or "@" not in correo:
        raise ValueError("La credencial JSON debe incluir un 'client_email' válido.")
    if "-----BEGIN" not in clave_pem or "PRIVATE KEY-----" not in clave_pem:
        raise ValueError("La credencial JSON debe incluir una clave privada PEM RSA ('private_key').")
    if not token_uri.startswith("https://") and not token_uri.startswith("http://127.0.0.1"):
        raise ValueError("El campo 'token_uri' debe usar HTTPS.")

    try:
        serialization.load_pem_private_key(clave_pem.encode("utf-8"), password=None)
    except (ValueError, TypeError) as error:
        raise ValueError("No se pudo cargar la clave privada RSA PEM de la cuenta de servicio.") from error

    return {
        "client_email": correo,
        "private_key": clave_pem,
        "token_uri": token_uri,
        "private_key_id": kid,
    }


def construir_jwt_rs256_google(
    credencial: dict[str, str],
    alcances: str = ALCANCES_GOOGLE_SEO,
    ahora_seg: int | None = None,
) -> tuple[str, int]:
    """Construye y firma un JWT OAuth2 RS256 (RFC 7523) usando cryptography y tiempo entero."""
    instante = int(ahora_seg) if ahora_seg is not None else ahora_unix_entero()
    expiracion = instante + 3600
    cabecera: dict[str, str] = {"alg": "RS256", "typ": "JWT"}
    if credencial.get("private_key_id"):
        cabecera["kid"] = str(credencial["private_key_id"])

    audiencia = str(credencial.get("token_uri") or URL_TOKEN_OAUTH2_DEFECTO).strip()
    cuerpo = {
        "iss": str(credencial["client_email"]),
        "scope": str(alcances),
        "aud": audiencia,
        "iat": instante,
        "exp": expiracion,
    }
    seg_cab = _b64url_sin_relleno(
        json.dumps(cabecera, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    seg_cuerpo = _b64url_sin_relleno(
        json.dumps(cuerpo, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    mensaje_firma = f"{seg_cab}.{seg_cuerpo}".encode("ascii")

    clave_privada = serialization.load_pem_private_key(
        str(credencial["private_key"]).encode("utf-8"),
        password=None,
    )
    firma = clave_privada.sign(mensaje_firma, padding.PKCS1v15(), hashes.SHA256())
    return f"{seg_cab}.{seg_cuerpo}.{_b64url_sin_relleno(firma)}", expiracion


@dataclass
class ConfiguracionWebSeo:
    """Configuración del módulo Sitio Web y SEO (secretos leídos solo desde bóveda cifrada)."""

    habilitado: bool = False
    intervalo_minutos: int = 5
    url_sitio: str = ""
    credencial_sa_json: str = ""
    ga4_property_id: str = ""
    gsc_site_url: str = ""
    google_api_key: str = ""

    @classmethod
    def desde_boveda(
        cls,
        gestor_ajustes: GestorAjustes,
        gestor_bd: GestorBaseDatos | None,
    ) -> "ConfiguracionWebSeo":
        disponible = gestor_bd is not None and (
            not gestor_bd.tiene_boveda or gestor_bd.boveda_desbloqueada
        )
        if not disponible or gestor_bd is None:
            return cls(
                habilitado=gestor_ajustes.web_seo_habilitado,
                intervalo_minutos=gestor_ajustes.web_seo_intervalo_minutos,
            )
        return cls(
            habilitado=gestor_ajustes.web_seo_habilitado,
            intervalo_minutos=gestor_ajustes.web_seo_intervalo_minutos,
            url_sitio=gestor_bd.obtener_configuracion_segura(CLAVE_SEO_URL_SITIO, ""),
            credencial_sa_json=gestor_bd.obtener_configuracion_segura(CLAVE_SEO_CUENTA_SERVICIO, ""),
            ga4_property_id=gestor_bd.obtener_configuracion_segura(CLAVE_SEO_GA4_ID, ""),
            gsc_site_url=gestor_bd.obtener_configuracion_segura(CLAVE_SEO_GSC_SITE, ""),
            google_api_key=gestor_bd.obtener_configuracion_segura(CLAVE_SEO_API_KEY, ""),
        )

    @staticmethod
    def guardar_secretos_en_boveda(
        gestor_bd: GestorBaseDatos,
        url_sitio: str,
        credencial_sa_json: str,
        ga4_property_id: str,
        gsc_site_url: str,
        google_api_key: str,
    ) -> None:
        pares = (
            (CLAVE_SEO_URL_SITIO, url_sitio.strip()),
            (CLAVE_SEO_CUENTA_SERVICIO, credencial_sa_json.strip()),
            (CLAVE_SEO_GA4_ID, ga4_property_id.strip()),
            (CLAVE_SEO_GSC_SITE, gsc_site_url.strip()),
            (CLAVE_SEO_API_KEY, google_api_key.strip()),
        )
        for clave, valor in pares:
            if valor:
                gestor_bd.guardar_configuracion_segura(clave, valor)
            else:
                gestor_bd.eliminar_configuracion_segura(clave)


def _es_host_local(url: str) -> bool:
    try:
        host = (urllib.parse.urlsplit(url.strip()).hostname or "").lower()
    except ValueError:
        return False
    return host in ("127.0.0.1", "localhost", "::1")


def evaluar_candado_ia_seo(
    gestor_ajustes: GestorAjustes,
    gestor_bd: GestorBaseDatos | None,
) -> tuple[bool, str]:
    """Evalúa Candado 1 (Internet) + Candado 2 (Modelo IA local o remoto con clave API)."""
    if not gestor_ajustes.permiso_internet:
        return False, AVISO_CANDADO_INTERNET
    url_ia = gestor_ajustes.url_motor_ia.strip()
    modelo_ia = gestor_ajustes.modelo_ia.strip()
    if not url_ia or not modelo_ia:
        return False, AVISO_CANDADO_MODELO_IA
    if not _es_host_local(url_ia):
        clave = ""
        if gestor_bd is not None and (not gestor_bd.tiene_boveda or gestor_bd.boveda_desbloqueada):
            clave = ConfiguracionIA.desde_entorno(gestor_ajustes, gestor_bd).clave_api
        if not clave:
            return False, AVISO_CANDADO_MODELO_IA
    return True, ""


def _entero_en_metricas(metricas: Any, indice: int) -> int:
    if not isinstance(metricas, list) or indice >= len(metricas):
        return 0
    item = metricas[indice]
    texto = str(item.get("value", "")) if isinstance(item, dict) else ""
    return int(texto) if texto.isdigit() else 0


def _texto_en_dimensiones(dimensiones: Any, indice: int) -> str:
    if not isinstance(dimensiones, list) or indice >= len(dimensiones):
        return ""
    item = dimensiones[indice]
    return str(item.get("value", "")) if isinstance(item, dict) else ""


def parsear_ga4_tiempo_real(carga: Any) -> dict[str, Any]:
    """Interpreta la respuesta de GA4 :runRealtimeReport en enteros puros."""
    if not isinstance(carga, dict):
        return {"usuarios_activos": 0, "vistas_recientes": 0, "pantallas": []}

    totales = carga.get("totals")
    mvals = totales[0].get("metricValues", []) if isinstance(totales, list) and totales and isinstance(totales[0], dict) else []
    usuarios_activos = _entero_en_metricas(mvals, 0)
    vistas_recientes = _entero_en_metricas(mvals, 1)

    pantallas: list[dict[str, Any]] = []
    for fila in carga.get("rows") or []:
        if not isinstance(fila, dict):
            continue
        mets = fila.get("metricValues")
        pantallas.append(
            {
                "pantalla": _texto_en_dimensiones(fila.get("dimensionValues"), 0),
                "usuarios": _entero_en_metricas(mets, 0),
                "vistas": _entero_en_metricas(mets, 1),
            }
        )

    if usuarios_activos == 0 and pantallas:
        usuarios_activos = sum(int(p["usuarios"]) for p in pantallas)
    if vistas_recientes == 0 and pantallas:
        vistas_recientes = sum(int(p["vistas"]) for p in pantallas)

    return {
        "usuarios_activos": usuarios_activos,
        "vistas_recientes": vistas_recientes,
        "pantallas": pantallas,
    }


def parsear_ga4_historico(carga: Any) -> dict[str, Any]:
    """Interpreta la respuesta de GA4 :runReport (últimos 28 días) en enteros puros."""
    paginas: list[dict[str, Any]] = []
    total_vistas = 0
    total_usuarios = 0
    if not isinstance(carga, dict):
        return {"total_vistas": 0, "total_usuarios": 0, "paginas": []}

    for fila in carga.get("rows") or []:
        if not isinstance(fila, dict):
            continue
        dims = fila.get("dimensionValues") or []
        mets = fila.get("metricValues") or []
        ruta = str(dims[0].get("value", "")) if len(dims) >= 1 and isinstance(dims[0], dict) else ""
        titulo = str(dims[1].get("value", "")) if len(dims) >= 2 and isinstance(dims[1], dict) else ruta
        vistas = int(mets[0]["value"]) if len(mets) >= 1 and str(mets[0].get("value", "")).isdigit() else 0
        usuarios = int(mets[1]["value"]) if len(mets) >= 2 and str(mets[1].get("value", "")).isdigit() else 0
        total_vistas += vistas
        total_usuarios += usuarios
        paginas.append({"ruta": ruta, "titulo": titulo, "vistas": vistas, "usuarios": usuarios})

    return {"total_vistas": total_vistas, "total_usuarios": total_usuarios, "paginas": paginas}


def _a_decimal_estricto(valor: Any) -> Decimal:
    if isinstance(valor, Decimal):
        return valor
    if isinstance(valor, int):
        return Decimal(valor)
    try:
        return Decimal(str(valor or "0"))
    except Exception:
        return Decimal("0")


def parsear_search_console(carga: Any) -> dict[str, Any]:
    """Interpreta searchAnalytics/query en Decimal exacto (cero float)."""
    filas_salida: list[dict[str, Any]] = []
    clics_tot = 0
    impresiones_tot = 0
    suma_pos = Decimal("0")

    if not isinstance(carga, dict):
        return {
            "clics_totales": 0,
            "impresiones_totales": 0,
            "posicion_media": Decimal("0.00"),
            "filas": [],
        }

    for fila in carga.get("rows") or []:
        if not isinstance(fila, dict):
            continue
        claves = fila.get("keys") or []
        termino = str(claves[0]) if claves else ""
        clics = int(_a_decimal_estricto(fila.get("clicks", 0)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        impresiones = int(_a_decimal_estricto(fila.get("impressions", 0)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        ctr_pct = (_a_decimal_estricto(fila.get("ctr", 0)) * Decimal("100")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        posicion = _a_decimal_estricto(fila.get("position", 0)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        clics_tot += clics
        impresiones_tot += impresiones
        suma_pos += posicion
        filas_salida.append(
            {
                "clave": termino,
                "clics": clics,
                "impresiones": impresiones,
                "ctr_pct": ctr_pct,
                "posicion": posicion,
            }
        )

    pos_media = (
        (suma_pos / Decimal(len(filas_salida))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if filas_salida
        else Decimal("0.00")
    )
    return {
        "clics_totales": clics_tot,
        "impresiones_totales": impresiones_tot,
        "posicion_media": pos_media,
        "filas": filas_salida,
    }


def parsear_pagespeed(carga: Any) -> dict[str, Any]:
    """Interpreta PageSpeed Insights v5 convirtiendo puntajes Decimal 0..1 a enteros 0..100."""
    if not isinstance(carga, dict):
        return {"puntaje_seo": 0, "puntaje_rendimiento": 0, "auditorias_criticas": []}
    lh = carga.get("lighthouseResult")
    if not isinstance(lh, dict):
        return {"puntaje_seo": 0, "puntaje_rendimiento": 0, "auditorias_criticas": []}
    cats = lh.get("categories") or {}

    def _puntaje(clave_cat: str) -> int:
        nodo = cats.get(clave_cat) if isinstance(cats, dict) else None
        crudo = nodo.get("score") if isinstance(nodo, dict) else None
        if crudo is None:
            return 0
        dec = _a_decimal_estricto(crudo)
        return max(0, min(100, int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))))

    auditorias_criticas: list[str] = []
    audits = lh.get("audits")
    if isinstance(audits, dict):
        for clave_a, detalle in audits.items():
            if not isinstance(detalle, dict):
                continue
            punt = detalle.get("score")
            if punt is not None and _a_decimal_estricto(punt) < Decimal("0.9"):
                titulo_a = str(detalle.get("title") or clave_a).strip()
                if titulo_a:
                    auditorias_criticas.append(titulo_a)
            if len(auditorias_criticas) >= 8:
                break

    return {
        "puntaje_seo": _puntaje("seo"),
        "puntaje_rendimiento": _puntaje("performance"),
        "auditorias_criticas": auditorias_criticas,
    }


class ServicioWebSeo:
    """Orquesta OAuth2 RS256, GA4, Search Console, PageSpeed y Análisis SEO vía CompuertaRed."""

    def __init__(self, compuerta_red: CompuertaRed) -> None:
        self._compuerta = compuerta_red
        self._token_acceso: str = ""
        self._token_expira_seg: int = 0
        self._correo_token: str = ""

    def limpiar_cache_token(self) -> None:
        """Elimina de la RAM el token OAuth2 activo (p. ej. al bloquear la bóveda)."""
        self._token_acceso = ""
        self._token_expira_seg = 0
        self._correo_token = ""

    def _post_json_decimal(
        self,
        url: str,
        cuerpo_dict: dict[str, Any],
        token_bearer: str,
        timeout: int = 15,
    ) -> Any:
        datos = json.dumps(cuerpo_dict, ensure_ascii=False).encode("utf-8")
        cabeceras = {
            "Authorization": f"Bearer {token_bearer}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        peticion = urllib.request.Request(url, data=datos, headers=cabeceras, method="POST")
        crudo = self._compuerta.solicitud(peticion, timeout=timeout)
        return cargar_json_decimal(crudo.decode("utf-8"))

    def obtener_token_oauth2(self, credencial: dict[str, str]) -> str:
        ahora = ahora_unix_entero()
        correo = str(credencial.get("client_email") or "")
        if self._token_acceso and self._correo_token == correo and ahora < (self._token_expira_seg - 60):
            return self._token_acceso

        jwt_firmado, exp_jwt = construir_jwt_rs256_google(credencial, ahora_seg=ahora)
        url_token = str(credencial.get("token_uri") or URL_TOKEN_OAUTH2_DEFECTO).strip()
        cuerpo = urllib.parse.urlencode(
            {"grant_type": GRANT_TYPE_JWT_BEARER, "assertion": jwt_firmado}
        ).encode("ascii")
        peticion = urllib.request.Request(
            url_token,
            data=cuerpo,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            method="POST",
        )
        crudo = self._compuerta.solicitud(peticion, timeout=15)
        respuesta = cargar_json_decimal(crudo.decode("utf-8"))
        if not isinstance(respuesta, dict) or not respuesta.get("access_token"):
            raise ValueError("Google OAuth2 no devolvió un access_token válido.")
        token = str(respuesta["access_token"])
        expira_en = int(_a_decimal_estricto(respuesta.get("expires_in", 3600)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        self._token_acceso = token
        self._token_expira_seg = min(exp_jwt, ahora + max(120, expira_en))
        self._correo_token = correo
        return token

    def consultar_metricas_completas(
        self,
        config: ConfiguracionWebSeo,
    ) -> dict[str, Any]:
        """Consulta GA4 (tiempo real + 28d), Search Console (28d) y PageSpeed en una sola pasada."""
        if not self._compuerta.habilitada:
            raise ErrorRedBloqueada(AVISO_CANDADO_INTERNET)

        resultado: dict[str, Any] = {
            "url_sitio": config.url_sitio,
            "ga4_tiempo_real": {"usuarios_activos": 0, "vistas_recientes": 0, "pantallas": []},
            "ga4_historico": {"total_vistas": 0, "total_usuarios": 0, "paginas": []},
            "gsc_consultas": {"clics_totales": 0, "impresiones_totales": 0, "posicion_media": Decimal("0.00"), "filas": []},
            "gsc_paginas": {"clics_totales": 0, "impresiones_totales": 0, "posicion_media": Decimal("0.00"), "filas": []},
            "pagespeed": {"puntaje_seo": 0, "puntaje_rendimiento": 0, "auditorias_criticas": []},
            "avisos": [],
        }

        token = ""
        if config.credencial_sa_json.strip():
            cred = validar_json_cuenta_servicio(config.credencial_sa_json)
            token = self.obtener_token_oauth2(cred)

        prop_id = config.ga4_property_id.strip()
        if token and prop_id:
            if not prop_id.isdigit():
                raise ValueError("El ID de propiedad GA4 debe ser numérico.")
            url_rt = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop_id}:runRealtimeReport"
            carga_rt = self._post_json_decimal(
                url_rt,
                {
                    "dimensions": [{"name": "unifiedScreenName"}],
                    "metrics": [{"name": "activeUsers"}, {"name": "screenPageViews"}],
                    "metricAggregations": ["TOTAL"],
                    "limit": 15,
                },
                token,
            )
            resultado["ga4_tiempo_real"] = parsear_ga4_tiempo_real(carga_rt)

            url_rep = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop_id}:runReport"
            carga_hist = self._post_json_decimal(
                url_rep,
                {
                    "dateRanges": [{"startDate": "28daysAgo", "endDate": "today"}],
                    "dimensions": [{"name": "pagePath"}, {"name": "pageTitle"}],
                    "metrics": [{"name": "screenPageViews"}, {"name": "activeUsers"}],
                    "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}],
                    "limit": 25,
                },
                token,
            )
            resultado["ga4_historico"] = parsear_ga4_historico(carga_hist)

        sitio_gsc = config.gsc_site_url.strip()
        if token and sitio_gsc:
            hoy = date.today()
            inicio = (hoy - timedelta(days=28)).isoformat()
            fin = hoy.isoformat()
            sitio_cod = urllib.parse.quote(sitio_gsc, safe="")
            url_gsc = f"https://searchconsole.googleapis.com/webmasters/v3/sites/{sitio_cod}/searchAnalytics/query"
            carga_q = self._post_json_decimal(
                url_gsc,
                {"startDate": inicio, "endDate": fin, "dimensions": ["query"], "rowLimit": 25},
                token,
            )
            resultado["gsc_consultas"] = parsear_search_console(carga_q)
            carga_p = self._post_json_decimal(
                url_gsc,
                {"startDate": inicio, "endDate": fin, "dimensions": ["page"], "rowLimit": 25},
                token,
            )
            resultado["gsc_paginas"] = parsear_search_console(carga_p)

        url_psi_objetivo = config.url_sitio.strip()
        if url_psi_objetivo:
            url_q = urllib.parse.quote(url_psi_objetivo, safe="")
            campos_q = urllib.parse.quote(
                "lighthouseResult(categories(seo/score,performance/score),audits)", safe="(),/"
            )
            url_psi = (
                "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
                f"?url={url_q}&category=SEO&category=PERFORMANCE&strategy=MOBILE&fields={campos_q}"
            )
            if config.google_api_key.strip():
                url_psi += f"&key={urllib.parse.quote(config.google_api_key.strip(), safe='')}"
            pet_psi = urllib.request.Request(
                url_psi, headers={"Accept": "application/json", "User-Agent": "FDC-SKEMA"}, method="GET"
            )
            crudo_psi = self._compuerta.solicitud(pet_psi, timeout=20)
            resultado["pagespeed"] = parsear_pagespeed(cargar_json_decimal(crudo_psi.decode("utf-8")))

        return resultado

    def generar_analisis_seo_ia(
        self,
        config_ia: ConfiguracionIA,
        metricas_seo: dict[str, Any],
    ) -> str:
        """Envía al modelo IA únicamente el resumen estructurado de métricas web/SEO (cero datos contables)."""
        resumen_seguro = {
            "url_sitio": str(metricas_seo.get("url_sitio") or ""),
            "usuarios_tiempo_real": int(metricas_seo.get("ga4_tiempo_real", {}).get("usuarios_activos", 0)),
            "vistas_28d": int(metricas_seo.get("ga4_historico", {}).get("total_vistas", 0)),
            "clics_organicos": int(metricas_seo.get("gsc_consultas", {}).get("clics_totales", 0)),
            "impresiones_seo": int(metricas_seo.get("gsc_consultas", {}).get("impresiones_totales", 0)),
            "posicion_media": str(metricas_seo.get("gsc_consultas", {}).get("posicion_media", "0.00")),
            "puntaje_seo_tecnico": int(metricas_seo.get("pagespeed", {}).get("puntaje_seo", 0)),
            "puntaje_rendimiento": int(metricas_seo.get("pagespeed", {}).get("puntaje_rendimiento", 0)),
            "auditorias_tecnicas_pendientes": list(metricas_seo.get("pagespeed", {}).get("auditorias_criticas", []))[:8],
            "top_paginas": [
                {
                    "ruta": str(p.get("ruta", "")),
                    "titulo": str(p.get("titulo", "")),
                    "vistas": int(p.get("vistas", 0)),
                }
                for p in list(metricas_seo.get("ga4_historico", {}).get("paginas", []))[:10]
            ],
            "top_consultas_seo": [
                {
                    "consulta": str(q.get("clave", "")),
                    "clics": int(q.get("clics", 0)),
                    "impresiones": int(q.get("impresiones", 0)),
                    "ctr_pct": str(q.get("ctr_pct", "0.00")),
                    "posicion": str(q.get("posicion", "0.00")),
                }
                for q in list(metricas_seo.get("gsc_consultas", {}).get("filas", []))[:12]
            ],
        }
        sistema = (
            "Eres un consultor senior de SEO técnico y analítica web en español. "
            "Analiza exclusivamente las métricas web/SEO entregadas e identifica: "
            "1) Diagnóstico general, 2) Páginas/posts con altas impresiones y bajo CTR (oportunidades rápidas), "
            "3) Acciones técnicas concretas de mejora."
        )
        usuario = f"Métricas Web y SEO autorizadas:\n{json.dumps(resumen_seguro, ensure_ascii=False)}"
        return ServicioIA(self._compuerta).consultar_chat(config_ia, sistema, usuario, forzar_json=False)


class SenalesWebSeo(QObject):
    """Señales Qt para operaciones asíncronas de analítica Web y SEO."""

    finalizado = Signal(object, str)


class TareaConsultaWebSeo(QRunnable):
    """Ejecuta la sincronización con APIs de Google en QThreadPool."""

    def __init__(self, servicio: ServicioWebSeo, config: ConfiguracionWebSeo) -> None:
        super().__init__()
        self._servicio = servicio
        self._config = config
        self.senales = SenalesWebSeo()

    def run(self) -> None:
        try:
            datos = self._servicio.consultar_metricas_completas(self._config)
            self.senales.finalizado.emit(datos, "")
        except (ErrorRedBloqueada, ValueError, OSError) as error:
            self.senales.finalizado.emit(None, str(error))


class TareaAnalisisSeoIA(QRunnable):
    """Ejecuta el análisis SEO con IA en segundo plano sin congelar la interfaz."""

    def __init__(
        self,
        servicio: ServicioWebSeo,
        config_ia: ConfiguracionIA,
        metricas_seo: dict[str, Any],
    ) -> None:
        super().__init__()
        self._servicio = servicio
        self._config_ia = config_ia
        self._metricas = metricas_seo
        self.senales = SenalesWebSeo()

    def run(self) -> None:
        try:
            texto = self._servicio.generar_analisis_seo_ia(self._config_ia, self._metricas)
            self.senales.finalizado.emit(texto, "")
        except (ErrorRedBloqueada, ValueError, OSError) as error:
            self.senales.finalizado.emit("", str(error))


__all__ = [
    "ALCANCES_GOOGLE_SEO",
    "AVISO_CANDADO_INTERNET",
    "AVISO_CANDADO_MODELO_IA",
    "CLAVE_SEO_API_KEY",
    "CLAVE_SEO_CUENTA_SERVICIO",
    "CLAVE_SEO_GA4_ID",
    "CLAVE_SEO_GSC_SITE",
    "CLAVE_SEO_URL_SITIO",
    "ConfiguracionWebSeo",
    "SenalesWebSeo",
    "ServicioWebSeo",
    "TareaAnalisisSeoIA",
    "TareaConsultaWebSeo",
    "ahora_unix_entero",
    "cargar_json_decimal",
    "construir_jwt_rs256_google",
    "evaluar_candado_ia_seo",
    "parsear_ga4_historico",
    "parsear_ga4_tiempo_real",
    "parsear_pagespeed",
    "parsear_search_console",
    "validar_json_cuenta_servicio",
]
