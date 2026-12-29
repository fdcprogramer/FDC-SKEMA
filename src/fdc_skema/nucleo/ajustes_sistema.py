"""Persistencia atómica de ajustes de usuario para FDC-SKEMA."""

from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any

from fdc_skema.nucleo.rutas_sistema import obtener_ruta_ajustes

TEMAS_VALIDOS = ("sistema", "claro", "oscuro", "alto_contraste", "personalizado")
IDIOMAS_VALIDOS = ("sistema", "es", "en")
ETIQUETAS_AMBITO_VALIDAS = ("solo_personal", "solo_negocio", "personal_negocio")
FRECUENCIAS_TASA_VALIDAS = ("manual", "15_min", "1_hora", "6_horas", "24_horas")
PORTALES_TASAS_VALIDOS = (
    "global_cripto",
    "bcv_venezuela",
    "paralelo_venezuela",
    "open_er_api",
    "bce_frankfurter",
    "personalizado",
)
PORTALES_CRIPTO_VALIDOS = (
    "cripto_global",
    "usdt_venezuela",
    "coingecko_cripto",
    "personalizado",
    "ninguno",
)
MONEDAS_VISOR_POR_DEFECTO = ("VES", "USD", "USDT", "EUR")

COLORES_PERSONALIZADOS_BASE: dict[str, str] = {
    "acento": "#38BDF8",
    "fondo": "#0B1020",
    "texto": "#F8FAFC",
    "panel": "#111827",
}

VALORES_INICIALES: dict[str, Any] = {
    "idioma": "sistema",
    "tema": "sistema",
    "filtro_ambito": "todo",
    "nombre_hogar": "Mi hogar",
    "etiqueta_ambito_negocio": "Negocio",
    "perfil_personal_nombre": "",
    "perfil_personal_identificacion": "",
    "perfil_personal_contacto": "",
    "perfil_personal_direccion": "",
    "perfil_personal_imagen": "",
    "perfil_negocio_nombre": "",
    "perfil_negocio_identificacion": "",
    "perfil_negocio_contacto": "",
    "perfil_negocio_direccion": "",
    "perfil_negocio_imagen": "",
    "ambitos_activos": "personal_negocio",
    "modo_oculto": False,
    "mostrar_bandeja": True,
    "inicio_automatico": False,
    "atajo_global_agenda": "Ctrl+Alt+A",
    "atajo_traer_frente": "Ctrl+Alt+S",
    "atajo_enviar_fondo": "Ctrl+Alt+F",
    "atajo_repliegue": "Esc",
    "atajo_calculadora": "Ctrl+Alt+C",
    "itinerario_hora_inicio": 0,
    "itinerario_hora_fin": 23,
    "territorio": "",
    "transparencia_widget": True,
    "opacidad_widget": 28,
    "ancho_widget": 420,
    "ancho_widget_expandido": 780,
    "alto_widget": 360,
    "pos_x_widget": None,
    "pos_y_widget": None,
    "permiso_internet": False,
    "comprobar_actualizaciones": True,
    "version_actualizacion_descartada": "",
    "url_api_actualizaciones": "",
    "portal_tasas": "global_cripto",
    "url_tasas": "",
    "portal_tasas_cripto": "cripto_global",
    "url_tasas_cripto": "",
    "frecuencia_tasas": "manual",
    "monedas_visor_superior": ["VES", "USD", "USDT"],
    "moneda_base_visor": "",
    "cache_tasas_mundiales": {},
    "fecha_actualizacion_tasas": "",
    "decimales_monto": 2,
    "url_motor_ia": "",
    "modelo_ia": "",
    "permiso_ia_analisis": False,
    "permiso_ia_agenda": False,
    "permiso_ia_notificaciones": False,
    "moneda_personal": "USD",
    "moneda_negocio": "USD",
    "impuesto_predeterminado": "16.00",
    "alerta_inventario_minimo": "5.00",
    "mes_inicio_ejercicio": 1,
    "minutos_bloqueo_inactividad": 0,
    "doc_prefijo_cotizacion": "COT",
    "doc_prefijo_factura": "FAC",
    "doc_prefijo_nota_entrega": "NDE",
    "doc_prefijo_recibo": "REC",
    "doc_plantilla_predeterminada": 1,
    "doc_tamano_papel": "CARTA",
    "doc_color_primario": "",
    "doc_moneda_secundaria": "",
    "doc_notas_pie": "",
    "preferencias_plantillas_doc": {},
    "web_seo_habilitado": False,
    "web_seo_intervalo_minutos": 5,
    "voz_habilitada": False,
    "voz_dictado_habilitado": False,
    "atajo_dictar_voz": "Ctrl+Alt+M",
    "voz_confirmacion_hablada": False,
    "voz_alertas_proactivas": False,
    "voz_minutos_anticipacion": 10,
    "voz_horario_silencioso_activo": True,
    "voz_silencio_inicio": "21:00",
    "voz_silencio_fin": "07:30",
    "voz_silenciada_temporal": False,
    "voz_motor_tts": "qt_nativo",
    "voz_ruta_binario_tts": "",
    "voz_motor_stt": "cli_local",
    "voz_ruta_binario_stt": "",
    "voz_argumentos_stt": "",
    "voz_url_stt_http": "",
    "proporciones_divisores": {},
    "colores_personalizados": dict(COLORES_PERSONALIZADOS_BASE),
}


def _es_sesion_wayland() -> bool:
    return os.environ.get("XDG_SESSION_TYPE", "").strip().lower() == "wayland"


class GestorAjustes:
    """Lee y guarda ajustes JSON de forma atómica bajo la ruta XDG del sistema."""

    def __init__(self, ruta_personalizada: Path | None = None) -> None:
        self.ruta_ajustes: Path = ruta_personalizada or obtener_ruta_ajustes()
        self._datos: dict[str, Any] = self._cargar_datos()

    def _cargar_datos(self) -> dict[str, Any]:
        datos: dict[str, Any] = deepcopy(VALORES_INICIALES)
        if self.ruta_ajustes.exists():
            try:
                with self.ruta_ajustes.open("r", encoding="utf-8") as archivo:
                    leidos = json.load(archivo)
                if isinstance(leidos, dict):
                    datos.update(leidos)
            except (json.JSONDecodeError, OSError):
                respaldo = self.ruta_ajustes.with_suffix(".json.corrupto")
                try:
                    self.ruta_ajustes.replace(respaldo)
                except OSError:
                    pass

        colores = dict(COLORES_PERSONALIZADOS_BASE)
        colores_leidos = datos.get("colores_personalizados")
        if isinstance(colores_leidos, dict):
            for clave, valor in colores_leidos.items():
                if isinstance(clave, str) and isinstance(valor, str) and valor.strip():
                    colores[clave] = valor.strip()
        datos["colores_personalizados"] = colores

        divisores_leidos = datos.get("proporciones_divisores")
        if not isinstance(divisores_leidos, dict):
            datos["proporciones_divisores"] = {}

        cache_leida = datos.get("cache_tasas_mundiales")
        if not isinstance(cache_leida, dict):
            datos["cache_tasas_mundiales"] = {}

        datos["monedas_visor_superior"] = self._normalizar_visor_monedas(
            datos.get("monedas_visor_superior")
        )
        if str(datos.get("atajo_dictar_voz", "")).strip().lower() == "ctrl+alt+v":
            datos["atajo_dictar_voz"] = "Ctrl+Alt+M"

        return datos

    @staticmethod
    def _normalizar_visor_monedas(valor: Any) -> list[str]:
        resultado: list[str] = []
        if isinstance(valor, (list, tuple)):
            for elemento in valor:
                codigo = str(elemento or "").strip().upper()
                if codigo and codigo not in resultado:
                    resultado.append(codigo)
                if len(resultado) == 3:
                    return resultado
        for respaldo in MONEDAS_VISOR_POR_DEFECTO:
            if respaldo not in resultado:
                resultado.append(respaldo)
            if len(resultado) == 3:
                break
        return resultado

    def guardar(self) -> None:
        self.ruta_ajustes.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor, ruta_temporal = tempfile.mkstemp(
            prefix="ajustes-",
            suffix=".tmp",
            dir=str(self.ruta_ajustes.parent),
        )
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
                json.dump(self._datos, archivo, ensure_ascii=False, indent=2)
                archivo.write("\n")
                archivo.flush()
                os.fsync(archivo.fileno())
            os.replace(ruta_temporal, self.ruta_ajustes)
            try:
                descriptor_dir = os.open(str(self.ruta_ajustes.parent), os.O_RDONLY)
            except OSError:
                descriptor_dir = -1
            if descriptor_dir >= 0:
                try:
                    os.fsync(descriptor_dir)
                except OSError:
                    pass
                finally:
                    os.close(descriptor_dir)
        finally:
            if os.path.exists(ruta_temporal):
                try:
                    os.unlink(ruta_temporal)
                except OSError:
                    pass

    def obtener_valor(self, clave: str, por_defecto: Any = None) -> Any:
        return self._datos.get(clave, por_defecto)

    def guardar_valor(self, clave: str, valor: Any) -> None:
        if self._datos.get(clave) == valor:
            return
        self._datos[clave] = valor
        self.guardar()

    def guardar_bloque(self, datos: dict[str, Any]) -> None:
        hubo_cambio = False
        for clave, valor in datos.items():
            if self._datos.get(clave) != valor:
                self._datos[clave] = valor
                hubo_cambio = True
        if hubo_cambio:
            self.guardar()

    @property
    def idioma(self) -> str:
        valor = str(self._datos.get("idioma", "sistema")).strip().lower()
        return valor if valor in IDIOMAS_VALIDOS else "sistema"

    @idioma.setter
    def idioma(self, nuevo_idioma: str) -> None:
        idioma = str(nuevo_idioma).strip().lower()
        self.guardar_valor("idioma", idioma if idioma in IDIOMAS_VALIDOS else "sistema")

    @property
    def tema(self) -> str:
        valor = str(self._datos.get("tema", "sistema")).strip().lower()
        return valor if valor in TEMAS_VALIDOS else "sistema"

    @tema.setter
    def tema(self, nuevo_tema: str) -> None:
        tema = str(nuevo_tema).strip().lower()
        self.guardar_valor("tema", tema if tema in TEMAS_VALIDOS else "sistema")

    @property
    def filtro_ambito(self) -> str:
        valor = str(self._datos.get("filtro_ambito", "todo")).strip().lower()
        return valor if valor in ("todo", "personal", "negocio") else "todo"

    @filtro_ambito.setter
    def filtro_ambito(self, nuevo_ambito: str) -> None:
        ambito = str(nuevo_ambito).strip().lower()
        self.guardar_valor("filtro_ambito", ambito if ambito in ("todo", "personal", "negocio") else "todo")

    @property
    def nombre_hogar(self) -> str:
        texto = str(self._datos.get("nombre_hogar", "Mi hogar")).strip()
        return texto or "Mi hogar"

    @nombre_hogar.setter
    def nombre_hogar(self, valor: str) -> None:
        limpio = str(valor).strip() or "Mi hogar"
        self.guardar_valor("nombre_hogar", limpio)

    @property
    def mostrar_widget_al_iniciar(self) -> bool:
        return not bool(self._datos.get("modo_oculto", False))

    @mostrar_widget_al_iniciar.setter
    def mostrar_widget_al_iniciar(self, visible: bool) -> None:
        self.guardar_valor("modo_oculto", not bool(visible))

    @property
    def modo_oculto(self) -> bool:
        return bool(self._datos.get("modo_oculto", False))

    @modo_oculto.setter
    def modo_oculto(self, valor: bool) -> None:
        self.guardar_valor("modo_oculto", bool(valor))

    @property
    def mostrar_bandeja(self) -> bool:
        return bool(self._datos.get("mostrar_bandeja", True))

    @mostrar_bandeja.setter
    def mostrar_bandeja(self, valor: bool) -> None:
        self.guardar_valor("mostrar_bandeja", bool(valor))

    @property
    def inicio_automatico(self) -> bool:
        return bool(self._datos.get("inicio_automatico", False))

    @inicio_automatico.setter
    def inicio_automatico(self, valor: bool) -> None:
        self.guardar_valor("inicio_automatico", bool(valor))

    @property
    def ancho_widget(self) -> int:
        return max(260, int(self._datos.get("ancho_widget", 380) or 380))

    @ancho_widget.setter
    def ancho_widget(self, valor: int) -> None:
        self.guardar_valor("ancho_widget", max(260, int(valor)))

    @property
    def ancho_widget_expandido(self) -> int:
        return max(self.ancho_widget + 180, int(self._datos.get("ancho_widget_expandido", 740) or 740))

    @ancho_widget_expandido.setter
    def ancho_widget_expandido(self, valor: int) -> None:
        self.guardar_valor("ancho_widget_expandido", max(self.ancho_widget + 180, int(valor)))

    @property
    def alto_widget(self) -> int:
        return max(240, int(self._datos.get("alto_widget", 360) or 360))

    @alto_widget.setter
    def alto_widget(self, valor: int) -> None:
        self.guardar_valor("alto_widget", max(240, int(valor)))

    @property
    def pos_x_widget(self) -> int | None:
        valor = self._datos.get("pos_x_widget")
        return int(valor) if valor is not None else None

    @property
    def pos_y_widget(self) -> int | None:
        valor = self._datos.get("pos_y_widget")
        return int(valor) if valor is not None else None

    def guardar_geometria_widget(self, ancho: int, alto: int, x: int | None, y: int | None) -> None:
        nuevo_ancho = max(260, int(ancho))
        nuevo_alto = max(240, int(alto))
        nueva_x = int(x) if x is not None else None
        nueva_y = int(y) if y is not None else None

        # Wayland suele reportar (0, 0) para ventanas de nivel superior sin posición real.
        if _es_sesion_wayland() and nueva_x == 0 and nueva_y == 0:
            nueva_x = self.pos_x_widget
            nueva_y = self.pos_y_widget

        if (
            self._datos.get("ancho_widget") == nuevo_ancho
            and self._datos.get("alto_widget") == nuevo_alto
            and self._datos.get("pos_x_widget") == nueva_x
            and self._datos.get("pos_y_widget") == nueva_y
        ):
            return

        self._datos["ancho_widget"] = nuevo_ancho
        self._datos["alto_widget"] = nuevo_alto
        self._datos["pos_x_widget"] = nueva_x
        self._datos["pos_y_widget"] = nueva_y
        self.guardar()

    @property
    def transparencia_widget(self) -> bool:
        return bool(self._datos.get("transparencia_widget", True))

    @transparencia_widget.setter
    def transparencia_widget(self, valor: bool) -> None:
        self.guardar_valor("transparencia_widget", bool(valor))

    @property
    def opacidad_widget(self) -> int:
        try:
            valor = int(self._datos.get("opacidad_widget", 28))
        except (TypeError, ValueError):
            valor = 28
        return max(5, min(valor, 100))

    @opacidad_widget.setter
    def opacidad_widget(self, valor: int) -> None:
        self.guardar_valor("opacidad_widget", max(5, min(int(valor), 100)))

    @property
    def atajo_global_agenda(self) -> str:
        texto = str(self._datos.get("atajo_global_agenda", "Ctrl+Alt+A")).strip()
        return texto or "Ctrl+Alt+A"

    @atajo_global_agenda.setter
    def atajo_global_agenda(self, valor: str) -> None:
        limpio = str(valor).strip() or "Ctrl+Alt+A"
        self.guardar_valor("atajo_global_agenda", limpio)

    @property
    def atajo_traer_frente(self) -> str:
        texto = str(self._datos.get("atajo_traer_frente", "Ctrl+Alt+S")).strip()
        return texto or "Ctrl+Alt+S"

    @atajo_traer_frente.setter
    def atajo_traer_frente(self, valor: str) -> None:
        limpio = str(valor).strip() or "Ctrl+Alt+S"
        self.guardar_valor("atajo_traer_frente", limpio)

    @property
    def atajo_enviar_fondo(self) -> str:
        texto = str(self._datos.get("atajo_enviar_fondo", "Ctrl+Alt+F")).strip()
        return texto or "Ctrl+Alt+F"

    @atajo_enviar_fondo.setter
    def atajo_enviar_fondo(self, valor: str) -> None:
        limpio = str(valor).strip() or "Ctrl+Alt+F"
        self.guardar_valor("atajo_enviar_fondo", limpio)

    @property
    def atajo_repliegue(self) -> str:
        texto = str(self._datos.get("atajo_repliegue", "Esc")).strip()
        return texto or "Esc"

    @atajo_repliegue.setter
    def atajo_repliegue(self, valor: str) -> None:
        limpio = str(valor).strip() or "Esc"
        self.guardar_valor("atajo_repliegue", limpio)

    @property
    def atajo_calculadora(self) -> str:
        texto = str(self._datos.get("atajo_calculadora", "Ctrl+Alt+C")).strip()
        return texto or "Ctrl+Alt+C"

    @atajo_calculadora.setter
    def atajo_calculadora(self, valor: str) -> None:
        limpio = str(valor).strip() or "Ctrl+Alt+C"
        self.guardar_valor("atajo_calculadora", limpio)

    @property
    def rango_itinerario(self) -> tuple[int, int]:
        try:
            inicio = int(self._datos.get("itinerario_hora_inicio", 0))
        except (TypeError, ValueError):
            inicio = 0
        try:
            fin = int(self._datos.get("itinerario_hora_fin", 23))
        except (TypeError, ValueError):
            fin = 23
        inicio = max(0, min(inicio, 23))
        fin = max(inicio, min(fin, 23))
        return inicio, fin

    @property
    def etiqueta_ambito_negocio(self) -> str:
        texto = str(self._datos.get("etiqueta_ambito_negocio", "Negocio")).strip()
        return texto if texto in ("Negocio", "Empresa") else "Negocio"

    @etiqueta_ambito_negocio.setter
    def etiqueta_ambito_negocio(self, valor: str) -> None:
        texto = str(valor).strip()
        self.guardar_valor("etiqueta_ambito_negocio", texto if texto in ("Negocio", "Empresa") else "Negocio")

    @property
    def perfil_personal_nombre(self) -> str:
        return str(self._datos.get("perfil_personal_nombre", "")).strip()

    @perfil_personal_nombre.setter
    def perfil_personal_nombre(self, valor: str) -> None:
        self.guardar_valor("perfil_personal_nombre", str(valor or "").strip())

    @property
    def perfil_personal_identificacion(self) -> str:
        return str(self._datos.get("perfil_personal_identificacion", "")).strip()

    @perfil_personal_identificacion.setter
    def perfil_personal_identificacion(self, valor: str) -> None:
        self.guardar_valor("perfil_personal_identificacion", str(valor or "").strip())

    @property
    def perfil_personal_contacto(self) -> str:
        return str(self._datos.get("perfil_personal_contacto", "")).strip()

    @perfil_personal_contacto.setter
    def perfil_personal_contacto(self, valor: str) -> None:
        self.guardar_valor("perfil_personal_contacto", str(valor or "").strip())

    @property
    def perfil_personal_imagen(self) -> str:
        return str(self._datos.get("perfil_personal_imagen", "")).strip()

    @perfil_personal_imagen.setter
    def perfil_personal_imagen(self, valor: str) -> None:
        self.guardar_valor("perfil_personal_imagen", str(valor or "").strip())

    @property
    def perfil_negocio_nombre(self) -> str:
        return str(self._datos.get("perfil_negocio_nombre", "")).strip()

    @perfil_negocio_nombre.setter
    def perfil_negocio_nombre(self, valor: str) -> None:
        self.guardar_valor("perfil_negocio_nombre", str(valor or "").strip())

    @property
    def perfil_negocio_identificacion(self) -> str:
        return str(self._datos.get("perfil_negocio_identificacion", "")).strip()

    @perfil_negocio_identificacion.setter
    def perfil_negocio_identificacion(self, valor: str) -> None:
        self.guardar_valor("perfil_negocio_identificacion", str(valor or "").strip())

    @property
    def perfil_negocio_contacto(self) -> str:
        return str(self._datos.get("perfil_negocio_contacto", "")).strip()

    @perfil_negocio_contacto.setter
    def perfil_negocio_contacto(self, valor: str) -> None:
        self.guardar_valor("perfil_negocio_contacto", str(valor or "").strip())

    @property
    def perfil_negocio_imagen(self) -> str:
        return str(self._datos.get("perfil_negocio_imagen", "")).strip()

    @perfil_negocio_imagen.setter
    def perfil_negocio_imagen(self, valor: str) -> None:
        self.guardar_valor("perfil_negocio_imagen", str(valor or "").strip())

    def obtener_datos_perfil(self, ambito: str | None) -> dict[str, str]:
        es_negocio = str(ambito or "").strip().lower() == "negocio"
        if es_negocio:
            nombre_propio = self.perfil_negocio_nombre
            ruta_img = self.perfil_negocio_imagen
            return {
                "ambito": "negocio",
                "etiqueta_ambito": self.etiqueta_ambito_negocio,
                "nombre": nombre_propio or self.etiqueta_ambito_negocio,
                "nombre_propio": nombre_propio,
                "identificacion": self.perfil_negocio_identificacion,
                "contacto": self.perfil_negocio_contacto,
                "direccion": self.perfil_negocio_direccion,
                "ruta_imagen": ruta_img,
                "imagen": ruta_img,
            }
        nombre_propio = self.perfil_personal_nombre
        ruta_img = self.perfil_personal_imagen
        return {
            "ambito": "personal",
            "etiqueta_ambito": "Personal",
            "nombre": nombre_propio or self.nombre_hogar,
            "nombre_propio": nombre_propio,
            "identificacion": self.perfil_personal_identificacion,
            "contacto": self.perfil_personal_contacto,
            "direccion": self.perfil_personal_direccion,
            "ruta_imagen": ruta_img,
            "imagen": ruta_img,
        }

    @property
    def perfil_personal_direccion(self) -> str:
        return str(self._datos.get("perfil_personal_direccion", "")).strip()

    @perfil_personal_direccion.setter
    def perfil_personal_direccion(self, valor: str) -> None:
        self.guardar_valor("perfil_personal_direccion", str(valor).strip())

    @property
    def perfil_negocio_direccion(self) -> str:
        return str(self._datos.get("perfil_negocio_direccion", "")).strip()

    @perfil_negocio_direccion.setter
    def perfil_negocio_direccion(self, valor: str) -> None:
        self.guardar_valor("perfil_negocio_direccion", str(valor).strip())

    @property
    def ambitos_activos(self) -> str:
        valor = str(self._datos.get("ambitos_activos", "personal_negocio")).strip().lower()
        return valor if valor in ETIQUETAS_AMBITO_VALIDAS else "personal_negocio"

    @ambitos_activos.setter
    def ambitos_activos(self, valor: str) -> None:
        limpio = str(valor).strip().lower()
        self.guardar_valor("ambitos_activos", limpio if limpio in ETIQUETAS_AMBITO_VALIDAS else "personal_negocio")

    @property
    def moneda_personal(self) -> str:
        return str(self._datos.get("moneda_personal", "USD")).strip().upper()

    @moneda_personal.setter
    def moneda_personal(self, codigo: str) -> None:
        self.guardar_valor("moneda_personal", str(codigo).strip().upper())

    @property
    def moneda_negocio(self) -> str:
        return str(self._datos.get("moneda_negocio", "USD")).strip().upper()

    @moneda_negocio.setter
    def moneda_negocio(self, codigo: str) -> None:
        self.guardar_valor("moneda_negocio", str(codigo).strip().upper())

    def obtener_moneda_base_ambito(self, ambito: str | None = None) -> str:
        if str(ambito or "").strip().lower() == "negocio":
            return self.moneda_negocio
        return self.moneda_personal

    @property
    def moneda_base_visor(self) -> str:
        texto = str(self._datos.get("moneda_base_visor", "")).strip().upper()
        return texto or self.moneda_personal

    @moneda_base_visor.setter
    def moneda_base_visor(self, codigo: str) -> None:
        self.guardar_valor("moneda_base_visor", str(codigo or "").strip().upper())

    @property
    def impuesto_predeterminado(self) -> str:
        return str(self._datos.get("impuesto_predeterminado", "16.00")).strip() or "0.00"

    @impuesto_predeterminado.setter
    def impuesto_predeterminado(self, valor: str) -> None:
        self.guardar_valor("impuesto_predeterminado", str(valor).strip() or "0.00")

    @property
    def alerta_inventario_minimo(self) -> str:
        return str(self._datos.get("alerta_inventario_minimo", "5.00")).strip() or "0.00"

    @alerta_inventario_minimo.setter
    def alerta_inventario_minimo(self, valor: str) -> None:
        self.guardar_valor("alerta_inventario_minimo", str(valor).strip() or "0.00")

    @property
    def mes_inicio_ejercicio(self) -> int:
        try:
            valor = int(self._datos.get("mes_inicio_ejercicio", 1))
        except (TypeError, ValueError):
            valor = 1
        return max(1, min(valor, 12))

    @mes_inicio_ejercicio.setter
    def mes_inicio_ejercicio(self, valor: int) -> None:
        self.guardar_valor("mes_inicio_ejercicio", max(1, min(int(valor), 12)))

    @property
    def territorio(self) -> str:
        return str(self._datos.get("territorio", "")).strip().upper()

    @territorio.setter
    def territorio(self, valor: str) -> None:
        self.guardar_valor("territorio", str(valor).strip().upper())

    @property
    def permiso_internet(self) -> bool:
        return bool(self._datos.get("permiso_internet", False))

    @permiso_internet.setter
    def permiso_internet(self, valor: bool) -> None:
        self.guardar_valor("permiso_internet", bool(valor))

    @property
    def url_tasas(self) -> str:
        return str(self._datos.get("url_tasas", "")).strip()

    @url_tasas.setter
    def url_tasas(self, valor: str) -> None:
        self.guardar_valor("url_tasas", str(valor).strip())

    @property
    def portal_tasas_cripto(self) -> str:
        valor = str(self._datos.get("portal_tasas_cripto", "cripto_global")).strip().lower()
        return valor if valor in PORTALES_CRIPTO_VALIDOS else "cripto_global"

    @portal_tasas_cripto.setter
    def portal_tasas_cripto(self, valor: str) -> None:
        limpio = str(valor).strip().lower()
        self.guardar_valor(
            "portal_tasas_cripto",
            limpio if limpio in PORTALES_CRIPTO_VALIDOS else "cripto_global",
        )

    @property
    def url_tasas_cripto(self) -> str:
        return str(self._datos.get("url_tasas_cripto", "")).strip()

    @url_tasas_cripto.setter
    def url_tasas_cripto(self, valor: str) -> None:
        self.guardar_valor("url_tasas_cripto", str(valor).strip())

    @property
    def decimales_monto(self) -> int:
        try:
            valor = int(self._datos.get("decimales_monto", 2))
        except (TypeError, ValueError):
            valor = 2
        return max(0, min(valor, 6))

    @decimales_monto.setter
    def decimales_monto(self, valor: int) -> None:
        self.guardar_valor("decimales_monto", max(0, min(int(valor), 6)))

    @property
    def portal_tasas(self) -> str:
        valor = str(self._datos.get("portal_tasas", "global_cripto")).strip().lower()
        return valor if valor in PORTALES_TASAS_VALIDOS else "global_cripto"

    @portal_tasas.setter
    def portal_tasas(self, valor: str) -> None:
        limpio = str(valor).strip().lower()
        self.guardar_valor(
            "portal_tasas",
            limpio if limpio in PORTALES_TASAS_VALIDOS else "global_cripto",
        )

    @property
    def monedas_visor_superior(self) -> list[str]:
        return self._normalizar_visor_monedas(self._datos.get("monedas_visor_superior"))

    @monedas_visor_superior.setter
    def monedas_visor_superior(self, codigos: list[str] | tuple[str, ...]) -> None:
        self.guardar_valor("monedas_visor_superior", self._normalizar_visor_monedas(codigos))

    @property
    def cache_tasas_mundiales(self) -> dict[str, str]:
        crudo = self._datos.get("cache_tasas_mundiales")
        if not isinstance(crudo, dict):
            return {}
        return {
            str(clave).strip().upper(): str(valor).strip()
            for clave, valor in crudo.items()
            if str(clave).strip() and str(valor).strip()
        }

    @cache_tasas_mundiales.setter
    def cache_tasas_mundiales(self, tasas: dict[str, object]) -> None:
        limpio = {
            str(clave).strip().upper(): str(valor).strip()
            for clave, valor in tasas.items()
            if str(clave).strip() and str(valor).strip()
        }
        self.guardar_valor("cache_tasas_mundiales", limpio)

    @property
    def fecha_actualizacion_tasas(self) -> str:
        return str(self._datos.get("fecha_actualizacion_tasas", "")).strip()

    @fecha_actualizacion_tasas.setter
    def fecha_actualizacion_tasas(self, valor: str) -> None:
        self.guardar_valor("fecha_actualizacion_tasas", str(valor).strip())

    @property
    def frecuencia_tasas(self) -> str:
        valor = str(self._datos.get("frecuencia_tasas", "manual")).strip().lower()
        return valor if valor in FRECUENCIAS_TASA_VALIDAS else "manual"

    @frecuencia_tasas.setter
    def frecuencia_tasas(self, valor: str) -> None:
        limpio = str(valor).strip().lower()
        self.guardar_valor("frecuencia_tasas", limpio if limpio in FRECUENCIAS_TASA_VALIDAS else "manual")

    @property
    def url_motor_ia(self) -> str:
        return str(self._datos.get("url_motor_ia", "")).strip()

    @url_motor_ia.setter
    def url_motor_ia(self, valor: str) -> None:
        self.guardar_valor("url_motor_ia", str(valor).strip())

    @property
    def modelo_ia(self) -> str:
        return str(self._datos.get("modelo_ia", "")).strip()

    @modelo_ia.setter
    def modelo_ia(self, valor: str) -> None:
        self.guardar_valor("modelo_ia", str(valor).strip())

    @property
    def permiso_ia_analisis(self) -> bool:
        return bool(self._datos.get("permiso_ia_analisis", False))

    @permiso_ia_analisis.setter
    def permiso_ia_analisis(self, valor: bool) -> None:
        self.guardar_valor("permiso_ia_analisis", bool(valor))

    @property
    def permiso_ia_agenda(self) -> bool:
        return bool(self._datos.get("permiso_ia_agenda", False))

    @permiso_ia_agenda.setter
    def permiso_ia_agenda(self, valor: bool) -> None:
        self.guardar_valor("permiso_ia_agenda", bool(valor))

    @property
    def permiso_ia_notificaciones(self) -> bool:
        return bool(self._datos.get("permiso_ia_notificaciones", False))

    @permiso_ia_notificaciones.setter
    def permiso_ia_notificaciones(self, valor: bool) -> None:
        self.guardar_valor("permiso_ia_notificaciones", bool(valor))

    @property
    def minutos_bloqueo_inactividad(self) -> int:
        try:
            valor = int(self._datos.get("minutos_bloqueo_inactividad", 0))
        except (TypeError, ValueError):
            valor = 0
        return max(0, valor)

    @minutos_bloqueo_inactividad.setter
    def minutos_bloqueo_inactividad(self, valor: int) -> None:
        self.guardar_valor("minutos_bloqueo_inactividad", max(0, int(valor)))

    @property
    def doc_plantilla_predeterminada(self) -> int:
        try:
            valor = int(self._datos.get("doc_plantilla_predeterminada", 1))
        except (TypeError, ValueError):
            valor = 1
        return max(1, min(valor, 5))

    @doc_plantilla_predeterminada.setter
    def doc_plantilla_predeterminada(self, valor: int) -> None:
        self.guardar_valor("doc_plantilla_predeterminada", max(1, min(int(valor), 5)))

    @property
    def doc_tamano_papel(self) -> str:
        valido = ("CARTA", "A4", "OFICIO", "MEDIA_CARTA", "A5", "TERMICO_80", "TERMICO_58")
        valor = str(self._datos.get("doc_tamano_papel", "CARTA")).strip().upper()
        return valor if valor in valido else "CARTA"

    @doc_tamano_papel.setter
    def doc_tamano_papel(self, valor: str) -> None:
        valido = ("CARTA", "A4", "OFICIO", "MEDIA_CARTA", "A5", "TERMICO_80", "TERMICO_58")
        limpio = str(valor).strip().upper()
        self.guardar_valor("doc_tamano_papel", limpio if limpio in valido else "CARTA")

    @property
    def doc_color_primario(self) -> str:
        return str(self._datos.get("doc_color_primario", "")).strip()

    @doc_color_primario.setter
    def doc_color_primario(self, valor: str) -> None:
        self.guardar_valor("doc_color_primario", str(valor).strip())

    @property
    def doc_moneda_secundaria(self) -> str:
        return str(self._datos.get("doc_moneda_secundaria", "")).strip().upper()

    @doc_moneda_secundaria.setter
    def doc_moneda_secundaria(self, valor: str) -> None:
        self.guardar_valor("doc_moneda_secundaria", str(valor).strip().upper())

    @property
    def doc_notas_pie(self) -> str:
        return str(self._datos.get("doc_notas_pie", "")).strip()

    @doc_notas_pie.setter
    def doc_notas_pie(self, valor: str) -> None:
        self.guardar_valor("doc_notas_pie", str(valor).strip())

    @property
    def voz_habilitada(self) -> bool:
        return bool(self._datos.get("voz_habilitada", False))

    @voz_habilitada.setter
    def voz_habilitada(self, valor: bool) -> None:
        self.guardar_valor("voz_habilitada", bool(valor))

    @property
    def voz_dictado_habilitado(self) -> bool:
        return bool(self._datos.get("voz_dictado_habilitado", False))

    @voz_dictado_habilitado.setter
    def voz_dictado_habilitado(self, valor: bool) -> None:
        self.guardar_valor("voz_dictado_habilitado", bool(valor))

    @property
    def atajo_dictar_voz(self) -> str:
        texto = str(self._datos.get("atajo_dictar_voz", "Ctrl+Alt+M")).strip()
        return texto or "Ctrl+Alt+M"

    @atajo_dictar_voz.setter
    def atajo_dictar_voz(self, valor: str) -> None:
        self.guardar_valor("atajo_dictar_voz", str(valor).strip() or "Ctrl+Alt+M")

    @property
    def voz_confirmacion_hablada(self) -> bool:
        return bool(self._datos.get("voz_confirmacion_hablada", False))

    @voz_confirmacion_hablada.setter
    def voz_confirmacion_hablada(self, valor: bool) -> None:
        self.guardar_valor("voz_confirmacion_hablada", bool(valor))

    @property
    def voz_alertas_proactivas(self) -> bool:
        return bool(self._datos.get("voz_alertas_proactivas", False))

    @voz_alertas_proactivas.setter
    def voz_alertas_proactivas(self, valor: bool) -> None:
        self.guardar_valor("voz_alertas_proactivas", bool(valor))

    @property
    def voz_minutos_anticipacion(self) -> int:
        try:
            valor = int(self._datos.get("voz_minutos_anticipacion", 10))
        except (TypeError, ValueError):
            valor = 10
        return max(1, min(valor, 120))

    @voz_minutos_anticipacion.setter
    def voz_minutos_anticipacion(self, valor: int) -> None:
        self.guardar_valor("voz_minutos_anticipacion", max(1, min(int(valor), 120)))

    @property
    def voz_horario_silencioso_activo(self) -> bool:
        return bool(self._datos.get("voz_horario_silencioso_activo", True))

    @voz_horario_silencioso_activo.setter
    def voz_horario_silencioso_activo(self, valor: bool) -> None:
        self.guardar_valor("voz_horario_silencioso_activo", bool(valor))

    @property
    def voz_silencio_inicio(self) -> str:
        return str(self._datos.get("voz_silencio_inicio", "21:00")).strip() or "21:00"

    @voz_silencio_inicio.setter
    def voz_silencio_inicio(self, valor: str) -> None:
        self.guardar_valor("voz_silencio_inicio", str(valor).strip() or "21:00")

    @property
    def voz_silencio_fin(self) -> str:
        return str(self._datos.get("voz_silencio_fin", "07:30")).strip() or "07:30"

    @voz_silencio_fin.setter
    def voz_silencio_fin(self, valor: str) -> None:
        self.guardar_valor("voz_silencio_fin", str(valor).strip() or "07:30")

    @property
    def voz_silenciada_temporal(self) -> bool:
        return bool(self._datos.get("voz_silenciada_temporal", False))

    @voz_silenciada_temporal.setter
    def voz_silenciada_temporal(self, valor: bool) -> None:
        self.guardar_valor("voz_silenciada_temporal", bool(valor))

    @property
    def voz_motor_tts(self) -> str:
        valor = str(self._datos.get("voz_motor_tts", "qt_nativo")).strip().lower()
        return valor if valor in ("qt_nativo", "cli_local") else "qt_nativo"

    @voz_motor_tts.setter
    def voz_motor_tts(self, valor: str) -> None:
        limpio = str(valor).strip().lower()
        self.guardar_valor("voz_motor_tts", limpio if limpio in ("qt_nativo", "cli_local") else "qt_nativo")

    @property
    def voz_ruta_binario_tts(self) -> str:
        return str(self._datos.get("voz_ruta_binario_tts", "")).strip()

    @voz_ruta_binario_tts.setter
    def voz_ruta_binario_tts(self, valor: str) -> None:
        self.guardar_valor("voz_ruta_binario_tts", str(valor).strip())

    @property
    def voz_motor_stt(self) -> str:
        valor = str(self._datos.get("voz_motor_stt", "cli_local")).strip().lower()
        return valor if valor in ("cli_local", "http_remoto") else "cli_local"

    @voz_motor_stt.setter
    def voz_motor_stt(self, valor: str) -> None:
        limpio = str(valor).strip().lower()
        self.guardar_valor("voz_motor_stt", limpio if limpio in ("cli_local", "http_remoto") else "cli_local")

    @property
    def voz_ruta_binario_stt(self) -> str:
        return str(self._datos.get("voz_ruta_binario_stt", "")).strip()

    @voz_ruta_binario_stt.setter
    def voz_ruta_binario_stt(self, valor: str) -> None:
        self.guardar_valor("voz_ruta_binario_stt", str(valor).strip())

    @property
    def voz_argumentos_stt(self) -> str:
        return str(self._datos.get("voz_argumentos_stt", "")).strip()

    @voz_argumentos_stt.setter
    def voz_argumentos_stt(self, valor: str) -> None:
        self.guardar_valor("voz_argumentos_stt", str(valor).strip())

    @property
    def voz_url_stt_http(self) -> str:
        return str(self._datos.get("voz_url_stt_http", "")).strip()

    @voz_url_stt_http.setter
    def voz_url_stt_http(self, valor: str) -> None:
        self.guardar_valor("voz_url_stt_http", str(valor).strip())

    @property
    def comprobar_actualizaciones(self) -> bool:
        return bool(self._datos.get("comprobar_actualizaciones", True))

    @comprobar_actualizaciones.setter
    def comprobar_actualizaciones(self, valor: bool) -> None:
        self.guardar_valor("comprobar_actualizaciones", bool(valor))

    @property
    def version_actualizacion_descartada(self) -> str:
        return str(self._datos.get("version_actualizacion_descartada", "")).strip()

    @version_actualizacion_descartada.setter
    def version_actualizacion_descartada(self, valor: str) -> None:
        self.guardar_valor("version_actualizacion_descartada", str(valor).strip())

    @property
    def url_api_actualizaciones(self) -> str:
        return str(self._datos.get("url_api_actualizaciones", "")).strip()

    @url_api_actualizaciones.setter
    def url_api_actualizaciones(self, valor: str) -> None:
        self.guardar_valor("url_api_actualizaciones", str(valor).strip())

    @property
    def web_seo_habilitado(self) -> bool:
        return bool(self._datos.get("web_seo_habilitado", False))

    @web_seo_habilitado.setter
    def web_seo_habilitado(self, valor: bool) -> None:
        self.guardar_valor("web_seo_habilitado", bool(valor))

    @property
    def web_seo_intervalo_minutos(self) -> int:
        try:
            valor = int(self._datos.get("web_seo_intervalo_minutos", 5))
        except (TypeError, ValueError):
            valor = 5
        return max(1, min(valor, 1440))

    @web_seo_intervalo_minutos.setter
    def web_seo_intervalo_minutos(self, valor: int) -> None:
        self.guardar_valor("web_seo_intervalo_minutos", max(1, min(int(valor), 1440)))

    def obtener_preferencia_plantilla(self, ambito: str, tipo_documento: str) -> dict[str, Any]:
        amb = "negocio" if str(ambito or "").strip().lower() == "negocio" else "personal"
        tipo = str(tipo_documento or "factura").strip().lower()
        clave = f"{amb}:{tipo}"
        mapa = self._datos.get("preferencias_plantillas_doc")
        guardado = mapa.get(clave, {}) if isinstance(mapa, dict) else {}
        if not isinstance(guardado, dict):
            guardado = {}
        seleccion = str(guardado.get("seleccion") or self.doc_plantilla_predeterminada).strip()
        tamano = str(guardado.get("tamano_papel") or self.doc_tamano_papel).strip().upper()
        tamanos_ok = ("CARTA", "A4", "OFICIO", "MEDIA_CARTA", "A5", "TERMICO_80", "TERMICO_58")
        return {
            "seleccion": seleccion or "1",
            "tamano_papel": tamano if tamano in tamanos_ok else "CARTA",
            "color_primario": str(guardado.get("color_primario", self.doc_color_primario)).strip(),
            "color_secundario": str(guardado.get("color_secundario", "")).strip(),
            "notas_pie": str(guardado.get("notas_pie", self.doc_notas_pie)).strip(),
            "mostrar_precios": bool(guardado.get("mostrar_precios", True)),
        }

    def guardar_preferencia_plantilla(
        self,
        ambito: str,
        tipo_documento: str,
        preferencia: dict[str, Any],
    ) -> None:
        amb = "negocio" if str(ambito or "").strip().lower() == "negocio" else "personal"
        tipo = str(tipo_documento or "factura").strip().lower()
        clave = f"{amb}:{tipo}"
        mapa = self._datos.get("preferencias_plantillas_doc")
        nuevo_mapa = dict(mapa) if isinstance(mapa, dict) else {}
        tamanos_ok = ("CARTA", "A4", "OFICIO", "MEDIA_CARTA", "A5", "TERMICO_80", "TERMICO_58")
        tamano = str(preferencia.get("tamano_papel", "CARTA")).strip().upper()
        nuevo_mapa[clave] = {
            "seleccion": str(preferencia.get("seleccion", "1")).strip() or "1",
            "tamano_papel": tamano if tamano in tamanos_ok else "CARTA",
            "color_primario": str(preferencia.get("color_primario", "")).strip(),
            "color_secundario": str(preferencia.get("color_secundario", "")).strip(),
            "notas_pie": str(preferencia.get("notas_pie", "")).strip(),
            "mostrar_precios": bool(preferencia.get("mostrar_precios", True)),
        }
        self.guardar_valor("preferencias_plantillas_doc", nuevo_mapa)

    @property
    def colores_personalizados(self) -> dict[str, str]:
        colores = dict(COLORES_PERSONALIZADOS_BASE)
        actuales = self._datos.get("colores_personalizados")
        if isinstance(actuales, dict):
            for clave, valor in actuales.items():
                if isinstance(clave, str) and isinstance(valor, str) and valor.strip():
                    colores[clave] = valor.strip()
        return colores

    @colores_personalizados.setter
    def colores_personalizados(self, nuevos_colores: dict[str, str]) -> None:
        colores = self.colores_personalizados
        for clave, valor in nuevos_colores.items():
            if isinstance(clave, str) and isinstance(valor, str) and valor.strip():
                colores[clave] = valor.strip()
        self.guardar_valor("colores_personalizados", colores)

    def obtener_tamanos_divisor(self, nombre: str) -> list[int] | None:
        divisores = self._datos.get("proporciones_divisores")
        if not isinstance(divisores, dict):
            return None
        valores = divisores.get(nombre)
        if not isinstance(valores, list) or len(valores) < 2:
            return None
        tamanos: list[int] = []
        for item in valores:
            try:
                entero = int(item)
            except (TypeError, ValueError):
                return None
            if entero <= 0:
                return None
            tamanos.append(entero)
        return tamanos

    def guardar_tamanos_divisor(self, nombre: str, tamanos: list[int]) -> None:
        if len(tamanos) < 2:
            return
        limpios = [int(valor) for valor in tamanos]
        if any(valor <= 0 for valor in limpios):
            return
        divisores = self._datos.get("proporciones_divisores")
        if not isinstance(divisores, dict):
            divisores = {}
            self._datos["proporciones_divisores"] = divisores
        if divisores.get(nombre) == limpios:
            return
        divisores[nombre] = limpios
        self.guardar()


__all__ = [
    "COLORES_PERSONALIZADOS_BASE",
    "ETIQUETAS_AMBITO_VALIDAS",
    "FRECUENCIAS_TASA_VALIDAS",
    "GestorAjustes",
    "IDIOMAS_VALIDOS",
    "PORTALES_CRIPTO_VALIDOS",
    "PORTALES_TASAS_VALIDOS",
    "TEMAS_VALIDOS",
    "VALORES_INICIALES",
]
