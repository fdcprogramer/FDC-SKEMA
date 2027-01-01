"""
Servicio de agenda diaria, cuaderno y cruce de compromisos financieros de FDC-SKEMA.

Centraliza tareas, eventos, fechas/festivos regionales, notas con trazos
vectoriales, vencimientos de pagos fijos, movimientos pendientes y cortes
de deudas para el widget flotante y la ventana de espacio de trabajo.
"""

from __future__ import annotations

import calendar
import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fdc_skema.nucleo.base_datos import (
    CLAVE_AJUSTES_COMPROMISOS,
    GestorBaseDatos,
    convertir_a_decimal,
)
from fdc_skema.nucleo.catalogo_monedas import (
    categoria_vence_en_fecha,
    obtener_ocurrencia_programada_en_fecha,
    rango_periodo_recurrencia,
)
from fdc_skema.nucleo.compuerta_red import CompuertaRed, obtener_compuerta_red

TIPOS_REGISTRO_VALIDOS = ("tarea", "evento", "fecha")


@dataclass
class EventoAgenda:
    """Representa una tarea, evento o fecha conmemorativa/festiva."""

    id: int
    titulo: str
    fecha_inicio: str
    hora_inicio: str
    fecha_fin: str
    hora_fin: str
    ambito: str
    completado: bool
    minutos_aviso: int
    notificado: bool
    notas: str
    tipo_registro: str = "evento"
    es_festivo_regional: bool = False
    codigo_externo: str | None = None


@dataclass
class CompromisoFinancieroDia:
    """Representa una cuenta pendiente, recibo fijo o corte de deuda del día."""

    origen: str
    id_referencia: int
    concepto: str
    monto: Decimal
    codigo_moneda: str
    ambito: str
    tipo_flujo: str
    vencido: bool
    clave_ocurrencia: str = ""


@dataclass
class ResumenDia:
    """Agrupa todo lo que requiere atención en una fecha específica."""

    fecha: str
    eventos: list[EventoAgenda]
    compromisos: list[CompromisoFinancieroDia]


@dataclass
class IndicadorDiaMes:
    """Contadores rápidos para pintar indicadores debajo de cada día del calendario."""

    total_eventos: int = 0
    total_pendientes: int = 0
    total_vencidos: int = 0
    total_tareas: int = 0
    total_citas: int = 0
    total_fechas: int = 0
    tiene_festivo_regional: bool = False


def _normalizar_texto_fecha(valor: date | str) -> str:
    if isinstance(valor, date):
        return valor.isoformat()
    limpio = valor.strip()
    date.fromisoformat(limpio)
    return limpio


def _validar_tipo_registro(tipo_registro: str) -> str:
    limpio = tipo_registro.strip().lower() or "evento"
    if limpio not in TIPOS_REGISTRO_VALIDOS:
        raise ValueError("El tipo de registro debe ser tarea, evento o fecha.")
    return limpio


def _validar_hora(hora: str) -> str:
    limpia = hora.strip()
    if not limpia:
        return ""
    partes = limpia.split(":")
    if len(partes) != 2 or not (partes[0].isdigit() and partes[1].isdigit()):
        raise ValueError(f"Formato de hora inválido (se espera HH:MM): {hora}")
    hh, mm = int(partes[0]), int(partes[1])
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError(f"Hora fuera de rango (00:00-23:59): {hora}")
    return f"{hh:02d}:{mm:02d}"


class ServicioAgenda:
    """Gestiona los registros de agenda, cuaderno diario y alertas financieras."""

    def __init__(self, gestor_bd: GestorBaseDatos) -> None:
        self.gestor_bd = gestor_bd

    def _obtener_codigo_moneda_principal(self) -> str:
        principal = self.gestor_bd.obtener_moneda_principal()
        if principal is not None:
            return str(principal["codigo"]).strip().upper()
        return ""

    def agregar_evento(
        self,
        titulo: str,
        fecha_inicio: date | str,
        hora_inicio: str = "",
        fecha_fin: date | str = "",
        hora_fin: str = "",
        ambito: str = "personal",
        minutos_aviso: int = 15,
        notas: str = "",
        codigo_externo: str | None = None,
        tipo_registro: str = "evento",
        es_festivo_regional: bool = False,
    ) -> int:
        titulo_limpio = titulo.strip()
        if not titulo_limpio:
            raise ValueError("El título del registro no puede estar vacío.")

        tipo_limpio = _validar_tipo_registro(tipo_registro)
        fecha_ini_txt = _normalizar_texto_fecha(fecha_inicio)
        fecha_fin_txt = _normalizar_texto_fecha(fecha_fin) if fecha_fin else fecha_ini_txt
        hora_ini_txt = _validar_hora(hora_inicio)
        hora_fin_txt = _validar_hora(hora_fin)

        with self.gestor_bd.conectar() as conexion:
            cursor = conexion.execute(
                """
                INSERT INTO eventos_agenda (
                    titulo, tipo_registro, fecha_inicio, hora_inicio, fecha_fin, hora_fin,
                    ambito, minutos_aviso, es_festivo_regional, notas, codigo_externo
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    titulo_limpio,
                    tipo_limpio,
                    fecha_ini_txt,
                    hora_ini_txt,
                    fecha_fin_txt,
                    hora_fin_txt,
                    ambito.strip().lower() or "personal",
                    max(0, int(minutos_aviso)),
                    1 if es_festivo_regional else 0,
                    notas.strip(),
                    codigo_externo,
                ),
            )
            return int(cursor.lastrowid or 0)

    def cambiar_estado_evento(self, id_evento: int, completado: bool) -> None:
        with self.gestor_bd.conectar() as conexion:
            conexion.execute(
                "UPDATE eventos_agenda SET completado = ? WHERE id = ?;",
                (1 if completado else 0, id_evento),
            )

    def editar_evento(
        self,
        id_evento: int,
        titulo: str,
        fecha_inicio: date | str,
        hora_inicio: str = "",
        fecha_fin: date | str = "",
        hora_fin: str = "",
        ambito: str = "personal",
        minutos_aviso: int = 15,
        notas: str = "",
        tipo_registro: str | None = None,
        es_festivo_regional: bool | None = None,
    ) -> None:
        titulo_limpio = titulo.strip()
        if not titulo_limpio:
            raise ValueError("El título del registro no puede estar vacío.")

        fecha_ini_txt = _normalizar_texto_fecha(fecha_inicio)
        fecha_fin_txt = _normalizar_texto_fecha(fecha_fin) if fecha_fin else fecha_ini_txt
        hora_ini_txt = _validar_hora(hora_inicio)
        hora_fin_txt = _validar_hora(hora_fin)

        with self.gestor_bd.conectar() as conexion:
            actual = conexion.execute(
                "SELECT tipo_registro, es_festivo_regional FROM eventos_agenda WHERE id = ?;",
                (id_evento,),
            ).fetchone()
            if actual is None:
                raise ValueError("El registro de agenda indicado no existe.")
            tipo_final = (
                str(actual["tipo_registro"])
                if tipo_registro is None
                else _validar_tipo_registro(tipo_registro)
            )
            festivo_final = (
                int(actual["es_festivo_regional"])
                if es_festivo_regional is None
                else (1 if es_festivo_regional else 0)
            )
            conexion.execute(
                """
                UPDATE eventos_agenda SET
                    titulo = ?, tipo_registro = ?, fecha_inicio = ?, hora_inicio = ?,
                    fecha_fin = ?, hora_fin = ?, ambito = ?, minutos_aviso = ?,
                    es_festivo_regional = ?, notas = ?
                WHERE id = ?;
                """,
                (
                    titulo_limpio,
                    tipo_final,
                    fecha_ini_txt,
                    hora_ini_txt,
                    fecha_fin_txt,
                    hora_fin_txt,
                    ambito.strip().lower() or "personal",
                    max(0, int(minutos_aviso)),
                    festivo_final,
                    notas.strip(),
                    id_evento,
                ),
            )

    def eliminar_evento(self, id_evento: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            conexion.execute("DELETE FROM eventos_agenda WHERE id = ?;", (id_evento,))

    def posponer_evento(
        self,
        id_evento: int,
        nueva_fecha: date | str,
        nueva_hora_inicio: str | None = None,
        nueva_hora_fin: str | None = None,
    ) -> None:
        nueva_ini_obj = date.fromisoformat(_normalizar_texto_fecha(nueva_fecha))
        hora_ini_validada = (
            _validar_hora(nueva_hora_inicio) if nueva_hora_inicio is not None else None
        )
        hora_fin_validada = (
            _validar_hora(nueva_hora_fin) if nueva_hora_fin is not None else None
        )

        with self.gestor_bd.conectar() as conexion:
            actual = conexion.execute(
                """
                SELECT fecha_inicio, fecha_fin, hora_inicio, hora_fin
                FROM eventos_agenda
                WHERE id = ?;
                """,
                (id_evento,),
            ).fetchone()
            if actual is None:
                raise ValueError("El registro de agenda indicado no existe.")

            try:
                fecha_ini_ant = date.fromisoformat(str(actual["fecha_inicio"]))
                fecha_fin_ant = date.fromisoformat(
                    str(actual["fecha_fin"] or actual["fecha_inicio"])
                )
                delta_dias = max(0, (fecha_fin_ant - fecha_ini_ant).days)
            except ValueError:
                delta_dias = 0

            nueva_fin_obj = nueva_ini_obj + timedelta(days=delta_dias)
            hora_ini_final = (
                str(actual["hora_inicio"] or "")
                if hora_ini_validada is None
                else hora_ini_validada
            )
            hora_fin_final = (
                str(actual["hora_fin"] or "")
                if hora_fin_validada is None
                else hora_fin_validada
            )
            conexion.execute(
                """
                UPDATE eventos_agenda SET
                    fecha_inicio = ?, fecha_fin = ?, hora_inicio = ?, hora_fin = ?, notificado = 0
                WHERE id = ?;
                """,
                (
                    nueva_ini_obj.isoformat(),
                    nueva_fin_obj.isoformat(),
                    hora_ini_final,
                    hora_fin_final,
                    id_evento,
                ),
            )

    def _cargar_ajustes_compromisos(self) -> dict[str, dict[str, object]]:
        bruto = self.gestor_bd.obtener_configuracion_segura(CLAVE_AJUSTES_COMPROMISOS, "{}")
        try:
            datos = json.loads(bruto or "{}")
        except (json.JSONDecodeError, TypeError, ValueError):
            return {}
        if not isinstance(datos, dict):
            return {}
        resultado: dict[str, dict[str, object]] = {}
        for clave, valor in datos.items():
            if isinstance(clave, str) and isinstance(valor, dict):
                resultado[clave] = valor
        return resultado

    def _guardar_ajustes_compromisos(self, ajustes: dict[str, dict[str, object]]) -> None:
        self.gestor_bd.guardar_configuracion_segura(
            CLAVE_AJUSTES_COMPROMISOS,
            json.dumps(ajustes, ensure_ascii=False, sort_keys=True),
        )

    def _resolver_clave_y_origen_compromiso(
        self,
        compromiso: CompromisoFinancieroDia,
        fecha_actual: date | str | None,
    ) -> tuple[str, str]:
        clave = (compromiso.clave_ocurrencia or "").strip()
        if clave:
            partes = clave.split(":", 2)
            if len(partes) == 3:
                return clave, partes[2]
        fecha_txt = (
            _normalizar_texto_fecha(fecha_actual)
            if fecha_actual is not None
            else date.today().isoformat()
        )
        return f"{compromiso.origen}:{int(compromiso.id_referencia)}:{fecha_txt}", fecha_txt

    def completar_compromiso_dia(
        self,
        compromiso: CompromisoFinancieroDia,
        fecha_actual: date | str,
    ) -> None:
        fecha_txt = _normalizar_texto_fecha(fecha_actual)
        if compromiso.origen == "movimiento_pendiente":
            from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

            ServicioFinanzas(self.gestor_bd).liquidar_movimiento_pendiente(
                compromiso.id_referencia,
                fecha_pago=fecha_txt,
            )
            return
        if compromiso.origen == "registro_incompleto":
            raise ValueError(
                "Para completar este registro financiero debes asignar la cuenta afectada."
            )
        if compromiso.origen not in ("pago_fijo", "corte_deuda"):
            raise ValueError("Origen de compromiso financiero no válido.")

        clave, fecha_origen = self._resolver_clave_y_origen_compromiso(compromiso, fecha_txt)
        ajustes = self._cargar_ajustes_compromisos()
        ajustes[clave] = {
            "origen": compromiso.origen,
            "id_referencia": int(compromiso.id_referencia),
            "fecha_origen": fecha_origen,
            "estado": "completado",
            "nueva_fecha": "",
        }
        self._guardar_ajustes_compromisos(ajustes)

    def posponer_compromiso_dia(
        self,
        compromiso: CompromisoFinancieroDia,
        nueva_fecha: date | str,
        fecha_actual: date | str | None = None,
    ) -> None:
        nueva_fecha_txt = _normalizar_texto_fecha(nueva_fecha)
        if compromiso.origen == "movimiento_pendiente":
            with self.gestor_bd.conectar() as conexion:
                doc_vinc = conexion.execute(
                    """
                    SELECT id FROM documentos
                    WHERE movimiento_id = ? AND estado NOT IN ('anulado', 'pagado')
                    LIMIT 1;
                    """,
                    (int(compromiso.id_referencia),),
                ).fetchone()
            if doc_vinc is not None:
                from fdc_skema.nucleo.servicio_documentos import ServicioDocumentos

                ServicioDocumentos(self.gestor_bd).aplazar_documento(
                    int(doc_vinc["id"]), nueva_fecha_txt
                )
                return
            with self.gestor_bd.conectar() as conexion:
                conexion.execute(
                    """
                    UPDATE movimientos
                    SET fecha = ?
                    WHERE id = ? AND estado_pago = 'pendiente';
                    """,
                    (nueva_fecha_txt, int(compromiso.id_referencia)),
                )
            return
        if compromiso.origen == "registro_incompleto":
            from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

            ServicioFinanzas(self.gestor_bd).posponer_registro_incompleto(
                compromiso.id_referencia,
                nueva_fecha_txt,
            )
            return
        if compromiso.origen not in ("pago_fijo", "corte_deuda"):
            raise ValueError("Origen de compromiso financiero no válido.")

        clave, fecha_origen = self._resolver_clave_y_origen_compromiso(compromiso, fecha_actual)
        ajustes = self._cargar_ajustes_compromisos()
        if nueva_fecha_txt == fecha_origen:
            ajustes.pop(clave, None)
        else:
            ajustes[clave] = {
                "origen": compromiso.origen,
                "id_referencia": int(compromiso.id_referencia),
                "fecha_origen": fecha_origen,
                "estado": "pospuesto",
                "nueva_fecha": nueva_fecha_txt,
            }
        self._guardar_ajustes_compromisos(ajustes)

    def eliminar_compromiso_dia(
        self,
        compromiso: CompromisoFinancieroDia,
        fecha_actual: date | str | None = None,
    ) -> None:
        if compromiso.origen == "movimiento_pendiente":
            from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

            ServicioFinanzas(self.gestor_bd).eliminar_movimiento(compromiso.id_referencia)
            return
        if compromiso.origen == "registro_incompleto":
            from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

            ServicioFinanzas(self.gestor_bd).eliminar_registro_incompleto(
                compromiso.id_referencia
            )
            return
        if compromiso.origen not in ("pago_fijo", "corte_deuda"):
            raise ValueError("Origen de compromiso financiero no válido.")

        clave, fecha_origen = self._resolver_clave_y_origen_compromiso(compromiso, fecha_actual)
        ajustes = self._cargar_ajustes_compromisos()
        ajustes[clave] = {
            "origen": compromiso.origen,
            "id_referencia": int(compromiso.id_referencia),
            "fecha_origen": fecha_origen,
            "estado": "eliminado",
            "nueva_fecha": "",
        }
        self._guardar_ajustes_compromisos(ajustes)

    def listar_eventos(
        self,
        fecha_desde: date | str | None = None,
        fecha_hasta: date | str | None = None,
        ambito: str | None = None,
        tipo_registro: str | None = None,
        incluir_festivos: bool = True,
    ) -> list[EventoAgenda]:
        condiciones: list[str] = []
        parametros: list[object] = []

        if fecha_desde is not None:
            condiciones.append("fecha_inicio >= ?")
            parametros.append(_normalizar_texto_fecha(fecha_desde))
        if fecha_hasta is not None:
            condiciones.append("fecha_inicio <= ?")
            parametros.append(_normalizar_texto_fecha(fecha_hasta))
        if ambito:
            ambito_limpio = ambito.strip().lower()
            if incluir_festivos:
                condiciones.append("(ambito = ? OR es_festivo_regional = 1)")
            else:
                condiciones.append("ambito = ?")
            parametros.append(ambito_limpio)
        if tipo_registro:
            condiciones.append("tipo_registro = ?")
            parametros.append(_validar_tipo_registro(tipo_registro))

        sql = "SELECT * FROM eventos_agenda"
        if condiciones:
            sql += " WHERE " + " AND ".join(condiciones)
        sql += " ORDER BY fecha_inicio ASC, CASE WHEN hora_inicio = '' THEN '99:99' ELSE hora_inicio END ASC, id ASC;"

        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(sql, parametros).fetchall()
        return [self._fila_a_evento(fila) for fila in filas]

    @staticmethod
    def _compromiso_oculto_por_ajuste(
        ajustes_comp: dict[str, dict[str, object]],
        clave_comp: str,
        fecha_txt: str,
    ) -> bool:
        ajuste = ajustes_comp.get(clave_comp)
        if ajuste is None:
            return False
        estado_aj = str(ajuste.get("estado") or "")
        nueva_aj = str(ajuste.get("nueva_fecha") or "")
        return estado_aj in ("completado", "eliminado") or (
            estado_aj == "pospuesto" and nueva_aj != fecha_txt
        )

    @staticmethod
    def _categoria_pagada_en_rango(
        conexion: object,
        id_categoria: int,
        frec_cat: str,
        dia_cat: object,
        fecha_ref: date,
    ) -> bool:
        inicio_per, fin_per = rango_periodo_recurrencia(frec_cat, dia_cat, fecha_ref)
        pagado = conexion.execute(
            """
            SELECT 1 FROM movimientos
            WHERE id_categoria = ?
              AND estado_pago = 'pagado'
              AND fecha BETWEEN ? AND ?
            LIMIT 1;
            """,
            (id_categoria, inicio_per, fin_per),
        ).fetchone()
        return pagado is not None

    def _consultar_eventos_dia(
        self,
        conexion: object,
        fecha_txt: str,
        ambito_limpio: str | None,
    ) -> list[EventoAgenda]:
        sql_ev = """
            SELECT id, titulo, tipo_registro, fecha_inicio, hora_inicio, fecha_fin,
                   hora_fin, ambito, completado, minutos_aviso, notificado,
                   es_festivo_regional, notas, codigo_externo
            FROM eventos_agenda
            WHERE fecha_inicio = ?
        """
        params: list[object] = [fecha_txt]
        if ambito_limpio:
            sql_ev += " AND (ambito = ? OR es_festivo_regional = 1)"
            params.append(ambito_limpio)
        sql_ev += " ORDER BY CASE WHEN hora_inicio = '' THEN '99:99' ELSE hora_inicio END ASC, id ASC;"
        return [self._fila_a_evento(fila) for fila in conexion.execute(sql_ev, params).fetchall()]

    @staticmethod
    def _agregar_pendientes_dia(
        conexion: object,
        fecha_obj: date,
        hoy: date,
        ambito_limpio: str | None,
        compromisos: list[CompromisoFinancieroDia],
    ) -> None:
        sql_mov = """
            SELECT m.id, m.tipo, m.ambito, m.monto, m.monto_abonado,
                   m.codigo_moneda, m.descripcion,
                   COALESCE(c.nombre, 'Sin categoría') AS nombre_categoria
            FROM movimientos m
            LEFT JOIN categorias c ON c.id = m.id_categoria
            WHERE m.fecha = ? AND m.estado_pago = 'pendiente'
        """
        params: list[object] = [fecha_obj.isoformat()]
        if ambito_limpio:
            sql_mov += " AND m.ambito = ?"
            params.append(ambito_limpio)
        sql_mov += " ORDER BY m.id ASC;"
        for fila in conexion.execute(sql_mov, params).fetchall():
            concepto = str(fila["descripcion"] or "").strip() or str(fila["nombre_categoria"])
            restante = max(
                Decimal("0.00"),
                convertir_a_decimal(fila["monto"]) - convertir_a_decimal(fila["monto_abonado"]),
            )
            compromisos.append(
                CompromisoFinancieroDia(
                    origen="movimiento_pendiente",
                    id_referencia=int(fila["id"]),
                    concepto=concepto,
                    monto=restante,
                    codigo_moneda=str(fila["codigo_moneda"]),
                    ambito=str(fila["ambito"]),
                    tipo_flujo=str(fila["tipo"]),
                    vencido=fecha_obj < hoy,
                    clave_ocurrencia=f"movimiento_pendiente:{int(fila['id'])}",
                )
            )

    @staticmethod
    def _etiqueta_con_ocurrencia(prefijo: str, nombre: str, ocurrencia: dict[str, object]) -> str:
        modo = str(ocurrencia.get("modo") or "")
        if modo == "personalizado" and ocurrencia.get("total"):
            return f"{prefijo}: {nombre} (Cuota {ocurrencia['cuota']}/{ocurrencia['total']})"
        if modo == "fecha_unica":
            return f"{prefijo}: {nombre} (Fecha fija)"
        return f"{prefijo}: {nombre}"

    @staticmethod
    def _monto_con_ocurrencia(ocurrencia: dict[str, object], respaldo: object) -> Decimal:
        monto_cuota = str(ocurrencia.get("monto") or "").strip()
        if monto_cuota:
            return convertir_a_decimal(monto_cuota)
        return convertir_a_decimal(respaldo)

    def _agregar_pagos_fijos_dia(
        self,
        conexion: object,
        fecha_obj: date,
        hoy: date,
        ambito_limpio: str | None,
        moneda_principal: str,
        ajustes_comp: dict[str, dict[str, object]],
        compromisos: list[CompromisoFinancieroDia],
        claves_incluidas: set[str],
    ) -> None:
        fecha_txt = fecha_obj.isoformat()
        ambito_param = ambito_limpio if ambito_limpio else None
        sql_fijos = """
            SELECT c.id, c.nombre, c.flujo, c.ambito, c.presupuesto_mensual,
                   c.codigo_moneda, c.dia_vencimiento, c.frecuencia_recurrencia,
                   c.mes_recurrencia, c.fechas_personalizadas
            FROM categorias c
            WHERE (
                c.dia_vencimiento IS NOT NULL
                OR (c.frecuencia_recurrencia IS NOT NULL AND c.frecuencia_recurrencia != 'ninguna')
                OR c.fechas_personalizadas != ''
            )
              AND (? IS NULL OR c.ambito = ?)
            ORDER BY c.id ASC;
        """
        for fila in conexion.execute(sql_fijos, (ambito_param, ambito_param)).fetchall():
            frec_cat = str(fila["frecuencia_recurrencia"] or "")
            ocurrencia = obtener_ocurrencia_programada_en_fecha(
                frec_cat,
                fila["dia_vencimiento"],
                fila["mes_recurrencia"],
                str(fila["fechas_personalizadas"] or ""),
                fecha_obj,
            )
            if ocurrencia is None:
                continue
            clave_comp = f"pago_fijo:{int(fila['id'])}:{fecha_txt}"
            if self._compromiso_oculto_por_ajuste(ajustes_comp, clave_comp, fecha_txt):
                continue
            if self._categoria_pagada_en_rango(conexion, int(fila["id"]), frec_cat, fila["dia_vencimiento"], fecha_obj):
                continue
            moneda_cat = str(fila["codigo_moneda"] or "").strip().upper() or moneda_principal
            compromisos.append(
                CompromisoFinancieroDia(
                    origen="pago_fijo",
                    id_referencia=int(fila["id"]),
                    concepto=self._etiqueta_con_ocurrencia("Pago fijo", str(fila["nombre"]), ocurrencia),
                    monto=self._monto_con_ocurrencia(ocurrencia, fila["presupuesto_mensual"]),
                    codigo_moneda=moneda_cat,
                    ambito=str(fila["ambito"]),
                    tipo_flujo=str(fila["flujo"]),
                    vencido=fecha_obj < hoy,
                    clave_ocurrencia=clave_comp,
                )
            )
            claves_incluidas.add(clave_comp)

    def _agregar_cortes_deuda_dia(
        self,
        conexion: object,
        fecha_obj: date,
        hoy: date,
        ambito_limpio: str | None,
        ajustes_comp: dict[str, dict[str, object]],
        compromisos: list[CompromisoFinancieroDia],
        claves_incluidas: set[str],
    ) -> None:
        fecha_txt = fecha_obj.isoformat()
        ambito_param = ambito_limpio if ambito_limpio else None
        sql_deudas = """
            SELECT id, nombre, ambito, saldo_pendiente, pago_minimo_mensual,
                   codigo_moneda, dia_corte, frecuencia_recurrencia,
                   mes_recurrencia, fechas_personalizadas
            FROM deudas
            WHERE (
                dia_corte IS NOT NULL
                OR (frecuencia_recurrencia IS NOT NULL AND frecuencia_recurrencia != 'ninguna')
                OR fechas_personalizadas != ''
            )
              AND (? IS NULL OR ambito = ?)
            ORDER BY id ASC;
        """
        for fila in conexion.execute(sql_deudas, (ambito_param, ambito_param)).fetchall():
            if convertir_a_decimal(fila["saldo_pendiente"]) <= Decimal("0.00"):
                continue
            ocurrencia = obtener_ocurrencia_programada_en_fecha(
                str(fila["frecuencia_recurrencia"] or ""),
                fila["dia_corte"],
                fila["mes_recurrencia"],
                str(fila["fechas_personalizadas"] or ""),
                fecha_obj,
            )
            if ocurrencia is None:
                continue
            clave_comp = f"corte_deuda:{int(fila['id'])}:{fecha_txt}"
            if self._compromiso_oculto_por_ajuste(ajustes_comp, clave_comp, fecha_txt):
                continue
            compromisos.append(
                CompromisoFinancieroDia(
                    origen="corte_deuda",
                    id_referencia=int(fila["id"]),
                    concepto=self._etiqueta_con_ocurrencia("Corte de deuda", str(fila["nombre"]), ocurrencia),
                    monto=self._monto_con_ocurrencia(ocurrencia, fila["pago_minimo_mensual"]),
                    codigo_moneda=str(fila["codigo_moneda"]),
                    ambito=str(fila["ambito"]),
                    tipo_flujo="gasto",
                    vencido=fecha_obj < hoy,
                    clave_ocurrencia=clave_comp,
                )
            )
            claves_incluidas.add(clave_comp)

    def _construir_compromiso_pospuesto_pago_fijo(
        self,
        conexion: object,
        clave_aj: str,
        id_ref: int,
        fecha_ori_obj: date,
        fecha_obj: date,
        hoy: date,
        ambito_limpio: str | None,
        moneda_principal: str,
    ) -> CompromisoFinancieroDia | None:
        fila_cat = conexion.execute(
            """
            SELECT id, nombre, flujo, ambito, presupuesto_mensual,
                   codigo_moneda, dia_vencimiento, frecuencia_recurrencia,
                   mes_recurrencia, fechas_personalizadas
            FROM categorias WHERE id = ?;
            """,
            (id_ref,),
        ).fetchone()
        if fila_cat is None or (ambito_limpio and str(fila_cat["ambito"]).strip().lower() != ambito_limpio):
            return None
        frec_cat = str(fila_cat["frecuencia_recurrencia"] or "")
        if self._categoria_pagada_en_rango(conexion, id_ref, frec_cat, fila_cat["dia_vencimiento"], fecha_ori_obj):
            return None
        ocurrencia = obtener_ocurrencia_programada_en_fecha(
            frec_cat,
            fila_cat["dia_vencimiento"],
            fila_cat["mes_recurrencia"],
            str(fila_cat["fechas_personalizadas"] or ""),
            fecha_ori_obj,
        ) or {"cuota": None, "total": None, "monto": "", "modo": frec_cat}
        moneda_cat = str(fila_cat["codigo_moneda"] or "").strip().upper() or moneda_principal
        return CompromisoFinancieroDia(
            origen="pago_fijo",
            id_referencia=id_ref,
            concepto=self._etiqueta_con_ocurrencia("Pago fijo", str(fila_cat["nombre"]), ocurrencia),
            monto=self._monto_con_ocurrencia(ocurrencia, fila_cat["presupuesto_mensual"]),
            codigo_moneda=moneda_cat,
            ambito=str(fila_cat["ambito"]),
            tipo_flujo=str(fila_cat["flujo"]),
            vencido=fecha_obj < hoy,
            clave_ocurrencia=clave_aj,
        )

    def _construir_compromiso_pospuesto_deuda(
        self,
        conexion: object,
        clave_aj: str,
        id_ref: int,
        fecha_ori_obj: date,
        fecha_obj: date,
        hoy: date,
        ambito_limpio: str | None,
    ) -> CompromisoFinancieroDia | None:
        fila_deuda = conexion.execute(
            """
            SELECT id, nombre, ambito, saldo_pendiente, pago_minimo_mensual,
                   codigo_moneda, dia_corte, frecuencia_recurrencia,
                   mes_recurrencia, fechas_personalizadas
            FROM deudas WHERE id = ?;
            """,
            (id_ref,),
        ).fetchone()
        if fila_deuda is None or (ambito_limpio and str(fila_deuda["ambito"]).strip().lower() != ambito_limpio):
            return None
        if convertir_a_decimal(fila_deuda["saldo_pendiente"]) <= Decimal("0.00"):
            return None
        frec_d = str(fila_deuda["frecuencia_recurrencia"] or "")
        ocurrencia = obtener_ocurrencia_programada_en_fecha(
            frec_d,
            fila_deuda["dia_corte"],
            fila_deuda["mes_recurrencia"],
            str(fila_deuda["fechas_personalizadas"] or ""),
            fecha_ori_obj,
        ) or {"cuota": None, "total": None, "monto": "", "modo": frec_d}
        return CompromisoFinancieroDia(
            origen="corte_deuda",
            id_referencia=id_ref,
            concepto=self._etiqueta_con_ocurrencia("Corte de deuda", str(fila_deuda["nombre"]), ocurrencia),
            monto=self._monto_con_ocurrencia(ocurrencia, fila_deuda["pago_minimo_mensual"]),
            codigo_moneda=str(fila_deuda["codigo_moneda"]),
            ambito=str(fila_deuda["ambito"]),
            tipo_flujo="gasto",
            vencido=fecha_obj < hoy,
            clave_ocurrencia=clave_aj,
        )

    def _construir_compromiso_pospuesto_dia(
        self,
        conexion: object,
        clave_aj: str,
        datos_aj: dict[str, object],
        fecha_obj: date,
        hoy: date,
        ambito_limpio: str | None,
        moneda_principal: str,
    ) -> CompromisoFinancieroDia | None:
        try:
            id_ref = int(datos_aj.get("id_referencia") or 0)
            fecha_ori_obj = date.fromisoformat(str(datos_aj.get("fecha_origen") or ""))
        except (TypeError, ValueError):
            return None
        if id_ref <= 0:
            return None
        origen = str(datos_aj.get("origen") or "")
        if origen == "pago_fijo":
            return self._construir_compromiso_pospuesto_pago_fijo(
                conexion, clave_aj, id_ref, fecha_ori_obj, fecha_obj, hoy, ambito_limpio, moneda_principal
            )
        if origen == "corte_deuda":
            return self._construir_compromiso_pospuesto_deuda(
                conexion, clave_aj, id_ref, fecha_ori_obj, fecha_obj, hoy, ambito_limpio
            )
        return None

    def _agregar_pospuestos_dia(
        self,
        conexion: object,
        fecha_obj: date,
        hoy: date,
        ambito_limpio: str | None,
        moneda_principal: str,
        ajustes_comp: dict[str, dict[str, object]],
        compromisos: list[CompromisoFinancieroDia],
        claves_incluidas: set[str],
    ) -> None:
        fecha_txt = fecha_obj.isoformat()
        for clave_aj, datos_aj in sorted(ajustes_comp.items()):
            if clave_aj in claves_incluidas or str(datos_aj.get("estado") or "") != "pospuesto":
                continue
            nueva_aj = str(datos_aj.get("nueva_fecha") or "")
            fecha_ori_txt = str(datos_aj.get("fecha_origen") or "")
            if nueva_aj != fecha_txt or not fecha_ori_txt or nueva_aj == fecha_ori_txt:
                continue
            comp = self._construir_compromiso_pospuesto_dia(
                conexion, clave_aj, datos_aj, fecha_obj, hoy, ambito_limpio, moneda_principal
            )
            if comp is not None:
                compromisos.append(comp)
                claves_incluidas.add(clave_aj)

    @staticmethod
    def _agregar_incompletos_dia(
        conexion: object,
        fecha_obj: date,
        hoy: date,
        ambito_limpio: str | None,
        compromisos: list[CompromisoFinancieroDia],
    ) -> None:
        ambito_param = ambito_limpio if ambito_limpio else None
        filas = conexion.execute(
            """
            SELECT id, tipo, ambito, monto, codigo_moneda, destinatario_nota
            FROM registros_financieros_incompletos
            WHERE fecha = ?
              AND completado = 0
              AND (? IS NULL OR ambito = ?)
            ORDER BY id ASC;
            """,
            (fecha_obj.isoformat(), ambito_param, ambito_param),
        ).fetchall()
        for fila in filas:
            tipo_txt = "Egreso" if str(fila["tipo"]) == "gasto" else "Ingreso"
            nota = str(fila["destinatario_nota"] or "").strip() or tipo_txt
            compromisos.append(
                CompromisoFinancieroDia(
                    origen="registro_incompleto",
                    id_referencia=int(fila["id"]),
                    concepto=f"⚠ Sin cuenta: {nota}",
                    monto=convertir_a_decimal(fila["monto"]),
                    codigo_moneda=str(fila["codigo_moneda"]),
                    ambito=str(fila["ambito"]),
                    tipo_flujo=str(fila["tipo"]),
                    vencido=fecha_obj < hoy,
                    clave_ocurrencia=f"registro_incompleto:{int(fila['id'])}",
                )
            )

    def obtener_resumen_dia(
        self,
        fecha_consulta: date | str,
        ambito: str | None = None,
    ) -> ResumenDia:
        """Compila eventos de agenda y compromisos financieros proyectados para una fecha."""
        fecha_obj = (
            fecha_consulta
            if isinstance(fecha_consulta, date)
            else date.fromisoformat(fecha_consulta.strip())
        )
        fecha_txt = fecha_obj.isoformat()
        hoy = date.today()
        moneda_principal = self._obtener_codigo_moneda_principal()
        ambito_limpio = ambito.strip().lower() if ambito else None
        ajustes_comp = self._cargar_ajustes_compromisos()
        compromisos: list[CompromisoFinancieroDia] = []
        claves_incluidas: set[str] = set()

        with self.gestor_bd.conectar() as conexion:
            eventos = self._consultar_eventos_dia(conexion, fecha_txt, ambito_limpio)
            self._agregar_incompletos_dia(conexion, fecha_obj, hoy, ambito_limpio, compromisos)
            self._agregar_pendientes_dia(conexion, fecha_obj, hoy, ambito_limpio, compromisos)
            self._agregar_pagos_fijos_dia(
                conexion, fecha_obj, hoy, ambito_limpio, moneda_principal, ajustes_comp, compromisos, claves_incluidas
            )
            self._agregar_cortes_deuda_dia(
                conexion, fecha_obj, hoy, ambito_limpio, ajustes_comp, compromisos, claves_incluidas
            )
            self._agregar_pospuestos_dia(
                conexion, fecha_obj, hoy, ambito_limpio, moneda_principal, ajustes_comp, compromisos, claves_incluidas
            )

        return ResumenDia(fecha=fecha_txt, eventos=eventos, compromisos=compromisos)

    @staticmethod
    def _acumular_indicadores_eventos_mes(
        conexion: object,
        inicio_mes: str,
        fin_mes: str,
        ambito_limpio: str | None,
        indicadores: dict[int, IndicadorDiaMes],
    ) -> None:
        sql_ev = """
            SELECT fecha_inicio, tipo_registro, completado, es_festivo_regional
            FROM eventos_agenda
            WHERE fecha_inicio BETWEEN ? AND ?
        """
        params: list[object] = [inicio_mes, fin_mes]
        if ambito_limpio:
            sql_ev += " AND (ambito = ? OR es_festivo_regional = 1)"
            params.append(ambito_limpio)
        for fila in conexion.execute(sql_ev, params).fetchall():
            casilla = indicadores.setdefault(int(str(fila["fecha_inicio"])[8:10]), IndicadorDiaMes())
            if bool(fila["es_festivo_regional"]):
                casilla.tiene_festivo_regional = True
            if bool(fila["completado"]):
                continue
            casilla.total_eventos += 1
            tipo = str(fila["tipo_registro"] or "evento")
            if tipo == "tarea":
                casilla.total_tareas += 1
            elif tipo == "fecha":
                casilla.total_fechas += 1
            else:
                casilla.total_citas += 1

    @staticmethod
    def _acumular_indicadores_pendientes_mes(
        conexion: object,
        anio: int,
        mes: int,
        inicio_mes: str,
        fin_mes: str,
        hoy: date,
        ambito_limpio: str | None,
        indicadores: dict[int, IndicadorDiaMes],
    ) -> None:
        sql_pend = "SELECT fecha FROM movimientos WHERE fecha BETWEEN ? AND ? AND estado_pago = 'pendiente'"
        params: list[object] = [inicio_mes, fin_mes]
        if ambito_limpio:
            sql_pend += " AND ambito = ?"
            params.append(ambito_limpio)
        for fila in conexion.execute(sql_pend, params).fetchall():
            dia_num = int(str(fila["fecha"])[8:10])
            casilla = indicadores.setdefault(dia_num, IndicadorDiaMes())
            if date(anio, mes, dia_num) < hoy:
                casilla.total_vencidos += 1
            else:
                casilla.total_pendientes += 1

        ambito_param = ambito_limpio if ambito_limpio else None
        filas_inc = conexion.execute(
            """
            SELECT fecha
            FROM registros_financieros_incompletos
            WHERE fecha BETWEEN ? AND ?
              AND completado = 0
              AND (? IS NULL OR ambito = ?);
            """,
            (inicio_mes, fin_mes, ambito_param, ambito_param),
        ).fetchall()
        for fila_inc in filas_inc:
            dia_num = int(str(fila_inc["fecha"])[8:10])
            casilla = indicadores.setdefault(dia_num, IndicadorDiaMes())
            if date(anio, mes, dia_num) < hoy:
                casilla.total_vencidos += 1
            else:
                casilla.total_pendientes += 1

    def _acumular_indicadores_fijos_mes(
        self,
        conexion: object,
        anio: int,
        mes: int,
        ultimo_dia: int,
        hoy: date,
        ambito_limpio: str | None,
        ajustes_comp: dict[str, dict[str, object]],
        indicadores: dict[int, IndicadorDiaMes],
        claves_contadas: set[str],
    ) -> None:
        ambito_param = ambito_limpio if ambito_limpio else None
        sql_fijos = """
            SELECT c.id, c.dia_vencimiento, c.frecuencia_recurrencia,
                   c.mes_recurrencia, c.fechas_personalizadas
            FROM categorias c
            WHERE (
                c.dia_vencimiento IS NOT NULL
                OR (c.frecuencia_recurrencia IS NOT NULL AND c.frecuencia_recurrencia != 'ninguna')
                OR c.fechas_personalizadas != ''
            )
              AND (? IS NULL OR c.ambito = ?);
        """
        for fila in conexion.execute(sql_fijos, (ambito_param, ambito_param)).fetchall():
            frec_cat = str(fila["frecuencia_recurrencia"] or "")
            fechas_pers = str(fila["fechas_personalizadas"] or "")
            for dia_num in range(1, ultimo_dia + 1):
                fecha_eval = date(anio, mes, dia_num)
                if not categoria_vence_en_fecha(
                    frec_cat, fila["dia_vencimiento"], fila["mes_recurrencia"], fecha_eval, fechas_pers
                ):
                    continue
                fecha_txt = fecha_eval.isoformat()
                clave_comp = f"pago_fijo:{int(fila['id'])}:{fecha_txt}"
                if self._compromiso_oculto_por_ajuste(ajustes_comp, clave_comp, fecha_txt):
                    continue
                if self._categoria_pagada_en_rango(conexion, int(fila["id"]), frec_cat, fila["dia_vencimiento"], fecha_eval):
                    continue
                casilla = indicadores.setdefault(dia_num, IndicadorDiaMes())
                if fecha_eval < hoy:
                    casilla.total_vencidos += 1
                else:
                    casilla.total_pendientes += 1
                claves_contadas.add(clave_comp)

    def _acumular_indicadores_deudas_mes(
        self,
        conexion: object,
        anio: int,
        mes: int,
        ultimo_dia: int,
        hoy: date,
        ambito_limpio: str | None,
        ajustes_comp: dict[str, dict[str, object]],
        indicadores: dict[int, IndicadorDiaMes],
        claves_contadas: set[str],
    ) -> None:
        ambito_param = ambito_limpio if ambito_limpio else None
        sql_deudas = """
            SELECT id, dia_corte, frecuencia_recurrencia, mes_recurrencia,
                   fechas_personalizadas, saldo_pendiente
            FROM deudas
            WHERE (
                dia_corte IS NOT NULL
                OR (frecuencia_recurrencia IS NOT NULL AND frecuencia_recurrencia != 'ninguna')
                OR fechas_personalizadas != ''
            )
              AND (? IS NULL OR ambito = ?);
        """
        for fila in conexion.execute(sql_deudas, (ambito_param, ambito_param)).fetchall():
            if convertir_a_decimal(fila["saldo_pendiente"]) <= Decimal("0.00"):
                continue
            frec_d = str(fila["frecuencia_recurrencia"] or "")
            fechas_pers = str(fila["fechas_personalizadas"] or "")
            for dia_num in range(1, ultimo_dia + 1):
                fecha_eval = date(anio, mes, dia_num)
                if not categoria_vence_en_fecha(
                    frec_d, fila["dia_corte"], fila["mes_recurrencia"], fecha_eval, fechas_pers
                ):
                    continue
                fecha_txt = fecha_eval.isoformat()
                clave_comp = f"corte_deuda:{int(fila['id'])}:{fecha_txt}"
                if self._compromiso_oculto_por_ajuste(ajustes_comp, clave_comp, fecha_txt):
                    continue
                casilla = indicadores.setdefault(dia_num, IndicadorDiaMes())
                if fecha_eval < hoy:
                    casilla.total_vencidos += 1
                else:
                    casilla.total_pendientes += 1
                claves_contadas.add(clave_comp)

    def _pospuesto_mes_es_vigente(
        self,
        conexion: object,
        origen_aj: str,
        id_ref: int,
        fecha_ori_obj: date,
        ambito_limpio: str | None,
    ) -> bool:
        if origen_aj == "pago_fijo":
            fila_cat = conexion.execute(
                "SELECT id, ambito, dia_vencimiento, frecuencia_recurrencia FROM categorias WHERE id = ?;",
                (id_ref,),
            ).fetchone()
            if fila_cat is None or (ambito_limpio and str(fila_cat["ambito"]).strip().lower() != ambito_limpio):
                return False
            return not self._categoria_pagada_en_rango(
                conexion, id_ref, str(fila_cat["frecuencia_recurrencia"] or ""), fila_cat["dia_vencimiento"], fecha_ori_obj
            )
        if origen_aj == "corte_deuda":
            fila_deuda = conexion.execute(
                "SELECT id, ambito, saldo_pendiente FROM deudas WHERE id = ?;",
                (id_ref,),
            ).fetchone()
            if fila_deuda is None or (ambito_limpio and str(fila_deuda["ambito"]).strip().lower() != ambito_limpio):
                return False
            return convertir_a_decimal(fila_deuda["saldo_pendiente"]) > Decimal("0.00")
        return False

    def _acumular_indicadores_pospuestos_mes(
        self,
        conexion: object,
        inicio_mes: str,
        fin_mes: str,
        hoy: date,
        ambito_limpio: str | None,
        ajustes_comp: dict[str, dict[str, object]],
        indicadores: dict[int, IndicadorDiaMes],
        claves_contadas: set[str],
    ) -> None:
        for clave_aj, datos_aj in sorted(ajustes_comp.items()):
            if clave_aj in claves_contadas or str(datos_aj.get("estado") or "") != "pospuesto":
                continue
            nueva_aj = str(datos_aj.get("nueva_fecha") or "")
            fecha_ori_txt = str(datos_aj.get("fecha_origen") or "")
            if not nueva_aj or not fecha_ori_txt or nueva_aj == fecha_ori_txt or not (inicio_mes <= nueva_aj <= fin_mes):
                continue
            try:
                id_ref_aj = int(datos_aj.get("id_referencia") or 0)
                fecha_ori_obj = date.fromisoformat(fecha_ori_txt)
                fecha_dest_obj = date.fromisoformat(nueva_aj)
            except (TypeError, ValueError):
                continue
            if id_ref_aj <= 0:
                continue
            if not self._pospuesto_mes_es_vigente(
                conexion, str(datos_aj.get("origen") or ""), id_ref_aj, fecha_ori_obj, ambito_limpio
            ):
                continue
            casilla = indicadores.setdefault(fecha_dest_obj.day, IndicadorDiaMes())
            if fecha_dest_obj < hoy:
                casilla.total_vencidos += 1
            else:
                casilla.total_pendientes += 1
            claves_contadas.add(clave_aj)

    def obtener_indicadores_mes(
        self,
        anio: int,
        mes: int,
        ambito: str | None = None,
    ) -> dict[int, IndicadorDiaMes]:
        """Calcula indicadores diarios de agenda y vencimientos financieros para un mes."""
        ultimo_dia = calendar.monthrange(anio, mes)[1]
        inicio_mes = date(anio, mes, 1).isoformat()
        fin_mes = date(anio, mes, ultimo_dia).isoformat()
        hoy = date.today()
        ambito_limpio = ambito.strip().lower() if ambito else None
        ajustes_comp = self._cargar_ajustes_compromisos()
        indicadores: dict[int, IndicadorDiaMes] = {}
        claves_contadas: set[str] = set()

        with self.gestor_bd.conectar() as conexion:
            self._acumular_indicadores_eventos_mes(conexion, inicio_mes, fin_mes, ambito_limpio, indicadores)
            self._acumular_indicadores_pendientes_mes(
                conexion, anio, mes, inicio_mes, fin_mes, hoy, ambito_limpio, indicadores
            )
            self._acumular_indicadores_fijos_mes(
                conexion, anio, mes, ultimo_dia, hoy, ambito_limpio, ajustes_comp, indicadores, claves_contadas
            )
            self._acumular_indicadores_deudas_mes(
                conexion, anio, mes, ultimo_dia, hoy, ambito_limpio, ajustes_comp, indicadores, claves_contadas
            )
            self._acumular_indicadores_pospuestos_mes(
                conexion, inicio_mes, fin_mes, hoy, ambito_limpio, ajustes_comp, indicadores, claves_contadas
            )
            sql_docs = """
                SELECT fecha_compromiso
                FROM documentos
                WHERE fecha_compromiso BETWEEN ? AND ?
                  AND estado IN ('por_confirmar', 'pendiente', 'aplazado')
            """
            params_docs: list[object] = [inicio_mes, fin_mes]
            if ambito_limpio:
                sql_docs += " AND ambito = ?"
                params_docs.append(ambito_limpio)
            for fila_doc in conexion.execute(sql_docs, params_docs).fetchall():
                try:
                    f_doc = date.fromisoformat(str(fila_doc["fecha_compromiso"])[:10])
                except ValueError:
                    continue
                casilla = indicadores.setdefault(f_doc.day, IndicadorDiaMes())
                if f_doc < hoy:
                    casilla.total_vencidos += 1
                else:
                    casilla.total_pendientes += 1

        return indicadores

    def obtener_alertas_pendientes(
        self,
        momento_actual: datetime | None = None,
    ) -> list[EventoAgenda]:
        ahora = momento_actual if momento_actual is not None else datetime.now(timezone.utc).astimezone()
        fecha_hoy = ahora.date().isoformat()
        por_notificar: list[EventoAgenda] = []

        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(
                """
                SELECT id, titulo, tipo_registro, fecha_inicio, hora_inicio, fecha_fin,
                       hora_fin, ambito, completado, minutos_aviso, notificado,
                       es_festivo_regional, notas, codigo_externo
                FROM eventos_agenda
                WHERE fecha_inicio = ?
                  AND hora_inicio != ''
                  AND completado = 0
                  AND notificado = 0;
                """,
                (fecha_hoy,),
            ).fetchall()

        for fila in filas:
            partes = str(fila["hora_inicio"]).split(":")
            if len(partes) == 2 and partes[0].isdigit() and partes[1].isdigit():
                hora_num, minuto_num = int(partes[0]), int(partes[1])
                if 0 <= hora_num <= 23 and 0 <= minuto_num <= 59:
                    instante_cita = ahora.replace(
                        hour=hora_num, minute=minuto_num, second=0, microsecond=0
                    )
                    instante_aviso = instante_cita - timedelta(minutes=int(fila["minutos_aviso"]))
                    if ahora >= instante_aviso:
                        por_notificar.append(self._fila_a_evento(fila))

        return por_notificar

    def marcar_evento_notificado(self, id_evento: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            conexion.execute(
                "UPDATE eventos_agenda SET notificado = 1 WHERE id = ?;",
                (id_evento,),
            )

    # ------------------------------------------------------------------
    # Cuaderno diario (texto + trazos vectoriales JSON)
    # ------------------------------------------------------------------
    def obtener_nota_cuaderno(self, fecha: date | str, ambito: str) -> dict[str, str]:
        fecha_txt = _normalizar_texto_fecha(fecha)
        ambito_limpio = ambito.strip().lower() or "personal"
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                """
                SELECT texto, trazos_json, fecha_actualizacion
                FROM notas_cuaderno
                WHERE fecha = ? AND ambito = ?;
                """,
                (fecha_txt, ambito_limpio),
            ).fetchone()
        if fila is None:
            return {
                "fecha": fecha_txt,
                "ambito": ambito_limpio,
                "texto": "",
                "trazos_json": "[]",
                "fecha_actualizacion": "",
            }
        return {
            "fecha": fecha_txt,
            "ambito": ambito_limpio,
            "texto": str(fila["texto"]),
            "trazos_json": str(fila["trazos_json"]),
            "fecha_actualizacion": str(fila["fecha_actualizacion"]),
        }

    def guardar_nota_cuaderno(
        self,
        fecha: date | str,
        ambito: str,
        texto: str,
        trazos_json: str = "[]",
    ) -> None:
        fecha_txt = _normalizar_texto_fecha(fecha)
        ambito_limpio = ambito.strip().lower() or "personal"
        marca_tiempo = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        with self.gestor_bd.conectar() as conexion:
            conexion.execute(
                """
                INSERT INTO notas_cuaderno (fecha, ambito, texto, trazos_json, fecha_actualizacion)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(fecha, ambito) DO UPDATE SET
                    texto = excluded.texto,
                    trazos_json = excluded.trazos_json,
                    fecha_actualizacion = excluded.fecha_actualizacion;
                """,
                (fecha_txt, ambito_limpio, texto, trazos_json or "[]", marca_tiempo),
            )

    # ------------------------------------------------------------------
    # Sincronización regional de festivos (requiere CompuertaRed abierta)
    # ------------------------------------------------------------------
    def sincronizar_festivos_regionales(
        self,
        anio: int,
        codigo_pais: str,
        compuerta_red: CompuertaRed | None = None,
    ) -> int:
        compuerta = compuerta_red or obtener_compuerta_red()
        festivos = compuerta.obtener_festivos_regionales(anio, codigo_pais)
        if not festivos:
            return 0

        sincronizados = 0
        with self.gestor_bd.conectar() as conexion:
            for item in festivos:
                fecha = item["fecha"]
                titulo = item["titulo"]
                nombre_oficial = item.get("nombre_oficial", "")
                pais = item.get("pais", codigo_pais.strip().upper())
                codigo_ext = item["codigo_externo"]
                notas = f"Festivo regional ({pais})"
                if nombre_oficial and nombre_oficial != titulo:
                    notas += f" · {nombre_oficial}"
                conexion.execute(
                    """
                    INSERT INTO eventos_agenda (
                        titulo, tipo_registro, fecha_inicio, hora_inicio,
                        fecha_fin, hora_fin, ambito, completado, minutos_aviso,
                        notificado, es_festivo_regional, notas, codigo_externo
                    )
                    VALUES (?, 'fecha', ?, '', ?, '', 'personal', 0, 0, 1, 1, ?, ?)
                    ON CONFLICT(codigo_externo) DO UPDATE SET
                        titulo = excluded.titulo,
                        fecha_inicio = excluded.fecha_inicio,
                        fecha_fin = excluded.fecha_fin,
                        es_festivo_regional = 1,
                        notas = excluded.notas;
                    """,
                    (titulo, fecha, fecha, notas, codigo_ext),
                )
                sincronizados += 1
        return sincronizados

    @staticmethod
    def _fila_a_evento(fila: sqlite3.Row) -> EventoAgenda:
        columnas = set(fila.keys())
        return EventoAgenda(
            id=int(fila["id"]),
            titulo=str(fila["titulo"]),
            fecha_inicio=str(fila["fecha_inicio"]),
            hora_inicio=str(fila["hora_inicio"]),
            fecha_fin=str(fila["fecha_fin"]),
            hora_fin=str(fila["hora_fin"]),
            ambito=str(fila["ambito"]),
            completado=bool(fila["completado"]),
            minutos_aviso=int(fila["minutos_aviso"]),
            notificado=bool(fila["notificado"]),
            notas=str(fila["notas"]),
            tipo_registro=str(fila["tipo_registro"]) if "tipo_registro" in columnas else "evento",
            es_festivo_regional=bool(fila["es_festivo_regional"]) if "es_festivo_regional" in columnas else False,
            codigo_externo=str(fila["codigo_externo"]) if "codigo_externo" in columnas and fila["codigo_externo"] else None,
        )


__all__ = [
    "CompromisoFinancieroDia",
    "EventoAgenda",
    "IndicadorDiaMes",
    "ResumenDia",
    "ServicioAgenda",
    "TIPOS_REGISTRO_VALIDOS",
]
