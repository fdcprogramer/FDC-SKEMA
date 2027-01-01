"""Tablero general: métricas, gráficos vectoriales, saldos, presupuesto y alertas."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QProgressBar,
    QScrollArea,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.graficos_financieros import GraficosFinancieros
from fdc_skema.interfaz.vistas._ayudantes import (
    MESES_LARGOS_ES,
    crear_divisor_vista,
    crear_tabla_sola_seleccion,
    fecha_corta,
    formatear_dinero,
    formatear_dinero_mapa,
)
from fdc_skema.nucleo.base_datos import convertir_a_decimal
from fdc_skema.nucleo.catalogo_monedas import describir_recurrencia_categoria


class VistaTablero(QWidget):
    """Panorama financiero del mes en curso con gráficos vectoriales y divisores ajustables."""

    cambio_registrado = Signal()

    def __init__(
        self,
        servicio_finanzas,
        servicio_agenda,
        servicio_archivos,
        gestor_ajustes=None,
    ) -> None:
        super().__init__()
        self.servicio_finanzas = servicio_finanzas
        self.servicio_agenda = servicio_agenda
        self.servicio_archivos = servicio_archivos
        self.gestor_ajustes = gestor_ajustes
        self._ambito: str | None = None
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(10, 10, 10, 10)
        diseno.setSpacing(8)

        self.etiqueta_periodo = QLabel("")
        self.etiqueta_periodo.setStyleSheet("font-size: 14px; font-weight: 600;")
        diseno.addWidget(self.etiqueta_periodo)

        rejilla = QGridLayout()
        rejilla.setSpacing(6)
        self.tarjetas: dict[str, QLabel] = {}
        self.rotulos_tarjetas: dict[str, QLabel] = {}
        definiciones = (
            ("ingresos", "Ingresos del mes"),
            ("gastos", "Gastos del mes"),
            ("ahorro_neto", "Flujo neto"),
            ("liquidez_cuentas", "Liquidez cuentas"),
            ("patrimonio_neto", "Patrimonio neto"),
            ("contextual", "Salud 50/30/20"),
        )
        for columna, (clave, titulo) in enumerate(definiciones):
            marco = QFrame()
            marco.setFrameShape(QFrame.Shape.StyledPanel)
            interno = QVBoxLayout(marco)
            interno.setContentsMargins(8, 6, 8, 6)
            rotulo = QLabel(titulo)
            rotulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            valor = QLabel("0,00")
            valor.setAlignment(Qt.AlignmentFlag.AlignCenter)
            valor.setStyleSheet("font-size: 14px; font-weight: 600;")
            interno.addWidget(rotulo)
            interno.addWidget(valor)
            rejilla.addWidget(marco, 0, columna)
            self.tarjetas[clave] = valor
            self.rotulos_tarjetas[clave] = rotulo
        diseno.addLayout(rejilla)

        self.divisor_vertical = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "tablero_divisor_vertical_v2",
            [300, 230],
        )

        # Franja 1 (superior): Ejecución presupuestaria (izq) + Gráficos compactos (der)
        self.divisor_superior = crear_divisor_vista(
            Qt.Orientation.Horizontal,
            self.gestor_ajustes,
            "tablero_divisor_superior_v2",
            [330, 630],
        )
        panel_presup = QFrame()
        panel_presup.setFrameShape(QFrame.Shape.StyledPanel)
        lay_presup = QVBoxLayout(panel_presup)
        lay_presup.setContentsMargins(8, 8, 8, 8)
        lay_presup.setSpacing(6)
        titulo_presup = QLabel("Ejecución del presupuesto mensual por categoría")
        titulo_presup.setStyleSheet("font-weight: 600;")
        titulo_presup.setWordWrap(True)
        lay_presup.addWidget(titulo_presup)
        zona_barras = QScrollArea()
        zona_barras.setWidgetResizable(True)
        zona_barras.setFrameShape(QFrame.Shape.NoFrame)
        self.contenedor_barras = QWidget()
        self.diseno_barras = QVBoxLayout(self.contenedor_barras)
        self.diseno_barras.setContentsMargins(0, 0, 0, 0)
        self.diseno_barras.setSpacing(6)
        zona_barras.setWidget(self.contenedor_barras)
        lay_presup.addWidget(zona_barras, 1)

        self.graficos = GraficosFinancieros(gestor_ajustes=self.gestor_ajustes)
        self.divisor_superior.addWidget(panel_presup)
        self.divisor_superior.addWidget(self.graficos)
        self.divisor_vertical.addWidget(self.divisor_superior)

        # Franja 2 (inferior): Saldos reales y alertas divididos horizontalmente
        self.divisor_centro = crear_divisor_vista(
            Qt.Orientation.Horizontal,
            self.gestor_ajustes,
            "tablero_divisor_centro",
            [470, 470],
        )
        panel_saldos = QWidget()
        lay_saldos = QVBoxLayout(panel_saldos)
        lay_saldos.setContentsMargins(0, 0, 0, 0)
        lay_saldos.addWidget(QLabel("Saldos reales por cuenta"))
        self.tabla_saldos = crear_tabla_sola_seleccion(
            ["Cuenta", "Ámbito", "Divisa", "Saldo actual", "Estado"]
        )
        cabecera_saldos = self.tabla_saldos.horizontalHeader()
        cabecera_saldos.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        cabecera_saldos.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        cabecera_saldos.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        cabecera_saldos.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        cabecera_saldos.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        lay_saldos.addWidget(self.tabla_saldos, 1)

        panel_alertas = QWidget()
        lay_alertas = QVBoxLayout(panel_alertas)
        lay_alertas.setContentsMargins(0, 0, 0, 0)
        lay_alertas.addWidget(QLabel("Alertas y próximos vencimientos"))
        self.lista_alertas = QListWidget()
        lay_alertas.addWidget(self.lista_alertas, 1)

        self.divisor_centro.addWidget(panel_saldos)
        self.divisor_centro.addWidget(panel_alertas)
        self.divisor_vertical.addWidget(self.divisor_centro)

        diseno.addWidget(self.divisor_vertical, 1)

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = ambito
        hoy = date.today()
        moneda_base = (
            self.gestor_ajustes.obtener_moneda_base_ambito(ambito)
            if self.gestor_ajustes is not None
            else None
        )
        cache_tasas = (
            self.gestor_ajustes.cache_tasas_mundiales
            if self.gestor_ajustes is not None
            else None
        )
        resumen = self.servicio_finanzas.obtener_resumen_tablero(
            hoy.year,
            hoy.month,
            ambito,
            codigo_moneda_base=moneda_base,
            cache_tasas_usd=cache_tasas,
        )
        saldos = self.servicio_finanzas.obtener_saldos_cuentas(
            ambito,
            codigo_moneda_base=moneda_base,
            cache_tasas_usd=cache_tasas,
        )
        mapa_monedas = self.servicio_finanzas.obtener_mapa_monedas()
        simbolo = str(resumen.get("simbolo_principal") or "")
        moneda = str(resumen.get("moneda_principal") or "")
        etiqueta_amb = "Consolidado" if not ambito else ambito.capitalize()

        self.etiqueta_periodo.setText(
            f"Resumen Financiero ({etiqueta_amb}) — {MESES_LARGOS_ES[hoy.month - 1]} de {hoy.year} · Base {moneda}"
        )

        for clave in ("ingresos", "gastos", "ahorro_neto", "liquidez_cuentas", "patrimonio_neto"):
            self.tarjetas[clave].setText(formatear_dinero(resumen[clave], simbolo))

        if ambito == "negocio":
            self.rotulos_tarjetas["contextual"].setText("Balance impuestos")
            saldo_imp = resumen["impuestos"]["saldo_impuesto"]
            self.tarjetas["contextual"].setText(formatear_dinero(saldo_imp, simbolo))
        else:
            self.rotulos_tarjetas["contextual"].setText("Salud 50/30/20")
            puntaje = int(resumen["salud_financiera"]["puntaje_salud"])
            self.tarjetas["contextual"].setText(f"{puntaje} / 100")

        self.graficos.actualizar_desde_tablero(resumen, saldos)

        self.tabla_saldos.setRowCount(0)
        for fila in saldos:
            indice = self.tabla_saldos.rowCount()
            self.tabla_saldos.insertRow(indice)
            self.tabla_saldos.setItem(indice, 0, QTableWidgetItem(str(fila["nombre"])))
            self.tabla_saldos.setItem(indice, 1, QTableWidgetItem(str(fila["ambito"]).capitalize()))
            self.tabla_saldos.setItem(indice, 2, QTableWidgetItem(str(fila["codigo_moneda"])))
            self.tabla_saldos.setItem(
                indice,
                3,
                QTableWidgetItem(
                    formatear_dinero_mapa(
                        fila["saldo_actual"], str(fila["codigo_moneda"]), mapa_monedas
                    )
                ),
            )
            self.tabla_saldos.setItem(
                indice, 4, QTableWidgetItem("Activa" if fila["activa"] else "Inactiva")
            )

        while self.diseno_barras.count():
            elemento = self.diseno_barras.takeAt(0)
            if elemento.widget():
                elemento.widget().deleteLater()
        total_barras = 0
        for ejecucion in resumen["ejecucion_presupuestaria"]:
            presupuesto = convertir_a_decimal(ejecucion["presupuesto"])
            if presupuesto <= Decimal("0.00"):
                continue
            porcentaje = convertir_a_decimal(ejecucion["porcentaje"])
            fila_barra = QVBoxLayout()
            fila_barra.setContentsMargins(0, 0, 0, 2)
            fila_barra.setSpacing(2)
            rotulo = QLabel(str(ejecucion["categoria"]))
            rotulo.setWordWrap(True)
            barra = QProgressBar()
            barra.setRange(0, 100)
            barra.setValue(min(100, int(porcentaje)))
            barra.setFormat(
                f"{formatear_dinero(ejecucion['gastado'], simbolo)} de "
                f"{formatear_dinero(presupuesto, simbolo)} (%p%)"
            )
            fila_barra.addWidget(rotulo)
            fila_barra.addWidget(barra)
            contenedor = QWidget()
            contenedor.setLayout(fila_barra)
            self.diseno_barras.addWidget(contenedor)
            total_barras += 1
        if total_barras == 0:
            vacio = QLabel("Sin presupuestos asignados en este ámbito.")
            vacio.setWordWrap(True)
            self.diseno_barras.addWidget(vacio)
        self.diseno_barras.addStretch(1)

        self.lista_alertas.clear()
        incompletos = self.servicio_finanzas.contar_registros_incompletos(ambito)
        if incompletos > 0:
            self.lista_alertas.addItem(
                f"Actividades financieras sin cuenta asignada: {incompletos} (revisa Kanban o Movimientos)"
            )
        pendientes = int(resumen.get("cantidad_pendientes", 0))
        if pendientes > 0:
            self.lista_alertas.addItem(
                f"Pendientes del mes: {pendientes} "
                f"(cobrar {formatear_dinero(resumen['pendientes_cobrar'], simbolo)} · "
                f"pagar {formatear_dinero(resumen['pendientes_pagar'], simbolo)})"
            )
        for articulo in resumen["inventario_bajo_minimo"]:
            self.lista_alertas.addItem(
                f"Inventario bajo mínimo: {articulo['nombre']} "
                f"({articulo['existencia_actual']} ≤ {articulo['existencia_minima']})"
            )
        for categoria in self.servicio_finanzas.listar_categorias(ambito=ambito):
            desc_cat = describir_recurrencia_categoria(
                str(categoria["frecuencia_recurrencia"] or "ninguna"),
                int(categoria["dia_vencimiento"]) if categoria["dia_vencimiento"] else None,
                int(categoria["mes_recurrencia"]) if categoria["mes_recurrencia"] else None,
                str(categoria["fechas_personalizadas"] or ""),
            )
            if desc_cat != "—":
                self.lista_alertas.addItem(f"Pago agendado: {categoria['nombre']} — {desc_cat}")
        for deuda in self.servicio_finanzas.listar_deudas(ambito):
            desc_d = describir_recurrencia_categoria(
                str(deuda["frecuencia_recurrencia"] or "ninguna"),
                int(deuda["dia_corte"]) if deuda["dia_corte"] else None,
                int(deuda["mes_recurrencia"]) if deuda["mes_recurrencia"] else None,
                str(deuda["fechas_personalizadas"] or ""),
            )
            if desc_d != "—":
                self.lista_alertas.addItem(f"Pago de deuda: {deuda['nombre']} — {desc_d}")
        for meta in self.servicio_finanzas.listar_metas(ambito=ambito):
            if meta["fecha_meta"]:
                self.lista_alertas.addItem(
                    f"Meta de ahorro: {meta['nombre']} — {fecha_corta(str(meta['fecha_meta']))}"
                )
        if self.lista_alertas.count() == 0:
            self.lista_alertas.addItem("Sin alertas pendientes.")


__all__ = ["VistaTablero"]
