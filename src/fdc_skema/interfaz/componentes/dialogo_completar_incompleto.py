"""Diálogo compacto para asignar cuenta y completar un registro financiero pendiente."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.traductor_ui import obtener_gestor_idioma
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import (
    ErrorBovedaBloqueada,
    convertir_a_decimal,
    convertir_tasa_decimal,
    formatear_monto_contable,
    formatear_tasa_moneda,
)
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas


class DialogoCompletarRegistroIncompleto(QDialog):
    """Permite completar un ingreso/egreso rápido asignando la cuenta afectada."""

    def __init__(
        self,
        servicio_finanzas: ServicioFinanzas,
        id_registro: int,
        gestor_ajustes: GestorAjustes | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.servicio_finanzas = servicio_finanzas
        self.gestor_ajustes = gestor_ajustes
        self.id_registro = int(id_registro)
        self._registro = self.servicio_finanzas.obtener_registro_incompleto(self.id_registro)
        self._movimiento_creado_id: int | None = None
        self._moneda_por_cuenta: dict[int, str] = {}

        self.setWindowTitle("Completar registro financiero")
        self.setMinimumWidth(420)
        self._construir_interfaz()
        obtener_gestor_idioma().aplicar_a_widget(self)

    @property
    def movimiento_creado_id(self) -> int | None:
        return self._movimiento_creado_id

    def _construir_interfaz(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(14, 14, 14, 14)
        raiz.setSpacing(10)

        if self._registro is None:
            raiz.addWidget(QLabel("El registro pendiente ya no existe."))
            btn_cerrar = QPushButton("Cerrar")
            btn_cerrar.clicked.connect(self.reject)
            raiz.addWidget(btn_cerrar, 0, Qt.AlignmentFlag.AlignRight)
            return

        tipo = str(self._registro["tipo"])
        ambito = str(self._registro["ambito"])
        moneda = str(self._registro["codigo_moneda"])
        decimales = self.gestor_ajustes.decimales_monto if self.gestor_ajustes is not None else 2
        monto_txt = formatear_monto_contable(str(self._registro["monto"]), decimales)
        tipo_etiqueta = "Egreso" if tipo == "gasto" else "Ingreso"
        ambito_etiqueta = (
            self.gestor_ajustes.etiqueta_ambito_negocio
            if (ambito == "negocio" and self.gestor_ajustes is not None)
            else ("Negocio" if ambito == "negocio" else "Personal")
        )

        resumen = QLabel(
            f"{tipo_etiqueta} · {monto_txt} {moneda} · {ambito_etiqueta} · {self._registro['fecha']}"
        )
        resumen.setWordWrap(True)
        resumen.setStyleSheet(
            "font-weight: 700; padding: 8px; border-left: 4px solid #F59E0B;"
            " background-color: rgba(245, 158, 11, 26);"
        )
        raiz.addWidget(resumen)

        ayuda = QLabel(
            "Selecciona la cuenta afectada para asentar el movimiento en el libro "
            "y cerrar la actividad pendiente en el tablero Kanban."
        )
        ayuda.setWordWrap(True)
        raiz.addWidget(ayuda)

        form = QFormLayout()
        form.setSpacing(8)

        self.cmb_cuenta = QComboBox()
        self.cmb_cuenta.currentIndexChanged.connect(self._actualizar_tasa_por_cuenta)
        self.btn_nueva_cuenta = QPushButton("+ Nueva cuenta")
        self.btn_nueva_cuenta.setToolTip("Crear rápidamente una cuenta (ej. Efectivo)")
        self.btn_nueva_cuenta.clicked.connect(self._crear_cuenta_rapida)
        fila_cuenta = QHBoxLayout()
        fila_cuenta.setContentsMargins(0, 0, 0, 0)
        fila_cuenta.setSpacing(6)
        fila_cuenta.addWidget(self.cmb_cuenta, 1)
        fila_cuenta.addWidget(self.btn_nueva_cuenta)
        cont_cuenta = QWidget()
        cont_cuenta.setLayout(fila_cuenta)

        self.lbl_tasa = QLabel("Tasa de cambio:")
        self.ed_tasa = QLineEdit("1.00")
        self.ed_tasa.setMaximumWidth(120)
        self.ed_tasa.textChanged.connect(self._actualizar_equivalencia_tasa)
        self.lbl_equivalencia = QLabel("")
        self.lbl_equivalencia.setStyleSheet("font-size: 11px; font-weight: 600;")
        fila_tasa = QHBoxLayout()
        fila_tasa.setContentsMargins(0, 0, 0, 0)
        fila_tasa.setSpacing(6)
        fila_tasa.addWidget(self.ed_tasa)
        fila_tasa.addWidget(self.lbl_equivalencia, 1)
        self.cont_tasa = QWidget()
        self.cont_tasa.setLayout(fila_tasa)

        self.cmb_categoria = QComboBox()
        self.ed_nota = QLineEdit(str(self._registro["destinatario_nota"] or ""))
        self.ed_nota.setPlaceholderText("A quién / concepto del movimiento")
        self.ed_referencia = QLineEdit(str(self._registro["medio_referencia"] or ""))
        self.ed_referencia.setPlaceholderText("Medio de pago / referencia (opcional)")

        form.addRow("Cuenta afectada:", cont_cuenta)
        form.addRow(self.lbl_tasa, self.cont_tasa)
        form.addRow("Categoría (opcional):", self.cmb_categoria)
        form.addRow("A quién / Concepto:", self.ed_nota)
        form.addRow("Medio / Referencia:", self.ed_referencia)
        raiz.addLayout(form)

        fila_botones = QHBoxLayout()
        fila_botones.addStretch(1)
        btn_cancelar = QPushButton("Cancelar")
        btn_cancelar.clicked.connect(self.reject)
        self.btn_guardar = QPushButton("Completar y registrar")
        self.btn_guardar.setDefault(True)
        self.btn_guardar.setStyleSheet(
            "background-color: #10B981; color: #FFFFFF; font-weight: 700; padding: 6px 12px;"
        )
        self.btn_guardar.clicked.connect(self._confirmar)
        fila_botones.addWidget(btn_cancelar)
        fila_botones.addWidget(self.btn_guardar)
        raiz.addLayout(fila_botones)

        self._cargar_cuentas(seleccionar_id=None)
        self._cargar_categorias()

    def _cache_tasas(self) -> dict[str, str] | None:
        if self.gestor_ajustes is None:
            return None
        return self.gestor_ajustes.cache_tasas_mundiales

    def _cargar_cuentas(self, seleccionar_id: int | None) -> None:
        if self._registro is None:
            return
        ambito = str(self._registro["ambito"])
        self._moneda_por_cuenta.clear()
        self.cmb_cuenta.blockSignals(True)
        self.cmb_cuenta.clear()
        cuentas = self.servicio_finanzas.listar_cuentas(ambito=ambito, solo_activas=True)
        if not cuentas:
            cuentas = self.servicio_finanzas.listar_cuentas(solo_activas=True)
        for cuenta in cuentas:
            cid = int(cuenta["id"])
            cod_mon = str(cuenta["codigo_moneda"]).strip().upper()
            self._moneda_por_cuenta[cid] = cod_mon
            self.cmb_cuenta.addItem(f"{cuenta['nombre']} ({cod_mon})", cid)
        if seleccionar_id is not None:
            idx = self.cmb_cuenta.findData(int(seleccionar_id))
            if idx >= 0:
                self.cmb_cuenta.setCurrentIndex(idx)
        self.cmb_cuenta.blockSignals(False)
        self.btn_guardar.setEnabled(self.cmb_cuenta.count() > 0)
        self._actualizar_tasa_por_cuenta()

    def _actualizar_tasa_por_cuenta(self) -> None:
        if self._registro is None:
            return
        cid = self.cmb_cuenta.currentData()
        moneda_mov = str(self._registro["codigo_moneda"]).strip().upper()
        moneda_cta = self._moneda_por_cuenta.get(int(cid), moneda_mov) if cid is not None else moneda_mov
        difiere = moneda_cta != moneda_mov
        self.lbl_tasa.setVisible(difiere)
        self.cont_tasa.setVisible(difiere)
        if not difiere:
            self.ed_tasa.setText("1.00")
            self.lbl_equivalencia.setText("")
            return
        tasa = self.servicio_finanzas.calcular_tasa_hacia_moneda_cuenta(
            moneda_mov,
            moneda_cta,
            cache_tasas_usd=self._cache_tasas(),
        )
        self.ed_tasa.blockSignals(True)
        self.ed_tasa.setText(formatear_tasa_moneda(tasa))
        self.ed_tasa.blockSignals(False)
        self._actualizar_equivalencia_tasa()

    def _actualizar_equivalencia_tasa(self) -> None:
        if self._registro is None:
            return
        cid = self.cmb_cuenta.currentData()
        if cid is None:
            self.lbl_equivalencia.setText("")
            return
        moneda_mov = str(self._registro["codigo_moneda"]).strip().upper()
        moneda_cta = self._moneda_por_cuenta.get(int(cid), moneda_mov)
        if moneda_cta == moneda_mov:
            self.lbl_equivalencia.setText("")
            return
        tasa = convertir_tasa_decimal(self.ed_tasa.text().strip() or "0")
        if tasa <= Decimal("0"):
            self.lbl_equivalencia.setText("Tasa inválida")
            return
        monto = convertir_a_decimal(str(self._registro["monto"]))
        equiv = (monto * tasa).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        decimales = self.gestor_ajustes.decimales_monto if self.gestor_ajustes is not None else 2
        self.lbl_equivalencia.setText(
            f"≈ {formatear_monto_contable(equiv, decimales)} {moneda_cta}"
        )

    def _cargar_categorias(self) -> None:
        if self._registro is None:
            return
        ambito = str(self._registro["ambito"])
        flujo = str(self._registro["tipo"])
        self.cmb_categoria.clear()
        self.cmb_categoria.addItem("Sin categoría", None)
        for cat in self.servicio_finanzas.listar_categorias(ambito=ambito, flujo=flujo):
            self.cmb_categoria.addItem(str(cat["nombre"]), int(cat["id"]))

    def _crear_cuenta_rapida(self) -> None:
        if self._registro is None:
            return
        nombre, ok = QInputDialog.getText(
            self,
            "Nueva cuenta rápida",
            "Nombre de la cuenta (ej. Efectivo, Banco):",
        )
        if not ok or not nombre.strip():
            return
        try:
            id_nueva = self.servicio_finanzas.agregar_cuenta(
                nombre=nombre.strip(),
                tipo="efectivo",
                ambito=str(self._registro["ambito"]),
                codigo_moneda=str(self._registro["codigo_moneda"]),
                saldo_inicial="0.00",
            )
        except (ValueError, ErrorBovedaBloqueada) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self._cargar_cuentas(seleccionar_id=id_nueva)

    def _confirmar(self) -> None:
        if self._registro is None:
            self.reject()
            return
        id_cuenta = self.cmb_cuenta.currentData()
        if id_cuenta is None:
            QMessageBox.warning(
                self,
                "FDC-SKEMA",
                "Debes seleccionar o crear una cuenta afectada para completar este registro.",
            )
            return
        id_cat = self.cmb_categoria.currentData()
        moneda_mov = str(self._registro["codigo_moneda"]).strip().upper()
        moneda_cta = self._moneda_por_cuenta.get(int(id_cuenta), moneda_mov)
        tasa_envio = self.ed_tasa.text().strip() if moneda_cta != moneda_mov else None
        try:
            self._movimiento_creado_id = self.servicio_finanzas.completar_registro_incompleto(
                id_registro=self.id_registro,
                id_cuenta_origen=int(id_cuenta),
                id_categoria=int(id_cat) if id_cat is not None else None,
                destinatario_nota=self.ed_nota.text().strip(),
                medio_referencia=self.ed_referencia.text().strip(),
                tasa_cambio=tasa_envio,
                cache_tasas_usd=self._cache_tasas(),
            )
        except (ValueError, ErrorBovedaBloqueada) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.accept()


__all__ = ["DialogoCompletarRegistroIncompleto"]
