"""Cliente de integración IA gobernado por 3 permisos independientes y CompuertaRed."""

from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import GestorBaseDatos
from fdc_skema.nucleo.compuerta_red import CompuertaRed
from fdc_skema.nucleo.servicio_agenda import ServicioAgenda, TIPOS_REGISTRO_VALIDOS
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

CLAVE_API_IA_SEGURA = "ia_clave_api"
AMBITOS_AUTORIZADOS = ("personal", "negocio")
CLAVES_ACCION_AGENDA_PERMITIDAS = frozenset(
    {"accion", "tipo_registro", "titulo", "fecha_inicio", "hora_inicio", "hora_fin", "minutos_aviso", "notas"}
)


class ErrorPermisoIA(PermissionError):
    """Indica que la operación solicitada carece del interruptor IA correspondiente."""


class ErrorEsquemaIA(ValueError):
    """Indica que la respuesta JSON del motor IA incumple el esquema estricto."""


@dataclass
class ConfiguracionIA:
    url: str
    modelo: str
    clave_api: str = ""
    permitir_analisis: bool = False
    permitir_agenda: bool = False
    permitir_notificaciones: bool = False

    @classmethod
    def desde_entorno(
        cls,
        gestor_ajustes: GestorAjustes,
        gestor_bd: GestorBaseDatos,
    ) -> "ConfiguracionIA":
        clave_guardada = ""
        if not gestor_bd.tiene_boveda or gestor_bd.boveda_desbloqueada:
            clave_guardada = gestor_bd.obtener_configuracion_segura(CLAVE_API_IA_SEGURA, "")
        return cls(
            url=gestor_ajustes.url_motor_ia,
            modelo=gestor_ajustes.modelo_ia,
            clave_api=clave_guardada,
            permitir_analisis=gestor_ajustes.permiso_ia_analisis,
            permitir_agenda=gestor_ajustes.permiso_ia_agenda,
            permitir_notificaciones=gestor_ajustes.permiso_ia_notificaciones,
        )

    @staticmethod
    def guardar_clave_api_en_boveda(gestor_bd: GestorBaseDatos, clave_api: str) -> None:
        limpia = clave_api.strip()
        if limpia:
            gestor_bd.guardar_configuracion_segura(CLAVE_API_IA_SEGURA, limpia)
        else:
            gestor_bd.eliminar_configuracion_segura(CLAVE_API_IA_SEGURA)


def _validar_hora_opcional(valor: object) -> str:
    texto = str(valor or "").strip()
    if not texto:
        return ""
    partes = texto.split(":")
    if len(partes) != 2 or not (partes[0].isdigit() and partes[1].isdigit()):
        raise ErrorEsquemaIA(f"Hora inválida en acción de agenda: {texto}")
    hh, mm = int(partes[0]), int(partes[1])
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ErrorEsquemaIA(f"Hora fuera de rango en acción de agenda: {texto}")
    return f"{hh:02d}:{mm:02d}"


def _extraer_texto_respuesta(respuesta: dict[str, object]) -> str:
    elecciones = respuesta.get("choices")
    if isinstance(elecciones, list) and elecciones:
        primera = elecciones[0]
        if isinstance(primera, dict):
            mensaje = primera.get("message")
            if isinstance(mensaje, dict) and isinstance(mensaje.get("content"), str):
                return mensaje["content"].strip()
            if isinstance(primera.get("text"), str):
                return str(primera["text"]).strip()

    mensaje = respuesta.get("message")
    if isinstance(mensaje, dict) and isinstance(mensaje.get("content"), str):
        return mensaje["content"].strip()

    if isinstance(respuesta.get("response"), str):
        return str(respuesta["response"]).strip()
    if isinstance(respuesta.get("output_text"), str):
        return str(respuesta["output_text"]).strip()
    return json.dumps(respuesta, ensure_ascii=False)


class ServicioIA:
    """Canal IA aislado que pasa exclusivamente por CompuertaRed y 3 interruptores."""

    def __init__(self, compuerta_red: CompuertaRed) -> None:
        self._compuerta_red = compuerta_red

    def enviar(
        self,
        configuracion: ConfiguracionIA,
        carga: dict[str, object],
    ) -> dict[str, object]:
        if not configuracion.url.strip():
            raise ValueError("Configure la URL del motor IA antes de enviar consultas.")
        datos = json.dumps(carga, ensure_ascii=False).encode("utf-8")
        cabeceras = {"Content-Type": "application/json", "Accept": "application/json"}
        if configuracion.clave_api:
            cabeceras["Authorization"] = f"Bearer {configuracion.clave_api}"
        solicitud = urllib.request.Request(
            configuracion.url.strip(),
            data=datos,
            headers=cabeceras,
            method="POST",
        )
        respuesta = self._compuerta_red.solicitud(solicitud, timeout=20)
        texto = respuesta.decode("utf-8", errors="replace").strip()
        if not texto:
            return {}
        analizado = json.loads(texto, parse_float=Decimal)
        if not isinstance(analizado, dict):
            raise ErrorEsquemaIA("El motor IA no devolvió un objeto JSON válido.")
        return analizado

    def consultar_chat(
        self,
        configuracion: ConfiguracionIA,
        mensaje_sistema: str,
        mensaje_usuario: str,
        forzar_json: bool = False,
    ) -> str:
        carga: dict[str, object] = {
            "model": configuracion.modelo,
            "messages": [
                {"role": "system", "content": mensaje_sistema},
                {"role": "user", "content": mensaje_usuario},
            ],
            "stream": False,
        }
        if forzar_json:
            carga["format"] = "json"
        respuesta = self.enviar(configuracion, carga)
        return _extraer_texto_respuesta(respuesta)

    # ------------------------------------------------------------------
    # Interruptor 1: Análisis financiero con agregados numéricos seguros
    # ------------------------------------------------------------------
    @staticmethod
    def construir_contexto_financiero_seguro(
        servicio_finanzas: ServicioFinanzas,
        anio: int,
        mes: int,
        ambito: str,
    ) -> dict[str, object]:
        ambito_limpio = ambito.strip().lower()
        if ambito_limpio not in AMBITOS_AUTORIZADOS:
            raise ValueError("El ámbito de análisis IA debe ser 'personal' o 'negocio'.")
        tablero = servicio_finanzas.obtener_resumen_tablero(anio, mes, ambito_limpio)
        salud = tablero["salud_financiera"]
        impuestos = tablero["impuestos"]
        serie = tablero["serie_6_meses"]

        return {
            "ambito": ambito_limpio,
            "periodo": f"{anio:04d}-{mes:02d}",
            "moneda_principal": str(tablero["moneda_principal"]),
            "ingresos": str(tablero["ingresos"]),
            "gastos": str(tablero["gastos"]),
            "flujo_neto": str(tablero["ahorro_neto"]),
            "liquidez_cuentas": str(tablero["liquidez_cuentas"]),
            "patrimonio_neto": str(tablero["patrimonio_neto"]),
            "pendientes_cobrar": str(tablero["pendientes_cobrar"]),
            "pendientes_pagar": str(tablero["pendientes_pagar"]),
            "cantidad_pendientes": int(tablero["cantidad_pendientes"]),
            "puntaje_salud": int(salud["puntaje_salud"]),
            "distribucion_porcentual": {
                clave: str(valor) for clave, valor in salud["porcentajes"].items()
            },
            "impuesto_cobrado": str(impuestos["impuesto_cobrado"]),
            "impuesto_pagado": str(impuestos["impuesto_pagado"]),
            "saldo_impuesto": str(impuestos["saldo_impuesto"]),
            "serie_6_meses": [
                {
                    "periodo": f"{item['anio']:04d}-{item['mes']:02d}",
                    "ingresos": str(item["ingresos"]),
                    "gastos": str(item["gastos"]),
                    "balance": str(item["balance"]),
                }
                for item in serie
            ],
        }

    def solicitar_analisis_financiero(
        self,
        configuracion: ConfiguracionIA,
        servicio_finanzas: ServicioFinanzas,
        anio: int,
        mes: int,
        ambito: str,
        consulta: str,
    ) -> str:
        if not configuracion.permitir_analisis:
            raise ErrorPermisoIA(
                "El permiso de análisis financiero por IA está desactivado."
            )
        contexto = self.construir_contexto_financiero_seguro(
            servicio_finanzas, anio, mes, ambito
        )
        sistema = (
            "Eres un analista financiero conciso en español. "
            "Responde únicamente con base en los agregados numéricos entregados. "
            "No solicites ni inventes contraseñas, rutas locales, contactos ni datos personales."
        )
        usuario = (
            f"Resumen numérico autorizado:\n{json.dumps(contexto, ensure_ascii=False)}\n\n"
            f"Pregunta: {consulta.strip()}"
        )
        return self.consultar_chat(configuracion, sistema, usuario, forzar_json=False)

    # ------------------------------------------------------------------
    # Interruptor 2: Control de agenda bajo esquema JSON cerrado
    # ------------------------------------------------------------------
    @staticmethod
    def validar_acciones_agenda_json(
        texto_respuesta: str,
        ambito_autorizado: str,
    ) -> list[dict[str, object]]:
        ambito_limpio = ambito_autorizado.strip().lower()
        if ambito_limpio not in AMBITOS_AUTORIZADOS:
            raise ValueError("El ámbito autorizado debe ser 'personal' o 'negocio'.")
        try:
            crudo = json.loads(texto_respuesta.strip(), parse_float=Decimal)
        except json.JSONDecodeError as error:
            raise ErrorEsquemaIA("La respuesta IA no contiene JSON válido.") from error

        if isinstance(crudo, dict) and set(crudo.keys()) == {"acciones"}:
            lista = crudo["acciones"]
        elif isinstance(crudo, list):
            lista = crudo
        else:
            raise ErrorEsquemaIA(
                "El esquema IA debe ser una lista o un objeto con la única clave 'acciones'."
            )

        if not isinstance(lista, list):
            raise ErrorEsquemaIA("El campo 'acciones' debe ser una lista.")

        validadas: list[dict[str, object]] = []
        for indice, elemento in enumerate(lista, start=1):
            if not isinstance(elemento, dict):
                raise ErrorEsquemaIA(f"La acción #{indice} debe ser un objeto JSON.")
            claves_extra = set(elemento.keys()) - CLAVES_ACCION_AGENDA_PERMITIDAS
            if claves_extra:
                raise ErrorEsquemaIA(
                    f"La acción #{indice} contiene claves no permitidas: {sorted(claves_extra)}"
                )
            if str(elemento.get("accion", "")).strip().lower() != "crear":
                raise ErrorEsquemaIA(
                    f"La acción #{indice} no es válida; solo se permite accion='crear'."
                )
            tipo = str(elemento.get("tipo_registro", "evento")).strip().lower()
            if tipo not in TIPOS_REGISTRO_VALIDOS:
                raise ErrorEsquemaIA(
                    f"La acción #{indice} tiene tipo_registro inválido: {tipo}"
                )
            titulo = str(elemento.get("titulo", "")).strip()
            if not titulo or len(titulo) > 160:
                raise ErrorEsquemaIA(
                    f"La acción #{indice} debe incluir un título no vacío (máx. 160 caracteres)."
                )
            fecha_inicio = str(elemento.get("fecha_inicio", "")).strip()
            try:
                date.fromisoformat(fecha_inicio)
            except ValueError as error:
                raise ErrorEsquemaIA(
                    f"La acción #{indice} tiene una fecha_inicio ISO inválida: {fecha_inicio}"
                ) from error

            hora_inicio = _validar_hora_opcional(elemento.get("hora_inicio", ""))
            hora_fin = _validar_hora_opcional(elemento.get("hora_fin", ""))
            bruto_aviso = elemento.get("minutos_aviso", 15)
            if isinstance(bruto_aviso, bool) or not isinstance(bruto_aviso, int):
                raise ErrorEsquemaIA(
                    f"La acción #{indice} debe indicar minutos_aviso como entero."
                )
            if not 0 <= bruto_aviso <= 1440:
                raise ErrorEsquemaIA(
                    f"La acción #{indice} tiene minutos_aviso fuera de rango (0..1440)."
                )
            notas = str(elemento.get("notas", "")).strip()
            if len(notas) > 500:
                raise ErrorEsquemaIA(
                    f"Las notas de la acción #{indice} superan 500 caracteres."
                )

            validadas.append(
                {
                    "accion": "crear",
                    "tipo_registro": tipo,
                    "titulo": titulo,
                    "fecha_inicio": fecha_inicio,
                    "hora_inicio": hora_inicio,
                    "hora_fin": hora_fin,
                    "minutos_aviso": bruto_aviso,
                    "notas": notas,
                    "ambito": ambito_limpio,
                }
            )
        return validadas

    def proponer_acciones_agenda(
        self,
        configuracion: ConfiguracionIA,
        instruccion: str,
        ambito_autorizado: str,
        fecha_referencia: str | None = None,
    ) -> list[dict[str, object]]:
        if not configuracion.permitir_agenda:
            raise ErrorPermisoIA(
                "El permiso de control de agenda por IA está desactivado."
            )
        referencia = fecha_referencia or date.today().isoformat()
        sistema = (
            "Devuelve únicamente JSON estricto con la clave 'acciones' conteniendo una lista "
            "de objetos con las claves exactas: accion ('crear'), tipo_registro ('tarea'|'evento'|'fecha'), "
            "titulo, fecha_inicio (AAAA-MM-DD), hora_inicio (HH:MM o ''), hora_fin (HH:MM o ''), "
            "minutos_aviso (0..1440), notas. No incluyas SQL, código ni texto adicional."
        )
        usuario = f"Fecha actual: {referencia}. Instrucción: {instruccion.strip()}"
        texto = self.consultar_chat(configuracion, sistema, usuario, forzar_json=True)
        return self.validar_acciones_agenda_json(texto, ambito_autorizado)

    def aplicar_acciones_agenda(
        self,
        configuracion: ConfiguracionIA,
        servicio_agenda: ServicioAgenda,
        acciones: list[dict[str, object]],
        ambito_autorizado: str,
    ) -> list[int]:
        if not configuracion.permitir_agenda:
            raise ErrorPermisoIA(
                "El permiso de control de agenda por IA está desactivado."
            )
        acciones_normalizadas = [
            {clave: valor for clave, valor in accion.items() if clave != "ambito"}
            if isinstance(accion, dict)
            else accion
            for accion in acciones
        ]
        validadas = self.validar_acciones_agenda_json(
            json.dumps({"acciones": acciones_normalizadas}, ensure_ascii=False),
            ambito_autorizado,
        )
        ids_creados: list[int] = []
        for item in validadas:
            ident = servicio_agenda.agregar_evento(
                titulo=str(item["titulo"]),
                fecha_inicio=str(item["fecha_inicio"]),
                hora_inicio=str(item["hora_inicio"]),
                hora_fin=str(item["hora_fin"]),
                ambito=str(item["ambito"]),
                minutos_aviso=int(item["minutos_aviso"]),
                notas=str(item["notas"]),
                tipo_registro=str(item["tipo_registro"]),
            )
            ids_creados.append(ident)
        return ids_creados

    # ------------------------------------------------------------------
    # Interruptor 3: Notificaciones del sistema
    # ------------------------------------------------------------------
    @staticmethod
    def preparar_notificacion_sistema(
        configuracion: ConfiguracionIA,
        titulo: str,
        mensaje: str,
    ) -> dict[str, str]:
        if not configuracion.permitir_notificaciones:
            raise ErrorPermisoIA(
                "El permiso de notificaciones del sistema por IA está desactivado."
            )
        titulo_limpio = titulo.strip()[:100]
        mensaje_limpio = mensaje.strip()[:300]
        if not titulo_limpio or not mensaje_limpio:
            raise ValueError("La notificación requiere título y mensaje no vacíos.")
        return {"titulo": titulo_limpio, "mensaje": mensaje_limpio}


__all__ = [
    "CLAVE_API_IA_SEGURA",
    "ConfiguracionIA",
    "ErrorEsquemaIA",
    "ErrorPermisoIA",
    "ServicioIA",
]
