"""Servicio de documentos comerciales/personales, automatización en agenda y trazabilidad."""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fdc_skema.nucleo.base_datos import (
    GestorBaseDatos,
    convertir_a_decimal,
    convertir_tasa_decimal,
    cuantizador_decimales,
    formatear_monto_contable,
    formatear_tasa_moneda,
    formatear_texto_moneda,
)
from fdc_skema.nucleo.servicio_agenda import ServicioAgenda
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

CERO = Decimal("0.00")
CIEN = Decimal("100")

TIPOS_POR_AMBITO: dict[str, tuple[str, ...]] = {
    "negocio": ("cotizacion", "factura", "nota_entrega"),
    "personal": ("recibo", "nota_entrega"),
}

ESTADOS_DOCUMENTO_VALIDOS = (
    "por_confirmar",
    "confirmada",
    "pendiente",
    "aplazado",
    "pagado",
    "entregado",
    "anulado",
)

TAMANOS_PAPEL_VALIDOS = (
    "CARTA",
    "A4",
    "OFICIO",
    "MEDIA_CARTA",
    "A5",
    "TERMICO_80",
    "TERMICO_58",
)

PREFIJOS_DEFECTO: dict[str, str] = {
    "cotizacion": "COT",
    "factura": "FAC",
    "nota_entrega": "NDE",
    "recibo": "REC",
}

ETIQUETAS_TIPO_DOCUMENTO: dict[str, str] = {
    "cotizacion": "Cotización",
    "factura": "Factura",
    "nota_entrega": "Nota de Entrega",
    "recibo": "Recibo",
}

ETIQUETAS_ESTADO_DOCUMENTO: dict[str, str] = {
    "por_confirmar": "Por confirmar",
    "confirmada": "Confirmada",
    "pendiente": "Pendiente",
    "aplazado": "Aplazado",
    "pagado": "Pagado",
    "entregado": "Entregado",
    "anulado": "Anulado",
}


def _ahora_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _validar_fecha_iso(texto: str) -> str:
    limpio = str(texto or "").strip()[:10]
    date.fromisoformat(limpio)
    return limpio


def calcular_totales_lineas(
    lineas: list[dict[str, Any]],
    decimales: int = 2,
) -> tuple[list[dict[str, Any]], dict[str, Decimal]]:
    """Calcula cada línea y los totales del documento en aritmética Decimal pura."""
    paso = cuantizador_decimales(decimales)
    lineas_norm: list[dict[str, Any]] = []
    subtotal = Decimal("0").quantize(paso, rounding=ROUND_HALF_UP)
    descuento_total = Decimal("0").quantize(paso, rounding=ROUND_HALF_UP)
    impuesto_total = Decimal("0").quantize(paso, rounding=ROUND_HALF_UP)

    for linea in lineas:
        descripcion = str(linea.get("descripcion", "")).strip()
        if not descripcion:
            continue
        cantidad = convertir_a_decimal(linea.get("cantidad", "1")).quantize(
            paso, rounding=ROUND_HALF_UP
        )
        if cantidad <= Decimal("0"):
            raise ValueError(f"La cantidad de «{descripcion}» debe ser mayor que cero.")
        precio = convertir_a_decimal(linea.get("precio_unitario", "0")).quantize(
            paso, rounding=ROUND_HALF_UP
        )
        if precio < Decimal("0"):
            raise ValueError(f"El precio unitario de «{descripcion}» no puede ser negativo.")
        desc_pct = convertir_a_decimal(linea.get("descuento_pct", "0")).quantize(
            paso, rounding=ROUND_HALF_UP
        )
        imp_pct = convertir_a_decimal(linea.get("impuesto_pct", "0")).quantize(
            paso, rounding=ROUND_HALF_UP
        )
        if desc_pct < Decimal("0") or desc_pct > CIEN:
            raise ValueError("El porcentaje de descuento debe estar entre 0 y 100.")
        if imp_pct < Decimal("0") or imp_pct > CIEN:
            raise ValueError("El porcentaje de impuesto debe estar entre 0 y 100.")

        bruto = (cantidad * precio).quantize(paso, rounding=ROUND_HALF_UP)
        descuento_linea = (bruto * desc_pct / CIEN).quantize(paso, rounding=ROUND_HALF_UP)
        base_imponible = (bruto - descuento_linea).quantize(paso, rounding=ROUND_HALF_UP)
        impuesto_linea = (base_imponible * imp_pct / CIEN).quantize(paso, rounding=ROUND_HALF_UP)
        total_linea = (base_imponible + impuesto_linea).quantize(paso, rounding=ROUND_HALF_UP)

        subtotal = (subtotal + bruto).quantize(paso, rounding=ROUND_HALF_UP)
        descuento_total = (descuento_total + descuento_linea).quantize(paso, rounding=ROUND_HALF_UP)
        impuesto_total = (impuesto_total + impuesto_linea).quantize(paso, rounding=ROUND_HALF_UP)

        inv_raw = linea.get("inventario_id")
        inventario_id = int(inv_raw) if inv_raw not in (None, "", 0) else None
        lineas_norm.append(
            {
                "inventario_id": inventario_id,
                "codigo_sku": str(linea.get("codigo_sku", "")).strip(),
                "descripcion": descripcion,
                "cantidad": cantidad,
                "precio_unitario": precio,
                "descuento_pct": desc_pct,
                "impuesto_pct": imp_pct,
                "total_linea": total_linea,
            }
        )

    if not lineas_norm:
        raise ValueError("El documento debe incluir al menos una línea válida.")

    total = (subtotal - descuento_total + impuesto_total).quantize(paso, rounding=ROUND_HALF_UP)
    return lineas_norm, {
        "subtotal": subtotal,
        "descuento_total": descuento_total,
        "impuesto_total": impuesto_total,
        "total": total,
    }


class ServicioDocumentos:
    """Gestiona documentos, automatización en agenda/cuentas por cobrar y trazabilidad."""

    def __init__(
        self,
        gestor_bd: GestorBaseDatos,
        servicio_finanzas: ServicioFinanzas | None = None,
        servicio_agenda: ServicioAgenda | None = None,
    ) -> None:
        self.gestor_bd = gestor_bd
        self.servicio_finanzas = servicio_finanzas or ServicioFinanzas(gestor_bd)
        self.servicio_agenda = servicio_agenda or ServicioAgenda(gestor_bd)

    @staticmethod
    def _validar_ambito_y_tipo(ambito: str, tipo: str) -> tuple[str, str]:
        ambito_l = str(ambito or "negocio").strip().lower()
        if ambito_l not in TIPOS_POR_AMBITO:
            raise ValueError("El ámbito del documento debe ser 'personal' o 'negocio'.")
        tipo_l = str(tipo or "").strip().lower()
        if tipo_l not in TIPOS_POR_AMBITO[ambito_l]:
            permitidos = ", ".join(TIPOS_POR_AMBITO[ambito_l])
            raise ValueError(f"Tipo de documento inválido para {ambito_l}. Permitidos: {permitidos}.")
        return ambito_l, tipo_l

    def siguiente_correlativo(
        self,
        ambito: str,
        tipo: str,
        prefijo: str = "",
    ) -> str:
        ambito_l, tipo_l = self._validar_ambito_y_tipo(ambito, tipo)
        pref = (prefijo or PREFIJOS_DEFECTO.get(tipo_l, "DOC")).strip().upper()
        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(
                """
                SELECT numero_correlativo
                FROM documentos
                WHERE ambito = ? AND tipo = ?
                ORDER BY id DESC;
                """,
                (ambito_l, tipo_l),
            ).fetchall()
        maximo = 0
        patron = re.compile(r"(\d+)$")
        for fila in filas:
            correlativo = str(fila["numero_correlativo"] or "")
            coincidencia = patron.search(correlativo)
            if coincidencia:
                numero = int(coincidencia.group(1))
                if numero > maximo:
                    maximo = numero
        return f"{pref}-{maximo + 1:04d}"

    @staticmethod
    def _ajustar_stock_lineas(
        conexion: Any,
        lineas: list[dict[str, Any]],
        multiplicador: int,
    ) -> bool:
        """Ajusta existencias de artículos vinculados (-1 descuenta, +1 restituye)."""
        toco_inventario = False
        for linea in lineas:
            inv_id = linea.get("inventario_id")
            if not inv_id:
                continue
            fila_inv = conexion.execute(
                "SELECT existencia_actual FROM inventario WHERE id = ?;",
                (int(inv_id),),
            ).fetchone()
            if fila_inv is None:
                continue
            actual = convertir_a_decimal(fila_inv["existencia_actual"])
            cant = convertir_a_decimal(linea["cantidad"])
            nueva = (actual + (cant * Decimal(multiplicador))).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            conexion.execute(
                "UPDATE inventario SET existencia_actual = ? WHERE id = ?;",
                (formatear_texto_moneda(nueva), int(inv_id)),
            )
            toco_inventario = True
        return toco_inventario

    def _resolver_cuenta_operativa(self, conexion: Any, ambito: str, cuenta_id: int | None) -> int | None:
        if cuenta_id is not None:
            fila = conexion.execute(
                "SELECT id FROM cuentas WHERE id = ?;", (int(cuenta_id),)
            ).fetchone()
            if fila is not None:
                return int(fila["id"])
        fila = conexion.execute(
            "SELECT id FROM cuentas WHERE ambito = ? AND activa = 1 ORDER BY id ASC LIMIT 1;",
            (ambito,),
        ).fetchone()
        if fila is not None:
            return int(fila["id"])
        fila_alt = conexion.execute(
            "SELECT id FROM cuentas WHERE activa = 1 ORDER BY id ASC LIMIT 1;"
        ).fetchone()
        return int(fila_alt["id"]) if fila_alt is not None else None

    @staticmethod
    def _crear_evento_agenda_documento(
        conexion: Any,
        titulo: str,
        fecha_compromiso: str,
        ambito: str,
        completado: bool,
        notas: str,
    ) -> int:
        cur = conexion.execute(
            """
            INSERT INTO eventos_agenda (
                titulo, tipo_registro, fecha_inicio, hora_inicio, fecha_fin, hora_fin,
                ambito, completado, minutos_aviso, notificado, es_festivo_regional, notas
            ) VALUES (?, 'tarea', ?, '', ?, '', ?, ?, 30, 0, 0, ?);
            """,
            (titulo, fecha_compromiso, fecha_compromiso, ambito, 1 if completado else 0, notas),
        )
        return int(cur.lastrowid or 0)

    @staticmethod
    def _crear_movimiento_documento(
        conexion: Any,
        f_compromiso: str,
        f_emision: str,
        ambito: str,
        categoria_id: int | None,
        cuenta_id: int,
        contacto_id: int | None,
        total_dec: Decimal,
        correlativo: str,
        moneda: str,
        tasa_dec: Decimal,
        descripcion: str,
        etiqueta: str,
        cobro_inmediato: bool,
    ) -> int:
        estado_pago_mov = "pagado" if cobro_inmediato else "pendiente"
        fecha_pago_mov = f_emision if cobro_inmediato else ""
        abonado_mov = formatear_texto_moneda(total_dec) if cobro_inmediato else "0.00"
        cur = conexion.execute(
            """
            INSERT INTO movimientos (
                fecha, fecha_pago, tipo, ambito, estado_pago, id_categoria,
                id_cuenta_origen, id_cuenta_destino, id_contacto,
                id_articulo_inventario, cantidad, monto, monto_abonado,
                porcentaje_impuesto, porcentaje_descuento, medio_pago, referencia,
                codigo_moneda, tasa_cambio, cuota_actual, cuotas_totales,
                descripcion, etiqueta, huella_importacion
            ) VALUES (?, ?, 'ingreso', ?, ?, ?, ?, NULL, ?, NULL, '1.00', ?, ?, '0.00', '0.00', '', ?, ?, ?, NULL, NULL, ?, ?, NULL);
            """,
            (
                f_compromiso,
                fecha_pago_mov,
                ambito,
                estado_pago_mov,
                int(categoria_id) if categoria_id else None,
                int(cuenta_id),
                int(contacto_id) if contacto_id else None,
                formatear_texto_moneda(total_dec),
                abonado_mov,
                correlativo,
                moneda,
                formatear_tasa_moneda(tasa_dec),
                descripcion,
                etiqueta,
            ),
        )
        return int(cur.lastrowid or 0)

    def _resolver_origen_documento(
        self, conexion: Any, documento_origen_id: int | None
    ) -> tuple[Any, bool]:
        if documento_origen_id is None:
            return None, False
        origen_fila = conexion.execute(
            "SELECT * FROM documentos WHERE id = ?;", (int(documento_origen_id),)
        ).fetchone()
        if origen_fila is None:
            raise ValueError("El documento de origen indicado no existe.")
        if str(origen_fila["estado"]) == "anulado":
            raise ValueError("No se puede derivar un documento desde un registro anulado.")
        return origen_fila, int(origen_fila["inventario_descontado"] or 0) == 1

    def _aplicar_efectos_por_tipo(
        self,
        conexion: Any,
        tipo_l: str,
        ambito_l: str,
        correlativo: str,
        receptor_limpio: str,
        f_emision: str,
        f_compromiso: str,
        moneda: str,
        tasa_dec: Decimal,
        total_dec: Decimal,
        total_fmt: str,
        cuenta_resuelta: int | None,
        categoria_id: int | None,
        contacto_id: int | None,
        lineas_norm: list[dict[str, Any]],
        origen_fila: Any,
        origen_ya_desconto: bool,
        cobro_inmediato: bool,
        descontar_inventario: bool,
        registrar_movimiento_recibo: bool,
        ahora: str,
    ) -> tuple[str, int | None, int | None, int]:
        if tipo_l == "cotizacion":
            evento_id = self._crear_evento_agenda_documento(
                conexion,
                f"Cotización por confirmar #{correlativo} — {receptor_limpio} ({total_fmt} {moneda})",
                f_compromiso,
                ambito_l,
                False,
                f"Documento cotización #{correlativo}",
            )
            return "por_confirmar", None, evento_id, 0

        if tipo_l == "factura":
            if origen_fila is not None and str(origen_fila["tipo"]) == "cotizacion":
                conexion.execute(
                    "UPDATE documentos SET estado = 'confirmada', actualizado_en = ? WHERE id = ?;",
                    (ahora, int(origen_fila["id"])),
                )
                if origen_fila["evento_agenda_id"]:
                    conexion.execute(
                        "UPDATE eventos_agenda SET completado = 1 WHERE id = ?;",
                        (int(origen_fila["evento_agenda_id"]),),
                    )
            evento_id = self._crear_evento_agenda_documento(
                conexion,
                f"Facturación por cobrar #{correlativo} — {receptor_limpio} ({total_fmt} {moneda})",
                f_compromiso,
                ambito_l,
                cobro_inmediato,
                f"Factura #{correlativo} ({receptor_limpio})",
            )
            movimiento_id = self._crear_movimiento_documento(
                conexion,
                f_compromiso,
                f_emision,
                ambito_l,
                categoria_id,
                int(cuenta_resuelta or 0),
                contacto_id,
                total_dec,
                correlativo,
                moneda,
                tasa_dec,
                f"Factura #{correlativo} — {receptor_limpio}",
                "factura",
                cobro_inmediato,
            )
            inv_desc = 1 if (descontar_inventario and not origen_ya_desconto and self._ajustar_stock_lineas(conexion, lineas_norm, -1)) else 0
            return ("pagado" if cobro_inmediato else "pendiente"), movimiento_id, evento_id, inv_desc

        if tipo_l == "nota_entrega":
            debe_desc = ambito_l == "negocio" and descontar_inventario and not origen_ya_desconto
            inv_desc = 1 if (debe_desc and self._ajustar_stock_lineas(conexion, lineas_norm, -1)) else 0
            return "entregado", None, None, inv_desc

        movimiento_id = None
        if registrar_movimiento_recibo and cuenta_resuelta is not None:
            movimiento_id = self._crear_movimiento_documento(
                conexion,
                f_compromiso,
                f_emision,
                ambito_l,
                categoria_id,
                int(cuenta_resuelta),
                contacto_id,
                total_dec,
                correlativo,
                moneda,
                tasa_dec,
                f"Recibo #{correlativo} — {receptor_limpio}",
                "recibo",
                cobro_inmediato,
            )
        evento_id = None
        if not cobro_inmediato:
            evento_id = self._crear_evento_agenda_documento(
                conexion,
                f"Recibo pendiente #{correlativo} — {receptor_limpio} ({total_fmt} {moneda})",
                f_compromiso,
                ambito_l,
                False,
                f"Recibo #{correlativo}",
            )
        return ("pagado" if cobro_inmediato else "pendiente"), movimiento_id, evento_id, 0

    def emitir_documento(
        self,
        ambito: str,
        tipo: str,
        receptor_nombre: str,
        lineas: list[dict[str, Any]],
        moneda_codigo: str,
        fecha_emision: str = "",
        fecha_compromiso: str = "",
        numero_correlativo: str = "",
        contacto_id: int | None = None,
        receptor_documento: str = "",
        receptor_telefono: str = "",
        receptor_correo: str = "",
        receptor_telegram: str = "",
        receptor_direccion: str = "",
        cuenta_id: int | None = None,
        categoria_id: int | None = None,
        tasa_referencia: str | Decimal = "1",
        plantilla_id: int = 1,
        plantilla_personalizada_id: int | None = None,
        mostrar_precios: bool = True,
        tamano_papel: str = "CARTA",
        color_primario: str = "",
        notas_pie: str = "",
        documento_origen_id: int | None = None,
        cobro_inmediato: bool = False,
        descontar_inventario: bool = True,
        registrar_movimiento_recibo: bool = False,
        decimales: int = 2,
    ) -> int:
        ambito_l, tipo_l = self._validar_ambito_y_tipo(ambito, tipo)
        receptor_limpio = str(receptor_nombre or "").strip()
        if not receptor_limpio:
            raise ValueError("Indica el nombre del receptor o cliente.")

        hoy = date.today().isoformat()
        f_emision = _validar_fecha_iso(fecha_emision or hoy)
        f_compromiso = _validar_fecha_iso(fecha_compromiso or f_emision)
        correlativo = str(numero_correlativo or "").strip() or self.siguiente_correlativo(
            ambito_l, tipo_l
        )
        moneda = str(moneda_codigo or "USD").strip().upper() or "USD"
        tasa_dec = convertir_tasa_decimal(tasa_referencia)
        if tasa_dec <= Decimal("0"):
            tasa_dec = Decimal("1.000000")
        plantilla = max(1, min(int(plantilla_id or 1), 5))
        papel_raw = str(tamano_papel or "CARTA").strip().upper()
        papel = papel_raw if papel_raw in TAMANOS_PAPEL_VALIDOS else "CARTA"

        lineas_norm, totales = calcular_totales_lineas(lineas, decimales=decimales)
        total_fmt = formatear_monto_contable(totales["total"], decimales)
        ahora = _ahora_iso()

        with self.gestor_bd.conectar() as conexion:
            origen_fila, origen_ya_desconto = self._resolver_origen_documento(
                conexion, documento_origen_id
            )
            cuenta_resuelta = cuenta_id
            if tipo_l == "factura" or (tipo_l == "recibo" and registrar_movimiento_recibo):
                cuenta_resuelta = self._resolver_cuenta_operativa(conexion, ambito_l, cuenta_id)
                if cuenta_resuelta is None:
                    raise ValueError(
                        "Debes crear o seleccionar al menos una cuenta activa para registrar el asiento contable."
                    )

            estado, movimiento_id, evento_agenda_id, inv_descontado = self._aplicar_efectos_por_tipo(
                conexion,
                tipo_l,
                ambito_l,
                correlativo,
                receptor_limpio,
                f_emision,
                f_compromiso,
                moneda,
                tasa_dec,
                totales["total"],
                total_fmt,
                cuenta_resuelta,
                categoria_id,
                contacto_id,
                lineas_norm,
                origen_fila,
                origen_ya_desconto,
                cobro_inmediato,
                descontar_inventario,
                registrar_movimiento_recibo,
                ahora,
            )

            try:
                cur_doc = conexion.execute(
                    """
                    INSERT INTO documentos (
                        ambito, tipo, numero_correlativo, fecha_emision, fecha_compromiso,
                        contacto_id, receptor_nombre, receptor_documento, receptor_telefono,
                        receptor_correo, receptor_telegram, receptor_direccion,
                        cuenta_id, categoria_id, moneda_codigo, tasa_referencia,
                        subtotal, descuento_total, impuesto_total, total,
                        estado, conteo_aplazamientos, inventario_descontado,
                        plantilla_id, plantilla_personalizada_id, mostrar_precios,
                        tamano_papel, color_primario, notas_pie,
                        documento_origen_id, movimiento_id, evento_agenda_id,
                        creado_en, actualizado_en
                    ) VALUES (
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, 0, ?,
                        ?, ?, ?,
                        ?, ?, ?,
                        ?, ?, ?,
                        ?, ?
                    );
                    """,
                    (
                        ambito_l,
                        tipo_l,
                        correlativo,
                        f_emision,
                        f_compromiso,
                        int(contacto_id) if contacto_id else None,
                        receptor_limpio,
                        str(receptor_documento or "").strip(),
                        str(receptor_telefono or "").strip(),
                        str(receptor_correo or "").strip(),
                        str(receptor_telegram or "").strip(),
                        str(receptor_direccion or "").strip(),
                        int(cuenta_resuelta) if cuenta_resuelta else None,
                        int(categoria_id) if categoria_id else None,
                        moneda,
                        formatear_tasa_moneda(tasa_dec),
                        formatear_texto_moneda(totales["subtotal"]),
                        formatear_texto_moneda(totales["descuento_total"]),
                        formatear_texto_moneda(totales["impuesto_total"]),
                        formatear_texto_moneda(totales["total"]),
                        estado,
                        inv_descontado,
                        plantilla,
                        int(plantilla_personalizada_id) if plantilla_personalizada_id else None,
                        1 if mostrar_precios else 0,
                        papel,
                        str(color_primario or "").strip(),
                        str(notas_pie or "").strip(),
                        int(documento_origen_id) if documento_origen_id else None,
                        movimiento_id,
                        evento_agenda_id,
                        ahora,
                        ahora,
                    ),
                )
            except sqlite3.IntegrityError as error:
                raise ValueError(
                    f"Ya existe un documento de tipo {tipo_l} con correlativo «{correlativo}»."
                ) from error

            id_documento = int(cur_doc.lastrowid or 0)
            conexion.executemany(
                """
                INSERT INTO documentos_lineas (
                    documento_id, inventario_id, codigo_sku, descripcion,
                    cantidad, precio_unitario, descuento_pct, impuesto_pct, total_linea
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                [
                    (
                        id_documento,
                        linea["inventario_id"],
                        linea["codigo_sku"],
                        linea["descripcion"],
                        formatear_texto_moneda(linea["cantidad"]),
                        formatear_texto_moneda(linea["precio_unitario"]),
                        formatear_texto_moneda(linea["descuento_pct"]),
                        formatear_texto_moneda(linea["impuesto_pct"]),
                        formatear_texto_moneda(linea["total_linea"]),
                    )
                    for linea in lineas_norm
                ],
            )
            return id_documento

    def convertir_cotizacion_a_factura(
        self,
        id_cotizacion: int,
        cuenta_id: int | None = None,
        categoria_id: int | None = None,
        fecha_emision: str = "",
        fecha_compromiso: str = "",
        numero_correlativo: str = "",
        cobro_inmediato: bool = False,
        decimales: int = 2,
    ) -> int:
        doc = self.obtener_documento(id_cotizacion)
        if doc is None:
            raise ValueError("La cotización indicada no existe.")
        if doc["tipo"] != "cotizacion":
            raise ValueError("Solo las cotizaciones pueden convertirse a factura.")
        if doc["estado"] == "anulado":
            raise ValueError("No se puede facturar una cotización anulada.")
        return self.emitir_documento(
            ambito="negocio",
            tipo="factura",
            receptor_nombre=str(doc["receptor_nombre"]),
            lineas=doc["lineas"],
            moneda_codigo=str(doc["moneda_codigo"]),
            fecha_emision=fecha_emision or date.today().isoformat(),
            fecha_compromiso=fecha_compromiso or str(doc["fecha_compromiso"]),
            numero_correlativo=numero_correlativo,
            contacto_id=doc["contacto_id"],
            receptor_documento=str(doc["receptor_documento"]),
            receptor_telefono=str(doc["receptor_telefono"]),
            receptor_correo=str(doc["receptor_correo"]),
            receptor_telegram=str(doc["receptor_telegram"]),
            receptor_direccion=str(doc["receptor_direccion"]),
            cuenta_id=cuenta_id if cuenta_id is not None else doc["cuenta_id"],
            categoria_id=categoria_id if categoria_id is not None else doc["categoria_id"],
            tasa_referencia=str(doc["tasa_referencia"]),
            plantilla_id=int(doc["plantilla_id"]),
            tamano_papel=str(doc["tamano_papel"]),
            color_primario=str(doc["color_primario"]),
            notas_pie=str(doc["notas_pie"]),
            documento_origen_id=id_cotizacion,
            cobro_inmediato=cobro_inmediato,
            descontar_inventario=True,
            decimales=decimales,
        )

    def generar_nota_entrega_desde_documento(
        self,
        id_origen: int,
        numero_correlativo: str = "",
        fecha_emision: str = "",
        decimales: int = 2,
    ) -> int:
        doc = self.obtener_documento(id_origen)
        if doc is None:
            raise ValueError("El documento de origen no existe.")
        if doc["estado"] == "anulado":
            raise ValueError("No se puede emitir una nota de entrega desde un documento anulado.")
        return self.emitir_documento(
            ambito=str(doc["ambito"]),
            tipo="nota_entrega",
            receptor_nombre=str(doc["receptor_nombre"]),
            lineas=doc["lineas"],
            moneda_codigo=str(doc["moneda_codigo"]),
            fecha_emision=fecha_emision or date.today().isoformat(),
            fecha_compromiso=fecha_emision or date.today().isoformat(),
            numero_correlativo=numero_correlativo,
            contacto_id=doc["contacto_id"],
            receptor_documento=str(doc["receptor_documento"]),
            receptor_telefono=str(doc["receptor_telefono"]),
            receptor_correo=str(doc["receptor_correo"]),
            receptor_telegram=str(doc["receptor_telegram"]),
            receptor_direccion=str(doc["receptor_direccion"]),
            cuenta_id=doc["cuenta_id"],
            categoria_id=doc["categoria_id"],
            tasa_referencia=str(doc["tasa_referencia"]),
            plantilla_id=int(doc["plantilla_id"]),
            tamano_papel=str(doc["tamano_papel"]),
            color_primario=str(doc["color_primario"]),
            notas_pie=str(doc["notas_pie"]),
            documento_origen_id=id_origen,
            descontar_inventario=True,
            decimales=decimales,
        )

    def aplazar_documento(
        self,
        id_documento: int,
        nueva_fecha: str,
        decimales: int = 2,
    ) -> dict[str, Any]:
        fecha_dest = _validar_fecha_iso(nueva_fecha)
        ahora = _ahora_iso()
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM documentos WHERE id = ?;", (int(id_documento),)
            ).fetchone()
            if fila is None:
                raise ValueError("El documento indicado no existe.")
            estado_actual = str(fila["estado"])
            if estado_actual in ("anulado", "pagado"):
                raise ValueError("No se puede aplazar un documento pagado o anulado.")

            nuevo_conteo = int(fila["conteo_aplazamientos"] or 0) + 1
            correlativo = str(fila["numero_correlativo"])
            receptor = str(fila["receptor_nombre"])
            moneda = str(fila["moneda_codigo"])
            total_fmt = formatear_monto_contable(fila["total"], decimales)
            ambito = str(fila["ambito"])

            # 1. Conservar huella cerrada en la fecha previa
            evento_previo_id = fila["evento_agenda_id"]
            if evento_previo_id:
                conexion.execute(
                    """
                    UPDATE eventos_agenda
                    SET completado = 1,
                        titulo = ?
                    WHERE id = ?;
                    """,
                    (
                        f"[APLAZADO → {fecha_dest}] #{correlativo} — {receptor}",
                        int(evento_previo_id),
                    ),
                )

            # 2. Insertar compromiso activo en la nueva fecha Y con contador xN
            cur_ev = conexion.execute(
                """
                INSERT INTO eventos_agenda (
                    titulo, tipo_registro, fecha_inicio, hora_inicio, fecha_fin, hora_fin,
                    ambito, completado, minutos_aviso, notificado, es_festivo_regional, notas
                ) VALUES (?, 'tarea', ?, '', ?, '', ?, 0, 30, 0, 0, ?);
                """,
                (
                    f"[APLAZADO x{nuevo_conteo}] #{correlativo} — {receptor} ({total_fmt} {moneda})",
                    fecha_dest,
                    fecha_dest,
                    ambito,
                    f"Aplazamiento #{nuevo_conteo} del documento #{correlativo}",
                ),
            )
            nuevo_evento_id = int(cur_ev.lastrowid or 0)

            conexion.execute(
                """
                UPDATE documentos
                SET fecha_compromiso = ?,
                    estado = 'aplazado',
                    conteo_aplazamientos = ?,
                    evento_agenda_id = ?,
                    actualizado_en = ?
                WHERE id = ?;
                """,
                (fecha_dest, nuevo_conteo, nuevo_evento_id, ahora, int(id_documento)),
            )

            # 3. Sincronizar fecha de vencimiento en Cuentas por Cobrar si sigue pendiente
            if fila["movimiento_id"]:
                conexion.execute(
                    """
                    UPDATE movimientos
                    SET fecha = ?
                    WHERE id = ? AND estado_pago = 'pendiente';
                    """,
                    (fecha_dest, int(fila["movimiento_id"])),
                )

        return {
            "id": int(id_documento),
            "fecha_compromiso": fecha_dest,
            "estado": "aplazado",
            "conteo_aplazamientos": nuevo_conteo,
            "evento_agenda_id": nuevo_evento_id,
        }

    def tiene_pagos_registrados(self, id_documento: int) -> tuple[bool, Decimal]:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT movimiento_id FROM documentos WHERE id = ?;",
                (int(id_documento),),
            ).fetchone()
            if fila is None or not fila["movimiento_id"]:
                return False, CERO
            mov = conexion.execute(
                "SELECT estado_pago, monto_abonado FROM movimientos WHERE id = ?;",
                (int(fila["movimiento_id"]),),
            ).fetchone()
            if mov is None:
                return False, CERO
            abonado = convertir_a_decimal(mov["monto_abonado"])
            hay_pagos = str(mov["estado_pago"]) == "pagado" or abonado > CERO
            return hay_pagos, abonado

    def anular_documento(
        self,
        id_documento: int,
        confirmar_reversion_pagos: bool = False,
    ) -> None:
        ahora = _ahora_iso()
        hoy = date.today().isoformat()
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM documentos WHERE id = ?;", (int(id_documento),)
            ).fetchone()
            if fila is None:
                raise ValueError("El documento indicado no existe.")
            if str(fila["estado"]) == "anulado":
                return

            mov_id = fila["movimiento_id"]
            if mov_id:
                mov = conexion.execute(
                    "SELECT estado_pago, monto_abonado FROM movimientos WHERE id = ?;",
                    (int(mov_id),),
                ).fetchone()
                if mov is not None:
                    abonado = convertir_a_decimal(mov["monto_abonado"])
                    if (str(mov["estado_pago"]) == "pagado" or abonado > CERO) and not confirmar_reversion_pagos:
                        raise ValueError(
                            "El documento registra cobros o abonos; confirme explícitamente la reversión contable."
                        )
                conexion.execute(
                    "UPDATE documentos SET movimiento_id = NULL WHERE id = ?;",
                    (int(id_documento),),
                )
                conexion.execute("DELETE FROM movimientos WHERE id = ?;", (int(mov_id),))

            # Restituir inventario exclusivamente si este documento lo descontó
            if int(fila["inventario_descontado"] or 0) == 1:
                lineas_filas = conexion.execute(
                    "SELECT inventario_id, cantidad FROM documentos_lineas WHERE documento_id = ?;",
                    (int(id_documento),),
                ).fetchall()
                lineas_rest = [
                    {
                        "inventario_id": r["inventario_id"],
                        "cantidad": r["cantidad"],
                    }
                    for r in lineas_filas
                ]
                self._ajustar_stock_lineas(conexion, lineas_rest, +1)

            correlativo = str(fila["numero_correlativo"])
            receptor = str(fila["receptor_nombre"])
            titulo_anulado = f"[ANULADO el {hoy}] #{correlativo} — {receptor}"
            evento_id = fila["evento_agenda_id"]
            if evento_id:
                conexion.execute(
                    """
                    UPDATE eventos_agenda
                    SET completado = 1,
                        titulo = ?
                    WHERE id = ?;
                    """,
                    (titulo_anulado, int(evento_id)),
                )
            else:
                cur_ev = conexion.execute(
                    """
                    INSERT INTO eventos_agenda (
                        titulo, tipo_registro, fecha_inicio, hora_inicio, fecha_fin, hora_fin,
                        ambito, completado, minutos_aviso, notificado, es_festivo_regional, notas
                    ) VALUES (?, 'tarea', ?, '', ?, '', ?, 1, 0, 1, 0, ?);
                    """,
                    (
                        titulo_anulado,
                        hoy,
                        hoy,
                        str(fila["ambito"]),
                        f"Constancia de anulación #{correlativo}",
                    ),
                )
                evento_id = int(cur_ev.lastrowid or 0)

            conexion.execute(
                """
                UPDATE documentos
                SET estado = 'anulado',
                    inventario_descontado = 0,
                    movimiento_id = NULL,
                    evento_agenda_id = ?,
                    actualizado_en = ?
                WHERE id = ?;
                """,
                (evento_id, ahora, int(id_documento)),
            )

    def liquidar_documento(
        self,
        id_documento: int,
        fecha_pago: str = "",
    ) -> None:
        f_pago = _validar_fecha_iso(fecha_pago or date.today().isoformat())
        ahora = _ahora_iso()
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM documentos WHERE id = ?;", (int(id_documento),)
            ).fetchone()
            if fila is None:
                raise ValueError("El documento indicado no existe.")
            if str(fila["estado"]) == "anulado":
                raise ValueError("No se puede liquidar un documento anulado.")

            if fila["movimiento_id"]:
                conexion.execute(
                    """
                    UPDATE movimientos
                    SET estado_pago = 'pagado',
                        fecha_pago = ?,
                        monto_abonado = monto
                    WHERE id = ?;
                    """,
                    (f_pago, int(fila["movimiento_id"])),
                )

            if fila["evento_agenda_id"]:
                conexion.execute(
                    "UPDATE eventos_agenda SET completado = 1 WHERE id = ?;",
                    (int(fila["evento_agenda_id"]),),
                )

            conexion.execute(
                """
                UPDATE documentos
                SET estado = 'pagado',
                    actualizado_en = ?
                WHERE id = ?;
                """,
                (ahora, int(id_documento)),
            )

    @staticmethod
    def sincronizar_documento_por_movimiento_pagado(
        conexion: Any,
        id_movimiento: int,
    ) -> None:
        """Sincroniza documento y evento de agenda cuando un movimiento se liquida externamente."""
        filas = conexion.execute(
            """
            SELECT id, evento_agenda_id
            FROM documentos
            WHERE movimiento_id = ?
              AND estado NOT IN ('anulado', 'pagado');
            """,
            (int(id_movimiento),),
        ).fetchall()
        if not filas:
            return
        ahora = _ahora_iso()
        for fila in filas:
            conexion.execute(
                "UPDATE documentos SET estado = 'pagado', actualizado_en = ? WHERE id = ?;",
                (ahora, int(fila["id"])),
            )
            if fila["evento_agenda_id"]:
                conexion.execute(
                    "UPDATE eventos_agenda SET completado = 1 WHERE id = ?;",
                    (int(fila["evento_agenda_id"]),),
                )

    def obtener_documento(self, id_documento: int) -> dict[str, Any] | None:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM documentos WHERE id = ?;", (int(id_documento),)
            ).fetchone()
            if fila is None:
                return None
            lineas_filas = conexion.execute(
                """
                SELECT * FROM documentos_lineas
                WHERE documento_id = ?
                ORDER BY id ASC;
                """,
                (int(id_documento),),
            ).fetchall()
        datos = dict(fila)
        datos["lineas"] = [dict(r) for r in lineas_filas]
        return datos

    def listar_documentos(
        self,
        ambito: str | None = None,
        tipo: str = "",
        estado: str = "",
        texto: str = "",
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM documentos"
        condiciones: list[str] = []
        parametros: list[Any] = []
        if ambito:
            condiciones.append("ambito = ?")
            parametros.append(ambito.strip().lower())
        if tipo:
            condiciones.append("tipo = ?")
            parametros.append(tipo.strip().lower())
        if estado:
            condiciones.append("estado = ?")
            parametros.append(estado.strip().lower())
        if texto.strip():
            patron = f"%{texto.strip()}%"
            condiciones.append(
                "(numero_correlativo LIKE ? OR receptor_nombre LIKE ? OR receptor_documento LIKE ?)"
            )
            parametros.extend([patron, patron, patron])
        if condiciones:
            sql += " WHERE " + " AND ".join(condiciones)
        sql += " ORDER BY fecha_emision DESC, id DESC;"
        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(sql, parametros).fetchall()
        return [dict(r) for r in filas]


__all__ = [
    "ETIQUETAS_ESTADO_DOCUMENTO",
    "ETIQUETAS_TIPO_DOCUMENTO",
    "ESTADOS_DOCUMENTO_VALIDOS",
    "PREFIJOS_DEFECTO",
    "ServicioDocumentos",
    "TAMANOS_PAPEL_VALIDOS",
    "TIPOS_POR_AMBITO",
    "calcular_totales_lineas",
]
