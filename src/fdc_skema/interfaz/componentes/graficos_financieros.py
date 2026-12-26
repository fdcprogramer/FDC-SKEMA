"""Gráficos financieros vectoriales nativos con QPainter, Decimal y QSplitter ajustables."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from fdc_skema.interfaz.traductor_ui import tr
from fdc_skema.nucleo.base_datos import formatear_monto_contable

CERO = Decimal("0.00")
UNO = Decimal("1.00")
UN_ENTERO = Decimal("1")


def _entero_proporcional(valor: Decimal, maximo: Decimal, escala: int) -> int:
    if maximo <= CERO or valor <= CERO or escala <= 0:
        return 0
    calculado = (valor * Decimal(escala) / maximo).quantize(UN_ENTERO, rounding=ROUND_HALF_UP)
    return max(0, min(escala, int(calculado)))


class _PanelGraficoBase(QWidget):
    """Base visual de cada tarjeta gráfica independiente con borde 1px acorde al tema."""

    def __init__(self, contenedor: GraficosFinancieros, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._contenedor = contenedor

    def _colores_tema(self) -> tuple[QColor, QColor, QColor, QColor]:
        paleta = self.palette()
        fondo = paleta.color(QPalette.ColorRole.Base)
        alterno = paleta.color(QPalette.ColorRole.AlternateBase)
        texto = paleta.color(QPalette.ColorRole.WindowText)
        acento = paleta.color(QPalette.ColorRole.Accent)
        if not acento.isValid():
            acento = paleta.color(QPalette.ColorRole.Highlight)
        if not acento.isValid():
            acento = QColor("#38BDF8")

        translucido = self.window().testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        fondo_oscuro = (299 * fondo.red() + 587 * fondo.green() + 114 * fondo.blue()) < 128000
        fondo_tarjeta = QColor(fondo)
        if translucido and fondo_oscuro:
            fondo_tarjeta.setAlpha(105)
            linea_guia = QColor(acento.red(), acento.green(), acento.blue(), 68)
        else:
            borde_mid = paleta.color(QPalette.ColorRole.Mid)
            linea_guia = borde_mid if borde_mid.isValid() else alterno
        return fondo_tarjeta, linea_guia, texto, acento

    def _preparar_lienzo(self) -> tuple[QPainter, QColor, QColor, QColor]:
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        fondo_tarjeta, linea_guia, color_texto, color_acento = self._colores_tema()
        pintor.fillRect(self.rect(), fondo_tarjeta)
        pintor.setPen(QPen(linea_guia, 1))
        pintor.drawRect(0, 0, max(0, self.width() - 1), max(0, self.height() - 1))
        return pintor, linea_guia, color_texto, color_acento


class _LienzoGastosPresupuesto(_PanelGraficoBase):
    """Subpanel vectorial redimensionable: Gastos vs. Presupuesto."""

    def __init__(self, contenedor: GraficosFinancieros, parent: QWidget | None = None) -> None:
        super().__init__(contenedor, parent)
        self.setMinimumSize(140, 110)

    def paintEvent(self, evento) -> None:  # noqa: N802
        from fdc_skema.interfaz.vistas._ayudantes import obtener_decimales_monto_ui

        pintor, color_guia, color_texto, color_acento = self._preparar_lienzo()
        ancho = max(120, self.width())
        alto = max(90, self.height())
        margen_x = 12

        fuente = pintor.font()
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(color_texto)
        pintor.drawText(margen_x, 18, tr("Gastos vs. Presupuesto"))

        fuente.setBold(False)
        fuente.setPointSize(max(7, fuente.pointSize() - 1))
        pintor.setFont(fuente)

        categorias = self._contenedor._categorias
        simbolo = self._contenedor._simbolo
        if not categorias:
            pintor.drawText(
                QRect(margen_x, 30, ancho - margen_x * 2, alto - 40),
                Qt.AlignmentFlag.AlignCenter,
                tr("Sin gastos o presupuestos en el periodo."),
            )
            pintor.end()
            return

        y_actual = 32
        espacio_fila = max(28, (alto - 44) // max(1, len(categorias)))
        ancho_barra = max(40, ancho - margen_x * 2)
        dec = obtener_decimales_monto_ui()

        for nombre, gastado, presupuesto in categorias:
            if y_actual + 26 > alto:
                break
            etiqueta = nombre if len(nombre) <= 22 else f"{nombre[:21]}…"
            pintor.setPen(color_texto)
            gastado_txt = formatear_monto_contable(gastado, dec)
            presup_txt = formatear_monto_contable(presupuesto, dec)
            pintor.drawText(
                QRect(margen_x, y_actual, ancho_barra, 14),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{etiqueta}: {simbolo} {gastado_txt} / {presup_txt}",
            )
            by = y_actual + 16
            bh = 10
            pintor.fillRect(margen_x, by, ancho_barra, bh, color_guia)
            base = presupuesto if presupuesto > CERO else (gastado if gastado > CERO else UNO)
            relleno = _entero_proporcional(gastado, base, ancho_barra)
            color_barra = (
                QColor("#EF4444") if (presupuesto > CERO and gastado > presupuesto) else color_acento
            )
            if relleno > 0:
                pintor.fillRect(margen_x, by, relleno, bh, color_barra)
            y_actual += espacio_fila
        pintor.end()


class _LienzoLiquidezCuentas(_PanelGraficoBase):
    """Subpanel vectorial redimensionable: Liquidez por cuenta en doble barra lateral."""

    def __init__(self, contenedor: GraficosFinancieros, parent: QWidget | None = None) -> None:
        super().__init__(contenedor, parent)
        self.setMinimumSize(140, 82)

    def paintEvent(self, evento) -> None:  # noqa: N802
        from fdc_skema.interfaz.vistas._ayudantes import obtener_decimales_monto_ui

        pintor, color_guia, color_texto, color_acento = self._preparar_lienzo()
        ancho = max(120, self.width())
        alto = max(72, self.height())
        margen_x = 12
        dec = obtener_decimales_monto_ui()

        fuente = pintor.font()
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(color_texto)
        pintor.drawText(margen_x, 17, tr("Liquidez por cuenta"))

        if ancho >= 210:
            total_txt = formatear_monto_contable(self._contenedor._liquidez_total, dec)
            pintor.drawText(
                QRect(margen_x, 5, max(40, ancho - margen_x * 2), 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"Total: {self._contenedor._simbolo} {total_txt}".strip(),
            )

        fuente.setBold(False)
        fuente.setPointSize(max(7, fuente.pointSize() - 1))
        pintor.setFont(fuente)

        detalle = self._contenedor._liquidez_cuentas_detalle
        if not detalle:
            pintor.drawText(
                QRect(margen_x, 24, max(40, ancho - margen_x * 2), max(20, alto - 30)),
                Qt.AlignmentFlag.AlignCenter,
                tr("Sin cuentas activas con saldo positivo."),
            )
            pintor.end()
            return

        total_pos = sum((val for _n, val, _i in detalle), CERO)
        escala_max = max(
            [val for _n, val, _i in detalle]
            + [ini for _n, _v, ini in detalle]
            + [UNO]
        )
        color_ref = QColor("#22C55E")
        items = detalle[:4]
        usar_dos_cols = len(items) >= 3 and ancho >= 270
        columnas = 2 if usar_dos_cols else 1
        ancho_col = max(40, (ancho - margen_x * 2 - (10 if usar_dos_cols else 0)) // columnas)
        filas_por_col = (len(items) + columnas - 1) // columnas
        espacio_y = max(23, (alto - 40) // max(1, filas_por_col))

        for idx, (nombre, actual, inicial) in enumerate(items):
            col = idx % columnas
            fila = idx // columnas
            bx = margen_x + col * (ancho_col + 10)
            by = 25 + fila * espacio_y
            if by + 20 > alto - 14:
                continue
            pct = (
                Decimal("0")
                if total_pos <= CERO
                else (actual * Decimal("100") / total_pos).quantize(UN_ENTERO, rounding=ROUND_HALF_UP)
            )
            etiqueta = nombre if len(nombre) <= 14 else f"{nombre[:13]}…"
            val_txt = formatear_monto_contable(actual, dec)
            pintor.setPen(color_texto)
            pintor.drawText(
                QRect(bx, by, ancho_col, 13),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{etiqueta} · {self._contenedor._simbolo} {val_txt} ({int(pct)}%)",
            )
            y_b1 = by + 13
            pintor.fillRect(bx, y_b1, ancho_col, 5, color_guia)
            w_act = _entero_proporcional(actual, escala_max, ancho_col)
            if w_act > 0:
                pintor.fillRect(bx, y_b1, w_act, 5, color_acento)

            y_b2 = y_b1 + 6
            pintor.fillRect(bx, y_b2, ancho_col, 4, color_guia)
            w_ini = _entero_proporcional(inicial, escala_max, ancho_col)
            if w_ini > 0:
                pintor.fillRect(bx, y_b2, w_ini, 4, color_ref)

        ly = alto - 13
        pintor.fillRect(margen_x, ly + 2, 7, 6, color_acento)
        pintor.setPen(color_texto)
        pintor.drawText(margen_x + 10, ly + 8, tr("Actual"))
        pintor.fillRect(margen_x + 56, ly + 2, 7, 6, color_ref)
        pintor.drawText(margen_x + 66, ly + 8, tr("Inicial"))
        pintor.end()


class _LienzoFlujoSeisMeses(_PanelGraficoBase):
    """Subpanel vectorial redimensionable: Ingresos vs. Gastos (últimos 6 meses)."""

    def __init__(self, contenedor: GraficosFinancieros, parent: QWidget | None = None) -> None:
        super().__init__(contenedor, parent)
        self.setMinimumSize(140, 95)

    def paintEvent(self, evento) -> None:  # noqa: N802
        pintor, color_guia, color_texto, _color_acento = self._preparar_lienzo()
        ancho = max(120, self.width())
        alto = max(80, self.height())
        margen_x = 12
        cabecera_y = 24
        base_y = alto - 20
        alto_util = max(20, base_y - cabecera_y - 6)

        fuente = pintor.font()
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(color_texto)
        pintor.drawText(margen_x, 17, tr("Ingresos vs. Gastos (6 meses)"))

        fuente.setBold(False)
        fuente.setPointSize(max(7, fuente.pointSize() - 1))
        pintor.setFont(fuente)

        color_ingreso = QColor("#22C55E")
        color_gasto = QColor("#EF4444")
        if ancho >= 260:
            lx_ing = ancho - 118
            pintor.fillRect(lx_ing, 9, 7, 7, color_ingreso)
            pintor.drawText(lx_ing + 10, 16, tr("Ingresos"))
            lx_gas = ancho - 58
            pintor.fillRect(lx_gas, 9, 7, 7, color_gasto)
            pintor.drawText(lx_gas + 10, 16, tr("Gastos"))

        ingresos = self._contenedor._ingresos
        gastos = self._contenedor._gastos
        etiquetas = self._contenedor._etiquetas_meses
        cantidad = max(1, len(ingresos))
        maximo = max(ingresos + gastos + [UNO])
        ancho_util = max(40, ancho - margen_x * 2)
        paso_grupo = ancho_util // cantidad
        ancho_barra = max(3, (paso_grupo - 8) // 2)

        pintor.setPen(QPen(color_guia, 1))
        pintor.drawLine(margen_x, base_y, ancho - margen_x, base_y)

        for idx in range(cantidad):
            gx = margen_x + idx * paso_grupo + 2
            val_ing = ingresos[idx] if idx < len(ingresos) else CERO
            val_gas = gastos[idx] if idx < len(gastos) else CERO
            h_ing = _entero_proporcional(val_ing, maximo, alto_util)
            h_gas = _entero_proporcional(val_gas, maximo, alto_util)

            if h_ing > 0:
                pintor.fillRect(gx, base_y - h_ing, ancho_barra, h_ing, color_ingreso)
            if h_gas > 0:
                pintor.fillRect(gx + ancho_barra + 2, base_y - h_gas, ancho_barra, h_gas, color_gasto)

            etiqueta = tr(etiquetas[idx][:6]) if idx < len(etiquetas) else ""
            pintor.setPen(color_texto)
            pintor.drawText(
                QRect(gx - 2, base_y + 2, paso_grupo, 16),
                Qt.AlignmentFlag.AlignCenter,
                etiqueta,
            )
        pintor.end()


class GraficosFinancieros(QWidget):
    """Contenedor de 3 gráficos vectoriales divididos por QSplitter reales arrastrables."""

    def __init__(
        self,
        parent: QWidget | None = None,
        gestor_ajustes=None,
    ) -> None:
        super().__init__(parent)
        self.gestor_ajustes = gestor_ajustes
        self._ingresos: list[Decimal] = [CERO for _ in range(6)]
        self._gastos: list[Decimal] = [CERO for _ in range(6)]
        self._etiquetas_meses: list[str] = ["M1", "M2", "M3", "M4", "M5", "M6"]
        self._categorias: list[tuple[str, Decimal, Decimal]] = []
        self._liquidez_items: list[tuple[str, Decimal]] = []
        self._liquidez_cuentas_detalle: list[tuple[str, Decimal, Decimal]] = []
        self._liquidez_total: Decimal = CERO
        self._simbolo: str = ""
        self.setMinimumHeight(140)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        self.divisor_graficos_horizontal = QSplitter(Qt.Orientation.Horizontal)
        self.divisor_graficos_horizontal.setChildrenCollapsible(False)

        self.divisor_graficos_derecha = QSplitter(Qt.Orientation.Vertical)
        self.divisor_graficos_derecha.setChildrenCollapsible(False)

        self.lienzo_presupuesto = _LienzoGastosPresupuesto(self)
        self.lienzo_liquidez = _LienzoLiquidezCuentas(self)
        self.lienzo_flujo = _LienzoFlujoSeisMeses(self)

        self.divisor_graficos_derecha.addWidget(self.lienzo_liquidez)
        self.divisor_graficos_derecha.addWidget(self.lienzo_flujo)

        self.divisor_graficos_horizontal.addWidget(self.lienzo_presupuesto)
        self.divisor_graficos_horizontal.addWidget(self.divisor_graficos_derecha)

        self._restaurar_divisor(
            self.divisor_graficos_derecha,
            "tablero_graficos_derecha",
            [115, 135],
        )
        self._restaurar_divisor(
            self.divisor_graficos_horizontal,
            "tablero_graficos_horizontal",
            [315, 315],
        )

        raiz.addWidget(self.divisor_graficos_horizontal, 1)

    def _restaurar_divisor(
        self,
        divisor: QSplitter,
        clave: str,
        por_defecto: list[int],
    ) -> None:
        if self.gestor_ajustes is not None and hasattr(self.gestor_ajustes, "obtener_tamanos_divisor"):
            guardados = self.gestor_ajustes.obtener_tamanos_divisor(clave)
            divisor.setSizes(guardados if guardados else por_defecto)
            divisor.splitterMoved.connect(
                lambda _pos, _idx, c=clave, d=divisor: self.gestor_ajustes.guardar_tamanos_divisor(
                    c, d.sizes()
                )
            )
        else:
            divisor.setSizes(por_defecto)

    def _refrescar_lienzos(self) -> None:
        self.lienzo_presupuesto.update()
        self.lienzo_liquidez.update()
        self.lienzo_flujo.update()
        self.update()

    def actualizar_datos(
        self,
        ingresos: list[Decimal],
        gastos: list[Decimal],
        gasto_categoria: Decimal,
        presupuesto: Decimal,
        liquidez: list[Decimal],
    ) -> None:
        self._ingresos = list(ingresos[:6]) or [CERO for _ in range(6)]
        self._gastos = list(gastos[:6]) or [CERO for _ in range(6)]
        self._etiquetas_meses = [f"M{i}" for i in range(1, len(self._ingresos) + 1)]
        tope = presupuesto if presupuesto > CERO else UNO
        self._categorias = [("Ejecución global", gasto_categoria, tope)]
        self._liquidez_items = [
            (f"Cuenta {i}", v) for i, v in enumerate(liquidez, start=1) if v > CERO
        ]
        self._liquidez_cuentas_detalle = [
            (f"Cuenta {i}", v, v) for i, v in enumerate(liquidez, start=1) if v > CERO
        ]
        self._liquidez_total = sum((v for _n, v in self._liquidez_items), CERO)
        self._refrescar_lienzos()

    def actualizar_desde_tablero(
        self,
        resumen_tablero: dict[str, object],
        saldos_cuentas: list[dict[str, object]],
    ) -> None:
        self._simbolo = str(resumen_tablero.get("simbolo_principal") or "")
        serie = resumen_tablero.get("serie_6_meses")
        if isinstance(serie, list) and serie:
            self._ingresos = [
                item["ingresos"] if isinstance(item.get("ingresos"), Decimal) else CERO
                for item in serie[-6:]
            ]
            self._gastos = [
                item["gastos"] if isinstance(item.get("gastos"), Decimal) else CERO
                for item in serie[-6:]
            ]
            self._etiquetas_meses = [str(item.get("etiqueta") or "") for item in serie[-6:]]
        else:
            self._ingresos = [CERO for _ in range(6)]
            self._gastos = [CERO for _ in range(6)]
            self._etiquetas_meses = [f"M{i}" for i in range(1, 7)]

        ejecucion = resumen_tablero.get("ejecucion_presupuestaria")
        categorias: list[tuple[str, Decimal, Decimal]] = []
        if isinstance(ejecucion, list):
            for fila in ejecucion:
                presup = fila["presupuesto"] if isinstance(fila.get("presupuesto"), Decimal) else CERO
                gastado = fila["gastado"] if isinstance(fila.get("gastado"), Decimal) else CERO
                if presup > CERO or gastado > CERO:
                    categorias.append((str(fila.get("categoria") or "Categoría"), gastado, presup))
        categorias.sort(key=lambda item: item[1], reverse=True)
        self._categorias = categorias[:5]

        liquidez_items: list[tuple[str, Decimal]] = []
        liquidez_detalle: list[tuple[str, Decimal, Decimal]] = []
        for cuenta in saldos_cuentas:
            if not bool(cuenta.get("activa", True)):
                continue
            valor = cuenta.get("saldo_en_principal")
            valor_ini = cuenta.get("saldo_inicial_en_principal")
            if isinstance(valor, Decimal) and valor > CERO:
                nombre_cta = str(cuenta.get("nombre") or "Cuenta")
                ini_dec = valor_ini if isinstance(valor_ini, Decimal) and valor_ini > CERO else CERO
                liquidez_items.append((nombre_cta, valor))
                liquidez_detalle.append((nombre_cta, valor, ini_dec))
        liquidez_items.sort(key=lambda item: item[1], reverse=True)
        liquidez_detalle.sort(key=lambda item: item[1], reverse=True)
        self._liquidez_items = liquidez_items[:6]
        self._liquidez_cuentas_detalle = liquidez_detalle[:6]
        total_liq = resumen_tablero.get("liquidez_cuentas")
        self._liquidez_total = (
            total_liq
            if isinstance(total_liq, Decimal)
            else sum((v for _n, v in liquidez_items), CERO)
        )
        self._refrescar_lienzos()


__all__ = ["GraficosFinancieros"]
