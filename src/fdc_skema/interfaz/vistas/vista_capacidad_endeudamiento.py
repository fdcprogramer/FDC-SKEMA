"""Evaluador bancario de capacidad de endeudamiento (DTI en Personal y DSCR en Negocio)."""

from __future__ import annotations

from decimal import Decimal

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.vistas._ayudantes import (
    crear_divisor_vista,
    crear_tabla_sola_seleccion,
    formatear_dinero_mapa,
    obtener_decimales_monto_ui,
)
from fdc_skema.nucleo.base_datos import convertir_a_decimal

CERO = Decimal("0.00")

PERFILES_PERSONAL: tuple[tuple[str, str], ...] = (
    ("conservador", "Conservador · DTI máx. 25 %"),
    ("estandar", "Consumo / Vehículo · DTI máx. 35 %"),
    ("hipotecario", "Hipotecario / Vivienda · DTI máx. 40 %"),
)

PERFILES_NEGOCIO: tuple[tuple[str, str], ...] = (
    ("conservador", "Conservador · DSCR mín. 1.50x"),
    ("estandar", "PyME Estándar · DSCR mín. 1.25x"),
    ("expansion", "Expansión · DSCR mín. 1.15x"),
)

ETIQUETAS_DICTAMEN: dict[str, tuple[str, str]] = {
    "viable": ("Viable", "#22C55E"),
    "ajustado": ("Ajustado", "#F59E0B"),
    "no_viable": ("No viable", "#EF4444"),
}


class VistaCapacidadEndeudamiento(QWidget):
    """Calcula capacidad crediticia bancaria con DTI (Personal) o DSCR (Negocio)."""

    cambio_registrado = Signal()

    def __init__(self, servicio_finanzas, gestor_ajustes=None) -> None:
        super().__init__()
        self.servicio_finanzas = servicio_finanzas
        self.gestor_ajustes = gestor_ajustes
        self._ambito: str = "personal"
        self._ultimo_ambito_perfiles: str = ""
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(10, 10, 10, 10)
        diseno.setSpacing(8)

        self.divisor_vertical = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "endeudamiento_divisor_vertical",
            [250, 340],
        )

        # Panel superior: parámetros bancarios
        grupo = QGroupBox("Evaluación de capacidad de endeudamiento (principio bancario)")
        lay_grupo = QVBoxLayout(grupo)
        lay_grupo.setSpacing(8)

        rejilla = QGridLayout()
        rejilla.setSpacing(6)

        self.selector_moneda = QComboBox()
        self.selector_perfil = QComboBox()
        dec = obtener_decimales_monto_ui()
        self.campo_ingreso = CampoMontoContable(decimales=dec)
        self.campo_gastos = CampoMontoContable(decimales=dec)
        self.campo_cuotas = CampoMontoContable(decimales=dec)
        self.campo_tasa = CampoMontoContable(decimales=dec)
        self.campo_tasa.establecer_valor("18.00")
        self.campo_plazo = QSpinBox()
        self.campo_plazo.setRange(1, 360)
        self.campo_plazo.setValue(36)
        self.campo_plazo.setSuffix(" meses")
        self.campo_monto_solicitado = CampoMontoContable(decimales=dec)
        self.campo_monto_solicitado.setPlaceholderText("Opcional: evaluar monto")

        self.rotulo_ingreso = QLabel("Ingresos mensuales recurrentes:")
        self.rotulo_gastos = QLabel("Gastos fijos mensuales:")

        rejilla.addWidget(QLabel("Moneda de evaluación:"), 0, 0)
        rejilla.addWidget(self.selector_moneda, 0, 1)
        rejilla.addWidget(QLabel("Perfil de riesgo bancario:"), 0, 2)
        rejilla.addWidget(self.selector_perfil, 0, 3)

        rejilla.addWidget(self.rotulo_ingreso, 1, 0)
        rejilla.addWidget(self.campo_ingreso, 1, 1)
        rejilla.addWidget(self.rotulo_gastos, 1, 2)
        rejilla.addWidget(self.campo_gastos, 1, 3)

        rejilla.addWidget(QLabel("Cuotas de deudas vigentes:"), 2, 0)
        rejilla.addWidget(self.campo_cuotas, 2, 1)
        rejilla.addWidget(QLabel("Tasa de interés anual (%):"), 2, 2)
        rejilla.addWidget(self.campo_tasa, 2, 3)

        rejilla.addWidget(QLabel("Plazo estimado:"), 3, 0)
        rejilla.addWidget(self.campo_plazo, 3, 1)
        rejilla.addWidget(QLabel("Monto solicitado a evaluar:"), 3, 2)
        rejilla.addWidget(self.campo_monto_solicitado, 3, 3)
        lay_grupo.addLayout(rejilla)

        fila_acciones = QHBoxLayout()
        self.boton_cargar_reales = QPushButton("Cargar datos reales del ámbito")
        self.boton_evaluar = QPushButton("Evaluar capacidad bancaria")
        self.boton_cargar_reales.clicked.connect(self._cargar_datos_reales)
        self.boton_evaluar.clicked.connect(self.evaluar)
        fila_acciones.addWidget(self.boton_cargar_reales)
        fila_acciones.addStretch(1)
        fila_acciones.addWidget(self.boton_evaluar)
        lay_grupo.addLayout(fila_acciones)

        # Panel inferior: tarjetas diagnósticas + tabla comparativa por plazo
        inferior = QWidget()
        lay_inf = QVBoxLayout(inferior)
        lay_inf.setContentsMargins(0, 0, 0, 0)
        lay_inf.setSpacing(8)

        rejilla_tarjetas = QGridLayout()
        rejilla_tarjetas.setSpacing(6)
        self.tarjetas: dict[str, QLabel] = {}
        self.rotulos_tarjetas: dict[str, QLabel] = {}
        definiciones = (
            ("indicador_actual", "Endeudamiento actual"),
            ("cuota_maxima", "Cuota máxima aprobable"),
            ("capital_maximo", "Monto máximo préstamo"),
            ("cuota_solicitada", "Cuota crédito simulado"),
            ("dictamen", "Dictamen bancario"),
        )
        for col, (clave, titulo) in enumerate(definiciones):
            marco = QFrame()
            marco.setFrameShape(QFrame.Shape.StyledPanel)
            interno = QVBoxLayout(marco)
            interno.setContentsMargins(8, 6, 8, 6)
            rotulo = QLabel(titulo)
            rotulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            valor = QLabel("—")
            valor.setAlignment(Qt.AlignmentFlag.AlignCenter)
            valor.setStyleSheet("font-size: 14px; font-weight: 600;")
            interno.addWidget(rotulo)
            interno.addWidget(valor)
            rejilla_tarjetas.addWidget(marco, 0, col)
            self.rotulos_tarjetas[clave] = rotulo
            self.tarjetas[clave] = valor
        lay_inf.addLayout(rejilla_tarjetas)

        self.etiqueta_explicacion = QLabel("")
        self.etiqueta_explicacion.setWordWrap(True)
        lay_inf.addWidget(self.etiqueta_explicacion)

        lay_inf.addWidget(QLabel("Comparativa de capacidad máxima según plazo (sistema francés)"))
        self.tabla_escenarios = crear_tabla_sola_seleccion(
            ["Plazo", "Cuota máxima", "Capital máximo", "Intereses totales", "Cuota monto solicitado"]
        )
        lay_inf.addWidget(self.tabla_escenarios, 1)

        self.divisor_vertical.addWidget(grupo)
        self.divisor_vertical.addWidget(inferior)
        diseno.addWidget(self.divisor_vertical, 1)

        # Recálculo automático al cambiar moneda, perfil o plazo
        self.selector_moneda.currentIndexChanged.connect(lambda _i: self._cargar_datos_reales())
        self.selector_perfil.currentIndexChanged.connect(lambda _i: self.evaluar())
        self.campo_plazo.valueChanged.connect(lambda _v: self.evaluar())
        for campo in (
            self.campo_ingreso,
            self.campo_gastos,
            self.campo_cuotas,
            self.campo_tasa,
            self.campo_monto_solicitado,
        ):
            campo.returnPressed.connect(self.evaluar)

    def _poblar_monedas(self) -> None:
        actual = str(self.selector_moneda.currentData() or "").strip().upper()
        self.selector_moneda.blockSignals(True)
        self.selector_moneda.clear()
        monedas = self.servicio_finanzas.listar_monedas()
        idx_def = 0
        for i, fila in enumerate(monedas):
            codigo = str(fila["codigo"])
            simbolo = str(fila["simbolo"])
            self.selector_moneda.addItem(f"{codigo} ({simbolo})", codigo)
            if actual and codigo == actual:
                idx_def = i
            elif not actual and int(fila["es_principal"]) == 1:
                idx_def = i
        if self.selector_moneda.count() > 0:
            self.selector_moneda.setCurrentIndex(idx_def)
        self.selector_moneda.blockSignals(False)

    def _poblar_perfiles(self, ambito: str) -> None:
        if self._ultimo_ambito_perfiles == ambito:
            return
        self._ultimo_ambito_perfiles = ambito
        self.selector_perfil.blockSignals(True)
        self.selector_perfil.clear()
        lista = PERFILES_PERSONAL if ambito == "personal" else PERFILES_NEGOCIO
        for clave, etiqueta in lista:
            self.selector_perfil.addItem(etiqueta, clave)
        self.selector_perfil.setCurrentIndex(1)  # estándar
        self.selector_perfil.blockSignals(False)

        if ambito == "personal":
            self.rotulo_ingreso.setText("Ingresos mensuales recurrentes:")
            self.rotulo_gastos.setText("Gastos fijos mensuales:")
            self.rotulos_tarjetas["indicador_actual"].setText("Ratio DTI actual")
        else:
            self.rotulo_ingreso.setText("Ventas / ingresos mensuales:")
            self.rotulo_gastos.setText("Costos y gastos operativos:")
            self.rotulos_tarjetas["indicador_actual"].setText("Cobertura DSCR actual")

    def _cargar_datos_reales(self) -> None:
        codigo = str(self.selector_moneda.currentData() or "").strip().upper() or None
        insumos = self.servicio_finanzas.obtener_insumos_capacidad_endeudamiento(
            ambito=self._ambito,
            codigo_moneda=codigo,
        )
        self.campo_ingreso.setText(str(insumos["ingreso_promedio_mensual"]))
        self.campo_gastos.setText(str(insumos["gasto_promedio_mensual"]))
        self.campo_cuotas.setText(str(insumos["cuotas_vigentes_mensuales"]))
        self.evaluar()

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = "negocio" if ambito == "negocio" else "personal"
        dec = obtener_decimales_monto_ui()
        for campo in (
            self.campo_ingreso,
            self.campo_gastos,
            self.campo_cuotas,
            self.campo_tasa,
            self.campo_monto_solicitado,
        ):
            campo.actualizar_decimales(dec)
        self._poblar_monedas()
        self._poblar_perfiles(self._ambito)
        self._cargar_datos_reales()

    def evaluar(self) -> dict[str, object] | None:
        codigo = str(self.selector_moneda.currentData() or "").strip().upper() or None
        perfil = str(self.selector_perfil.currentData() or "estandar")
        try:
            resultado = self.servicio_finanzas.calcular_capacidad_endeudamiento(
                ingreso_mensual=self.campo_ingreso.texto_canonico(),
                gastos_fijos=self.campo_gastos.texto_canonico(),
                cuotas_actuales=self.campo_cuotas.texto_canonico(),
                tasa_interes_anual=self.campo_tasa.texto_canonico(),
                plazo_meses=self.campo_plazo.value(),
                ambito=self._ambito,
                perfil_riesgo=perfil,
                monto_solicitado=self.campo_monto_solicitado.texto_canonico(),
            )
        except ValueError as error:
            self.etiqueta_explicacion.setText(f"Entrada inválida: {error}")
            return None

        mapa = self.servicio_finanzas.obtener_mapa_monedas()
        cod = codigo or str(self.servicio_finanzas.obtener_moneda_principal()["codigo"])

        if self._ambito == "personal":
            self.tarjetas["indicador_actual"].setText(
                f"{resultado['dti_actual']}% / {resultado['tope_dti']}%"
            )
        else:
            dscr_txt = (
                "Sin deudas" if resultado["dscr_actual"] is None else f"{resultado['dscr_actual']}x"
            )
            self.tarjetas["indicador_actual"].setText(
                f"{dscr_txt} (mín. {resultado['dscr_minimo']}x)"
            )

        self.tarjetas["cuota_maxima"].setText(
            formatear_dinero_mapa(resultado["cuota_nueva_maxima"], cod, mapa)
        )
        self.tarjetas["capital_maximo"].setText(
            formatear_dinero_mapa(resultado["capital_maximo_aprobable"], cod, mapa)
        )
        cuota_sol = resultado["cuota_solicitada"]
        self.tarjetas["cuota_solicitada"].setText(
            formatear_dinero_mapa(cuota_sol, cod, mapa)
            if isinstance(cuota_sol, Decimal) and cuota_sol > CERO
            else "—"
        )
        dictamen = str(resultado["dictamen"])
        etiqueta_dict, color_dict = ETIQUETAS_DICTAMEN.get(dictamen, ("Evaluado", "#38BDF8"))
        self.tarjetas["dictamen"].setText(etiqueta_dict)
        self.tarjetas["dictamen"].setStyleSheet(
            f"font-size: 14px; font-weight: 700; color: {color_dict};"
        )
        self.etiqueta_explicacion.setText(str(resultado["explicacion"]))

        escenarios = resultado["escenarios_plazo"]
        self.tabla_escenarios.setRowCount(0)
        for fila in escenarios:
            i = self.tabla_escenarios.rowCount()
            self.tabla_escenarios.insertRow(i)
            self.tabla_escenarios.setItem(i, 0, QTableWidgetItem(f"{fila['plazo']} meses"))
            self.tabla_escenarios.setItem(
                i, 1, QTableWidgetItem(formatear_dinero_mapa(fila["cuota_maxima"], cod, mapa))
            )
            self.tabla_escenarios.setItem(
                i, 2, QTableWidgetItem(formatear_dinero_mapa(fila["capital_maximo"], cod, mapa))
            )
            self.tabla_escenarios.setItem(
                i, 3, QTableWidgetItem(formatear_dinero_mapa(fila["intereses_maximos"], cod, mapa))
            )
            cuota_m = fila["cuota_monto_solicitado"]
            self.tabla_escenarios.setItem(
                i,
                4,
                QTableWidgetItem(
                    formatear_dinero_mapa(cuota_m, cod, mapa)
                    if isinstance(cuota_m, Decimal) and cuota_m > CERO
                    else "—"
                ),
            )
        return resultado


__all__ = ["VistaCapacidadEndeudamiento"]
