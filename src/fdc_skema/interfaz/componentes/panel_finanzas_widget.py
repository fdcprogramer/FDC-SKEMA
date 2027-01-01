"""Panel financiero compacto integrable dentro del lateral del widget flotante."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.traductor_ui import obtener_gestor_idioma
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import ErrorBovedaBloqueada, formatear_monto_contable
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas


class PanelFinanzasRapidoWidget(QWidget):
    """Formulario compacto de ingreso/egreso diario que respeta la altura del widget."""

    registro_guardado = Signal()
    volver_itinerario_solicitado = Signal()
    completar_incompleto_solicitado = Signal(int)

    def __init__(
        self,
        servicio_finanzas: ServicioFinanzas,
        gestor_ajustes: GestorAjustes,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.servicio_finanzas = servicio_finanzas
        self.gestor_ajustes = gestor_ajustes
        self._tipo_actual: str = "gasto"
        self._fecha_activa: date = date.today()
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        self.area_scroll = QScrollArea()
        self.area_scroll.setWidgetResizable(True)
        self.area_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.area_scroll.viewport().setAutoFillBackground(False)

        contenido = QWidget()
        contenido.setObjectName("contenidoHorario")
        lay = QVBoxLayout(contenido)
        lay.setContentsMargins(0, 2, 4, 2)
        lay.setSpacing(6)

        self.marco_form = QFrame()
        self.marco_form.setObjectName("panelCapturaRapida")
        lay_form = QVBoxLayout(self.marco_form)
        lay_form.setContentsMargins(7, 6, 7, 6)
        lay_form.setSpacing(5)

        self.lbl_cabecera_tipo = QLabel("")
        self.lbl_cabecera_tipo.setStyleSheet("font-weight: 700; font-size: 11px;")
        lay_form.addWidget(self.lbl_cabecera_tipo)

        # Sección / Ámbito adaptable según ámbitos activos configurados
        self.lbl_seccion_fija = QLabel("")
        self.lbl_seccion_fija.setStyleSheet("font-size: 11px; font-weight: 600;")
        self.cmb_seccion = QComboBox()
        self.cmb_seccion.currentIndexChanged.connect(self._al_cambiar_seccion)
        lay_form.addWidget(self.lbl_seccion_fija)
        lay_form.addWidget(self.cmb_seccion)

        # Monto + Divisa
        fila_monto = QHBoxLayout()
        fila_monto.setContentsMargins(0, 0, 0, 0)
        fila_monto.setSpacing(4)
        self.campo_monto = CampoMontoContable(decimales=self.gestor_ajustes.decimales_monto)
        self.campo_monto.setPlaceholderText("0,00")
        self.cmb_moneda = QComboBox()
        self.cmb_moneda.setMinimumWidth(72)
        fila_monto.addWidget(self.campo_monto, 1)
        fila_monto.addWidget(self.cmb_moneda)
        lay_form.addWidget(QLabel("Monto y divisa:"))
        lay_form.addLayout(fila_monto)

        # Cuenta afectada (primera opción siempre: pendiente definir cuenta)
        self.lbl_cuenta = QLabel("Cuenta afectada:")
        self.cmb_cuenta = QComboBox()
        self.cmb_cuenta.currentIndexChanged.connect(self._actualizar_estado_boton_guardar)
        lay_form.addWidget(self.lbl_cuenta)
        lay_form.addWidget(self.cmb_cuenta)

        # Destinatario / Nota
        self.ed_nota = QLineEdit()
        self.ed_nota.setPlaceholderText("A quién / concepto…")
        self.ed_nota.returnPressed.connect(self._guardar)
        lay_form.addWidget(self.ed_nota)

        # Medio / referencia opcional
        self.ed_referencia = QLineEdit()
        self.ed_referencia.setPlaceholderText("Medio / ref. (opcional)")
        self.ed_referencia.returnPressed.connect(self._guardar)
        lay_form.addWidget(self.ed_referencia)

        self.lbl_aviso_pendiente = QLabel(
            "Se anotará como actividad no completada en Kanban → Asuntos Pendientes."
        )
        self.lbl_aviso_pendiente.setWordWrap(True)
        self.lbl_aviso_pendiente.setStyleSheet("font-size: 10px; color: #F59E0B;")
        lay_form.addWidget(self.lbl_aviso_pendiente)

        self.lbl_feedback = QLabel("")
        self.lbl_feedback.setWordWrap(True)
        self.lbl_feedback.setVisible(False)
        lay_form.addWidget(self.lbl_feedback)

        self.btn_guardar = QPushButton("")
        self.btn_guardar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_guardar.clicked.connect(self._guardar)
        lay_form.addWidget(self.btn_guardar)

        lay.addWidget(self.marco_form)

        # Listas compactas del día
        self.lbl_titulo_lista = QLabel("Registros del día")
        self.lbl_titulo_lista.setStyleSheet("font-size: 11px; font-weight: 600;")
        lay.addWidget(self.lbl_titulo_lista)

        self.contenedor_lista = QWidget()
        self.lay_lista = QVBoxLayout(self.contenedor_lista)
        self.lay_lista.setContentsMargins(0, 0, 0, 0)
        self.lay_lista.setSpacing(4)
        lay.addWidget(self.contenedor_lista)
        lay.addStretch(1)

        self.area_scroll.setWidget(contenido)
        raiz.addWidget(self.area_scroll, 1)

    def configurar_modo(self, tipo: str, fecha_activa: date) -> None:
        self._tipo_actual = "ingreso" if tipo == "ingreso" else "gasto"
        self._fecha_activa = fecha_activa
        self.campo_monto.actualizar_decimales(self.gestor_ajustes.decimales_monto)
        self._mostrar_feedback("", error=False)
        self._cargar_secciones()
        self._cargar_monedas()
        self._cargar_cuentas()
        self._actualizar_cabecera_y_placeholders()
        self._actualizar_estado_boton_guardar()
        self._cargar_lista_dia()
        obtener_gestor_idioma().aplicar_a_widget(self)

    def enfocar_entrada(self) -> None:
        self.campo_monto.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _ambito_seleccionado(self) -> str:
        modo_ambitos = self.gestor_ajustes.ambitos_activos
        if modo_ambitos == "solo_personal":
            return "personal"
        if modo_ambitos == "solo_negocio":
            return "negocio"
        dato = self.cmb_seccion.currentData()
        return "negocio" if dato == "negocio" else "personal"

    def _cargar_secciones(self) -> None:
        modo_ambitos = self.gestor_ajustes.ambitos_activos
        etiqueta_neg = self.gestor_ajustes.etiqueta_ambito_negocio
        es_ingreso = self._tipo_actual == "ingreso"
        txt_per = "Ingreso Personal" if es_ingreso else "Gasto Personal"
        txt_neg = f"Ingreso de {etiqueta_neg}" if es_ingreso else f"Gasto de {etiqueta_neg}"

        self.cmb_seccion.blockSignals(True)
        prev = self.cmb_seccion.currentData()
        self.cmb_seccion.clear()
        if modo_ambitos == "solo_personal":
            self.cmb_seccion.addItem(txt_per, "personal")
            self.cmb_seccion.setVisible(False)
            self.lbl_seccion_fija.setText(txt_per)
            self.lbl_seccion_fija.setVisible(True)
        elif modo_ambitos == "solo_negocio":
            self.cmb_seccion.addItem(txt_neg, "negocio")
            self.cmb_seccion.setVisible(False)
            self.lbl_seccion_fija.setText(txt_neg)
            self.lbl_seccion_fija.setVisible(True)
        else:
            self.cmb_seccion.addItem(txt_per, "personal")
            self.cmb_seccion.addItem(txt_neg, "negocio")
            if prev in ("personal", "negocio"):
                idx = self.cmb_seccion.findData(prev)
                if idx >= 0:
                    self.cmb_seccion.setCurrentIndex(idx)
            self.cmb_seccion.setVisible(True)
            self.lbl_seccion_fija.setVisible(False)
        self.cmb_seccion.blockSignals(False)

    def _cargar_monedas(self) -> None:
        prev = self.cmb_moneda.currentData()
        self.cmb_moneda.clear()
        codigo_principal = ""
        try:
            monedas = self.servicio_finanzas.listar_monedas()
        except ErrorBovedaBloqueada:
            monedas = []
        for mon in monedas:
            cod = str(mon["codigo"])
            sim = str(mon["simbolo"] or cod)
            self.cmb_moneda.addItem(f"{cod} ({sim})", cod)
            if int(mon["es_principal"] or 0) == 1:
                codigo_principal = cod
        objetivo = prev or codigo_principal
        if objetivo:
            idx = self.cmb_moneda.findData(objetivo)
            if idx >= 0:
                self.cmb_moneda.setCurrentIndex(idx)

    def _cargar_cuentas(self) -> None:
        ambito = self._ambito_seleccionado()
        self.cmb_cuenta.blockSignals(True)
        self.cmb_cuenta.clear()
        self.cmb_cuenta.addItem("⏳ Pendiente definir cuenta (completar luego)", None)
        try:
            cuentas = self.servicio_finanzas.listar_cuentas(ambito=ambito, solo_activas=True)
        except ErrorBovedaBloqueada:
            cuentas = []
        for cuenta in cuentas:
            self.cmb_cuenta.addItem(
                f"{cuenta['nombre']} ({cuenta['codigo_moneda']})",
                int(cuenta["id"]),
            )
        self.cmb_cuenta.setCurrentIndex(0)
        self.cmb_cuenta.blockSignals(False)

    def _al_cambiar_seccion(self) -> None:
        self._cargar_cuentas()
        self._actualizar_estado_boton_guardar()
        self._cargar_lista_dia()

    def _actualizar_cabecera_y_placeholders(self) -> None:
        fecha_txt = self._fecha_activa.strftime("%d/%m/%Y")
        if self._tipo_actual == "ingreso":
            self.lbl_cabecera_tipo.setText(f"+ Ingreso rápido · {fecha_txt}")
            self.lbl_cabecera_tipo.setStyleSheet(
                "font-weight: 700; font-size: 11px; color: #10B981;"
            )
            self.lbl_cuenta.setText("Cuenta donde ingresó (+):")
            self.ed_nota.setPlaceholderText("De quién / motivo del ingreso…")
        else:
            self.lbl_cabecera_tipo.setText(f"− Egreso rápido · {fecha_txt}")
            self.lbl_cabecera_tipo.setStyleSheet(
                "font-weight: 700; font-size: 11px; color: #EF4444;"
            )
            self.lbl_cuenta.setText("Cuenta desde donde salió (−):")
            self.ed_nota.setPlaceholderText("A quién pagaste / concepto…")

    def _actualizar_estado_boton_guardar(self) -> None:
        sin_cuenta = self.cmb_cuenta.currentData() is None
        self.lbl_aviso_pendiente.setVisible(sin_cuenta)
        if sin_cuenta:
            self.btn_guardar.setText("Guardar como pendiente (sin cuenta)")
            self.btn_guardar.setStyleSheet(
                "background-color: #F59E0B; color: #111827; font-weight: 700; padding: 6px 8px;"
            )
        elif self._tipo_actual == "ingreso":
            self.btn_guardar.setText("+ Registrar ingreso")
            self.btn_guardar.setStyleSheet(
                "background-color: #10B981; color: #FFFFFF; font-weight: 700; padding: 6px 8px;"
            )
        else:
            self.btn_guardar.setText("− Registrar egreso")
            self.btn_guardar.setStyleSheet(
                "background-color: #EF4444; color: #FFFFFF; font-weight: 700; padding: 6px 8px;"
            )

    def _mostrar_feedback(self, mensaje: str, error: bool) -> None:
        if not mensaje:
            self.lbl_feedback.setVisible(False)
            self.lbl_feedback.setText("")
            return
        color = "#EF4444" if error else "#10B981"
        self.lbl_feedback.setStyleSheet(f"font-size: 10px; font-weight: 600; color: {color};")
        self.lbl_feedback.setText(mensaje)
        self.lbl_feedback.setVisible(True)

    def _guardar(self) -> None:
        monto = self.campo_monto.valor_decimal()
        if monto <= Decimal("0"):
            self._mostrar_feedback("Ingresa un monto mayor que cero.", error=True)
            return
        cuenta_id = self.cmb_cuenta.currentData()
        try:
            resultado = self.servicio_finanzas.registrar_captura_rapida_widget(
                fecha=self._fecha_activa.isoformat(),
                tipo=self._tipo_actual,
                ambito=self._ambito_seleccionado(),
                monto=monto,
                codigo_moneda=str(self.cmb_moneda.currentData() or ""),
                destinatario_nota=self.ed_nota.text().strip(),
                id_cuenta_origen=int(cuenta_id) if cuenta_id is not None else None,
                medio_referencia=self.ed_referencia.text().strip(),
                cache_tasas_usd=self.gestor_ajustes.cache_tasas_mundiales,
            )
        except (ValueError, ErrorBovedaBloqueada) as error:
            self._mostrar_feedback(str(error), error=True)
            return

        self.campo_monto.limpiar_monto()
        self.ed_nota.clear()
        self.ed_referencia.clear()
        self.cmb_cuenta.setCurrentIndex(0)
        if resultado.get("estado") == "incompleto":
            self._mostrar_feedback(
                "Guardado como pendiente. Añadido a Kanban → Asuntos Pendientes.",
                error=False,
            )
        else:
            self._mostrar_feedback("Movimiento registrado en la cuenta.", error=False)
        self._cargar_lista_dia()
        self.registro_guardado.emit()

    def _limpiar_lista(self) -> None:
        while self.lay_lista.count():
            item = self.lay_lista.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _agregar_bloque_incompleto(self, fila: object, dec: int) -> None:
        marco = QFrame()
        marco.setObjectName("bloqueCompromisos")
        lay_m = QVBoxLayout(marco)
        lay_m.setContentsMargins(6, 4, 6, 4)
        lay_m.setSpacing(3)
        monto_txt = formatear_monto_contable(str(fila["monto"]), dec)
        signo = "−" if str(fila["tipo"]) == "gasto" else "+"
        nota = str(fila["destinatario_nota"] or "").strip() or "Sin detalle"
        lbl = QLabel(f"⚠ {signo}{monto_txt} {fila['codigo_moneda']} · {nota}")
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-size: 10px; font-weight: 600;")
        lay_m.addWidget(lbl)
        btn = QPushButton("Completar cuenta…")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        id_inc = int(fila["id"])
        btn.clicked.connect(lambda _ok=False, i=id_inc: self.completar_incompleto_solicitado.emit(i))
        lay_m.addWidget(btn)
        self.lay_lista.addWidget(marco)

    def _cargar_lista_dia(self) -> None:
        self._limpiar_lista()
        dec = self.gestor_ajustes.decimales_monto
        fecha_iso = self._fecha_activa.isoformat()
        ambito = self._ambito_seleccionado()
        try:
            incompletos = self.servicio_finanzas.listar_registros_incompletos(
                ambito=ambito, fecha=fecha_iso, solo_pendientes=True
            )
            movimientos = self.servicio_finanzas.listar_movimientos(
                {"ambito": ambito, "desde": fecha_iso, "hasta": fecha_iso}
            )
        except ErrorBovedaBloqueada:
            return

        if not incompletos and not movimientos:
            vacio = QLabel("Sin registros financieros en este día.")
            vacio.setWordWrap(True)
            vacio.setStyleSheet("font-size: 10px;")
            self.lay_lista.addWidget(vacio)
            return

        for fila in incompletos:
            self._agregar_bloque_incompleto(fila, dec)

        for mov in movimientos[:5]:
            marco = QFrame()
            marco.setObjectName("bloqueHora")
            lay_m = QVBoxLayout(marco)
            lay_m.setContentsMargins(6, 3, 6, 3)
            monto_txt = formatear_monto_contable(str(mov["monto"]), dec)
            tipo_mov = str(mov["tipo"])
            signo = "+" if tipo_mov == "ingreso" else ("−" if tipo_mov == "gasto" else "⇄")
            desc = str(mov["descripcion"] or "").strip() or str(mov["categoria_nombre"] or tipo_mov)
            lbl = QLabel(
                f"{signo}{monto_txt} {mov['codigo_moneda']} · {desc}\n"
                f"Cuenta: {mov['cuenta_origen_nombre'] or '—'}"
            )
            lbl.setWordWrap(True)
            lbl.setStyleSheet("font-size: 10px;")
            lay_m.addWidget(lbl)
            self.lay_lista.addWidget(marco)


__all__ = ["PanelFinanzasRapidoWidget"]
