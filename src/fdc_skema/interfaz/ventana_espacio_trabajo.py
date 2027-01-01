"""Ventana principal de trabajo en 2 zonas maestras con QSplitter persistentes."""

from __future__ import annotations

from datetime import date
import weakref

from PySide6.QtCore import QCoreApplication, QDate, QEvent, QKeyCombination, QLocale, QObject, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QColor,
    QFont,
    QGuiApplication,
    QHideEvent,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QTextCharFormat,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QApplication,
    QCalendarWidget,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.acciones_agenda_hover import (
    BarraAccionesHoverAgenda,
    DialogoPosponerActividad,
)
from fdc_skema.interfaz.componentes.barra_actualizacion import BarraAvisoActualizacion
from fdc_skema.interfaz.componentes.dialogo_completar_incompleto import (
    DialogoCompletarRegistroIncompleto,
)
from fdc_skema.interfaz.componentes.identidad_perfil import WidgetIdentidadAmbito
from fdc_skema.interfaz.componentes.lienzo_cuaderno import LienzoCuaderno
from fdc_skema.interfaz.componentes.panel_tasas_conversor import BarraVisorTasas
from fdc_skema.interfaz.temas import GestorTemas, construir_qpalette, pintar_fondo_ventana
from fdc_skema.interfaz.traductor_ui import obtener_gestor_idioma
from fdc_skema.interfaz.vistas._ayudantes import establecer_decimales_monto_ui
from fdc_skema.interfaz.widget_calendario import detectar_atajo_ambito_teclado
from fdc_skema.interfaz.vistas.vista_capacidad_endeudamiento import VistaCapacidadEndeudamiento
from fdc_skema.interfaz.vistas.vista_cuentas_categorias import VistaCuentasCategorias
from fdc_skema.interfaz.vistas.vista_estados_cuenta import VistaEstadosCuenta
from fdc_skema.interfaz.vistas.vista_kanban import VistaKanban
from fdc_skema.interfaz.vistas.vista_movimientos import VistaMovimientos
from fdc_skema.interfaz.vistas.vista_operaciones import VistaOperaciones
from fdc_skema.interfaz.vistas.vista_patrimonio_deudas import VistaPatrimonioDeudas
from fdc_skema.interfaz.vistas.vista_reportes_datos import VistaReportesDatos
from fdc_skema.interfaz.vistas.vista_tablero import VistaTablero
from fdc_skema.interfaz.vistas.vista_web_seo import VistaSitioWebSeo
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import ErrorBovedaBloqueada, formatear_monto_contable
from fdc_skema.nucleo.servicio_actualizaciones import InfoActualizacionDisponible
from fdc_skema.nucleo.servicio_agenda import (
    CompromisoFinancieroDia,
    EventoAgenda,
    ServicioAgenda,
)
from fdc_skema.nucleo.servicio_archivos import ServicioArchivos
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas


class _TarjetaCompromisoDia(QFrame):
    """Tarjeta de compromiso financiero con acciones rápidas al pasar el cursor."""

    def __init__(
        self,
        compromiso: CompromisoFinancieroDia,
        decimales: int,
        al_completar,
        al_posponer,
        al_eliminar,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("tarjetaAsuntoDia")
        self.setFrameShape(QFrame.Shape.StyledPanel)

        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(7, 5, 7, 5)
        diseno.setSpacing(2)

        estado = "Vencido" if compromiso.vencido else "Pendiente"
        monto_txt = formatear_monto_contable(compromiso.monto, decimales)
        etiqueta = QLabel(
            f"• {estado}: {compromiso.concepto} ({monto_txt} {compromiso.codigo_moneda})"
        )
        etiqueta.setWordWrap(True)
        diseno.addWidget(etiqueta)

        if compromiso.origen == "registro_incompleto":
            texto_btn = "✓ Completar cuenta"
        elif compromiso.origen == "movimiento_pendiente":
            texto_btn = "✓ Liquidar"
        else:
            texto_btn = "✓ Listo"
        self.barra_hover = BarraAccionesHoverAgenda(
            completado=False,
            texto_completar=texto_btn,
            parent=self,
        )
        self.barra_hover.completar_solicitado.connect(lambda c=compromiso: al_completar(c))
        self.barra_hover.posponer_solicitado.connect(lambda c=compromiso: al_posponer(c))
        self.barra_hover.eliminar_solicitado.connect(lambda c=compromiso: al_eliminar(c))
        diseno.addWidget(self.barra_hover)

    def enterEvent(self, evento) -> None:  # noqa: N802
        self.barra_hover.setVisible(True)
        super().enterEvent(evento)

    def leaveEvent(self, evento) -> None:  # noqa: N802
        self.barra_hover.setVisible(False)
        super().leaveEvent(evento)


class _TarjetaAsuntoDia(QFrame):
    """Tarjeta informativa autoajustable para actividades del día con acciones al pasar el cursor."""

    def __init__(
        self,
        evento: EventoAgenda,
        al_alternar_tarea,
        al_posponer,
        al_eliminar,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("tarjetaAsuntoDia")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(7, 5, 7, 5)
        diseno.setSpacing(3)

        fila_sup = QHBoxLayout()
        fila_sup.setContentsMargins(0, 0, 0, 0)
        fila_sup.setSpacing(5)
        if evento.tipo_registro == "tarea":
            casilla = QCheckBox()
            casilla.setChecked(evento.completado)
            casilla.setToolTip("Marcar tarea como completada")
            casilla.toggled.connect(
                lambda estado, id_ev=evento.id: al_alternar_tarea(id_ev, estado)
            )
            fila_sup.addWidget(casilla, 0, Qt.AlignmentFlag.AlignTop)

        hora = evento.hora_inicio or "Todo el día"
        prefijo_ok = "✓ " if evento.completado else ""
        etiqueta_meta = QLabel(f"{prefijo_ok}{hora} · {evento.tipo_registro.capitalize()}")
        etiqueta_meta.setWordWrap(True)
        etiqueta_meta.setStyleSheet("font-size: 11px; font-weight: 600;")
        fila_sup.addWidget(etiqueta_meta, 1)

        self.etiqueta_flecha = QLabel("▾")
        self.etiqueta_flecha.setStyleSheet("font-size: 11px;")
        fila_sup.addWidget(self.etiqueta_flecha, 0, Qt.AlignmentFlag.AlignTop)
        diseno.addLayout(fila_sup)

        self.etiqueta_titulo = QLabel(evento.titulo)
        self.etiqueta_titulo.setWordWrap(True)
        if evento.completado:
            fuente_titulo = self.etiqueta_titulo.font()
            fuente_titulo.setStrikeOut(True)
            self.etiqueta_titulo.setFont(fuente_titulo)
        diseno.addWidget(self.etiqueta_titulo)

        self.barra_hover = BarraAccionesHoverAgenda(
            completado=evento.completado,
            parent=self,
        )
        self.barra_hover.completar_solicitado.connect(
            lambda id_ev=evento.id, nuevo=not evento.completado: al_alternar_tarea(id_ev, nuevo)
        )
        self.barra_hover.posponer_solicitado.connect(lambda ev=evento: al_posponer(ev))
        self.barra_hover.eliminar_solicitado.connect(lambda id_ev=evento.id: al_eliminar(id_ev))
        diseno.addWidget(self.barra_hover)

        texto_detalle = (
            f"{evento.fecha_inicio} {evento.hora_inicio or '--:--'}"
            f" → {evento.fecha_fin or evento.fecha_inicio} {evento.hora_fin or '--:--'}\n"
            f"{evento.notas or 'Sin notas'}"
        )
        self.etiqueta_detalle = QLabel(texto_detalle)
        self.etiqueta_detalle.setWordWrap(True)
        self.etiqueta_detalle.setStyleSheet("font-size: 11px;")
        self.etiqueta_detalle.setVisible(False)
        diseno.addWidget(self.etiqueta_detalle)

        self.setToolTip(f"{hora} · {evento.tipo_registro.capitalize()}: {evento.titulo}\n{texto_detalle}")

    def enterEvent(self, evento) -> None:  # noqa: N802
        self.barra_hover.setVisible(True)
        super().enterEvent(evento)

    def leaveEvent(self, evento) -> None:  # noqa: N802
        self.barra_hover.setVisible(False)
        super().leaveEvent(evento)

    def mousePressEvent(self, evento_raton: QMouseEvent) -> None:  # noqa: N802
        if evento_raton.button() == Qt.MouseButton.LeftButton:
            mostrar = not self.etiqueta_detalle.isVisible()
            self.etiqueta_detalle.setVisible(mostrar)
            self.etiqueta_flecha.setText("▴" if mostrar else "▾")
            evento_raton.accept()
            return
        super().mousePressEvent(evento_raton)


class VentanaEspacioTrabajo(QWidget):
    """Espacio de trabajo contextual: lienzo financiero (izq) + calendario y cuaderno (der)."""

    plegar_solicitado = Signal()
    frente_solicitado = Signal()
    fondo_solicitado = Signal()
    cerrado_por_usuario = Signal()
    solicitar_configuracion = Signal()
    solicitar_configuracion_seccion = Signal(str)
    agenda_modificada = Signal()
    actualizar_app_solicitado = Signal()
    descartar_actualizacion_solicitado = Signal()

    def __init__(
        self,
        gestor_bd,
        etiqueta_negocio: str = "Negocio",
        parent: QWidget | None = None,
        gestor_ajustes: GestorAjustes | None = None,
        gestor_temas: GestorTemas | None = None,
    ) -> None:
        super().__init__(parent)
        self.gestor_bd = gestor_bd
        self.gestor_ajustes = gestor_ajustes
        self.gestor_temas = gestor_temas
        self.servicio_finanzas = ServicioFinanzas(gestor_bd)
        self.servicio_agenda = ServicioAgenda(gestor_bd)
        self.servicio_archivos = ServicioArchivos(
            gestor_bd,
            servicio_finanzas=self.servicio_finanzas,
            servicio_agenda=self.servicio_agenda,
        )
        self.ambito_activo = "personal"
        self.etiqueta_negocio = etiqueta_negocio or "Negocio"
        self.setObjectName("ventanaEspacioTrabajo")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("FDC-SKEMA · Espacio de trabajo")
        pantalla = QGuiApplication.primaryScreen()
        if pantalla is not None:
            area_disp = pantalla.availableGeometry()
            if area_disp.width() >= 1320 and area_disp.height() >= 760:
                self.resize(min(1500, area_disp.width() - 40), min(850, area_disp.height() - 44))
            else:
                self.resize(1360, 780)
        else:
            self.resize(1360, 780)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(6, 6, 6, 6)
        self.divisor_principal = QSplitter(Qt.Orientation.Horizontal)
        self.divisor_principal.setChildrenCollapsible(False)
        raiz.addWidget(self.divisor_principal)

        # Zona izquierda: navegación superior y vistas contables
        izquierda = QWidget()
        self.panel_izquierdo = izquierda
        self._ultimo_foco_cuerpo: weakref.ReferenceType[QWidget] | None = None
        self._foco_previo_calculadora: weakref.ReferenceType[QWidget] | None = None
        izquierda.setMinimumWidth(560)
        diseno_izq = QVBoxLayout(izquierda)
        diseno_izq.setContentsMargins(0, 0, 2, 0)
        cabecera = QHBoxLayout()
        cabecera.setSpacing(6)
        self.boton_ambito_personal = QPushButton("Personal")
        self.boton_ambito_personal.setCheckable(True)
        self.boton_ambito_personal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_ambito_personal.setToolTip("Cambiar a Personal (Ctrl+Alt+1)")
        self.boton_ambito_negocio = QPushButton(self.etiqueta_negocio)
        self.boton_ambito_negocio.setCheckable(True)
        self.boton_ambito_negocio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_ambito_negocio.setToolTip(f"Cambiar a {self.etiqueta_negocio} (Ctrl+Alt+2)")
        self.insignia_identidad = WidgetIdentidadAmbito()
        self.insignia_identidad.identidad_pulsada.connect(self._al_pulsar_identidad)
        self.etiqueta_atajos_pestanas = QLabel("Ctrl+1…7")
        self.etiqueta_atajos_pestanas.setStyleSheet("font-size: 11px;")
        ajustes_visor = self.gestor_ajustes if self.gestor_ajustes is not None else GestorAjustes()
        self.visor_tasas = BarraVisorTasas(
            self.servicio_finanzas,
            ajustes_visor,
            gestor_temas=self.gestor_temas,
        )
        self.visor_tasas.visor_pulsado.connect(self._abrir_panel_tasas)
        self.visor_tasas.tasas_actualizadas.connect(self.refrescar_todo)
        self.barra_actualizacion = BarraAvisoActualizacion(modo_compacto=False, parent=self)
        self.barra_actualizacion.actualizar_solicitado.connect(
            self.actualizar_app_solicitado.emit
        )
        self.barra_actualizacion.descartar_solicitado.connect(
            self.descartar_actualizacion_solicitado.emit
        )
        self.boton_plegar = QPushButton("Replegar (Esc)")

        cabecera.addWidget(self.boton_ambito_personal)
        cabecera.addWidget(self.boton_ambito_negocio)
        cabecera.addWidget(self.insignia_identidad)
        cabecera.addStretch(1)
        cabecera.addWidget(self.barra_actualizacion)
        cabecera.addWidget(self.visor_tasas)
        cabecera.addWidget(self.etiqueta_atajos_pestanas)
        cabecera.addWidget(self.boton_plegar)
        diseno_izq.addLayout(cabecera)

        self.barra_pestanas = QTabBar()
        self.barra_pestanas.setObjectName("barraNavegacionSuperior")
        self.barra_pestanas.setExpanding(False)
        self.barra_pestanas.setUsesScrollButtons(True)
        self.barra_pestanas.setDrawBase(True)
        diseno_izq.addWidget(self.barra_pestanas)

        self.pila_vistas = QStackedWidget()
        self.pila_vistas.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.vista_tablero = VistaTablero(
            self.servicio_finanzas,
            self.servicio_agenda,
            self.servicio_archivos,
            gestor_ajustes=self.gestor_ajustes,
        )
        self.vista_movimientos = VistaMovimientos(
            self.servicio_finanzas,
            self.servicio_agenda,
            gestor_ajustes=self.gestor_ajustes,
        )
        self.vista_cuentas = VistaCuentasCategorias(
            self.servicio_finanzas,
            gestor_ajustes=self.gestor_ajustes,
        )
        self.vista_operaciones = VistaOperaciones(
            self.servicio_finanzas,
            gestor_ajustes=self.gestor_ajustes,
        )
        self.vista_patrimonio = VistaPatrimonioDeudas(
            self.servicio_finanzas,
            gestor_ajustes=self.gestor_ajustes,
        )
        self.vista_reportes = VistaReportesDatos(
            self.servicio_agenda,
            self.servicio_archivos,
            self.servicio_finanzas,
            gestor_ajustes=self.gestor_ajustes,
            gestor_bd=self.gestor_bd,
            gestor_temas=self.gestor_temas,
        )
        self.vista_endeudamiento = VistaCapacidadEndeudamiento(
            self.servicio_finanzas,
            gestor_ajustes=self.gestor_ajustes,
        )
        self.vista_estados_cuenta = VistaEstadosCuenta(
            self.servicio_finanzas,
            self.servicio_archivos,
            gestor_ajustes=self.gestor_ajustes,
        )
        self.vista_kanban = VistaKanban(
            self.gestor_bd,
            self.servicio_finanzas,
            gestor_ajustes=self.gestor_ajustes,
        )
        self.vista_web_seo = VistaSitioWebSeo(
            gestor_ajustes=self.gestor_ajustes,
            gestor_bd=self.gestor_bd,
            gestor_temas=self.gestor_temas,
        )
        self.vista_web_seo.solicitar_configuracion_integracion.connect(
            lambda: self.solicitar_configuracion_seccion.emit("integracion")
        )
        for vista in (
            self.vista_tablero,
            self.vista_movimientos,
            self.vista_cuentas,
            self.vista_operaciones,
            self.vista_patrimonio,
            self.vista_reportes,
            self.vista_endeudamiento,
            self.vista_estados_cuenta,
            self.vista_kanban,
            self.vista_web_seo,
        ):
            self.pila_vistas.addWidget(vista)
            vista.cambio_registrado.connect(self.refrescar_todo)
        diseno_izq.addWidget(self.pila_vistas, 1)
        self.divisor_principal.addWidget(izquierda)

        # Zona derecha: calendario + itinerario (arriba) y cuaderno diario (abajo)
        self.divisor_derecho = QSplitter(Qt.Orientation.Vertical)
        self.divisor_derecho.setChildrenCollapsible(False)

        self.divisor_calendario_dia = QSplitter(Qt.Orientation.Horizontal)
        self.divisor_calendario_dia.setChildrenCollapsible(False)
        self.calendario_navegador = QCalendarWidget()
        self.calendario_navegador.setVerticalHeaderFormat(
            QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader
        )
        self.calendario_navegador.setMinimumWidth(225)
        self._configurar_geometria_calendario()
        self.panel_horario = QScrollArea()
        self.panel_horario.setWidgetResizable(True)
        self.panel_horario.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.panel_horario.setFrameShape(QFrame.Shape.StyledPanel)
        self.panel_horario.setMinimumWidth(155)
        self.panel_horario.viewport().setAutoFillBackground(False)
        self.contenedor_horario = QWidget()
        self.diseno_horario = QVBoxLayout(self.contenedor_horario)
        self.diseno_horario.setContentsMargins(6, 6, 6, 6)
        self.diseno_horario.setSpacing(5)
        self.panel_horario.setWidget(self.contenedor_horario)

        self.divisor_calendario_dia.addWidget(self.calendario_navegador)
        self.divisor_calendario_dia.addWidget(self.panel_horario)
        self._restaurar_divisor(
            self.divisor_calendario_dia,
            "espacio_divisor_calendario_dia_v3",
            [285, 225],
            minimos=[225, 155],
        )

        self.lienzo = LienzoCuaderno(gestor_ajustes=self.gestor_ajustes)
        self.divisor_derecho.addWidget(self.divisor_calendario_dia)
        self.divisor_derecho.addWidget(self.lienzo)
        self.divisor_derecho.setMinimumWidth(390)
        self._restaurar_divisor(
            self.divisor_derecho,
            "espacio_divisor_derecho_v2",
            [295, 455],
            minimos=[180, 260],
        )

        self.divisor_principal.addWidget(self.divisor_derecho)
        self._restaurar_divisor(
            self.divisor_principal,
            "espacio_divisor_principal_v3",
            [965, 515],
            minimos=[560, 390],
        )

        # Conexiones
        self.boton_ambito_personal.clicked.connect(lambda: self.cambiar_a_ambito("personal"))
        self.boton_ambito_negocio.clicked.connect(lambda: self.cambiar_a_ambito("negocio"))
        self.barra_pestanas.currentChanged.connect(self._al_cambiar_pestana)
        self.boton_plegar.clicked.connect(self._solicitar_repliegue)
        self.calendario_navegador.selectionChanged.connect(self._al_cambiar_fecha)
        self.lienzo.guardado_solicitado.connect(self._guardar_hoja)
        self.lienzo.alternar_foco_calculadora_solicitado.connect(
            self.alternar_foco_calculadora
        )
        self.vista_reportes.miniatura_documento_actualizada.connect(
            self.lienzo.actualizar_miniatura_documento
        )
        self.vista_reportes.alternar_miniatura_solicitado.connect(
            self.alternar_vista_previa_documento_miniatura
        )

        self._atajos_pestanas: list[QAction] = []
        mods_ctrl_num = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.KeypadModifier
        for numero in range(1, 10):
            accion = QAction(self)
            tecla_num = getattr(Qt.Key, f"Key_{numero}")
            accion.setShortcuts(
                [
                    QKeySequence(f"Ctrl+{numero}"),
                    QKeySequence(QKeyCombination(mods_ctrl_num, tecla_num)),
                ]
            )
            accion.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            accion.triggered.connect(lambda _ok=False, idx=numero - 1: self.activar_pestana_por_indice(idx))
            self.addAction(accion)
            self._atajos_pestanas.append(accion)

        accion_diez = QAction(self)
        accion_diez.setShortcuts(
            [
                QKeySequence("Ctrl+0"),
                QKeySequence(QKeyCombination(mods_ctrl_num, Qt.Key.Key_0)),
            ]
        )
        accion_diez.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        accion_diez.triggered.connect(lambda _ok=False: self.activar_pestana_por_indice(9))
        self.addAction(accion_diez)
        self._atajos_pestanas.append(accion_diez)

        self._atajo_pestana_siguiente = QAction(self)
        self._atajo_pestana_siguiente.setShortcuts(
            [QKeySequence("Ctrl+Tab"), QKeySequence("Ctrl+PgDown")]
        )
        self._atajo_pestana_siguiente.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._atajo_pestana_siguiente.triggered.connect(lambda: self.ciclar_pestana_superior(+1))
        self.addAction(self._atajo_pestana_siguiente)

        self._atajo_pestana_anterior = QAction(self)
        self._atajo_pestana_anterior.setShortcuts(
            [QKeySequence("Ctrl+Shift+Tab"), QKeySequence("Ctrl+PgUp")]
        )
        self._atajo_pestana_anterior.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._atajo_pestana_anterior.triggered.connect(lambda: self.ciclar_pestana_superior(-1))
        self.addAction(self._atajo_pestana_anterior)

        mods_ca = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
        self._atajo_ambito_personal = QAction(self)
        self._atajo_ambito_personal.setShortcuts(
            [
                QKeySequence("Ctrl+Alt+1"),
                QKeySequence(
                    QKeyCombination(mods_ca | Qt.KeyboardModifier.KeypadModifier, Qt.Key.Key_1)
                ),
            ]
        )
        self._atajo_ambito_personal.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._atajo_ambito_personal.triggered.connect(lambda: self.cambiar_a_ambito("personal"))
        self.addAction(self._atajo_ambito_personal)

        self._atajo_ambito_negocio = QAction(self)
        self._atajo_ambito_negocio.setShortcuts(
            [
                QKeySequence("Ctrl+Alt+2"),
                QKeySequence(
                    QKeyCombination(mods_ca | Qt.KeyboardModifier.KeypadModifier, Qt.Key.Key_2)
                ),
            ]
        )
        self._atajo_ambito_negocio.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._atajo_ambito_negocio.triggered.connect(lambda: self.cambiar_a_ambito("negocio"))
        self.addAction(self._atajo_ambito_negocio)

        secuencia_esc = (
            self.gestor_ajustes.atajo_repliegue if self.gestor_ajustes is not None else "Esc"
        )
        self._atajo_escape = QAction(self)
        self._atajo_escape.setShortcut(QKeySequence(secuencia_esc))
        self._atajo_escape.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._atajo_escape.triggered.connect(self._solicitar_repliegue)
        self.addAction(self._atajo_escape)

        sec_frente = (
            self.gestor_ajustes.atajo_traer_frente if self.gestor_ajustes is not None else "Ctrl+Alt+S"
        )
        self._atajo_frente = QAction(self)
        self._atajo_frente.setShortcut(QKeySequence(sec_frente))
        self._atajo_frente.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._atajo_frente.triggered.connect(self.frente_solicitado.emit)
        self.addAction(self._atajo_frente)

        sec_fondo = (
            self.gestor_ajustes.atajo_enviar_fondo if self.gestor_ajustes is not None else "Ctrl+Alt+F"
        )
        self._atajo_fondo = QAction(self)
        self._atajo_fondo.setShortcut(QKeySequence(sec_fondo))
        self._atajo_fondo.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._atajo_fondo.triggered.connect(self.fondo_solicitado.emit)
        self.addAction(self._atajo_fondo)

        self._atajo_vista_previa_doc = QAction(self)
        self._atajo_vista_previa_doc.setShortcut(QKeySequence("Ctrl+Alt+V"))
        self._atajo_vista_previa_doc.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._atajo_vista_previa_doc.triggered.connect(
            self.alternar_vista_previa_documento_miniatura
        )
        self.addAction(self._atajo_vista_previa_doc)

        sec_calc = (
            self.gestor_ajustes.atajo_calculadora
            if self.gestor_ajustes is not None
            else "Ctrl+Alt+C"
        )
        self._atajo_calculadora = QAction(self)
        self._atajo_calculadora.setShortcut(QKeySequence(sec_calc))
        self._atajo_calculadora.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._atajo_calculadora.triggered.connect(self.alternar_foco_calculadora)
        self.addAction(self._atajo_calculadora)

        if self.gestor_temas is not None:
            self.gestor_temas.tema_cambiado.connect(self._aplicar_tema_ventana)
        obtener_gestor_idioma().idioma_cambiado.connect(self._aplicar_idioma_ventana)
        aplicacion = QApplication.instance()
        if aplicacion is not None:
            aplicacion.installEventFilter(self)
            aplicacion.focusChanged.connect(self._al_cambiar_foco_aplicacion)
        self._aplicar_tema_ventana()
        self.actualizar_configuracion()
        self.cambiar_a_ambito(self.ambito_activo)
        self._aplicar_idioma_ventana()

    def _aplicar_idioma_ventana(self, *_args) -> None:
        idioma = obtener_gestor_idioma().idioma_efectivo
        locale_cal = (
            QLocale(QLocale.Language.English, QLocale.Country.UnitedStates)
            if idioma == "en"
            else QLocale(QLocale.Language.Spanish, QLocale.Country.Spain)
        )
        self.calendario_navegador.setLocale(locale_cal)
        self._configurar_geometria_calendario()
        obtener_gestor_idioma().aplicar_a_widget(self)
        self.vista_tablero.graficos._refrescar_lienzos()

    def alternar_vista_previa_documento_miniatura(self) -> bool:
        """Alterna la vista previa en miniatura del documento justo en el área de la calculadora."""
        if not self.lienzo.vista_previa_documento_activa():
            try:
                imagenes, titulo = self.vista_reportes.obtener_imagenes_previa_activa()
                if imagenes:
                    self.lienzo.actualizar_miniatura_documento(imagenes, titulo)
            except Exception:
                pass
        return self.lienzo.alternar_vista_previa_documento()

    def establecer_estado_actualizacion(
        self, info: InfoActualizacionDisponible | None
    ) -> None:
        """Muestra la barra de actualización si y solo si Internet está activo y hay nueva versión."""
        if self.gestor_ajustes is not None and not self.gestor_ajustes.permiso_internet:
            self.barra_actualizacion.establecer_actualizacion(None)
            return
        descartada = (
            self.gestor_ajustes.version_actualizacion_descartada
            if self.gestor_ajustes is not None
            else ""
        )
        self.barra_actualizacion.establecer_actualizacion(info, descartada)

    def _texto_atajo_calculadora(self) -> str:
        texto = self._atajo_calculadora.shortcut().toString().strip()
        if texto:
            return texto
        if self.gestor_ajustes is not None:
            return self.gestor_ajustes.atajo_calculadora
        return "Ctrl+Alt+C"

    def _widget_foco_actual(self) -> QWidget | None:
        foco_app = QApplication.focusWidget()
        if foco_app is not None and foco_app.window() is self:
            return foco_app
        return self.focusWidget()

    def foco_en_calculadora(self) -> bool:
        foco = self._widget_foco_actual()
        calc = self.lienzo.calculadora
        return bool(
            foco is not None
            and not self.lienzo.vista_previa_documento_activa()
            and (foco is calc or calc.isAncestorOf(foco))
        )

    def _sincronizar_indicador_calculadora(
        self, forzar_estado: bool | None = None
    ) -> None:
        en_calc = self.foco_en_calculadora() if forzar_estado is None else bool(forzar_estado)
        self.lienzo.actualizar_indicador_calculadora(
            en_calc, self._texto_atajo_calculadora()
        )
        obtener_gestor_idioma().aplicar_a_widget(self.lienzo.boton_atajo_calculadora)

    def _al_cambiar_foco_aplicacion(
        self, _anterior: QWidget | None, nuevo: QWidget | None
    ) -> None:
        if isinstance(nuevo, QWidget) and nuevo.window() is self:
            if (
                self.panel_izquierdo.isAncestorOf(nuevo)
                and nuevo is not self.panel_izquierdo
            ):
                self._ultimo_foco_cuerpo = weakref.ref(nuevo)
            self._sincronizar_indicador_calculadora()

    def _resolver_widget_foco_valido(
        self, ref: weakref.ReferenceType[QWidget] | None
    ) -> QWidget | None:
        if ref is None:
            return None
        try:
            widget = ref()
            if (
                widget is not None
                and widget.isVisible()
                and widget.isEnabled()
                and self.panel_izquierdo.isAncestorOf(widget)
            ):
                return widget
        except RuntimeError:
            return None
        return None

    def _resolver_foco_predeterminado_cuerpo(self) -> QWidget:
        vista_actual = self.pila_vistas.currentWidget()
        if vista_actual is not None:
            tipos_prioritarios = (
                QLineEdit,
                QPlainTextEdit,
                QAbstractSpinBox,
                QComboBox,
                QAbstractItemView,
            )
            for hijo in vista_actual.findChildren(QWidget):
                if (
                    isinstance(hijo, tipos_prioritarios)
                    and hijo.isVisible()
                    and hijo.isEnabled()
                    and hijo.focusPolicy() != Qt.FocusPolicy.NoFocus
                ):
                    return hijo
            for hijo in vista_actual.findChildren(QWidget):
                if (
                    hijo.isVisible()
                    and hijo.isEnabled()
                    and hijo.focusPolicy() != Qt.FocusPolicy.NoFocus
                ):
                    return hijo
        return self.barra_pestanas

    def alternar_foco_calculadora(self) -> bool:
        """Alterna el foco entre el cuerpo principal de la app y la calculadora contable."""
        if not self.foco_en_calculadora():
            actual = self._widget_foco_actual()
            if (
                actual is not None
                and self.panel_izquierdo.isAncestorOf(actual)
                and actual is not self.panel_izquierdo
            ):
                self._ultimo_foco_cuerpo = weakref.ref(actual)
                self._foco_previo_calculadora = weakref.ref(actual)
            else:
                self._foco_previo_calculadora = self._ultimo_foco_cuerpo
            self.lienzo.enfocar_calculadora()
            self._sincronizar_indicador_calculadora(forzar_estado=True)
            return True

        destino = (
            self._resolver_widget_foco_valido(self._foco_previo_calculadora)
            or self._resolver_widget_foco_valido(self._ultimo_foco_cuerpo)
            or self._resolver_foco_predeterminado_cuerpo()
        )
        destino.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._sincronizar_indicador_calculadora(forzar_estado=False)
        return False

    def _evento_coincide_atajo_calculadora(self, evento: QKeyEvent) -> bool:
        sec = self._atajo_calculadora.shortcut()
        if sec.isEmpty():
            return False
        mods = evento.modifiers()
        mods_norm = mods & ~Qt.KeyboardModifier.KeypadModifier
        if bool(mods_norm & Qt.KeyboardModifier.ControlModifier) and bool(
            mods_norm & Qt.KeyboardModifier.GroupSwitchModifier
        ):
            mods_norm = (
                mods_norm & ~Qt.KeyboardModifier.GroupSwitchModifier
            ) | Qt.KeyboardModifier.AltModifier
        if (
            QKeySequence(QKeyCombination(mods_norm, Qt.Key(evento.key()))).matches(sec)
            == QKeySequence.SequenceMatch.ExactMatch
        ):
            return True
        if sec.toString().strip().lower() != "ctrl+alt+c":
            return False
        tiene_ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        tiene_alt = bool(
            mods
            & (Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.GroupSwitchModifier)
        )
        sin_shift_meta = not bool(
            mods & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.MetaModifier)
        )
        return bool(
            tiene_ctrl
            and tiene_alt
            and sin_shift_meta
            and (
                evento.key()
                in (Qt.Key.Key_C, Qt.Key.Key_copyright, Qt.Key.Key_cent)
                or evento.nativeScanCode() == 54
            )
        )

    def eventFilter(self, objeto: QObject, evento: QEvent) -> bool:  # noqa: N802
        if (
            evento.type() == QEvent.Type.KeyPress
            and isinstance(evento, QKeyEvent)
            and isinstance(objeto, QWidget)
            and objeto.window() is self
            and self.isVisible()
        ):
            mods = evento.modifiers()
            if self._evento_coincide_atajo_calculadora(evento):
                self.alternar_foco_calculadora()
                return True
            if (
                evento.key() == Qt.Key.Key_V
                and bool(mods & Qt.KeyboardModifier.ControlModifier)
                and bool(mods & Qt.KeyboardModifier.AltModifier)
            ):
                self.alternar_vista_previa_documento_miniatura()
                return True
            ambito = detectar_atajo_ambito_teclado(evento)
            if ambito is not None:
                self.cambiar_a_ambito(ambito)
                return True
        return super().eventFilter(objeto, evento)

    def _configurar_geometria_calendario(self) -> None:
        vista_interna = self.calendario_navegador.findChild(QTableView, "qt_calendar_calendarview")
        if vista_interna is None:
            return
        vista_interna.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        vista_interna.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        cab_h = vista_interna.horizontalHeader()
        cab_h.setMinimumSectionSize(28)
        cab_h.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        cab_v = vista_interna.verticalHeader()
        cab_v.setMinimumSectionSize(20)
        cab_v.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        vista_interna.horizontalScrollBar().setValue(0)

    def _aplicar_tema_ventana(self) -> None:
        if self.gestor_temas is not None:
            paleta = self.gestor_temas.paleta_activa()
            color_atenuado = QColor(paleta.texto_atenuado)
            color_normal = QColor(paleta.texto)
            color_fondo_cabecera = QColor(paleta.alterno)
            qpal = construir_qpalette(paleta)
            self.calendario_navegador.setPalette(qpal)
            vista_interna = self.calendario_navegador.findChild(QTableView, "qt_calendar_calendarview")
            if vista_interna is not None:
                vista_interna.setPalette(qpal)
                vista_interna.viewport().setPalette(qpal)
                fuente_cal = QFont(vista_interna.font())
                fuente_cal.setPointSize(9)
                vista_interna.setFont(fuente_cal)
                vista_interna.update()
        else:
            color_atenuado = QColor("#94A3B8")
            color_normal = QColor("#E2E8F0")
            color_fondo_cabecera = QColor(0, 0, 0, 0)
        self._configurar_geometria_calendario()

        formato_fin_semana = QTextCharFormat()
        formato_fin_semana.setForeground(color_atenuado)
        formato_laborable = QTextCharFormat()
        formato_laborable.setForeground(color_normal)
        for dia_sem in (
            Qt.DayOfWeek.Monday,
            Qt.DayOfWeek.Tuesday,
            Qt.DayOfWeek.Wednesday,
            Qt.DayOfWeek.Thursday,
            Qt.DayOfWeek.Friday,
        ):
            self.calendario_navegador.setWeekdayTextFormat(dia_sem, formato_laborable)
        self.calendario_navegador.setWeekdayTextFormat(Qt.DayOfWeek.Saturday, formato_fin_semana)
        self.calendario_navegador.setWeekdayTextFormat(Qt.DayOfWeek.Sunday, formato_fin_semana)

        formato_cabecera = QTextCharFormat()
        formato_cabecera.setForeground(color_atenuado)
        formato_cabecera.setBackground(color_fondo_cabecera)
        self.calendario_navegador.setHeaderTextFormat(formato_cabecera)
        self.calendario_navegador.updateCells()
        self._actualizar_insignia_identidad()
        self.update()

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

    def _restaurar_divisor(
        self,
        divisor: QSplitter,
        clave: str,
        por_defecto: list[int],
        minimos: list[int] | None = None,
    ) -> None:
        if self.gestor_ajustes is not None:
            tamanos = self.gestor_ajustes.obtener_tamanos_divisor(clave)
            if (
                tamanos
                and minimos
                and len(tamanos) == len(minimos)
                and any(t < m for t, m in zip(tamanos, minimos))
            ):
                tamanos = None
            divisor.setSizes(tamanos if tamanos else por_defecto)
            divisor.splitterMoved.connect(
                lambda _pos, _idx, c=clave, d=divisor: self.gestor_ajustes.guardar_tamanos_divisor(
                    c, d.sizes()
                )
            )
        else:
            divisor.setSizes(por_defecto)

    def _ia_habilitada(self) -> bool:
        if self.gestor_ajustes is None:
            return False
        return bool(
            self.gestor_ajustes.permiso_ia_analisis
            or self.gestor_ajustes.permiso_ia_agenda
            or self.gestor_ajustes.permiso_ia_notificaciones
        )

    def titulos_pestanas_superiores(self) -> list[str]:
        return [self.barra_pestanas.tabText(i) for i in range(self.barra_pestanas.count())]

    def pestana_superior_actual(self) -> str:
        indice = self.barra_pestanas.currentIndex()
        return self.barra_pestanas.tabText(indice) if indice >= 0 else ""

    def activar_pestana_por_indice(self, indice: int) -> bool:
        if 0 <= indice < self.barra_pestanas.count():
            self.barra_pestanas.setCurrentIndex(indice)
            return True
        return False

    def ciclar_pestana_superior(self, delta: int) -> bool:
        total = self.barra_pestanas.count()
        if total <= 0:
            return False
        actual = max(0, self.barra_pestanas.currentIndex())
        self.barra_pestanas.setCurrentIndex((actual + int(delta)) % total)
        return True

    def _reconstruir_pestanas_superiores(self) -> None:
        idx_actual = self.barra_pestanas.currentIndex()
        prev_dato = self.barra_pestanas.tabData(idx_actual) if idx_actual >= 0 else None
        self.barra_pestanas.blockSignals(True)
        while self.barra_pestanas.count() > 0:
            self.barra_pestanas.removeTab(0)

        if self.ambito_activo == "personal":
            opciones = [
                ("Resumen Financiero", (0, "")),
                ("Movimientos", (1, "")),
                ("Cuentas y Presupuestos", (2, "")),
                ("Estados de Cuenta", (7, "")),
                ("Metas, Deudas y Patrimonio", (4, "")),
                ("Capacidad de Endeudamiento", (6, "")),
                ("Tablero Kanban", (8, "")),
                ("Documentos y Reportes", (5, "")),
            ]
        else:
            opciones = [
                ("Resumen Financiero", (0, "")),
                ("Movimientos y Operación", (1, "")),
                ("Cuentas e Impuestos", (2, "")),
                ("Estados de Cuenta", (7, "")),
                ("Contactos e Inventario", (3, "")),
                ("Obligaciones y Patrimonio", (4, "")),
                ("Capacidad de Endeudamiento", (6, "")),
                ("Tablero Kanban", (8, "")),
                ("Documentos y Reportes", (5, "")),
            ]
        if self._ia_habilitada():
            opciones.append(("Asistente IA", (5, "ia")))
        if self.gestor_ajustes is not None and self.gestor_ajustes.web_seo_habilitado:
            opciones.append(("Sitio Web y SEO", (9, "")))

        indice_destino = 0
        for i, (etiqueta, dato) in enumerate(opciones):
            self.barra_pestanas.addTab(etiqueta)
            self.barra_pestanas.setTabData(i, dato)
            atajo_txt = "Ctrl+0" if i == 9 else f"Ctrl+{i + 1}"
            self.barra_pestanas.setTabToolTip(i, f"{etiqueta} ({atajo_txt})")
            if prev_dato is not None and dato == prev_dato:
                indice_destino = i

        self.barra_pestanas.setCurrentIndex(indice_destino)
        self.barra_pestanas.blockSignals(False)
        total_tabs = self.barra_pestanas.count()
        self.etiqueta_atajos_pestanas.setText(
            "Ctrl+1…9, 0" if total_tabs >= 10 else f"Ctrl+1…{total_tabs}"
        )
        self._al_cambiar_pestana(indice_destino)
        obtener_gestor_idioma().aplicar_a_widget(self)

    def _al_cambiar_pestana(self, indice: int) -> None:
        dato = self.barra_pestanas.tabData(indice)
        if not isinstance(dato, tuple) or len(dato) != 2:
            self.pila_vistas.setCurrentIndex(0)
            return
        idx_vista, subpanel = dato
        self.pila_vistas.setCurrentIndex(int(idx_vista))
        if int(idx_vista) == 5 and subpanel == "ia":
            self.vista_reportes.abrir_subpanel_ia()

    def _actualizar_botones_ambito(self) -> None:
        activos = (
            self.gestor_ajustes.ambitos_activos
            if self.gestor_ajustes is not None
            else "personal_negocio"
        )
        self.boton_ambito_negocio.setText(self.etiqueta_negocio)
        self.boton_ambito_negocio.setToolTip(f"Cambiar a {self.etiqueta_negocio} (Ctrl+Alt+2)")
        self.boton_ambito_personal.setVisible(activos in ("solo_personal", "personal_negocio"))
        self.boton_ambito_negocio.setVisible(activos in ("solo_negocio", "personal_negocio"))
        self.boton_ambito_personal.setChecked(self.ambito_activo == "personal")
        self.boton_ambito_negocio.setChecked(self.ambito_activo == "negocio")

    def _al_pulsar_identidad(self, ambito: str) -> None:
        self.solicitar_configuracion_seccion.emit(ambito)

    def _actualizar_insignia_identidad(self) -> None:
        acento = (
            self.gestor_temas.paleta_activa().acento
            if self.gestor_temas is not None
            else "#0284C7"
        )
        self.insignia_identidad.actualizar_identidad(
            self.ambito_activo,
            self.gestor_ajustes,
            color_acento=acento,
        )

    def _abrir_panel_tasas(self) -> None:
        self.visor_tasas.abrir_dialogo_mundial(self)

    def actualizar_configuracion(self) -> None:
        if self.gestor_ajustes is not None:
            establecer_decimales_monto_ui(self.gestor_ajustes.decimales_monto)
            self.etiqueta_negocio = self.gestor_ajustes.etiqueta_ambito_negocio
            self._atajo_escape.setShortcut(QKeySequence(self.gestor_ajustes.atajo_repliegue))
            self._atajo_frente.setShortcut(QKeySequence(self.gestor_ajustes.atajo_traer_frente))
            self._atajo_fondo.setShortcut(QKeySequence(self.gestor_ajustes.atajo_enviar_fondo))
            self._atajo_calculadora.setShortcut(
                QKeySequence(self.gestor_ajustes.atajo_calculadora)
            )
            activos = self.gestor_ajustes.ambitos_activos
            if activos == "solo_personal" and self.ambito_activo != "personal":
                self.ambito_activo = "personal"
            elif activos == "solo_negocio" and self.ambito_activo != "negocio":
                self.ambito_activo = "negocio"

        self._actualizar_botones_ambito()
        self._actualizar_insignia_identidad()
        self._reconstruir_pestanas_superiores()
        self._sincronizar_indicador_calculadora()
        self.visor_tasas.refrescar()

    def cambiar_a_ambito(self, ambito: str) -> bool:
        destino = "negocio" if ambito == "negocio" else "personal"
        activos = (
            self.gestor_ajustes.ambitos_activos
            if self.gestor_ajustes is not None
            else "personal_negocio"
        )
        if destino == "personal" and activos == "solo_negocio":
            self._actualizar_botones_ambito()
            return False
        if destino == "negocio" and activos == "solo_personal":
            self._actualizar_botones_ambito()
            return False

        self.guardar_pendientes()
        self.ambito_activo = destino
        self._actualizar_botones_ambito()
        self._actualizar_insignia_identidad()
        self._reconstruir_pestanas_superiores()
        self.refrescar_todo()
        self._sincronizar_hoja()
        self._refrescar_panel_horario()
        self._aplicar_idioma_ventana()
        return True

    def abrir_en_ambito(self, ambito: str) -> None:
        self.guardar_pendientes()
        self.actualizar_configuracion()
        self.cambiar_a_ambito(ambito)
        self.barra_pestanas.setCurrentIndex(0)
        self.show()
        self.raise_()
        self.activateWindow()

    def seleccionar_fecha_iso(self, fecha_iso: str) -> None:
        fecha_qt = QDate.fromString(fecha_iso[:10], "yyyy-MM-dd")
        if fecha_qt.isValid():
            self.calendario_navegador.setSelectedDate(fecha_qt)

    def _al_cambiar_fecha(self) -> None:
        self._configurar_geometria_calendario()
        self.guardar_pendientes()
        self._sincronizar_hoja()
        self._refrescar_panel_horario()
        self._aplicar_idioma_ventana()

    def _fecha_actual(self) -> str:
        fecha = self.calendario_navegador.selectedDate()
        return date(fecha.year(), fecha.month(), fecha.day()).isoformat()

    def _sincronizar_hoja(self) -> None:
        fecha = self._fecha_actual()
        try:
            nota = self.servicio_agenda.obtener_nota_cuaderno(fecha, self.ambito_activo)
            self.lienzo.cargar_hoja(fecha, self.ambito_activo, nota["texto"], nota["trazos_json"])
        except ErrorBovedaBloqueada:
            self.lienzo.cargar_hoja(fecha, self.ambito_activo, "", "[]")

    def _guardar_hoja(self, fecha: str, texto: str, trazos_json: str) -> None:
        try:
            self.servicio_agenda.guardar_nota_cuaderno(
                fecha, self.ambito_activo, texto, trazos_json
            )
        except ErrorBovedaBloqueada:
            return

    def guardar_pendientes(self) -> None:
        self.lienzo.forzar_autoguardado()

    def _solicitar_repliegue(self) -> None:
        self.guardar_pendientes()
        self.plegar_solicitado.emit()

    def _limpiar_panel_horario(self) -> None:
        while self.diseno_horario.count():
            item = self.diseno_horario.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

    def _notificar_cambio_agenda_panel(self) -> None:
        self.refrescar_todo()
        self.agenda_modificada.emit()

    def _alternar_tarea_panel(self, id_evento: int, completado: bool) -> None:
        try:
            self.servicio_agenda.cambiar_estado_evento(id_evento, completado)
            self._notificar_cambio_agenda_panel()
        except ErrorBovedaBloqueada:
            return

    def _posponer_evento_panel(self, evento: EventoAgenda) -> None:
        dialogo = DialogoPosponerActividad(
            titulo_actividad=evento.titulo,
            fecha_actual=evento.fecha_inicio,
            hora_inicio=evento.hora_inicio,
            hora_fin=evento.hora_fin,
            permite_hora=True,
            gestor_temas=self.gestor_temas,
            parent=self,
        )
        if dialogo.exec() != DialogoPosponerActividad.DialogCode.Accepted:
            return
        nueva_fecha, nueva_ini, nueva_fin = dialogo.resultado_reasignacion()
        try:
            self.servicio_agenda.posponer_evento(
                evento.id,
                nueva_fecha,
                nueva_hora_inicio=nueva_ini,
                nueva_hora_fin=nueva_fin,
            )
            self._notificar_cambio_agenda_panel()
        except (ValueError, ErrorBovedaBloqueada):
            return

    def _eliminar_evento_panel(self, id_evento: int) -> None:
        try:
            self.servicio_agenda.eliminar_evento(id_evento)
            self._notificar_cambio_agenda_panel()
        except ErrorBovedaBloqueada:
            return

    def _completar_compromiso_panel(self, comp: CompromisoFinancieroDia) -> None:
        if comp.origen == "registro_incompleto":
            dialogo = DialogoCompletarRegistroIncompleto(
                self.servicio_finanzas,
                id_registro=comp.id_referencia,
                gestor_ajustes=self.gestor_ajustes,
                parent=self,
            )
            if dialogo.exec() == DialogoCompletarRegistroIncompleto.DialogCode.Accepted:
                self._notificar_cambio_agenda_panel()
            return
        try:
            self.servicio_agenda.completar_compromiso_dia(comp, self._fecha_actual())
            self._notificar_cambio_agenda_panel()
        except (ValueError, ErrorBovedaBloqueada):
            return

    def _posponer_compromiso_panel(self, comp: CompromisoFinancieroDia) -> None:
        dialogo = DialogoPosponerActividad(
            titulo_actividad=comp.concepto,
            fecha_actual=self._fecha_actual(),
            permite_hora=False,
            gestor_temas=self.gestor_temas,
            parent=self,
        )
        if dialogo.exec() != DialogoPosponerActividad.DialogCode.Accepted:
            return
        nueva_fecha, _ini, _fin = dialogo.resultado_reasignacion()
        try:
            self.servicio_agenda.posponer_compromiso_dia(
                comp,
                nueva_fecha,
                fecha_actual=self._fecha_actual(),
            )
            self._notificar_cambio_agenda_panel()
        except (ValueError, ErrorBovedaBloqueada):
            return

    def _eliminar_compromiso_panel(self, comp: CompromisoFinancieroDia) -> None:
        try:
            self.servicio_agenda.eliminar_compromiso_dia(
                comp,
                fecha_actual=self._fecha_actual(),
            )
            self._notificar_cambio_agenda_panel()
        except (ValueError, ErrorBovedaBloqueada):
            return

    def _refrescar_panel_horario(self) -> None:
        fecha = self._fecha_actual()
        self._limpiar_panel_horario()
        fecha_corta = f"{fecha[8:10]}/{fecha[5:7]}"
        titulo_panel = QLabel(f"Asuntos · {fecha_corta}")
        titulo_panel.setWordWrap(True)
        titulo_panel.setStyleSheet("font-weight: 600;")
        self.diseno_horario.addWidget(titulo_panel)

        try:
            resumen = self.servicio_agenda.obtener_resumen_dia(fecha, ambito=self.ambito_activo)
        except ErrorBovedaBloqueada:
            aviso = QLabel("Bóveda bloqueada.")
            aviso.setWordWrap(True)
            self.diseno_horario.addWidget(aviso)
            self.diseno_horario.addStretch(1)
            obtener_gestor_idioma().aplicar_a_widget(self.panel_horario)
            return

        if not resumen.eventos and not resumen.compromisos:
            vacio = QLabel("Sin actividades ni vencimientos.")
            vacio.setWordWrap(True)
            self.diseno_horario.addWidget(vacio)
            self.diseno_horario.addStretch(1)
            obtener_gestor_idioma().aplicar_a_widget(self.panel_horario)
            return

        dec = self.gestor_ajustes.decimales_monto if self.gestor_ajustes is not None else 2
        for comp in resumen.compromisos:
            tarjeta_comp = _TarjetaCompromisoDia(
                comp,
                dec,
                self._completar_compromiso_panel,
                self._posponer_compromiso_panel,
                self._eliminar_compromiso_panel,
            )
            self.diseno_horario.addWidget(tarjeta_comp)

        for evento in resumen.eventos:
            tarjeta = _TarjetaAsuntoDia(
                evento,
                self._alternar_tarea_panel,
                self._posponer_evento_panel,
                self._eliminar_evento_panel,
            )
            self.diseno_horario.addWidget(tarjeta)
        self.diseno_horario.addStretch(1)
        obtener_gestor_idioma().aplicar_a_widget(self.panel_horario)

    def refrescar_todo(self) -> None:
        if self.gestor_ajustes is not None:
            establecer_decimales_monto_ui(self.gestor_ajustes.decimales_monto)
        ambito = self.ambito_activo
        try:
            for vista in (
                self.vista_tablero,
                self.vista_movimientos,
                self.vista_cuentas,
                self.vista_operaciones,
                self.vista_patrimonio,
                self.vista_reportes,
                self.vista_endeudamiento,
                self.vista_estados_cuenta,
                self.vista_kanban,
                self.vista_web_seo,
            ):
                vista.refrescar_datos(ambito)
            self.visor_tasas.refrescar()
        except ErrorBovedaBloqueada:
            return
        self._refrescar_panel_horario()
        self._aplicar_idioma_ventana()

    def hideEvent(self, evento: QHideEvent) -> None:  # noqa: N802
        self.guardar_pendientes()
        super().hideEvent(evento)

    def closeEvent(self, evento: QCloseEvent) -> None:  # noqa: N802
        self.guardar_pendientes()
        super().closeEvent(evento)
        if not QCoreApplication.closingDown():
            self.cerrado_por_usuario.emit()


__all__ = ["VentanaEspacioTrabajo"]
