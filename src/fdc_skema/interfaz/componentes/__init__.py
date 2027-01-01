"""Componentes visuales nativos de FDC-SKEMA."""

from fdc_skema.interfaz.componentes.calculadora_contable import CalculadoraContable
from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.componentes.dialogo_completar_incompleto import (
    DialogoCompletarRegistroIncompleto,
)
from fdc_skema.interfaz.componentes.dialogo_cuotas_personalizadas import (
    DialogoFechasCuotasPersonalizadas,
)
from fdc_skema.interfaz.componentes.graficos_financieros import GraficosFinancieros
from fdc_skema.interfaz.componentes.identidad_perfil import (
    WidgetIdentidadAmbito,
    generar_pixmap_identidad,
    importar_imagen_perfil,
)
from fdc_skema.interfaz.componentes.lienzo_cuaderno import LienzoCuaderno
from fdc_skema.interfaz.componentes.panel_finanzas_widget import (
    PanelFinanzasRapidoWidget,
)
from fdc_skema.interfaz.componentes.panel_tasas_conversor import (
    BarraVisorTasas,
    DialogoTasasConversorMundial,
)
from fdc_skema.interfaz.componentes.selector_recurrencia import (
    SelectorRecurrenciaCategoria,
)

__all__ = [
    "BarraVisorTasas",
    "CalculadoraContable",
    "CampoMontoContable",
    "DialogoCompletarRegistroIncompleto",
    "DialogoFechasCuotasPersonalizadas",
    "DialogoTasasConversorMundial",
    "GraficosFinancieros",
    "LienzoCuaderno",
    "PanelFinanzasRapidoWidget",
    "SelectorRecurrenciaCategoria",
    "WidgetIdentidadAmbito",
    "generar_pixmap_identidad",
    "importar_imagen_perfil",
]
