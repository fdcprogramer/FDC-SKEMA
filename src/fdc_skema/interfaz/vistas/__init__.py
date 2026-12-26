"""Vistas modulares de operación financiera, inventario, patrimonio y reportes."""

from fdc_skema.interfaz.vistas.vista_capacidad_endeudamiento import VistaCapacidadEndeudamiento
from fdc_skema.interfaz.vistas.vista_cuentas_categorias import VistaCuentasCategorias
from fdc_skema.interfaz.vistas.vista_estados_cuenta import VistaEstadosCuenta
from fdc_skema.interfaz.vistas.vista_movimientos import VistaMovimientos
from fdc_skema.interfaz.vistas.vista_operaciones import VistaOperaciones
from fdc_skema.interfaz.vistas.vista_patrimonio_deudas import VistaPatrimonioDeudas
from fdc_skema.interfaz.vistas.vista_reportes_datos import VistaReportesDatos
from fdc_skema.interfaz.vistas.vista_tablero import VistaTablero

__all__ = [
    "VistaCapacidadEndeudamiento",
    "VistaCuentasCategorias",
    "VistaEstadosCuenta",
    "VistaMovimientos",
    "VistaOperaciones",
    "VistaPatrimonioDeudas",
    "VistaReportesDatos",
    "VistaTablero",
]
