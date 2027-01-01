"""Pestaña de Tablero Kanban compacto de 3 columnas (Personal y Negocio)."""

from __future__ import annotations

from datetime import date
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.dialogo_completar_incompleto import (
    DialogoCompletarRegistroIncompleto,
)
from fdc_skema.interfaz.vistas._ayudantes import crear_divisor_vista
from fdc_skema.nucleo.servicio_documentos import ServicioDocumentos
from fdc_skema.nucleo.servicio_kanban import (
    COLUMNAS_KANBAN,
    ETIQUETAS_COLUMNA_KANBAN,
    ServicioKanban,
)

COLOR_PRIORIDAD = {
    "normal": "#38BDF8",
    "alta": "#F59E0B",
    "urgente": "#EF4444",
}


class _BarraTarjetaKanban(QFrame):
    """Barra horizontal compacta de alta densidad visual para una tarjeta Kanban."""

    seleccionada = Signal(int)

    def __init__(
        self,
        tarjeta: dict[str, Any],
        es_primera_col: bool,
        es_ultima_col: bool,
        al_mover,
        al_editar,
        al_archivar,
        al_completar_incompleto=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.id_tarjeta = int(tarjeta["id"])
        self.tarjeta = tarjeta
        self._al_editar = al_editar
        self.setObjectName("barraTarjetaKanban")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        diseno = QHBoxLayout(self)
        diseno.setContentsMargins(6, 4, 6, 4)
        diseno.setSpacing(6)

        punto = QLabel("●")
        color = COLOR_PRIORIDAD.get(str(tarjeta.get("prioridad") or "normal"), "#38BDF8")
        punto.setStyleSheet(f"color: {color}; font-size: 11px;")
        punto.setToolTip(f"Prioridad: {tarjeta.get('prioridad', 'normal')}")
        diseno.addWidget(punto)

        bloque_txt = QVBoxLayout()
        bloque_txt.setContentsMargins(0, 0, 0, 0)
        bloque_txt.setSpacing(1)
        self.lbl_titulo = QLabel(str(tarjeta["titulo"]))
        self.lbl_titulo.setWordWrap(True)
        self.lbl_titulo.setStyleSheet("font-weight: 600;")
        bloque_txt.addWidget(self.lbl_titulo)

        meta_partes: list[str] = []
        if tarjeta.get("fecha_limite"):
            meta_partes.append(f"⏱ {tarjeta['fecha_limite']}")
        if tarjeta.get("contacto_nombre"):
            meta_partes.append(f"👤 {tarjeta['contacto_nombre']}")
        if tarjeta.get("documento_correlativo"):
            meta_partes.append(f"📄 #{tarjeta['documento_correlativo']}")
        if meta_partes:
            lbl_meta = QLabel(" · ".join(meta_partes))
            lbl_meta.setStyleSheet("font-size: 11px;")
            lbl_meta.setWordWrap(True)
            bloque_txt.addWidget(lbl_meta)
        diseno.addLayout(bloque_txt, 1)

        btn_izq = QPushButton("◀")
        btn_izq.setFixedWidth(26)
        btn_izq.setEnabled(not es_primera_col)
        btn_izq.setToolTip("Mover a la izquierda (Alt+Izquierda)")
        btn_izq.clicked.connect(lambda: al_mover(self.id_tarjeta, -1))
        diseno.addWidget(btn_izq)

        btn_der = QPushButton("▶")
        btn_der.setFixedWidth(26)
        btn_der.setEnabled(not es_ultima_col)
        btn_der.setToolTip("Mover a la derecha (Alt+Derecha)")
        btn_der.clicked.connect(lambda: al_mover(self.id_tarjeta, +1))
        diseno.addWidget(btn_der)

        btn_edit = QPushButton("✎")
        btn_edit.setFixedWidth(26)
        btn_edit.setToolTip("Edición rápida")
        btn_edit.clicked.connect(lambda: al_editar(self.tarjeta))
        diseno.addWidget(btn_edit)

        if (
            al_completar_incompleto is not None
            and tarjeta.get("registro_incompleto_id")
            and not int(tarjeta.get("incompleto_resuelto") or 0)
            and not es_ultima_col
        ):
            btn_comp = QPushButton("Completar cuenta…")
            btn_comp.setStyleSheet(
                "background-color: #F59E0B; color: #111827; font-weight: 700; padding: 3px 6px;"
            )
            btn_comp.setToolTip("Asignar cuenta afectada para registrar el movimiento real")
            id_inc = int(tarjeta["registro_incompleto_id"])
            btn_comp.clicked.connect(lambda _ok=False, i=id_inc: al_completar_incompleto(i))
            diseno.addWidget(btn_comp)

        if es_ultima_col:
            btn_arch = QPushButton("Archivar")
            btn_arch.clicked.connect(lambda: al_archivar(self.id_tarjeta))
            diseno.addWidget(btn_arch)

    def mousePressEvent(self, evento) -> None:
        self.seleccionada.emit(self.id_tarjeta)
        self.setFocus()
        super().mousePressEvent(evento)

    def mouseDoubleClickEvent(self, evento) -> None:
        self._al_editar(self.tarjeta)
        super().mouseDoubleClickEvent(evento)


class VistaKanban(QWidget):
    """Tablero Kanban compacto de exactamente 3 columnas con QSplitter persistente."""

    cambio_registrado = Signal()

    def __init__(
        self,
        gestor_bd: Any,
        servicio_finanzas: Any,
        gestor_ajustes: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.gestor_bd = gestor_bd
        self.servicio_finanzas = servicio_finanzas
        self.gestor_ajustes = gestor_ajustes
        self.servicio_kanban = ServicioKanban(gestor_bd)
        self.servicio_documentos = ServicioDocumentos(gestor_bd, servicio_finanzas=servicio_finanzas)
        self._ambito = "personal"
        self._id_tarjeta_activa: int | None = None
        self._cabeceras_col: list[QLabel] = []
        self._layouts_col: list[QVBoxLayout] = []
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(10, 10, 10, 10)
        raiz.setSpacing(8)

        # Cabecera de contexto y captura rápida
        fila_sup = QHBoxLayout()
        self.lbl_titulo_tablero = QLabel("Asuntos Pendientes del Mes")
        self.lbl_titulo_tablero.setStyleSheet("font-weight: 700; font-size: 14px;")
        fila_sup.addWidget(self.lbl_titulo_tablero)
        fila_sup.addStretch(1)

        self.lbl_mes = QLabel("Mes:")
        self.ed_mes = QLineEdit(date.today().strftime("%Y-%m"))
        self.ed_mes.setFixedWidth(90)
        self.ed_mes.returnPressed.connect(lambda: self.refrescar_datos(self._ambito))
        self.btn_traer_previos = QPushButton("Traer pendientes anteriores")
        self.btn_traer_previos.clicked.connect(self._traer_pendientes_anteriores)
        self.btn_archivar_todos = QPushButton("Archivar terminados")
        self.btn_archivar_todos.clicked.connect(self._archivar_terminados)

        fila_sup.addWidget(self.lbl_mes)
        fila_sup.addWidget(self.ed_mes)
        fila_sup.addWidget(self.btn_traer_previos)
        fila_sup.addWidget(self.btn_archivar_todos)
        raiz.addLayout(fila_sup)

        fila_captura = QHBoxLayout()
        self.ed_titulo_rapido = QLineEdit()
        self.ed_titulo_rapido.setPlaceholderText("Nueva actividad… (pulsa Enter para crear)")
        self.ed_titulo_rapido.returnPressed.connect(self._crear_rapido)
        self.cmb_prioridad = QComboBox()
        self.cmb_prioridad.addItem("Normal", "normal")
        self.cmb_prioridad.addItem("Alta", "alta")
        self.cmb_prioridad.addItem("Urgente", "urgente")
        self.ed_fecha_limite = QLineEdit()
        self.ed_fecha_limite.setPlaceholderText("AAAA-MM-DD (opc.)")
        self.ed_fecha_limite.setFixedWidth(120)
        self.cmb_contacto = QComboBox()
        self.cmb_documento = QComboBox()
        self.btn_crear = QPushButton("Agregar")
        self.btn_crear.clicked.connect(self._crear_rapido)

        fila_captura.addWidget(self.ed_titulo_rapido, 3)
        fila_captura.addWidget(self.cmb_prioridad)
        fila_captura.addWidget(self.ed_fecha_limite)
        fila_captura.addWidget(self.cmb_contacto, 1)
        fila_captura.addWidget(self.cmb_documento, 1)
        fila_captura.addWidget(self.btn_crear)
        raiz.addLayout(fila_captura)

        # Exactamente 3 columnas en QSplitter persistente (cero 4.ª columna)
        self.divisor_columnas = crear_divisor_vista(
            Qt.Orientation.Horizontal,
            self.gestor_ajustes,
            "kanban_divisor_columnas",
            [300, 300, 300],
        )
        for _indice in range(3):
            panel_col = QFrame()
            panel_col.setFrameShape(QFrame.Shape.StyledPanel)
            lay_col = QVBoxLayout(panel_col)
            lay_col.setContentsMargins(6, 6, 6, 6)
            lay_col.setSpacing(6)
            cab = QLabel("")
            cab.setStyleSheet("font-weight: 700;")
            lay_col.addWidget(cab)
            self._cabeceras_col.append(cab)

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            cont = QWidget()
            lay_items = QVBoxLayout(cont)
            lay_items.setContentsMargins(0, 0, 0, 0)
            lay_items.setSpacing(5)
            lay_items.addStretch(1)
            scroll.setWidget(cont)
            lay_col.addWidget(scroll, 1)
            self._layouts_col.append(lay_items)
            self.divisor_columnas.addWidget(panel_col)

        raiz.addWidget(self.divisor_columnas, 1)

        # Atajos Alt+Izquierda / Alt+Derecha sobre la tarjeta activa
        self._accion_izq = QAction(self)
        self._accion_izq.setShortcut(QKeySequence("Alt+Left"))
        self._accion_izq.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._accion_izq.triggered.connect(lambda: self._mover_activa(-1))
        self.addAction(self._accion_izq)

        self._accion_der = QAction(self)
        self._accion_der.setShortcut(QKeySequence("Alt+Right"))
        self._accion_der.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._accion_der.triggered.connect(lambda: self._mover_activa(+1))
        self.addAction(self._accion_der)

    def _mover_activa(self, delta: int) -> None:
        if self._id_tarjeta_activa is not None:
            self._mover_tarjeta(self._id_tarjeta_activa, delta)

    def _crear_rapido(self) -> None:
        titulo = self.ed_titulo_rapido.text().strip()
        if not titulo:
            return
        try:
            self.servicio_kanban.crear_tarjeta(
                ambito=self._ambito,
                titulo=titulo,
                mes_referencia=self.ed_mes.text().strip() or date.today().strftime("%Y-%m"),
                prioridad=str(self.cmb_prioridad.currentData() or "normal"),
                fecha_limite=self.ed_fecha_limite.text().strip(),
                contacto_id=self.cmb_contacto.currentData() if self._ambito == "negocio" else None,
                documento_id=self.cmb_documento.currentData() if self._ambito == "negocio" else None,
            )
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.ed_titulo_rapido.clear()
        self.ed_fecha_limite.clear()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _mover_tarjeta(self, id_tarjeta: int, delta: int) -> None:
        try:
            self.servicio_kanban.mover_tarjeta(id_tarjeta, delta)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self._id_tarjeta_activa = id_tarjeta
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _editar_tarjeta(self, tarjeta: dict[str, Any]) -> None:
        nuevo, ok = QInputDialog.getText(
            self,
            "Editar actividad",
            "Título:",
            text=str(tarjeta["titulo"]),
        )
        if not ok or not nuevo.strip():
            return
        try:
            self.servicio_kanban.editar_tarjeta(int(tarjeta["id"]), titulo=nuevo.strip())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _archivar_tarjeta(self, id_tarjeta: int) -> None:
        try:
            self.servicio_kanban.archivar_tarjeta(id_tarjeta)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _completar_registro_desde_kanban(self, id_registro: int) -> None:
        dialogo = DialogoCompletarRegistroIncompleto(
            self.servicio_finanzas,
            id_registro=id_registro,
            gestor_ajustes=self.gestor_ajustes,
            parent=self,
        )
        if dialogo.exec() == DialogoCompletarRegistroIncompleto.DialogCode.Accepted:
            self.refrescar_datos(self._ambito)
            self.cambio_registrado.emit()

    def _archivar_terminados(self) -> None:
        mes = self.ed_mes.text().strip() if self._ambito == "personal" else ""
        self.servicio_kanban.archivar_terminadas(self._ambito, mes_referencia=mes)
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _traer_pendientes_anteriores(self) -> None:
        mes = self.ed_mes.text().strip() or date.today().strftime("%Y-%m")
        try:
            movidos = self.servicio_kanban.traer_pendientes_meses_anteriores(mes)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        if movidos > 0:
            self.cambio_registrado.emit()

    def _limpiar_columna(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = "negocio" if ambito == "negocio" else "personal"
        es_personal = self._ambito == "personal"

        self.lbl_titulo_tablero.setText(
            "Asuntos Pendientes del Mes" if es_personal else "Kanban de Operaciones"
        )
        self.lbl_mes.setVisible(es_personal)
        self.ed_mes.setVisible(es_personal)
        self.btn_traer_previos.setVisible(es_personal)
        self.cmb_contacto.setVisible(not es_personal)
        self.cmb_documento.setVisible(not es_personal)

        if not es_personal:
            c_prev = self.cmb_contacto.currentData()
            self.cmb_contacto.clear()
            self.cmb_contacto.addItem("Sin contacto", None)
            for c in self.servicio_finanzas.listar_contactos():
                self.cmb_contacto.addItem(str(c["nombre"]), int(c["id"]))
            if c_prev is not None:
                idx = self.cmb_contacto.findData(c_prev)
                if idx >= 0:
                    self.cmb_contacto.setCurrentIndex(idx)

            d_prev = self.cmb_documento.currentData()
            self.cmb_documento.clear()
            self.cmb_documento.addItem("Sin documento", None)
            for d in self.servicio_documentos.listar_documentos(ambito="negocio"):
                self.cmb_documento.addItem(
                    f"#{d['numero_correlativo']} · {d['receptor_nombre']}", int(d["id"])
                )
            if d_prev is not None:
                idx = self.cmb_documento.findData(d_prev)
                if idx >= 0:
                    self.cmb_documento.setCurrentIndex(idx)

        columnas = COLUMNAS_KANBAN[self._ambito]
        mes_filtro = self.ed_mes.text().strip() if es_personal else ""
        try:
            tarjetas = self.servicio_kanban.listar_tarjetas_activas(
                self._ambito, mes_referencia=mes_filtro
            )
        except ValueError:
            tarjetas = self.servicio_kanban.listar_tarjetas_activas(self._ambito)

        agrupadas: dict[str, list[dict[str, Any]]] = {col: [] for col in columnas}
        for t in tarjetas:
            col = str(t["columna"])
            if col in agrupadas:
                agrupadas[col].append(t)

        for idx, col in enumerate(columnas):
            lista = agrupadas[col]
            self._cabeceras_col[idx].setText(
                f"{ETIQUETAS_COLUMNA_KANBAN.get(col, col)} ({len(lista)})"
            )
            lay = self._layouts_col[idx]
            self._limpiar_columna(lay)
            for tarjeta in lista:
                barra = _BarraTarjetaKanban(
                    tarjeta,
                    es_primera_col=(idx == 0),
                    es_ultima_col=(idx == 2),
                    al_mover=self._mover_tarjeta,
                    al_editar=self._editar_tarjeta,
                    al_archivar=self._archivar_tarjeta,
                    al_completar_incompleto=self._completar_registro_desde_kanban,
                )
                barra.seleccionada.connect(self._al_seleccionar_tarjeta)
                lay.addWidget(barra)
            lay.addStretch(1)

    def _al_seleccionar_tarjeta(self, id_tarjeta: int) -> None:
        self._id_tarjeta_activa = id_tarjeta


__all__ = ["VistaKanban"]
