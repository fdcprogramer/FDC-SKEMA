"""
Utilidades compartidas por las vistas de FDC-SKEMA.

Contiene formato monetario con símbolos libres definidos por el usuario,
fechas en español, divisores QSplitter persistentes y vocabulario común.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime
from decimal import Decimal

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QSplitter,
    QTableWidget,
    QWidget,
)

from fdc_skema.nucleo.base_datos import formatear_monto_contable

_DECIMALES_MONTO_UI: int = 2


def establecer_decimales_monto_ui(decimales: int) -> None:
    global _DECIMALES_MONTO_UI
    _DECIMALES_MONTO_UI = max(0, min(6, int(decimales)))


def obtener_decimales_monto_ui() -> int:
    return _DECIMALES_MONTO_UI

DIAS_SEMANA_ES = (
    "lun",
    "mar",
    "mié",
    "jue",
    "vie",
    "sáb",
    "dom",
)

MESES_ES = (
    "ene",
    "feb",
    "mar",
    "abr",
    "may",
    "jun",
    "jul",
    "ago",
    "sep",
    "oct",
    "nov",
    "dic",
)

MESES_LARGOS_ES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)

ETIQUETAS_TIPO = {
    "ingreso": "Ingreso",
    "gasto": "Gasto",
    "transferencia": "Transferencia",
}

ETIQUETAS_ESTADO = {
    "pagado": "Pagado",
    "pendiente": "Pendiente",
}

ETIQUETAS_NATURALEZA = {
    "activo": "Activo",
    "pasivo": "Pasivo",
}

ETIQUETAS_FLUJO = {
    "ingreso": "Ingreso",
    "gasto": "Gasto",
    "ahorro": "Ahorro",
    "transferencia": "Transferencia",
}

ETIQUETAS_GRUPO = {
    "necesidad": "Necesidad",
    "deseo": "Deseo",
    "ahorro": "Ahorro",
    "operativo": "Operativo",
}

ETIQUETAS_CLASE_INVENTARIO = {
    "producto": "Producto",
    "material": "Material",
}

ETIQUETAS_TIPO_CONTACTO = {
    "cliente": "Cliente",
    "proveedor": "Proveedor",
    "ambos": "Cliente y proveedor",
    "personal": "Personal",
}

ETIQUETAS_TIPO_CUENTA = {
    "efectivo": "Efectivo",
    "banco": "Banco",
    "tarjeta": "Tarjeta de crédito",
    "billetera": "Billetera",
    "ahorro": "Ahorro",
    "inversion": "Inversión",
    "por_cobrar": "Por cobrar",
}

OPCIONES_TIPO_MOVIMIENTO = (
    ("todos", "Todos"),
    ("ingreso", "Ingreso"),
    ("gasto", "Gasto"),
    ("transferencia", "Transferencia"),
)

TIPOS_MOVIMIENTO_SIN_TODOS = ("ingreso", "gasto", "transferencia")

OPCIONES_ESTADO_PAGO = (
    ("pagado", "Pagado"),
    ("pendiente", "Pendiente"),
)

OPCIONES_AMBITO = (
    ("todo", "Todo"),
    ("personal", "Personal"),
    ("negocio", "Negocio"),
)

OPCIONES_TIPO_CUENTA = (
    ("efectivo", "Efectivo"),
    ("banco", "Banco"),
    ("tarjeta", "Tarjeta de crédito"),
    ("billetera", "Billetera"),
    ("ahorro", "Ahorro"),
    ("inversion", "Inversión"),
    ("por_cobrar", "Por cobrar"),
)

OPCIONES_TIPO_CONTACTO = (
    ("cliente", "Cliente"),
    ("proveedor", "Proveedor"),
    ("ambos", "Cliente y proveedor"),
    ("personal", "Personal"),
)

OPCIONES_FLUJO_CATEGORIA = (
    ("ingreso", "Ingreso"),
    ("gasto", "Gasto"),
    ("ahorro", "Ahorro"),
    ("transferencia", "Transferencia"),
)

OPCIONES_GRUPO_PRESUPUESTO = (
    ("necesidad", "Necesidad"),
    ("deseo", "Deseo"),
    ("ahorro", "Ahorro"),
    ("operativo", "Operativo"),
)

OPCIONES_CLASE_INVENTARIO = (
    ("producto", "Producto"),
    ("material", "Material"),
)

OPCIONES_NATURALEZA = (
    ("activo", "Activo"),
    ("pasivo", "Pasivo"),
)


def formatear_dinero(
    valor: str | int | Decimal | None,
    simbolo_o_codigo: str = "",
    decimales: int | None = None,
) -> str:
    """Devuelve el importe en formato español (1.000.000,00) con el símbolo indicado."""
    precision = _DECIMALES_MONTO_UI if decimales is None else max(0, min(6, int(decimales)))
    texto = formatear_monto_contable(valor, precision)
    prefijo = str(simbolo_o_codigo or "").strip()
    if not prefijo:
        return texto
    return f"{prefijo} {texto}"


def formatear_dinero_mapa(
    valor: str | int | Decimal | None,
    codigo_moneda: str,
    mapa_monedas: dict[str, dict[str, object]],
    decimales: int | None = None,
) -> str:
    """Formatea usando el símbolo libre definido por el usuario en la tabla monedas."""
    codigo = str(codigo_moneda or "").strip().upper()
    datos = mapa_monedas.get(codigo, {})
    simbolo = str(datos.get("simbolo") or codigo)
    return formatear_dinero(valor, simbolo, decimales=decimales)


def fecha_actual_iso() -> str:
    return date.today().isoformat()


def fecha_corta(texto_iso: str) -> str:
    if not texto_iso:
        return ""
    try:
        fecha = date.fromisoformat(str(texto_iso)[:10])
    except ValueError:
        return str(texto_iso)
    return f"{DIAS_SEMANA_ES[fecha.weekday()]} {fecha.day} {MESES_ES[fecha.month - 1]} {fecha.year}"


def fecha_larga(texto_iso: str) -> str:
    if not texto_iso:
        return ""
    try:
        fecha = date.fromisoformat(str(texto_iso)[:10])
    except ValueError:
        return str(texto_iso)
    return f"{fecha.day} de {MESES_LARGOS_ES[fecha.month - 1]} de {fecha.year}"


def nombre_mes_es(mes: int) -> str:
    if 1 <= int(mes) <= 12:
        return MESES_LARGOS_ES[int(mes) - 1]
    return str(mes)


def formatear_hora_12(hora_texto: str) -> str:
    if not hora_texto:
        return ""
    try:
        momento = datetime.strptime(str(hora_texto)[:5], "%H:%M")
    except ValueError:
        return str(hora_texto)
    hora = momento.hour % 12 or 12
    sufijo = "a. m." if momento.hour < 12 else "p. m."
    return f"{hora}:{momento.minute:02d} {sufijo}"


def normalizar_ambito(valor: str | None) -> str:
    if not valor:
        return "todo"
    limpio = str(valor).strip().lower()
    if limpio in ("personal", "negocio"):
        return limpio
    return "todo"


def dias_en_mes(anio: int, mes: int) -> int:
    return calendar.monthrange(int(anio), int(mes))[1]


def crear_tabla_sola_seleccion(columnas: list[str]) -> QTableWidget:
    tabla = QTableWidget(0, len(columnas))
    tabla.setHorizontalHeaderLabels(columnas)
    tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    tabla.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    tabla.horizontalHeader().setSectionsMovable(False)
    tabla.verticalHeader().setVisible(False)
    tabla.setAlternatingRowColors(True)
    return tabla


def crear_divisor_vista(
    orientacion: Qt.Orientation,
    gestor_ajustes: object | None,
    clave: str,
    tamanos_iniciales: list[int],
) -> QSplitter:
    """Crea un QSplitter no colapsable con persistencia opcional en ajustes.json."""
    divisor = QSplitter(orientacion)
    divisor.setChildrenCollapsible(False)
    if gestor_ajustes is not None and hasattr(gestor_ajustes, "obtener_tamanos_divisor"):
        guardados = gestor_ajustes.obtener_tamanos_divisor(clave)
        divisor.setSizes(guardados if guardados else tamanos_iniciales)
        divisor.splitterMoved.connect(
            lambda _pos, _idx: gestor_ajustes.guardar_tamanos_divisor(clave, divisor.sizes())
        )
    else:
        divisor.setSizes(tamanos_iniciales)
    return divisor


class VistaPanelFinancieroBase(QWidget):
    """Base común para vistas financieras con señal de cambio y ámbito activo."""

    cambio_registrado = Signal()

    def __init__(self, servicio_finanzas, gestor_ajustes=None) -> None:
        super().__init__()
        self.servicio_finanzas = servicio_finanzas
        self.gestor_ajustes = gestor_ajustes
        self._ambito: str | None = None
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        return None
