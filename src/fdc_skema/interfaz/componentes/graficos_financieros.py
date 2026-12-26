"""Gráficos financieros vectoriales nativos con QPainter y aritmética Decimal."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QWidget

from fdc_skema.nucleo.base_datos import formatear_monto_contable

CERO = Decimal("0.00")
UNO = Decimal("1.00")
UN_ENTERO = Decimal("1")
ANGULO_COMPLETO = Decimal("5760")


def _entero_proporcional(valor: Decimal, maximo: Decimal, escala: int) -> int:
    if maximo <= CERO or valor <= CERO or escala <= 0:
        return 0
    calculado = (valor * Decimal(escala) / maximo).quantize(UN_ENTERO, rounding=ROUND_HALF_UP)
    return max(0, min(escala, int(calculado)))


class GraficosFinancieros(QWidget):
    """Dibuja 3 gráficos vectoriales: presupuesto, liquidez (doble barra lateral) y flujo 6m."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ingresos: list[Decimal] = [CERO for _ in range(6)]
        self._gastos: list[Decimal] = [CERO for _ in range(6)]
        self._etiquetas_meses: list[str] = ["M1", "M2", "M3", "M4", "M5", "M6"]
        self._categorias: list[tuple[str, Decimal, Decimal]] = []
        self._liquidez_items: list[tuple[str, Decimal]] = []
        self._liquidez_cuentas_detalle: list[tuple[str, Decimal, Decimal]] = []
        self._liquidez_total: Decimal = CERO
        self._simbolo: str = ""
        self.setMinimumHeight(230)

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
        self.update()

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
        self.update()

    def _color_acento(self) -> QColor:
        paleta = self.palette()
        acento = paleta.color(QPalette.ColorRole.Accent)
        if not acento.isValid():
            acento = paleta.color(QPalette.ColorRole.Highlight)
        if not acento.isValid():
            acento = QColor("#38BDF8")
        return acento

    def paintEvent(self, evento) -> None:  # noqa: N802
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        paleta = self.palette()
        fondo = paleta.color(QPalette.ColorRole.Base)
        alterno = paleta.color(QPalette.ColorRole.AlternateBase)
        texto = paleta.color(QPalette.ColorRole.WindowText)
        acento = self._color_acento()

        ancho = max(300, self.width())
        alto = max(160, self.height())
        translucido = self.window().testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        fondo_oscuro = (299 * fondo.red() + 587 * fondo.green() + 114 * fondo.blue()) < 128000
        fondo_tarjeta = QColor(fondo)
        if translucido and fondo_oscuro:
            fondo_tarjeta.setAlpha(105)
            linea_guia = QColor(acento.red(), acento.green(), acento.blue(), 68)
            color_anillo_vacio = QColor(acento.red(), acento.green(), acento.blue(), 42)
            color_centro = QColor(fondo)
            color_centro.setAlpha(215)
        else:
            borde_mid = paleta.color(QPalette.ColorRole.Mid)
            linea_guia = borde_mid if borde_mid.isValid() else alterno
            color_anillo_vacio = alterno
            color_centro = QColor(fondo)

        pintor.fillRect(self.rect(), fondo_tarjeta)
        pintor.setPen(QPen(linea_guia, 1))
        pintor.drawRect(0, 0, self.width() - 1, self.height() - 1)

        mitad_x = ancho // 2
        alto_liq = max(92, min(145, int(alto * 0.44)))
        pintor.drawLine(mitad_x, 8, mitad_x, alto - 8)
        pintor.drawLine(mitad_x + 8, alto_liq, ancho - 8, alto_liq)

        self._dibujar_presupuesto(pintor, 0, mitad_x, alto, texto, linea_guia, acento)
        self._dibujar_liquidez_doble_barra(
            pintor,
            mitad_x,
            0,
            ancho - mitad_x,
            alto_liq,
            texto,
            linea_guia,
            acento,
        )
        self._dibujar_barras(
            pintor,
            mitad_x,
            alto_liq,
            ancho - mitad_x,
            alto - alto_liq,
            texto,
            linea_guia,
        )
        pintor.end()

    def _dibujar_barras(
        self,
        pintor: QPainter,
        x: int,
        y: int,
        ancho: int,
        alto: int,
        color_texto: QColor,
        color_guia: QColor,
    ) -> None:
        margen_x = 12
        cabecera_y = y + 24
        base_y = y + alto - 22
        alto_util = max(24, base_y - cabecera_y - 6)

        fuente = pintor.font()
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(color_texto)
        pintor.drawText(x + margen_x, y + 17, "Ingresos vs. Gastos (6 meses)")

        fuente.setBold(False)
        fuente.setPointSize(max(7, fuente.pointSize() - 1))
        pintor.setFont(fuente)

        color_ingreso = QColor("#22C55E")
        color_gasto = QColor("#EF4444")
        if ancho >= 250:
            lx_ing = x + ancho - 118
            pintor.fillRect(lx_ing, y + 9, 7, 7, color_ingreso)
            pintor.drawText(lx_ing + 10, y + 16, "Ingresos")
            lx_gas = x + ancho - 58
            pintor.fillRect(lx_gas, y + 9, 7, 7, color_gasto)
            pintor.drawText(lx_gas + 10, y + 16, "Gastos")

        cantidad = max(1, len(self._ingresos))
        maximo = max(self._ingresos + self._gastos + [UNO])
        ancho_util = max(40, ancho - margen_x * 2)
        paso_grupo = ancho_util // cantidad
        ancho_barra = max(4, (paso_grupo - 8) // 2)

        pintor.setPen(QPen(color_guia, 1))
        pintor.drawLine(x + margen_x, base_y, x + ancho - margen_x, base_y)

        for idx in range(cantidad):
            gx = x + margen_x + idx * paso_grupo + 2
            val_ing = self._ingresos[idx] if idx < len(self._ingresos) else CERO
            val_gas = self._gastos[idx] if idx < len(self._gastos) else CERO
            h_ing = _entero_proporcional(val_ing, maximo, alto_util)
            h_gas = _entero_proporcional(val_gas, maximo, alto_util)

            if h_ing > 0:
                pintor.fillRect(gx, base_y - h_ing, ancho_barra, h_ing, color_ingreso)
            if h_gas > 0:
                pintor.fillRect(gx + ancho_barra + 2, base_y - h_gas, ancho_barra, h_gas, color_gasto)

            etiqueta = self._etiquetas_meses[idx][:6] if idx < len(self._etiquetas_meses) else ""
            pintor.setPen(color_texto)
            pintor.drawText(
                QRect(gx - 2, base_y + 3, paso_grupo, 16),
                Qt.AlignmentFlag.AlignCenter,
                etiqueta,
            )

    def _dibujar_presupuesto(
        self,
        pintor: QPainter,
        x: int,
        ancho: int,
        alto: int,
        color_texto: QColor,
        color_guia: QColor,
        color_acento: QColor,
    ) -> None:
        margen_x = 12
        fuente = pintor.font()
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(color_texto)
        pintor.drawText(x + margen_x, 18, "Gastos vs. Presupuesto")

        fuente.setBold(False)
        fuente.setPointSize(max(7, fuente.pointSize() - 1))
        pintor.setFont(fuente)

        if not self._categorias:
            pintor.drawText(
                QRect(x + margen_x, 30, ancho - margen_x * 2, alto - 40),
                Qt.AlignmentFlag.AlignCenter,
                "Sin gastos o presupuestos en el periodo.",
            )
            return

        y_actual = 34
        espacio_fila = max(28, (alto - 46) // max(1, len(self._categorias)))
        ancho_barra = max(50, ancho - margen_x * 2)

        from fdc_skema.interfaz.vistas._ayudantes import obtener_decimales_monto_ui

        dec = obtener_decimales_monto_ui()
        for nombre, gastado, presupuesto in self._categorias:
            etiqueta = nombre if len(nombre) <= 22 else f"{nombre[:21]}…"
            pintor.setPen(color_texto)
            gastado_txt = formatear_monto_contable(gastado, dec)
            presup_txt = formatear_monto_contable(presupuesto, dec)
            pintor.drawText(
                QRect(x + margen_x, y_actual, ancho_barra, 14),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{etiqueta}: {self._simbolo} {gastado_txt} / {presup_txt}",
            )
            by = y_actual + 16
            bh = 10
            pintor.setPen(QPen(color_guia, 1))
            pintor.fillRect(x + margen_x, by, ancho_barra, bh, color_guia)

            base = presupuesto if presupuesto > CERO else (gastado if gastado > CERO else UNO)
            relleno = _entero_proporcional(gastado, base, ancho_barra)
            color_barra = QColor("#EF4444") if (presupuesto > CERO and gastado > presupuesto) else color_acento
            if relleno > 0:
                pintor.fillRect(x + margen_x, by, relleno, bh, color_barra)
            y_actual += espacio_fila

    def _dibujar_liquidez_doble_barra(
        self,
        pintor: QPainter,
        x: int,
        y: int,
        ancho: int,
        alto: int,
        color_texto: QColor,
        color_guia: QColor,
        color_acento: QColor,
    ) -> None:
        from fdc_skema.interfaz.vistas._ayudantes import obtener_decimales_monto_ui

        margen_x = 12
        dec = obtener_decimales_monto_ui()
        fuente = pintor.font()
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(color_texto)
        pintor.drawText(x + margen_x, y + 17, "Liquidez por cuenta")

        total_txt = formatear_monto_contable(self._liquidez_total, dec)
        pintor.drawText(
            QRect(x + margen_x, y + 5, max(40, ancho - margen_x * 2), 16),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"Total: {self._simbolo} {total_txt}".strip(),
        )

        fuente.setBold(False)
        fuente.setPointSize(max(7, fuente.pointSize() - 1))
        pintor.setFont(fuente)

        if not self._liquidez_cuentas_detalle:
            pintor.drawText(
                QRect(x + margen_x, y + 26, max(40, ancho - margen_x * 2), max(20, alto - 34)),
                Qt.AlignmentFlag.AlignCenter,
                "Sin cuentas activas con saldo positivo.",
            )
            return

        total_pos = sum((val for _n, val, _i in self._liquidez_cuentas_detalle), CERO)
        escala_max = max(
            [val for _n, val, _i in self._liquidez_cuentas_detalle]
            + [ini for _n, _v, ini in self._liquidez_cuentas_detalle]
            + [UNO]
        )
        color_ref = QColor("#22C55E")
        items = self._liquidez_cuentas_detalle[:4]
        usar_dos_cols = len(items) >= 3 and ancho >= 270
        columnas = 2 if usar_dos_cols else 1
        ancho_col = (ancho - margen_x * 2 - (10 if usar_dos_cols else 0)) // columnas
        filas_por_col = (len(items) + columnas - 1) // columnas
        espacio_y = max(24, (alto - 42) // max(1, filas_por_col))

        for idx, (nombre, actual, inicial) in enumerate(items):
            col = idx % columnas
            fila = idx // columnas
            bx = x + margen_x + col * (ancho_col + 10)
            by = y + 26 + fila * espacio_y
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
                f"{etiqueta} · {self._simbolo} {val_txt} ({int(pct)}%)",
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

        ly = y + alto - 13
        pintor.fillRect(x + margen_x, ly + 2, 7, 6, color_acento)
        pintor.setPen(color_texto)
        pintor.drawText(x + margen_x + 10, ly + 8, "Actual")
        pintor.fillRect(x + margen_x + 56, ly + 2, 7, 6, color_ref)
        pintor.drawText(x + margen_x + 66, ly + 8, "Inicial")


__all__ = ["GraficosFinancieros"]
