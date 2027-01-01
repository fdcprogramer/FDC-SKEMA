"""
Servicio central de finanzas, inventario y patrimonio neto de FDC-SKEMA.

Concentra las operaciones SQLite del libro único de movimientos, monedas
libres definidas por el usuario, cuentas, categorías, contactos, inventario
dual, metas de ahorro, deudas y elementos patrimoniales. Toda la aritmética
monetaria opera exclusivamente con Decimal y redondeo ROUND_HALF_UP.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP, localcontext

from fdc_skema.nucleo.base_datos import (
    DOS_DECIMALES,
    GestorBaseDatos,
    SEIS_DECIMALES,
    convertir_a_decimal,
    convertir_tasa_decimal,
    cuantizador_decimales,
    formatear_tasa_moneda,
    formatear_texto_moneda,
)
from fdc_skema.nucleo.catalogo_monedas import (
    buscar_moneda_catalogo,
    normalizar_cuotas_personalizadas,
    normalizar_programacion_pago,
)

TIPOS_MOVIMIENTO_VALIDOS = ("ingreso", "gasto", "transferencia")
ESTADOS_PAGO_VALIDOS = ("pagado", "pendiente")
FLUJOS_CATEGORIA_VALIDOS = ("ingreso", "gasto", "ahorro", "transferencia")
GRUPOS_PRESUPUESTO_VALIDOS = ("necesidad", "deseo", "ahorro", "operativo")
CLASES_INVENTARIO_VALIDAS = ("producto", "material")
RELACIONES_CONTACTO_VALIDAS = ("cliente", "proveedor", "ambos", "personal")
NATURALEZAS_PATRIMONIO_VALIDAS = ("activo", "pasivo")
MESES_AMORTIZACION_MAXIMOS = 600
CIEN_DECIMAL = Decimal("100")
UNO_TASA = Decimal("1.000000")
CERO_MONEDA = Decimal("0.00")
CERO_TASA = Decimal("0.000000")

MESES_CORTOS_ES = (
    "Ene",
    "Feb",
    "Mar",
    "Abr",
    "May",
    "Jun",
    "Jul",
    "Ago",
    "Sep",
    "Oct",
    "Nov",
    "Dic",
)

TABLAS_REFERENCIA_MONEDA = (
    ("cuentas", "cuentas"),
    ("categorias", "categorías"),
    ("movimientos", "movimientos"),
    ("inventario", "artículos de inventario"),
    ("deudas", "deudas"),
    ("elementos_patrimonio", "elementos patrimoniales"),
    ("metas_ahorro", "metas de ahorro"),
)

CONSULTAS_REFERENCIA_MONEDA: tuple[tuple[str, str], ...] = (
    ("SELECT COUNT(*) FROM cuentas WHERE codigo_moneda = ?;", "cuentas"),
    ("SELECT COUNT(*) FROM categorias WHERE codigo_moneda = ?;", "categorías"),
    ("SELECT COUNT(*) FROM movimientos WHERE codigo_moneda = ?;", "movimientos"),
    ("SELECT COUNT(*) FROM inventario WHERE codigo_moneda = ?;", "artículos de inventario"),
    ("SELECT COUNT(*) FROM deudas WHERE codigo_moneda = ?;", "deudas"),
    ("SELECT COUNT(*) FROM elementos_patrimonio WHERE codigo_moneda = ?;", "elementos patrimoniales"),
    ("SELECT COUNT(*) FROM metas_ahorro WHERE codigo_moneda = ?;", "metas de ahorro"),
)


def _cuantizar_moneda(valor: Decimal) -> Decimal:
    return valor.quantize(DOS_DECIMALES, rounding=ROUND_HALF_UP)


def _cuantizar_tasa(valor: Decimal) -> Decimal:
    return valor.quantize(SEIS_DECIMALES, rounding=ROUND_HALF_UP)


class ServicioFinanzas:
    """Ejecuta el CRUD completo y los cálculos financieros exactos sobre SQLite."""

    def __init__(self, gestor_bd: GestorBaseDatos) -> None:
        self.gestor_bd = gestor_bd

    # ------------------------------------------------------------------
    # Validaciones internas
    # ------------------------------------------------------------------
    @staticmethod
    def _validar_tipo_movimiento(tipo: str) -> str:
        tipo_limpio = tipo.strip().lower()
        if tipo_limpio not in TIPOS_MOVIMIENTO_VALIDOS:
            raise ValueError(
                "El tipo de movimiento debe ser ingreso, gasto o transferencia."
            )
        return tipo_limpio

    @staticmethod
    def _validar_estado_pago(estado_pago: str) -> str:
        estado_limpio = estado_pago.strip().lower()
        if estado_limpio not in ESTADOS_PAGO_VALIDOS:
            raise ValueError("El estado de pago debe ser pagado o pendiente.")
        return estado_limpio

    @staticmethod
    def _validar_fecha(fecha: str) -> str:
        fecha_limpia = fecha.strip()
        date.fromisoformat(fecha_limpia)
        return fecha_limpia

    @staticmethod
    def _validar_codigo_moneda(codigo: str) -> str:
        limpio = codigo.strip().upper()
        if not limpio:
            raise ValueError("El código de la moneda no puede estar vacío.")
        if len(limpio) > 12:
            raise ValueError("El código de la moneda no puede superar 12 caracteres.")
        return limpio

    @staticmethod
    def _validar_dia_mes(dia: int | None, etiqueta: str) -> int | None:
        if dia is None or dia == 0:
            return None
        valor = int(dia)
        if not 1 <= valor <= 31:
            raise ValueError(f"El {etiqueta} debe estar entre 1 y 31.")
        return valor

    @staticmethod
    def _validar_tasa_positiva(valor: str | int | Decimal) -> Decimal:
        tasa = convertir_tasa_decimal(valor)
        if tasa <= CERO_TASA:
            raise ValueError("La tasa de cambio debe ser mayor que cero.")
        return tasa

    def _resolver_codigo_moneda(self, codigo_moneda: str | None) -> str:
        if codigo_moneda and codigo_moneda.strip():
            return codigo_moneda.strip().upper()
        return str(self.obtener_moneda_principal()["codigo"])

    # ------------------------------------------------------------------
    # Monedas 100 % libres y conversión consistente
    # ------------------------------------------------------------------
    def listar_monedas(self) -> list[sqlite3.Row]:
        with self.gestor_bd.conectar() as conexion:
            return conexion.execute(
                "SELECT * FROM monedas ORDER BY es_principal DESC, codigo ASC;"
            ).fetchall()

    def obtener_mapa_monedas(self) -> dict[str, dict[str, object]]:
        mapa: dict[str, dict[str, object]] = {}
        for fila in self.listar_monedas():
            codigo = str(fila["codigo"]).strip().upper()
            tasa = convertir_tasa_decimal(fila["tasa_referencia"])
            if tasa <= CERO_TASA:
                tasa = UNO_TASA
            mapa[codigo] = {
                "codigo": codigo,
                "nombre": str(fila["nombre"]),
                "simbolo": str(fila["simbolo"]),
                "tasa_referencia": tasa,
                "es_principal": bool(fila["es_principal"]),
            }
        return mapa

    def obtener_moneda_principal(self) -> dict[str, object]:
        filas = self.listar_monedas()
        if not filas:
            return {
                "codigo": "BASE",
                "nombre": "Moneda base",
                "simbolo": "$",
                "tasa_referencia": UNO_TASA,
                "es_principal": True,
            }
        elegida = filas[0]
        tasa = convertir_tasa_decimal(elegida["tasa_referencia"])
        return {
            "codigo": str(elegida["codigo"]).strip().upper(),
            "nombre": str(elegida["nombre"]),
            "simbolo": str(elegida["simbolo"]),
            "tasa_referencia": tasa if tasa > CERO_TASA else UNO_TASA,
            "es_principal": bool(elegida["es_principal"]),
        }

    def agregar_moneda(
        self,
        codigo: str,
        nombre: str,
        simbolo: str,
        tasa_referencia: str | Decimal,
        es_principal: bool = False,
    ) -> None:
        codigo_limpio = self._validar_codigo_moneda(codigo)
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre de la moneda no puede estar vacío.")
        simbolo_limpio = simbolo.strip() or codigo_limpio
        tasa = self._validar_tasa_positiva(tasa_referencia)

        with self.gestor_bd.conectar() as conexion:
            total = int(conexion.execute("SELECT COUNT(*) FROM monedas;").fetchone()[0])
            marcar_principal = es_principal or total == 0
            if marcar_principal:
                conexion.execute("UPDATE monedas SET es_principal = 0;")
                tasa_texto = formatear_tasa_moneda(Decimal("1.00"))
            else:
                tasa_texto = formatear_tasa_moneda(tasa)
            conexion.execute(
                """
                INSERT INTO monedas (codigo, nombre, simbolo, tasa_referencia, es_principal)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(codigo) DO UPDATE SET
                    nombre = excluded.nombre,
                    simbolo = excluded.simbolo,
                    tasa_referencia = excluded.tasa_referencia,
                    es_principal = excluded.es_principal;
                """,
                (
                    codigo_limpio,
                    nombre_limpio,
                    simbolo_limpio,
                    tasa_texto,
                    1 if marcar_principal else 0,
                ),
            )
            hay_principal = int(
                conexion.execute(
                    "SELECT COUNT(*) FROM monedas WHERE es_principal = 1;"
                ).fetchone()[0]
            )
            if hay_principal == 0:
                primera = conexion.execute(
                    "SELECT codigo FROM monedas ORDER BY codigo ASC LIMIT 1;"
                ).fetchone()
                if primera is not None:
                    conexion.execute(
                        "UPDATE monedas SET es_principal = 1 WHERE codigo = ?;",
                        (str(primera["codigo"]),),
                    )

    def editar_moneda(
        self,
        codigo: str,
        nombre: str,
        simbolo: str,
        tasa_referencia: str | Decimal,
        es_principal: bool = False,
    ) -> None:
        self.agregar_moneda(codigo, nombre, simbolo, tasa_referencia, es_principal)

    def eliminar_moneda(self, codigo: str) -> None:
        codigo_limpio = self._validar_codigo_moneda(codigo)
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT es_principal FROM monedas WHERE codigo = ?;",
                (codigo_limpio,),
            ).fetchone()
            if fila is None:
                return

            for consulta_sql, etiqueta in CONSULTAS_REFERENCIA_MONEDA:
                usados = int(
                    conexion.execute(consulta_sql, (codigo_limpio,)).fetchone()[0]
                )
                if usados > 0:
                    raise ValueError(
                        f"No se puede eliminar la moneda {codigo_limpio} porque está referenciada en {etiqueta}."
                    )

            era_principal = bool(fila["es_principal"])
            conexion.execute("DELETE FROM monedas WHERE codigo = ?;", (codigo_limpio,))

            if era_principal:
                siguiente = conexion.execute(
                    "SELECT codigo FROM monedas ORDER BY codigo ASC LIMIT 1;"
                ).fetchone()
                if siguiente is not None:
                    conexion.execute(
                        "UPDATE monedas SET es_principal = 1, tasa_referencia = '1.00' WHERE codigo = ?;",
                        (str(siguiente["codigo"]),),
                    )

    def actualizar_tasas_monedas(
        self,
        tasas: dict[str, Decimal | str],
        tasas_relativas_a_principal: bool = True,
    ) -> int:
        """Actualiza tasas de referencia para las monedas definidas por el usuario."""
        actualizadas = 0
        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(
                "SELECT codigo, es_principal FROM monedas;"
            ).fetchall()
            mapa_remoto = {
                str(clave).strip().upper(): convertir_tasa_decimal(valor)
                for clave, valor in tasas.items()
            }
            for fila in filas:
                codigo = str(fila["codigo"]).strip().upper()
                if bool(fila["es_principal"]):
                    conexion.execute(
                        "UPDATE monedas SET tasa_referencia = '1.00' WHERE codigo = ?;",
                        (codigo,),
                    )
                    continue
                tasa_entrada = mapa_remoto.get(codigo)
                if tasa_entrada is None or tasa_entrada <= CERO_TASA:
                    continue
                if tasas_relativas_a_principal:
                    tasa_final = _cuantizar_tasa(Decimal("1") / tasa_entrada)
                else:
                    tasa_final = _cuantizar_tasa(tasa_entrada)
                if tasa_final <= CERO_TASA:
                    continue
                conexion.execute(
                    "UPDATE monedas SET tasa_referencia = ? WHERE codigo = ?;",
                    (formatear_tasa_moneda(tasa_final), codigo),
                )
                actualizadas += 1
        return actualizadas

    def convertir_a_moneda_principal(
        self,
        monto: Decimal | str,
        codigo_moneda: str,
        tasa_cambio_explicita: Decimal | str | None = None,
        mapa_monedas: dict[str, dict[str, object]] | None = None,
    ) -> Decimal:
        monto_dec = convertir_a_decimal(monto)
        mapa = mapa_monedas if mapa_monedas is not None else self.obtener_mapa_monedas()
        codigo_limpio = str(codigo_moneda or "").strip().upper()
        codigo_principal = next(
            (cod for cod, datos in mapa.items() if bool(datos.get("es_principal"))),
            "",
        )
        if not codigo_principal and mapa:
            codigo_principal = sorted(mapa.keys())[0]
        if codigo_limpio and codigo_limpio == codigo_principal:
            return monto_dec

        if tasa_cambio_explicita is not None and str(tasa_cambio_explicita).strip() != "":
            tasa_exp = convertir_tasa_decimal(tasa_cambio_explicita)
            if tasa_exp > CERO_TASA and tasa_exp != UNO_TASA:
                return _cuantizar_moneda(monto_dec * tasa_exp)

        datos_moneda = mapa.get(codigo_limpio)
        tasa_ref = (
            datos_moneda["tasa_referencia"]
            if datos_moneda and isinstance(datos_moneda.get("tasa_referencia"), Decimal)
            else UNO_TASA
        )
        return _cuantizar_moneda(monto_dec * tasa_ref)

    def convertir_entre_monedas(
        self,
        monto: Decimal | str | int,
        codigo_origen: str,
        codigo_destino: str,
        cache_tasas_usd: dict[str, str | Decimal] | None = None,
        decimales: int = 2,
    ) -> Decimal:
        """Convierte entre dos monedas usando la tabla `monedas` o el caché mundial base USD."""
        cuantizador = cuantizador_decimales(decimales)
        orig = str(codigo_origen or "").strip().upper()
        dest = str(codigo_destino or "").strip().upper()
        if not orig or not dest:
            raise ValueError("Indica las monedas de origen y destino.")
        try:
            monto_dec = Decimal(str(monto).strip() or "0")
        except Exception as error:
            raise ValueError("Monto inválido para conversión.") from error
        if orig == dest:
            return monto_dec.quantize(cuantizador, rounding=ROUND_HALF_UP)

        mapa_bd = self.obtener_mapa_monedas()
        mapa_usd: dict[str, Decimal] = {}
        if cache_tasas_usd:
            for clave, valor in cache_tasas_usd.items():
                tasa = convertir_tasa_decimal(valor)
                if tasa > CERO_TASA:
                    mapa_usd[str(clave).strip().upper()] = tasa
        if mapa_usd:
            mapa_usd.setdefault("USD", UNO_TASA)

        if (not mapa_usd or (orig not in mapa_usd and dest not in mapa_usd)) and (
            orig in mapa_bd and dest in mapa_bd
        ):
            tasa_orig = mapa_bd[orig]["tasa_referencia"]
            tasa_dest = mapa_bd[dest]["tasa_referencia"]
            if (
                isinstance(tasa_orig, Decimal)
                and isinstance(tasa_dest, Decimal)
                and tasa_orig > CERO_TASA
                and tasa_dest > CERO_TASA
            ):
                return (monto_dec * tasa_orig / tasa_dest).quantize(
                    cuantizador, rounding=ROUND_HALF_UP
                )

        principal = next(
            (cod for cod, datos in mapa_bd.items() if bool(datos.get("es_principal"))),
            "",
        )

        def _tasa_por_usd(codigo: str) -> Decimal | None:
            if codigo in mapa_usd:
                return mapa_usd[codigo]
            if codigo in mapa_bd and principal and principal in mapa_usd:
                tasa_ref = mapa_bd[codigo]["tasa_referencia"]
                if isinstance(tasa_ref, Decimal) and tasa_ref > CERO_TASA:
                    return mapa_usd[principal] / tasa_ref
            if codigo == "USDT":
                return UNO_TASA
            return None

        tasa_orig_usd = _tasa_por_usd(orig)
        tasa_dest_usd = _tasa_por_usd(dest)
        if tasa_orig_usd is None or tasa_dest_usd is None or tasa_orig_usd <= CERO_TASA:
            raise ValueError(f"No hay tasa disponible para convertir {orig} a {dest}.")
        return (monto_dec * tasa_dest_usd / tasa_orig_usd).quantize(
            cuantizador, rounding=ROUND_HALF_UP
        )

    # ------------------------------------------------------------------
    # Cuentas
    # ------------------------------------------------------------------
    def listar_cuentas(
        self,
        solo_activas: bool = True,
        ambito: str | None = None,
    ) -> list[sqlite3.Row]:
        sql = "SELECT * FROM cuentas"
        condiciones: list[str] = []
        parametros: list[object] = []
        if solo_activas:
            condiciones.append("activa = 1")
        if ambito:
            condiciones.append("ambito = ?")
            parametros.append(ambito.strip().lower())
        if condiciones:
            sql += " WHERE " + " AND ".join(condiciones)
        sql += " ORDER BY nombre ASC;"
        with self.gestor_bd.conectar() as conexion:
            return conexion.execute(sql, parametros).fetchall()

    def agregar_cuenta(
        self,
        nombre: str,
        tipo: str,
        ambito: str = "personal",
        codigo_moneda: str | None = None,
        saldo_inicial: str | Decimal = "0.00",
    ) -> int:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre de la cuenta no puede estar vacío.")
        moneda = self._resolver_codigo_moneda(codigo_moneda)
        with self.gestor_bd.conectar() as conexion:
            cursor = conexion.execute(
                """
                INSERT INTO cuentas (nombre, tipo, ambito, codigo_moneda, saldo_inicial)
                VALUES (?, ?, ?, ?, ?);
                """,
                (
                    nombre_limpio,
                    tipo.strip().lower() or "efectivo",
                    ambito.strip().lower() or "personal",
                    moneda,
                    formatear_texto_moneda(saldo_inicial),
                ),
            )
            return int(cursor.lastrowid or 0)

    def editar_cuenta(
        self,
        id_cuenta: int,
        nombre: str,
        tipo: str,
        ambito: str,
        codigo_moneda: str,
        activa: bool = True,
        saldo_inicial: str | Decimal | None = None,
    ) -> None:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre de la cuenta no puede estar vacío.")
        moneda = self._resolver_codigo_moneda(codigo_moneda)
        with self.gestor_bd.conectar() as conexion:
            if saldo_inicial is None:
                conexion.execute(
                    """
                    UPDATE cuentas SET
                        nombre = ?, tipo = ?, ambito = ?, codigo_moneda = ?, activa = ?
                    WHERE id = ?;
                    """,
                    (
                        nombre_limpio,
                        tipo.strip().lower() or "efectivo",
                        ambito.strip().lower() or "personal",
                        moneda,
                        1 if activa else 0,
                        id_cuenta,
                    ),
                )
            else:
                conexion.execute(
                    """
                    UPDATE cuentas SET
                        nombre = ?, tipo = ?, ambito = ?, codigo_moneda = ?,
                        saldo_inicial = ?, activa = ?
                    WHERE id = ?;
                    """,
                    (
                        nombre_limpio,
                        tipo.strip().lower() or "efectivo",
                        ambito.strip().lower() or "personal",
                        moneda,
                        formatear_texto_moneda(saldo_inicial),
                        1 if activa else 0,
                        id_cuenta,
                    ),
                )

    def eliminar_cuenta(self, id_cuenta: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            try:
                conexion.execute("DELETE FROM cuentas WHERE id = ?;", (id_cuenta,))
            except sqlite3.IntegrityError as error:
                raise ValueError(
                    "No se puede eliminar la cuenta porque ya tiene movimientos asociados."
                ) from error

    @staticmethod
    def _acumular_movimiento_en_saldos(
        saldos: dict[int, Decimal],
        monedas_cuenta: dict[int, str],
        fila: sqlite3.Row,
    ) -> None:
        monto = convertir_a_decimal(fila["monto"])
        tasa = convertir_tasa_decimal(fila["tasa_cambio"])
        if tasa <= CERO_TASA:
            tasa = UNO_TASA
        tipo = str(fila["tipo"])
        moneda_mov = str(fila["codigo_moneda"]).strip().upper()
        moneda_origen = str(fila["moneda_origen"] or "").strip().upper()
        moneda_destino = str(fila["moneda_destino"] or "").strip().upper()
        id_origen = int(fila["id_cuenta_origen"]) if fila["id_cuenta_origen"] is not None else -1
        id_destino = int(fila["id_cuenta_destino"]) if fila["id_cuenta_destino"] is not None else -1

        if tipo == "ingreso" and id_origen in saldos:
            if moneda_mov == monedas_cuenta[id_origen]:
                saldos[id_origen] += monto
            else:
                saldos[id_origen] += _cuantizar_moneda(monto * tasa)
        elif tipo == "gasto" and id_origen in saldos:
            if moneda_mov == monedas_cuenta[id_origen]:
                saldos[id_origen] -= monto
            else:
                saldos[id_origen] -= _cuantizar_moneda(monto * tasa)
        elif tipo == "transferencia":
            if id_origen in saldos:
                saldos[id_origen] -= monto
            if id_destino in saldos:
                if moneda_origen and moneda_destino and moneda_origen != moneda_destino:
                    saldos[id_destino] += _cuantizar_moneda(monto * tasa)
                else:
                    saldos[id_destino] += monto

    def _calcular_mapa_saldos_cuentas(
        self,
        filas_cuentas: list[sqlite3.Row],
    ) -> dict[int, Decimal]:
        if not filas_cuentas:
            return {}
        saldos: dict[int, Decimal] = {}
        monedas_cuenta: dict[int, str] = {}
        for fila_cta in filas_cuentas:
            cid = int(fila_cta["id"])
            saldos[cid] = convertir_a_decimal(fila_cta["saldo_inicial"])
            monedas_cuenta[cid] = str(fila_cta["codigo_moneda"]).strip().upper()

        ids_json = json.dumps(list(saldos.keys()))
        sql = """
            SELECT m.tipo,
                   m.monto,
                   m.codigo_moneda,
                   m.tasa_cambio,
                   m.id_cuenta_origen,
                   m.id_cuenta_destino,
                   co.codigo_moneda AS moneda_origen,
                   cd.codigo_moneda AS moneda_destino
            FROM movimientos m
            LEFT JOIN cuentas co ON co.id = m.id_cuenta_origen
            LEFT JOIN cuentas cd ON cd.id = m.id_cuenta_destino
            WHERE m.estado_pago = 'pagado'
              AND (
                  m.id_cuenta_origen IN (SELECT value FROM json_each(?))
                  OR m.id_cuenta_destino IN (SELECT value FROM json_each(?))
              );
        """
        with self.gestor_bd.conectar() as conexion:
            movimientos = conexion.execute(sql, (ids_json, ids_json)).fetchall()
        for mov in movimientos:
            self._acumular_movimiento_en_saldos(saldos, monedas_cuenta, mov)
        return {cid: _cuantizar_moneda(val) for cid, val in saldos.items()}

    def calcular_saldo_cuenta(self, id_cuenta: int) -> Decimal:
        """Calcula el saldo vivo exacto respetando transferencias multimoneda."""
        with self.gestor_bd.conectar() as conexion:
            fila_cuenta = conexion.execute(
                "SELECT id, saldo_inicial, codigo_moneda FROM cuentas WHERE id = ?;",
                (id_cuenta,),
            ).fetchone()
            if fila_cuenta is None:
                raise ValueError("La cuenta indicada no existe.")
        mapa = self._calcular_mapa_saldos_cuentas([fila_cuenta])
        return mapa.get(int(id_cuenta), CERO_MONEDA)

    def _resolver_meta_moneda(
        self,
        codigo: str,
        mapa_monedas: dict[str, dict[str, object]],
    ) -> tuple[str, str]:
        cod = str(codigo or "").strip().upper()
        if cod in mapa_monedas:
            return cod, str(mapa_monedas[cod].get("simbolo") or cod)
        meta = buscar_moneda_catalogo(cod)
        if meta is not None:
            return cod, meta.simbolo
        principal = self.obtener_moneda_principal()
        return str(principal["codigo"]).strip().upper(), str(principal["simbolo"])

    def obtener_saldos_cuentas(
        self,
        ambito: str | None = None,
        codigo_moneda_base: str | None = None,
        cache_tasas_usd: dict[str, object] | None = None,
    ) -> list[dict[str, object]]:
        filas = self.listar_cuentas(solo_activas=False, ambito=ambito)
        mapa_monedas = self.obtener_mapa_monedas()
        usar_base_personalizada = bool(codigo_moneda_base) or bool(cache_tasas_usd)
        cod_base = ""
        if usar_base_personalizada:
            cod_base, _ = self._resolver_meta_moneda(
                codigo_moneda_base or str(self.obtener_moneda_principal()["codigo"]),
                mapa_monedas,
            )
        mapa_saldos = self._calcular_mapa_saldos_cuentas(filas)
        salida: list[dict[str, object]] = []
        for fila in filas:
            id_cuenta = int(fila["id"])
            codigo_moneda = str(fila["codigo_moneda"]).strip().upper()
            saldo = mapa_saldos.get(id_cuenta, CERO_MONEDA)
            saldo_ini = convertir_a_decimal(fila["saldo_inicial"])
            datos_moneda = mapa_monedas.get(codigo_moneda, {})
            simbolo = str(datos_moneda.get("simbolo") or codigo_moneda)
            if usar_base_personalizada:
                try:
                    saldo_principal = self.convertir_entre_monedas(
                        saldo,
                        codigo_moneda,
                        cod_base,
                        cache_tasas_usd=cache_tasas_usd,
                        decimales=2,
                    )
                    saldo_ini_principal = self.convertir_entre_monedas(
                        saldo_ini,
                        codigo_moneda,
                        cod_base,
                        cache_tasas_usd=cache_tasas_usd,
                        decimales=2,
                    )
                except ValueError:
                    saldo_principal = self.convertir_a_moneda_principal(
                        saldo,
                        codigo_moneda,
                        mapa_monedas=mapa_monedas,
                    )
                    saldo_ini_principal = self.convertir_a_moneda_principal(
                        saldo_ini,
                        codigo_moneda,
                        mapa_monedas=mapa_monedas,
                    )
            else:
                saldo_principal = self.convertir_a_moneda_principal(
                    saldo,
                    codigo_moneda,
                    mapa_monedas=mapa_monedas,
                )
                saldo_ini_principal = self.convertir_a_moneda_principal(
                    saldo_ini,
                    codigo_moneda,
                    mapa_monedas=mapa_monedas,
                )
            salida.append(
                {
                    "id": id_cuenta,
                    "nombre": str(fila["nombre"]),
                    "tipo": str(fila["tipo"]),
                    "ambito": str(fila["ambito"]),
                    "codigo_moneda": codigo_moneda,
                    "simbolo_moneda": simbolo,
                    "saldo_inicial": saldo_ini,
                    "saldo_inicial_en_principal": saldo_ini_principal,
                    "saldo_actual": saldo,
                    "saldo_en_principal": saldo_principal,
                    "activa": bool(fila["activa"]),
                }
            )
        return salida

    def _ejecutar_listado_catalogo(
        self,
        consulta_sql: str,
        filtro_primario: str | None,
        ambito: str | None,
    ) -> list[sqlite3.Row]:
        primario = filtro_primario.strip().lower() if filtro_primario else None
        amb = ambito.strip().lower() if ambito else None
        with self.gestor_bd.conectar() as conexion:
            return conexion.execute(consulta_sql, (primario, primario, amb, amb)).fetchall()

    # ------------------------------------------------------------------
    # Categorías
    # ------------------------------------------------------------------
    def listar_categorias(
        self,
        flujo: str | None = None,
        ambito: str | None = None,
    ) -> list[sqlite3.Row]:
        sql = """
            SELECT * FROM categorias
            WHERE (? IS NULL OR flujo = ?)
              AND (? IS NULL OR ambito = ?)
            ORDER BY flujo ASC, nombre ASC;
        """
        return self._ejecutar_listado_catalogo(sql, flujo, ambito)

    def agregar_categoria(
        self,
        nombre: str,
        flujo: str,
        ambito: str = "personal",
        grupo_presupuesto: str = "necesidad",
        presupuesto_mensual: str | Decimal = "0.00",
        dia_vencimiento: int | None = None,
        codigo_moneda: str | None = None,
        frecuencia_recurrencia: str | None = None,
        mes_recurrencia: int | None = None,
        fechas_personalizadas: str = "",
    ) -> int:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre de la categoría no puede estar vacío.")
        flujo_limpio = flujo.strip().lower()
        if flujo_limpio not in FLUJOS_CATEGORIA_VALIDOS:
            raise ValueError("El flujo de la categoría debe ser ingreso, gasto, ahorro o transferencia.")
        grupo_limpio = grupo_presupuesto.strip().lower() or "necesidad"
        moneda = self._resolver_codigo_moneda(codigo_moneda)
        frec_norm, dia_norm, mes_norm, fechas_norm = normalizar_programacion_pago(
            frecuencia_recurrencia,
            dia_vencimiento,
            mes_recurrencia,
            fechas_personalizadas,
        )

        with self.gestor_bd.conectar() as conexion:
            cursor = conexion.execute(
                """
                INSERT INTO categorias
                (nombre, flujo, ambito, grupo_presupuesto, presupuesto_mensual,
                 dia_vencimiento, codigo_moneda, frecuencia_recurrencia, mes_recurrencia,
                 fechas_personalizadas)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    nombre_limpio,
                    flujo_limpio,
                    ambito.strip().lower() or "personal",
                    grupo_limpio,
                    formatear_texto_moneda(presupuesto_mensual),
                    dia_norm,
                    moneda,
                    frec_norm,
                    mes_norm,
                    fechas_norm,
                ),
            )
            return int(cursor.lastrowid or 0)

    def editar_categoria(
        self,
        id_categoria: int,
        nombre: str,
        flujo: str,
        ambito: str,
        grupo_presupuesto: str,
        presupuesto_mensual: str | Decimal = "0.00",
        dia_vencimiento: int | None = None,
        codigo_moneda: str | None = None,
        frecuencia_recurrencia: str | None = None,
        mes_recurrencia: int | None = None,
        fechas_personalizadas: str = "",
    ) -> None:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre de la categoría no puede estar vacío.")
        flujo_limpio = flujo.strip().lower()
        if flujo_limpio not in FLUJOS_CATEGORIA_VALIDOS:
            raise ValueError("El flujo de la categoría debe ser ingreso, gasto, ahorro o transferencia.")
        grupo_limpio = grupo_presupuesto.strip().lower() or "necesidad"
        frec_norm, dia_norm, mes_norm, fechas_norm = normalizar_programacion_pago(
            frecuencia_recurrencia,
            dia_vencimiento,
            mes_recurrencia,
            fechas_personalizadas,
        )

        with self.gestor_bd.conectar() as conexion:
            if codigo_moneda is None:
                fila_actual = conexion.execute(
                    "SELECT codigo_moneda FROM categorias WHERE id = ?;",
                    (id_categoria,),
                ).fetchone()
                moneda_actual = (
                    str(fila_actual["codigo_moneda"]).strip().upper()
                    if fila_actual is not None and fila_actual["codigo_moneda"]
                    else ""
                )
                moneda = moneda_actual or self._resolver_codigo_moneda(None)
            else:
                moneda = self._resolver_codigo_moneda(codigo_moneda)

            conexion.execute(
                """
                UPDATE categorias SET
                    nombre = ?, flujo = ?, ambito = ?, grupo_presupuesto = ?,
                    presupuesto_mensual = ?, dia_vencimiento = ?, codigo_moneda = ?,
                    frecuencia_recurrencia = ?, mes_recurrencia = ?, fechas_personalizadas = ?
                WHERE id = ?;
                """,
                (
                    nombre_limpio,
                    flujo_limpio,
                    ambito.strip().lower() or "personal",
                    grupo_limpio,
                    formatear_texto_moneda(presupuesto_mensual),
                    dia_norm,
                    moneda,
                    frec_norm,
                    mes_norm,
                    fechas_norm,
                    id_categoria,
                ),
            )

    def eliminar_categoria(self, id_categoria: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            try:
                conexion.execute("DELETE FROM categorias WHERE id = ?;", (id_categoria,))
            except sqlite3.IntegrityError as error:
                raise ValueError(
                    "No se puede eliminar la categoría porque ya tiene movimientos asociados."
                ) from error

    def gasto_categoria_mes(
        self,
        id_categoria: int,
        anio: int,
        mes: int,
        en_moneda_principal: bool = False,
    ) -> Decimal:
        prefijo_mes = f"{anio:04d}-{mes:02d}"
        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(
                """
                SELECT monto, codigo_moneda, tasa_cambio
                FROM movimientos
                WHERE id_categoria = ?
                  AND tipo = 'gasto'
                  AND estado_pago = 'pagado'
                  AND substr(fecha, 1, 7) = ?;
                """,
                (id_categoria, prefijo_mes),
            ).fetchall()

        total = CERO_MONEDA
        if en_moneda_principal:
            mapa = self.obtener_mapa_monedas()
            for fila in filas:
                total += self.convertir_a_moneda_principal(
                    fila["monto"],
                    str(fila["codigo_moneda"]),
                    fila["tasa_cambio"],
                    mapa_monedas=mapa,
                )
        else:
            for fila in filas:
                total += convertir_a_decimal(fila["monto"])
        return _cuantizar_moneda(total)

    # ------------------------------------------------------------------
    # Contactos
    # ------------------------------------------------------------------
    def listar_contactos(
        self,
        tipo_relacion: str | None = None,
        ambito: str | None = None,
    ) -> list[sqlite3.Row]:
        sql = """
            SELECT * FROM contactos
            WHERE (? IS NULL OR tipo_relacion = ?)
              AND (? IS NULL OR ambito = ?)
            ORDER BY nombre ASC;
        """
        return self._ejecutar_listado_catalogo(sql, tipo_relacion, ambito)

    def agregar_contacto(
        self,
        nombre: str,
        tipo_relacion: str = "cliente",
        identificacion: str = "",
        telefono: str = "",
        correo: str = "",
        direccion: str = "",
        notas: str = "",
        ambito: str = "negocio",
        telegram: str = "",
    ) -> int:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre del contacto no puede estar vacío.")
        relacion = tipo_relacion.strip().lower() or "cliente"
        if relacion not in RELACIONES_CONTACTO_VALIDAS:
            raise ValueError(
                "El tipo de relación debe ser cliente, proveedor, ambos o personal."
            )
        with self.gestor_bd.conectar() as conexion:
            cursor = conexion.execute(
                """
                INSERT INTO contactos
                (nombre, tipo_relacion, ambito, identificacion, telefono, correo, telegram, direccion, notas)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    nombre_limpio,
                    relacion,
                    ambito.strip().lower() or "negocio",
                    identificacion.strip(),
                    telefono.strip(),
                    correo.strip(),
                    telegram.strip(),
                    direccion.strip(),
                    notas.strip(),
                ),
            )
            return int(cursor.lastrowid or 0)

    def editar_contacto(
        self,
        id_contacto: int,
        nombre: str,
        tipo_relacion: str,
        identificacion: str = "",
        telefono: str = "",
        correo: str = "",
        direccion: str = "",
        notas: str = "",
        ambito: str | None = None,
        telegram: str = "",
    ) -> None:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre del contacto no puede estar vacío.")
        relacion = tipo_relacion.strip().lower() or "cliente"
        if relacion not in RELACIONES_CONTACTO_VALIDAS:
            raise ValueError(
                "El tipo de relación debe ser cliente, proveedor, ambos o personal."
            )
        with self.gestor_bd.conectar() as conexion:
            if ambito is None:
                conexion.execute(
                    """
                    UPDATE contactos SET
                        nombre = ?, tipo_relacion = ?, identificacion = ?, telefono = ?,
                        correo = ?, telegram = ?, direccion = ?, notas = ?
                    WHERE id = ?;
                    """,
                    (
                        nombre_limpio,
                        relacion,
                        identificacion.strip(),
                        telefono.strip(),
                        correo.strip(),
                        telegram.strip(),
                        direccion.strip(),
                        notas.strip(),
                        id_contacto,
                    ),
                )
            else:
                conexion.execute(
                    """
                    UPDATE contactos SET
                        nombre = ?, tipo_relacion = ?, ambito = ?, identificacion = ?,
                        telefono = ?, correo = ?, telegram = ?, direccion = ?, notas = ?
                    WHERE id = ?;
                    """,
                    (
                        nombre_limpio,
                        relacion,
                        ambito.strip().lower() or "negocio",
                        identificacion.strip(),
                        telefono.strip(),
                        correo.strip(),
                        telegram.strip(),
                        direccion.strip(),
                        notas.strip(),
                        id_contacto,
                    ),
                )

    def eliminar_contacto(self, id_contacto: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            try:
                conexion.execute("DELETE FROM contactos WHERE id = ?;", (id_contacto,))
            except sqlite3.IntegrityError as error:
                raise ValueError(
                    "No se puede eliminar el contacto porque ya tiene movimientos o artículos asociados."
                ) from error

    # ------------------------------------------------------------------
    # Inventario dual (productos y materiales)
    # ------------------------------------------------------------------
    def listar_inventario(
        self,
        clase: str | None = None,
        solo_bajo_minimo: bool = False,
        ambito: str | None = None,
    ) -> list[sqlite3.Row]:
        sql = "SELECT * FROM inventario"
        condiciones: list[str] = []
        parametros: list[object] = []
        if clase:
            condiciones.append("clase = ?")
            parametros.append(clase.strip().lower())
        if ambito:
            condiciones.append("ambito = ?")
            parametros.append(ambito.strip().lower())
        if condiciones:
            sql += " WHERE " + " AND ".join(condiciones)
        sql += " ORDER BY nombre ASC;"
        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(sql, parametros).fetchall()
        if not solo_bajo_minimo:
            return filas
        return [
            fila
            for fila in filas
            if convertir_a_decimal(fila["existencia_actual"])
            <= convertir_a_decimal(fila["existencia_minima"])
        ]

    def agregar_articulo(
        self,
        nombre: str,
        clase: str = "producto",
        codigo: str = "",
        existencia_actual: str | Decimal = "0.00",
        existencia_minima: str | Decimal = "0.00",
        costo_unitario: str | Decimal = "0.00",
        precio_venta: str | Decimal = "0.00",
        codigo_moneda: str | None = None,
        ambito: str = "negocio",
        unidad: str = "unidad",
        id_proveedor: int | None = None,
    ) -> int:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre del artículo no puede estar vacío.")
        clase_limpia = clase.strip().lower()
        if clase_limpia not in CLASES_INVENTARIO_VALIDAS:
            raise ValueError("La clase del artículo debe ser producto o material.")
        moneda = self._resolver_codigo_moneda(codigo_moneda)

        with self.gestor_bd.conectar() as conexion:
            cursor = conexion.execute(
                """
                INSERT INTO inventario
                (codigo, nombre, clase, ambito, unidad, existencia_actual,
                 existencia_minima, costo_unitario, precio_venta, id_proveedor, codigo_moneda)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    codigo.strip() or None,
                    nombre_limpio,
                    clase_limpia,
                    ambito.strip().lower() or "negocio",
                    unidad.strip() or "unidad",
                    formatear_texto_moneda(existencia_actual),
                    formatear_texto_moneda(existencia_minima),
                    formatear_texto_moneda(costo_unitario),
                    formatear_texto_moneda(precio_venta),
                    int(id_proveedor) if id_proveedor else None,
                    moneda,
                ),
            )
            return int(cursor.lastrowid or 0)

    def editar_articulo(
        self,
        id_articulo: int,
        nombre: str,
        clase: str,
        codigo: str = "",
        existencia_actual: str | Decimal = "0.00",
        existencia_minima: str | Decimal = "0.00",
        costo_unitario: str | Decimal = "0.00",
        precio_venta: str | Decimal = "0.00",
        codigo_moneda: str | None = None,
        ambito: str | None = None,
        unidad: str | None = None,
        id_proveedor: int | None = None,
    ) -> None:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre del artículo no puede estar vacío.")
        clase_limpia = clase.strip().lower()
        if clase_limpia not in CLASES_INVENTARIO_VALIDAS:
            raise ValueError("La clase del artículo debe ser producto o material.")
        with self.gestor_bd.conectar() as conexion:
            actual = conexion.execute(
                "SELECT ambito, unidad, id_proveedor, codigo_moneda FROM inventario WHERE id = ?;",
                (id_articulo,),
            ).fetchone()
            if actual is None:
                raise ValueError("El artículo de inventario indicado no existe.")
            moneda = self._resolver_codigo_moneda(codigo_moneda or str(actual["codigo_moneda"]))
            ambito_final = str(actual["ambito"]) if ambito is None else (ambito.strip().lower() or "negocio")
            unidad_final = str(actual["unidad"]) if unidad is None else (unidad.strip() or "unidad")
            proveedor_final = actual["id_proveedor"] if id_proveedor is None else (int(id_proveedor) or None)

            conexion.execute(
                """
                UPDATE inventario SET
                    codigo = ?, nombre = ?, clase = ?, ambito = ?, unidad = ?,
                    existencia_actual = ?, existencia_minima = ?, costo_unitario = ?,
                    precio_venta = ?, id_proveedor = ?, codigo_moneda = ?
                WHERE id = ?;
                """,
                (
                    codigo.strip() or None,
                    nombre_limpio,
                    clase_limpia,
                    ambito_final,
                    unidad_final,
                    formatear_texto_moneda(existencia_actual),
                    formatear_texto_moneda(existencia_minima),
                    formatear_texto_moneda(costo_unitario),
                    formatear_texto_moneda(precio_venta),
                    proveedor_final,
                    moneda,
                    id_articulo,
                ),
            )

    def eliminar_articulo(self, id_articulo: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            try:
                conexion.execute("DELETE FROM inventario WHERE id = ?;", (id_articulo,))
            except sqlite3.IntegrityError as error:
                raise ValueError(
                    "No se puede eliminar el artículo porque ya tiene movimientos asociados."
                ) from error

    def resumen_inventario(self, ambito: str | None = None) -> dict[str, object]:
        articulos = self.listar_inventario(ambito=ambito)
        mapa = self.obtener_mapa_monedas()
        valor_costo = CERO_MONEDA
        valor_venta = CERO_MONEDA
        bajo_minimo: list[dict[str, object]] = []
        for art in articulos:
            existencia = convertir_a_decimal(art["existencia_actual"])
            minimo = convertir_a_decimal(art["existencia_minima"])
            costo = convertir_a_decimal(art["costo_unitario"])
            precio = convertir_a_decimal(art["precio_venta"])
            moneda = str(art["codigo_moneda"])
            valor_costo += self.convertir_a_moneda_principal(
                existencia * costo, moneda, mapa_monedas=mapa
            )
            valor_venta += self.convertir_a_moneda_principal(
                existencia * precio, moneda, mapa_monedas=mapa
            )
            if existencia <= minimo:
                bajo_minimo.append(dict(art))
        valor_costo = _cuantizar_moneda(valor_costo)
        valor_venta = _cuantizar_moneda(valor_venta)
        return {
            "total_articulos": len(articulos),
            "valor_costo": valor_costo,
            "valor_venta": valor_venta,
            "margen_esperado": _cuantizar_moneda(valor_venta - valor_costo),
            "bajo_minimo": bajo_minimo,
        }

    @staticmethod
    def _ajustar_existencia(
        conexion: object,
        id_articulo: int,
        delta: Decimal,
    ) -> None:
        fila = conexion.execute(
            "SELECT existencia_actual FROM inventario WHERE id = ?;", (id_articulo,)
        ).fetchone()
        if fila is None:
            raise ValueError("El artículo de inventario indicado no existe.")
        nueva = _cuantizar_moneda(convertir_a_decimal(fila["existencia_actual"]) + delta)
        conexion.execute(
            "UPDATE inventario SET existencia_actual = ? WHERE id = ?;",
            (formatear_texto_moneda(nueva), id_articulo),
        )

    # ------------------------------------------------------------------
    # Movimientos, abonos parciales e impuestos
    # ------------------------------------------------------------------
    def listar_movimientos(self, filtros: dict[str, object] | None = None) -> list[sqlite3.Row]:
        sql = """
            SELECT m.*,
                   c.nombre  AS categoria_nombre,
                   co.nombre AS cuenta_origen_nombre,
                   cd.nombre AS cuenta_destino_nombre,
                   k.nombre  AS contacto_nombre,
                   i.nombre  AS articulo_nombre
            FROM movimientos m
            LEFT JOIN categorias c  ON c.id = m.id_categoria
            LEFT JOIN cuentas co    ON co.id = m.id_cuenta_origen
            LEFT JOIN cuentas cd    ON cd.id = m.id_cuenta_destino
            LEFT JOIN contactos k   ON k.id = m.id_contacto
            LEFT JOIN inventario i  ON i.id = m.id_articulo_inventario
        """
        condiciones: list[str] = []
        parametros: list[object] = []
        datos = filtros or {}

        if datos.get("ambito"):
            condiciones.append("m.ambito = ?")
            parametros.append(str(datos["ambito"]).strip().lower())
        if datos.get("tipo"):
            condiciones.append("m.tipo = ?")
            parametros.append(str(datos["tipo"]).strip().lower())
        if datos.get("estado_pago"):
            condiciones.append("m.estado_pago = ?")
            parametros.append(str(datos["estado_pago"]).strip().lower())
        if datos.get("id_categoria"):
            condiciones.append("m.id_categoria = ?")
            parametros.append(int(datos["id_categoria"]))
        if datos.get("id_cuenta"):
            condiciones.append("(m.id_cuenta_origen = ? OR m.id_cuenta_destino = ?)")
            parametros.append(int(datos["id_cuenta"]))
            parametros.append(int(datos["id_cuenta"]))
        if datos.get("desde"):
            condiciones.append("m.fecha >= ?")
            parametros.append(str(datos["desde"]))
        if datos.get("hasta"):
            condiciones.append("m.fecha <= ?")
            parametros.append(str(datos["hasta"]))
        if datos.get("texto"):
            condiciones.append(
                "(m.descripcion LIKE ? OR m.etiqueta LIKE ? OR c.nombre LIKE ? OR m.referencia LIKE ?)"
            )
            marcador = f"%{str(datos['texto']).strip()}%"
            parametros.extend([marcador, marcador, marcador, marcador])

        if condiciones:
            sql += " WHERE " + " AND ".join(condiciones)
        sql += " ORDER BY m.fecha DESC, m.id DESC;"

        with self.gestor_bd.conectar() as conexion:
            return conexion.execute(sql, parametros).fetchall()

    def agregar_movimiento(
        self,
        fecha: str,
        tipo: str,
        id_cuenta_origen: int,
        monto: str | Decimal,
        ambito: str = "personal",
        estado_pago: str = "pagado",
        id_categoria: int | None = None,
        id_cuenta_destino: int | None = None,
        id_contacto: int | None = None,
        id_articulo_inventario: int | None = None,
        cantidad: str | Decimal = "1.00",
        porcentaje_impuesto: str | Decimal = "0.00",
        codigo_moneda: str | None = None,
        tasa_cambio: str | Decimal = "1.00",
        cuota_actual: int | None = None,
        cuotas_totales: int | None = None,
        descripcion: str = "",
        etiqueta: str = "",
        huella_importacion: str | None = None,
        fecha_pago: str = "",
        monto_abonado: str | Decimal | None = None,
        porcentaje_descuento: str | Decimal = "0.00",
        medio_pago: str = "",
        referencia: str = "",
    ) -> int:
        fecha_limpia = self._validar_fecha(fecha)
        tipo_limpio = self._validar_tipo_movimiento(tipo)
        estado_limpio = self._validar_estado_pago(estado_pago)
        tasa_dec = self._validar_tasa_positiva(tasa_cambio)
        monto_dec = convertir_a_decimal(monto)
        moneda = self._resolver_codigo_moneda(codigo_moneda)

        if tipo_limpio == "transferencia":
            if id_cuenta_destino is None:
                raise ValueError("Una transferencia requiere cuenta de destino.")
            if int(id_cuenta_destino) == int(id_cuenta_origen):
                raise ValueError("La cuenta de origen y destino no pueden ser la misma.")
        else:
            id_cuenta_destino = None

        if estado_limpio == "pagado":
            fecha_pago_final = self._validar_fecha(fecha_pago) if fecha_pago.strip() else fecha_limpia
            abonado_final = monto_dec
        else:
            fecha_pago_final = self._validar_fecha(fecha_pago) if fecha_pago.strip() else ""
            abonado_final = (
                convertir_a_decimal(monto_abonado)
                if monto_abonado is not None
                else CERO_MONEDA
            )

        with self.gestor_bd.conectar() as conexion:
            cursor = conexion.execute(
                """
                INSERT INTO movimientos (
                    fecha, fecha_pago, tipo, ambito, estado_pago, id_categoria,
                    id_cuenta_origen, id_cuenta_destino, id_contacto,
                    id_articulo_inventario, cantidad, monto, monto_abonado,
                    porcentaje_impuesto, porcentaje_descuento, medio_pago, referencia,
                    codigo_moneda, tasa_cambio, cuota_actual, cuotas_totales,
                    descripcion, etiqueta, huella_importacion
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    fecha_limpia,
                    fecha_pago_final,
                    tipo_limpio,
                    ambito.strip().lower() or "personal",
                    estado_limpio,
                    int(id_categoria) if id_categoria else None,
                    int(id_cuenta_origen),
                    int(id_cuenta_destino) if id_cuenta_destino else None,
                    int(id_contacto) if id_contacto else None,
                    int(id_articulo_inventario) if id_articulo_inventario else None,
                    formatear_texto_moneda(cantidad),
                    formatear_texto_moneda(monto_dec),
                    formatear_texto_moneda(abonado_final),
                    formatear_texto_moneda(porcentaje_impuesto),
                    formatear_texto_moneda(porcentaje_descuento),
                    medio_pago.strip(),
                    referencia.strip(),
                    moneda,
                    formatear_tasa_moneda(tasa_dec),
                    int(cuota_actual) if cuota_actual else None,
                    int(cuotas_totales) if cuotas_totales else None,
                    descripcion.strip(),
                    etiqueta.strip(),
                    huella_importacion,
                ),
            )
            id_movimiento = int(cursor.lastrowid or 0)

            if estado_limpio == "pagado" and id_articulo_inventario:
                delta = convertir_a_decimal(cantidad)
                delta = -delta if tipo_limpio == "ingreso" else abs(delta)
                self._ajustar_existencia(conexion, int(id_articulo_inventario), delta)

            return id_movimiento

    def agregar_movimientos_programados(
        self,
        datos_base: dict[str, object],
        cuotas: list[dict[str, object]],
    ) -> list[int]:
        """Registra en una única transacción atómica una serie de movimientos por fecha/cuota."""
        plan = normalizar_cuotas_personalizadas(cuotas)
        if not plan:
            raise ValueError("Debes indicar al menos una fecha de pago para programar el movimiento.")
        total = len(plan)
        hoy_iso = date.today().isoformat()
        estado_base = str(datos_base.get("estado_pago") or "pendiente")
        desc_base = str(datos_base.get("descripcion") or "").strip()
        ids_creados: list[int] = []
        with self.gestor_bd.conectar():
            for item in plan:
                indice = int(item["cuota"])
                fecha_cuota = str(item["fecha"])
                monto_cuota = str(item["monto"]) if item["monto"] else str(datos_base.get("monto", "0.00"))
                estado_cuota = estado_base
                if total > 1 and estado_base == "pagado" and fecha_cuota > hoy_iso:
                    estado_cuota = "pendiente"
                desc_cuota = desc_base
                if total > 1:
                    desc_cuota = f"{desc_base} (Cuota {indice}/{total})" if desc_base else f"Cuota {indice}/{total}"
                carga = dict(datos_base)
                carga.update(
                    {
                        "fecha": fecha_cuota,
                        "monto": monto_cuota,
                        "estado_pago": estado_cuota,
                        "descripcion": desc_cuota,
                        "cuota_actual": indice if total > 1 else datos_base.get("cuota_actual"),
                        "cuotas_totales": total if total > 1 else datos_base.get("cuotas_totales"),
                    }
                )
                ids_creados.append(self.agregar_movimiento(**carga))
        return ids_creados

    def editar_movimiento(self, id_movimiento: int, nuevos_datos: dict[str, object]) -> None:
        campos_editables = {
            "fecha", "fecha_pago", "tipo", "ambito", "estado_pago", "id_categoria",
            "id_cuenta_origen", "id_cuenta_destino", "id_contacto",
            "id_articulo_inventario", "cantidad", "monto", "monto_abonado",
            "porcentaje_impuesto", "porcentaje_descuento", "medio_pago", "referencia",
            "codigo_moneda", "tasa_cambio", "cuota_actual", "cuotas_totales",
            "descripcion", "etiqueta", "huella_importacion",
        }
        desconocidas = set(nuevos_datos) - campos_editables
        if desconocidas:
            raise ValueError(f"Campo desconocido para edición: {sorted(desconocidas)}")

        with self.gestor_bd.conectar() as conexion:
            fila_anterior = conexion.execute(
                "SELECT * FROM movimientos WHERE id = ?;", (id_movimiento,)
            ).fetchone()
            if fila_anterior is None:
                raise ValueError("El movimiento indicado no existe.")

            combinados = {clave: fila_anterior[clave] for clave in fila_anterior.keys()}
            combinados.update(nuevos_datos)

            fecha_limpia = self._validar_fecha(str(combinados["fecha"]))
            tipo_limpio = self._validar_tipo_movimiento(str(combinados["tipo"]))
            estado_limpio = self._validar_estado_pago(str(combinados["estado_pago"]))
            tasa_dec = self._validar_tasa_positiva(str(combinados.get("tasa_cambio", "1.00")))
            monto_dec = convertir_a_decimal(str(combinados.get("monto", "0.00")))
            id_destino = combinados.get("id_cuenta_destino")
            if tipo_limpio == "transferencia":
                if id_destino is None:
                    raise ValueError("Una transferencia requiere cuenta de destino.")
                if int(id_destino) == int(combinados["id_cuenta_origen"]):
                    raise ValueError("La cuenta de origen y destino no pueden ser la misma.")
            else:
                id_destino = None

            fecha_pago_txt = str(combinados.get("fecha_pago") or "").strip()
            if estado_limpio == "pagado":
                fecha_pago_final = self._validar_fecha(fecha_pago_txt) if fecha_pago_txt else fecha_limpia
                abonado_final = monto_dec
            else:
                fecha_pago_final = self._validar_fecha(fecha_pago_txt) if fecha_pago_txt else ""
                abonado_final = convertir_a_decimal(str(combinados.get("monto_abonado", "0.00")))

            if (
                fila_anterior["estado_pago"] == "pagado"
                and fila_anterior["id_articulo_inventario"]
            ):
                delta_previo = convertir_a_decimal(fila_anterior["cantidad"])
                if fila_anterior["tipo"] == "ingreso":
                    self._ajustar_existencia(
                        conexion, int(fila_anterior["id_articulo_inventario"]), delta_previo
                    )
                else:
                    self._ajustar_existencia(
                        conexion, int(fila_anterior["id_articulo_inventario"]), -abs(delta_previo)
                    )

            conexion.execute(
                """
                UPDATE movimientos SET
                    fecha = ?, fecha_pago = ?, tipo = ?, ambito = ?, estado_pago = ?,
                    id_categoria = ?, id_cuenta_origen = ?, id_cuenta_destino = ?,
                    id_contacto = ?, id_articulo_inventario = ?, cantidad = ?, monto = ?,
                    monto_abonado = ?, porcentaje_impuesto = ?, porcentaje_descuento = ?,
                    medio_pago = ?, referencia = ?, codigo_moneda = ?, tasa_cambio = ?,
                    cuota_actual = ?, cuotas_totales = ?, descripcion = ?,
                    etiqueta = ?, huella_importacion = ?
                WHERE id = ?;
                """,
                (
                    fecha_limpia,
                    fecha_pago_final,
                    tipo_limpio,
                    str(combinados["ambito"]).strip().lower() or "personal",
                    estado_limpio,
                    int(combinados["id_categoria"]) if combinados.get("id_categoria") else None,
                    int(combinados["id_cuenta_origen"]),
                    int(id_destino) if id_destino else None,
                    int(combinados["id_contacto"]) if combinados.get("id_contacto") else None,
                    int(combinados["id_articulo_inventario"])
                    if combinados.get("id_articulo_inventario")
                    else None,
                    formatear_texto_moneda(str(combinados.get("cantidad", "1.00"))),
                    formatear_texto_moneda(monto_dec),
                    formatear_texto_moneda(abonado_final),
                    formatear_texto_moneda(str(combinados.get("porcentaje_impuesto", "0.00"))),
                    formatear_texto_moneda(str(combinados.get("porcentaje_descuento", "0.00"))),
                    str(combinados.get("medio_pago") or "").strip(),
                    str(combinados.get("referencia") or "").strip(),
                    self._resolver_codigo_moneda(str(combinados.get("codigo_moneda") or "")),
                    formatear_tasa_moneda(tasa_dec),
                    int(combinados["cuota_actual"]) if combinados.get("cuota_actual") else None,
                    int(combinados["cuotas_totales"]) if combinados.get("cuotas_totales") else None,
                    str(combinados.get("descripcion") or "").strip(),
                    str(combinados.get("etiqueta") or "").strip(),
                    combinados.get("huella_importacion"),
                    id_movimiento,
                ),
            )

            if estado_limpio == "pagado" and combinados.get("id_articulo_inventario"):
                delta = convertir_a_decimal(str(combinados.get("cantidad", "1.00")))
                delta = -delta if tipo_limpio == "ingreso" else abs(delta)
                self._ajustar_existencia(
                    conexion, int(combinados["id_articulo_inventario"]), delta
                )

    def eliminar_movimiento(self, id_movimiento: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM movimientos WHERE id = ?;", (id_movimiento,)
            ).fetchone()
            if fila is None:
                raise ValueError("El movimiento indicado no existe.")

            if fila["estado_pago"] == "pagado" and fila["id_articulo_inventario"]:
                delta = convertir_a_decimal(fila["cantidad"])
                if fila["tipo"] == "ingreso":
                    self._ajustar_existencia(
                        conexion, int(fila["id_articulo_inventario"]), delta
                    )
                else:
                    self._ajustar_existencia(
                        conexion, int(fila["id_articulo_inventario"]), -abs(delta)
                    )

            conexion.execute("DELETE FROM movimientos WHERE id = ?;", (id_movimiento,))

    def marcar_pagado(self, id_movimiento: int) -> None:
        fecha_hoy = date.today().isoformat()
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM movimientos WHERE id = ?;", (id_movimiento,)
            ).fetchone()
            if fila is None:
                raise ValueError("El movimiento indicado no existe.")
            if fila["estado_pago"] == "pagado":
                return

            conexion.execute(
                """
                UPDATE movimientos
                SET estado_pago = 'pagado', fecha_pago = ?, monto_abonado = monto
                WHERE id = ?;
                """,
                (fecha_hoy, id_movimiento),
            )

            if fila["id_articulo_inventario"]:
                delta = convertir_a_decimal(fila["cantidad"])
                delta = -delta if fila["tipo"] == "ingreso" else abs(delta)
                self._ajustar_existencia(conexion, int(fila["id_articulo_inventario"]), delta)

            from fdc_skema.nucleo.servicio_documentos import ServicioDocumentos

            ServicioDocumentos.sincronizar_documento_por_movimiento_pagado(
                conexion, id_movimiento
            )

    def liquidar_movimiento_pendiente(self, id_movimiento: int, fecha_pago: str) -> None:
        fecha_limpia = self._validar_fecha(fecha_pago)
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM movimientos WHERE id = ?;", (id_movimiento,)
            ).fetchone()
            if fila is None:
                raise ValueError("El movimiento indicado no existe.")
            if fila["estado_pago"] == "pagado":
                return
            conexion.execute(
                """
                UPDATE movimientos
                SET estado_pago = 'pagado', fecha = ?, fecha_pago = ?, monto_abonado = monto
                WHERE id = ?;
                """,
                (fecha_limpia, fecha_limpia, id_movimiento),
            )
            if fila["id_articulo_inventario"]:
                delta = convertir_a_decimal(fila["cantidad"])
                delta = -delta if fila["tipo"] == "ingreso" else abs(delta)
                self._ajustar_existencia(conexion, int(fila["id_articulo_inventario"]), delta)

            from fdc_skema.nucleo.servicio_documentos import ServicioDocumentos

            ServicioDocumentos.sincronizar_documento_por_movimiento_pagado(
                conexion, id_movimiento
            )

    def registrar_abono_pendiente(
        self,
        id_movimiento: int,
        monto_abono: str | Decimal,
        fecha_abono: str = "",
    ) -> dict[str, object]:
        abono = convertir_a_decimal(monto_abono)
        if abono <= CERO_MONEDA:
            raise ValueError("El monto del abono debe ser mayor que cero.")
        fecha_efectiva = (
            self._validar_fecha(fecha_abono) if fecha_abono.strip() else date.today().isoformat()
        )

        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM movimientos WHERE id = ?;", (id_movimiento,)
            ).fetchone()
            if fila is None:
                raise ValueError("El movimiento indicado no existe.")
            if fila["estado_pago"] == "pagado":
                raise ValueError("El movimiento ya está liquidado en su totalidad.")

            monto_total = convertir_a_decimal(fila["monto"])
            abonado_previo = convertir_a_decimal(fila["monto_abonado"])
            nuevo_abonado = _cuantizar_moneda(abonado_previo + abono)
            liquidado = nuevo_abonado >= monto_total

            if liquidado:
                nuevo_abonado = monto_total
                conexion.execute(
                    """
                    UPDATE movimientos
                    SET estado_pago = 'pagado', fecha_pago = ?, monto_abonado = ?
                    WHERE id = ?;
                    """,
                    (fecha_efectiva, formatear_texto_moneda(nuevo_abonado), id_movimiento),
                )
                if fila["id_articulo_inventario"]:
                    delta = convertir_a_decimal(fila["cantidad"])
                    delta = -delta if fila["tipo"] == "ingreso" else abs(delta)
                    self._ajustar_existencia(
                        conexion, int(fila["id_articulo_inventario"]), delta
                    )
                from fdc_skema.nucleo.servicio_documentos import ServicioDocumentos

                ServicioDocumentos.sincronizar_documento_por_movimiento_pagado(
                    conexion, id_movimiento
                )
            else:
                conexion.execute(
                    """
                    UPDATE movimientos
                    SET fecha_pago = ?, monto_abonado = ?
                    WHERE id = ?;
                    """,
                    (fecha_efectiva, formatear_texto_moneda(nuevo_abonado), id_movimiento),
                )

        saldo_restante = _cuantizar_moneda(max(CERO_MONEDA, monto_total - nuevo_abonado))
        return {
            "id": id_movimiento,
            "estado_pago": "pagado" if liquidado else "pendiente",
            "monto": monto_total,
            "monto_abonado": nuevo_abonado,
            "saldo_restante": saldo_restante,
            "liquidado": liquidado,
        }

    def transferir(
        self,
        fecha: str,
        id_cuenta_origen: int,
        id_cuenta_destino: int,
        monto: str | Decimal,
        codigo_moneda: str | None = None,
        tasa_cambio: str | Decimal = "1.00",
        ambito: str = "personal",
        descripcion: str = "",
        medio_pago: str = "",
        referencia: str = "",
    ) -> int:
        moneda = codigo_moneda
        if not moneda:
            with self.gestor_bd.conectar() as conexion:
                fila = conexion.execute(
                    "SELECT codigo_moneda FROM cuentas WHERE id = ?;", (id_cuenta_origen,)
                ).fetchone()
            moneda = str(fila["codigo_moneda"]) if fila else None

        return self.agregar_movimiento(
            fecha=fecha,
            tipo="transferencia",
            ambito=ambito,
            estado_pago="pagado",
            id_cuenta_origen=id_cuenta_origen,
            id_cuenta_destino=id_cuenta_destino,
            monto=monto,
            codigo_moneda=moneda,
            tasa_cambio=tasa_cambio,
            descripcion=descripcion or "Transferencia entre cuentas",
            medio_pago=medio_pago,
            referencia=referencia,
        )

    def calcular_saldo_impuestos(
        self,
        anio: int,
        mes: int,
        ambito: str | None = "negocio",
    ) -> dict[str, Decimal]:
        prefijo_mes = f"{anio:04d}-{mes:02d}"
        sql = """
            SELECT tipo, monto, porcentaje_impuesto, codigo_moneda, tasa_cambio
            FROM movimientos
            WHERE substr(fecha, 1, 7) = ?
              AND estado_pago = 'pagado'
              AND tipo IN ('ingreso', 'gasto')
        """
        parametros: list[object] = [prefijo_mes]
        if ambito:
            sql += " AND ambito = ?"
            parametros.append(ambito.strip().lower())
        sql += ";"

        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(sql, parametros).fetchall()

        mapa = self.obtener_mapa_monedas()
        impuesto_cobrado = CERO_MONEDA
        impuesto_pagado = CERO_MONEDA
        for fila in filas:
            porcentaje = convertir_a_decimal(fila["porcentaje_impuesto"])
            if porcentaje <= CERO_MONEDA:
                continue
            base_principal = self.convertir_a_moneda_principal(
                fila["monto"],
                str(fila["codigo_moneda"]),
                fila["tasa_cambio"],
                mapa_monedas=mapa,
            )
            impuesto = _cuantizar_moneda(base_principal * porcentaje / CIEN_DECIMAL)
            if fila["tipo"] == "ingreso":
                impuesto_cobrado += impuesto
            else:
                impuesto_pagado += impuesto

        impuesto_cobrado = _cuantizar_moneda(impuesto_cobrado)
        impuesto_pagado = _cuantizar_moneda(impuesto_pagado)
        return {
            "impuesto_cobrado": impuesto_cobrado,
            "impuesto_pagado": impuesto_pagado,
            "saldo_impuesto": _cuantizar_moneda(impuesto_cobrado - impuesto_pagado),
        }

    def _ejecutar_listado_por_ambito(
        self,
        sql_base: str,
        columna_ambito: str,
        orden_sql: str,
        ambito: str | None = None,
    ) -> list[sqlite3.Row]:
        sql = sql_base
        parametros: list[object] = []
        if ambito:
            sql += f" WHERE {columna_ambito} = ?"
            parametros.append(ambito.strip().lower())
        sql += f" ORDER BY {orden_sql};"
        with self.gestor_bd.conectar() as conexion:
            return conexion.execute(sql, parametros).fetchall()

    # ------------------------------------------------------------------
    # Metas de ahorro
    # ------------------------------------------------------------------
    def listar_metas(self, ambito: str | None = None) -> list[sqlite3.Row]:
        return self._ejecutar_listado_por_ambito(
            """
            SELECT g.*, c.nombre AS cuenta_nombre
            FROM metas_ahorro g
            LEFT JOIN cuentas c ON c.id = g.id_cuenta
            """,
            "g.ambito",
            "g.id ASC",
            ambito,
        )

    def agregar_meta(
        self,
        nombre: str,
        monto_objetivo: str | Decimal,
        fecha_meta: str = "",
        id_cuenta: int | None = None,
        ambito: str = "personal",
        codigo_moneda: str | None = None,
        monto_acumulado: str | Decimal = "0.00",
    ) -> int:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre de la meta no puede estar vacío.")
        fecha_limpia = fecha_meta.strip()
        if fecha_limpia:
            date.fromisoformat(fecha_limpia)
        moneda = self._resolver_codigo_moneda(codigo_moneda)

        with self.gestor_bd.conectar() as conexion:
            cursor = conexion.execute(
                """
                INSERT INTO metas_ahorro
                (nombre, ambito, monto_objetivo, monto_acumulado, fecha_meta, id_cuenta, codigo_moneda)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    nombre_limpio,
                    ambito.strip().lower() or "personal",
                    formatear_texto_moneda(monto_objetivo),
                    formatear_texto_moneda(monto_acumulado),
                    fecha_limpia or None,
                    int(id_cuenta) if id_cuenta else None,
                    moneda,
                ),
            )
            return int(cursor.lastrowid or 0)

    def editar_meta(
        self,
        id_meta: int,
        nombre: str,
        monto_objetivo: str | Decimal,
        fecha_meta: str = "",
        id_cuenta: int | None = None,
        ambito: str | None = None,
        codigo_moneda: str | None = None,
    ) -> None:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre de la meta no puede estar vacío.")
        fecha_limpia = fecha_meta.strip()
        if fecha_limpia:
            date.fromisoformat(fecha_limpia)
        with self.gestor_bd.conectar() as conexion:
            actual = conexion.execute(
                "SELECT ambito, codigo_moneda FROM metas_ahorro WHERE id = ?;",
                (id_meta,),
            ).fetchone()
            if actual is None:
                raise ValueError("La meta indicada no existe.")
            ambito_final = str(actual["ambito"]) if ambito is None else (ambito.strip().lower() or "personal")
            moneda_final = self._resolver_codigo_moneda(codigo_moneda or str(actual["codigo_moneda"]))
            conexion.execute(
                """
                UPDATE metas_ahorro SET
                    nombre = ?, ambito = ?, monto_objetivo = ?, fecha_meta = ?,
                    id_cuenta = ?, codigo_moneda = ?
                WHERE id = ?;
                """,
                (
                    nombre_limpio,
                    ambito_final,
                    formatear_texto_moneda(monto_objetivo),
                    fecha_limpia or None,
                    int(id_cuenta) if id_cuenta else None,
                    moneda_final,
                    id_meta,
                ),
            )

    def eliminar_meta(self, id_meta: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            conexion.execute("DELETE FROM metas_ahorro WHERE id = ?;", (id_meta,))

    def aportar_a_meta(self, id_meta: int, monto: str | Decimal) -> Decimal:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT monto_acumulado FROM metas_ahorro WHERE id = ?;", (id_meta,)
            ).fetchone()
            if fila is None:
                raise ValueError("La meta indicada no existe.")
            acumulado = _cuantizar_moneda(
                convertir_a_decimal(fila["monto_acumulado"]) + convertir_a_decimal(monto)
            )
            if acumulado < CERO_MONEDA:
                acumulado = CERO_MONEDA
            conexion.execute(
                "UPDATE metas_ahorro SET monto_acumulado = ? WHERE id = ?;",
                (formatear_texto_moneda(acumulado), id_meta),
            )
            return acumulado

    def calcular_progreso_meta(self, id_meta: int) -> dict[str, object]:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM metas_ahorro WHERE id = ?;", (id_meta,)
            ).fetchone()
        if fila is None:
            raise ValueError("La meta indicada no existe.")

        objetivo = convertir_a_decimal(fila["monto_objetivo"])
        acumulado = convertir_a_decimal(fila["monto_acumulado"])
        faltante = _cuantizar_moneda(max(CERO_MONEDA, objetivo - acumulado))
        porcentaje = (
            Decimal("100.00")
            if objetivo <= CERO_MONEDA
            else _cuantizar_moneda(min(CIEN_DECIMAL, acumulado * CIEN_DECIMAL / objetivo))
        )

        meses_restantes: int | None = None
        ahorro_mensual_requerido = CERO_MONEDA
        fecha_meta = str(fila["fecha_meta"] or "").strip()
        if fecha_meta:
            hoy = date.today()
            destino = date.fromisoformat(fecha_meta)
            diff_meses = (destino.year - hoy.year) * 12 + (destino.month - hoy.month)
            if destino.day > hoy.day:
                diff_meses += 1
            meses_restantes = max(1, diff_meses) if destino >= hoy else 0
            if faltante > CERO_MONEDA:
                divisor = Decimal(str(max(1, meses_restantes)))
                ahorro_mensual_requerido = _cuantizar_moneda(faltante / divisor)

        return {
            "id": int(fila["id"]),
            "nombre": str(fila["nombre"]),
            "objetivo": objetivo,
            "acumulado": acumulado,
            "faltante": faltante,
            "porcentaje": porcentaje,
            "meses_restantes": meses_restantes,
            "ahorro_mensual_requerido": ahorro_mensual_requerido,
            "codigo_moneda": str(fila["codigo_moneda"]),
        }

    # ------------------------------------------------------------------
    # Deudas y simulador (Avalancha vs. Bola de Nieve vs. Pago Mínimo)
    # ------------------------------------------------------------------
    def listar_deudas(self, ambito: str | None = None) -> list[sqlite3.Row]:
        return self._ejecutar_listado_por_ambito(
            "SELECT * FROM deudas",
            "ambito",
            "nombre ASC",
            ambito,
        )

    def agregar_deuda(
        self,
        nombre: str,
        saldo_pendiente: str | Decimal,
        tasa_interes_anual: str | Decimal = "0.00",
        pago_minimo_mensual: str | Decimal = "0.00",
        ambito: str = "personal",
        dia_corte: int | None = None,
        codigo_moneda: str | None = None,
        frecuencia_recurrencia: str | None = None,
        mes_recurrencia: int | None = None,
        fechas_personalizadas: str = "",
    ) -> int:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre de la deuda no puede estar vacío.")
        frec_norm, dia_validado, mes_norm, fechas_norm = normalizar_programacion_pago(
            frecuencia_recurrencia,
            dia_corte,
            mes_recurrencia,
            fechas_personalizadas,
        )
        moneda = self._resolver_codigo_moneda(codigo_moneda)

        with self.gestor_bd.conectar() as conexion:
            cursor = conexion.execute(
                """
                INSERT INTO deudas
                (nombre, ambito, saldo_pendiente, tasa_interes_anual,
                 pago_minimo_mensual, dia_corte, frecuencia_recurrencia,
                 mes_recurrencia, fechas_personalizadas, codigo_moneda)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    nombre_limpio,
                    ambito.strip().lower() or "personal",
                    formatear_texto_moneda(saldo_pendiente),
                    formatear_texto_moneda(tasa_interes_anual),
                    formatear_texto_moneda(pago_minimo_mensual),
                    dia_validado,
                    frec_norm,
                    mes_norm,
                    fechas_norm,
                    moneda,
                ),
            )
            return int(cursor.lastrowid or 0)

    def editar_deuda(
        self,
        id_deuda: int,
        nombre: str,
        saldo_pendiente: str | Decimal,
        tasa_interes_anual: str | Decimal = "0.00",
        pago_minimo_mensual: str | Decimal = "0.00",
        ambito: str = "personal",
        dia_corte: int | None = None,
        codigo_moneda: str | None = None,
        frecuencia_recurrencia: str | None = None,
        mes_recurrencia: int | None = None,
        fechas_personalizadas: str = "",
    ) -> None:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre de la deuda no puede estar vacío.")
        frec_norm, dia_validado, mes_norm, fechas_norm = normalizar_programacion_pago(
            frecuencia_recurrencia,
            dia_corte,
            mes_recurrencia,
            fechas_personalizadas,
        )
        moneda = self._resolver_codigo_moneda(codigo_moneda)

        with self.gestor_bd.conectar() as conexion:
            conexion.execute(
                """
                UPDATE deudas SET
                    nombre = ?, ambito = ?, saldo_pendiente = ?, tasa_interes_anual = ?,
                    pago_minimo_mensual = ?, dia_corte = ?, frecuencia_recurrencia = ?,
                    mes_recurrencia = ?, fechas_personalizadas = ?, codigo_moneda = ?
                WHERE id = ?;
                """,
                (
                    nombre_limpio,
                    ambito.strip().lower() or "personal",
                    formatear_texto_moneda(saldo_pendiente),
                    formatear_texto_moneda(tasa_interes_anual),
                    formatear_texto_moneda(pago_minimo_mensual),
                    dia_validado,
                    frec_norm,
                    mes_norm,
                    fechas_norm,
                    moneda,
                    id_deuda,
                ),
            )

    def eliminar_deuda(self, id_deuda: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            conexion.execute("DELETE FROM deudas WHERE id = ?;", (id_deuda,))

    def simular_amortizacion(
        self,
        id_deuda: int,
        pago_adicional: str | Decimal = "0.00",
    ) -> list[dict[str, object]]:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM deudas WHERE id = ?;", (id_deuda,)
            ).fetchone()
        if fila is None:
            raise ValueError("La deuda indicada no existe.")

        saldo = convertir_a_decimal(fila["saldo_pendiente"])
        if saldo <= CERO_MONEDA:
            return []
        tasa_mensual = (
            convertir_a_decimal(fila["tasa_interes_anual"]) / Decimal("100") / Decimal("12")
        )
        pago_base = convertir_a_decimal(fila["pago_minimo_mensual"]) + convertir_a_decimal(
            pago_adicional
        )
        if pago_base <= CERO_MONEDA:
            raise ValueError("El pago mínimo mensual debe ser mayor que cero para simular.")

        interes_primer_mes = _cuantizar_moneda(saldo * tasa_mensual)
        if pago_base <= interes_primer_mes:
            raise ValueError(
                "El pago mensual no cubre los intereses generados; la deuda no bajará."
            )

        tabla: list[dict[str, object]] = []
        numero_mes = 0
        while saldo > CERO_MONEDA and numero_mes < MESES_AMORTIZACION_MAXIMOS:
            numero_mes += 1
            interes = _cuantizar_moneda(saldo * tasa_mensual)
            capital = _cuantizar_moneda(pago_base - interes)
            if capital <= CERO_MONEDA:
                raise ValueError(
                    "El pago mensual no cubre los intereses generados; la deuda no bajará."
                )
            if capital >= saldo:
                capital = saldo
                saldo = CERO_MONEDA
            else:
                saldo = _cuantizar_moneda(saldo - capital)
            tabla.append(
                {
                    "numero_mes": numero_mes,
                    "interes": interes,
                    "capital": capital,
                    "pago": _cuantizar_moneda(interes + capital),
                    "saldo_restante": saldo,
                }
            )
        return tabla

    def calcular_plan_deudas(
        self,
        aporte_extra_mensual: Decimal | str = CERO_MONEDA,
        ambito: str | None = None,
    ) -> dict[str, dict[str, object]]:
        mapa_monedas = self.obtener_mapa_monedas()
        deudas_raw = [
            dict(fila)
            for fila in self.listar_deudas(ambito)
            if convertir_a_decimal(fila["saldo_pendiente"]) > CERO_MONEDA
        ]
        extra = max(CERO_MONEDA, convertir_a_decimal(aporte_extra_mensual))

        def simular(estrategia: str) -> dict[str, object]:
            estado = [
                {
                    "nombre": str(d["nombre"]),
                    "saldo": self.convertir_a_moneda_principal(
                        d["saldo_pendiente"], str(d["codigo_moneda"]), mapa_monedas=mapa_monedas
                    ),
                    "tasa_m": convertir_a_decimal(d["tasa_interes_anual"]) / Decimal("1200"),
                    "minimo": self.convertir_a_moneda_principal(
                        d["pago_minimo_mensual"],
                        str(d["codigo_moneda"]),
                        mapa_monedas=mapa_monedas,
                    ),
                }
                for d in deudas_raw
            ]
            if not estado:
                return {
                    "meses": 0,
                    "intereses": CERO_MONEDA,
                    "pago_insuficiente": False,
                    "advertencia": "",
                    "orden": [],
                }

            pago_insuficiente = False
            advertencia = ""
            if estrategia == "pago_minimo":
                for deuda in estado:
                    interes_ini = _cuantizar_moneda(deuda["saldo"] * deuda["tasa_m"])
                    if deuda["minimo"] <= interes_ini:
                        pago_insuficiente = True
                        advertencia = (
                            f"El pago mínimo de «{deuda['nombre']}» no cubre el interés mensual."
                        )
                        break

            if estrategia == "avalancha":
                orden_indices = sorted(
                    range(len(estado)),
                    key=lambda idx: (-estado[idx]["tasa_m"], estado[idx]["saldo"]),
                )
            elif estrategia == "bola_de_nieve":
                orden_indices = sorted(
                    range(len(estado)),
                    key=lambda idx: (estado[idx]["saldo"], -estado[idx]["tasa_m"]),
                )
            else:
                orden_indices = list(range(len(estado)))

            presupuesto_cascada = (
                sum((d["minimo"] for d in estado), CERO_MONEDA) + extra
                if estrategia in ("avalancha", "bola_de_nieve")
                else CERO_MONEDA
            )

            meses = 0
            intereses_totales = CERO_MONEDA
            while any(d["saldo"] > CERO_MONEDA for d in estado) and meses < MESES_AMORTIZACION_MAXIMOS:
                meses += 1
                for deuda in estado:
                    if deuda["saldo"] <= CERO_MONEDA:
                        continue
                    interes = _cuantizar_moneda(deuda["saldo"] * deuda["tasa_m"])
                    deuda["saldo"] = _cuantizar_moneda(deuda["saldo"] + interes)
                    intereses_totales += interes

                pagado_en_minimos = CERO_MONEDA
                for deuda in estado:
                    if deuda["saldo"] <= CERO_MONEDA:
                        continue
                    pago = min(deuda["saldo"], deuda["minimo"])
                    deuda["saldo"] = _cuantizar_moneda(deuda["saldo"] - pago)
                    pagado_en_minimos += pago

                if estrategia in ("avalancha", "bola_de_nieve"):
                    sobrante = _cuantizar_moneda(max(CERO_MONEDA, presupuesto_cascada - pagado_en_minimos))
                    for idx in orden_indices:
                        deuda = estado[idx]
                        if deuda["saldo"] <= CERO_MONEDA or sobrante <= CERO_MONEDA:
                            continue
                        abono = min(deuda["saldo"], sobrante)
                        deuda["saldo"] = _cuantizar_moneda(deuda["saldo"] - abono)
                        sobrante = _cuantizar_moneda(sobrante - abono)

            if any(d["saldo"] > CERO_MONEDA for d in estado) and not pago_insuficiente:
                pago_insuficiente = True
                advertencia = (
                    f"Con el pago indicado la deuda supera el tope de {MESES_AMORTIZACION_MAXIMOS} meses."
                )

            return {
                "meses": meses,
                "intereses": _cuantizar_moneda(intereses_totales),
                "pago_insuficiente": pago_insuficiente,
                "advertencia": advertencia,
                "orden": [estado[idx]["nombre"] for idx in orden_indices],
            }

        return {
            "pago_minimo": simular("pago_minimo"),
            "avalancha": simular("avalancha"),
            "bola_de_nieve": simular("bola_de_nieve"),
        }

    # ------------------------------------------------------------------
    # Patrimonio neto y consolidado
    # ------------------------------------------------------------------
    def listar_elementos_patrimonio(
        self,
        ambito: str | None = None,
    ) -> list[sqlite3.Row]:
        return self._ejecutar_listado_por_ambito(
            "SELECT * FROM elementos_patrimonio",
            "ambito",
            "naturaleza ASC, nombre ASC",
            ambito,
        )

    def agregar_elemento_patrimonio(
        self,
        nombre: str,
        naturaleza: str,
        valor_estimado: str | Decimal,
        ambito: str = "personal",
        codigo_moneda: str | None = None,
        fecha_actualizacion: str = "",
        clase: str = "general",
    ) -> int:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre del elemento patrimonial no puede estar vacío.")
        naturaleza_limpia = naturaleza.strip().lower()
        if naturaleza_limpia not in NATURALEZAS_PATRIMONIO_VALIDAS:
            raise ValueError("La naturaleza debe ser activo o pasivo.")
        fecha_limpia = fecha_actualizacion.strip() or date.today().isoformat()
        date.fromisoformat(fecha_limpia)
        moneda = self._resolver_codigo_moneda(codigo_moneda)

        with self.gestor_bd.conectar() as conexion:
            cursor = conexion.execute(
                """
                INSERT INTO elementos_patrimonio
                (nombre, naturaleza, clase, ambito, valor_estimado, codigo_moneda, fecha_actualizacion)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    nombre_limpio,
                    naturaleza_limpia,
                    clase.strip().lower() or "general",
                    ambito.strip().lower() or "personal",
                    formatear_texto_moneda(valor_estimado),
                    moneda,
                    fecha_limpia,
                ),
            )
            return int(cursor.lastrowid or 0)

    def editar_elemento_patrimonio(
        self,
        id_elemento: int,
        nombre: str,
        naturaleza: str,
        valor_estimado: str | Decimal,
        ambito: str = "personal",
        codigo_moneda: str | None = None,
        fecha_actualizacion: str = "",
        clase: str | None = None,
    ) -> None:
        nombre_limpio = nombre.strip()
        if not nombre_limpio:
            raise ValueError("El nombre del elemento patrimonial no puede estar vacío.")
        naturaleza_limpia = naturaleza.strip().lower()
        if naturaleza_limpia not in NATURALEZAS_PATRIMONIO_VALIDAS:
            raise ValueError("La naturaleza debe ser activo o pasivo.")
        fecha_limpia = fecha_actualizacion.strip() or date.today().isoformat()
        date.fromisoformat(fecha_limpia)

        with self.gestor_bd.conectar() as conexion:
            actual = conexion.execute(
                "SELECT clase, codigo_moneda FROM elementos_patrimonio WHERE id = ?;",
                (id_elemento,),
            ).fetchone()
            if actual is None:
                raise ValueError("El elemento patrimonial indicado no existe.")
            clase_final = str(actual["clase"]) if clase is None else (clase.strip().lower() or "general")
            moneda_final = self._resolver_codigo_moneda(codigo_moneda or str(actual["codigo_moneda"]))
            conexion.execute(
                """
                UPDATE elementos_patrimonio SET
                    nombre = ?, naturaleza = ?, clase = ?, ambito = ?, valor_estimado = ?,
                    codigo_moneda = ?, fecha_actualizacion = ?
                WHERE id = ?;
                """,
                (
                    nombre_limpio,
                    naturaleza_limpia,
                    clase_final,
                    ambito.strip().lower() or "personal",
                    formatear_texto_moneda(valor_estimado),
                    moneda_final,
                    fecha_limpia,
                    id_elemento,
                ),
            )

    def eliminar_elemento_patrimonio(self, id_elemento: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            conexion.execute(
                "DELETE FROM elementos_patrimonio WHERE id = ?;", (id_elemento,)
            )

    def calcular_patrimonio_neto(self, ambito: str | None = None) -> dict[str, Decimal]:
        filas = self.listar_elementos_patrimonio(ambito)
        mapa = self.obtener_mapa_monedas()
        activos = CERO_MONEDA
        pasivos = CERO_MONEDA
        for fila in filas:
            valor_principal = self.convertir_a_moneda_principal(
                fila["valor_estimado"],
                str(fila["codigo_moneda"]),
                mapa_monedas=mapa,
            )
            naturaleza = str(fila["naturaleza"]).strip().lower()
            if naturaleza == "activo":
                activos += valor_principal
            elif naturaleza == "pasivo":
                pasivos += valor_principal

        activos = _cuantizar_moneda(activos)
        pasivos = _cuantizar_moneda(pasivos)
        return {
            "activos": activos,
            "pasivos": pasivos,
            "neto": _cuantizar_moneda(activos - pasivos),
        }

    def calcular_patrimonio_consolidado(self, ambito: str | None = None) -> dict[str, object]:
        principal = self.obtener_moneda_principal()
        mapa = self.obtener_mapa_monedas()
        saldos = self.obtener_saldos_cuentas(ambito)
        liquidez = _cuantizar_moneda(
            sum(
                (s["saldo_en_principal"] for s in saldos if bool(s["activa"])),
                CERO_MONEDA,
            )
        )
        patrimonio = self.calcular_patrimonio_neto(ambito)
        total_deudas = _cuantizar_moneda(
            sum(
                (
                    self.convertir_a_moneda_principal(
                        d["saldo_pendiente"], str(d["codigo_moneda"]), mapa_monedas=mapa
                    )
                    for d in self.listar_deudas(ambito)
                ),
                CERO_MONEDA,
            )
        )
        neto_consolidado = _cuantizar_moneda(
            liquidez + patrimonio["activos"] - patrimonio["pasivos"] - total_deudas
        )
        return {
            "moneda_principal": str(principal["codigo"]),
            "simbolo_principal": str(principal["simbolo"]),
            "liquidez_cuentas": liquidez,
            "activos_patrimonio": patrimonio["activos"],
            "pasivos_patrimonio": patrimonio["pasivos"],
            "deudas_pendientes": total_deudas,
            "patrimonio_neto": neto_consolidado,
        }

    # ------------------------------------------------------------------
    # Resúmenes, series y salud financiera (50/30/20)
    # ------------------------------------------------------------------
    def resumen_mes(
        self,
        anio: int,
        mes: int,
        ambito: str | None = None,
    ) -> dict[str, object]:
        prefijo_mes = f"{anio:04d}-{mes:02d}"
        ambito_param = ambito.strip().lower() if ambito else None

        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(
                """
                SELECT tipo, estado_pago, codigo_moneda, monto, monto_abonado, tasa_cambio
                FROM movimientos
                WHERE substr(fecha, 1, 7) = ?
                  AND (? IS NULL OR ambito = ?);
                """,
                (prefijo_mes, ambito_param, ambito_param),
            ).fetchall()

        principal = self.obtener_moneda_principal()
        moneda_principal = str(principal["codigo"])
        simbolo_principal = str(principal["simbolo"])
        mapa = self.obtener_mapa_monedas()

        por_moneda: dict[str, dict[str, Decimal]] = {}
        ingresos_principal = CERO_MONEDA
        gastos_principal = CERO_MONEDA
        pendientes = 0
        pendientes_cobrar = CERO_MONEDA
        pendientes_pagar = CERO_MONEDA

        for fila in filas:
            codigo = str(fila["codigo_moneda"]).strip().upper() or moneda_principal
            monto = convertir_a_decimal(fila["monto"])
            abonado = convertir_a_decimal(fila["monto_abonado"])
            estado = str(fila["estado_pago"])
            tipo = str(fila["tipo"])

            casilla = por_moneda.setdefault(
                codigo, {"ingresos": CERO_MONEDA, "gastos": CERO_MONEDA}
            )
            if estado == "pendiente":
                pendientes += 1
                restante = max(CERO_MONEDA, monto - abonado)
                restante_principal = self.convertir_a_moneda_principal(
                    restante, codigo, fila["tasa_cambio"], mapa_monedas=mapa
                )
                if tipo == "ingreso":
                    pendientes_cobrar += restante_principal
                elif tipo == "gasto":
                    pendientes_pagar += restante_principal
                continue

            if tipo == "ingreso":
                casilla["ingresos"] = _cuantizar_moneda(casilla["ingresos"] + monto)
                ingresos_principal += self.convertir_a_moneda_principal(
                    monto, codigo, fila["tasa_cambio"], mapa_monedas=mapa
                )
            elif tipo == "gasto":
                casilla["gastos"] = _cuantizar_moneda(casilla["gastos"] + monto)
                gastos_principal += self.convertir_a_moneda_principal(
                    monto, codigo, fila["tasa_cambio"], mapa_monedas=mapa
                )

        ingresos_principal = _cuantizar_moneda(ingresos_principal)
        gastos_principal = _cuantizar_moneda(gastos_principal)

        return {
            "moneda_principal": moneda_principal,
            "simbolo_principal": simbolo_principal,
            "por_moneda": por_moneda,
            "total_principal": {
                "ingresos": ingresos_principal,
                "gastos": gastos_principal,
                "balance": _cuantizar_moneda(ingresos_principal - gastos_principal),
            },
            "pendientes": pendientes,
            "pendientes_cobrar": _cuantizar_moneda(pendientes_cobrar),
            "pendientes_pagar": _cuantizar_moneda(pendientes_pagar),
        }

    def obtener_serie_mensual(
        self,
        cantidad_meses: int = 6,
        ambito: str | None = None,
        hasta_anio: int | None = None,
        hasta_mes: int | None = None,
    ) -> list[dict[str, object]]:
        total = max(1, int(cantidad_meses))
        hoy = date.today()
        anio_base = hoy.year if hasta_anio is None else int(hasta_anio)
        mes_base = hoy.month if hasta_mes is None else int(hasta_mes)

        serie: list[dict[str, object]] = []
        for desplazamiento in range(total - 1, -1, -1):
            indice_mes = (anio_base * 12 + (mes_base - 1)) - desplazamiento
            anio_item = indice_mes // 12
            mes_item = (indice_mes % 12) + 1
            resumen = self.resumen_mes(anio_item, mes_item, ambito)
            totales = resumen["total_principal"]
            serie.append(
                {
                    "anio": anio_item,
                    "mes": mes_item,
                    "etiqueta": f"{MESES_CORTOS_ES[mes_item - 1]} {str(anio_item)[-2:]}",
                    "ingresos": totales["ingresos"],
                    "gastos": totales["gastos"],
                    "balance": totales["balance"],
                }
            )
        return serie

    def obtener_distribucion_50_30_20(
        self,
        anio: int,
        mes: int,
        ambito: str = "personal",
    ) -> dict[str, object]:
        prefijo_mes = f"{anio:04d}-{mes:02d}"
        resumen = self.resumen_mes(anio, mes, ambito)
        ingresos = resumen["total_principal"]["ingresos"]
        mapa = self.obtener_mapa_monedas()

        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(
                """
                SELECT m.monto, m.codigo_moneda, m.tasa_cambio,
                       COALESCE(c.grupo_presupuesto, 'necesidad') AS grupo
                FROM movimientos m
                LEFT JOIN categorias c ON c.id = m.id_categoria
                WHERE substr(m.fecha, 1, 7) = ?
                  AND m.ambito = ?
                  AND m.tipo = 'gasto'
                  AND m.estado_pago = 'pagado';
                """,
                (prefijo_mes, ambito.strip().lower()),
            ).fetchall()

        grupos: dict[str, Decimal] = {
            "necesidad": CERO_MONEDA,
            "deseo": CERO_MONEDA,
            "ahorro": CERO_MONEDA,
            "operativo": CERO_MONEDA,
        }
        for fila in filas:
            grupo = str(fila["grupo"]).strip().lower()
            if grupo not in grupos:
                grupo = "necesidad"
            grupos[grupo] += self.convertir_a_moneda_principal(
                fila["monto"],
                str(fila["codigo_moneda"]),
                fila["tasa_cambio"],
                mapa_monedas=mapa,
            )

        for clave in list(grupos.keys()):
            grupos[clave] = _cuantizar_moneda(grupos[clave])

        gasto_total = _cuantizar_moneda(sum(grupos.values(), CERO_MONEDA))
        ahorro_neto = _cuantizar_moneda(ingresos - gasto_total)
        base_porcentaje = ingresos if ingresos > CERO_MONEDA else gasto_total

        porcentajes: dict[str, Decimal] = {}
        for clave, valor in grupos.items():
            if base_porcentaje <= CERO_MONEDA:
                porcentajes[clave] = CERO_MONEDA
            else:
                porcentajes[clave] = _cuantizar_moneda(valor * CIEN_DECIMAL / base_porcentaje)

        puntaje = 50
        if ingresos > CERO_MONEDA:
            tasa_ahorro = ahorro_neto * CIEN_DECIMAL / ingresos
            if tasa_ahorro >= Decimal("20"):
                puntaje = 95
            elif tasa_ahorro >= Decimal("10"):
                puntaje = 80
            elif tasa_ahorro >= Decimal("0"):
                puntaje = 65
            else:
                puntaje = 35
            if porcentajes["deseo"] > Decimal("35"):
                puntaje = max(10, puntaje - 10)
            if porcentajes["necesidad"] > Decimal("60"):
                puntaje = max(10, puntaje - 10)
        elif gasto_total > CERO_MONEDA:
            puntaje = 25

        return {
            "ingresos": ingresos,
            "gasto_total": gasto_total,
            "ahorro_neto": ahorro_neto,
            "montos": grupos,
            "porcentajes": porcentajes,
            "puntaje_salud": int(max(0, min(100, puntaje))),
        }

    def obtener_resumen_tablero(
        self,
        anio: int,
        mes: int,
        ambito: str | None,
        codigo_moneda_base: str | None = None,
        cache_tasas_usd: dict[str, object] | None = None,
    ) -> dict[str, object]:
        resumen = self.resumen_mes(anio, mes, ambito)
        totales = resumen["total_principal"]
        categorias = self.listar_categorias(ambito=ambito)
        inventario_bajo = self.listar_inventario(solo_bajo_minimo=True, ambito=ambito)

        cod_principal = str(resumen["moneda_principal"]).strip().upper()
        sim_principal = str(resumen["simbolo_principal"])
        ejecucion: list[dict[str, object]] = []
        mapa_monedas = self.obtener_mapa_monedas()
        for categoria in categorias:
            moneda_cat = (
                str(categoria["codigo_moneda"] or "").strip().upper()
                or cod_principal
            )
            presup_origen = convertir_a_decimal(categoria["presupuesto_mensual"])
            presup = self.convertir_a_moneda_principal(
                presup_origen,
                moneda_cat,
                mapa_monedas=mapa_monedas,
            )
            gastado = self.gasto_categoria_mes(
                int(categoria["id"]),
                anio,
                mes,
                en_moneda_principal=True,
            )
            porcentaje = (
                CERO_MONEDA
                if presup <= CERO_MONEDA
                else _cuantizar_moneda(gastado * CIEN_DECIMAL / presup)
            )
            ejecucion.append(
                {
                    "categoria": str(categoria["nombre"]),
                    "presupuesto": presup,
                    "presupuesto_origen": presup_origen,
                    "codigo_moneda": moneda_cat,
                    "frecuencia_recurrencia": str(categoria["frecuencia_recurrencia"] or "ninguna"),
                    "mes_recurrencia": categoria["mes_recurrencia"],
                    "gastado": gastado,
                    "porcentaje": porcentaje,
                }
            )

        consolidado = self.calcular_patrimonio_consolidado(ambito)
        serie_6 = self.obtener_serie_mensual(6, ambito=ambito, hasta_anio=anio, hasta_mes=mes)
        salud = self.obtener_distribucion_50_30_20(anio, mes, ambito or "personal")
        impuestos = self.calcular_saldo_impuestos(anio, mes, ambito)

        ingresos_out = totales["ingresos"]
        gastos_out = totales["gastos"]
        ahorro_out = totales["balance"]
        liquidez_out = consolidado["liquidez_cuentas"]
        patrimonio_out = consolidado["patrimonio_neto"]
        cobrar_out = resumen["pendientes_cobrar"]
        pagar_out = resumen["pendientes_pagar"]
        moneda_out = cod_principal
        simbolo_out = sim_principal

        if codigo_moneda_base or cache_tasas_usd:
            cod_obj, sim_obj = self._resolver_meta_moneda(
                codigo_moneda_base or cod_principal,
                mapa_monedas,
            )
            if cod_obj != cod_principal or cache_tasas_usd:
                def _conv(valor: Decimal, origen: str = cod_principal) -> Decimal:
                    try:
                        return self.convertir_entre_monedas(
                            valor,
                            origen,
                            cod_obj,
                            cache_tasas_usd=cache_tasas_usd,
                            decimales=2,
                        )
                    except ValueError:
                        return _cuantizar_moneda(valor)

                saldos_base = self.obtener_saldos_cuentas(
                    ambito,
                    codigo_moneda_base=cod_obj,
                    cache_tasas_usd=cache_tasas_usd,
                )
                liq_exacta = _cuantizar_moneda(
                    sum(
                        (
                            convertir_a_decimal(s["saldo_en_principal"])
                            for s in saldos_base
                            if bool(s.get("activa", True))
                        ),
                        CERO_MONEDA,
                    )
                )
                ingresos_out = _conv(ingresos_out)
                gastos_out = _conv(gastos_out)
                ahorro_out = _cuantizar_moneda(ingresos_out - gastos_out)
                resto_patrimonio = _conv(_cuantizar_moneda(patrimonio_out - liquidez_out))
                liquidez_out = liq_exacta
                patrimonio_out = _cuantizar_moneda(liq_exacta + resto_patrimonio)
                cobrar_out = _conv(cobrar_out)
                pagar_out = _conv(pagar_out)

                for fila_ej in ejecucion:
                    presup_c = _conv(
                        convertir_a_decimal(fila_ej["presupuesto_origen"]),
                        str(fila_ej["codigo_moneda"]),
                    )
                    gastado_c = _conv(convertir_a_decimal(fila_ej["gastado"]))
                    fila_ej["presupuesto"] = presup_c
                    fila_ej["gastado"] = gastado_c
                    fila_ej["porcentaje"] = (
                        CERO_MONEDA
                        if presup_c <= CERO_MONEDA
                        else _cuantizar_moneda(gastado_c * CIEN_DECIMAL / presup_c)
                    )

                for punto in serie_6:
                    p_ing = _conv(convertir_a_decimal(punto["ingresos"]))
                    p_gas = _conv(convertir_a_decimal(punto["gastos"]))
                    punto["ingresos"] = p_ing
                    punto["gastos"] = p_gas
                    punto["balance"] = _cuantizar_moneda(p_ing - p_gas)

                salud_montos = salud.get("montos", {})
                if isinstance(salud_montos, dict):
                    salud["montos"] = {
                        k: _conv(convertir_a_decimal(v)) for k, v in salud_montos.items()
                    }
                salud["ingresos"] = ingresos_out
                salud["gasto_total"] = _conv(convertir_a_decimal(salud["gasto_total"]))
                salud["ahorro_neto"] = _cuantizar_moneda(
                    ingresos_out - convertir_a_decimal(salud["gasto_total"])
                )

                imp_cob = _conv(convertir_a_decimal(impuestos["impuesto_cobrado"]))
                imp_pag = _conv(convertir_a_decimal(impuestos["impuesto_pagado"]))
                impuestos["impuesto_cobrado"] = imp_cob
                impuestos["impuesto_pagado"] = imp_pag
                impuestos["saldo_impuesto"] = _cuantizar_moneda(imp_cob - imp_pag)

                moneda_out = cod_obj
                simbolo_out = sim_obj

        return {
            "moneda_principal": moneda_out,
            "simbolo_principal": simbolo_out,
            "ingresos": ingresos_out,
            "gastos": gastos_out,
            "ahorro_neto": ahorro_out,
            "liquidez_cuentas": liquidez_out,
            "patrimonio_neto": patrimonio_out,
            "pendientes_cobrar": cobrar_out,
            "pendientes_pagar": pagar_out,
            "cantidad_pendientes": int(resumen["pendientes"]),
            "ejecucion_presupuestaria": ejecucion,
            "inventario_bajo_minimo": [dict(f) for f in inventario_bajo],
            "serie_6_meses": serie_6,
            "salud_financiera": salud,
            "impuestos": impuestos,
        }

    def obtener_insumos_capacidad_endeudamiento(
        self,
        ambito: str = "personal",
        codigo_moneda: str | None = None,
    ) -> dict[str, object]:
        """Obtiene promedios reales de ingresos, gastos y cuotas vigentes del ámbito."""
        ambito_limpio = "negocio" if str(ambito).strip().lower() == "negocio" else "personal"
        mapa = self.obtener_mapa_monedas()
        principal = self.obtener_moneda_principal()
        codigo_obj = str(codigo_moneda or principal["codigo"]).strip().upper()
        if codigo_obj not in mapa:
            codigo_obj = str(principal["codigo"])
        tasa_obj = convertir_tasa_decimal(mapa[codigo_obj]["tasa_referencia"])
        if tasa_obj <= CERO_TASA:
            tasa_obj = UNO_TASA

        def _a_moneda_objetivo(monto_principal: Decimal) -> Decimal:
            if codigo_obj == str(principal["codigo"]):
                return _cuantizar_moneda(monto_principal)
            return _cuantizar_moneda(monto_principal / tasa_obj)

        serie = self.obtener_serie_mensual(6, ambito=ambito_limpio)
        activos = [
            fila
            for fila in serie
            if fila["ingresos"] > CERO_MONEDA or fila["gastos"] > CERO_MONEDA
        ]
        if activos:
            divisor = Decimal(len(activos))
            ing_prom = sum((f["ingresos"] for f in activos), CERO_MONEDA) / divisor
            gas_prom = sum((f["gastos"] for f in activos), CERO_MONEDA) / divisor
        else:
            ing_prom = CERO_MONEDA
            gas_prom = CERO_MONEDA

        cuotas_principal = CERO_MONEDA
        for deuda in self.listar_deudas(ambito=ambito_limpio):
            cuotas_principal += self.convertir_a_moneda_principal(
                deuda["pago_minimo_mensual"],
                str(deuda["codigo_moneda"]),
                mapa_monedas=mapa,
            )

        return {
            "ambito": ambito_limpio,
            "codigo_moneda": codigo_obj,
            "meses_analizados": len(activos),
            "ingreso_promedio_mensual": _a_moneda_objetivo(ing_prom),
            "gasto_promedio_mensual": _a_moneda_objetivo(gas_prom),
            "cuotas_vigentes_mensuales": _a_moneda_objetivo(cuotas_principal),
        }

    def calcular_capacidad_endeudamiento(
        self,
        ingreso_mensual: str | Decimal,
        gastos_fijos: str | Decimal,
        cuotas_actuales: str | Decimal,
        tasa_interes_anual: str | Decimal = "18.00",
        plazo_meses: int = 36,
        ambito: str = "personal",
        perfil_riesgo: str = "estandar",
        monto_solicitado: str | Decimal = "0.00",
    ) -> dict[str, object]:
        """Evalúa capacidad de endeudamiento con criterio bancario DTI (Personal) o DSCR (Negocio)."""
        ambito_limpio = "negocio" if str(ambito).strip().lower() == "negocio" else "personal"
        perfil = str(perfil_riesgo or "estandar").strip().lower()
        ingreso = convertir_a_decimal(ingreso_mensual)
        gastos = convertir_a_decimal(gastos_fijos)
        cuotas = convertir_a_decimal(cuotas_actuales)
        tasa_anual = convertir_a_decimal(tasa_interes_anual)
        solicitado = convertir_a_decimal(monto_solicitado)
        plazo = max(1, min(360, int(plazo_meses)))

        if ingreso < CERO_MONEDA or gastos < CERO_MONEDA or cuotas < CERO_MONEDA:
            raise ValueError("Ingresos, gastos y cuotas no pueden ser negativos.")
        if tasa_anual < CERO_MONEDA:
            raise ValueError("La tasa de interés anual no puede ser negativa.")
        if solicitado < CERO_MONEDA:
            raise ValueError("El monto solicitado no puede ser negativo.")

        with localcontext() as ctx:
            ctx.prec = 28
            uno = Decimal("1")
            tasa_mes = tasa_anual / CIEN_DECIMAL / Decimal("12")

            def _capital_desde_cuota(cuota_max: Decimal, n: int) -> Decimal:
                if cuota_max <= CERO_MONEDA:
                    return CERO_MONEDA
                if tasa_mes == CERO_MONEDA:
                    return _cuantizar_moneda(cuota_max * Decimal(n))
                factor = (uno - ((uno + tasa_mes) ** (-n))) / tasa_mes
                return _cuantizar_moneda(cuota_max * factor)

            def _cuota_desde_capital(capital: Decimal, n: int) -> Decimal:
                if capital <= CERO_MONEDA:
                    return CERO_MONEDA
                if tasa_mes == CERO_MONEDA:
                    return _cuantizar_moneda(capital / Decimal(n))
                factor = uno - ((uno + tasa_mes) ** (-n))
                return _cuantizar_moneda((capital * tasa_mes) / factor)

            dti_actual = (
                _cuantizar_moneda(cuotas * CIEN_DECIMAL / ingreso)
                if ingreso > CERO_MONEDA
                else CERO_MONEDA
            )

            dscr_actual: Decimal | None = None
            dscr_proyectado: Decimal | None = None
            dscr_minimo = Decimal("1.25")
            tope_dti = Decimal("35.00")

            if ambito_limpio == "personal":
                perfiles_per = {
                    "conservador": (Decimal("25.00"), Decimal("0.70")),
                    "estandar": (Decimal("35.00"), Decimal("0.75")),
                    "hipotecario": (Decimal("40.00"), Decimal("0.80")),
                }
                tope_dti, factor_excedente = perfiles_per.get(perfil, perfiles_per["estandar"])
                cuota_max_dti = max(
                    CERO_MONEDA,
                    (ingreso * tope_dti / CIEN_DECIMAL) - cuotas,
                )
                flujo_disponible = ingreso - gastos - cuotas
                cuota_max_flujo = max(CERO_MONEDA, flujo_disponible * factor_excedente)
                cuota_nueva_maxima = _cuantizar_moneda(min(cuota_max_dti, cuota_max_flujo))
            else:
                perfiles_neg = {
                    "conservador": (Decimal("1.50"), Decimal("25.00")),
                    "estandar": (Decimal("1.25"), Decimal("30.00")),
                    "expansion": (Decimal("1.15"), Decimal("35.00")),
                }
                dscr_minimo, tope_dti = perfiles_neg.get(perfil, perfiles_neg["estandar"])
                flujo_disponible = ingreso - gastos
                dscr_actual = (
                    _cuantizar_moneda(flujo_disponible / cuotas)
                    if cuotas > CERO_MONEDA
                    else None
                )
                servicio_max_dscr = max(CERO_MONEDA, flujo_disponible / dscr_minimo)
                cuota_max_flujo = max(CERO_MONEDA, servicio_max_dscr - cuotas)
                cuota_max_dti = max(
                    CERO_MONEDA,
                    (ingreso * tope_dti / CIEN_DECIMAL) - cuotas,
                )
                cuota_nueva_maxima = _cuantizar_moneda(min(cuota_max_dti, cuota_max_flujo))

            capital_maximo = _capital_desde_cuota(cuota_nueva_maxima, plazo)
            total_pagar_max = _cuantizar_moneda(cuota_nueva_maxima * Decimal(plazo))
            intereses_max = max(CERO_MONEDA, _cuantizar_moneda(total_pagar_max - capital_maximo))

            cuota_solicitada = _cuota_desde_capital(solicitado, plazo)
            cuotas_proyectadas = cuotas + cuota_solicitada
            dti_proyectado = (
                _cuantizar_moneda(cuotas_proyectadas * CIEN_DECIMAL / ingreso)
                if ingreso > CERO_MONEDA
                else CERO_MONEDA
            )
            if ambito_limpio == "negocio":
                dscr_proyectado = (
                    _cuantizar_moneda(flujo_disponible / cuotas_proyectadas)
                    if cuotas_proyectadas > CERO_MONEDA
                    else None
                )

            if cuota_nueva_maxima <= CERO_MONEDA:
                dictamen = "no_viable"
                explicacion = (
                    "Sin margen de endeudamiento adicional: las cuotas actuales o gastos superan "
                    "el límite bancario del perfil seleccionado."
                )
            elif solicitado > CERO_MONEDA:
                if cuota_solicitada <= cuota_nueva_maxima * Decimal("0.85"):
                    dictamen = "viable"
                    explicacion = (
                        f"Operación viable: la cuota estimada ({cuota_solicitada}) queda holgadamente "
                        f"dentro del tope bancario ({cuota_nueva_maxima})."
                    )
                elif cuota_solicitada <= cuota_nueva_maxima:
                    dictamen = "ajustado"
                    explicacion = (
                        f"Operación ajustada: cumple el tope bancario ({cuota_nueva_maxima}), "
                        f"pero deja poco colchón ante imprevistos."
                    )
                else:
                    dictamen = "no_viable"
                    explicacion = (
                        f"Monto solicitado excede la capacidad bancaria: la cuota estimada "
                        f"({cuota_solicitada}) supera la máxima aprobable ({cuota_nueva_maxima})."
                    )
            else:
                if ambito_limpio == "personal":
                    dictamen = "viable" if dti_actual < (tope_dti - Decimal("5.00")) else "ajustado"
                    explicacion = (
                        f"Criterio Banca Personas (DTI máx. {tope_dti}%): tu DTI actual es {dti_actual}% "
                        f"y puedes asumir hasta {cuota_nueva_maxima}/mes "
                        f"(tope por DTI: {_cuantizar_moneda(cuota_max_dti)}, "
                        f"por flujo disponible: {_cuantizar_moneda(cuota_max_flujo)})."
                    )
                else:
                    dscr_txt = "sin deuda previa" if dscr_actual is None else f"{dscr_actual}x"
                    dictamen = (
                        "viable"
                        if (dscr_actual is None or dscr_actual >= dscr_minimo)
                        else "ajustado"
                    )
                    explicacion = (
                        f"Criterio Banca PyME (DSCR mín. {dscr_minimo}x, tope ventas {tope_dti}%): "
                        f"cobertura actual {dscr_txt}, cuota nueva máxima {cuota_nueva_maxima}/mes."
                    )

            escenarios_plazo: list[dict[str, object]] = []
            for p_meses in (12, 24, 36, 48, 60, 120):
                cap_p = _capital_desde_cuota(cuota_nueva_maxima, p_meses)
                tot_p = _cuantizar_moneda(cuota_nueva_maxima * Decimal(p_meses))
                int_p = max(CERO_MONEDA, _cuantizar_moneda(tot_p - cap_p))
                escenarios_plazo.append(
                    {
                        "plazo": p_meses,
                        "cuota_maxima": cuota_nueva_maxima,
                        "capital_maximo": cap_p,
                        "intereses_maximos": int_p,
                        "cuota_monto_solicitado": _cuota_desde_capital(solicitado, p_meses),
                    }
                )

            return {
                "ambito": ambito_limpio,
                "perfil_riesgo": perfil,
                "tope_dti": tope_dti,
                "dscr_minimo": dscr_minimo,
                "dti_actual": dti_actual,
                "dti_proyectado": dti_proyectado,
                "dscr_actual": dscr_actual,
                "dscr_proyectado": dscr_proyectado,
                "flujo_disponible": _cuantizar_moneda(flujo_disponible),
                "cuota_max_dti": _cuantizar_moneda(cuota_max_dti),
                "cuota_max_flujo": _cuantizar_moneda(cuota_max_flujo),
                "cuota_nueva_maxima": cuota_nueva_maxima,
                "capital_maximo_aprobable": capital_maximo,
                "intereses_totales_maximos": intereses_max,
                "total_pagar_maximo": total_pagar_max,
                "cuota_solicitada": cuota_solicitada,
                "dictamen": dictamen,
                "explicacion": explicacion,
                "escenarios_plazo": escenarios_plazo,
            }

    # ------------------------------------------------------------------
    # Estados de cuenta individuales y conciliación bancaria
    # ------------------------------------------------------------------
    @staticmethod
    def _calcular_flujo_cuenta_movimiento(
        fila: sqlite3.Row,
        id_cuenta: int,
        moneda_cuenta: str,
    ) -> tuple[Decimal, Decimal, str]:
        """Calcula (entrada, salida, detalle) de un movimiento en la moneda de la cuenta."""
        monto = convertir_a_decimal(fila["monto"])
        tasa = convertir_tasa_decimal(fila["tasa_cambio"])
        if tasa <= CERO_TASA:
            tasa = UNO_TASA
        tipo = str(fila["tipo"])
        moneda_mov = str(fila["codigo_moneda"]).strip().upper()
        moneda_origen = str(fila["moneda_origen"] or "").strip().upper()
        moneda_destino = str(fila["moneda_destino"] or "").strip().upper()
        descripcion = str(fila["descripcion"] or "").strip()
        categoria = str(fila["categoria_nombre"] or "").strip()
        entrada = CERO_MONEDA
        salida = CERO_MONEDA

        if tipo == "ingreso" and int(fila["id_cuenta_origen"]) == id_cuenta:
            entrada = monto if moneda_mov == moneda_cuenta else _cuantizar_moneda(monto * tasa)
            detalle = descripcion or categoria or "Ingreso"
        elif tipo == "gasto" and int(fila["id_cuenta_origen"]) == id_cuenta:
            salida = monto if moneda_mov == moneda_cuenta else _cuantizar_moneda(monto * tasa)
            detalle = descripcion or categoria or "Gasto"
        elif tipo == "transferencia":
            if int(fila["id_cuenta_origen"]) == id_cuenta:
                salida = monto
                destino = str(fila["cuenta_destino_nombre"] or "otra cuenta").strip()
                base = f"Transferencia a {destino}"
                detalle = f"{base} — {descripcion}" if descripcion else base
            elif fila["id_cuenta_destino"] is not None and int(fila["id_cuenta_destino"]) == id_cuenta:
                if moneda_origen and moneda_destino and moneda_origen != moneda_destino:
                    entrada = _cuantizar_moneda(monto * tasa)
                else:
                    entrada = monto
                origen = str(fila["cuenta_origen_nombre"] or "otra cuenta").strip()
                base = f"Transferencia desde {origen}"
                detalle = f"{base} — {descripcion}" if descripcion else base
            else:
                detalle = descripcion or "Transferencia"
        else:
            detalle = descripcion or categoria or tipo.capitalize()
        return _cuantizar_moneda(entrada), _cuantizar_moneda(salida), detalle

    def cambiar_conciliacion_movimiento(
        self,
        id_movimiento: int,
        conciliado: bool,
        fecha_conciliacion: str = "",
    ) -> None:
        valor_flag = 1 if conciliado else 0
        fecha_final = (
            self._validar_fecha(fecha_conciliacion)
            if (conciliado and fecha_conciliacion.strip())
            else (date.today().isoformat() if conciliado else "")
        )
        with self.gestor_bd.conectar() as conexion:
            cursor = conexion.execute(
                """
                UPDATE movimientos
                SET conciliado = ?, fecha_conciliacion = ?
                WHERE id = ?;
                """,
                (valor_flag, fecha_final, int(id_movimiento)),
            )
            if cursor.rowcount == 0:
                raise ValueError("El movimiento indicado no existe.")

    def conciliar_movimientos_lote(
        self,
        ids_movimientos: list[int],
        conciliado: bool = True,
        fecha_conciliacion: str = "",
    ) -> int:
        ids_limpios = [int(i) for i in ids_movimientos if int(i) > 0]
        if not ids_limpios:
            return 0
        valor_flag = 1 if conciliado else 0
        fecha_final = (
            self._validar_fecha(fecha_conciliacion)
            if (conciliado and fecha_conciliacion.strip())
            else (date.today().isoformat() if conciliado else "")
        )
        ids_json = json.dumps(ids_limpios)
        with self.gestor_bd.conectar() as conexion:
            cursor = conexion.execute(
                """
                UPDATE movimientos
                SET conciliado = ?, fecha_conciliacion = ?
                WHERE id IN (SELECT value FROM json_each(?));
                """,
                (valor_flag, fecha_final, ids_json),
            )
            return int(cursor.rowcount or 0)

    def registrar_ajuste_conciliacion(
        self,
        id_cuenta: int,
        diferencia: str | Decimal,
        fecha: str | None = None,
        descripcion: str = "Ajuste de conciliación bancaria",
        referencia: str = "CONCILIACION",
    ) -> int | None:
        diff = convertir_a_decimal(diferencia)
        if diff == CERO_MONEDA:
            return None
        with self.gestor_bd.conectar() as conexion:
            fila_cta = conexion.execute(
                "SELECT ambito, codigo_moneda FROM cuentas WHERE id = ?;",
                (int(id_cuenta),),
            ).fetchone()
        if fila_cta is None:
            raise ValueError("La cuenta indicada no existe.")
        tipo = "ingreso" if diff > CERO_MONEDA else "gasto"
        fecha_mov = self._validar_fecha(fecha) if fecha else date.today().isoformat()
        id_mov = self.agregar_movimiento(
            fecha=fecha_mov,
            tipo=tipo,
            id_cuenta_origen=int(id_cuenta),
            monto=abs(diff),
            ambito=str(fila_cta["ambito"]),
            estado_pago="pagado",
            codigo_moneda=str(fila_cta["codigo_moneda"]),
            descripcion=descripcion.strip() or "Ajuste de conciliación bancaria",
            referencia=referencia.strip() or "CONCILIACION",
            etiqueta="conciliacion",
        )
        self.cambiar_conciliacion_movimiento(id_mov, True, fecha_conciliacion=fecha_mov)
        return id_mov

    def obtener_estado_cuenta(
        self,
        id_cuenta: int,
        desde: str | None = None,
        hasta: str | None = None,
        incluir_pendientes: bool = False,
    ) -> dict[str, object]:
        """Genera el estado de cuenta cronológico con saldo corrido y conciliación exacta."""
        desde_limpio = self._validar_fecha(desde) if (desde and desde.strip()) else None
        hasta_limpio = self._validar_fecha(hasta) if (hasta and hasta.strip()) else None
        if desde_limpio and hasta_limpio and desde_limpio > hasta_limpio:
            raise ValueError("La fecha inicial no puede ser posterior a la fecha final.")

        with self.gestor_bd.conectar() as conexion:
            fila_cuenta = conexion.execute(
                "SELECT * FROM cuentas WHERE id = ?;",
                (int(id_cuenta),),
            ).fetchone()
            if fila_cuenta is None:
                raise ValueError("La cuenta indicada no existe.")

            filas = conexion.execute(
                """
                SELECT m.*,
                       c.nombre  AS categoria_nombre,
                       co.nombre AS cuenta_origen_nombre,
                       co.codigo_moneda AS moneda_origen,
                       cd.nombre AS cuenta_destino_nombre,
                       cd.codigo_moneda AS moneda_destino,
                       k.nombre  AS contacto_nombre
                FROM movimientos m
                LEFT JOIN categorias c ON c.id = m.id_categoria
                LEFT JOIN cuentas co   ON co.id = m.id_cuenta_origen
                LEFT JOIN cuentas cd   ON cd.id = m.id_cuenta_destino
                LEFT JOIN contactos k  ON k.id = m.id_contacto
                WHERE m.id_cuenta_origen = ? OR m.id_cuenta_destino = ?
                ORDER BY m.fecha ASC, m.id ASC;
                """,
                (int(id_cuenta), int(id_cuenta)),
            ).fetchall()

        mapa_monedas = self.obtener_mapa_monedas()
        codigo_moneda = str(fila_cuenta["codigo_moneda"]).strip().upper()
        datos_mon = mapa_monedas.get(codigo_moneda, {})
        simbolo_moneda = str(datos_mon.get("simbolo") or codigo_moneda)
        saldo_inicial = convertir_a_decimal(fila_cuenta["saldo_inicial"])

        saldo_apertura = saldo_inicial
        saldo_corrido = saldo_inicial
        saldo_conciliado = saldo_inicial
        total_ingresos = CERO_MONEDA
        total_egresos = CERO_MONEDA
        neto_sin_conciliar = CERO_MONEDA
        cantidad_conciliados = 0
        cantidad_sin_conciliar = 0
        lineas: list[dict[str, object]] = []

        for fila in filas:
            fecha_mov = str(fila["fecha"])
            if hasta_limpio and fecha_mov > hasta_limpio:
                continue

            entrada, salida, detalle = self._calcular_flujo_cuenta_movimiento(
                fila, int(id_cuenta), codigo_moneda
            )
            estado_pago = str(fila["estado_pago"] or "pagado")
            es_conciliado = bool(fila["conciliado"])

            if desde_limpio and fecha_mov < desde_limpio:
                if estado_pago == "pagado":
                    delta = _cuantizar_moneda(entrada - salida)
                    saldo_apertura = _cuantizar_moneda(saldo_apertura + delta)
                    saldo_corrido = saldo_apertura
                    if es_conciliado:
                        saldo_conciliado = _cuantizar_moneda(saldo_conciliado + delta)
                        cantidad_conciliados += 1
                    else:
                        neto_sin_conciliar = _cuantizar_moneda(neto_sin_conciliar + delta)
                        cantidad_sin_conciliar += 1
                continue

            if estado_pago != "pagado" and not incluir_pendientes:
                continue

            if estado_pago == "pagado":
                delta = _cuantizar_moneda(entrada - salida)
                total_ingresos = _cuantizar_moneda(total_ingresos + entrada)
                total_egresos = _cuantizar_moneda(total_egresos + salida)
                saldo_corrido = _cuantizar_moneda(saldo_corrido + delta)
                if es_conciliado:
                    saldo_conciliado = _cuantizar_moneda(saldo_conciliado + delta)
                    cantidad_conciliados += 1
                else:
                    neto_sin_conciliar = _cuantizar_moneda(neto_sin_conciliar + delta)
                    cantidad_sin_conciliar += 1

            lineas.append(
                {
                    "id": int(fila["id"]),
                    "fecha": fecha_mov,
                    "tipo": str(fila["tipo"]),
                    "estado_pago": estado_pago,
                    "conciliado": es_conciliado,
                    "fecha_conciliacion": str(fila["fecha_conciliacion"] or ""),
                    "categoria_nombre": str(fila["categoria_nombre"] or ""),
                    "descripcion": str(fila["descripcion"] or ""),
                    "detalle_movimiento": detalle,
                    "referencia": str(fila["referencia"] or ""),
                    "medio_pago": str(fila["medio_pago"] or ""),
                    "entrada": entrada if estado_pago == "pagado" else CERO_MONEDA,
                    "salida": salida if estado_pago == "pagado" else CERO_MONEDA,
                    "saldo_corrido": saldo_corrido,
                    "codigo_moneda_original": str(fila["codigo_moneda"]).strip().upper(),
                    "monto_original": convertir_a_decimal(fila["monto"]),
                    "cuenta_origen_nombre": str(fila["cuenta_origen_nombre"] or ""),
                    "cuenta_destino_nombre": str(fila["cuenta_destino_nombre"] or ""),
                    "contacto_nombre": str(fila["contacto_nombre"] or ""),
                }
            )

        return {
            "cuenta": {
                "id": int(fila_cuenta["id"]),
                "nombre": str(fila_cuenta["nombre"]),
                "tipo": str(fila_cuenta["tipo"]),
                "ambito": str(fila_cuenta["ambito"]),
                "codigo_moneda": codigo_moneda,
                "simbolo_moneda": simbolo_moneda,
                "saldo_inicial": saldo_inicial,
                "activa": bool(fila_cuenta["activa"]),
            },
            "desde": desde_limpio or "",
            "hasta": hasta_limpio or "",
            "saldo_apertura": saldo_apertura,
            "total_ingresos": total_ingresos,
            "total_egresos": total_egresos,
            "flujo_neto": _cuantizar_moneda(total_ingresos - total_egresos),
            "saldo_final": saldo_corrido,
            "saldo_conciliado": saldo_conciliado,
            "neto_sin_conciliar": neto_sin_conciliar,
            "cantidad_conciliados": cantidad_conciliados,
            "cantidad_sin_conciliar": cantidad_sin_conciliar,
            "lineas": lineas,
        }

    # ------------------------------------------------------------------
    # Captura financiera rápida desde widget y registros incompletos
    # ------------------------------------------------------------------
    @staticmethod
    def _construir_metadatos_kanban_incompleto(
        fecha_limpia: str,
        tipo_limpio: str,
        monto_txt: str,
        moneda: str,
        nota_limpia: str,
        ref_limpia: str,
    ) -> tuple[str, str, str]:
        hoy = date.today()
        mes_actual = f"{hoy.year:04d}-{hoy.month:02d}"
        mes_ref = mes_actual if fecha_limpia[:7] <= mes_actual else fecha_limpia[:7]
        etiqueta_tipo = "Egreso" if tipo_limpio == "gasto" else "Ingreso"
        nota_resumen = nota_limpia or "Sin detalle"
        titulo_kanban = (
            f"⚠ Actividad no completada (falta cuenta) — {etiqueta_tipo} {monto_txt} {moneda}: {nota_resumen}"
        )
        motivo_falta = "de donde salió el dinero" if tipo_limpio == "gasto" else "donde ingresó el dinero"
        detalle_kanban = f"Fecha: {fecha_limpia} · Falta asignar la cuenta afectada ({motivo_falta})."
        if ref_limpia:
            detalle_kanban += f" · Ref: {ref_limpia}"
        return mes_ref, titulo_kanban, detalle_kanban

    def calcular_tasa_hacia_moneda_cuenta(
        self,
        moneda_movimiento: str,
        moneda_cuenta: str,
        cache_tasas_usd: dict[str, str | Decimal] | None = None,
    ) -> Decimal:
        """Devuelve la tasa exacta para convertir 1 unidad del movimiento a la moneda de la cuenta."""
        orig = str(moneda_movimiento or "").strip().upper()
        dest = str(moneda_cuenta or "").strip().upper()
        if not orig or not dest or orig == dest:
            return UNO_TASA
        try:
            tasa = self.convertir_entre_monedas(
                Decimal("1"),
                orig,
                dest,
                cache_tasas_usd=cache_tasas_usd,
                decimales=6,
            )
            return tasa if tasa > CERO_TASA else UNO_TASA
        except ValueError:
            return UNO_TASA

    def _resolver_tasa_movimiento_cuenta(
        self,
        moneda_movimiento: str,
        moneda_cuenta: str,
        tasa_cambio: str | Decimal | None,
        cache_tasas_usd: dict[str, str | Decimal] | None,
    ) -> Decimal:
        if moneda_movimiento == moneda_cuenta:
            return UNO_TASA
        if tasa_cambio is not None and str(tasa_cambio).strip():
            return self._validar_tasa_positiva(tasa_cambio)
        return self.calcular_tasa_hacia_moneda_cuenta(
            moneda_movimiento,
            moneda_cuenta,
            cache_tasas_usd=cache_tasas_usd,
        )

    def _registrar_captura_directa_widget(
        self,
        fecha_limpia: str,
        tipo_limpio: str,
        ambito_limpio: str,
        monto_dec: Decimal,
        moneda: str,
        nota_limpia: str,
        ref_limpia: str,
        id_cuenta_origen: int,
        id_categoria: int | None,
        tasa_cambio: str | Decimal | None,
        cache_tasas_usd: dict[str, str | Decimal] | None,
    ) -> dict[str, object]:
        with self.gestor_bd.conectar() as conexion:
            fila_cta = conexion.execute(
                "SELECT codigo_moneda FROM cuentas WHERE id = ?;",
                (int(id_cuenta_origen),),
            ).fetchone()
        if fila_cta is None:
            raise ValueError("La cuenta seleccionada no existe.")
        moneda_cta = str(fila_cta["codigo_moneda"]).strip().upper()
        tasa_final = self._resolver_tasa_movimiento_cuenta(
            moneda, moneda_cta, tasa_cambio, cache_tasas_usd
        )
        id_mov = self.agregar_movimiento(
            fecha=fecha_limpia,
            tipo=tipo_limpio,
            id_cuenta_origen=int(id_cuenta_origen),
            monto=monto_dec,
            ambito=ambito_limpio,
            estado_pago="pagado",
            id_categoria=id_categoria,
            codigo_moneda=moneda,
            tasa_cambio=tasa_final,
            descripcion=nota_limpia,
            referencia=ref_limpia,
            etiqueta="widget_rapido",
        )
        return {
            "estado": "completo",
            "movimiento_id": id_mov,
            "registro_incompleto_id": None,
            "tarjeta_kanban_id": None,
        }

    def registrar_captura_rapida_widget(
        self,
        fecha: str,
        tipo: str,
        ambito: str,
        monto: str | Decimal,
        codigo_moneda: str | None = None,
        destinatario_nota: str = "",
        id_cuenta_origen: int | None = None,
        id_categoria: int | None = None,
        medio_referencia: str = "",
        tasa_cambio: str | Decimal | None = None,
        cache_tasas_usd: dict[str, str | Decimal] | None = None,
    ) -> dict[str, object]:
        """Registra un ingreso/egreso rápido; si falta la cuenta, crea pendiente y tarjeta Kanban."""
        fecha_limpia = self._validar_fecha(fecha)
        tipo_limpio = str(tipo or "").strip().lower()
        if tipo_limpio not in ("ingreso", "gasto"):
            raise ValueError("La captura rápida solo admite ingreso o gasto.")
        ambito_limpio = str(ambito or "personal").strip().lower()
        if ambito_limpio not in ("personal", "negocio"):
            raise ValueError("El ámbito debe ser 'personal' o 'negocio'.")
        monto_dec = convertir_a_decimal(monto)
        if monto_dec <= CERO_MONEDA:
            raise ValueError("El monto debe ser mayor que cero.")
        moneda = self._resolver_codigo_moneda(codigo_moneda)
        nota_limpia = str(destinatario_nota or "").strip()
        ref_limpia = str(medio_referencia or "").strip()

        if id_cuenta_origen is not None:
            return self._registrar_captura_directa_widget(
                fecha_limpia,
                tipo_limpio,
                ambito_limpio,
                monto_dec,
                moneda,
                nota_limpia,
                ref_limpia,
                int(id_cuenta_origen),
                id_categoria,
                tasa_cambio,
                cache_tasas_usd,
            )

        ahora = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        monto_txt = formatear_texto_moneda(monto_dec)
        mes_ref, titulo_kanban, detalle_kanban = self._construir_metadatos_kanban_incompleto(
            fecha_limpia, tipo_limpio, monto_txt, moneda, nota_limpia, ref_limpia
        )

        from fdc_skema.nucleo.servicio_kanban import ServicioKanban

        with self.gestor_bd.conectar() as conexion:
            cur = conexion.execute(
                """
                INSERT INTO registros_financieros_incompletos (
                    fecha, tipo, ambito, monto, codigo_moneda,
                    destinatario_nota, medio_referencia, completado, creado_en
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?);
                """,
                (
                    fecha_limpia,
                    tipo_limpio,
                    ambito_limpio,
                    monto_txt,
                    moneda,
                    nota_limpia,
                    ref_limpia,
                    ahora,
                ),
            )
            id_inc = int(cur.lastrowid or 0)
            id_tarjeta = ServicioKanban(self.gestor_bd).crear_tarjeta(
                ambito=ambito_limpio,
                titulo=titulo_kanban,
                mes_referencia=mes_ref,
                prioridad="alta",
                detalle=detalle_kanban,
                fecha_limite=fecha_limpia,
                registro_incompleto_id=id_inc,
            )
            conexion.execute(
                "UPDATE registros_financieros_incompletos SET tarjeta_kanban_id = ? WHERE id = ?;",
                (id_tarjeta, id_inc),
            )

        return {
            "estado": "incompleto",
            "movimiento_id": None,
            "registro_incompleto_id": id_inc,
            "tarjeta_kanban_id": id_tarjeta,
        }

    def listar_registros_incompletos(
        self,
        ambito: str | None = None,
        fecha: str | None = None,
        solo_pendientes: bool = True,
    ) -> list[sqlite3.Row]:
        """Lista los registros financieros rápidos pendientes o completados."""
        ambito_param = ambito.strip().lower() if (ambito and ambito.strip()) else None
        fecha_param = self._validar_fecha(fecha) if (fecha and fecha.strip()) else None
        solo_param = 1 if solo_pendientes else 0
        with self.gestor_bd.conectar() as conexion:
            return conexion.execute(
                """
                SELECT *
                FROM registros_financieros_incompletos
                WHERE (? IS NULL OR ambito = ?)
                  AND (? IS NULL OR fecha = ?)
                  AND (? = 0 OR completado = 0)
                ORDER BY fecha DESC, id DESC;
                """,
                (ambito_param, ambito_param, fecha_param, fecha_param, solo_param),
            ).fetchall()

    def obtener_registro_incompleto(self, id_registro: int) -> sqlite3.Row | None:
        with self.gestor_bd.conectar() as conexion:
            return conexion.execute(
                "SELECT * FROM registros_financieros_incompletos WHERE id = ?;",
                (int(id_registro),),
            ).fetchone()

    def contar_registros_incompletos(self, ambito: str | None = None) -> int:
        ambito_param = ambito.strip().lower() if (ambito and ambito.strip()) else None
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                """
                SELECT COUNT(*) AS total
                FROM registros_financieros_incompletos
                WHERE completado = 0
                  AND (? IS NULL OR ambito = ?);
                """,
                (ambito_param, ambito_param),
            ).fetchone()
        return int(fila["total"] or 0) if fila is not None else 0

    def completar_registro_incompleto(
        self,
        id_registro: int,
        id_cuenta_origen: int,
        id_categoria: int | None = None,
        destinatario_nota: str | None = None,
        medio_referencia: str | None = None,
        fecha_pago: str | None = None,
        tasa_cambio: str | Decimal | None = None,
        cache_tasas_usd: dict[str, str | Decimal] | None = None,
    ) -> int:
        """Asigna cuenta a un registro incompleto, crea el movimiento real y cierra su tarjeta Kanban."""
        from fdc_skema.nucleo.servicio_kanban import COLUMNAS_KANBAN

        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM registros_financieros_incompletos WHERE id = ?;",
                (int(id_registro),),
            ).fetchone()
            if fila is None:
                raise ValueError("El registro financiero pendiente no existe.")
            if int(fila["completado"] or 0) == 1:
                raise ValueError("Este registro financiero ya fue completado.")
            cuenta = conexion.execute(
                "SELECT id, nombre, codigo_moneda FROM cuentas WHERE id = ?;",
                (int(id_cuenta_origen),),
            ).fetchone()
            if cuenta is None:
                raise ValueError("La cuenta seleccionada no existe.")

            moneda_mov = str(fila["codigo_moneda"]).strip().upper()
            moneda_cta = str(cuenta["codigo_moneda"]).strip().upper()
            tasa_final = self._resolver_tasa_movimiento_cuenta(
                moneda_mov, moneda_cta, tasa_cambio, cache_tasas_usd
            )
            nota_final = (
                str(fila["destinatario_nota"] or "")
                if destinatario_nota is None
                else str(destinatario_nota).strip()
            )
            ref_final = (
                str(fila["medio_referencia"] or "")
                if medio_referencia is None
                else str(medio_referencia).strip()
            )
            fecha_mov = str(fila["fecha"])
            fecha_pago_final = (
                self._validar_fecha(fecha_pago) if (fecha_pago and fecha_pago.strip()) else fecha_mov
            )
            id_mov = self.agregar_movimiento(
                fecha=fecha_mov,
                fecha_pago=fecha_pago_final,
                tipo=str(fila["tipo"]),
                id_cuenta_origen=int(id_cuenta_origen),
                monto=str(fila["monto"]),
                ambito=str(fila["ambito"]),
                estado_pago="pagado",
                id_categoria=id_categoria,
                codigo_moneda=moneda_mov,
                tasa_cambio=tasa_final,
                descripcion=nota_final,
                referencia=ref_final,
                etiqueta="widget_completado",
            )
            conexion.execute(
                """
                UPDATE registros_financieros_incompletos
                SET completado = 1,
                    movimiento_id = ?,
                    destinatario_nota = ?,
                    medio_referencia = ?
                WHERE id = ?;
                """,
                (id_mov, nota_final, ref_final, int(id_registro)),
            )
            id_tarjeta = fila["tarjeta_kanban_id"]
            if id_tarjeta:
                self._cerrar_tarjeta_incompleto(
                    conexion,
                    int(id_tarjeta),
                    str(fila["ambito"]),
                    str(cuenta["nombre"]),
                    COLUMNAS_KANBAN,
                )
            return id_mov

    @staticmethod
    def _cerrar_tarjeta_incompleto(
        conexion: object,
        id_tarjeta: int,
        ambito: str,
        nombre_cuenta: str,
        columnas_kanban: dict[str, tuple[str, str, str]],
    ) -> None:
        fila_t = conexion.execute(
            "SELECT titulo, detalle FROM tablero_kanban WHERE id = ?;",
            (id_tarjeta,),
        ).fetchone()
        if fila_t is None:
            return
        columna_final = columnas_kanban.get(ambito, columnas_kanban["personal"])[2]
        fila_ord = conexion.execute(
            """
            SELECT COALESCE(MAX(orden), 0) AS max_orden
            FROM tablero_kanban
            WHERE ambito = ? AND columna = ? AND archivado = 0;
            """,
            (ambito, columna_final),
        ).fetchone()
        nuevo_orden = int(fila_ord["max_orden"] or 0) + 1
        titulo_ant = str(fila_t["titulo"] or "")
        titulo_nuevo = titulo_ant.replace(
            "⚠ Actividad no completada (falta cuenta) — ",
            "✓ Completado — ",
        )
        if titulo_nuevo == titulo_ant and not titulo_ant.startswith("✓"):
            titulo_nuevo = f"✓ {titulo_ant}"
        detalle_nuevo = f"{str(fila_t['detalle'] or '').strip()} · Cuenta asignada: {nombre_cuenta}."
        conexion.execute(
            """
            UPDATE tablero_kanban
            SET columna = ?, orden = ?, titulo = ?, detalle = ?
            WHERE id = ?;
            """,
            (columna_final, nuevo_orden, titulo_nuevo, detalle_nuevo.strip(" ·"), id_tarjeta),
        )

    def posponer_registro_incompleto(self, id_registro: int, nueva_fecha: str) -> None:
        fecha_limpia = self._validar_fecha(nueva_fecha)
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT tarjeta_kanban_id FROM registros_financieros_incompletos WHERE id = ?;",
                (int(id_registro),),
            ).fetchone()
            if fila is None:
                raise ValueError("El registro financiero pendiente no existe.")
            conexion.execute(
                "UPDATE registros_financieros_incompletos SET fecha = ? WHERE id = ?;",
                (fecha_limpia, int(id_registro)),
            )
            if fila["tarjeta_kanban_id"]:
                conexion.execute(
                    "UPDATE tablero_kanban SET fecha_limite = ? WHERE id = ?;",
                    (fecha_limpia, int(fila["tarjeta_kanban_id"])),
                )

    def eliminar_registro_incompleto(self, id_registro: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT tarjeta_kanban_id FROM registros_financieros_incompletos WHERE id = ?;",
                (int(id_registro),),
            ).fetchone()
            if fila is None:
                return
            id_tarjeta = fila["tarjeta_kanban_id"]
            conexion.execute(
                "DELETE FROM registros_financieros_incompletos WHERE id = ?;",
                (int(id_registro),),
            )
            if id_tarjeta:
                conexion.execute(
                    "DELETE FROM tablero_kanban WHERE id = ?;",
                    (int(id_tarjeta),),
                )


__all__ = [
    "CLASES_INVENTARIO_VALIDAS",
    "ESTADOS_PAGO_VALIDOS",
    "FLUJOS_CATEGORIA_VALIDOS",
    "GRUPOS_PRESUPUESTO_VALIDOS",
    "MESES_AMORTIZACION_MAXIMOS",
    "NATURALEZAS_PATRIMONIO_VALIDAS",
    "RELACIONES_CONTACTO_VALIDAS",
    "ServicioFinanzas",
    "TIPOS_MOVIMIENTO_VALIDOS",
]
