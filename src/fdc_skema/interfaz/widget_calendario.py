"""Widget flotante cristal translúcido de calendario con vistas Días/Meses/Años e itinerario lateral."""

from __future__ import annotations

import calendar
import json
import os
import uuid
from datetime import date, timedelta

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QEventLoop,
    QKeyCombination,
    QObject,
    QPoint,
    QRect,
    QRectF,
    QTimer,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
from PySide6.QtGui import (
    QAction,
    QColor,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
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
from fdc_skema.interfaz.componentes.panel_finanzas_widget import (
    PanelFinanzasRapidoWidget,
)
from fdc_skema.interfaz.temas import (
    GestorTemas,
    PaletaAplicacion,
    construir_qss_widget_flotante,
)
from fdc_skema.interfaz.traductor_ui import obtener_gestor_idioma
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import ErrorBovedaBloqueada, formatear_monto_contable
from fdc_skema.nucleo.rutas_sistema import obtener_ruta_socket_ipc
from fdc_skema.nucleo.servicio_actualizaciones import InfoActualizacionDisponible
from fdc_skema.nucleo.servicio_agenda import (
    CompromisoFinancieroDia,
    EventoAgenda,
    IndicadorDiaMes,
    ServicioAgenda,
)
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

RUTA_DBUS_GEOMETRIA = "/com/fdcautos/skema/Geometria"
SERVICIO_KWIN = "org.kde.KWin"
RUTA_KWIN_SCRIPTING = "/Scripting"
INTERFAZ_KWIN_SCRIPTING = "org.kde.kwin.Scripting"
INTERFAZ_KWIN_SCRIPT = "org.kde.kwin.Script"


def detectar_atajo_ambito_teclado(evento: QKeyEvent) -> str | None:
    """Detecta Ctrl+Alt+1 (personal) o Ctrl+Alt+2 (negocio), incl. NumPad y AltGr."""
    mods = evento.modifiers()
    tiene_ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
    tiene_alt = bool(
        mods & (Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.GroupSwitchModifier)
    )
    sin_shift_meta = not bool(
        mods & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.MetaModifier)
    )
    if not (tiene_ctrl and tiene_alt and sin_shift_meta):
        return None
    tecla = evento.key()
    scancode = evento.nativeScanCode()
    es_numpad = bool(mods & Qt.KeyboardModifier.KeypadModifier)
    if (
        tecla in (Qt.Key.Key_1, Qt.Key.Key_onesuperior)
        or scancode in (10, 87)
        or (tecla == Qt.Key.Key_End and es_numpad)
    ):
        return "personal"
    if (
        tecla in (Qt.Key.Key_2, Qt.Key.Key_twosuperior)
        or scancode in (11, 88)
        or (tecla == Qt.Key.Key_Down and es_numpad)
    ):
        return "negocio"
    return None


def calcular_geometria_en_pantalla(
    x: int,
    y: int,
    ancho: int,
    alto: int,
    area: QRect,
    margen: int = 8,
) -> tuple[int, int, int]:
    """Reencuadra posición y ancho dentro del monitor activo sin salirse por ningún borde."""
    ancho_max = max(280, area.width() - margen * 2)
    ancho_ajustado = min(max(280, ancho), ancho_max)
    min_x = area.left() + margen
    max_x = max(min_x, area.right() - ancho_ajustado - margen + 1)
    nuevo_x = max(min_x, min(x, max_x))

    min_y = area.top() + margen
    max_y = max(min_y, area.bottom() - alto - margen + 1)
    nuevo_y = max(min_y, min(y, max_y))
    return nuevo_x, nuevo_y, ancho_ajustado


class _ReceptorGeometriaKWin(QObject):
    """Recibe desde KWin la posición real del widget y la posición previa a expandir."""

    posicion_previa_recibida = Signal(int, int)
    posicion_real_recibida = Signal(int, int, int)

    @Slot(int, int)
    def guardar_posicion_previa(self, x: int, y: int) -> None:
        self.posicion_previa_recibida.emit(int(x), int(y))

    @Slot(int, int, int)
    def sincronizar_posicion_real(self, x: int, y: int, interactivo: int) -> None:
        self.posicion_real_recibida.emit(int(x), int(y), int(interactivo))


class _AsideroRedimension(QWidget):
    """Asidero visible en la esquina inferior derecha para redimensionar en Wayland/X11."""

    def __init__(self, widget_padre: "WidgetCalendarioEscritorio") -> None:
        super().__init__(widget_padre)
        self._widget_padre = widget_padre
        self.setFixedSize(16, 16)
        self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        self.setToolTip("Arrastra para ajustar el tamaño")

    def paintEvent(self, evento) -> None:  # noqa: N802
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        acento = QColor(self._widget_padre._paleta_actual().acento)
        acento.setAlpha(175)
        pintor.setPen(QPen(acento, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        w = self.width() - 2
        h = self.height() - 2
        for paso in (4, 8, 12):
            pintor.drawLine(w - paso, h, w, h - paso)
        pintor.end()

    def mousePressEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        if evento.button() == Qt.MouseButton.LeftButton:
            bordes = Qt.Edge.BottomEdge | Qt.Edge.RightEdge
            self._widget_padre._iniciar_redimension_usuario(bordes, evento.globalPosition().toPoint())
            evento.accept()
            return
        super().mousePressEvent(evento)

NOMBRES_MESES_ES = (
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)
MESES_CORTOS_ES = ("Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic")
DIAS_SEMANA_ES = ("dom", "lun", "mar", "mié", "jue", "vie", "sáb")


class _CeldaDiaCalendario(QWidget):
    """Celda de calendario pintada con QPainter y marcadores de agenda/finanzas."""

    pulsada = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.fecha: date = date.today()
        self.en_mes_actual: bool = True
        self.es_hoy: bool = False
        self.seleccionada: bool = False
        self.foco_teclado: bool = False
        self.indicador: IndicadorDiaMes | None = None
        self._hover: bool = False
        self._paleta = PaletaAplicacion(
            fondo="#0B1020",
            texto="#E2E8F0",
            panel="#111827",
            base="#0F172A",
            alterno="#1E293B",
            boton="#1F2937",
            texto_boton="#F1F5F9",
            acento="#38BDF8",
            texto_acento="#082F49",
        )
        self.setMinimumSize(30, 30)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def configurar(
        self,
        fecha: date,
        en_mes_actual: bool,
        es_hoy: bool,
        seleccionada: bool,
        indicador: IndicadorDiaMes | None,
        paleta: PaletaAplicacion,
        foco_teclado: bool = False,
    ) -> None:
        self.fecha = fecha
        self.en_mes_actual = en_mes_actual
        self.es_hoy = es_hoy
        self.seleccionada = seleccionada
        self.foco_teclado = foco_teclado
        self.indicador = indicador
        self._paleta = paleta
        self.update()

    def enterEvent(self, evento) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(evento)

    def leaveEvent(self, evento) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(evento)

    def mousePressEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        if evento.button() == Qt.MouseButton.LeftButton:
            padre = self.parentWidget()
            if padre is not None:
                padre.setFocus(Qt.FocusReason.MouseFocusReason)
            self.pulsada.emit(self.fecha)
            evento.accept()
            return
        super().mousePressEvent(evento)

    def paintEvent(self, evento) -> None:  # noqa: N802
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        acento = QColor(self._paleta.acento)

        if self.seleccionada and self.foco_teclado:
            fondo = QColor(acento)
            fondo.setAlpha(98)
            pintor.setBrush(fondo)
            pintor.setPen(QPen(acento, 1.9))
            pintor.drawRoundedRect(rect, 4.0, 4.0)
            pintor.setBrush(Qt.BrushStyle.NoBrush)
            pintor.setPen(QPen(QColor(acento.red(), acento.green(), acento.blue(), 150), 1.0))
            pintor.drawRoundedRect(rect.adjusted(2.2, 2.2, -2.2, -2.2), 2.5, 2.5)
        elif self.seleccionada:
            fondo = QColor(acento)
            fondo.setAlpha(72)
            pintor.setBrush(fondo)
            pintor.setPen(QPen(acento, 1.1))
            pintor.drawRoundedRect(rect, 4.0, 4.0)
        elif self.es_hoy:
            fondo = QColor(acento)
            fondo.setAlpha(38)
            pintor.setBrush(fondo)
            pintor.setPen(QPen(QColor(acento.red(), acento.green(), acento.blue(), 210), 1.1))
            pintor.drawRoundedRect(rect, 4.0, 4.0)
        elif self._hover:
            fondo = QColor(acento)
            fondo.setAlpha(28)
            pintor.setBrush(fondo)
            pintor.setPen(QPen(QColor(acento.red(), acento.green(), acento.blue(), 135), 1.0))
            pintor.drawRoundedRect(rect, 4.0, 4.0)

        color_texto = QColor(self._paleta.texto)
        if not self.en_mes_actual:
            color_texto.setAlpha(95)
        pintor.setPen(color_texto)
        fuente = pintor.font()
        fuente.setBold(self.es_hoy or self.seleccionada)
        pintor.setFont(fuente)

        rect_num = rect.adjusted(0, 0, 0, -6)
        pintor.drawText(rect_num, Qt.AlignmentFlag.AlignCenter, str(self.fecha.day))

        if self.indicador is not None:
            colores_puntos: list[QColor] = []
            if self.indicador.total_tareas > 0:
                colores_puntos.append(QColor(self._paleta.acento))
            if self.indicador.total_citas > 0:
                colores_puntos.append(QColor(self._paleta.exito))
            if self.indicador.total_fechas > 0 or self.indicador.tiene_festivo_regional:
                colores_puntos.append(QColor("#A855F7"))
            if self.indicador.total_vencidos > 0:
                colores_puntos.append(QColor(self._paleta.peligro))
            elif self.indicador.total_pendientes > 0:
                colores_puntos.append(QColor(self._paleta.alerta))

            if colores_puntos:
                radio = 2.1
                espacio = 6.0
                ancho_total = (len(colores_puntos) - 1) * espacio
                inicio_x = rect.center().x() - ancho_total / 2.0
                pos_y = rect.bottom() - 4.0
                pintor.setPen(Qt.PenStyle.NoPen)
                for indice, color in enumerate(colores_puntos):
                    pintor.setBrush(color)
                    pintor.drawEllipse(QPoint(round(inicio_x + indice * espacio), round(pos_y)), radio, radio)

        pintor.end()


class _ContenedorItemItinerario(QFrame):
    """Contenedor de actividad del itinerario que muestra acciones rápidas al pasar el cursor."""

    def __init__(
        self,
        barra_hover: BarraAccionesHoverAgenda,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("itemItinerarioHover")
        self.barra_hover = barra_hover

    def enterEvent(self, evento) -> None:  # noqa: N802
        self.barra_hover.setVisible(True)
        super().enterEvent(evento)

    def leaveEvent(self, evento) -> None:  # noqa: N802
        self.barra_hover.setVisible(False)
        super().leaveEvent(evento)


class WidgetCalendarioEscritorio(QWidget):
    """Puerta de entrada flotante con cristal translúcido, Días/Meses/Años e itinerario lateral."""

    solicitar_configuracion = Signal()
    solicitar_panel = Signal(str)
    solicitar_repliegue = Signal()
    solicitar_frente = Signal()
    solicitar_fondo = Signal()
    dia_cambiado = Signal(str)
    agenda_modificada = Signal()
    actualizar_app_solicitado = Signal()
    descartar_actualizacion_solicitado = Signal()

    def __init__(
        self,
        gestor_bd,
        gestor_ajustes: GestorAjustes,
        parent: QWidget | None = None,
        gestor_temas: GestorTemas | None = None,
    ) -> None:
        super().__init__(parent)
        self.gestor_bd = gestor_bd
        self.gestor_ajustes = gestor_ajustes
        self.gestor_temas = gestor_temas
        self.servicio_agenda = ServicioAgenda(gestor_bd)
        self.servicio_finanzas = ServicioFinanzas(gestor_bd)
        self._modo_panel_lateral: str = "itinerario"

        hoy = date.today()
        self._fecha_activa_obj: date = hoy
        self._fecha_activa: str = hoy.isoformat()
        self._anio_visible: int = hoy.year
        self._mes_visible: int = hoy.month
        self._anio_base_decada: int = hoy.year - 4
        self._vista_actual: str = "dias"
        self._arrastre_origen: QPoint | None = None
        self._redimension_bordes: Qt.Edge = Qt.Edge(0)
        self._redimension_inicio_global: QPoint | None = None
        self._redimension_geometria_inicial: QRect | None = None
        self._pos_previa_expansion: QPoint | None = None
        px_inicial = self.gestor_ajustes.pos_x_widget
        py_inicial = self.gestor_ajustes.pos_y_widget
        self._pos_escritorio_conocida: QPoint | None = (
            QPoint(px_inicial, py_inicial)
            if px_inicial is not None and py_inicial is not None
            else None
        )
        self._alto_bloqueado: int | None = None
        self._ancho_compacto: int = self.gestor_ajustes.ancho_widget
        self._bloqueando_geometria = False
        self._receptor_kwin: _ReceptorGeometriaKWin | None = None
        self._ruta_dbus_registrada = False
        self._nombre_vigilante_kwin: str | None = None
        self._en_primer_plano = False
        self._capa_inicial_aplicada = False

        self.setObjectName("widgetCalendarioFlotante")
        self.setWindowTitle("FDC-SKEMA")
        banderas = Qt.WindowType.FramelessWindowHint
        if not self._es_wayland():
            banderas |= Qt.WindowType.WindowStaysOnBottomHint
        self.setWindowFlags(banderas)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(340, 250)
        self.setMouseTracking(True)

        self._registrar_receptor_kwin()
        self._construir_interfaz()
        self._aplicar_estilo_flotante()
        if self.gestor_temas is not None:
            self.gestor_temas.tema_cambiado.connect(self._aplicar_estilo_flotante)
        obtener_gestor_idioma().idioma_cambiado.connect(self.refrescar)

        self._bloqueando_geometria = True
        try:
            self.resize(self.gestor_ajustes.ancho_widget, self.gestor_ajustes.alto_widget)
            if self._pos_escritorio_conocida is not None:
                self.move(self._pos_escritorio_conocida)
        finally:
            self._bloqueando_geometria = False

        if self._es_wayland():
            self._sincronizar_vigilante_kwin_wayland(aplicar_posicion_ahora=False)

        self._reconstruir_menu_paneles()
        self.refrescar()
        aplicacion = QApplication.instance()
        if aplicacion is not None:
            aplicacion.installEventFilter(self)
            aplicacion.aboutToQuit.connect(self._desinstalar_vigilante_kwin_wayland)

    def _construir_interfaz(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(10, 8, 10, 6)
        raiz.setSpacing(6)

        # Cabecera arrastrable
        self.barra_cabecera = QWidget()
        cabecera = QHBoxLayout(self.barra_cabecera)
        cabecera.setContentsMargins(2, 0, 2, 0)
        cabecera.setSpacing(4)

        self.etiqueta_mes = QLabel("")
        self.etiqueta_mes.setObjectName("etiquetaMes")
        self.boton_anterior = QPushButton("‹")
        self.boton_hoy = QPushButton("Hoy")
        self.boton_siguiente = QPushButton("›")
        self.boton_capa = QPushButton("⬆")
        self.boton_itinerario = QPushButton("☰")
        self.boton_configuracion = QPushButton("⚙")
        for boton in (
            self.boton_anterior,
            self.boton_hoy,
            self.boton_siguiente,
            self.boton_capa,
            self.boton_itinerario,
            self.boton_configuracion,
        ):
            boton.setObjectName("botonCabecera")
            boton.setCursor(Qt.CursorShape.PointingHandCursor)

        self.boton_capa.setToolTip("Traer encima (Ctrl+Alt+S) / Enviar al fondo (Ctrl+Alt+F)")
        self.boton_itinerario.setToolTip("Mostrar u ocultar itinerario horario")
        self.boton_configuracion.setToolTip("Abrir Configuración")

        cabecera.addWidget(self.etiqueta_mes)
        cabecera.addStretch(1)
        cabecera.addWidget(self.boton_anterior)
        cabecera.addWidget(self.boton_hoy)
        cabecera.addWidget(self.boton_siguiente)
        cabecera.addWidget(self.boton_capa)
        cabecera.addWidget(self.boton_itinerario)
        cabecera.addWidget(self.boton_configuracion)
        raiz.addWidget(self.barra_cabecera)

        # Divisor horizontal redimensionable entre calendario e itinerario lateral
        self.divisor_cuerpo = QSplitter(Qt.Orientation.Horizontal)
        self.divisor_cuerpo.setFrameShape(QFrame.Shape.NoFrame)
        self.divisor_cuerpo.setChildrenCollapsible(False)
        self.divisor_cuerpo.splitterMoved.connect(self._guardar_divisor_itinerario)

        # Zona izquierda: calendario
        self.panel_calendario = QFrame()
        self.panel_calendario.setObjectName("panelCalendario")
        diseno_izq = QVBoxLayout(self.panel_calendario)
        diseno_izq.setContentsMargins(0, 0, 4, 0)
        diseno_izq.setSpacing(6)

        barra_pestanas = QWidget()
        barra_pestanas.setObjectName("barraPestanasCalendario")
        barra_vistas = QHBoxLayout(barra_pestanas)
        barra_vistas.setContentsMargins(0, 0, 0, 0)
        barra_vistas.setSpacing(2)
        self.boton_vista_dias = QPushButton("Días")
        self.boton_vista_meses = QPushButton("Meses")
        self.boton_vista_anos = QPushButton("Años")
        for boton in (self.boton_vista_dias, self.boton_vista_meses, self.boton_vista_anos):
            boton.setObjectName("pestanaVista")
            boton.setCheckable(True)
            boton.setCursor(Qt.CursorShape.PointingHandCursor)
            barra_vistas.addWidget(boton, 1)
        self.boton_vista_dias.setChecked(True)
        diseno_izq.addWidget(barra_pestanas)

        self.pila_vistas = QStackedWidget()
        self.pila_vistas.setFrameShape(QFrame.Shape.NoFrame)
        self.pila_vistas.addWidget(self._construir_vista_dias())
        self.pila_vistas.addWidget(self._construir_vista_meses())
        self.pila_vistas.addWidget(self._construir_vista_anos())
        diseno_izq.addWidget(self.pila_vistas, 1)

        self.barra_actualizacion = BarraAvisoActualizacion(
            modo_compacto=True, parent=self.panel_calendario
        )
        self.barra_actualizacion.actualizar_solicitado.connect(
            self.actualizar_app_solicitado.emit
        )
        self.barra_actualizacion.descartar_solicitado.connect(
            self.descartar_actualizacion_solicitado.emit
        )
        diseno_izq.addWidget(self.barra_actualizacion)

        pie_calendario = QHBoxLayout()
        pie_calendario.setSpacing(6)
        self.resumen = QLabel("Sin actividades")
        self.resumen.setObjectName("etiquetaResumen")
        self.boton_ambito_personal = QPushButton("Personal")
        self.boton_ambito_personal.setObjectName("botonPaneles")
        self.boton_ambito_personal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_ambito_personal.setToolTip("Abrir Personal (Ctrl+Alt+1)")
        self.boton_ambito_negocio = QPushButton(self.gestor_ajustes.etiqueta_ambito_negocio)
        self.boton_ambito_negocio.setObjectName("botonPaneles")
        self.boton_ambito_negocio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_ambito_negocio.setToolTip(
            f"Abrir {self.gestor_ajustes.etiqueta_ambito_negocio} (Ctrl+Alt+2)"
        )
        pie_calendario.addWidget(self.resumen, 1)
        pie_calendario.addWidget(self.boton_ambito_personal)
        pie_calendario.addWidget(self.boton_ambito_negocio)
        diseno_izq.addLayout(pie_calendario)

        # Zona derecha: itinerario lateral (oculto al inicio)
        self.panel_itinerario = QFrame()
        self.panel_itinerario.setObjectName("panelItinerario")
        diseno_der = QVBoxLayout(self.panel_itinerario)
        diseno_der.setContentsMargins(6, 0, 0, 0)
        diseno_der.setSpacing(6)

        fila_tit_it = QHBoxLayout()
        self.etiqueta_itinerario = QLabel("Itinerario")
        self.etiqueta_itinerario.setStyleSheet("font-weight: 600;")
        self.boton_cerrar_itinerario = QPushButton("×")
        self.boton_cerrar_itinerario.setObjectName("botonCabecera")
        self.boton_cerrar_itinerario.setToolTip("Plegar itinerario")
        self.boton_cerrar_itinerario.clicked.connect(self.alternar_itinerario)
        fila_tit_it.addWidget(self.etiqueta_itinerario, 1)
        fila_tit_it.addWidget(self.boton_cerrar_itinerario)
        diseno_der.addLayout(fila_tit_it)

        fila_modos_lat = QHBoxLayout()
        fila_modos_lat.setContentsMargins(0, 0, 0, 0)
        fila_modos_lat.setSpacing(4)
        self.btn_modo_itinerario = QPushButton("Itinerario")
        self.btn_modo_itinerario.setCheckable(True)
        self.btn_modo_itinerario.setChecked(True)
        self.btn_modo_itinerario.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_modo_ingreso = QPushButton("+ Ingreso")
        self.btn_modo_ingreso.setCheckable(True)
        self.btn_modo_ingreso.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_modo_egreso = QPushButton("− Egreso")
        self.btn_modo_egreso.setCheckable(True)
        self.btn_modo_egreso.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_modo_itinerario.clicked.connect(
            lambda: self._cambiar_modo_panel_lateral("itinerario")
        )
        self.btn_modo_ingreso.clicked.connect(
            lambda: self._cambiar_modo_panel_lateral("ingreso")
        )
        self.btn_modo_egreso.clicked.connect(
            lambda: self._cambiar_modo_panel_lateral("gasto")
        )
        fila_modos_lat.addWidget(self.btn_modo_itinerario, 1)
        fila_modos_lat.addWidget(self.btn_modo_ingreso, 1)
        fila_modos_lat.addWidget(self.btn_modo_egreso, 1)
        diseno_der.addLayout(fila_modos_lat)

        self.pila_panel_lateral = QStackedWidget()
        self.pila_panel_lateral.setFrameShape(QFrame.Shape.NoFrame)

        self.pagina_itinerario = QWidget()
        lay_pag_it = QVBoxLayout(self.pagina_itinerario)
        lay_pag_it.setContentsMargins(0, 0, 0, 0)
        lay_pag_it.setSpacing(6)
        lay_pag_it.addWidget(self._construir_captura_rapida())

        self.area_horaria = QScrollArea()
        self.area_horaria.setWidgetResizable(True)
        self.area_horaria.setFrameShape(QFrame.Shape.NoFrame)
        self.area_horaria.viewport().setAutoFillBackground(False)
        self.contenido_horario = QWidget()
        self.contenido_horario.setObjectName("contenidoHorario")
        self.diseno_horario = QVBoxLayout(self.contenido_horario)
        self.diseno_horario.setContentsMargins(0, 0, 4, 0)
        self.diseno_horario.setSpacing(4)
        self.area_horaria.setWidget(self.contenido_horario)
        lay_pag_it.addWidget(self.area_horaria, 1)

        self.panel_finanzas_widget = PanelFinanzasRapidoWidget(
            self.servicio_finanzas,
            self.gestor_ajustes,
            parent=self.pila_panel_lateral,
        )
        self.panel_finanzas_widget.registro_guardado.connect(self._notificar_cambio_agenda)
        self.panel_finanzas_widget.volver_itinerario_solicitado.connect(
            lambda: self._cambiar_modo_panel_lateral("itinerario")
        )
        self.panel_finanzas_widget.completar_incompleto_solicitado.connect(
            self._abrir_dialogo_completar_incompleto
        )

        self.pila_panel_lateral.addWidget(self.pagina_itinerario)
        self.pila_panel_lateral.addWidget(self.panel_finanzas_widget)
        diseno_der.addWidget(self.pila_panel_lateral, 1)

        self.divisor_cuerpo.addWidget(self.panel_calendario)
        self.divisor_cuerpo.addWidget(self.panel_itinerario)
        self.panel_itinerario.setVisible(False)
        raiz.addWidget(self.divisor_cuerpo, 1)

        pie = QHBoxLayout()
        pie.setContentsMargins(0, 0, 0, 0)
        pie.addStretch(1)
        self._asidero_redimension = _AsideroRedimension(self)
        pie.addWidget(self._asidero_redimension)
        raiz.addLayout(pie)

        # Conexiones
        self.boton_configuracion.clicked.connect(self.solicitar_configuracion.emit)
        self.boton_capa.clicked.connect(self._alternar_capa_escritorio)
        self.boton_itinerario.clicked.connect(self.alternar_itinerario)
        self.boton_ambito_personal.clicked.connect(lambda: self.solicitar_panel.emit("personal"))
        self.boton_ambito_negocio.clicked.connect(lambda: self.solicitar_panel.emit("negocio"))
        self.boton_anterior.clicked.connect(self._navegar_anterior)
        self.boton_hoy.clicked.connect(self._ir_a_hoy)
        self.boton_siguiente.clicked.connect(self._navegar_siguiente)
        self.boton_vista_dias.clicked.connect(lambda: self._cambiar_vista("dias"))
        self.boton_vista_meses.clicked.connect(lambda: self._cambiar_vista("meses"))
        self.boton_vista_anos.clicked.connect(lambda: self._cambiar_vista("anos"))

        self._atajo_esc = QAction(self)
        self._atajo_esc.setShortcut(QKeySequence(self.gestor_ajustes.atajo_repliegue))
        self._atajo_esc.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._atajo_esc.triggered.connect(self.solicitar_repliegue.emit)
        self.addAction(self._atajo_esc)

        self._atajo_frente = QAction(self)
        self._atajo_frente.setShortcut(QKeySequence(self.gestor_ajustes.atajo_traer_frente))
        self._atajo_frente.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._atajo_frente.triggered.connect(self.solicitar_frente.emit)
        self.addAction(self._atajo_frente)

        self._atajo_fondo = QAction(self)
        self._atajo_fondo.setShortcut(QKeySequence(self.gestor_ajustes.atajo_enviar_fondo))
        self._atajo_fondo.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._atajo_fondo.triggered.connect(self.solicitar_fondo.emit)
        self.addAction(self._atajo_fondo)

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
        self._atajo_ambito_personal.triggered.connect(lambda: self.solicitar_panel.emit("personal"))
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
        self._atajo_ambito_negocio.triggered.connect(lambda: self.solicitar_panel.emit("negocio"))
        self.addAction(self._atajo_ambito_negocio)

    def _construir_vista_dias(self) -> QWidget:
        self.panel_vista_dias = QWidget()
        self.panel_vista_dias.setObjectName("panelVistaDias")
        self.panel_vista_dias.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        rejilla = QGridLayout(self.panel_vista_dias)
        rejilla.setContentsMargins(0, 0, 0, 0)
        rejilla.setSpacing(2)

        for col, texto in enumerate(DIAS_SEMANA_ES):
            etiqueta = QLabel(texto)
            etiqueta.setObjectName("etiquetaDiaSemana")
            etiqueta.setAlignment(Qt.AlignmentFlag.AlignCenter)
            rejilla.addWidget(etiqueta, 0, col)

        self._celdas_dias: list[_CeldaDiaCalendario] = []
        for fila in range(6):
            for col in range(7):
                celda = _CeldaDiaCalendario()
                celda.pulsada.connect(self._al_pulsar_dia)
                rejilla.addWidget(celda, fila + 1, col)
                self._celdas_dias.append(celda)
        return self.panel_vista_dias

    def _construir_vista_meses(self) -> QWidget:
        panel = QWidget()
        rejilla = QGridLayout(panel)
        rejilla.setContentsMargins(0, 4, 0, 4)
        rejilla.setSpacing(4)
        self._botones_meses: list[QPushButton] = []
        for indice, nombre in enumerate(MESES_CORTOS_ES):
            boton = QPushButton(nombre)
            boton.setObjectName("celdaPeriodo")
            boton.setCheckable(True)
            boton.clicked.connect(lambda _ok=False, m=indice + 1: self._al_elegir_mes(m))
            rejilla.addWidget(boton, indice // 3, indice % 3)
            self._botones_meses.append(boton)
        return panel

    def _construir_vista_anos(self) -> QWidget:
        panel = QWidget()
        rejilla = QGridLayout(panel)
        rejilla.setContentsMargins(0, 4, 0, 4)
        rejilla.setSpacing(4)
        self._botones_anos: list[QPushButton] = []
        for indice in range(12):
            boton = QPushButton("")
            boton.setObjectName("celdaPeriodo")
            boton.setCheckable(True)
            boton.clicked.connect(lambda _ok=False, i=indice: self._al_elegir_anio(i))
            rejilla.addWidget(boton, indice // 3, indice % 3)
            self._botones_anos.append(boton)
        return panel

    def _construir_captura_rapida(self) -> QFrame:
        marco = QFrame()
        marco.setObjectName("panelCapturaRapida")
        lay = QVBoxLayout(marco)
        lay.setContentsMargins(6, 5, 6, 5)
        lay.setSpacing(4)

        fila_1 = QHBoxLayout()
        fila_1.setSpacing(4)
        self.cmb_rapido_tipo = QComboBox()
        self.cmb_rapido_tipo.addItem("Tarea", "tarea")
        self.cmb_rapido_tipo.addItem("Evento", "evento")
        self.cmb_rapido_tipo.addItem("Fecha", "fecha")
        self.cmb_rapido_tipo.addItem("+ Ingreso", "ingreso")
        self.cmb_rapido_tipo.addItem("− Egreso", "gasto")
        self.cmb_rapido_tipo.currentIndexChanged.connect(self._al_cambiar_tipo_rapido)
        self.ed_rapido_titulo = QLineEdit()
        self.ed_rapido_titulo.setPlaceholderText("Nueva actividad…")
        self.ed_rapido_titulo.returnPressed.connect(self._crear_entrada_rapida)
        fila_1.addWidget(self.cmb_rapido_tipo)
        fila_1.addWidget(self.ed_rapido_titulo, 1)
        lay.addLayout(fila_1)

        fila_2 = QHBoxLayout()
        fila_2.setSpacing(4)
        self.ed_rapido_inicio = QLineEdit()
        self.ed_rapido_inicio.setPlaceholderText("HH:MM")
        self.ed_rapido_inicio.setMaximumWidth(58)
        self.ed_rapido_fin = QLineEdit()
        self.ed_rapido_fin.setPlaceholderText("Fin")
        self.ed_rapido_fin.setMaximumWidth(58)
        self.boton_rapido_agregar = QPushButton("+")
        self.boton_rapido_agregar.setObjectName("botonCabecera")
        self.boton_rapido_agregar.setToolTip("Guardar actividad en el día seleccionado")
        self.boton_rapido_agregar.clicked.connect(self._crear_entrada_rapida)
        fila_2.addWidget(self.ed_rapido_inicio)
        fila_2.addWidget(QLabel("–"))
        fila_2.addWidget(self.ed_rapido_fin)
        fila_2.addStretch(1)
        fila_2.addWidget(self.boton_rapido_agregar)
        lay.addLayout(fila_2)
        return marco

    # ------------------------------------------------------------------
    # Estilo cristal translúcido
    # ------------------------------------------------------------------
    def _paleta_actual(self) -> PaletaAplicacion:
        if self.gestor_temas is not None:
            return self.gestor_temas.paleta_activa()
        return PaletaAplicacion(
            fondo="#0B1020",
            texto="#E2E8F0",
            panel="#111827",
            base="#0F172A",
            alterno="#1E293B",
            boton="#1F2937",
            texto_boton="#F1F5F9",
            acento="#38BDF8",
            texto_acento="#082F49",
        )

    def _usa_cristal_flotante(self) -> bool:
        if self.gestor_temas is not None:
            return self.gestor_temas.usa_transparencia_flotante()
        return self.gestor_ajustes.transparencia_widget

    def _aplicar_estilo_flotante(self) -> None:
        paleta = self._paleta_actual()
        usar_cristal = self._usa_cristal_flotante()
        self.setStyleSheet(
            construir_qss_widget_flotante(
                paleta,
                transparencia=usar_cristal,
                opacidad=self.gestor_ajustes.opacidad_widget,
            )
        )
        self._pintar_dias()
        self._asidero_redimension.update()
        self.update()

    def paintEvent(self, evento) -> None:  # noqa: N802
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        paleta = self._paleta_actual()
        usar_cristal = self._usa_cristal_flotante()
        fondo = QColor(paleta.fondo)
        if usar_cristal:
            opacidad = max(5, min(100, self.gestor_ajustes.opacidad_widget))
            fondo.setAlpha(round(opacidad * 255 / 100))
        else:
            fondo.setAlpha(255)
        borde = QColor(paleta.acento)
        borde.setAlpha(200 if usar_cristal else 220)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        pintor.setBrush(fondo)
        pintor.setPen(QPen(borde, 1.0))
        pintor.drawRoundedRect(rect, 4.5, 4.5)
        pintor.end()

    # ------------------------------------------------------------------
    # Puente KWin 6 (Wayland) y fijación de posición en escritorio
    # ------------------------------------------------------------------
    @staticmethod
    def _es_wayland() -> bool:
        return QGuiApplication.platformName() == "wayland"

    def _coordenadas_persistibles_compactas(self) -> tuple[int | None, int | None]:
        if self.panel_itinerario.isVisible() and self._pos_previa_expansion is not None:
            return self._pos_previa_expansion.x(), self._pos_previa_expansion.y()
        if self._pos_escritorio_conocida is not None:
            return self._pos_escritorio_conocida.x(), self._pos_escritorio_conocida.y()
        return self.gestor_ajustes.pos_x_widget, self.gestor_ajustes.pos_y_widget

    def _registrar_receptor_kwin(self) -> None:
        if not self._es_wayland():
            return
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return
        receptor = _ReceptorGeometriaKWin(self)
        receptor.posicion_previa_recibida.connect(self._guardar_posicion_previa_kwin)
        receptor.posicion_real_recibida.connect(self._al_recibir_posicion_real_kwin)
        if bus.registerObject(
            RUTA_DBUS_GEOMETRIA,
            receptor,
            QDBusConnection.RegisterOption.ExportAllSlots,
        ):
            self._receptor_kwin = receptor
            self._ruta_dbus_registrada = True

    def _guardar_posicion_previa_kwin(self, x: int, y: int) -> None:
        self._pos_previa_expansion = QPoint(int(x), int(y))
        alto_guardar = (
            self._alto_bloqueado if self._alto_bloqueado is not None else self.height()
        )
        self.gestor_ajustes.guardar_geometria_widget(
            self._ancho_compacto, alto_guardar, int(x), int(y)
        )

    def _al_recibir_posicion_real_kwin(self, x: int, y: int, interactivo: int) -> None:
        self._pos_escritorio_conocida = QPoint(int(x), int(y))
        if int(interactivo) != 0:
            self._pos_previa_expansion = None
        px, py = self._coordenadas_persistibles_compactas()
        ancho_guardar = self._ancho_compacto if self.panel_itinerario.isVisible() else self.width()
        alto_guardar = (
            self._alto_bloqueado
            if (self.panel_itinerario.isVisible() and self._alto_bloqueado is not None)
            else self.height()
        )
        self.gestor_ajustes.guardar_geometria_widget(ancho_guardar, alto_guardar, px, py)

    def _area_pantalla_para_punto(self, origen: QPoint | None = None) -> QRect:
        base_x = origen.x() if origen is not None else self.x()
        base_y = origen.y() if origen is not None else self.y()
        ancho_ancla = min(max(280, self.width()), max(280, self._ancho_compacto))
        ancla = QPoint(base_x + ancho_ancla // 2, base_y + min(max(10, self.height() // 2), 36))
        pantalla = QGuiApplication.screenAt(ancla)
        if pantalla is None:
            pantallas = QGuiApplication.screens()
            if pantallas:
                mejor_pantalla = None
                mejor_distancia = None
                for candidata in pantallas:
                    geom = candidata.geometry()
                    cx = max(geom.left(), min(ancla.x(), geom.right()))
                    cy = max(geom.top(), min(ancla.y(), geom.bottom()))
                    dist = (ancla.x() - cx) ** 2 + (ancla.y() - cy) ** 2
                    if mejor_distancia is None or dist < mejor_distancia:
                        mejor_distancia = dist
                        mejor_pantalla = candidata
                pantalla = mejor_pantalla
        if pantalla is None:
            pantalla = self.screen() or QGuiApplication.primaryScreen()
        if pantalla is None:
            return QRect(0, 0, 1920, 1080)
        return pantalla.availableGeometry()

    def _area_pantalla_activa(self) -> QRect:
        return self._area_pantalla_para_punto(None)

    def _sincronizar_vigilante_kwin_wayland(self, aplicar_posicion_ahora: bool = False) -> None:
        if not self._es_wayland():
            return
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return
        scripting = QDBusInterface(SERVICIO_KWIN, RUTA_KWIN_SCRIPTING, INTERFAZ_KWIN_SCRIPTING, bus)
        if not scripting.isValid():
            return

        pid_actual = os.getpid()
        nombre_plugin = f"fdc_skema_vigilante_{pid_actual}"
        if self._nombre_vigilante_kwin:
            scripting.call("unloadScript", self._nombre_vigilante_kwin)
        if self._nombre_vigilante_kwin != nombre_plugin:
            scripting.call("unloadScript", nombre_plugin)

        servicio_local = bus.baseService() if self._ruta_dbus_registrada else ""
        tiene_pos = self._pos_escritorio_conocida is not None
        pos_x = int(self._pos_escritorio_conocida.x()) if tiene_pos else 0
        pos_y = int(self._pos_escritorio_conocida.y()) if tiene_pos else 0
        ancho_compacto = int(max(280, self._ancho_compacto))
        alto_compacto = int(max(240, self.height()))

        codigo_js = f"""
(function() {{
    const pidObjetivo = {pid_actual};
    const servicioLocal = {json.dumps(servicio_local)};
    const rutaLocal = {json.dumps(RUTA_DBUS_GEOMETRIA)};
    const anchoCompacto = {ancho_compacto};
    const altoCompacto = {alto_compacto};
    const enPrimerPlano = {"true" if self._en_primer_plano else "false"};
    const aplicarAhora = {"true" if aplicar_posicion_ahora else "false"};
    let tienePos = {"true" if tiene_pos else "false"};
    let posX = {pos_x};
    let posY = {pos_y};
    const registrados = {{}};
    const vigiladosTitulo = {{}};

    function esWidgetSkema(w) {{
        if (!w || w.deleted || w.pid !== pidObjetivo) {{
            return false;
        }}
        if (w.dialog || w.modal || w.transient || w.popupWindow) {{
            return false;
        }}
        const capNorm = String(w.captionNormal || "");
        const cap = String(w.caption || "");
        return capNorm === "FDC-SKEMA" || cap === "FDC-SKEMA";
    }}

    function elegirMonitor(anclaX, anclaY, respaldo) {{
        const pantallas = workspace.screens || [];
        if (!pantallas.length) {{
            return respaldo;
        }}
        let mejor = null;
        let mejorDist = Infinity;
        for (let j = 0; j < pantallas.length; j++) {{
            const s = pantallas[j];
            const sg = s.geometry;
            if (!sg) {{
                continue;
            }}
            if (
                anclaX >= sg.x && anclaX < sg.x + sg.width &&
                anclaY >= sg.y && anclaY < sg.y + sg.height
            ) {{
                return s;
            }}
            const cx = Math.max(sg.x, Math.min(anclaX, sg.x + sg.width));
            const cy = Math.max(sg.y, Math.min(anclaY, sg.y + sg.height));
            const dx = anclaX - cx;
            const dy = anclaY - cy;
            const dist = dx * dx + dy * dy;
            if (dist < mejorDist) {{
                mejorDist = dist;
                mejor = s;
            }}
        }}
        return mejor || respaldo;
    }}

    function obtenerAreaMonitor(anclaX, anclaY, w) {{
        const monitorElegido = elegirMonitor(anclaX, anclaY, w.output);
        if (monitorElegido) {{
            let area = null;
            try {{
                area = workspace.clientArea(KWin.PlacementArea, monitorElegido, workspace.currentDesktop);
            }} catch (_err) {{
                area = monitorElegido.geometry;
            }}
            if (!area || area.width <= 0 || area.height <= 0) {{
                area = monitorElegido.geometry;
            }}
            return area;
        }}
        return workspace.clientArea(2, w);
    }}

    function reencuadrarCoordenadas(xDeseado, yDeseado, w, margenBorde) {{
        const g = w.frameGeometry;
        const anchoW = (g && g.width > 40) ? g.width : anchoCompacto;
        const altoW = (g && g.height > 40) ? g.height : altoCompacto;
        const anchoAncla = Math.min(anchoW, anchoCompacto);
        const anclaX = xDeseado + anchoAncla * 0.5;
        const anclaY = yDeseado + Math.min(altoW * 0.5, 36);
        const area = obtenerAreaMonitor(anclaX, anclaY, w);
        if (!area || area.width <= 0 || area.height <= 0) {{
            return {{ x: xDeseado, y: yDeseado }};
        }}
        const minX = area.x + margenBorde;
        const maxX = Math.max(minX, area.x + area.width - anchoW - margenBorde);
        const minY = area.y + margenBorde;
        const maxY = Math.max(minY, area.y + area.height - altoW - margenBorde);
        return {{
            x: Math.max(minX, Math.min(xDeseado, maxX)),
            y: Math.max(minY, Math.min(yDeseado, maxY))
        }};
    }}

    function aplicarPropiedadesVentana(w) {{
        w.skipTaskbar = true;
        w.skipPager = true;
        w.skipSwitcher = true;
        w.onAllDesktops = true;
        if (enPrimerPlano) {{
            w.minimized = false;
            w.keepBelow = false;
            w.keepAbove = true;
        }} else {{
            w.keepAbove = false;
            w.keepBelow = true;
        }}
    }}

    function ubicarEnPosicionFija(w) {{
        const g = w.frameGeometry;
        if (!g) {{
            return;
        }}
        if (tienePos) {{
            const dest = reencuadrarCoordenadas(posX, posY, w, 0);
            if (Math.abs(g.x - dest.x) > 0.5 || Math.abs(g.y - dest.y) > 0.5) {{
                w.frameGeometry = {{ x: dest.x, y: dest.y, width: g.width, height: g.height }};
            }}
        }} else {{
            const dest = reencuadrarCoordenadas(g.x, g.y, w, 8);
            if (Math.abs(g.x - dest.x) > 0.5 || Math.abs(g.y - dest.y) > 0.5) {{
                w.frameGeometry = {{ x: dest.x, y: dest.y, width: g.width, height: g.height }};
            }}
            posX = dest.x;
            posY = dest.y;
            tienePos = true;
            if (servicioLocal) {{
                callDBus(servicioLocal, rutaLocal, "", "sincronizar_posicion_real", Math.round(posX), Math.round(posY), 0);
            }}
        }}
    }}

    function vincularWidget(w, reposicionar) {{
        if (!esWidgetSkema(w)) {{
            return;
        }}
        aplicarPropiedadesVentana(w);
        if (reposicionar || !tienePos) {{
            ubicarEnPosicionFija(w);
        }}
        const uid = String(w.internalId || "");
        if (uid && !registrados[uid]) {{
            registrados[uid] = true;
            w.interactiveMoveResizeFinished.connect(function() {{
                if (!w || w.deleted) {{
                    return;
                }}
                const gf = w.frameGeometry;
                if (!gf) {{
                    return;
                }}
                posX = gf.x;
                posY = gf.y;
                tienePos = true;
                if (servicioLocal) {{
                    callDBus(servicioLocal, rutaLocal, "", "sincronizar_posicion_real", Math.round(gf.x), Math.round(gf.y), 1);
                }}
            }});
        }}
    }}

    const actuales = workspace.windowList();
    for (let i = 0; i < actuales.length; i++) {{
        const w = actuales[i];
        if (esWidgetSkema(w)) {{
            vincularWidget(w, aplicarAhora);
        }}
    }}

    workspace.windowAdded.connect(function(w) {{
        if (!w || w.deleted || w.pid !== pidObjetivo) {{
            return;
        }}
        if (esWidgetSkema(w)) {{
            vincularWidget(w, true);
            return;
        }}
        if (!w.dialog && !w.modal && !w.transient && !w.popupWindow) {{
            const uid = String(w.internalId || "");
            if (uid && !vigiladosTitulo[uid]) {{
                vigiladosTitulo[uid] = true;
                w.captionChanged.connect(function() {{
                    if (esWidgetSkema(w)) {{
                        vincularWidget(w, true);
                    }}
                }});
            }}
        }}
    }});

    workspace.windowRemoved.connect(function(w) {{
        if (!w) {{
            return;
        }}
        const uid = String(w.internalId || "");
        if (uid) {{
            delete registrados[uid];
            delete vigiladosTitulo[uid];
        }}
    }});
}})();
"""
        ruta_js = obtener_ruta_socket_ipc("fdc-skema-vigilante-kwin.js")
        try:
            ruta_js.write_text(codigo_js, encoding="utf-8")
            try:
                os.chmod(ruta_js, 0o600)
            except OSError:
                pass
            resp = scripting.call("loadScript", str(ruta_js), nombre_plugin)
            if resp.type() == QDBusMessage.MessageType.ErrorMessage or not resp.arguments():
                return
            id_script = int(resp.arguments()[0])
            if id_script < 0:
                return
            ejecutor = QDBusInterface(
                SERVICIO_KWIN,
                f"/Scripting/Script{id_script}",
                INTERFAZ_KWIN_SCRIPT,
                bus,
            )
            if not ejecutor.isValid():
                ejecutor = QDBusInterface(SERVICIO_KWIN, f"/{id_script}", INTERFAZ_KWIN_SCRIPT, bus)
            if ejecutor.isValid():
                ejecutor.call("run")
                self._nombre_vigilante_kwin = nombre_plugin
        except (OSError, ValueError, TypeError):
            return

    def _desinstalar_vigilante_kwin_wayland(self) -> None:
        if not self._es_wayland():
            return
        ruta_js = obtener_ruta_socket_ipc("fdc-skema-vigilante-kwin.js")
        try:
            bus = QDBusConnection.sessionBus()
            if bus.isConnected():
                scripting = QDBusInterface(
                    SERVICIO_KWIN, RUTA_KWIN_SCRIPTING, INTERFAZ_KWIN_SCRIPTING, bus
                )
                if scripting.isValid():
                    nombre = self._nombre_vigilante_kwin or f"fdc_skema_vigilante_{os.getpid()}"
                    scripting.call("unloadScript", nombre)
        except (OSError, RuntimeError):
            pass
        finally:
            self._nombre_vigilante_kwin = None
            try:
                if ruta_js.exists():
                    ruta_js.unlink()
            except OSError:
                pass

    def _capturar_posicion_kwin_wayland(self) -> None:
        if not self._es_wayland() or not self._ruta_dbus_registrada:
            return
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return
        servicio_local = bus.baseService()
        if not servicio_local:
            return
        pid_actual = os.getpid()
        codigo_js = f"""
(function() {{
    const pidObjetivo = {pid_actual};
    const servicioLocal = {json.dumps(servicio_local)};
    const rutaLocal = {json.dumps(RUTA_DBUS_GEOMETRIA)};
    const ventanas = workspace.windowList();
    for (let i = 0; i < ventanas.length; i++) {{
        const w = ventanas[i];
        if (!w || w.deleted || w.pid !== pidObjetivo) {{
            continue;
        }}
        if (w.dialog || w.modal || w.transient || w.popupWindow) {{
            continue;
        }}
        const capNorm = String(w.captionNormal || "");
        const cap = String(w.caption || "");
        if (capNorm !== "FDC-SKEMA" && cap !== "FDC-SKEMA") {{
            continue;
        }}
        const g = w.frameGeometry;
        if (g && servicioLocal) {{
            callDBus(servicioLocal, rutaLocal, "", "sincronizar_posicion_real", Math.round(g.x), Math.round(g.y), 0);
        }}
        break;
    }}
}})();
"""
        self._ejecutar_script_kwin(codigo_js, "captura-pos")
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    def ocultar_conservando_posicion(self) -> None:
        """Captura la posición actual del widget en el escritorio antes de ocultarlo."""
        if self.isVisible():
            if self._es_wayland():
                self._capturar_posicion_kwin_wayland()
                self._sincronizar_vigilante_kwin_wayland(aplicar_posicion_ahora=False)
            else:
                self._pos_escritorio_conocida = QPoint(self.x(), self.y())
                px, py = self._coordenadas_persistibles_compactas()
                ancho = self._ancho_compacto if self.panel_itinerario.isVisible() else self.width()
                alto = (
                    self._alto_bloqueado
                    if (self.panel_itinerario.isVisible() and self._alto_bloqueado is not None)
                    else self.height()
                )
                self.gestor_ajustes.guardar_geometria_widget(ancho, alto, px, py)
        self.hide()

    def mostrar_en_posicion_fija(self) -> None:
        """Muestra el widget exactamente en la esquina o coordenada donde lo colocó el usuario."""
        if (
            self._pos_escritorio_conocida is None
            and self.gestor_ajustes.pos_x_widget is not None
            and self.gestor_ajustes.pos_y_widget is not None
        ):
            self._pos_escritorio_conocida = QPoint(
                self.gestor_ajustes.pos_x_widget,
                self.gestor_ajustes.pos_y_widget,
            )

        if self._es_wayland():
            self._sincronizar_vigilante_kwin_wayland(aplicar_posicion_ahora=False)
            self.show()
            QTimer.singleShot(
                20,
                lambda: self._ajustar_en_kwin_wayland("restaurar", self.width()),
            )
            QTimer.singleShot(
                35,
                lambda p=self._en_primer_plano: self._aplicar_capa_kwin_wayland(p),
            )
            QTimer.singleShot(
                95,
                lambda: self._ajustar_en_kwin_wayland("restaurar", self.width()),
            )
            return

        destino = self._pos_escritorio_conocida
        self._bloqueando_geometria = True
        try:
            if destino is not None:
                area = self._area_pantalla_para_punto(destino)
                nx, ny, _ = calcular_geometria_en_pantalla(
                    destino.x(),
                    destino.y(),
                    self.width(),
                    self.height(),
                    area,
                    margen=0,
                )
                self._pos_escritorio_conocida = QPoint(nx, ny)
                self.move(nx, ny)
            self.show()
            if self._pos_escritorio_conocida is not None:
                self.move(self._pos_escritorio_conocida)
        finally:
            self._bloqueando_geometria = False

    def _ajustar_en_kwin_wayland(self, modo: str, ancho_referencia: int) -> None:
        if not self._es_wayland():
            return
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return
        scripting = QDBusInterface(SERVICIO_KWIN, RUTA_KWIN_SCRIPTING, INTERFAZ_KWIN_SCRIPTING, bus)
        if not scripting.isValid():
            return

        pid_actual = os.getpid()
        servicio_local = bus.baseService() if self._ruta_dbus_registrada else ""
        prev_x = self._pos_previa_expansion.x() if self._pos_previa_expansion is not None else -1
        prev_y = self._pos_previa_expansion.y() if self._pos_previa_expansion is not None else -1
        tiene_prev = self._pos_previa_expansion is not None
        tiene_fija = self._pos_escritorio_conocida is not None
        fija_x = self._pos_escritorio_conocida.x() if tiene_fija else 0
        fija_y = self._pos_escritorio_conocida.y() if tiene_fija else 0
        ancho_compacto = int(max(280, self._ancho_compacto))
        guardar_prev = (modo == "expandir") and (self._pos_previa_expansion is None)
        if modo == "plegar":
            self._pos_previa_expansion = None

        codigo_js = f"""
(function() {{
    const pidObjetivo = {pid_actual};
    const modo = {json.dumps(modo)};
    const anchoRef = {int(ancho_referencia)};
    const anchoCompacto = {ancho_compacto};
    const margen = (modo === "restaurar" && {"true" if tiene_fija else "false"}) ? 0 : 8;
    const servicioLocal = {json.dumps(servicio_local)};
    const rutaLocal = {json.dumps(RUTA_DBUS_GEOMETRIA)};
    const tienePrev = {"true" if tiene_prev else "false"};
    const guardarPrev = {"true" if guardar_prev else "false"};
    const prevX = {int(prev_x)};
    const prevY = {int(prev_y)};
    const tieneFija = {"true" if tiene_fija else "false"};
    const fijaX = {int(fija_x)};
    const fijaY = {int(fija_y)};

    function elegirMonitor(anclaX, anclaY, respaldo) {{
        const pantallas = workspace.screens || [];
        if (!pantallas.length) {{
            return respaldo;
        }}
        let mejor = null;
        let mejorDist = Infinity;
        for (let j = 0; j < pantallas.length; j++) {{
            const s = pantallas[j];
            const sg = s.geometry;
            if (!sg) {{
                continue;
            }}
            if (
                anclaX >= sg.x && anclaX < sg.x + sg.width &&
                anclaY >= sg.y && anclaY < sg.y + sg.height
            ) {{
                return s;
            }}
            const cx = Math.max(sg.x, Math.min(anclaX, sg.x + sg.width));
            const cy = Math.max(sg.y, Math.min(anclaY, sg.y + sg.height));
            const dx = anclaX - cx;
            const dy = anclaY - cy;
            const dist = dx * dx + dy * dy;
            if (dist < mejorDist) {{
                mejorDist = dist;
                mejor = s;
            }}
        }}
        return mejor || respaldo;
    }}

    const ventanas = workspace.windowList();
    for (let i = 0; i < ventanas.length; i++) {{
        const w = ventanas[i];
        if (!w || w.deleted || w.pid !== pidObjetivo) {{
            continue;
        }}
        if (w.dialog || w.modal || w.transient || w.popupWindow) {{
            continue;
        }}
        const capNorm = String(w.captionNormal || "");
        const cap = String(w.caption || "");
        if (capNorm !== "FDC-SKEMA" && cap !== "FDC-SKEMA") {{
            continue;
        }}
        const g = w.frameGeometry;
        const baseAnclaX = (modo === "restaurar" && tieneFija) ? fijaX : ((modo === "plegar" && tienePrev) ? prevX : g.x);
        const baseAnclaY = (modo === "restaurar" && tieneFija) ? fijaY : ((modo === "plegar" && tienePrev) ? prevY : g.y);
        const anchoAncla = Math.min(g.width, anchoCompacto);
        const anclaX = baseAnclaX + anchoAncla * 0.5;
        const anclaY = baseAnclaY + Math.min(g.height * 0.5, 36);
        const monitorElegido = elegirMonitor(anclaX, anclaY, w.output);
        let area = null;
        if (monitorElegido) {{
            try {{
                area = workspace.clientArea(KWin.PlacementArea, monitorElegido, workspace.currentDesktop);
            }} catch (_err) {{
                area = monitorElegido.geometry;
            }}
            if (!area || area.width <= 0 || area.height <= 0) {{
                area = monitorElegido.geometry;
            }}
        }} else {{
            area = workspace.clientArea(2, w);
        }}
        const anchoObjetivo = Math.min(Math.max(g.width, anchoRef), area.width - margen * 2);
        const alto = g.height;
        const minX = area.x + margen;
        const maxX = Math.max(minX, area.x + area.width - anchoObjetivo - margen);
        const minY = area.y + margen;
        const maxY = Math.max(minY, area.y + area.height - alto - margen);

        if (modo === "restaurar") {{
            const origenX = tieneFija ? fijaX : g.x;
            const origenY = tieneFija ? fijaY : g.y;
            const maxXRest = Math.max(minX, area.x + area.width - g.width - margen);
            const nx = Math.max(minX, Math.min(origenX, maxXRest));
            const ny = Math.max(minY, Math.min(origenY, maxY));
            if (Math.abs(nx - g.x) > 0.5 || Math.abs(ny - g.y) > 0.5) {{
                w.frameGeometry = {{ x: nx, y: ny, width: g.width, height: g.height }};
            }}
            if (!tieneFija && servicioLocal) {{
                callDBus(servicioLocal, rutaLocal, "", "sincronizar_posicion_real", Math.round(nx), Math.round(ny), 0);
            }}
        }} else if (modo === "expandir" || modo === "reencuadrar") {{
            const nx = Math.max(minX, Math.min(g.x, maxX));
            const ny = Math.max(minY, Math.min(g.y, maxY));
            if (Math.round(nx) !== Math.round(g.x) || Math.round(ny) !== Math.round(g.y)) {{
                if (modo === "expandir" && guardarPrev && servicioLocal) {{
                    const maxXComp = Math.max(minX, area.x + area.width - anchoCompacto - margen);
                    const prevCompX = Math.max(minX, Math.min(g.x, maxXComp));
                    callDBus(servicioLocal, rutaLocal, "", "guardar_posicion_previa", Math.round(prevCompX), Math.round(ny));
                }}
                w.frameGeometry = {{ x: nx, y: ny, width: g.width, height: g.height }};
                if (servicioLocal) {{
                    callDBus(servicioLocal, rutaLocal, "", "sincronizar_posicion_real", Math.round(nx), Math.round(ny), 0);
                }}
            }}
        }} else if (modo === "plegar" && tienePrev) {{
            const maxXPleg = Math.max(minX, area.x + area.width - g.width - margen);
            const nx = Math.max(minX, Math.min(prevX, maxXPleg));
            const ny = Math.max(minY, Math.min(prevY, maxY));
            w.frameGeometry = {{ x: nx, y: ny, width: g.width, height: g.height }};
            if (servicioLocal) {{
                callDBus(servicioLocal, rutaLocal, "", "sincronizar_posicion_real", Math.round(nx), Math.round(ny), 0);
            }}
        }}
        break;
    }}
}})();
"""
        ruta_js = obtener_ruta_socket_ipc("fdc-skema-kwin.js")
        nombre_plugin = f"fdc_skema_reencuadre_{uuid.uuid4().hex[:8]}"
        try:
            ruta_js.write_text(codigo_js, encoding="utf-8")
            try:
                os.chmod(ruta_js, 0o600)
            except OSError:
                pass
            resp = scripting.call("loadScript", str(ruta_js), nombre_plugin)
            if resp.type() == QDBusMessage.MessageType.ErrorMessage or not resp.arguments():
                return
            id_script = int(resp.arguments()[0])
            if id_script < 0:
                return
            ejecutor = QDBusInterface(
                SERVICIO_KWIN,
                f"/Scripting/Script{id_script}",
                INTERFAZ_KWIN_SCRIPT,
                bus,
            )
            if not ejecutor.isValid():
                ejecutor = QDBusInterface(SERVICIO_KWIN, f"/{id_script}", INTERFAZ_KWIN_SCRIPT, bus)
            if ejecutor.isValid():
                ejecutor.call("run")
            scripting.call("unloadScript", nombre_plugin)
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            if modo in ("expandir", "plegar"):
                self._sincronizar_vigilante_kwin_wayland(aplicar_posicion_ahora=False)
        except (OSError, ValueError, TypeError):
            return
        finally:
            try:
                if ruta_js.exists():
                    ruta_js.unlink()
            except OSError:
                pass

    # ------------------------------------------------------------------
    # Menú dinámico de ámbitos
    # ------------------------------------------------------------------
    def _actualizar_botones_ambitos(self) -> None:
        activos = self.gestor_ajustes.ambitos_activos
        etiqueta_negocio = self.gestor_ajustes.etiqueta_ambito_negocio
        self.boton_ambito_negocio.setText(etiqueta_negocio)
        self.boton_ambito_personal.setToolTip("Abrir Personal (Ctrl+Alt+1)")
        self.boton_ambito_negocio.setToolTip(f"Abrir {etiqueta_negocio} (Ctrl+Alt+2)")
        self.boton_ambito_personal.setVisible(activos in ("solo_personal", "personal_negocio"))
        self.boton_ambito_negocio.setVisible(activos in ("solo_negocio", "personal_negocio"))
        if hasattr(self, "panel_finanzas_widget") and self._modo_panel_lateral in ("ingreso", "gasto"):
            self.panel_finanzas_widget.configurar_modo(
                self._modo_panel_lateral, self._fecha_activa_obj
            )

    def _reconstruir_menu_paneles(self) -> None:
        self._actualizar_botones_ambitos()

    # ------------------------------------------------------------------
    # Navegación y vistas Días / Meses / Años
    # ------------------------------------------------------------------
    def _cambiar_vista(self, vista: str) -> None:
        self._vista_actual = vista
        self.boton_vista_dias.setChecked(vista == "dias")
        self.boton_vista_meses.setChecked(vista == "meses")
        self.boton_vista_anos.setChecked(vista == "anos")
        indice = {"dias": 0, "meses": 1, "anos": 2}[vista]
        self.pila_vistas.setCurrentIndex(indice)
        self._actualizar_titulo()
        if vista == "dias":
            self._pintar_dias()
        elif vista == "meses":
            self._pintar_meses()
        else:
            self._pintar_anos()

    def _actualizar_titulo(self) -> None:
        if self._vista_actual == "dias":
            self.etiqueta_mes.setText(f"{NOMBRES_MESES_ES[self._mes_visible - 1]} {self._anio_visible}")
        elif self._vista_actual == "meses":
            self.etiqueta_mes.setText(str(self._anio_visible))
        else:
            self.etiqueta_mes.setText(f"{self._anio_base_decada} – {self._anio_base_decada + 11}")
        obtener_gestor_idioma().aplicar_a_widget(self.etiqueta_mes)

    def _navegar_anterior(self) -> None:
        if self._vista_actual == "dias":
            if self._mes_visible == 1:
                self._mes_visible = 12
                self._anio_visible -= 1
            else:
                self._mes_visible -= 1
            self._pintar_dias()
        elif self._vista_actual == "meses":
            self._anio_visible -= 1
            self._pintar_meses()
        else:
            self._anio_base_decada -= 12
            self._pintar_anos()
        self._actualizar_titulo()

    def _navegar_siguiente(self) -> None:
        if self._vista_actual == "dias":
            if self._mes_visible == 12:
                self._mes_visible = 1
                self._anio_visible += 1
            else:
                self._mes_visible += 1
            self._pintar_dias()
        elif self._vista_actual == "meses":
            self._anio_visible += 1
            self._pintar_meses()
        else:
            self._anio_base_decada += 12
            self._pintar_anos()
        self._actualizar_titulo()

    def _ir_a_hoy(self) -> None:
        hoy = date.today()
        self._anio_visible = hoy.year
        self._mes_visible = hoy.month
        self._fecha_activa_obj = hoy
        self._fecha_activa = hoy.isoformat()
        self._cambiar_vista("dias")
        self.dia_cambiado.emit(self._fecha_activa)
        self._actualizar_resumen_dia()
        if self.panel_itinerario.isVisible():
            self._cargar_itinerario_dia()
        obtener_gestor_idioma().aplicar_a_widget(self)

    def _al_elegir_mes(self, mes: int) -> None:
        self._mes_visible = mes
        self._cambiar_vista("dias")
        self.enfocar_navegacion_teclado()

    def _al_elegir_anio(self, indice: int) -> None:
        self._anio_visible = self._anio_base_decada + indice
        self._cambiar_vista("meses")
        self.enfocar_navegacion_teclado()

    def enfocar_navegacion_teclado(self) -> None:
        if self._vista_actual == "dias":
            self.panel_vista_dias.setFocus(Qt.FocusReason.ShortcutFocusReason)
            self._pintar_dias()
        elif self._vista_actual == "meses":
            indice = max(0, min(11, self._mes_visible - 1))
            self._botones_meses[indice].setFocus(Qt.FocusReason.ShortcutFocusReason)
        else:
            indice = self._anio_visible - self._anio_base_decada
            if not (0 <= indice < len(self._botones_anos)):
                indice = 0
            self._botones_anos[indice].setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _seleccionar_fecha_teclado(
        self,
        nueva_fecha: date,
        abrir_itinerario: bool = False,
    ) -> None:
        self._fecha_activa_obj = nueva_fecha
        self._fecha_activa = nueva_fecha.isoformat()
        self._anio_visible = nueva_fecha.year
        self._mes_visible = nueva_fecha.month
        self._pintar_dias()
        self._actualizar_titulo()
        self._actualizar_resumen_dia()
        self.dia_cambiado.emit(self._fecha_activa)
        if abrir_itinerario:
            self._mostrar_itinerario_lateral()
            self.ed_rapido_titulo.setFocus(Qt.FocusReason.ShortcutFocusReason)
        elif self.panel_itinerario.isVisible():
            self._cargar_itinerario_dia()

    def _desplazar_mes_teclado(self, delta_meses: int) -> None:
        total_meses = (self._anio_visible * 12 + (self._mes_visible - 1)) + delta_meses
        nuevo_anio, nuevo_mes_cero = divmod(total_meses, 12)
        nuevo_mes = nuevo_mes_cero + 1
        ultimo_dia = calendar.monthrange(nuevo_anio, nuevo_mes)[1]
        dia_destino = min(self._fecha_activa_obj.day, ultimo_dia)
        self._seleccionar_fecha_teclado(date(nuevo_anio, nuevo_mes, dia_destino))

    def _al_pulsar_dia(self, fecha: date) -> None:
        self._fecha_activa_obj = fecha
        self._fecha_activa = fecha.isoformat()
        if fecha.month != self._mes_visible or fecha.year != self._anio_visible:
            self._anio_visible = fecha.year
            self._mes_visible = fecha.month
        self._pintar_dias()
        self._actualizar_titulo()
        self._actualizar_resumen_dia()
        self.dia_cambiado.emit(self._fecha_activa)
        self._mostrar_itinerario_lateral()

    def _pintar_dias(self) -> None:
        hoy = date.today()
        indicadores: dict[int, IndicadorDiaMes] = {}
        try:
            indicadores = self.servicio_agenda.obtener_indicadores_mes(
                self._anio_visible, self._mes_visible
            )
        except ErrorBovedaBloqueada:
            indicadores = {}

        calendario = calendar.Calendar(firstweekday=6)  # Domingo primero (dom..sáb)
        semanas = calendario.monthdatescalendar(self._anio_visible, self._mes_visible)
        fechas = [dia for semana in semanas for dia in semana]
        while len(fechas) < 42:
            ultima = fechas[-1]
            fechas.append(date.fromordinal(ultima.toordinal() + 1))

        paleta = self._paleta_actual()
        tiene_foco = self.panel_vista_dias.hasFocus()
        for celda, fecha in zip(self._celdas_dias, fechas[:42]):
            en_mes = fecha.month == self._mes_visible and fecha.year == self._anio_visible
            celda.configurar(
                fecha=fecha,
                en_mes_actual=en_mes,
                es_hoy=fecha == hoy,
                seleccionada=fecha == self._fecha_activa_obj,
                indicador=indicadores.get(fecha.day) if en_mes else None,
                paleta=paleta,
                foco_teclado=tiene_foco,
            )

    def _pintar_meses(self) -> None:
        for idx, boton in enumerate(self._botones_meses, start=1):
            boton.setChecked(idx == self._mes_visible and self._anio_visible == self._fecha_activa_obj.year)

    def _pintar_anos(self) -> None:
        for idx, boton in enumerate(self._botones_anos):
            anio = self._anio_base_decada + idx
            boton.setText(str(anio))
            boton.setChecked(anio == self._anio_visible)

    def _actualizar_resumen_dia(self) -> None:
        try:
            resumen = self.servicio_agenda.obtener_resumen_dia(self._fecha_activa_obj)
            n_ev = len(resumen.eventos)
            n_comp = len(resumen.compromisos)
            if n_ev == 0 and n_comp == 0:
                self.resumen.setText(f"{self._fecha_activa_obj.strftime('%d/%m')} · Sin pendientes")
            else:
                self.resumen.setText(
                    f"{self._fecha_activa_obj.strftime('%d/%m')} · {n_ev} act. · {n_comp} fin."
                )
        except ErrorBovedaBloqueada:
            self.resumen.setText("Bóveda bloqueada")

    # ------------------------------------------------------------------
    # Itinerario lateral de altura estrictamente fija + acordeón en línea
    # ------------------------------------------------------------------
    def _limpiar_horario(self) -> None:
        while self.diseno_horario.count():
            elemento = self.diseno_horario.takeAt(0)
            widget = elemento.widget()
            if widget is not None:
                widget.deleteLater()

    def _mostrar_itinerario_lateral(self) -> None:
        estaba_oculto = not self.panel_itinerario.isVisible()
        if estaba_oculto:
            self._alto_bloqueado = self.height()
            self._ancho_compacto = self.width()

        if self._alto_bloqueado is None:
            self._alto_bloqueado = self.height()

        area = self._area_pantalla_activa()
        ancho_deseado = max(self.width(), self.gestor_ajustes.ancho_widget_expandido)
        nuevo_x, nuevo_y, ancho_objetivo = calcular_geometria_en_pantalla(
            self.x(),
            self.y(),
            ancho_deseado,
            self._alto_bloqueado,
            area,
        )

        self._bloqueando_geometria = True
        try:
            self.setMinimumHeight(self._alto_bloqueado)
            self.setMaximumHeight(self._alto_bloqueado)
            self.panel_itinerario.setVisible(True)
            if not self._es_wayland() and (
                nuevo_x != self.x() or nuevo_y != self.y()
            ):
                if estaba_oculto and self._pos_previa_expansion is None:
                    self._pos_previa_expansion = QPoint(self.x(), self.y())
                self.move(nuevo_x, nuevo_y)
                self._pos_escritorio_conocida = QPoint(nuevo_x, nuevo_y)
            if estaba_oculto:
                self.resize(ancho_objetivo, self._alto_bloqueado)
                tamanos = self.gestor_ajustes.obtener_tamanos_divisor("widget_calendario_itinerario")
                if tamanos:
                    self.divisor_cuerpo.setSizes(tamanos)
                else:
                    izq = max(280, min(self._ancho_compacto, ancho_objetivo - 260))
                    self.divisor_cuerpo.setSizes([izq, max(240, ancho_objetivo - izq)])
        finally:
            self._bloqueando_geometria = False

        self._cargar_itinerario_dia()
        obtener_gestor_idioma().aplicar_a_widget(self)
        if QGuiApplication.platformName() == "wayland":
            QTimer.singleShot(
                25,
                lambda a=ancho_objetivo: self._ajustar_en_kwin_wayland("expandir", a),
            )
            QTimer.singleShot(
                120,
                lambda a=ancho_objetivo: self._ajustar_en_kwin_wayland("expandir", a),
            )

    def _al_cambiar_tipo_rapido(self) -> None:
        tipo = str(self.cmb_rapido_tipo.currentData() or "tarea")
        if tipo not in ("ingreso", "gasto"):
            return
        self.cmb_rapido_tipo.blockSignals(True)
        self.cmb_rapido_tipo.setCurrentIndex(0)
        self.cmb_rapido_tipo.blockSignals(False)
        self._cambiar_modo_panel_lateral(tipo)

    def _cambiar_modo_panel_lateral(self, modo: str) -> None:
        modo_norm = modo if modo in ("itinerario", "ingreso", "gasto") else "itinerario"
        self._modo_panel_lateral = modo_norm
        self.btn_modo_itinerario.setChecked(modo_norm == "itinerario")
        self.btn_modo_ingreso.setChecked(modo_norm == "ingreso")
        self.btn_modo_egreso.setChecked(modo_norm == "gasto")
        fecha_txt = self._fecha_activa_obj.strftime("%d/%m/%Y")
        if modo_norm == "itinerario":
            self.pila_panel_lateral.setCurrentIndex(0)
            self.etiqueta_itinerario.setText(f"Itinerario · {fecha_txt}")
            self._cargar_itinerario_dia()
        else:
            self.pila_panel_lateral.setCurrentIndex(1)
            prefijo = "Ingreso" if modo_norm == "ingreso" else "Egreso"
            self.etiqueta_itinerario.setText(f"{prefijo} · {fecha_txt}")
            self.panel_finanzas_widget.configurar_modo(modo_norm, self._fecha_activa_obj)
            self.panel_finanzas_widget.enfocar_entrada()

    def _abrir_dialogo_completar_incompleto(self, id_registro: int) -> None:
        dialogo = DialogoCompletarRegistroIncompleto(
            self.servicio_finanzas,
            id_registro=id_registro,
            gestor_ajustes=self.gestor_ajustes,
            parent=self,
        )
        if dialogo.exec() == DialogoCompletarRegistroIncompleto.DialogCode.Accepted:
            self._notificar_cambio_agenda()

    def _cargar_itinerario_dia(self) -> None:
        if self._modo_panel_lateral in ("ingreso", "gasto"):
            prefijo = "Ingreso" if self._modo_panel_lateral == "ingreso" else "Egreso"
            self.etiqueta_itinerario.setText(
                f"{prefijo} · {self._fecha_activa_obj.strftime('%d/%m/%Y')}"
            )
            self.panel_finanzas_widget.configurar_modo(
                self._modo_panel_lateral, self._fecha_activa_obj
            )
            return
        self.etiqueta_itinerario.setText(f"Itinerario · {self._fecha_activa_obj.strftime('%d/%m/%Y')}")
        self._limpiar_horario()

        try:
            resumen = self.servicio_agenda.obtener_resumen_dia(self._fecha_activa_obj)
        except ErrorBovedaBloqueada:
            self.diseno_horario.addWidget(QLabel("Desbloquea la bóveda para ver la agenda."))
            self.diseno_horario.addStretch(1)
            return

        # Bloque superior: compromisos financieros y fechas sin hora
        eventos_todo_dia = [e for e in resumen.eventos if not e.hora_inicio]
        if resumen.compromisos or eventos_todo_dia:
            bloque_sup = QFrame()
            bloque_sup.setObjectName("bloqueCompromisos")
            lay_sup = QVBoxLayout(bloque_sup)
            lay_sup.setContentsMargins(6, 5, 6, 5)
            lay_sup.setSpacing(3)
            lay_sup.addWidget(QLabel("Todo el día y vencimientos"))
            for comp in resumen.compromisos:
                lay_sup.addWidget(self._construir_item_compromiso_itinerario(comp))
            for evento in eventos_todo_dia:
                lay_sup.addWidget(self._construir_item_acordeon(evento))
            self.diseno_horario.addWidget(bloque_sup)

        # Franjas horarias según rango configurado
        por_hora: dict[str, list[EventoAgenda]] = {}
        for evento in resumen.eventos:
            if not evento.hora_inicio:
                continue
            clave_hora = evento.hora_inicio[:2]
            por_hora.setdefault(clave_hora, []).append(evento)

        inicio, fin = self.gestor_ajustes.rango_itinerario
        for hora in range(inicio, fin + 1):
            clave = f"{hora:02d}"
            bloque = QFrame()
            bloque.setObjectName("bloqueHora")
            lay_bloque = QVBoxLayout(bloque)
            lay_bloque.setContentsMargins(6, 4, 6, 4)
            lay_bloque.setSpacing(3)
            etiqueta_hora = QLabel(f"{clave}:00")
            etiqueta_hora.setStyleSheet("font-size: 11px; font-weight: 600;")
            lay_bloque.addWidget(etiqueta_hora)
            for evento in por_hora.get(clave, []):
                lay_bloque.addWidget(self._construir_item_acordeon(evento))
            self.diseno_horario.addWidget(bloque)

        self.diseno_horario.addStretch(1)
        obtener_gestor_idioma().aplicar_a_widget(self)

    def _construir_item_compromiso_itinerario(self, comp: CompromisoFinancieroDia) -> QWidget:
        if comp.origen == "registro_incompleto":
            texto_btn = "✓ Completar cuenta"
        elif comp.origen == "movimiento_pendiente":
            texto_btn = "✓ Liquidar"
        else:
            texto_btn = "✓ Listo"
        barra_hover = BarraAccionesHoverAgenda(
            completado=False,
            texto_completar=texto_btn,
        )
        contenedor = _ContenedorItemItinerario(barra_hover)
        lay = QVBoxLayout(contenedor)
        lay.setContentsMargins(3, 2, 3, 2)
        lay.setSpacing(2)

        estado_txt = " (Vencido)" if comp.vencido else ""
        monto_txt = formatear_monto_contable(comp.monto, self.gestor_ajustes.decimales_monto)
        etiqueta_comp = QLabel(
            f"• {comp.concepto}: {monto_txt} {comp.codigo_moneda}{estado_txt}"
        )
        etiqueta_comp.setWordWrap(True)
        lay.addWidget(etiqueta_comp)
        lay.addWidget(barra_hover)

        barra_hover.completar_solicitado.connect(
            lambda c=comp: self._completar_compromiso_itinerario(c)
        )
        barra_hover.posponer_solicitado.connect(
            lambda c=comp: self._posponer_compromiso_itinerario(c)
        )
        barra_hover.eliminar_solicitado.connect(
            lambda c=comp: self._eliminar_compromiso_itinerario(c)
        )
        return contenedor

    def _construir_item_acordeon(self, evento: EventoAgenda) -> QWidget:
        barra_hover = BarraAccionesHoverAgenda(completado=evento.completado)
        contenedor = _ContenedorItemItinerario(barra_hover)
        lay = QVBoxLayout(contenedor)
        lay.setContentsMargins(2, 1, 2, 1)
        lay.setSpacing(2)

        fila = QHBoxLayout()
        fila.setSpacing(4)
        if evento.tipo_registro == "tarea":
            casilla = QCheckBox()
            casilla.setChecked(evento.completado)
            casilla.toggled.connect(
                lambda estado, id_ev=evento.id: self._alternar_completado(id_ev, estado)
            )
            fila.addWidget(casilla)

        prefijo_hora = f"{evento.hora_inicio} · " if evento.hora_inicio else ""
        prefijo_ok = "✓ " if evento.completado and evento.tipo_registro != "tarea" else ""
        boton = QPushButton(
            f"{prefijo_ok}{prefijo_hora}{evento.tipo_registro.capitalize()}: {evento.titulo}"
        )
        boton.setObjectName("botonAcordeon")
        boton.setCheckable(True)
        if evento.completado:
            fuente_btn = boton.font()
            fuente_btn.setStrikeOut(True)
            boton.setFont(fuente_btn)
        fila.addWidget(boton, 1)
        lay.addLayout(fila)
        lay.addWidget(barra_hover)

        barra_hover.completar_solicitado.connect(
            lambda id_ev=evento.id, nuevo=not evento.completado: self._alternar_completado(
                id_ev, nuevo
            )
        )
        barra_hover.posponer_solicitado.connect(
            lambda ev=evento: self._posponer_evento_itinerario(ev)
        )
        barra_hover.eliminar_solicitado.connect(
            lambda id_ev=evento.id: self._eliminar_evento_inline(id_ev)
        )

        detalle = QFrame()
        detalle.setObjectName("detalleAcordeon")
        detalle.setVisible(False)
        lay_det = QVBoxLayout(detalle)
        lay_det.setContentsMargins(6, 4, 6, 4)
        lay_det.setSpacing(3)

        fila_h = QHBoxLayout()
        ed_ini = QLineEdit(evento.hora_inicio)
        ed_ini.setPlaceholderText("HH:MM")
        ed_fin = QLineEdit(evento.hora_fin)
        ed_fin.setPlaceholderText("HH:MM")
        fila_h.addWidget(QLabel("Hora:"))
        fila_h.addWidget(ed_ini)
        fila_h.addWidget(QLabel("–"))
        fila_h.addWidget(ed_fin)
        lay_det.addLayout(fila_h)

        ed_notas = QPlainTextEdit(evento.notas)
        ed_notas.setMaximumHeight(54)
        lay_det.addWidget(ed_notas)

        fila_acc = QHBoxLayout()
        btn_guardar = QPushButton("Guardar")
        btn_eliminar = QPushButton("Eliminar")
        btn_guardar.clicked.connect(
            lambda _ok=False, ev=evento, hi=ed_ini, hf=ed_fin, nt=ed_notas: self._guardar_edicion_inline(
                ev, hi.text(), hf.text(), nt.toPlainText()
            )
        )
        btn_eliminar.clicked.connect(
            lambda _ok=False, id_ev=evento.id: self._eliminar_evento_inline(id_ev)
        )
        fila_acc.addStretch(1)
        fila_acc.addWidget(btn_eliminar)
        fila_acc.addWidget(btn_guardar)
        lay_det.addLayout(fila_acc)

        boton.toggled.connect(detalle.setVisible)
        lay.addWidget(detalle)
        return contenedor

    def _notificar_cambio_agenda(self) -> None:
        self._pintar_dias()
        self._actualizar_resumen_dia()
        self._cargar_itinerario_dia()
        self.agenda_modificada.emit()

    def _crear_entrada_rapida(self) -> None:
        titulo = self.ed_rapido_titulo.text().strip()
        if not titulo:
            return
        tipo = str(self.cmb_rapido_tipo.currentData() or "tarea")
        try:
            self.servicio_agenda.agregar_evento(
                titulo=titulo,
                fecha_inicio=self._fecha_activa_obj,
                hora_inicio=self.ed_rapido_inicio.text().strip(),
                hora_fin=self.ed_rapido_fin.text().strip(),
                ambito="personal",
                tipo_registro=tipo,
            )
        except (ValueError, ErrorBovedaBloqueada):
            return
        self.ed_rapido_titulo.clear()
        self.ed_rapido_inicio.clear()
        self.ed_rapido_fin.clear()
        self._notificar_cambio_agenda()

    def _alternar_completado(self, id_evento: int, completado: bool) -> None:
        try:
            self.servicio_agenda.cambiar_estado_evento(id_evento, completado)
            self._notificar_cambio_agenda()
        except ErrorBovedaBloqueada:
            return

    def _posponer_evento_itinerario(self, evento: EventoAgenda) -> None:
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
            self._notificar_cambio_agenda()
        except (ValueError, ErrorBovedaBloqueada):
            return

    def _completar_compromiso_itinerario(self, comp: CompromisoFinancieroDia) -> None:
        if comp.origen == "registro_incompleto":
            self._abrir_dialogo_completar_incompleto(comp.id_referencia)
            return
        try:
            self.servicio_agenda.completar_compromiso_dia(comp, self._fecha_activa_obj)
            self._notificar_cambio_agenda()
        except (ValueError, ErrorBovedaBloqueada):
            return

    def _posponer_compromiso_itinerario(self, comp: CompromisoFinancieroDia) -> None:
        dialogo = DialogoPosponerActividad(
            titulo_actividad=comp.concepto,
            fecha_actual=self._fecha_activa_obj,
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
                fecha_actual=self._fecha_activa_obj,
            )
            self._notificar_cambio_agenda()
        except (ValueError, ErrorBovedaBloqueada):
            return

    def _eliminar_compromiso_itinerario(self, comp: CompromisoFinancieroDia) -> None:
        try:
            self.servicio_agenda.eliminar_compromiso_dia(
                comp,
                fecha_actual=self._fecha_activa_obj,
            )
            self._notificar_cambio_agenda()
        except (ValueError, ErrorBovedaBloqueada):
            return

    def _guardar_edicion_inline(
        self,
        evento: EventoAgenda,
        hora_inicio: str,
        hora_fin: str,
        notas: str,
    ) -> None:
        try:
            self.servicio_agenda.editar_evento(
                id_evento=evento.id,
                titulo=evento.titulo,
                fecha_inicio=evento.fecha_inicio,
                hora_inicio=hora_inicio,
                fecha_fin=evento.fecha_fin,
                hora_fin=hora_fin,
                ambito=evento.ambito,
                minutos_aviso=evento.minutos_aviso,
                notas=notas,
                tipo_registro=evento.tipo_registro,
            )
            self._notificar_cambio_agenda()
        except (ValueError, ErrorBovedaBloqueada):
            return

    def _eliminar_evento_inline(self, id_evento: int) -> None:
        try:
            self.servicio_agenda.eliminar_evento(id_evento)
            self._notificar_cambio_agenda()
        except ErrorBovedaBloqueada:
            return

    def alternar_itinerario(self) -> None:
        if not self.panel_itinerario.isVisible():
            self._mostrar_itinerario_lateral()
            return
        alto_actual = self._alto_bloqueado if self._alto_bloqueado is not None else self.height()
        self._bloqueando_geometria = True
        try:
            self.panel_itinerario.setVisible(False)
            self.setMinimumHeight(240)
            self.setMaximumHeight(16777215)
            self.resize(self._ancho_compacto, alto_actual)
            if not self._es_wayland():
                if self._pos_previa_expansion is not None:
                    area = self._area_pantalla_para_punto(self._pos_previa_expansion)
                    px, py, _ = calcular_geometria_en_pantalla(
                        self._pos_previa_expansion.x(),
                        self._pos_previa_expansion.y(),
                        self._ancho_compacto,
                        alto_actual,
                        area,
                    )
                    self.move(px, py)
                    self._pos_escritorio_conocida = QPoint(px, py)
                    self._pos_previa_expansion = None
                    self.gestor_ajustes.guardar_geometria_widget(
                        self._ancho_compacto, alto_actual, px, py
                    )
            else:
                QTimer.singleShot(
                    20,
                    lambda a=self._ancho_compacto: self._ajustar_en_kwin_wayland("plegar", a),
                )
        finally:
            self._bloqueando_geometria = False
        if self.isVisible():
            self.enfocar_navegacion_teclado()

    def replegar(self) -> None:
        if self.gestor_ajustes.modo_oculto:
            self.ocultar_conservando_posicion()
            return
        if self.panel_itinerario.isVisible():
            self.alternar_itinerario()
        self.mostrar_en_posicion_fija()

    def establecer_estado_actualizacion(
        self, info: InfoActualizacionDisponible | None
    ) -> None:
        """Muestra la barra de actualización si y solo si Internet está activo y hay nueva versión."""
        if not self.gestor_ajustes.permiso_internet:
            self.barra_actualizacion.establecer_actualizacion(None)
            return
        self.barra_actualizacion.establecer_actualizacion(
            info, self.gestor_ajustes.version_actualizacion_descartada
        )

    # ------------------------------------------------------------------
    # Capas de escritorio: pegado al fondo vs primer plano (Ctrl+Alt+S/F)
    # ------------------------------------------------------------------
    @property
    def en_primer_plano(self) -> bool:
        return self._en_primer_plano

    def _alternar_capa_escritorio(self) -> None:
        if self._en_primer_plano:
            self.solicitar_fondo.emit()
        else:
            self.solicitar_frente.emit()

    def _ejecutar_script_kwin(self, codigo_js: str, prefijo_nombre: str) -> None:
        if QGuiApplication.platformName() != "wayland":
            return
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return
        scripting = QDBusInterface(SERVICIO_KWIN, RUTA_KWIN_SCRIPTING, INTERFAZ_KWIN_SCRIPTING, bus)
        if not scripting.isValid():
            return

        ruta_js = obtener_ruta_socket_ipc(f"fdc-skema-{prefijo_nombre}.js")
        nombre_plugin = f"fdc_skema_{prefijo_nombre}_{uuid.uuid4().hex[:8]}"
        try:
            ruta_js.write_text(codigo_js, encoding="utf-8")
            try:
                os.chmod(ruta_js, 0o600)
            except OSError:
                pass
            resp = scripting.call("loadScript", str(ruta_js), nombre_plugin)
            if resp.type() == QDBusMessage.MessageType.ErrorMessage or not resp.arguments():
                return
            id_script = int(resp.arguments()[0])
            if id_script < 0:
                return
            ejecutor = QDBusInterface(
                SERVICIO_KWIN,
                f"/Scripting/Script{id_script}",
                INTERFAZ_KWIN_SCRIPT,
                bus,
            )
            if not ejecutor.isValid():
                ejecutor = QDBusInterface(SERVICIO_KWIN, f"/{id_script}", INTERFAZ_KWIN_SCRIPT, bus)
            if ejecutor.isValid():
                ejecutor.call("run")
            scripting.call("unloadScript", nombre_plugin)
        except (OSError, ValueError, TypeError):
            return
        finally:
            try:
                if ruta_js.exists():
                    ruta_js.unlink()
            except OSError:
                pass

    def activar_espacio_en_kwin_wayland(self) -> None:
        if QGuiApplication.platformName() != "wayland":
            return
        pid_actual = os.getpid()
        codigo_js = f"""
(function() {{
    const pidObjetivo = {pid_actual};
    const pila = workspace.stackingOrder ? workspace.stackingOrder : workspace.windowList();
    for (let i = 0; i < pila.length; i++) {{
        const w = pila[i];
        const titulo = String(w.caption || "");
        if (w.pid === pidObjetivo && (titulo.indexOf("Espacio de trabajo") !== -1 || titulo.indexOf("Workspace") !== -1)) {{
            w.minimized = false;
            w.keepBelow = false;
            w.keepAbove = true;
            if (workspace.raiseWindow) {{
                workspace.raiseWindow(w);
            }}
            workspace.activeWindow = w;
            w.keepAbove = false;
            break;
        }}
    }}
}})();
"""
        self._ejecutar_script_kwin(codigo_js, "espacio-kwin")

    def _aplicar_capa_kwin_wayland(self, primer_plano: bool) -> None:
        if not self._es_wayland():
            return
        pid_actual = os.getpid()
        activo_js = "true" if primer_plano else "false"
        codigo_js = f"""
(function() {{
    const pidObjetivo = {pid_actual};
    const primerPlano = {activo_js};
    const pila = workspace.stackingOrder ? workspace.stackingOrder : workspace.windowList();
    let widget = null;
    let espacio = null;
    let respaldoActiva = null;
    for (let i = 0; i < pila.length; i++) {{
        const w = pila[i];
        if (!w || w.deleted) {{
            continue;
        }}
        const titulo = String(w.caption || "");
        const tituloNorm = String(w.captionNormal || "");
        const esDialogo = Boolean(w.dialog || w.modal || w.transient || w.popupWindow);
        if (w.pid === pidObjetivo && !esDialogo && (tituloNorm === "FDC-SKEMA" || titulo === "FDC-SKEMA")) {{
            widget = w;
        }} else if (w.pid === pidObjetivo && (titulo.indexOf("Espacio de trabajo") !== -1 || titulo.indexOf("Workspace") !== -1)) {{
            espacio = w;
        }} else if (w.normalWindow && !w.minimized && w.pid !== pidObjetivo) {{
            respaldoActiva = w;
        }}
    }}
    if (!widget) {{
        return;
    }}
    widget.skipTaskbar = true;
    widget.skipPager = true;
    widget.skipSwitcher = true;
    widget.onAllDesktops = true;
    if (primerPlano) {{
        widget.minimized = false;
        widget.keepBelow = false;
        widget.keepAbove = true;
        if (espacio && !espacio.minimized) {{
            espacio.keepBelow = false;
            espacio.keepAbove = true;
            workspace.activeWindow = espacio;
        }} else {{
            workspace.activeWindow = widget;
        }}
    }} else {{
        widget.keepAbove = false;
        widget.keepBelow = true;
        if (espacio) {{
            espacio.keepAbove = false;
        }}
        const activa = workspace.activeWindow;
        if ((activa === widget || (espacio && activa === espacio)) && respaldoActiva) {{
            workspace.activeWindow = respaldoActiva;
        }}
    }}
}})();
"""
        self._ejecutar_script_kwin(codigo_js, "capa-kwin")

    def establecer_modo_primer_plano(self, activo: bool) -> None:
        self._en_primer_plano = bool(activo)
        self.boton_capa.setText("⬇" if self._en_primer_plano else "⬆")
        self.boton_capa.setToolTip(
            "Enviar al fondo del escritorio (Ctrl+Alt+F)"
            if self._en_primer_plano
            else "Traer encima de las aplicaciones (Ctrl+Alt+S)"
        )

        if self._es_wayland():
            self._sincronizar_vigilante_kwin_wayland(aplicar_posicion_ahora=False)
            if self._en_primer_plano:
                if not self.isVisible():
                    self.mostrar_en_posicion_fija()
                self.raise_()
                self.activateWindow()
                self.enfocar_navegacion_teclado()
            QTimer.singleShot(
                20,
                lambda p=self._en_primer_plano: self._aplicar_capa_kwin_wayland(p),
            )
            return

        # X11 / offscreen: alterna banderas conservando geometría y posición conocida
        geometria = QRect(self.geometry())
        if self._pos_escritorio_conocida is not None:
            geometria.moveTopLeft(self._pos_escritorio_conocida)
        estaba_visible = self.isVisible()
        self._bloqueando_geometria = True
        try:
            banderas = Qt.WindowType.FramelessWindowHint
            if self._en_primer_plano:
                banderas |= Qt.WindowType.WindowStaysOnTopHint
            else:
                banderas |= Qt.WindowType.WindowStaysOnBottomHint
            self.setWindowFlags(banderas)
            self.setGeometry(geometria)
            if estaba_visible or self._en_primer_plano:
                self.show()
                self.move(geometria.topLeft())
            if self._en_primer_plano:
                self.raise_()
                self.activateWindow()
                self.enfocar_navegacion_teclado()
            else:
                self.lower()
        finally:
            self._bloqueando_geometria = False

    def _primer_boton_ambito_visible(self) -> QPushButton | None:
        for boton in (self.boton_ambito_personal, self.boton_ambito_negocio):
            if not boton.isHidden():
                return boton
        return None

    def _pestana_vista_activa(self) -> QPushButton:
        if self._vista_actual == "meses":
            return self.boton_vista_meses
        if self._vista_actual == "anos":
            return self.boton_vista_anos
        return self.boton_vista_dias

    def _navegar_tecla_panel_dias(self, tecla: int, con_alt: bool) -> bool:
        """Gestiona navegación con teclado dentro de la cuadrícula mensual de días."""
        if con_alt:
            if tecla == Qt.Key.Key_Up:
                self.boton_vista_dias.setFocus(Qt.FocusReason.ShortcutFocusReason)
                return True
            if tecla == Qt.Key.Key_Down:
                btn = self._primer_boton_ambito_visible()
                if btn is not None:
                    btn.setFocus(Qt.FocusReason.ShortcutFocusReason)
                    return True
            if tecla == Qt.Key.Key_Right and self.panel_itinerario.isVisible():
                self.ed_rapido_titulo.setFocus(Qt.FocusReason.ShortcutFocusReason)
                return True
            return False

        desplazamientos_dias = {
            Qt.Key.Key_Left: -1,
            Qt.Key.Key_Right: 1,
            Qt.Key.Key_Up: -7,
            Qt.Key.Key_Down: 7,
        }
        if tecla in desplazamientos_dias:
            self._seleccionar_fecha_teclado(
                self._fecha_activa_obj + timedelta(days=desplazamientos_dias[tecla])
            )
            return True
        if tecla in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self._desplazar_mes_teclado(-1 if tecla == Qt.Key.Key_PageUp else 1)
            return True
        if tecla == Qt.Key.Key_Home:
            self._ir_a_hoy()
            self.enfocar_navegacion_teclado()
            return True
        if tecla in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._seleccionar_fecha_teclado(self._fecha_activa_obj, abrir_itinerario=True)
            return True
        if tecla == Qt.Key.Key_Backspace:
            self.boton_vista_dias.setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        return False

    def _navegar_tecla_pestanas(self, objeto: QWidget, tecla: int) -> bool:
        """Gestiona navegación con flechas en las pestañas Días | Meses | Años."""
        pestanas = (
            ("dias", self.boton_vista_dias),
            ("meses", self.boton_vista_meses),
            ("anos", self.boton_vista_anos),
        )
        botones_pestanas = [b for _, b in pestanas]
        idx = botones_pestanas.index(objeto)
        if tecla in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            paso = -1 if tecla == Qt.Key.Key_Left else 1
            clave, boton = pestanas[(idx + paso) % len(pestanas)]
            self._cambiar_vista(clave)
            boton.setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        if tecla in (Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.enfocar_navegacion_teclado()
            return True
        if tecla == Qt.Key.Key_Up:
            self.boton_hoy.setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        return False

    def _navegar_tecla_cabecera(self, objeto: QWidget, tecla: int) -> bool:
        """Gestiona navegación con flechas en la barra superior de acciones."""
        cabecera = [
            self.boton_anterior,
            self.boton_hoy,
            self.boton_siguiente,
            self.boton_capa,
            self.boton_itinerario,
            self.boton_configuracion,
        ]
        idx = cabecera.index(objeto)
        if tecla in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            paso = -1 if tecla == Qt.Key.Key_Left else 1
            cabecera[(idx + paso) % len(cabecera)].setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        if tecla == Qt.Key.Key_Down:
            self._pestana_vista_activa().setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        return False

    def _navegar_tecla_cuadricula_doce(
        self,
        botones: list[QPushButton],
        idx: int,
        tecla: int,
        boton_superior: QWidget,
        retroceder_pagina: object,
        avanzar_pagina: object,
        activar_indice: object,
    ) -> bool:
        """Navega cuadrículas 4×3 compartidas por las vistas Meses y Años."""
        if tecla == Qt.Key.Key_Left:
            if idx > 0:
                botones[idx - 1].setFocus(Qt.FocusReason.ShortcutFocusReason)
            else:
                retroceder_pagina()
                botones[11].setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        if tecla == Qt.Key.Key_Right:
            if idx < 11:
                botones[idx + 1].setFocus(Qt.FocusReason.ShortcutFocusReason)
            else:
                avanzar_pagina()
                botones[0].setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        if tecla == Qt.Key.Key_Up:
            destino = boton_superior if idx < 3 else botones[idx - 3]
            destino.setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        if tecla == Qt.Key.Key_Down:
            destino = self._primer_boton_ambito_visible() if idx > 8 else botones[idx + 3]
            if destino is not None:
                destino.setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        if tecla in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            activar_indice(idx)
            return True
        return False

    def _retroceder_pagina_meses(self) -> None:
        self._anio_visible -= 1
        self._actualizar_titulo()
        self._pintar_meses()

    def _avanzar_pagina_meses(self) -> None:
        self._anio_visible += 1
        self._actualizar_titulo()
        self._pintar_meses()

    def _retroceder_pagina_anos(self) -> None:
        self._anio_base_decada -= 12
        self._actualizar_titulo()
        self._pintar_anos()

    def _avanzar_pagina_anos(self) -> None:
        self._anio_base_decada += 12
        self._actualizar_titulo()
        self._pintar_anos()

    def _navegar_tecla_ambitos(self, objeto: QWidget, tecla: int) -> bool:
        """Gestiona navegación con teclado sobre los botones Personal / Negocio."""
        ambitos_visibles = [
            b for b in (self.boton_ambito_personal, self.boton_ambito_negocio) if not b.isHidden()
        ]
        idx = ambitos_visibles.index(objeto)
        if tecla == Qt.Key.Key_Left and idx > 0:
            ambitos_visibles[idx - 1].setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        if tecla == Qt.Key.Key_Right:
            if idx + 1 < len(ambitos_visibles):
                ambitos_visibles[idx + 1].setFocus(Qt.FocusReason.ShortcutFocusReason)
                return True
            if self.panel_itinerario.isVisible():
                self.ed_rapido_titulo.setFocus(Qt.FocusReason.ShortcutFocusReason)
                return True
        if tecla == Qt.Key.Key_Up:
            self.enfocar_navegacion_teclado()
            return True
        if tecla in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            objeto.click()
            return True
        return False

    def _navegar_tecla_itinerario(self, objeto: QWidget, tecla: int) -> bool:
        """Gestiona navegación con teclado en la captura rápida y acordeones del itinerario."""
        acordeones = [
            b
            for b in self.contenido_horario.findChildren(QPushButton)
            if b.objectName() == "botonAcordeon" and not b.isHidden()
        ]
        if objeto is self.ed_rapido_titulo and tecla == Qt.Key.Key_Down:
            self.ed_rapido_inicio.setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        if objeto in (self.ed_rapido_inicio, self.ed_rapido_fin, self.boton_rapido_agregar):
            if tecla == Qt.Key.Key_Up:
                self.ed_rapido_titulo.setFocus(Qt.FocusReason.ShortcutFocusReason)
                return True
            if tecla == Qt.Key.Key_Down and acordeones:
                acordeones[0].setFocus(Qt.FocusReason.ShortcutFocusReason)
                self.area_horaria.ensureWidgetVisible(acordeones[0])
                return True
            return False
        if objeto not in acordeones:
            return False
        idx = acordeones.index(objeto)
        if tecla == Qt.Key.Key_Up:
            if idx > 0:
                destino = acordeones[idx - 1]
                destino.setFocus(Qt.FocusReason.ShortcutFocusReason)
                self.area_horaria.ensureWidgetVisible(destino)
            else:
                self.ed_rapido_titulo.setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        if tecla == Qt.Key.Key_Down and idx + 1 < len(acordeones):
            destino = acordeones[idx + 1]
            destino.setFocus(Qt.FocusReason.ShortcutFocusReason)
            self.area_horaria.ensureWidgetVisible(destino)
            return True
        if tecla == Qt.Key.Key_Left:
            self.panel_vista_dias.setFocus(Qt.FocusReason.ShortcutFocusReason)
            return True
        if tecla in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            objeto.click()
            return True
        return False

    def _navegar_tecla_widget(self, objeto: QWidget, evento: QKeyEvent) -> bool:
        """Despacha la navegación completa por teclado hacia el subpanel enfocado."""
        mods = evento.modifiers()
        if mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier):
            return False
        tecla = evento.key()
        con_alt = bool(mods & Qt.KeyboardModifier.AltModifier)

        if objeto is self.panel_vista_dias:
            return self._navegar_tecla_panel_dias(tecla, con_alt)
        if objeto in (self.boton_vista_dias, self.boton_vista_meses, self.boton_vista_anos):
            return self._navegar_tecla_pestanas(objeto, tecla)
        if objeto in (
            self.boton_anterior,
            self.boton_hoy,
            self.boton_siguiente,
            self.boton_capa,
            self.boton_itinerario,
            self.boton_configuracion,
        ):
            return self._navegar_tecla_cabecera(objeto, tecla)
        if objeto in self._botones_meses:
            return self._navegar_tecla_cuadricula_doce(
                self._botones_meses,
                self._botones_meses.index(objeto),
                tecla,
                self.boton_vista_meses,
                self._retroceder_pagina_meses,
                self._avanzar_pagina_meses,
                lambda indice: self._al_elegir_mes(indice + 1),
            )
        if objeto in self._botones_anos:
            return self._navegar_tecla_cuadricula_doce(
                self._botones_anos,
                self._botones_anos.index(objeto),
                tecla,
                self.boton_vista_anos,
                self._retroceder_pagina_anos,
                self._avanzar_pagina_anos,
                self._al_elegir_anio,
            )
        if objeto in (self.boton_ambito_personal, self.boton_ambito_negocio) and not objeto.isHidden():
            return self._navegar_tecla_ambitos(objeto, tecla)
        if self.panel_itinerario.isVisible():
            return self._navegar_tecla_itinerario(objeto, tecla)
        return False

    def eventFilter(self, objeto: QObject, evento: QEvent) -> bool:  # noqa: N802
        if objeto is self.panel_vista_dias and evento.type() in (
            QEvent.Type.FocusIn,
            QEvent.Type.FocusOut,
        ):
            self._pintar_dias()
        elif (
            evento.type() == QEvent.Type.KeyPress
            and isinstance(evento, QKeyEvent)
            and isinstance(objeto, QWidget)
            and objeto.window() is self
            and self.isVisible()
        ):
            ambito = detectar_atajo_ambito_teclado(evento)
            if ambito is not None:
                self.solicitar_panel.emit(ambito)
                return True
            if self._navegar_tecla_widget(objeto, evento):
                return True
        return super().eventFilter(objeto, evento)

    def showEvent(self, evento) -> None:  # noqa: N802
        super().showEvent(evento)
        es_primera_vez = not self._capa_inicial_aplicada
        self._capa_inicial_aplicada = True
        if self._es_wayland():
            QTimer.singleShot(45, lambda: self._ajustar_en_kwin_wayland("restaurar", self.width()))
            QTimer.singleShot(65, lambda: self._aplicar_capa_kwin_wayland(self._en_primer_plano))
            return

        if not self._en_primer_plano:
            self.lower()
        if self._bloqueando_geometria:
            return
        if self._pos_escritorio_conocida is not None:
            area = self._area_pantalla_para_punto(self._pos_escritorio_conocida)
            nx, ny, _ = calcular_geometria_en_pantalla(
                self._pos_escritorio_conocida.x(),
                self._pos_escritorio_conocida.y(),
                self.width(),
                self.height(),
                area,
                margen=0,
            )
            if nx != self.x() or ny != self.y():
                self._bloqueando_geometria = True
                try:
                    self.move(nx, ny)
                finally:
                    self._bloqueando_geometria = False
            self._pos_escritorio_conocida = QPoint(nx, ny)
        elif es_primera_vez:
            area = self._area_pantalla_activa()
            nx, ny, _ = calcular_geometria_en_pantalla(
                self.x(), self.y(), self.width(), self.height(), area
            )
            if nx != self.x() or ny != self.y():
                self._bloqueando_geometria = True
                try:
                    self.move(nx, ny)
                finally:
                    self._bloqueando_geometria = False
            self._pos_escritorio_conocida = QPoint(self.x(), self.y())

    def refrescar(self) -> None:
        self._atajo_esc.setShortcut(QKeySequence(self.gestor_ajustes.atajo_repliegue))
        self._atajo_frente.setShortcut(QKeySequence(self.gestor_ajustes.atajo_traer_frente))
        self._atajo_fondo.setShortcut(QKeySequence(self.gestor_ajustes.atajo_enviar_fondo))
        self._reconstruir_menu_paneles()
        self._aplicar_estilo_flotante()
        self._actualizar_titulo()
        if self._vista_actual == "dias":
            self._pintar_dias()
        elif self._vista_actual == "meses":
            self._pintar_meses()
        else:
            self._pintar_anos()
        self._actualizar_resumen_dia()
        if self.panel_itinerario.isVisible():
            self._cargar_itinerario_dia()
        obtener_gestor_idioma().aplicar_a_widget(self)

    # ------------------------------------------------------------------
    # Persistencia de geometría y arrastre Wayland / X11
    # ------------------------------------------------------------------
    def _guardar_divisor_itinerario(self) -> None:
        if self.panel_itinerario.isVisible():
            self.gestor_ajustes.guardar_tamanos_divisor(
                "widget_calendario_itinerario",
                self.divisor_cuerpo.sizes(),
            )

    def _detectar_bordes_redimension(self, punto: QPoint, margen: int = 7) -> Qt.Edge:
        bordes = Qt.Edge(0)
        if punto.x() <= margen:
            bordes |= Qt.Edge.LeftEdge
        elif punto.x() >= self.width() - margen:
            bordes |= Qt.Edge.RightEdge
        if punto.y() <= margen:
            bordes |= Qt.Edge.TopEdge
        elif punto.y() >= self.height() - margen:
            bordes |= Qt.Edge.BottomEdge
        return bordes

    def _cursor_para_bordes(self, bordes: Qt.Edge) -> Qt.CursorShape:
        if bordes in (
            Qt.Edge.TopEdge | Qt.Edge.LeftEdge,
            Qt.Edge.BottomEdge | Qt.Edge.RightEdge,
        ):
            return Qt.CursorShape.SizeFDiagCursor
        if bordes in (
            Qt.Edge.TopEdge | Qt.Edge.RightEdge,
            Qt.Edge.BottomEdge | Qt.Edge.LeftEdge,
        ):
            return Qt.CursorShape.SizeBDiagCursor
        if bordes & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge):
            return Qt.CursorShape.SizeHorCursor
        if bordes & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge):
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.ArrowCursor

    def _iniciar_redimension_usuario(
        self,
        bordes: Qt.Edge,
        punto_global: QPoint | None = None,
    ) -> bool:
        self._bloqueando_geometria = True
        try:
            self.setMinimumHeight(250)
            self.setMaximumHeight(16777215)
        finally:
            self._bloqueando_geometria = False
        ventana = self.windowHandle()
        if ventana is not None and ventana.startSystemResize(bordes):
            return True
        self._redimension_bordes = bordes
        self._redimension_inicio_global = punto_global
        self._redimension_geometria_inicial = QRect(self.geometry())
        return False

    def mousePressEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        if evento.button() == Qt.MouseButton.LeftButton:
            punto = evento.position().toPoint()
            bordes = self._detectar_bordes_redimension(punto)
            if bordes != Qt.Edge(0):
                self._iniciar_redimension_usuario(bordes, evento.globalPosition().toPoint())
                return
            hijo = self.childAt(punto)
            if isinstance(hijo, _CeldaDiaCalendario):
                return
            if self.windowHandle() is not None and self.windowHandle().startSystemMove():
                return
            self._arrastre_origen = evento.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        if (
            self._redimension_bordes != Qt.Edge(0)
            and self._redimension_inicio_global is not None
            and self._redimension_geometria_inicial is not None
            and evento.buttons() & Qt.MouseButton.LeftButton
        ):
            delta = evento.globalPosition().toPoint() - self._redimension_inicio_global
            geom = QRect(self._redimension_geometria_inicial)
            if self._redimension_bordes & Qt.Edge.LeftEdge:
                geom.setLeft(min(geom.right() - self.minimumWidth() + 1, geom.left() + delta.x()))
            if self._redimension_bordes & Qt.Edge.RightEdge:
                geom.setRight(max(geom.left() + self.minimumWidth() - 1, geom.right() + delta.x()))
            if self._redimension_bordes & Qt.Edge.TopEdge:
                geom.setTop(min(geom.bottom() - self.minimumHeight() + 1, geom.top() + delta.y()))
            if self._redimension_bordes & Qt.Edge.BottomEdge:
                geom.setBottom(max(geom.top() + self.minimumHeight() - 1, geom.bottom() + delta.y()))
            self.setGeometry(geom)
            return

        if self._arrastre_origen is not None and evento.buttons() & Qt.MouseButton.LeftButton:
            self.move(evento.globalPosition().toPoint() - self._arrastre_origen)
            return

        bordes = self._detectar_bordes_redimension(evento.position().toPoint())
        self.setCursor(self._cursor_para_bordes(bordes))

    def mouseReleaseEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        self._arrastre_origen = None
        self._redimension_bordes = Qt.Edge(0)
        self._redimension_inicio_global = None
        self._redimension_geometria_inicial = None

    def resizeEvent(self, evento) -> None:  # noqa: N802
        super().resizeEvent(evento)
        if self._bloqueando_geometria:
            return
        if not self._es_wayland() and self.isVisible():
            self._pos_escritorio_conocida = QPoint(self.x(), self.y())
        px, py = self._coordenadas_persistibles_compactas()
        if self.panel_itinerario.isVisible():
            self._alto_bloqueado = self.height()
            self.gestor_ajustes.ancho_widget_expandido = self.width()
            self.gestor_ajustes.guardar_geometria_widget(
                self._ancho_compacto, self.height(), px, py
            )
        else:
            self._ancho_compacto = self.width()
            self.gestor_ajustes.guardar_geometria_widget(
                self.width(), self.height(), px, py
            )

    def moveEvent(self, evento) -> None:  # noqa: N802
        super().moveEvent(evento)
        if self._bloqueando_geometria or self._es_wayland():
            return
        if self._arrastre_origen is not None:
            self._pos_previa_expansion = None
        self._pos_escritorio_conocida = QPoint(self.x(), self.y())
        px, py = self._coordenadas_persistibles_compactas()
        ancho = self._ancho_compacto if self.panel_itinerario.isVisible() else self.width()
        self.gestor_ajustes.guardar_geometria_widget(ancho, self.height(), px, py)


__all__ = [
    "WidgetCalendarioEscritorio",
    "calcular_geometria_en_pantalla",
    "detectar_atajo_ambito_teclado",
]
