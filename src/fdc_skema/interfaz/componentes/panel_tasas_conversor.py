"""Visor superior de 3 monedas en vivo y panel conversor mundial de tasas."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.temas import GestorTemas, pintar_fondo_ventana
from fdc_skema.interfaz.traductor_ui import obtener_gestor_idioma
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import (
    SEIS_DECIMALES,
    convertir_tasa_decimal,
    formatear_monto_contable,
    formatear_tasa_moneda,
)
from fdc_skema.nucleo.catalogo_monedas import buscar_moneda_catalogo, listar_catalogo_monedas
from fdc_skema.nucleo.compuerta_red import (
    ErrorRedBloqueada,
    obtener_compuerta_red,
    obtener_portal_cripto,
    obtener_portal_tasas,
)
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas


def _obtener_simbolo_moneda(
    codigo: str,
    mapa_bd: dict[str, dict[str, object]],
) -> str:
    cod = str(codigo or "").strip().upper()
    if cod in mapa_bd:
        return str(mapa_bd[cod].get("simbolo") or cod)
    meta = buscar_moneda_catalogo(cod)
    if meta is not None:
        return meta.simbolo
    return cod


class DialogoTasasConversorMundial(QDialog):
    """Panel mundial de tasas de cambio, fijación de 3 monedas y conversor instantáneo."""

    tasas_o_visor_modificados = Signal()

    def __init__(
        self,
        servicio_finanzas: ServicioFinanzas,
        gestor_ajustes: GestorAjustes,
        gestor_temas: GestorTemas | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.servicio_finanzas = servicio_finanzas
        self.gestor_ajustes = gestor_ajustes
        self.gestor_temas = gestor_temas
        self._actualizando_combos = False

        self.setObjectName("dialogoTasasConversor")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        if self.gestor_temas is not None:
            self.gestor_temas.tema_cambiado.connect(self.update)
        self.setWindowTitle("Tasas de Cambio y Conversor Mundial · FDC-SKEMA")
        self.resize(940, 640)

        self._construir_interfaz()
        self._cargar_selectores_monedas()
        self.refrescar_panel()

    def paintEvent(self, evento) -> None:  # noqa: N802
        if self.gestor_temas is None:
            super().paintEvent(evento)
            return
        pintar_fondo_ventana(
            self,
            self.gestor_temas.paleta_activa(),
            self.gestor_temas.usa_transparencia(),
            self.gestor_temas.opacidad_ventana(),
        )

    def _construir_interfaz(self) -> None:
        from fdc_skema.interfaz.vistas._ayudantes import (
            crear_divisor_vista,
            crear_tabla_sola_seleccion,
        )

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(14, 12, 14, 12)
        raiz.setSpacing(10)

        # Cabecera informativa
        cabecera = QHBoxLayout()
        bloque_titulo = QVBoxLayout()
        bloque_titulo.setSpacing(2)
        titulo = QLabel("Tasas de Cambio y Conversor Mundial")
        titulo.setStyleSheet("font-size: 16px; font-weight: 700;")
        self.etiqueta_portal_estado = QLabel("")
        self.etiqueta_portal_estado.setStyleSheet("font-size: 11px;")
        bloque_titulo.addWidget(titulo)
        bloque_titulo.addWidget(self.etiqueta_portal_estado)

        self.boton_sincronizar = QPushButton("Actualizar tasas ahora")
        self.boton_sincronizar.clicked.connect(self.sincronizar_tasas_en_linea)
        cabecera.addLayout(bloque_titulo, 1)
        cabecera.addWidget(self.boton_sincronizar)
        raiz.addLayout(cabecera)

        # Fila superior en 2 tarjetas lado a lado (QSplitter no colapsable)
        self.divisor_superior = crear_divisor_vista(
            Qt.Orientation.Horizontal,
            self.gestor_ajustes,
            "tasas_divisor_superior",
            [420, 480],
        )

        grupo_visor = QGroupBox("3 monedas fijadas en la barra superior")
        form_visor = QFormLayout(grupo_visor)
        form_visor.setSpacing(6)
        self.combo_visor_1 = QComboBox()
        self.combo_visor_2 = QComboBox()
        self.combo_visor_3 = QComboBox()
        self.combo_visor_1.currentIndexChanged.connect(self._al_cambiar_visor_superior)
        self.combo_visor_2.currentIndexChanged.connect(self._al_cambiar_visor_superior)
        self.combo_visor_3.currentIndexChanged.connect(self._al_cambiar_visor_superior)
        form_visor.addRow("Moneda 1:", self.combo_visor_1)
        form_visor.addRow("Moneda 2:", self.combo_visor_2)
        form_visor.addRow("Moneda 3:", self.combo_visor_3)

        grupo_conversor = QGroupBox("Conversor instantáneo a todas las monedas")
        lay_conv = QVBoxLayout(grupo_conversor)
        form_conv = QFormLayout()
        form_conv.setSpacing(6)
        self.campo_monto_conversion = CampoMontoContable(
            decimales=self.gestor_ajustes.decimales_monto
        )
        self.campo_monto_conversion.establecer_valor("1.00")
        self.combo_moneda_origen = QComboBox()
        self.campo_monto_conversion.valor_cambiado.connect(lambda _v: self.refrescar_panel())
        self.combo_moneda_origen.currentIndexChanged.connect(lambda _i: self.refrescar_panel())
        form_conv.addRow("Monto a convertir:", self.campo_monto_conversion)
        form_conv.addRow("Moneda de origen:", self.combo_moneda_origen)
        lay_conv.addLayout(form_conv)
        self.etiqueta_resumen_conversion = QLabel("")
        self.etiqueta_resumen_conversion.setWordWrap(True)
        self.etiqueta_resumen_conversion.setStyleSheet("font-size: 12px; font-weight: 600;")
        lay_conv.addWidget(self.etiqueta_resumen_conversion)

        self.divisor_superior.addWidget(grupo_visor)
        self.divisor_superior.addWidget(grupo_conversor)
        raiz.addWidget(self.divisor_superior)

        # Barra de búsqueda y filtro
        fila_filtros = QHBoxLayout()
        self.campo_buscar_moneda = QLineEdit()
        self.campo_buscar_moneda.setPlaceholderText(
            "Buscar moneda por código, nombre, símbolo o región (ej. VES, Bolívar, Euro, USDT…)"
        )
        self.campo_buscar_moneda.textChanged.connect(lambda _t: self.refrescar_panel())
        self.combo_filtro_region = QComboBox()
        for etiqueta_reg in (
            "Todas las monedas",
            "Mis monedas activas",
            "América",
            "Europa",
            "Asia y Medio Oriente",
            "África",
            "Oceanía",
            "Digital",
        ):
            self.combo_filtro_region.addItem(etiqueta_reg, etiqueta_reg)
        self.combo_filtro_region.currentIndexChanged.connect(lambda _i: self.refrescar_panel())
        fila_filtros.addWidget(self.campo_buscar_moneda, 1)
        fila_filtros.addWidget(self.combo_filtro_region)
        raiz.addLayout(fila_filtros)

        # Tabla mundial
        self.tabla_tasas = crear_tabla_sola_seleccion(
            ["Código", "Moneda", "Símbolo", "Región", "Tasa (1 origen)", "Equivalencia", "Estado"]
        )
        raiz.addWidget(self.tabla_tasas, 1)

        # Pie del diálogo
        pie = QHBoxLayout()
        self.boton_activar_moneda = QPushButton("Activar moneda seleccionada en mis cuentas")
        self.boton_activar_moneda.clicked.connect(self.activar_moneda_seleccionada)
        self.boton_cerrar = QPushButton("Cerrar")
        self.boton_cerrar.clicked.connect(self.accept)
        pie.addWidget(self.boton_activar_moneda)
        pie.addStretch(1)
        pie.addWidget(self.boton_cerrar)
        raiz.addLayout(pie)

    def _recopilar_entradas_monedas(self) -> list[dict[str, object]]:
        mapa_bd = self.servicio_finanzas.obtener_mapa_monedas()
        vistos: set[str] = set()
        entradas: list[dict[str, object]] = []

        for moneda in listar_catalogo_monedas():
            cod = moneda.codigo.upper()
            vistos.add(cod)
            en_bd = cod in mapa_bd
            entradas.append(
                {
                    "codigo": cod,
                    "nombre": str(mapa_bd[cod]["nombre"]) if en_bd else moneda.nombre,
                    "simbolo": str(mapa_bd[cod]["simbolo"]) if en_bd else moneda.simbolo,
                    "region": moneda.region,
                    "activa": en_bd,
                }
            )

        for cod, datos in sorted(mapa_bd.items()):
            if cod in vistos:
                continue
            entradas.append(
                {
                    "codigo": cod,
                    "nombre": str(datos.get("nombre") or cod),
                    "simbolo": str(datos.get("simbolo") or cod),
                    "region": "Personalizada",
                    "activa": True,
                }
            )
        return entradas

    def _cargar_selectores_monedas(self) -> None:
        self._actualizando_combos = True
        try:
            entradas = self._recopilar_entradas_monedas()
            principal = self.gestor_ajustes.moneda_base_visor or str(
                self.servicio_finanzas.obtener_moneda_principal()["codigo"]
            ).upper()
            visor_actual = self.gestor_ajustes.monedas_visor_superior

            for combo in (
                self.combo_visor_1,
                self.combo_visor_2,
                self.combo_visor_3,
                self.combo_moneda_origen,
            ):
                combo.clear()
                for item in entradas:
                    codigo = str(item["codigo"])
                    etiqueta = f"{codigo} · {item['nombre']} ({item['simbolo']})"
                    combo.addItem(etiqueta, codigo)

            for combo, codigo in zip(
                (self.combo_visor_1, self.combo_visor_2, self.combo_visor_3),
                visor_actual,
            ):
                indice = combo.findData(codigo)
                if indice >= 0:
                    combo.setCurrentIndex(indice)

            idx_principal = self.combo_moneda_origen.findData(principal)
            if idx_principal >= 0:
                self.combo_moneda_origen.setCurrentIndex(idx_principal)
        finally:
            self._actualizando_combos = False

    def _al_cambiar_visor_superior(self) -> None:
        if self._actualizando_combos:
            return
        seleccion = [
            str(self.combo_visor_1.currentData() or "VES"),
            str(self.combo_visor_2.currentData() or "USD"),
            str(self.combo_visor_3.currentData() or "USDT"),
        ]
        self.gestor_ajustes.monedas_visor_superior = seleccion
        self.refrescar_panel()
        self.tasas_o_visor_modificados.emit()

    def _actualizar_estado_portal(self) -> None:
        portal = obtener_portal_tasas(self.gestor_ajustes.portal_tasas)
        portal_c = obtener_portal_cripto(self.gestor_ajustes.portal_tasas_cripto)
        fecha = self.gestor_ajustes.fecha_actualizacion_tasas
        if fecha:
            self.etiqueta_portal_estado.setText(
                f"Fiat: {portal.nombre} · Cripto: {portal_c.nombre} · Última: {fecha}"
            )
        else:
            self.etiqueta_portal_estado.setText(
                f"Fiat: {portal.nombre} · Cripto: {portal_c.nombre} · Sin sincronizar en línea"
            )

    def refrescar_panel(self) -> None:
        self._actualizar_estado_portal()
        dec = self.gestor_ajustes.decimales_monto
        cache = self.gestor_ajustes.cache_tasas_mundiales
        mapa_bd = self.servicio_finanzas.obtener_mapa_monedas()
        codigo_origen = str(
            self.combo_moneda_origen.currentData()
            or self.gestor_ajustes.moneda_base_visor
            or self.servicio_finanzas.obtener_moneda_principal()["codigo"]
        ).upper()
        moneda_base = self.gestor_ajustes.moneda_base_visor or codigo_origen
        simbolo_base = _obtener_simbolo_moneda(moneda_base, mapa_bd)
        monto = self.campo_monto_conversion.valor_decimal()
        simbolo_origen = _obtener_simbolo_moneda(codigo_origen, mapa_bd)

        # Resumen rápido para las 3 monedas fijadas (si origen == base, muestra cotización unitaria en base)
        partes_resumen: list[str] = []
        for codigo in self.gestor_ajustes.monedas_visor_superior:
            simbolo_dest = _obtener_simbolo_moneda(codigo, mapa_bd)
            try:
                if codigo_origen == moneda_base and codigo != moneda_base:
                    val_unit = self.servicio_finanzas.convertir_entre_monedas(
                        Decimal("1"),
                        codigo,
                        moneda_base,
                        cache_tasas_usd=cache,
                        decimales=max(2, dec),
                    )
                    equiv = self.servicio_finanzas.convertir_entre_monedas(
                        monto,
                        codigo_origen,
                        codigo,
                        cache_tasas_usd=cache,
                        decimales=dec,
                    )
                    partes_resumen.append(
                        f"1 {codigo} = {simbolo_base} {formatear_monto_contable(val_unit, max(2, dec))} "
                        f"({simbolo_dest} {formatear_monto_contable(equiv, dec)})"
                    )
                else:
                    equiv = self.servicio_finanzas.convertir_entre_monedas(
                        monto,
                        codigo_origen,
                        codigo,
                        cache_tasas_usd=cache,
                        decimales=dec,
                    )
                    partes_resumen.append(
                        f"{codigo}: {simbolo_dest} {formatear_monto_contable(equiv, dec)}"
                    )
            except ValueError:
                partes_resumen.append(f"{codigo}: —")
        self.etiqueta_resumen_conversion.setText(
            f"{simbolo_origen} {formatear_monto_contable(monto, dec)} ({codigo_origen})  →  "
            + "   |   ".join(partes_resumen)
        )

        # Encabezado dinámico de columna de valor unitario en moneda base
        self.tabla_tasas.setHorizontalHeaderLabels(
            ["Código", "Moneda", "Símbolo", "Región", f"Valor (1 en {moneda_base})", "Equivalencia", "Estado"]
        )

        # Filtro y tabla mundial
        filtro_texto = self.campo_buscar_moneda.text().strip().lower()
        filtro_region = str(
            self.combo_filtro_region.currentData() or self.combo_filtro_region.currentText()
        )
        entradas = self._recopilar_entradas_monedas()

        self.tabla_tasas.setRowCount(0)
        for item in entradas:
            codigo = str(item["codigo"])
            nombre = str(item["nombre"])
            simbolo = str(item["simbolo"])
            region = str(item["region"])
            activa = bool(item["activa"])

            if filtro_region == "Mis monedas activas" and not activa:
                continue
            if filtro_region not in ("Todas las monedas", "Mis monedas activas") and region != filtro_region:
                continue
            if filtro_texto and not (
                filtro_texto in codigo.lower()
                or filtro_texto in nombre.lower()
                or filtro_texto in simbolo.lower()
                or filtro_texto in region.lower()
            ):
                continue

            try:
                tasa_uno_en_base = self.servicio_finanzas.convertir_entre_monedas(
                    Decimal("1"),
                    codigo,
                    moneda_base,
                    cache_tasas_usd=cache,
                    decimales=max(2, dec),
                )
                equivalencia = self.servicio_finanzas.convertir_entre_monedas(
                    monto,
                    codigo_origen,
                    codigo,
                    cache_tasas_usd=cache,
                    decimales=dec,
                )
                texto_tasa = f"{simbolo_base} {formatear_monto_contable(tasa_uno_en_base, max(2, dec))}"
                texto_equiv = f"{simbolo} {formatear_monto_contable(equivalencia, dec)}"
            except ValueError:
                texto_tasa = "—"
                texto_equiv = "—"

            fila = self.tabla_tasas.rowCount()
            self.tabla_tasas.insertRow(fila)
            self.tabla_tasas.setItem(fila, 0, QTableWidgetItem(codigo))
            self.tabla_tasas.setItem(fila, 1, QTableWidgetItem(nombre))
            self.tabla_tasas.setItem(fila, 2, QTableWidgetItem(simbolo))
            self.tabla_tasas.setItem(fila, 3, QTableWidgetItem(region))

            item_tasa = QTableWidgetItem(texto_tasa)
            item_tasa.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.tabla_tasas.setItem(fila, 4, item_tasa)

            item_equiv = QTableWidgetItem(texto_equiv)
            item_equiv.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.tabla_tasas.setItem(fila, 5, item_equiv)

            estado_txt = "★ Activa" if activa else "Disponible"
            self.tabla_tasas.setItem(fila, 6, QTableWidgetItem(estado_txt))

    def activar_moneda_seleccionada(self) -> bool:
        fila = self.tabla_tasas.currentRow()
        if fila < 0 or self.tabla_tasas.item(fila, 0) is None:
            QMessageBox.information(
                self,
                "FDC-SKEMA",
                "Selecciona una moneda de la lista para activarla.",
            )
            return False

        codigo = self.tabla_tasas.item(fila, 0).text().strip().upper()
        nombre = self.tabla_tasas.item(fila, 1).text().strip()
        simbolo = self.tabla_tasas.item(fila, 2).text().strip() or codigo
        principal = str(self.servicio_finanzas.obtener_moneda_principal()["codigo"]).upper()
        cache = self.gestor_ajustes.cache_tasas_mundiales

        tasa_ref = Decimal("1.00")
        if codigo != principal:
            try:
                tasa_ref = self.servicio_finanzas.convertir_entre_monedas(
                    Decimal("1"),
                    codigo,
                    principal,
                    cache_tasas_usd=cache,
                    decimales=6,
                )
            except ValueError:
                tasa_ref = Decimal("1.00")

        try:
            self.servicio_finanzas.agregar_moneda(
                codigo=codigo,
                nombre=nombre,
                simbolo=simbolo,
                tasa_referencia=formatear_tasa_moneda(tasa_ref),
                es_principal=(codigo == principal),
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return False

        self.refrescar_panel()
        self.tasas_o_visor_modificados.emit()
        return True

    def sincronizar_tasas_en_linea(self) -> int:
        compuerta = obtener_compuerta_red()
        gestor_bd = self.servicio_finanzas.gestor_bd
        compuerta.configurar(
            self.gestor_ajustes.permiso_internet,
            (not gestor_bd.tiene_boveda) or gestor_bd.boveda_desbloqueada,
        )
        try:
            tasas_usd = compuerta.obtener_tasas_portal(
                self.gestor_ajustes.portal_tasas,
                url_personalizada=self.gestor_ajustes.url_tasas,
                codigo_moneda_base="USD",
                id_portal_cripto=self.gestor_ajustes.portal_tasas_cripto,
                url_cripto_personalizada=self.gestor_ajustes.url_tasas_cripto,
            )
        except (ErrorRedBloqueada, ValueError, OSError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return 0

        if not tasas_usd:
            QMessageBox.information(
                self,
                "FDC-SKEMA",
                "El portal no devolvió tasas válidas en esta consulta.",
            )
            return 0

        cache_texto = {
            codigo: formatear_tasa_moneda(tasa)
            for codigo, tasa in tasas_usd.items()
        }
        self.gestor_ajustes.cache_tasas_mundiales = cache_texto
        self.gestor_ajustes.fecha_actualizacion_tasas = datetime.now().strftime("%Y-%m-%d %H:%M")

        # Rebasear en memoria hacia la moneda principal sin segunda petición HTTP
        principal = str(self.servicio_finanzas.obtener_moneda_principal()["codigo"]).upper()
        tasa_base = convertir_tasa_decimal(tasas_usd.get(principal, Decimal("1.000000")))
        if principal != "USD" and tasa_base > Decimal("0.000000"):
            tasas_relativas = {
                codigo: (tasa / tasa_base).quantize(SEIS_DECIMALES, rounding=ROUND_HALF_UP)
                for codigo, tasa in tasas_usd.items()
                if tasa > Decimal("0.000000")
            }
            tasas_relativas[principal] = Decimal("1.000000")
        else:
            tasas_relativas = tasas_usd

        self.servicio_finanzas.actualizar_tasas_monedas(
            tasas_relativas,
            tasas_relativas_a_principal=True,
        )
        self.refrescar_panel()
        self.tasas_o_visor_modificados.emit()
        return len(tasas_usd)


class BarraVisorTasas(QFrame):
    """Tira compacta clicable que muestra 3 tasas en vivo en la barra superior."""

    visor_pulsado = Signal()
    tasas_actualizadas = Signal()

    def __init__(
        self,
        servicio_finanzas: ServicioFinanzas,
        gestor_ajustes: GestorAjustes,
        gestor_temas: GestorTemas | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.servicio_finanzas = servicio_finanzas
        self.gestor_ajustes = gestor_ajustes
        self.gestor_temas = gestor_temas

        self.setObjectName("barraVisorTasas")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        diseno = QHBoxLayout(self)
        diseno.setContentsMargins(8, 3, 8, 3)
        diseno.setSpacing(6)

        etiqueta_icono = QLabel("⇄")
        etiqueta_icono.setObjectName("separadorVisorTasas")
        diseno.addWidget(etiqueta_icono)

        self.etiquetas_monedas: list[QLabel] = []
        for indice in range(3):
            if indice > 0:
                sep = QLabel("|")
                sep.setObjectName("separadorVisorTasas")
                diseno.addWidget(sep)
            chip = QLabel("—")
            chip.setObjectName("chipMonedaVisor")
            diseno.addWidget(chip)
            self.etiquetas_monedas.append(chip)

        self.refrescar()

    def refrescar(self) -> None:
        visor = self.gestor_ajustes.monedas_visor_superior
        cache = self.gestor_ajustes.cache_tasas_mundiales
        dec = max(2, self.gestor_ajustes.decimales_monto)
        mapa_bd = self.servicio_finanzas.obtener_mapa_monedas()
        moneda_base = self.gestor_ajustes.moneda_base_visor or str(
            self.servicio_finanzas.obtener_moneda_principal()["codigo"]
        ).upper()
        simbolo_base = _obtener_simbolo_moneda(moneda_base, mapa_bd)
        portal = obtener_portal_tasas(self.gestor_ajustes.portal_tasas)
        fecha = self.gestor_ajustes.fecha_actualizacion_tasas or "sin sincronizar"

        for chip, codigo in zip(self.etiquetas_monedas, visor):
            dec_chip = dec
            try:
                tasa = self.servicio_finanzas.convertir_entre_monedas(
                    Decimal("1"),
                    codigo,
                    moneda_base,
                    cache_tasas_usd=cache,
                    decimales=dec,
                )
                if codigo != moneda_base and tasa == Decimal("0"):
                    dec_chip = max(4, dec)
                    tasa = self.servicio_finanzas.convertir_entre_monedas(
                        Decimal("1"),
                        codigo,
                        moneda_base,
                        cache_tasas_usd=cache,
                        decimales=dec_chip,
                    )
            except ValueError:
                tasa = Decimal("1.00")
            chip.setText(f"{codigo} {simbolo_base} {formatear_monto_contable(tasa, dec_chip)}")

        self.setToolTip(
            f"Moneda base: {moneda_base} ({simbolo_base}) · Portal: {portal.nombre} · Actualización: {fecha}\n"
            "Cada ficha muestra cuánto vale 1 unidad de esa divisa en tu moneda base.\n"
            "Haz clic para abrir la lista mundial de tasas y el conversor multimoneda."
        )

    def mousePressEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        if evento.button() == Qt.MouseButton.LeftButton:
            self.visor_pulsado.emit()
            evento.accept()
            return
        super().mousePressEvent(evento)

    def abrir_dialogo_mundial(
        self,
        parent: QWidget | None = None,
    ) -> DialogoTasasConversorMundial:
        dialogo = DialogoTasasConversorMundial(
            self.servicio_finanzas,
            self.gestor_ajustes,
            gestor_temas=self.gestor_temas,
            parent=parent or self.window(),
        )
        dialogo.tasas_o_visor_modificados.connect(self.refrescar)
        dialogo.tasas_o_visor_modificados.connect(self.tasas_actualizadas.emit)
        dialogo.exec()
        return dialogo


__all__ = ["BarraVisorTasas", "DialogoTasasConversorMundial"]
