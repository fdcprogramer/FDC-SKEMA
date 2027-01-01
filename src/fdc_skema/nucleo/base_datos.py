"""Gestor SQLite con soporte de bóveda cifrada persistente en RAM y precisión Decimal."""

from __future__ import annotations

import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from fdc_skema.nucleo.rutas_sistema import obtener_ruta_base_datos, obtener_ruta_boveda
from fdc_skema.nucleo.seguridad_boveda import (
    LONGITUD_SAL,
    cifrar_con_clave,
    derivar_clave_argon2id,
    descifrar_paquete_con_clave,
    limpiar_secreto_memoria,
)

DOS_DECIMALES = Decimal("0.01")
SEIS_DECIMALES = Decimal("0.000001")
FIRMA_SQLITE = b"SQLite format 3\x00"
CLAVE_MONEDAS_SEMBRADAS = "monedas_sembradas"
CLAVE_VERSION_ESQUEMA = "version_esquema"
VERSION_ESQUEMA_ACTUAL = "7"
CLAVE_SECRETO_TOTP = "totp_secreto"
CLAVE_TOTP_HABILITADO = "totp_habilitado"
CLAVE_AJUSTES_COMPROMISOS = "agenda_ajustes_compromisos"
PALABRAS_DDL = ("CREATE", "ALTER", "DROP", "VACUUM", "REINDEX")

TABLAS_ESQUEMA = (
    "monedas",
    "cuentas",
    "categorias",
    "contactos",
    "inventario",
    "movimientos",
    "metas_ahorro",
    "deudas",
    "elementos_patrimonio",
    "eventos_agenda",
    "notas_cuaderno",
    "configuracion_segura",
    "documentos",
    "documentos_lineas",
    "registros_financieros_incompletos",
    "tablero_kanban",
    "plantillas_personalizadas",
)

SENTENCIAS_PURGA_TABLAS: tuple[tuple[str, str], ...] = (
    ("registros_financieros_incompletos", "DELETE FROM registros_financieros_incompletos;"),
    ("tablero_kanban", "DELETE FROM tablero_kanban;"),
    ("documentos_lineas", "DELETE FROM documentos_lineas;"),
    ("documentos", "DELETE FROM documentos;"),
    ("movimientos", "DELETE FROM movimientos;"),
    ("inventario", "DELETE FROM inventario;"),
    ("contactos", "DELETE FROM contactos;"),
    ("metas_ahorro", "DELETE FROM metas_ahorro;"),
    ("deudas", "DELETE FROM deudas;"),
    ("elementos_patrimonio", "DELETE FROM elementos_patrimonio;"),
    ("eventos_agenda", "DELETE FROM eventos_agenda;"),
    ("notas_cuaderno", "DELETE FROM notas_cuaderno;"),
    ("categorias", "DELETE FROM categorias;"),
    ("cuentas", "DELETE FROM cuentas;"),
)

CONSULTAS_CONTEO_ESQUEMA: tuple[tuple[str, str], ...] = (
    ("monedas", "SELECT COUNT(*) AS total FROM monedas;"),
    ("cuentas", "SELECT COUNT(*) AS total FROM cuentas;"),
    ("categorias", "SELECT COUNT(*) AS total FROM categorias;"),
    ("contactos", "SELECT COUNT(*) AS total FROM contactos;"),
    ("inventario", "SELECT COUNT(*) AS total FROM inventario;"),
    ("movimientos", "SELECT COUNT(*) AS total FROM movimientos;"),
    ("metas_ahorro", "SELECT COUNT(*) AS total FROM metas_ahorro;"),
    ("deudas", "SELECT COUNT(*) AS total FROM deudas;"),
    ("elementos_patrimonio", "SELECT COUNT(*) AS total FROM elementos_patrimonio;"),
    ("eventos_agenda", "SELECT COUNT(*) AS total FROM eventos_agenda;"),
    ("notas_cuaderno", "SELECT COUNT(*) AS total FROM notas_cuaderno;"),
    ("configuracion_segura", "SELECT COUNT(*) AS total FROM configuracion_segura;"),
    ("documentos", "SELECT COUNT(*) AS total FROM documentos;"),
    ("documentos_lineas", "SELECT COUNT(*) AS total FROM documentos_lineas;"),
    ("registros_financieros_incompletos", "SELECT COUNT(*) AS total FROM registros_financieros_incompletos;"),
    ("tablero_kanban", "SELECT COUNT(*) AS total FROM tablero_kanban;"),
    ("plantillas_personalizadas", "SELECT COUNT(*) AS total FROM plantillas_personalizadas;"),
)


class ErrorBovedaBloqueada(PermissionError):
    """Indica intento de acceso a la base mientras la bóveda está bloqueada."""


def _normalizar_numero_texto(valor: str) -> str:
    limpio = valor.strip().replace(" ", "")
    if not limpio:
        return "0"
    if "," in limpio and "." in limpio:
        if limpio.rfind(",") > limpio.rfind("."):
            return limpio.replace(".", "").replace(",", ".")
        return limpio.replace(",", "")
    if limpio.count(",") == 1:
        return limpio.replace(",", ".")
    if limpio.count(",") > 1:
        return limpio.replace(",", "")
    if limpio.count(".") > 1:
        return limpio.replace(".", "")
    return limpio


def cuantizador_decimales(decimales: int = 2) -> Decimal:
    cantidad = max(0, min(6, int(decimales)))
    if cantidad == 0:
        return Decimal("1")
    return Decimal(f"0.{'0' * (cantidad - 1)}1")


def convertir_a_decimal_precision(
    valor: str | int | Decimal | None,
    decimales: int = 2,
) -> Decimal:
    cuantizador = cuantizador_decimales(decimales)
    if valor is None or valor == "":
        return Decimal("0").quantize(cuantizador, rounding=ROUND_HALF_UP)
    if isinstance(valor, Decimal):
        return valor.quantize(cuantizador, rounding=ROUND_HALF_UP)
    if isinstance(valor, int):
        return Decimal(valor).quantize(cuantizador, rounding=ROUND_HALF_UP)
    try:
        normalizado = _normalizar_numero_texto(str(valor))
        return Decimal(normalizado).quantize(cuantizador, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return Decimal("0").quantize(cuantizador, rounding=ROUND_HALF_UP)


def parsear_monto_es(texto: str, decimales: int = 2) -> Decimal:
    """Interpreta un monto en formato español ('.' miles, ',' decimal) con precisión Decimal."""
    cuantizador = cuantizador_decimales(decimales)
    limpio = str(texto or "").strip().replace(" ", "")
    if not limpio:
        return Decimal("0").quantize(cuantizador, rounding=ROUND_HALF_UP)
    signo = ""
    if limpio[0] in ("-", "+"):
        signo = "-" if limpio[0] == "-" else ""
        limpio = limpio[1:]
    limpio = limpio.replace(".", "").replace(",", ".")
    try:
        return Decimal(f"{signo}{limpio}").quantize(cuantizador, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return Decimal("0").quantize(cuantizador, rounding=ROUND_HALF_UP)


def formatear_monto_contable(
    valor: str | int | Decimal | None,
    decimales: int = 2,
) -> str:
    """Formatea un importe como '1.000.000,00' según la cantidad de decimales configurada."""
    cantidad = max(0, min(6, int(decimales)))
    numero = convertir_a_decimal_precision(valor, cantidad)
    texto_plano = format(numero, f".{cantidad}f")
    negativo = texto_plano.startswith("-")
    if negativo:
        texto_plano = texto_plano[1:]
    entero, _sep, fraccion = texto_plano.partition(".")
    grupos: list[str] = []
    while len(entero) > 3:
        grupos.append(entero[-3:])
        entero = entero[:-3]
    if entero:
        grupos.append(entero)
    entero_formateado = ".".join(reversed(grupos))
    prefijo = "-" if negativo and (entero_formateado != "0" or any(c != "0" for c in fraccion)) else ""
    if cantidad == 0:
        return f"{prefijo}{entero_formateado}"
    return f"{prefijo}{entero_formateado},{fraccion}"


def convertir_a_decimal(valor: str | int | Decimal | None) -> Decimal:
    return convertir_a_decimal_precision(valor, decimales=2)


def formatear_texto_moneda(valor: str | int | Decimal | None) -> str:
    return str(convertir_a_decimal(valor))


def convertir_tasa_decimal(valor: str | int | Decimal | None) -> Decimal:
    return convertir_a_decimal_precision(valor, decimales=6)


def formatear_tasa_moneda(valor: str | int | Decimal | None) -> str:
    cuantizado = convertir_tasa_decimal(valor)
    texto = format(cuantizado, "f")
    entero, separador, fraccion = texto.partition(".")
    if not separador:
        return f"{entero}.00"
    recortado = fraccion.rstrip("0")
    if len(recortado) < 2:
        recortado = recortado.ljust(2, "0")
    return f"{entero}.{recortado}"


def _consulta_es_ddl(sql: str) -> bool:
    fragmento = sql.lstrip()
    if not fragmento:
        return False
    primera = fragmento.split(None, 1)[0].upper()
    return primera in PALABRAS_DDL


DEFINICION_TABLAS_SQL = """
CREATE TABLE IF NOT EXISTS monedas (
    codigo TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    simbolo TEXT NOT NULL,
    tasa_referencia TEXT NOT NULL DEFAULT '1.00',
    es_principal INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS cuentas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL UNIQUE,
    tipo TEXT NOT NULL,
    ambito TEXT NOT NULL DEFAULT 'personal',
    codigo_moneda TEXT NOT NULL DEFAULT 'USD',
    saldo_inicial TEXT NOT NULL DEFAULT '0.00',
    activa INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (codigo_moneda) REFERENCES monedas(codigo)
);

CREATE TABLE IF NOT EXISTS categorias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    flujo TEXT NOT NULL,
    ambito TEXT NOT NULL DEFAULT 'personal',
    grupo_presupuesto TEXT NOT NULL DEFAULT 'necesidad',
    presupuesto_mensual TEXT NOT NULL DEFAULT '0.00',
    dia_vencimiento INTEGER,
    codigo_moneda TEXT NOT NULL DEFAULT 'USD',
    frecuencia_recurrencia TEXT NOT NULL DEFAULT 'ninguna',
    mes_recurrencia INTEGER,
    fechas_personalizadas TEXT NOT NULL DEFAULT '',
    UNIQUE(nombre, ambito, flujo)
);

CREATE TABLE IF NOT EXISTS contactos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    tipo_relacion TEXT NOT NULL DEFAULT 'cliente',
    ambito TEXT NOT NULL DEFAULT 'negocio',
    identificacion TEXT DEFAULT '',
    telefono TEXT DEFAULT '',
    correo TEXT DEFAULT '',
    telegram TEXT NOT NULL DEFAULT '',
    direccion TEXT DEFAULT '',
    notas TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS inventario (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo TEXT UNIQUE,
    nombre TEXT NOT NULL,
    clase TEXT NOT NULL DEFAULT 'producto',
    ambito TEXT NOT NULL DEFAULT 'negocio',
    unidad TEXT NOT NULL DEFAULT 'unidad',
    existencia_actual TEXT NOT NULL DEFAULT '0.00',
    existencia_minima TEXT NOT NULL DEFAULT '0.00',
    costo_unitario TEXT NOT NULL DEFAULT '0.00',
    precio_venta TEXT NOT NULL DEFAULT '0.00',
    id_proveedor INTEGER,
    codigo_moneda TEXT NOT NULL DEFAULT 'USD',
    FOREIGN KEY (id_proveedor) REFERENCES contactos(id),
    FOREIGN KEY (codigo_moneda) REFERENCES monedas(codigo)
);

CREATE TABLE IF NOT EXISTS movimientos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    fecha_pago TEXT DEFAULT '',
    tipo TEXT NOT NULL,
    ambito TEXT NOT NULL DEFAULT 'personal',
    estado_pago TEXT NOT NULL DEFAULT 'pagado',
    id_categoria INTEGER,
    id_cuenta_origen INTEGER NOT NULL,
    id_cuenta_destino INTEGER,
    id_contacto INTEGER,
    id_articulo_inventario INTEGER,
    cantidad TEXT NOT NULL DEFAULT '1.00',
    monto TEXT NOT NULL DEFAULT '0.00',
    monto_abonado TEXT NOT NULL DEFAULT '0.00',
    porcentaje_impuesto TEXT NOT NULL DEFAULT '0.00',
    porcentaje_descuento TEXT NOT NULL DEFAULT '0.00',
    medio_pago TEXT DEFAULT '',
    referencia TEXT DEFAULT '',
    codigo_moneda TEXT NOT NULL DEFAULT 'USD',
    tasa_cambio TEXT NOT NULL DEFAULT '1.00',
    cuota_actual INTEGER,
    cuotas_totales INTEGER,
    descripcion TEXT DEFAULT '',
    etiqueta TEXT DEFAULT '',
    conciliado INTEGER NOT NULL DEFAULT 0,
    fecha_conciliacion TEXT DEFAULT '',
    huella_importacion TEXT UNIQUE,
    FOREIGN KEY (id_categoria) REFERENCES categorias(id),
    FOREIGN KEY (id_cuenta_origen) REFERENCES cuentas(id),
    FOREIGN KEY (id_cuenta_destino) REFERENCES cuentas(id),
    FOREIGN KEY (id_contacto) REFERENCES contactos(id),
    FOREIGN KEY (id_articulo_inventario) REFERENCES inventario(id),
    FOREIGN KEY (codigo_moneda) REFERENCES monedas(codigo)
);

CREATE TABLE IF NOT EXISTS metas_ahorro (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    ambito TEXT NOT NULL DEFAULT 'personal',
    monto_objetivo TEXT NOT NULL DEFAULT '0.00',
    monto_acumulado TEXT NOT NULL DEFAULT '0.00',
    fecha_meta TEXT,
    id_cuenta INTEGER,
    codigo_moneda TEXT NOT NULL DEFAULT 'USD',
    FOREIGN KEY (id_cuenta) REFERENCES cuentas(id),
    FOREIGN KEY (codigo_moneda) REFERENCES monedas(codigo)
);

CREATE TABLE IF NOT EXISTS deudas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    ambito TEXT NOT NULL DEFAULT 'personal',
    saldo_pendiente TEXT NOT NULL DEFAULT '0.00',
    tasa_interes_anual TEXT NOT NULL DEFAULT '0.00',
    pago_minimo_mensual TEXT NOT NULL DEFAULT '0.00',
    dia_corte INTEGER,
    frecuencia_recurrencia TEXT NOT NULL DEFAULT 'ninguna',
    mes_recurrencia INTEGER,
    fechas_personalizadas TEXT NOT NULL DEFAULT '',
    codigo_moneda TEXT NOT NULL DEFAULT 'USD',
    FOREIGN KEY (codigo_moneda) REFERENCES monedas(codigo)
);

CREATE TABLE IF NOT EXISTS elementos_patrimonio (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    naturaleza TEXT NOT NULL,
    clase TEXT NOT NULL DEFAULT 'general',
    ambito TEXT NOT NULL DEFAULT 'personal',
    valor_estimado TEXT NOT NULL DEFAULT '0.00',
    codigo_moneda TEXT NOT NULL DEFAULT 'USD',
    fecha_actualizacion TEXT NOT NULL,
    FOREIGN KEY (codigo_moneda) REFERENCES monedas(codigo)
);

CREATE TABLE IF NOT EXISTS eventos_agenda (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    titulo TEXT NOT NULL,
    tipo_registro TEXT NOT NULL DEFAULT 'evento' CHECK(tipo_registro IN ('tarea', 'evento', 'fecha')),
    fecha_inicio TEXT NOT NULL,
    hora_inicio TEXT DEFAULT '',
    fecha_fin TEXT DEFAULT '',
    hora_fin TEXT DEFAULT '',
    ambito TEXT NOT NULL DEFAULT 'personal',
    completado INTEGER NOT NULL DEFAULT 0,
    minutos_aviso INTEGER NOT NULL DEFAULT 15,
    notificado INTEGER NOT NULL DEFAULT 0,
    es_festivo_regional INTEGER NOT NULL DEFAULT 0,
    notas TEXT DEFAULT '',
    codigo_externo TEXT UNIQUE
);

CREATE TABLE IF NOT EXISTS notas_cuaderno (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    ambito TEXT NOT NULL,
    texto TEXT NOT NULL DEFAULT '',
    trazos_json TEXT NOT NULL DEFAULT '[]',
    fecha_actualizacion TEXT NOT NULL,
    UNIQUE(fecha, ambito)
);

CREATE TABLE IF NOT EXISTS configuracion_segura (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ambito TEXT NOT NULL,
    tipo TEXT NOT NULL,
    numero_correlativo TEXT NOT NULL,
    fecha_emision TEXT NOT NULL,
    fecha_compromiso TEXT NOT NULL,
    contacto_id INTEGER NULL REFERENCES contactos(id) ON DELETE SET NULL,
    receptor_nombre TEXT NOT NULL,
    receptor_documento TEXT NOT NULL DEFAULT '',
    receptor_telefono TEXT NOT NULL DEFAULT '',
    receptor_correo TEXT NOT NULL DEFAULT '',
    receptor_telegram TEXT NOT NULL DEFAULT '',
    receptor_direccion TEXT NOT NULL DEFAULT '',
    cuenta_id INTEGER NULL REFERENCES cuentas(id) ON DELETE SET NULL,
    categoria_id INTEGER NULL REFERENCES categorias(id) ON DELETE SET NULL,
    moneda_codigo TEXT NOT NULL,
    tasa_referencia TEXT NOT NULL DEFAULT '1',
    subtotal TEXT NOT NULL,
    descuento_total TEXT NOT NULL DEFAULT '0',
    impuesto_total TEXT NOT NULL DEFAULT '0',
    total TEXT NOT NULL,
    estado TEXT NOT NULL,
    conteo_aplazamientos INTEGER NOT NULL DEFAULT 0,
    inventario_descontado INTEGER NOT NULL DEFAULT 0,
    plantilla_id INTEGER NOT NULL DEFAULT 1,
    plantilla_personalizada_id INTEGER NULL REFERENCES plantillas_personalizadas(id) ON DELETE SET NULL,
    mostrar_precios INTEGER NOT NULL DEFAULT 1,
    tamano_papel TEXT NOT NULL DEFAULT 'CARTA',
    color_primario TEXT NOT NULL DEFAULT '',
    notas_pie TEXT NOT NULL DEFAULT '',
    documento_origen_id INTEGER NULL REFERENCES documentos(id) ON DELETE SET NULL,
    movimiento_id INTEGER NULL REFERENCES movimientos(id) ON DELETE SET NULL,
    evento_agenda_id INTEGER NULL REFERENCES eventos_agenda(id) ON DELETE SET NULL,
    creado_en TEXT NOT NULL,
    actualizado_en TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_documentos_correlativo
    ON documentos(ambito, tipo, numero_correlativo);

CREATE INDEX IF NOT EXISTS idx_documentos_ambito_estado
    ON documentos(ambito, estado, fecha_compromiso);

CREATE INDEX IF NOT EXISTS idx_documentos_movimiento
    ON documentos(movimiento_id);

CREATE TABLE IF NOT EXISTS documentos_lineas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL REFERENCES documentos(id) ON DELETE CASCADE,
    inventario_id INTEGER NULL REFERENCES inventario(id) ON DELETE SET NULL,
    codigo_sku TEXT NOT NULL DEFAULT '',
    descripcion TEXT NOT NULL,
    cantidad TEXT NOT NULL,
    precio_unitario TEXT NOT NULL,
    descuento_pct TEXT NOT NULL DEFAULT '0',
    impuesto_pct TEXT NOT NULL DEFAULT '0',
    total_linea TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_documentos_lineas_doc
    ON documentos_lineas(documento_id);

CREATE TABLE IF NOT EXISTS registros_financieros_incompletos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    tipo TEXT NOT NULL CHECK(tipo IN ('ingreso', 'gasto')),
    ambito TEXT NOT NULL DEFAULT 'personal',
    monto TEXT NOT NULL DEFAULT '0.00',
    codigo_moneda TEXT NOT NULL DEFAULT 'USD',
    destinatario_nota TEXT NOT NULL DEFAULT '',
    medio_referencia TEXT NOT NULL DEFAULT '',
    completado INTEGER NOT NULL DEFAULT 0,
    movimiento_id INTEGER NULL REFERENCES movimientos(id) ON DELETE SET NULL,
    tarjeta_kanban_id INTEGER NULL REFERENCES tablero_kanban(id) ON DELETE SET NULL,
    creado_en TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reg_incompletos_estado
    ON registros_financieros_incompletos(completado, ambito, fecha);

CREATE TABLE IF NOT EXISTS tablero_kanban (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ambito TEXT NOT NULL,
    titulo TEXT NOT NULL,
    detalle TEXT NOT NULL DEFAULT '',
    columna TEXT NOT NULL,
    mes_referencia TEXT NOT NULL,
    prioridad TEXT NOT NULL DEFAULT 'normal',
    fecha_limite TEXT NOT NULL DEFAULT '',
    contacto_id INTEGER NULL REFERENCES contactos(id) ON DELETE SET NULL,
    documento_id INTEGER NULL REFERENCES documentos(id) ON DELETE SET NULL,
    registro_incompleto_id INTEGER NULL REFERENCES registros_financieros_incompletos(id) ON DELETE SET NULL,
    orden INTEGER NOT NULL DEFAULT 0,
    archivado INTEGER NOT NULL DEFAULT 0,
    fecha_archivado TEXT NOT NULL DEFAULT '',
    creado_en TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_kanban_activo
    ON tablero_kanban(ambito, archivado, mes_referencia, columna, orden);

CREATE TABLE IF NOT EXISTS plantillas_personalizadas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ambito TEXT NOT NULL,
    tipo_documento TEXT NOT NULL,
    nombre TEXT NOT NULL,
    modo TEXT NOT NULL,
    contenido_texto TEXT NOT NULL DEFAULT '',
    contenido_binario BLOB NULL,
    mime_type TEXT NOT NULL DEFAULT '',
    margen_sup_mm INTEGER NOT NULL DEFAULT 35,
    margen_inf_mm INTEGER NOT NULL DEFAULT 20,
    margen_izq_mm INTEGER NOT NULL DEFAULT 15,
    margen_der_mm INTEGER NOT NULL DEFAULT 15,
    mostrar_cabecera_perfil INTEGER NOT NULL DEFAULT 1,
    creado_en TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_plantillas_ambito_tipo
    ON plantillas_personalizadas(ambito, tipo_documento);
"""


class _SesionConexionSQLite:
    """Envoltorio seguro de conexión que cierra disco y auto-persiste bóveda en RAM."""

    def __init__(
        self,
        gestor: "GestorBaseDatos",
        conexion: sqlite3.Connection,
        es_memoria: bool,
    ) -> None:
        self._gestor = gestor
        self._conexion = conexion
        self._es_memoria = es_memoria
        self._cambios_iniciales = conexion.total_changes
        self._forzar_persistencia = False
        self._cerrada = False

    def __enter__(self) -> "_SesionConexionSQLite":
        if self._es_memoria:
            self._gestor._nivel_sesion_memoria += 1
            if self._gestor._nivel_sesion_memoria == 1:
                self._gestor._cambios_sesion_externa = self._conexion.total_changes
                self._gestor._persistencia_forzada_sesion = False
        return self

    def __exit__(self, tipo_exc: Any, valor_exc: Any, traza_exc: Any) -> bool:
        if self._es_memoria:
            self._gestor._nivel_sesion_memoria = max(0, self._gestor._nivel_sesion_memoria - 1)
            if self._forzar_persistencia:
                self._gestor._persistencia_forzada_sesion = True
            if self._gestor._nivel_sesion_memoria == 0:
                hubo_cambios = (
                    self._conexion.total_changes != self._gestor._cambios_sesion_externa
                    or self._gestor._persistencia_forzada_sesion
                )
                self._gestor._persistencia_forzada_sesion = False
                if tipo_exc is None:
                    self._conexion.commit()
                    if hubo_cambios:
                        self._gestor._persistir_memoria_activa()
                else:
                    self._conexion.rollback()
            return False

        try:
            if tipo_exc is None:
                self._conexion.commit()
            else:
                self._conexion.rollback()
        finally:
            self.close()
        return False

    def execute(self, sql: str, *argumentos: Any) -> sqlite3.Cursor:
        if _consulta_es_ddl(sql):
            self._forzar_persistencia = True
            if self._es_memoria:
                self._gestor._persistencia_forzada_sesion = True
        return self._conexion.execute(sql, *argumentos)

    def executemany(self, sql: str, secuencia: Any) -> sqlite3.Cursor:
        return self._conexion.executemany(sql, secuencia)

    def executescript(self, script_sql: str) -> sqlite3.Cursor:
        self._forzar_persistencia = True
        if self._es_memoria:
            self._gestor._persistencia_forzada_sesion = True
        return self._conexion.executescript(script_sql)

    def cursor(self, *argumentos: Any, **palabras_clave: Any) -> sqlite3.Cursor:
        return self._conexion.cursor(*argumentos, **palabras_clave)

    def commit(self) -> None:
        self._conexion.commit()
        if self._es_memoria and self._gestor._nivel_sesion_memoria == 0:
            hubo_cambios = self._conexion.total_changes != self._cambios_iniciales or self._forzar_persistencia
            if hubo_cambios:
                self._cambios_iniciales = self._conexion.total_changes
                self._forzar_persistencia = False
                self._gestor._persistir_memoria_activa()

    def rollback(self) -> None:
        self._conexion.rollback()

    def backup(self, destino: Any, *argumentos: Any, **palabras_clave: Any) -> None:
        objetivo = destino._conexion if isinstance(destino, _SesionConexionSQLite) else destino
        self._conexion.backup(objetivo, *argumentos, **palabras_clave)

    def close(self) -> None:
        if self._es_memoria:
            return
        if not self._cerrada:
            self._cerrada = True
            self._conexion.close()

    def __getattr__(self, nombre: str) -> Any:
        return getattr(self._conexion, nombre)


class GestorBaseDatos:
    """Administra acceso SQLite en disco o bajo bóveda cifrada persistente en RAM."""

    def __init__(
        self,
        ruta_personalizada: Path | None = None,
        ruta_boveda_personalizada: Path | None = None,
    ) -> None:
        if ruta_personalizada is not None:
            self.ruta_bd: Path = Path(ruta_personalizada)
            self.ruta_boveda: Path = (
                Path(ruta_boveda_personalizada)
                if ruta_boveda_personalizada is not None
                else self.ruta_bd.with_suffix(".boveda")
            )
        else:
            self.ruta_bd = obtener_ruta_base_datos()
            self.ruta_boveda = (
                Path(ruta_boveda_personalizada)
                if ruta_boveda_personalizada is not None
                else obtener_ruta_boveda()
            )
        self._conexion_memoria: sqlite3.Connection | None = None
        self._clave_memoria: bytearray | None = None
        self._sal_boveda: bytes | None = None
        self._nivel_sesion_memoria: int = 0
        self._cambios_sesion_externa: int = 0
        self._persistencia_forzada_sesion: bool = False

    @property
    def tiene_boveda(self) -> bool:
        return self.ruta_boveda.exists()

    @property
    def boveda_desbloqueada(self) -> bool:
        return self._conexion_memoria is not None

    def _configurar_conexion(self, conexion: sqlite3.Connection, memoria: bool = False) -> None:
        conexion.row_factory = sqlite3.Row
        conexion.execute("PRAGMA foreign_keys = ON;")
        if memoria:
            conexion.execute("PRAGMA journal_mode = MEMORY;")
            conexion.execute("PRAGMA temp_store = MEMORY;")

    def conectar(self) -> _SesionConexionSQLite:
        if self._conexion_memoria is not None:
            return _SesionConexionSQLite(self, self._conexion_memoria, es_memoria=True)
        if self.tiene_boveda:
            raise ErrorBovedaBloqueada(
                "La bóveda cifrada está bloqueada; desbloquéela antes de acceder a los datos."
            )
        self.ruta_bd.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        conexion = sqlite3.connect(self.ruta_bd, timeout=5)
        self._configurar_conexion(conexion, memoria=False)
        return _SesionConexionSQLite(self, conexion, es_memoria=False)

    def inicializar_esquema(self) -> None:
        respaldar = False
        if self.ruta_bd.exists() and not self.tiene_boveda and self.ruta_bd.stat().st_size > 0:
            with self.conectar() as conexion_rev:
                tenia_datos, version = self._obtener_version_esquema_actual(conexion_rev)
                respaldar = tenia_datos and version != VERSION_ESQUEMA_ACTUAL
        if respaldar:
            self._respaldar_antes_de_migracion(es_boveda=False)
        with self.conectar() as conexion:
            conexion.executescript(DEFINICION_TABLAS_SQL)
            self._migrar_esquema_legacy(conexion)
            self._cargar_monedas_si_vacias(conexion)
            self._registrar_version_esquema(conexion)

    @staticmethod
    def _obtener_version_esquema_actual(
        conexion: sqlite3.Connection | _SesionConexionSQLite,
    ) -> tuple[bool, str]:
        tablas = {
            str(fila[0])
            for fila in conexion.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type = 'table' AND name IN ('monedas', 'cuentas', 'configuracion_segura');
                """
            ).fetchall()
        }
        if not tablas:
            return False, ""
        if "configuracion_segura" not in tablas:
            return True, "1"
        fila = conexion.execute(
            "SELECT valor FROM configuracion_segura WHERE clave = ?;",
            (CLAVE_VERSION_ESQUEMA,),
        ).fetchone()
        if fila is None or not str(fila[0]).strip():
            return True, "1"
        return True, str(fila[0]).strip()

    @staticmethod
    def _registrar_version_esquema(
        conexion: sqlite3.Connection | _SesionConexionSQLite,
    ) -> None:
        conexion.execute(
            """
            INSERT INTO configuracion_segura (clave, valor)
            VALUES (?, ?)
            ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor;
            """,
            (CLAVE_VERSION_ESQUEMA, VERSION_ESQUEMA_ACTUAL),
        )

    def _respaldar_antes_de_migracion(self, es_boveda: bool) -> Path | None:
        carpeta = self.ruta_bd.parent / "respaldos_actualizacion"
        carpeta.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(carpeta, 0o700)
        except OSError:
            pass
        marca = datetime.now(timezone.utc).astimezone().strftime("%Y%m%d_%H%M%S_%f")
        destino: Path | None = None
        if es_boveda:
            if not self.ruta_boveda.exists():
                return None
            destino = carpeta / f"respaldo_previo_v{VERSION_ESQUEMA_ACTUAL}_{marca}.boveda"
            self._escritura_atomica(destino, self.ruta_boveda.read_bytes())
        elif self.ruta_bd.exists() and self.ruta_bd.stat().st_size > 0:
            destino = carpeta / f"respaldo_previo_v{VERSION_ESQUEMA_ACTUAL}_{marca}.sqlite3"
            origen = sqlite3.connect(self.ruta_bd, timeout=5)
            copia = sqlite3.connect(destino, timeout=5)
            try:
                origen.backup(copia)
                copia.commit()
            finally:
                copia.close()
                origen.close()
            try:
                os.chmod(destino, 0o600)
            except OSError:
                pass
        if destino is not None:
            respaldos = sorted(
                (p for p in carpeta.iterdir() if p.is_file() and p.name.startswith("respaldo_previo_")),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for antiguo in respaldos[5:]:
                try:
                    antiguo.unlink()
                except OSError:
                    pass
        return destino

    def _migrar_esquema_legacy(self, conexion: sqlite3.Connection | _SesionConexionSQLite) -> None:
        columnas_por_tabla: dict[str, tuple[tuple[str, str], ...]] = {
            "categorias": (
                ("codigo_moneda", "TEXT NOT NULL DEFAULT 'USD'"),
                ("frecuencia_recurrencia", "TEXT NOT NULL DEFAULT 'ninguna'"),
                ("mes_recurrencia", "INTEGER"),
                ("fechas_personalizadas", "TEXT NOT NULL DEFAULT ''"),
            ),
            "deudas": (
                ("frecuencia_recurrencia", "TEXT NOT NULL DEFAULT 'ninguna'"),
                ("mes_recurrencia", "INTEGER"),
                ("fechas_personalizadas", "TEXT NOT NULL DEFAULT ''"),
            ),
            "contactos": (
                ("ambito", "TEXT NOT NULL DEFAULT 'negocio'"),
                ("telegram", "TEXT NOT NULL DEFAULT ''"),
            ),
            "inventario": (
                ("ambito", "TEXT NOT NULL DEFAULT 'negocio'"),
                ("unidad", "TEXT NOT NULL DEFAULT 'unidad'"),
                ("id_proveedor", "INTEGER"),
            ),
            "documentos": (
                (
                    "plantilla_personalizada_id",
                    "INTEGER NULL REFERENCES plantillas_personalizadas(id) ON DELETE SET NULL",
                ),
                ("mostrar_precios", "INTEGER NOT NULL DEFAULT 1"),
            ),
            "tablero_kanban": (
                (
                    "registro_incompleto_id",
                    "INTEGER NULL REFERENCES registros_financieros_incompletos(id) ON DELETE SET NULL",
                ),
            ),
            "movimientos": (
                ("fecha_pago", "TEXT DEFAULT ''"),
                ("monto_abonado", "TEXT NOT NULL DEFAULT '0.00'"),
                ("porcentaje_descuento", "TEXT NOT NULL DEFAULT '0.00'"),
                ("medio_pago", "TEXT DEFAULT ''"),
                ("referencia", "TEXT DEFAULT ''"),
                ("conciliado", "INTEGER NOT NULL DEFAULT 0"),
                ("fecha_conciliacion", "TEXT DEFAULT ''"),
            ),
            "metas_ahorro": (
                ("ambito", "TEXT NOT NULL DEFAULT 'personal'"),
                ("codigo_moneda", "TEXT NOT NULL DEFAULT 'USD'"),
            ),
            "elementos_patrimonio": (
                ("clase", "TEXT NOT NULL DEFAULT 'general'"),
            ),
            "eventos_agenda": (
                (
                    "tipo_registro",
                    "TEXT NOT NULL DEFAULT 'evento' CHECK(tipo_registro IN ('tarea', 'evento', 'fecha'))",
                ),
                ("fecha_fin", "TEXT DEFAULT ''"),
                ("hora_fin", "TEXT DEFAULT ''"),
                ("ambito", "TEXT NOT NULL DEFAULT 'personal'"),
                ("completado", "INTEGER NOT NULL DEFAULT 0"),
                ("minutos_aviso", "INTEGER NOT NULL DEFAULT 15"),
                ("notificado", "INTEGER NOT NULL DEFAULT 0"),
                ("es_festivo_regional", "INTEGER NOT NULL DEFAULT 0"),
                ("notas", "TEXT DEFAULT ''"),
                ("codigo_externo", "TEXT"),
            ),
        }
        for tabla, columnas in columnas_por_tabla.items():
            for nombre_columna, definicion in columnas:
                self._agregar_columna_si_falta(conexion, tabla, nombre_columna, definicion)
        conexion.execute(
            """
            UPDATE categorias
            SET frecuencia_recurrencia = 'mensual'
            WHERE dia_vencimiento IS NOT NULL
              AND dia_vencimiento > 0
              AND (frecuencia_recurrencia = '' OR frecuencia_recurrencia = 'ninguna');
            """
        )
        conexion.execute(
            """
            UPDATE deudas
            SET frecuencia_recurrencia = 'mensual'
            WHERE dia_corte IS NOT NULL
              AND dia_corte > 0
              AND (frecuencia_recurrencia = '' OR frecuencia_recurrencia = 'ninguna');
            """
        )

    @staticmethod
    def _obtener_columnas_tabla(
        conexion: sqlite3.Connection | _SesionConexionSQLite,
        tabla: str,
    ) -> set[str]:
        filas = conexion.execute(f"PRAGMA table_info({tabla});").fetchall()
        return {str(fila[1]) for fila in filas}

    def _agregar_columna_si_falta(
        self,
        conexion: sqlite3.Connection | _SesionConexionSQLite,
        tabla: str,
        columna: str,
        definicion: str,
    ) -> None:
        columnas = self._obtener_columnas_tabla(conexion, tabla)
        if columna in columnas:
            return
        conexion.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {definicion};")

    def _cargar_monedas_si_vacias(self, conexion: sqlite3.Connection | _SesionConexionSQLite) -> None:
        marca = conexion.execute(
            "SELECT valor FROM configuracion_segura WHERE clave = ?;",
            (CLAVE_MONEDAS_SEMBRADAS,),
        ).fetchone()
        if marca is not None:
            return
        total_monedas = conexion.execute("SELECT COUNT(*) FROM monedas;").fetchone()[0]
        if int(total_monedas) == 0:
            conexion.executemany(
                "INSERT INTO monedas (codigo, nombre, simbolo, tasa_referencia, es_principal) VALUES (?, ?, ?, ?, ?);",
                [
                    ("USD", "Dólar", "$", "1.00", 1),
                    ("VES", "Bolívar", "Bs.", "1.00", 0),
                    ("USDT", "Dólar Digital", "₮", "1.00", 0),
                ],
            )
        conexion.execute(
            """
            INSERT INTO configuracion_segura (clave, valor)
            VALUES (?, '1')
            ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor;
            """,
            (CLAVE_MONEDAS_SEMBRADAS,),
        )

    @staticmethod
    def _validar_bytes_sqlite_sin_wal(datos: bytes) -> None:
        if len(datos) < 20:
            raise ValueError("Contenido SQLite inválido para deserializar")
        if datos[:16] != FIRMA_SQLITE:
            raise ValueError("Cabecera SQLite inválida")
        if datos[18] != 1 or datos[19] != 1:
            raise ValueError("La base serializada no está en modo DELETE (anti-WAL)")

    def _serializar_sqlite(self, ruta_origen: Path) -> bytes:
        conexion = sqlite3.connect(ruta_origen, timeout=5)
        try:
            try:
                conexion.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                conexion.execute("PRAGMA journal_mode = DELETE;")
            except sqlite3.OperationalError:
                pass
            with tempfile.TemporaryDirectory(prefix="fdc-skema-espejo-") as carpeta_tmp:
                ruta_espejo = Path(carpeta_tmp) / "espejo.sqlite3"
                espejo = sqlite3.connect(ruta_espejo, timeout=5)
                try:
                    conexion.backup(espejo)
                    espejo.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                    espejo.execute("PRAGMA journal_mode = DELETE;")
                    espejo.commit()
                    datos = bytes(espejo.serialize())
                finally:
                    espejo.close()
        finally:
            conexion.close()
        self._validar_bytes_sqlite_sin_wal(datos)
        return datos

    @staticmethod
    def _sincronizar_directorio(directorio: Path) -> None:
        try:
            descriptor_dir = os.open(str(directorio), os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(descriptor_dir)
        except OSError:
            pass
        finally:
            os.close(descriptor_dir)

    @classmethod
    def _escritura_atomica(cls, destino: Path, datos: bytes) -> None:
        destino.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor, temporal = tempfile.mkstemp(prefix="fdc-skema-", dir=str(destino.parent))
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as archivo:
                archivo.write(datos)
                archivo.flush()
                os.fsync(archivo.fileno())
            os.replace(temporal, destino)
            cls._sincronizar_directorio(destino.parent)
        finally:
            if os.path.exists(temporal):
                try:
                    os.unlink(temporal)
                except OSError:
                    pass

    def _persistir_memoria_activa(self) -> None:
        if self._conexion_memoria is None or self._clave_memoria is None or self._sal_boveda is None:
            return
        datos = bytes(self._conexion_memoria.serialize())
        self._validar_bytes_sqlite_sin_wal(datos)
        cifrado = cifrar_con_clave(bytes(self._clave_memoria), self._sal_boveda, datos)
        self._escritura_atomica(self.ruta_boveda, cifrado)

    def _abrir_conexion_memoria(self, bytes_bd: bytes, clave: bytes, sal: bytes) -> None:
        self._validar_bytes_sqlite_sin_wal(bytes_bd)
        if self._conexion_memoria is not None:
            self._conexion_memoria.close()
        limpiar_secreto_memoria(self._clave_memoria)

        conexion_memoria = sqlite3.connect(":memory:")
        self._configurar_conexion(conexion_memoria, memoria=True)
        conexion_memoria.deserialize(bytes_bd)
        tenia_datos, version_previa = self._obtener_version_esquema_actual(conexion_memoria)
        if tenia_datos and version_previa != VERSION_ESQUEMA_ACTUAL:
            self._respaldar_antes_de_migracion(es_boveda=True)
        cambios_previos = conexion_memoria.total_changes
        conexion_memoria.executescript(DEFINICION_TABLAS_SQL)
        self._migrar_esquema_legacy(conexion_memoria)
        self._cargar_monedas_si_vacias(conexion_memoria)
        self._registrar_version_esquema(conexion_memoria)
        conexion_memoria.commit()

        self._conexion_memoria = conexion_memoria
        self._clave_memoria = bytearray(clave)
        self._sal_boveda = sal
        self._nivel_sesion_memoria = 0
        self._cambios_sesion_externa = conexion_memoria.total_changes
        self._persistencia_forzada_sesion = False

        if conexion_memoria.total_changes != cambios_previos:
            self._persistir_memoria_activa()

    def crear_boveda_nueva(self, contrasena: str) -> None:
        if self.ruta_boveda.exists():
            return
        conexion_tmp = sqlite3.connect(":memory:")
        try:
            self._configurar_conexion(conexion_tmp, memoria=True)
            conexion_tmp.executescript(DEFINICION_TABLAS_SQL)
            self._cargar_monedas_si_vacias(conexion_tmp)
            self._registrar_version_esquema(conexion_tmp)
            conexion_tmp.commit()
            datos = bytes(conexion_tmp.serialize())
        finally:
            conexion_tmp.close()

        self._validar_bytes_sqlite_sin_wal(datos)
        sal = os.urandom(LONGITUD_SAL)
        clave = derivar_clave_argon2id(contrasena, sal)
        cifrado = cifrar_con_clave(clave, sal, datos)
        self._escritura_atomica(self.ruta_boveda, cifrado)
        self._abrir_conexion_memoria(datos, clave, sal)

    def migrar_a_boveda(self, contrasena: str) -> None:
        if self.ruta_boveda.exists():
            return
        if not self.ruta_bd.exists():
            self.crear_boveda_nueva(contrasena)
            return

        self.inicializar_esquema()
        datos = self._serializar_sqlite(self.ruta_bd)
        sal = os.urandom(LONGITUD_SAL)
        clave = derivar_clave_argon2id(contrasena, sal)
        cifrado = cifrar_con_clave(clave, sal, datos)
        self._escritura_atomica(self.ruta_boveda, cifrado)

        for ruta in (
            self.ruta_bd,
            self.ruta_bd.with_name(f"{self.ruta_bd.name}-wal"),
            self.ruta_bd.with_name(f"{self.ruta_bd.name}-shm"),
        ):
            if ruta.exists():
                ruta.unlink()

    def desbloquear_boveda(self, contrasena: str) -> None:
        contenido = self.ruta_boveda.read_bytes()
        bytes_bd, clave, sal = descifrar_paquete_con_clave(contrasena, contenido)
        self._abrir_conexion_memoria(bytes_bd, clave, sal)

    def persistir_boveda(self, contrasena: str | None = None) -> None:
        if self._conexion_memoria is None:
            return
        if contrasena is None:
            self._persistir_memoria_activa()
            return
        datos = bytes(self._conexion_memoria.serialize())
        self._validar_bytes_sqlite_sin_wal(datos)
        sal = os.urandom(LONGITUD_SAL)
        clave = derivar_clave_argon2id(contrasena, sal)
        cifrado = cifrar_con_clave(clave, sal, datos)
        self._escritura_atomica(self.ruta_boveda, cifrado)
        limpiar_secreto_memoria(self._clave_memoria)
        self._clave_memoria = bytearray(clave)
        self._sal_boveda = sal

    def cambiar_contrasena_boveda(self, contrasena_actual: str, contrasena_nueva: str) -> None:
        if not contrasena_nueva:
            raise ValueError("La nueva contraseña maestra no puede estar vacía")
        contenido = self.ruta_boveda.read_bytes()
        bytes_bd, _clave_actual, _sal_actual = descifrar_paquete_con_clave(contrasena_actual, contenido)
        if self._conexion_memoria is not None:
            bytes_bd = bytes(self._conexion_memoria.serialize())
        self._validar_bytes_sqlite_sin_wal(bytes_bd)
        sal_nueva = os.urandom(LONGITUD_SAL)
        clave_nueva = derivar_clave_argon2id(contrasena_nueva, sal_nueva)
        cifrado = cifrar_con_clave(clave_nueva, sal_nueva, bytes_bd)
        self._escritura_atomica(self.ruta_boveda, cifrado)
        if self._conexion_memoria is not None:
            limpiar_secreto_memoria(self._clave_memoria)
            self._clave_memoria = bytearray(clave_nueva)
            self._sal_boveda = sal_nueva

    def bloquear_boveda(self) -> None:
        limpiar_secreto_memoria(self._clave_memoria)
        self._clave_memoria = None
        self._sal_boveda = None
        self._nivel_sesion_memoria = 0
        self._persistencia_forzada_sesion = False
        if self._conexion_memoria is not None:
            self._conexion_memoria.close()
            self._conexion_memoria = None
        from fdc_skema.nucleo.compuerta_red import obtener_compuerta_red

        obtener_compuerta_red().boveda_desbloqueada = False

    def respaldar_a_archivo(self, ruta_destino: Path) -> Path:
        destino = Path(ruta_destino)
        if self.tiene_boveda and not self.boveda_desbloqueada:
            raise ErrorBovedaBloqueada("Desbloquee la bóveda antes de generar un respaldo.")
        with tempfile.TemporaryDirectory(prefix="fdc-skema-respaldo-") as carpeta_tmp:
            ruta_temporal = Path(carpeta_tmp) / "respaldo.sqlite3"
            espejo = sqlite3.connect(ruta_temporal, timeout=5)
            try:
                if self._conexion_memoria is not None:
                    self._conexion_memoria.backup(espejo)
                else:
                    origen = sqlite3.connect(self.ruta_bd, timeout=5)
                    try:
                        origen.backup(espejo)
                    finally:
                        origen.close()
                espejo.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                espejo.execute("PRAGMA journal_mode = DELETE;")
                espejo.commit()
                datos = bytes(espejo.serialize())
            finally:
                espejo.close()
        self._validar_bytes_sqlite_sin_wal(datos)
        self._escritura_atomica(destino, datos)
        return destino

    def restaurar_desde_archivo(self, ruta_origen: Path) -> None:
        origen = Path(ruta_origen)
        if not origen.exists():
            raise FileNotFoundError(f"No existe el archivo de respaldo: {origen}")
        if self.tiene_boveda and not self.boveda_desbloqueada:
            raise ErrorBovedaBloqueada("Desbloquee la bóveda antes de restaurar un respaldo.")

        datos = self._serializar_sqlite(origen)
        if self._conexion_memoria is not None:
            espejo = sqlite3.connect(":memory:")
            try:
                self._configurar_conexion(espejo, memoria=True)
                espejo.deserialize(datos)
                espejo.backup(self._conexion_memoria)
                self._conexion_memoria.executescript(DEFINICION_TABLAS_SQL)
                self._migrar_esquema_legacy(self._conexion_memoria)
                self._cargar_monedas_si_vacias(self._conexion_memoria)
                self._conexion_memoria.commit()
            finally:
                espejo.close()
            self._persistir_memoria_activa()
            return

        self._escritura_atomica(self.ruta_bd, datos)
        for sufijo in ("-wal", "-shm"):
            residuo = self.ruta_bd.with_name(f"{self.ruta_bd.name}{sufijo}")
            if residuo.exists():
                residuo.unlink()
        self.inicializar_esquema()

    def purgar_datos_operativos(
        self,
        conservar_monedas: bool = False,
        crear_respaldo_previo: bool = True,
    ) -> Path | None:
        """Vacía todas las tablas operativas dejando opcionalmente el catálogo de monedas.

        Siempre conserva secretos de seguridad (2FA TOTP y clave API cifrada).
        Si `crear_respaldo_previo` es True, guarda una copia previa cifrada (`.boveda`)
        o en SQLite plano (`.sqlite3`) dentro de `respaldos_purga/`.
        """
        if self.tiene_boveda and not self.boveda_desbloqueada:
            raise ErrorBovedaBloqueada("Desbloquee la bóveda antes de purgar los datos.")

        ruta_respaldo: Path | None = None
        if crear_respaldo_previo:
            carpeta_respaldo = self.ruta_bd.parent / "respaldos_purga"
            carpeta_respaldo.mkdir(parents=True, exist_ok=True, mode=0o700)
            sello = datetime.now(timezone.utc).astimezone().strftime("%Y%m%d_%H%M%S_%f")
            if self.tiene_boveda:
                self._persistir_memoria_activa()
                ruta_respaldo = carpeta_respaldo / f"respaldo_previo_purga_{sello}.boveda"
                self._escritura_atomica(ruta_respaldo, self.ruta_boveda.read_bytes())
            else:
                self.inicializar_esquema()
                ruta_respaldo = carpeta_respaldo / f"respaldo_previo_purga_{sello}.sqlite3"
                self.respaldar_a_archivo(ruta_respaldo)

        with self.conectar() as conexion:
            for _nombre, sentencia_sql in SENTENCIAS_PURGA_TABLAS:
                conexion.execute(sentencia_sql)
            existe_secuencia = conexion.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sqlite_sequence';"
            ).fetchone()
            if existe_secuencia is not None:
                conexion.executemany(
                    "DELETE FROM sqlite_sequence WHERE name = ?;",
                    [(nombre,) for nombre, _sql in SENTENCIAS_PURGA_TABLAS],
                )
            if not conservar_monedas:
                conexion.execute("DELETE FROM monedas;")
                conexion.execute(
                    "DELETE FROM configuracion_segura WHERE clave = ?;",
                    (CLAVE_MONEDAS_SEMBRADAS,),
                )
                self._cargar_monedas_si_vacias(conexion)
            conexion.execute(
                "DELETE FROM configuracion_segura WHERE clave = ?;",
                (CLAVE_AJUSTES_COMPROMISOS,),
            )

        if self._conexion_memoria is None and self.ruta_bd.exists():
            conexion_compacta = sqlite3.connect(self.ruta_bd, timeout=5)
            try:
                conexion_compacta.execute("VACUUM;")
                conexion_compacta.commit()
            finally:
                conexion_compacta.close()

        return ruta_respaldo

    def obtener_configuracion_segura(self, clave: str, por_defecto: str = "") -> str:
        with self.conectar() as conexion:
            fila = conexion.execute(
                "SELECT valor FROM configuracion_segura WHERE clave = ?;",
                (clave,),
            ).fetchone()
        return str(fila["valor"]) if fila is not None else por_defecto

    def guardar_configuracion_segura(self, clave: str, valor: str) -> None:
        with self.conectar() as conexion:
            conexion.execute(
                """
                INSERT INTO configuracion_segura (clave, valor)
                VALUES (?, ?)
                ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor;
                """,
                (clave, str(valor)),
            )

    def eliminar_configuracion_segura(self, clave: str) -> None:
        with self.conectar() as conexion:
            conexion.execute("DELETE FROM configuracion_segura WHERE clave = ?;", (clave,))

    def totp_habilitado(self) -> bool:
        return self.obtener_configuracion_segura(CLAVE_TOTP_HABILITADO, "0") == "1"

    def obtener_secreto_totp(self) -> str:
        return self.obtener_configuracion_segura(CLAVE_SECRETO_TOTP, "")

    def activar_totp(self, secreto_base32: str) -> None:
        limpio = secreto_base32.strip().replace(" ", "").upper()
        if not limpio:
            raise ValueError("El secreto TOTP no puede estar vacío")
        with self.conectar() as conexion:
            conexion.executemany(
                """
                INSERT INTO configuracion_segura (clave, valor)
                VALUES (?, ?)
                ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor;
                """,
                [
                    (CLAVE_SECRETO_TOTP, limpio),
                    (CLAVE_TOTP_HABILITADO, "1"),
                ],
            )

    def desactivar_totp(self) -> None:
        with self.conectar() as conexion:
            conexion.execute(
                "DELETE FROM configuracion_segura WHERE clave IN (?, ?);",
                (CLAVE_SECRETO_TOTP, CLAVE_TOTP_HABILITADO),
            )

    def obtener_moneda_principal(self) -> dict[str, str] | None:
        with self.conectar() as conexion:
            fila = conexion.execute(
                """
                SELECT codigo, nombre, simbolo, tasa_referencia, es_principal
                FROM monedas
                ORDER BY es_principal DESC, codigo ASC
                LIMIT 1;
                """
            ).fetchone()
        if fila is None:
            return None
        return {
            "codigo": str(fila["codigo"]),
            "nombre": str(fila["nombre"]),
            "simbolo": str(fila["simbolo"]),
            "tasa_referencia": str(fila["tasa_referencia"]),
            "es_principal": str(fila["es_principal"]),
        }

    def resumen_estado_tablas(self) -> dict[str, int]:
        resultado: dict[str, int] = {}
        with self.conectar() as conexion:
            for tabla, consulta_sql in CONSULTAS_CONTEO_ESQUEMA:
                fila = conexion.execute(consulta_sql).fetchone()
                resultado[tabla] = int(fila["total"]) if fila else 0
        return resultado


__all__ = [
    "CLAVE_AJUSTES_COMPROMISOS",
    "CLAVE_MONEDAS_SEMBRADAS",
    "CLAVE_SECRETO_TOTP",
    "CLAVE_TOTP_HABILITADO",
    "DEFINICION_TABLAS_SQL",
    "DOS_DECIMALES",
    "ErrorBovedaBloqueada",
    "GestorBaseDatos",
    "SEIS_DECIMALES",
    "TABLAS_ESQUEMA",
    "convertir_a_decimal",
    "convertir_a_decimal_precision",
    "convertir_tasa_decimal",
    "cuantizador_decimales",
    "formatear_monto_contable",
    "formatear_tasa_moneda",
    "formatear_texto_moneda",
    "parsear_monto_es",
]
