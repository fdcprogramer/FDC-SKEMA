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
    """Dibuja 3 gráficos vectoriales: barras 6 meses, presupuesto y anillo de liquidez."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ingresos: list[Decimal] = [CERO for _ in range(6)]
        self._gastos: list[Decimal] = [CERO for _ in range(6)]
        self._etiquetas_meses: list[str] = ["M1", "M2", "M3", "M4", "M5", "M6"]
        self._categorias: list[tuple[str, Decimal, Decimal]] = []
        self._liquidez_items: list[tuple[str, Decimal]] = []
        self._liquidez_total: Decimal = CERO
        self._simbolo: str = ""
        self.setMinimumHeight(210)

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
        for cuenta in saldos_cuentas:
            if not bool(cuenta.get("activa", True)):
                continue
            valor = cuenta.get("saldo_en_principal")
            if isinstance(valor, Decimal) and valor > CERO:
                liquidez_items.append((str(cuenta.get("nombre") or "Cuenta"), valor))
        liquidez_items.sort(key=lambda item: item[1], reverse=True)
        self._liquidez_items = liquidez_items[:6]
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

        tercio = ancho // 3
        pintor.drawLine(tercio, 8, tercio, alto - 8)
        pintor.drawLine(tercio * 2, 8, tercio * 2, alto - 8)

        self._dibujar_barras(pintor, 0, tercio, alto, texto, linea_guia)
        self._dibujar_presupuesto(pintor, tercio, tercio, alto, texto, linea_guia, acento)
        self._dibujar_liquidez(
            pintor,
            tercio * 2,
            ancho - tercio * 2,
            alto,
            texto,
            color_centro,
            color_anillo_vacio,
            acento,
        )
        pintor.end()

    def _dibujar_barras(
        self,
        pintor: QPainter,
        x: int,
        ancho: int,
        alto: int,
        color_texto: QColor,
        color_guia: QColor,
    ) -> None:
        margen_x = 12
        cabecera_y = 26
        base_y = alto - 28
        alto_util = max(30, base_y - cabecera_y - 10)

        fuente = pintor.font()
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(color_texto)
        pintor.drawText(x + margen_x, 18, "Ingresos vs. Gastos (6 meses)")

        fuente.setBold(False)
        fuente.setPointSize(max(7, fuente.pointSize() - 1))
        pintor.setFont(fuente)

        cantidad = max(1, len(self._ingresos))
        maximo = max(self._ingresos + self._gastos + [UNO])
        ancho_util = max(40, ancho - margen_x * 2)
        paso_grupo = ancho_util // cantidad
        ancho_barra = max(4, (paso_grupo - 8) // 2)

        pintor.setPen(QPen(color_guia, 1))
        pintor.drawLine(x + margen_x, base_y, x + ancho - margen_x, base_y)

        color_ingreso = QColor("#22C55E")
        color_gasto = QColor("#EF4444")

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
                QRect(gx - 2, base_y + 4, paso_grupo, 18),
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

    def _dibujar_liquidez(
        self,
        pintor: QPainter,
        x: int,
        ancho: int,
        alto: int,
        color_texto: QColor,
        color_fondo: QColor,
        color_guia: QColor,
        color_acento: QColor,
    ) -> None:
        margen_x = 12
        fuente = pintor.font()
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(color_texto)
        pintor.drawText(x + margen_x, 18, "Liquidez por cuenta")

        fuente.setBold(False)
        fuente.setPointSize(max(7, fuente.pointSize() - 1))
        pintor.setFont(fuente)

        diametro = max(70, min(ancho - 28, alto - 78))
        cx = x + ancho // 2
        cy = 30 + diametro // 2
        rect_ext = QRect(cx - diametro // 2, cy - diametro // 2, diametro, diametro)

        total = sum((v for _n, v in self._liquidez_items), CERO)
        colores = [
            color_acento,
            QColor("#22C55E"),
            QColor("#A855F7"),
            QColor("#F59E0B"),
            QColor("#06B6D4"),
            QColor("#F43F5E"),
        ]

        if total <= CERO or not self._liquidez_items:
            pintor.setPen(Qt.PenStyle.NoPen)
            pintor.setBrush(color_guia)
            pintor.drawEllipse(rect_ext)
        else:
            angulo_inicio = 0
            for idx, (_nombre, valor) in enumerate(self._liquidez_items):
                if idx == len(self._liquidez_items) - 1:
                    angulo_arco = 5760 - angulo_inicio
                else:
                    calculo = (valor * ANGULO_COMPLETO / total).quantize(
                        UN_ENTERO, rounding=ROUND_HALF_UP
                    )
                    angulo_arco = max(0, int(calculo))
                pintor.setPen(Qt.PenStyle.NoPen)
                pintor.setBrush(colores[idx % len(colores)])
                pintor.drawPie(rect_ext, angulo_inicio, angulo_arco)
                angulo_inicio += angulo_arco

        interno = (diametro * 58) // 100
        rect_int = QRect(cx - interno // 2, cy - interno // 2, interno, interno)
        pintor.setBrush(color_fondo)
        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.drawEllipse(rect_int)

        from fdc_skema.interfaz.vistas._ayudantes import obtener_decimales_monto_ui

        pintor.setPen(color_texto)
        total_txt = formatear_monto_contable(self._liquidez_total, obtener_decimales_monto_ui())
        pintor.drawText(
            rect_int,
            Qt.AlignmentFlag.AlignCenter,
            f"{self._simbolo} {total_txt}".strip(),
        )

        # Leyenda compacta
        ly = rect_ext.bottom() + 8
        for idx, (nombre, _valor) in enumerate(self._liquidez_items[:3]):
            etiqueta = nombre if len(nombre) <= 18 else f"{nombre[:17]}…"
            lx = x + margen_x
            pintor.fillRect(lx, ly + 2, 8, 8, colores[idx % len(colores)])
            pintor.setPen(color_texto)
            pintor.drawText(lx + 12, ly + 10, etiqueta)
            ly += 13


__all__ = ["GraficosFinancieros"]
