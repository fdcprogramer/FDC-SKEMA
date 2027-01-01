"""Centro de configuración completo en seis secciones para FDC-SKEMA."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QStandardPaths, QThreadPool, QTime, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.componentes.dialogo_movimiento_cuenta import DialogoMovimientoCuenta
from fdc_skema.interfaz.componentes.identidad_perfil import (
    generar_pixmap_identidad,
    importar_imagen_perfil,
)
from fdc_skema.interfaz.componentes.panel_config_plantillas import (
    PanelConfiguracionPlantillasAmbito,
)
from fdc_skema.interfaz.componentes.panel_tasas_conversor import DialogoTasasConversorMundial
from fdc_skema.interfaz.componentes.selector_recurrencia import SelectorRecurrenciaCategoria
from fdc_skema.interfaz.temas import GestorTemas, pintar_fondo_ventana
from fdc_skema.interfaz.traductor_ui import obtener_gestor_idioma
from fdc_skema.interfaz.vistas._ayudantes import establecer_decimales_monto_ui
from fdc_skema.nucleo.ajustes_sistema import (
    COLORES_PERSONALIZADOS_BASE,
    FRECUENCIAS_TASA_VALIDAS,
    GestorAjustes,
    TEMAS_VALIDOS,
)
from fdc_skema.nucleo.base_datos import (
    ErrorBovedaBloqueada,
    GestorBaseDatos,
    SEIS_DECIMALES,
    convertir_tasa_decimal,
    formatear_monto_contable,
    formatear_tasa_moneda,
    formatear_texto_moneda,
)
from fdc_skema.nucleo.catalogo_monedas import (
    buscar_moneda_catalogo,
    describir_recurrencia_categoria,
    listar_catalogo_monedas,
    listar_plantillas_categorias,
)
from fdc_skema.nucleo.compuerta_red import (
    ErrorRedBloqueada,
    detectar_territorio_sistema,
    listar_portales_cripto,
    listar_portales_tasas,
    obtener_compuerta_red,
    obtener_portal_cripto,
    obtener_portal_tasas,
)
from fdc_skema.nucleo.seguridad_boveda import (
    InvalidTag,
    construir_uri_totp,
    generar_qr_totp_en_memoria,
    generar_secreto_totp,
    verificar_codigo_totp,
)
from fdc_skema.nucleo.servicio_agenda import ServicioAgenda
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas
from fdc_skema.nucleo.servicio_ia import ConfiguracionIA
from fdc_skema.nucleo.servicio_web_seo import (
    AVISO_CANDADO_INTERNET,
    AVISO_CANDADO_MODELO_IA,
    ConfiguracionWebSeo,
    ServicioWebSeo,
    TareaConsultaWebSeo,
    validar_json_cuenta_servicio,
)

REGIONES_COMUNES = (
    ("VE", "Venezuela (VE)"),
    ("CO", "Colombia (CO)"),
    ("MX", "México (MX)"),
    ("AR", "Argentina (AR)"),
    ("CL", "Chile (CL)"),
    ("PE", "Perú (PE)"),
    ("EC", "Ecuador (EC)"),
    ("UY", "Uruguay (UY)"),
    ("PY", "Paraguay (PY)"),
    ("BO", "Bolivia (BO)"),
    ("PA", "Panamá (PA)"),
    ("CR", "Costa Rica (CR)"),
    ("DO", "República Dominicana (DO)"),
    ("ES", "España (ES)"),
    ("US", "Estados Unidos (US)"),
)

TIPOS_CUENTA = ("efectivo", "banco", "tarjeta", "billetera", "inversion")
FLUJOS_CATEGORIA = ("gasto", "ingreso", "ahorro", "transferencia")
GRUPOS_PRESUPUESTO = ("necesidad", "deseo", "ahorro", "operativo")
ETIQUETAS_COLOR = (
    ("acento", "Color de acento"),
    ("fondo", "Color de fondo"),
    ("panel", "Color de panel"),
    ("texto", "Color de texto"),
)


def _crear_tabla_compacta(encabezados: list[str]) -> QTableWidget:
    tabla = QTableWidget(0, len(encabezados))
    tabla.setHorizontalHeaderLabels(encabezados)
    tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    tabla.verticalHeader().setVisible(False)
    tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    return tabla


class DialogoConfiguracion(QDialog):
    """Centro de configuración de 6 secciones con carga real y divisores persistentes."""

    configuracion_aplicada = Signal()
    bloqueo_solicitado = Signal()
    datos_modificados = Signal()

    def __init__(
        self,
        gestor_ajustes: GestorAjustes,
        parent: QWidget | None = None,
        gestor_bd: GestorBaseDatos | None = None,
        gestor_temas: GestorTemas | None = None,
    ) -> None:
        super().__init__(parent)
        self.gestor_ajustes = gestor_ajustes
        self.gestor_bd = gestor_bd
        self.gestor_temas = gestor_temas
        self._colores_trabajo: dict[str, str] = dict(COLORES_PERSONALIZADOS_BASE)
        self._secreto_totp_temporal: str = ""
        self._ruta_imagen_personal: str = ""
        self._ruta_imagen_negocio: str = ""
        self._cargando_valores = False
        self._divisores_config: dict[str, QSplitter] = {}
        self._servicio_voz_prueba: object | None = None
        self._tarea_prueba_google: TareaConsultaWebSeo | None = None

        self.setObjectName("dialogoConfiguracion")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        if self.gestor_temas is not None:
            self.gestor_temas.tema_cambiado.connect(self.update)
        self.setWindowTitle("Configuración · FDC-SKEMA")
        self.resize(980, 650)

        raiz = QVBoxLayout(self)
        self.pestanas = QTabWidget()
        raiz.addWidget(self.pestanas, 1)

        self._general = self._crear_general()
        self._personal = self._crear_personal()
        self._negocio = self._crear_negocio()
        self._apariencia = self._crear_apariencia()
        self._integracion = self._crear_integracion()
        self._seguridad = self._crear_seguridad()
        self._archivo = self._crear_archivo_historico()
        self._avanzado = self._crear_avanzado()

        self.pestanas.addTab(self._general, "General")
        self.pestanas.addTab(self._personal, "Personal")
        self.pestanas.addTab(self._negocio, "Negocio")
        self.pestanas.addTab(self._apariencia, "Apariencia")
        self.pestanas.addTab(self._integracion, "Integración")
        self.pestanas.addTab(self._seguridad, "Seguridad")
        self.pestanas.addTab(self._archivo, "Archivo Histórico")
        self.pestanas.addTab(self._avanzado, "Avanzado")

        self.chk_internet.toggled.connect(self._actualizar_candados_avanzado)
        self.ed_url_ia.textChanged.connect(self._actualizar_candados_avanzado)
        self.ed_modelo_ia.textChanged.connect(self._actualizar_candados_avanzado)
        self.ed_clave_api_ia.textChanged.connect(self._actualizar_candados_avanzado)

        fila_botones = QHBoxLayout()
        self.etiqueta_aviso_global = QLabel("")
        fila_botones.addWidget(self.etiqueta_aviso_global, 1)
        self.boton_guardar = QPushButton("Guardar")
        self.boton_cerrar = QPushButton("Cerrar")
        self.boton_guardar.clicked.connect(self.guardar)
        self.boton_cerrar.clicked.connect(self.reject)
        fila_botones.addWidget(self.boton_guardar)
        fila_botones.addWidget(self.boton_cerrar)
        raiz.addLayout(fila_botones)

        self.cargar_valores_actuales()

    def _bd_disponible(self) -> bool:
        if self.gestor_bd is None:
            return False
        if self.gestor_bd.tiene_boveda and not self.gestor_bd.boveda_desbloqueada:
            return False
        return True

    def _crear_divisor_persistente(self, nombre: str) -> QSplitter:
        divisor = QSplitter(Qt.Orientation.Horizontal)
        divisor.setChildrenCollapsible(False)
        tamanos = self.gestor_ajustes.obtener_tamanos_divisor(nombre)
        if tamanos:
            divisor.setSizes(tamanos)
        divisor.splitterMoved.connect(
            lambda _pos, _idx, clave=nombre, div=divisor: self.gestor_ajustes.guardar_tamanos_divisor(
                clave, div.sizes()
            )
        )
        self._divisores_config[nombre] = divisor
        return divisor

    # ------------------------------------------------------------------
    # Sección 1: General
    # ------------------------------------------------------------------
    def _crear_general(self) -> QWidget:
        panel_scroll = QWidget()
        raiz = QVBoxLayout(panel_scroll)
        raiz.setContentsMargins(0, 0, 0, 0)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)

        panel = QWidget()
        lay_panel = QVBoxLayout(panel)
        formulario = QFormLayout()
        formulario.setSpacing(10)

        self.ed_nombre_hogar = QLineEdit()
        self.cmb_idioma = QComboBox()
        self.cmb_idioma.addItem("Automático del sistema (Español / English)", "sistema")
        self.cmb_idioma.addItem("Español", "es")
        self.cmb_idioma.addItem("English", "en")
        self.cmb_idioma.currentIndexChanged.connect(self._previsualizar_idioma)
        self.cmb_ambitos = QComboBox()
        self.cmb_ambitos.addItem("Solo Personal", "solo_personal")
        self.cmb_ambitos.addItem("Solo Negocio", "solo_negocio")
        self.cmb_ambitos.addItem("Personal / Negocio", "personal_negocio")

        self.cmb_presencia = QComboBox()
        self.cmb_presencia.addItem("Widget Flotante", False)
        self.cmb_presencia.addItem("Modo Oculto", True)

        self.chk_bandeja = QCheckBox("Mostrar icono en la bandeja del sistema")
        self.chk_inicio_automatico = QCheckBox(
            "Iniciar FDC-SKEMA automáticamente al iniciar sesión"
        )

        fila_agenda = QHBoxLayout()
        self.ed_atajo_agenda = QKeySequenceEdit()
        btn_reset_agenda = QPushButton("Restablecer")
        btn_reset_agenda.clicked.connect(
            lambda: self.ed_atajo_agenda.setKeySequence(QKeySequence("Ctrl+Alt+A"))
        )
        fila_agenda.addWidget(self.ed_atajo_agenda, 1)
        fila_agenda.addWidget(btn_reset_agenda)

        fila_frente = QHBoxLayout()
        self.ed_atajo_frente = QKeySequenceEdit()
        btn_reset_frente = QPushButton("Restablecer")
        btn_reset_frente.clicked.connect(
            lambda: self.ed_atajo_frente.setKeySequence(QKeySequence("Ctrl+Alt+S"))
        )
        fila_frente.addWidget(self.ed_atajo_frente, 1)
        fila_frente.addWidget(btn_reset_frente)

        fila_fondo = QHBoxLayout()
        self.ed_atajo_fondo = QKeySequenceEdit()
        btn_reset_fondo = QPushButton("Restablecer")
        btn_reset_fondo.clicked.connect(
            lambda: self.ed_atajo_fondo.setKeySequence(QKeySequence("Ctrl+Alt+F"))
        )
        fila_fondo.addWidget(self.ed_atajo_fondo, 1)
        fila_fondo.addWidget(btn_reset_fondo)

        fila_repliegue = QHBoxLayout()
        self.ed_atajo_repliegue = QKeySequenceEdit()
        btn_reset_repliegue = QPushButton("Restablecer")
        btn_reset_repliegue.clicked.connect(
            lambda: self.ed_atajo_repliegue.setKeySequence(QKeySequence("Esc"))
        )
        fila_repliegue.addWidget(self.ed_atajo_repliegue, 1)
        fila_repliegue.addWidget(btn_reset_repliegue)

        fila_calculadora = QHBoxLayout()
        self.ed_atajo_calculadora = QKeySequenceEdit()
        btn_reset_calculadora = QPushButton("Restablecer")
        btn_reset_calculadora.clicked.connect(
            lambda: self.ed_atajo_calculadora.setKeySequence(QKeySequence("Ctrl+Alt+C"))
        )
        fila_calculadora.addWidget(self.ed_atajo_calculadora, 1)
        fila_calculadora.addWidget(btn_reset_calculadora)

        self.hora_inicio = QSpinBox()
        self.hora_inicio.setRange(0, 23)
        self.hora_inicio.setSuffix(":00 hrs")
        self.hora_inicio.setFixedWidth(120)
        fila_hora_inicio = QHBoxLayout()
        fila_hora_inicio.addWidget(self.hora_inicio)
        fila_hora_inicio.addStretch(1)

        self.hora_fin = QSpinBox()
        self.hora_fin.setRange(0, 23)
        self.hora_fin.setSuffix(":00 hrs")
        self.hora_fin.setFixedWidth(120)
        fila_hora_fin = QHBoxLayout()
        fila_hora_fin.addWidget(self.hora_fin)
        fila_hora_fin.addStretch(1)

        fila_region = QHBoxLayout()
        self.cmb_region = QComboBox()
        self.cmb_region.setEditable(True)
        detectado = detectar_territorio_sistema()
        etiqueta_auto = f"Automático ({detectado})" if detectado else "Automático del sistema"
        self.cmb_region.addItem(etiqueta_auto, "")
        for codigo, nombre in REGIONES_COMUNES:
            self.cmb_region.addItem(nombre, codigo)
        self.boton_sincronizar_festivos = QPushButton("Sincronizar festivos ahora")
        self.boton_sincronizar_festivos.clicked.connect(self._sincronizar_festivos)
        fila_region.addWidget(self.cmb_region, 1)
        fila_region.addWidget(self.boton_sincronizar_festivos)

        nota_region = QLabel(
            "Nota: La sincronización de festivos regionales requiere activar "
            "«Permitir conexión a Internet» en la pestaña Integración."
        )
        nota_region.setWordWrap(True)

        self.spn_decimales_monto = QSpinBox()
        self.spn_decimales_monto.setRange(0, 6)
        self.spn_decimales_monto.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spn_decimales_monto.setFixedWidth(78)
        self.lbl_ejemplo_decimales = QLabel("Ejemplo: 1.000.000,00")
        self.spn_decimales_monto.valueChanged.connect(
            lambda val: self.lbl_ejemplo_decimales.setText(
                f"Ejemplo: {formatear_monto_contable('1000000', val)}"
            )
        )
        fila_decimales = QHBoxLayout()
        fila_decimales.setSpacing(10)
        fila_decimales.addWidget(self.spn_decimales_monto)
        fila_decimales.addWidget(self.lbl_ejemplo_decimales)
        fila_decimales.addStretch(1)

        formulario.addRow("Idioma de la interfaz:", self.cmb_idioma)
        formulario.addRow("Nombre del hogar:", self.ed_nombre_hogar)
        formulario.addRow("Ámbitos activos:", self.cmb_ambitos)
        formulario.addRow("Modo de presencia:", self.cmb_presencia)
        formulario.addRow("Decimales en montos:", fila_decimales)
        formulario.addRow("", self.chk_bandeja)
        formulario.addRow("Inicio del sistema:", self.chk_inicio_automatico)
        formulario.addRow("Atajo global agenda:", fila_agenda)
        formulario.addRow("Traer widget encima:", fila_frente)
        formulario.addRow("Enviar widget al fondo:", fila_fondo)
        formulario.addRow("Atajo salir/replegar:", fila_repliegue)
        formulario.addRow("Saltar a calculadora / panel:", fila_calculadora)
        formulario.addRow("Inicio del itinerario:", fila_hora_inicio)
        formulario.addRow("Fin del itinerario:", fila_hora_fin)
        formulario.addRow("País / región (ISO-2):", fila_region)
        formulario.addRow("", nota_region)
        lay_panel.addLayout(formulario)

        grupo_purga = QGroupBox("Mantenimiento de datos (empezar desde cero)")
        lay_purga = QVBoxLayout(grupo_purga)
        desc_purga = QLabel(
            "Elimina todas las cuentas, categorías, movimientos, contactos, inventario, "
            "metas, deudas, patrimonio, eventos y notas para comenzar con tus datos reales. "
            "Antes de purgar se crea automáticamente una copia de respaldo en respaldos_purga/."
        )
        desc_purga.setWordWrap(True)
        self.chk_conservar_monedas_purga = QCheckBox(
            "Conservar mi catálogo actual de monedas"
        )
        self.chk_conservar_monedas_purga.setChecked(False)
        self.boton_purgar_datos = QPushButton("Purgar todos los datos y empezar de cero…")
        self.boton_purgar_datos.clicked.connect(self._confirmar_y_purgar_datos)
        lay_purga.addWidget(desc_purga)
        lay_purga.addWidget(self.chk_conservar_monedas_purga)
        fila_btn_purga = QHBoxLayout()
        fila_btn_purga.addWidget(self.boton_purgar_datos)
        fila_btn_purga.addStretch(1)
        lay_purga.addLayout(fila_btn_purga)
        lay_panel.addWidget(grupo_purga)
        lay_panel.addStretch(1)

        area.setWidget(panel)
        raiz.addWidget(area)
        return panel_scroll

    # ------------------------------------------------------------------
    # Secciones 2 y 3: Personal y Negocio (con QSplitter rápido)
    # ------------------------------------------------------------------
    def _crear_panel_gestion_ambito(
        self,
        ambito: str,
        nombre_divisor: str,
    ) -> tuple[QWidget, dict[str, QWidget]]:
        controles: dict[str, QWidget] = {}
        divisor = self._crear_divisor_persistente(nombre_divisor)
        dec = self.gestor_ajustes.decimales_monto

        # ---- Cuentas ----
        caja_cuentas = QGroupBox("Cuentas")
        lay_cuentas = QVBoxLayout(caja_cuentas)
        form_cta = QFormLayout()
        form_cta.setSpacing(6)

        ed_cta_nombre = QLineEdit()
        ed_cta_nombre.setPlaceholderText("Nombre de cuenta")
        cmb_cta_tipo = QComboBox()
        for t_cta in TIPOS_CUENTA:
            cmb_cta_tipo.addItem(t_cta, t_cta)

        fila_cta_mon = QHBoxLayout()
        cmb_cta_moneda = QComboBox()
        cmb_cta_moneda.setEditable(True)
        btn_cta_catalogo = QPushButton("Catálogo mundial…")
        btn_cta_catalogo.clicked.connect(lambda: self._abrir_catalogo_mundial(ambito))
        fila_cta_mon.addWidget(cmb_cta_moneda, 1)
        fila_cta_mon.addWidget(btn_cta_catalogo)

        ed_cta_saldo = CampoMontoContable(decimales=dec)

        form_cta.addRow("Nombre:", ed_cta_nombre)
        form_cta.addRow("Tipo:", cmb_cta_tipo)
        form_cta.addRow("Moneda:", fila_cta_mon)
        form_cta.addRow("Saldo inicial:", ed_cta_saldo)
        lay_cuentas.addLayout(form_cta)

        lbl_cta_modo = QLabel("Modo: Crear nueva cuenta")
        lbl_cta_modo.setStyleSheet("font-size: 11px; font-weight: 600;")
        lay_cuentas.addWidget(lbl_cta_modo)

        fila_cta_btn = QHBoxLayout()
        btn_cta_ingreso = QPushButton("+ Ingreso / Cobro")
        btn_cta_ingreso.setToolTip(
            "Sumar saldo a la cuenta seleccionada registrando un ingreso o cobro"
        )
        btn_cta_egreso = QPushButton("− Egreso / Salida")
        btn_cta_egreso.setToolTip(
            "Restar saldo de la cuenta seleccionada registrando un egreso o pago"
        )
        btn_cta_eliminar = QPushButton("Eliminar")
        btn_cta_editar = QPushButton("Editar")
        btn_cta_cancelar = QPushButton("Cancelar")
        btn_cta_guardar = QPushButton("Guardar cambios")
        btn_cta_agregar = QPushButton("Agregar")
        fila_cta_btn.addWidget(btn_cta_ingreso)
        fila_cta_btn.addWidget(btn_cta_egreso)
        fila_cta_btn.addWidget(btn_cta_eliminar)
        fila_cta_btn.addStretch(1)
        fila_cta_btn.addWidget(btn_cta_editar)
        fila_cta_btn.addWidget(btn_cta_cancelar)
        fila_cta_btn.addWidget(btn_cta_guardar)
        fila_cta_btn.addWidget(btn_cta_agregar)
        lay_cuentas.addLayout(fila_cta_btn)

        tabla_cuentas = _crear_tabla_compacta(
            ["ID", "Cuenta", "Tipo", "Moneda", "Saldo inicial", "Saldo actual"]
        )
        tabla_cuentas.setColumnHidden(0, True)
        lay_cuentas.addWidget(tabla_cuentas, 1)

        # ---- Categorías, presupuesto y vencimientos ----
        caja_cats = QGroupBox("Categorías, presupuesto y vencimientos")
        lay_cats = QVBoxLayout(caja_cats)
        form_cat = QFormLayout()
        form_cat.setSpacing(6)

        cmb_cat_plantilla = QComboBox()
        cmb_cat_plantilla.addItem("— Escribir libremente o elegir sugerencia —", None)
        for plantilla in listar_plantillas_categorias(ambito=ambito):
            cmb_cat_plantilla.addItem(
                f"{plantilla.nombre} ({plantilla.flujo.capitalize()})",
                plantilla,
            )

        ed_cat_nombre = QLineEdit()
        ed_cat_nombre.setPlaceholderText("Cualquier categoría que desees…")

        fila_cat_fc = QHBoxLayout()
        cmb_cat_flujo = QComboBox()
        for f_cat in FLUJOS_CATEGORIA:
            cmb_cat_flujo.addItem(f_cat, f_cat)
        cmb_cat_grupo = QComboBox()
        cmb_cat_grupo.setEditable(True)
        for g_cat in GRUPOS_PRESUPUESTO:
            cmb_cat_grupo.addItem(g_cat, g_cat)
        fila_cat_fc.addWidget(cmb_cat_flujo, 1)
        fila_cat_fc.addWidget(cmb_cat_grupo, 1)

        fila_cat_mp = QHBoxLayout()
        cmb_cat_moneda = QComboBox()
        cmb_cat_moneda.setEditable(True)
        ed_cat_presup = CampoMontoContable(decimales=dec)
        fila_cat_mp.addWidget(cmb_cat_moneda, 1)
        fila_cat_mp.addWidget(ed_cat_presup, 1)

        sel_cat_recurrencia = SelectorRecurrenciaCategoria()
        sel_cat_recurrencia.establecer_proveedor_monto_referencia(
            lambda: ed_cat_presup.valor_decimal()
        )

        form_cat.addRow("Sugerencia rápida:", cmb_cat_plantilla)
        form_cat.addRow("Nombre libre:", ed_cat_nombre)
        form_cat.addRow("Flujo / Clasificación:", fila_cat_fc)
        form_cat.addRow("Moneda / Presupuesto:", fila_cat_mp)
        form_cat.addRow("Agendamiento:", sel_cat_recurrencia)
        lay_cats.addLayout(form_cat)

        lbl_cat_modo = QLabel("Modo: Crear nueva categoría")
        lbl_cat_modo.setStyleSheet("font-size: 11px; font-weight: 600;")
        lay_cats.addWidget(lbl_cat_modo)

        fila_cat_btn = QHBoxLayout()
        btn_cat_eliminar = QPushButton("Eliminar")
        btn_cat_editar = QPushButton("Editar")
        btn_cat_cancelar = QPushButton("Cancelar")
        btn_cat_guardar = QPushButton("Guardar cambios")
        btn_cat_agregar = QPushButton("Agregar")
        fila_cat_btn.addWidget(btn_cat_eliminar)
        fila_cat_btn.addStretch(1)
        fila_cat_btn.addWidget(btn_cat_editar)
        fila_cat_btn.addWidget(btn_cat_cancelar)
        fila_cat_btn.addWidget(btn_cat_guardar)
        fila_cat_btn.addWidget(btn_cat_agregar)
        lay_cats.addLayout(fila_cat_btn)

        tabla_cats = _crear_tabla_compacta(
            ["ID", "Categoría", "Flujo", "Grupo", "Moneda", "Tope", "Recurrencia"]
        )
        tabla_cats.setColumnHidden(0, True)
        lay_cats.addWidget(tabla_cats, 1)

        divisor.addWidget(caja_cuentas)
        divisor.addWidget(caja_cats)
        if not self.gestor_ajustes.obtener_tamanos_divisor(nombre_divisor):
            divisor.setSizes([430, 500])

        btn_cta_ingreso.clicked.connect(
            lambda: self._registrar_movimiento_cuenta_config(ambito, "ingreso")
        )
        btn_cta_egreso.clicked.connect(
            lambda: self._registrar_movimiento_cuenta_config(ambito, "gasto")
        )
        btn_cta_agregar.clicked.connect(lambda: self._agregar_cuenta_rapida(ambito))
        btn_cta_editar.clicked.connect(lambda: self._iniciar_edicion_cuenta_rapida(ambito))
        btn_cta_cancelar.clicked.connect(lambda: self._cancelar_edicion_cuenta_rapida(ambito))
        btn_cta_guardar.clicked.connect(lambda: self._editar_cuenta_rapida(ambito))
        btn_cta_eliminar.clicked.connect(lambda: self._eliminar_cuenta_rapida(ambito))
        tabla_cuentas.itemSelectionChanged.connect(
            lambda: self._cargar_cuenta_seleccionada_rapida(ambito)
        )
        tabla_cuentas.cellDoubleClicked.connect(
            lambda _f, _c: self._iniciar_edicion_cuenta_rapida(ambito)
        )

        cmb_cat_plantilla.currentIndexChanged.connect(
            lambda _i: self._aplicar_plantilla_categoria_rapida(ambito)
        )
        btn_cat_agregar.clicked.connect(lambda: self._agregar_categoria_rapida(ambito))
        btn_cat_editar.clicked.connect(lambda: self._iniciar_edicion_categoria_rapida(ambito))
        btn_cat_cancelar.clicked.connect(lambda: self._cancelar_edicion_categoria_rapida(ambito))
        btn_cat_guardar.clicked.connect(lambda: self._editar_categoria_rapida(ambito))
        btn_cat_eliminar.clicked.connect(lambda: self._eliminar_categoria_rapida(ambito))
        tabla_cats.itemSelectionChanged.connect(
            lambda: self._cargar_categoria_seleccionada_rapida(ambito)
        )
        tabla_cats.cellDoubleClicked.connect(
            lambda _f, _c: self._iniciar_edicion_categoria_rapida(ambito)
        )

        controles.update(
            {
                "ed_cta_nombre": ed_cta_nombre,
                "cmb_cta_tipo": cmb_cta_tipo,
                "cmb_cta_moneda": cmb_cta_moneda,
                "ed_cta_saldo": ed_cta_saldo,
                "lbl_cta_modo": lbl_cta_modo,
                "btn_cta_ingreso": btn_cta_ingreso,
                "btn_cta_egreso": btn_cta_egreso,
                "btn_cta_editar": btn_cta_editar,
                "btn_cta_cancelar": btn_cta_cancelar,
                "btn_cta_guardar": btn_cta_guardar,
                "tabla_cuentas": tabla_cuentas,
                "cmb_cat_plantilla": cmb_cat_plantilla,
                "ed_cat_nombre": ed_cat_nombre,
                "cmb_cat_flujo": cmb_cat_flujo,
                "cmb_cat_grupo": cmb_cat_grupo,
                "cmb_cat_moneda": cmb_cat_moneda,
                "ed_cat_presup": ed_cat_presup,
                "sel_cat_recurrencia": sel_cat_recurrencia,
                "lbl_cat_modo": lbl_cat_modo,
                "btn_cat_editar": btn_cat_editar,
                "btn_cat_cancelar": btn_cat_cancelar,
                "btn_cat_guardar": btn_cat_guardar,
                "tabla_cats": tabla_cats,
            }
        )
        return divisor, controles

    def abrir_en_seccion(self, seccion: str) -> None:
        mapa = {
            "general": 0,
            "personal": 1,
            "negocio": 2,
            "apariencia": 3,
            "integracion": 4,
            "seguridad": 5,
            "archivo": 6,
            "avanzado": 7,
        }
        indice = mapa.get(str(seccion or "").strip().lower(), 0)
        self.pestanas.setCurrentIndex(indice)

    def _color_acento_actual(self) -> str:
        if self.gestor_temas is not None:
            return self.gestor_temas.paleta_activa().acento
        return self._colores_trabajo.get("acento", COLORES_PERSONALIZADOS_BASE["acento"])

    def _actualizar_vista_previa_perfil(self, ambito: str) -> None:
        acento = self._color_acento_actual()
        if ambito == "negocio":
            nombre = (
                self.ed_perfil_negocio_nombre.text().strip()
                or self.etiqueta_negocio.currentText().strip()
                or "Negocio"
            )
            pixmap = generar_pixmap_identidad(
                self._ruta_imagen_negocio, nombre, lado=42, circular=False, color_acento=acento
            )
            self.lbl_logo_negocio.setPixmap(pixmap)
        else:
            nombre = (
                self.ed_perfil_personal_nombre.text().strip()
                or self.ed_nombre_hogar.text().strip()
                or "Personal"
            )
            pixmap = generar_pixmap_identidad(
                self._ruta_imagen_personal, nombre, lado=42, circular=True, color_acento=acento
            )
            self.lbl_avatar_personal.setPixmap(pixmap)

    def eventFilter(self, objeto: QObject, evento: QEvent) -> bool:  # noqa: N802
        if evento.type() == QEvent.Type.MouseButtonRelease:
            if hasattr(self, "lbl_avatar_personal") and objeto is self.lbl_avatar_personal:
                self._seleccionar_imagen_perfil("personal")
                return True
            if hasattr(self, "lbl_logo_negocio") and objeto is self.lbl_logo_negocio:
                self._seleccionar_imagen_perfil("negocio")
                return True
        return super().eventFilter(objeto, evento)

    def establecer_imagen_perfil(self, ambito: str, ruta_origen: Path | None) -> str:
        es_negocio = ambito == "negocio"
        ambito_norm = "negocio" if es_negocio else "personal"
        if ruta_origen is None:
            if es_negocio:
                self._ruta_imagen_negocio = ""
            else:
                self._ruta_imagen_personal = ""
            self._actualizar_vista_previa_perfil(ambito_norm)
            if not self._cargando_valores:
                if es_negocio:
                    self.gestor_ajustes.perfil_negocio_imagen = ""
                else:
                    self.gestor_ajustes.perfil_personal_imagen = ""
                self.configuracion_aplicada.emit()
            return ""
        destino = importar_imagen_perfil(Path(ruta_origen), ambito_norm)
        if es_negocio:
            self._ruta_imagen_negocio = destino
        else:
            self._ruta_imagen_personal = destino
        self._actualizar_vista_previa_perfil(ambito_norm)
        if not self._cargando_valores:
            if es_negocio:
                self.gestor_ajustes.perfil_negocio_imagen = destino
            else:
                self.gestor_ajustes.perfil_personal_imagen = destino
            self.configuracion_aplicada.emit()
        return destino

    def _seleccionar_imagen_perfil(self, ambito: str) -> None:
        titulo = "Seleccionar logo del negocio" if ambito == "negocio" else "Seleccionar foto de perfil"
        carpeta_inicial = (
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
            or str(Path.home())
        )
        ruta, _ = QFileDialog.getOpenFileName(
            self,
            titulo,
            carpeta_inicial,
            "Imágenes (*.png *.jpg *.jpeg *.webp *.svg *.bmp *.gif);;Todos los archivos (*)",
            "",
            QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        try:
            self.establecer_imagen_perfil(ambito, Path(ruta))
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _crear_personal(self) -> QWidget:
        panel = QWidget()
        raiz = QVBoxLayout(panel)
        raiz.setSpacing(6)

        grupo_perfil = QGroupBox("Identidad personal (cabecera y reportes PDF)")
        fila_perfil = QHBoxLayout(grupo_perfil)
        fila_perfil.setSpacing(10)

        col_img = QVBoxLayout()
        col_img.setSpacing(4)
        self.lbl_avatar_personal = QLabel()
        self.lbl_avatar_personal.setFixedSize(44, 44)
        self.lbl_avatar_personal.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_avatar_personal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_avatar_personal.setToolTip("Haz clic para subir o cambiar tu foto de perfil")
        self.lbl_avatar_personal.installEventFilter(self)
        fila_btn_img = QHBoxLayout()
        self.btn_elegir_foto_personal = QPushButton("Subir foto…")
        self.btn_quitar_foto_personal = QPushButton("Quitar")
        self.btn_elegir_foto_personal.clicked.connect(lambda: self._seleccionar_imagen_perfil("personal"))
        self.btn_quitar_foto_personal.clicked.connect(lambda: self.establecer_imagen_perfil("personal", None))
        fila_btn_img.addWidget(self.btn_elegir_foto_personal)
        fila_btn_img.addWidget(self.btn_quitar_foto_personal)
        col_img.addWidget(self.lbl_avatar_personal, 0, Qt.AlignmentFlag.AlignCenter)
        col_img.addLayout(fila_btn_img)
        fila_perfil.addLayout(col_img)

        form_izq = QFormLayout()
        form_izq.setSpacing(5)
        self.ed_perfil_personal_nombre = QLineEdit()
        self.ed_perfil_personal_nombre.setPlaceholderText("Nombre completo del titular")
        self.ed_perfil_personal_nombre.textChanged.connect(lambda _t: self._actualizar_vista_previa_perfil("personal"))
        self.ed_perfil_personal_id = QLineEdit()
        self.ed_perfil_personal_id.setPlaceholderText("Cédula / DNI / ID (opcional)")
        form_izq.addRow("Titular:", self.ed_perfil_personal_nombre)
        form_izq.addRow("Identificación:", self.ed_perfil_personal_id)

        form_der = QFormLayout()
        form_der.setSpacing(5)
        self.ed_perfil_personal_contacto = QLineEdit()
        self.ed_perfil_personal_contacto.setPlaceholderText("Correo / Teléfono (opcional)")
        self.ed_perfil_personal_direccion = QLineEdit()
        self.ed_perfil_personal_direccion.setPlaceholderText("Dirección (opcional)")
        self.moneda_personal = QComboBox()
        self.moneda_personal.setEditable(True)
        form_der.addRow("Contacto:", self.ed_perfil_personal_contacto)
        form_der.addRow("Dirección:", self.ed_perfil_personal_direccion)
        form_der.addRow("Moneda base:", self.moneda_personal)

        fila_perfil.addLayout(form_izq, 1)
        fila_perfil.addLayout(form_der, 1)
        raiz.addWidget(grupo_perfil)

        subpestanas_per = QTabWidget()
        divisor, controles = self._crear_panel_gestion_ambito("personal", "config_personal_divisor")
        self._ctrl_personal = controles
        self.panel_plantillas_personal = PanelConfiguracionPlantillasAmbito(
            "personal", self.gestor_ajustes, self.gestor_bd, self.gestor_temas, parent=panel
        )
        self.panel_plantillas_personal.plantillas_modificadas.connect(self.datos_modificados.emit)
        subpestanas_per.addTab(divisor, "Cuentas y Categorías")
        subpestanas_per.addTab(self.panel_plantillas_personal, "Plantillas y Formato de Documentos")
        raiz.addWidget(subpestanas_per, 1)
        return panel

    def _crear_negocio(self) -> QWidget:
        panel = QWidget()
        raiz = QVBoxLayout(panel)
        raiz.setSpacing(6)

        grupo_perfil = QGroupBox("Identidad del negocio o empresa (logo y encabezado en reportes PDF)")
        fila_perfil = QHBoxLayout(grupo_perfil)
        fila_perfil.setSpacing(10)

        col_img = QVBoxLayout()
        col_img.setSpacing(4)
        self.lbl_logo_negocio = QLabel()
        self.lbl_logo_negocio.setFixedSize(44, 44)
        self.lbl_logo_negocio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_logo_negocio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_logo_negocio.setToolTip("Haz clic para subir o cambiar el logo del negocio")
        self.lbl_logo_negocio.installEventFilter(self)
        fila_btn_img = QHBoxLayout()
        self.btn_elegir_logo_negocio = QPushButton("Subir logo…")
        self.btn_quitar_logo_negocio = QPushButton("Quitar")
        self.btn_elegir_logo_negocio.clicked.connect(lambda: self._seleccionar_imagen_perfil("negocio"))
        self.btn_quitar_logo_negocio.clicked.connect(lambda: self.establecer_imagen_perfil("negocio", None))
        fila_btn_img.addWidget(self.btn_elegir_logo_negocio)
        fila_btn_img.addWidget(self.btn_quitar_logo_negocio)
        col_img.addWidget(self.lbl_logo_negocio, 0, Qt.AlignmentFlag.AlignCenter)
        col_img.addLayout(fila_btn_img)
        fila_perfil.addLayout(col_img)

        form_izq = QFormLayout()
        form_izq.setSpacing(5)
        self.ed_perfil_negocio_nombre = QLineEdit()
        self.ed_perfil_negocio_nombre.setPlaceholderText("Nombre comercial o razón social")
        self.ed_perfil_negocio_nombre.textChanged.connect(lambda _t: self._actualizar_vista_previa_perfil("negocio"))
        self.ed_perfil_negocio_id = QLineEdit()
        self.ed_perfil_negocio_id.setPlaceholderText("RIF / NIT / RUC / ID fiscal")
        self.ed_perfil_negocio_contacto = QLineEdit()
        self.ed_perfil_negocio_contacto.setPlaceholderText("Teléfono / Correo")
        self.ed_perfil_negocio_direccion = QLineEdit()
        self.ed_perfil_negocio_direccion.setPlaceholderText("Dirección fiscal")
        form_izq.addRow("Razón social:", self.ed_perfil_negocio_nombre)
        form_izq.addRow("ID fiscal:", self.ed_perfil_negocio_id)
        form_izq.addRow("Contacto:", self.ed_perfil_negocio_contacto)
        form_izq.addRow("Dirección fiscal:", self.ed_perfil_negocio_direccion)

        form_der = QFormLayout()
        form_der.setSpacing(5)
        self.etiqueta_negocio = QComboBox()
        self.etiqueta_negocio.addItems(["Negocio", "Empresa"])
        self.moneda_negocio = QComboBox()
        self.moneda_negocio.setEditable(True)
        self.ed_impuesto = CampoMontoContable(decimales=self.gestor_ajustes.decimales_monto)
        self.ed_umbral_inventario = CampoMontoContable(decimales=self.gestor_ajustes.decimales_monto)
        self.spn_mes_ejercicio = QSpinBox()
        self.spn_mes_ejercicio.setRange(1, 12)
        self.spn_mes_ejercicio.setFixedWidth(88)
        fila_et_mon = QHBoxLayout()
        fila_et_mon.addWidget(self.etiqueta_negocio, 1)
        fila_et_mon.addWidget(self.moneda_negocio, 1)
        fila_imp_umb = QHBoxLayout()
        fila_imp_umb.addWidget(self.ed_impuesto, 1)
        fila_imp_umb.addWidget(self.ed_umbral_inventario, 1)
        form_der.addRow("Etiqueta / Moneda:", fila_et_mon)
        form_der.addRow("Impuesto % / Mín.:", fila_imp_umb)
        form_der.addRow("Mes inicio ejercicio:", self.spn_mes_ejercicio)

        fila_perfil.addLayout(form_izq, 1)
        fila_perfil.addLayout(form_der, 1)
        raiz.addWidget(grupo_perfil)

        subpestanas_neg = QTabWidget()
        divisor, controles = self._crear_panel_gestion_ambito("negocio", "config_negocio_divisor")
        self._ctrl_negocio = controles
        self.panel_plantillas_negocio = PanelConfiguracionPlantillasAmbito(
            "negocio", self.gestor_ajustes, self.gestor_bd, self.gestor_temas, parent=panel
        )
        self.panel_plantillas_negocio.plantillas_modificadas.connect(self.datos_modificados.emit)
        subpestanas_neg.addTab(divisor, "Cuentas y Categorías")
        subpestanas_neg.addTab(self.panel_plantillas_negocio, "Plantillas y Formato de Documentos")
        raiz.addWidget(subpestanas_neg, 1)
        return panel

    # ------------------------------------------------------------------
    # Sección 4: Apariencia
    # ------------------------------------------------------------------
    def _crear_apariencia(self) -> QWidget:
        panel = QWidget()
        formulario = QFormLayout(panel)
        formulario.setSpacing(10)

        self.cmb_tema = QComboBox()
        for modo in TEMAS_VALIDOS:
            self.cmb_tema.addItem(modo.replace("_", " ").capitalize(), modo)
        self.cmb_tema.currentIndexChanged.connect(self._previsualizar_apariencia)

        self.chk_transparencia_widget = QCheckBox(
            "Usar acabado cristal translúcido en el widget flotante"
        )
        self.chk_transparencia_widget.toggled.connect(self._previsualizar_apariencia)
        self.spn_opacidad_widget = QSpinBox()
        self.spn_opacidad_widget.setRange(5, 100)
        self.spn_opacidad_widget.setSuffix(" %")
        self.spn_opacidad_widget.setFixedWidth(110)
        self.spn_opacidad_widget.valueChanged.connect(self._previsualizar_apariencia)
        fila_opacidad = QHBoxLayout()
        fila_opacidad.addWidget(self.spn_opacidad_widget)
        fila_opacidad.addStretch(1)

        formulario.addRow("Modo de apariencia:", self.cmb_tema)
        formulario.addRow("", self.chk_transparencia_widget)
        formulario.addRow("Opacidad del cristal:", fila_opacidad)

        self._botones_color: dict[str, QPushButton] = {}
        for clave, etiqueta in ETIQUETAS_COLOR:
            boton = QPushButton()
            boton.clicked.connect(lambda _ok=False, c=clave: self._seleccionar_color(c))
            self._botones_color[clave] = boton
            formulario.addRow(f"{etiqueta}:", boton)
        self.boton_color_acento = self._botones_color["acento"]
        return panel

    # ------------------------------------------------------------------
    # Sección 5: Integración
    # ------------------------------------------------------------------
    def _crear_integracion(self) -> QWidget:
        panel = QWidget()
        raiz = QVBoxLayout(panel)
        area = QScrollArea()
        area.setWidgetResizable(True)
        contenedor = QWidget()
        lay = QVBoxLayout(contenedor)

        grupo_red = QGroupBox("Acceso a Internet y tasas de cambio")
        form_red = QFormLayout(grupo_red)
        self.chk_internet = QCheckBox("Permitir conexión a Internet (apagado por defecto)")
        self.cmb_portal_tasas = QComboBox()
        for portal in listar_portales_tasas():
            self.cmb_portal_tasas.addItem(portal.nombre, portal.id_portal)
        self.cmb_portal_tasas.currentIndexChanged.connect(self._al_cambiar_portal_tasas)
        self.lbl_descripcion_portal = QLabel("")
        self.lbl_descripcion_portal.setWordWrap(True)
        self.lbl_descripcion_portal.setStyleSheet("font-size: 11px;")
        self.ed_url_tasas = QLineEdit()
        self.ed_url_tasas.setPlaceholderText("https://.../tasas-fiat.json")
        self.cmb_portal_tasas_cripto = QComboBox()
        for portal_c in listar_portales_cripto():
            self.cmb_portal_tasas_cripto.addItem(portal_c.nombre, portal_c.id_portal)
        self.cmb_portal_tasas_cripto.currentIndexChanged.connect(self._al_cambiar_portal_cripto)
        self.lbl_descripcion_portal_cripto = QLabel("")
        self.lbl_descripcion_portal_cripto.setWordWrap(True)
        self.lbl_descripcion_portal_cripto.setStyleSheet("font-size: 11px;")
        self.ed_url_tasas_cripto = QLineEdit()
        self.ed_url_tasas_cripto.setPlaceholderText("https://.../tasas-cripto.json")
        self.frecuencia_tasas = QComboBox()
        for frec_t in FRECUENCIAS_TASA_VALIDAS:
            self.frecuencia_tasas.addItem(frec_t, frec_t)
        self.boton_actualizar_tasas = QPushButton("Actualizar tasas ahora")
        self.boton_actualizar_tasas.clicked.connect(self._actualizar_tasas_ahora)
        self.boton_abrir_conversor_cfg = QPushButton("Abrir conversor multimoneda…")
        self.boton_abrir_conversor_cfg.clicked.connect(lambda: self._abrir_catalogo_mundial("personal"))
        fila_tasas = QHBoxLayout()
        fila_tasas.addWidget(self.frecuencia_tasas, 1)
        fila_tasas.addWidget(self.boton_actualizar_tasas)
        fila_tasas.addWidget(self.boton_abrir_conversor_cfg)

        self.cmb_moneda_base_visor = QComboBox()
        fila_visor_cfg = QHBoxLayout()
        self.cmb_visor_cfg_1 = QComboBox()
        self.cmb_visor_cfg_2 = QComboBox()
        self.cmb_visor_cfg_3 = QComboBox()
        fila_visor_cfg.addWidget(self.cmb_visor_cfg_1, 1)
        fila_visor_cfg.addWidget(self.cmb_visor_cfg_2, 1)
        fila_visor_cfg.addWidget(self.cmb_visor_cfg_3, 1)
        self.lbl_lectura_tasas_vivo = QLabel("")
        self.lbl_lectura_tasas_vivo.setWordWrap(True)
        self.lbl_lectura_tasas_vivo.setStyleSheet("font-size: 11px; font-weight: 600;")

        form_red.addRow(self.chk_internet)
        form_red.addRow("Portal monedas Fiat:", self.cmb_portal_tasas)
        form_red.addRow("", self.lbl_descripcion_portal)
        form_red.addRow("URL monedas Fiat (JSON):", self.ed_url_tasas)
        form_red.addRow("Portal criptomonedas:", self.cmb_portal_tasas_cripto)
        form_red.addRow("", self.lbl_descripcion_portal_cripto)
        form_red.addRow("URL criptomonedas (JSON):", self.ed_url_tasas_cripto)
        form_red.addRow("Frecuencia:", fila_tasas)
        form_red.addRow("Moneda base de referencia:", self.cmb_moneda_base_visor)
        form_red.addRow("3 monedas del visor:", fila_visor_cfg)
        form_red.addRow("Lectura actual:", self.lbl_lectura_tasas_vivo)
        lay.addWidget(grupo_red)

        grupo_ia = QGroupBox("Motor de IA (3 permisos independientes)")
        form_ia = QFormLayout(grupo_ia)
        self.ed_url_ia = QLineEdit()
        self.ed_url_ia.setPlaceholderText("http://127.0.0.1:11434/api/chat")
        self.ed_modelo_ia = QLineEdit()
        self.ed_modelo_ia.setPlaceholderText("Nombre del modelo")
        self.ed_clave_api_ia = QLineEdit()
        self.ed_clave_api_ia.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_clave_api_ia.setPlaceholderText(
            "Opcional (vacío para Ollama local; clave sk-... para API remota, cifrada en bóveda)"
        )
        self.chk_ia_analisis = QCheckBox("Permitir análisis financieros (solo agregados numéricos)")
        self.chk_ia_agenda = QCheckBox("Permitir control de agenda (solo JSON validado)")
        self.chk_ia_notificaciones = QCheckBox("Permitir notificaciones del sistema")
        form_ia.addRow("URL del motor IA:", self.ed_url_ia)
        form_ia.addRow("Modelo IA:", self.ed_modelo_ia)
        form_ia.addRow("Clave API del motor IA:", self.ed_clave_api_ia)
        form_ia.addRow(self.chk_ia_analisis)
        form_ia.addRow(self.chk_ia_agenda)
        form_ia.addRow(self.chk_ia_notificaciones)
        lay.addWidget(grupo_ia)

        grupo_voz = QGroupBox("Asistencia por Voz y Alertas Audibles")
        form_voz = QFormLayout(grupo_voz)
        self.chk_voz_habilitada = QCheckBox("Activar asistencia por voz y sonidos")
        self.chk_voz_dictado = QCheckBox("Dictado rápido de agenda en segundo plano")
        self.ed_atajo_voz = QKeySequenceEdit()
        self.chk_voz_confirmacion = QCheckBox("Confirmación sonora y hablada al anotar actividad")
        self.chk_voz_alertas = QCheckBox("Alertas habladas proactivas")
        self.spn_voz_anticipacion = QSpinBox()
        self.spn_voz_anticipacion.setRange(1, 120)
        self.spn_voz_anticipacion.setSuffix(" min")
        self.chk_voz_silencio = QCheckBox("Activar Horario Silencioso")
        self.tm_voz_silencio_ini = QTimeEdit(QTime(21, 0))
        self.tm_voz_silencio_ini.setDisplayFormat("HH:mm")
        self.tm_voz_silencio_fin = QTimeEdit(QTime(7, 30))
        self.tm_voz_silencio_fin.setDisplayFormat("HH:mm")
        fila_sil = QHBoxLayout()
        fila_sil.addWidget(self.chk_voz_silencio)
        fila_sil.addWidget(QLabel("De:"))
        fila_sil.addWidget(self.tm_voz_silencio_ini)
        fila_sil.addWidget(QLabel("a:"))
        fila_sil.addWidget(self.tm_voz_silencio_fin)
        fila_sil.addStretch(1)

        self.cmb_voz_motor_tts = QComboBox()
        self.cmb_voz_motor_tts.addItem("QTextToSpeech nativo (speech-dispatcher)", "qt_nativo")
        self.cmb_voz_motor_tts.addItem("Binario local offline (piper / spd-say)", "cli_local")
        self.ed_voz_bin_tts = QLineEdit()
        self.ed_voz_bin_tts.setPlaceholderText("/usr/bin/spd-say o /usr/local/bin/piper")
        self.btn_explorar_tts = QPushButton("Elegir…")
        self.btn_explorar_tts.clicked.connect(lambda: self._elegir_binario_voz(self.ed_voz_bin_tts))
        fila_tts = QHBoxLayout()
        fila_tts.addWidget(self.ed_voz_bin_tts, 1)
        fila_tts.addWidget(self.btn_explorar_tts)

        self.cmb_voz_motor_stt = QComboBox()
        self.cmb_voz_motor_stt.addItem("Binario local offline (whisper-cli / vosk)", "cli_local")
        self.cmb_voz_motor_stt.addItem("Endpoint HTTP (requiere Internet activo)", "http_remoto")
        self.ed_voz_bin_stt = QLineEdit()
        self.ed_voz_bin_stt.setPlaceholderText("/usr/local/bin/whisper-cli")
        self.btn_explorar_stt = QPushButton("Elegir…")
        self.btn_explorar_stt.clicked.connect(lambda: self._elegir_binario_voz(self.ed_voz_bin_stt))
        fila_stt = QHBoxLayout()
        fila_stt.addWidget(self.ed_voz_bin_stt, 1)
        fila_stt.addWidget(self.btn_explorar_stt)
        self.ed_voz_args_stt = QLineEdit()
        self.ed_voz_args_stt.setPlaceholderText("Argumentos CLI opcionales (lee WAV desde stdin)")
        self.ed_voz_url_stt = QLineEdit()
        self.ed_voz_url_stt.setPlaceholderText("https://.../transcribe (solo con Internet activo)")
        self.btn_probar_voz = QPushButton("Probar sonido y voz")
        self.btn_probar_voz.clicked.connect(self._probar_sonido_y_voz)

        form_voz.addRow(self.chk_voz_habilitada)
        form_voz.addRow(self.chk_voz_dictado)
        form_voz.addRow("Atajo global de comandos por voz (con app minimizada):", self.ed_atajo_voz)
        form_voz.addRow(self.chk_voz_confirmacion)
        form_voz.addRow(self.chk_voz_alertas)
        form_voz.addRow("Anticipación alertas:", self.spn_voz_anticipacion)
        form_voz.addRow("Horario Silencioso:", fila_sil)
        form_voz.addRow("Motor TTS:", self.cmb_voz_motor_tts)
        form_voz.addRow("Binario TTS local:", fila_tts)
        form_voz.addRow("Motor STT:", self.cmb_voz_motor_stt)
        form_voz.addRow("Binario STT local:", fila_stt)
        form_voz.addRow("Argumentos STT:", self.ed_voz_args_stt)
        form_voz.addRow("URL STT HTTP:", self.ed_voz_url_stt)
        form_voz.addRow("", self.btn_probar_voz)
        lay.addWidget(grupo_voz)
        lay.addStretch(1)

        area.setWidget(contenedor)
        raiz.addWidget(area)
        return panel

    # ------------------------------------------------------------------
    # Sección 6: Seguridad Modo Búnker y 2FA TOTP
    # ------------------------------------------------------------------
    def _crear_seguridad(self) -> QWidget:
        panel = QWidget()
        raiz = QVBoxLayout(panel)
        area = QScrollArea()
        area.setWidgetResizable(True)
        contenedor = QWidget()
        lay = QVBoxLayout(contenedor)

        self.etiqueta_estado_boveda = QLabel("Estado de bóveda: desconocida")
        self.etiqueta_estado_boveda.setWordWrap(True)
        lay.addWidget(self.etiqueta_estado_boveda)

        form_general_seg = QFormLayout()
        self.spn_minutos_inactividad = QSpinBox()
        self.spn_minutos_inactividad.setRange(0, 240)
        self.spn_minutos_inactividad.setMaximumWidth(190)
        self.spn_minutos_inactividad.setSpecialValueText("Sin bloqueo automático")
        self.spn_minutos_inactividad.setSuffix(" min")
        form_general_seg.addRow("Bloqueo por inactividad:", self.spn_minutos_inactividad)
        lay.addLayout(form_general_seg)

        self.grupo_activar_boveda = QGroupBox("Activar cifrado Modo Búnker (Argon2id + AES-256-GCM)")
        form_act = QFormLayout(self.grupo_activar_boveda)
        self.ed_nueva_clave_boveda = QLineEdit()
        self.ed_nueva_clave_boveda.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_conf_clave_boveda = QLineEdit()
        self.ed_conf_clave_boveda.setEchoMode(QLineEdit.EchoMode.Password)
        self.boton_activar_boveda = QPushButton("Cifrar y migrar a bóveda")
        self.boton_activar_boveda.clicked.connect(self._activar_boveda_cifrada)
        form_act.addRow("Contraseña maestra:", self.ed_nueva_clave_boveda)
        form_act.addRow("Confirmar contraseña:", self.ed_conf_clave_boveda)
        form_act.addRow("", self.boton_activar_boveda)
        lay.addWidget(self.grupo_activar_boveda)

        self.grupo_gestion_boveda = QGroupBox("Gestión de bóveda activa")
        form_ges = QFormLayout(self.grupo_gestion_boveda)
        self.ed_clave_actual = QLineEdit()
        self.ed_clave_actual.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_clave_nueva = QLineEdit()
        self.ed_clave_nueva.setEchoMode(QLineEdit.EchoMode.Password)
        fila_bov_btn = QHBoxLayout()
        self.boton_cambiar_clave = QPushButton("Cambiar contraseña")
        self.boton_bloquear_ahora = QPushButton("Bloquear bóveda ahora")
        self.boton_cambiar_clave.clicked.connect(self._cambiar_contrasena_boveda)
        self.boton_bloquear_ahora.clicked.connect(self.bloqueo_solicitado.emit)
        fila_bov_btn.addWidget(self.boton_cambiar_clave)
        fila_bov_btn.addWidget(self.boton_bloquear_ahora)
        form_ges.addRow("Contraseña actual:", self.ed_clave_actual)
        form_ges.addRow("Contraseña nueva:", self.ed_clave_nueva)
        form_ges.addRow("", fila_bov_btn)
        lay.addWidget(self.grupo_gestion_boveda)

        self.grupo_totp = QGroupBox("Autenticación 2FA TOTP (RFC 6238)")
        lay_totp = QVBoxLayout(self.grupo_totp)
        self.etiqueta_estado_totp = QLabel("Estado 2FA: Desactivado")
        lay_totp.addWidget(self.etiqueta_estado_totp)

        fila_totp_ini = QHBoxLayout()
        self.boton_generar_qr = QPushButton("Generar QR 2FA")
        self.boton_desactivar_totp = QPushButton("Desactivar 2FA")
        self.boton_generar_qr.clicked.connect(self._generar_qr_totp)
        self.boton_desactivar_totp.clicked.connect(self._desactivar_totp)
        fila_totp_ini.addWidget(self.boton_generar_qr)
        fila_totp_ini.addWidget(self.boton_desactivar_totp)
        fila_totp_ini.addStretch(1)
        lay_totp.addLayout(fila_totp_ini)

        fila_qr = QHBoxLayout()
        self.etiqueta_qr = QLabel("Pulsa «Generar QR 2FA» para vincular tu autenticador.")
        self.etiqueta_qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.etiqueta_qr.setMinimumSize(140, 140)
        fila_qr.addWidget(self.etiqueta_qr)

        lado_verif = QVBoxLayout()
        self.ed_secreto_totp = QLineEdit()
        self.ed_secreto_totp.setReadOnly(True)
        self.ed_secreto_totp.setPlaceholderText("Secreto Base32")
        self.ed_codigo_verif_totp = QLineEdit()
        self.ed_codigo_verif_totp.setMaxLength(6)
        self.ed_codigo_verif_totp.setPlaceholderText("Código de 6 dígitos")
        self.boton_confirmar_totp = QPushButton("Confirmar y activar 2FA")
        self.boton_confirmar_totp.clicked.connect(self._confirmar_activar_totp)
        lado_verif.addWidget(QLabel("Secreto Base32:"))
        lado_verif.addWidget(self.ed_secreto_totp)
        lado_verif.addWidget(QLabel("Código de verificación:"))
        lado_verif.addWidget(self.ed_codigo_verif_totp)
        lado_verif.addWidget(self.boton_confirmar_totp)
        lado_verif.addStretch(1)
        fila_qr.addLayout(lado_verif, 1)
        lay_totp.addLayout(fila_qr)
        lay.addWidget(self.grupo_totp)
        lay.addStretch(1)

        area.setWidget(contenedor)
        raiz.addWidget(area)
        return panel

    # ------------------------------------------------------------------
    # Sección 7: Archivo Histórico (Kanban archivados)
    # ------------------------------------------------------------------
    def _crear_archivo_historico(self) -> QWidget:
        panel = QWidget()
        raiz = QVBoxLayout(panel)
        raiz.setSpacing(8)

        filtros = QHBoxLayout()
        self.cmb_arch_ambito = QComboBox()
        self.cmb_arch_ambito.addItem("Todos los ámbitos", "")
        self.cmb_arch_ambito.addItem("Personal", "personal")
        self.cmb_arch_ambito.addItem("Negocio", "negocio")
        self.ed_arch_mes = QLineEdit()
        self.ed_arch_mes.setPlaceholderText("Mes AAAA-MM (opc.)")
        self.ed_arch_mes.setFixedWidth(140)
        self.ed_arch_texto = QLineEdit()
        self.ed_arch_texto.setPlaceholderText("Buscar por título o detalle…")
        self.btn_arch_filtrar = QPushButton("Aplicar filtros")
        self.btn_arch_filtrar.clicked.connect(self._refrescar_archivo_historico)
        filtros.addWidget(self.cmb_arch_ambito)
        filtros.addWidget(self.ed_arch_mes)
        filtros.addWidget(self.ed_arch_texto, 1)
        filtros.addWidget(self.btn_arch_filtrar)
        raiz.addLayout(filtros)

        self.tabla_archivo_historico = _crear_tabla_compacta(
            ["ID", "Ámbito", "Mes", "Título", "Prioridad", "Vínculo", "Archivado el"]
        )
        self.tabla_archivo_historico.setColumnHidden(0, True)
        raiz.addWidget(self.tabla_archivo_historico, 1)

        fila_acc = QHBoxLayout()
        fila_acc.addStretch(1)
        self.btn_arch_restaurar = QPushButton("Restaurar al tablero")
        self.btn_arch_eliminar = QPushButton("Eliminar definitivamente")
        self.btn_arch_restaurar.clicked.connect(self._restaurar_archivo_historico)
        self.btn_arch_eliminar.clicked.connect(self._eliminar_archivo_historico)
        fila_acc.addWidget(self.btn_arch_restaurar)
        fila_acc.addWidget(self.btn_arch_eliminar)
        raiz.addLayout(fila_acc)
        return panel

    def _refrescar_archivo_historico(self) -> None:
        self.tabla_archivo_historico.setRowCount(0)
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        from fdc_skema.nucleo.servicio_kanban import ServicioKanban

        servicio = ServicioKanban(self.gestor_bd)
        filas = servicio.listar_archivo_historico(
            ambito=str(self.cmb_arch_ambito.currentData() or ""),
            mes_referencia=self.ed_arch_mes.text().strip(),
            texto=self.ed_arch_texto.text().strip(),
        )
        for item in filas:
            i = self.tabla_archivo_historico.rowCount()
            self.tabla_archivo_historico.insertRow(i)
            vinculos = []
            if item.get("contacto_nombre"):
                vinculos.append(str(item["contacto_nombre"]))
            if item.get("documento_correlativo"):
                vinculos.append(f"#{item['documento_correlativo']}")
            vals = (
                str(item["id"]),
                str(item["ambito"]).capitalize(),
                str(item["mes_referencia"]),
                str(item["titulo"]),
                str(item["prioridad"]).capitalize(),
                " · ".join(vinculos),
                str(item["fecha_archivado"]),
            )
            for col, txt in enumerate(vals):
                self.tabla_archivo_historico.setItem(i, col, QTableWidgetItem(txt))

    def _id_archivo_seleccionado(self) -> int | None:
        fila = self.tabla_archivo_historico.currentRow()
        if fila < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona un registro archivado.")
            return None
        return int(self.tabla_archivo_historico.item(fila, 0).text())

    def _restaurar_archivo_historico(self) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        tid = self._id_archivo_seleccionado()
        if tid is None:
            return
        from fdc_skema.nucleo.servicio_kanban import ServicioKanban

        ServicioKanban(self.gestor_bd).restaurar_tarjeta(tid)
        self._refrescar_archivo_historico()
        self.datos_modificados.emit()

    def _eliminar_archivo_historico(self) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        tid = self._id_archivo_seleccionado()
        if tid is None:
            return
        from fdc_skema.nucleo.servicio_kanban import ServicioKanban

        ServicioKanban(self.gestor_bd).eliminar_tarjeta_definitivamente(tid)
        self._refrescar_archivo_historico()
        self.datos_modificados.emit()

    # ------------------------------------------------------------------
    # Sección 8: Avanzado (Sitio Web y SEO bajo Candados de Internet e IA)
    # ------------------------------------------------------------------
    def _crear_avanzado(self) -> QWidget:
        panel = QWidget()
        raiz = QVBoxLayout(panel)
        area = QScrollArea()
        area.setWidgetResizable(True)
        contenedor = QWidget()
        lay = QVBoxLayout(contenedor)

        self.lbl_banner_candado_internet = QLabel(AVISO_CANDADO_INTERNET)
        self.lbl_banner_candado_internet.setWordWrap(True)
        self.lbl_banner_candado_internet.setStyleSheet(
            "font-weight: 600; color: #F59E0B; padding: 6px; border: 1px solid #F59E0B; border-radius: 4px;"
        )
        lay.addWidget(self.lbl_banner_candado_internet)

        self.lbl_estado_ia_avanzado = QLabel(AVISO_CANDADO_MODELO_IA)
        self.lbl_estado_ia_avanzado.setWordWrap(True)
        self.lbl_estado_ia_avanzado.setStyleSheet("font-size: 11px;")
        lay.addWidget(self.lbl_estado_ia_avanzado)

        grupo_seo = QGroupBox("Monitoreo de Sitio Web y SEO (Google Analytics 4, Search Console y PageSpeed)")
        form = QFormLayout(grupo_seo)
        self.chk_web_seo_habilitado = QCheckBox(
            'Activar monitoreo de Sitio Web y mostrar pestaña "Sitio Web y SEO"'
        )
        self.ed_seo_url_sitio = QLineEdit()
        self.ed_seo_url_sitio.setPlaceholderText("https://midominio.com/")

        self.txt_seo_credencial_json = QPlainTextEdit()
        self.txt_seo_credencial_json.setMaximumHeight(92)
        self.txt_seo_credencial_json.setPlaceholderText(
            "Pega aquí el JSON de Cuenta de Servicio de Google Cloud o usa 'Cargar JSON…' (se cifra en bóveda)"
        )
        self.txt_seo_credencial_json.textChanged.connect(self._refrescar_correo_sa)

        fila_sa = QHBoxLayout()
        self.btn_cargar_json_sa = QPushButton("Cargar JSON…")
        self.btn_copiar_email_sa = QPushButton("Copiar correo de servicio")
        self.lbl_seo_client_email = QLabel("Cuenta de servicio: sin cargar")
        self.lbl_seo_client_email.setStyleSheet("font-size: 11px;")
        self.btn_cargar_json_sa.clicked.connect(self._cargar_archivo_json_sa)
        self.btn_copiar_email_sa.clicked.connect(self._copiar_correo_sa)
        fila_sa.addWidget(self.btn_cargar_json_sa)
        fila_sa.addWidget(self.btn_copiar_email_sa)
        fila_sa.addWidget(self.lbl_seo_client_email, 1)

        self.ed_seo_ga4_id = QLineEdit()
        self.ed_seo_ga4_id.setPlaceholderText("ID numérico de propiedad GA4 (ej. 123456789)")
        self.ed_seo_gsc_site = QLineEdit()
        self.ed_seo_gsc_site.setPlaceholderText("https://midominio.com/ o sc-domain:midominio.com")
        self.ed_seo_api_key = QLineEdit()
        self.ed_seo_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_seo_api_key.setPlaceholderText("Opcional: API Key de Google para PageSpeed Insights v5 (cifrada en bóveda)")

        fila_int = QHBoxLayout()
        self.spn_seo_intervalo = QSpinBox()
        self.spn_seo_intervalo.setRange(1, 1440)
        self.spn_seo_intervalo.setSuffix(" min")
        self.spn_seo_intervalo.setFixedWidth(110)
        self.btn_probar_conexion_google = QPushButton("Probar conexión con Google")
        self.btn_probar_conexion_google.clicked.connect(self._probar_conexion_google)
        self.lbl_resultado_prueba_google = QLabel("")
        self.lbl_resultado_prueba_google.setWordWrap(True)
        self.lbl_resultado_prueba_google.setStyleSheet("font-size: 11px;")
        fila_int.addWidget(self.spn_seo_intervalo)
        fila_int.addWidget(self.btn_probar_conexion_google)
        fila_int.addWidget(self.lbl_resultado_prueba_google, 1)

        form.addRow(self.chk_web_seo_habilitado)
        form.addRow("URL del Sitio Web:", self.ed_seo_url_sitio)
        form.addRow("Cuenta de Servicio (JSON):", self.txt_seo_credencial_json)
        form.addRow("", fila_sa)
        form.addRow("GA4 Property ID:", self.ed_seo_ga4_id)
        form.addRow("Search Console (siteUrl):", self.ed_seo_gsc_site)
        form.addRow("API Key PageSpeed:", self.ed_seo_api_key)
        form.addRow("Intervalo / Prueba:", fila_int)
        lay.addWidget(grupo_seo)
        lay.addStretch(1)

        area.setWidget(contenedor)
        raiz.addWidget(area, 1)
        return panel

    def _actualizar_candados_avanzado(self) -> None:
        internet_activo = self.chk_internet.isChecked()
        self.lbl_banner_candado_internet.setVisible(not internet_activo)
        self.chk_web_seo_habilitado.setEnabled(internet_activo)
        self.btn_probar_conexion_google.setEnabled(internet_activo)
        if not internet_activo:
            self.lbl_estado_ia_avanzado.setText(AVISO_CANDADO_INTERNET)
            return
        url_ia = self.ed_url_ia.text().strip()
        modelo_ia = self.ed_modelo_ia.text().strip()
        if url_ia and modelo_ia:
            self.lbl_estado_ia_avanzado.setText(
                f"Modelo IA listo para análisis SEO: {modelo_ia}"
            )
        else:
            self.lbl_estado_ia_avanzado.setText(AVISO_CANDADO_MODELO_IA)

    def _refrescar_correo_sa(self) -> None:
        texto = self.txt_seo_credencial_json.toPlainText().strip()
        if not texto:
            self.lbl_seo_client_email.setText("Cuenta de servicio: sin cargar")
            return
        try:
            datos = validar_json_cuenta_servicio(texto)
            self.lbl_seo_client_email.setText(
                f"{datos['client_email']} (dar permiso de Lectura en GA4 y Search Console)"
            )
        except ValueError as error:
            self.lbl_seo_client_email.setText(str(error))

    def _cargar_archivo_json_sa(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar JSON de Cuenta de Servicio de Google",
            str(Path.home()),
            "JSON (*.json)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        try:
            contenido = Path(ruta).read_text(encoding="utf-8")
            validar_json_cuenta_servicio(contenido)
            self.txt_seo_credencial_json.setPlainText(contenido)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _copiar_correo_sa(self) -> None:
        texto = self.txt_seo_credencial_json.toPlainText().strip()
        if not texto:
            return
        try:
            datos = validar_json_cuenta_servicio(texto)
            portapapeles = QGuiApplication.clipboard()
            if portapapeles is not None:
                portapapeles.setText(datos["client_email"])
            self.lbl_resultado_prueba_google.setText("Correo de cuenta de servicio copiado.")
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _probar_conexion_google(self) -> None:
        if not self.chk_internet.isChecked():
            QMessageBox.warning(self, "FDC-SKEMA", AVISO_CANDADO_INTERNET)
            return
        compuerta = obtener_compuerta_red()
        compuerta.configurar(True, self._bd_disponible())
        cfg = ConfiguracionWebSeo(
            habilitado=True,
            intervalo_minutos=self.spn_seo_intervalo.value(),
            url_sitio=self.ed_seo_url_sitio.text().strip(),
            credencial_sa_json=self.txt_seo_credencial_json.toPlainText().strip(),
            ga4_property_id=self.ed_seo_ga4_id.text().strip(),
            gsc_site_url=self.ed_seo_gsc_site.text().strip(),
            google_api_key=self.ed_seo_api_key.text().strip(),
        )
        self.btn_probar_conexion_google.setEnabled(False)
        self.lbl_resultado_prueba_google.setText("Probando conexión con Google…")
        tarea = TareaConsultaWebSeo(ServicioWebSeo(compuerta), cfg)
        self._tarea_prueba_google = tarea
        tarea.senales.finalizado.connect(self._al_terminar_prueba_google)
        QThreadPool.globalInstance().start(tarea)

    def _al_terminar_prueba_google(self, datos: object, error: str) -> None:
        self._tarea_prueba_google = None
        self._actualizar_candados_avanzado()
        if error:
            self.lbl_resultado_prueba_google.setText(f"Error: {error}")
            return
        if isinstance(datos, dict):
            u_rt = int(datos.get("ga4_tiempo_real", {}).get("usuarios_activos", 0))
            psi = int(datos.get("pagespeed", {}).get("puntaje_seo", 0))
            self.lbl_resultado_prueba_google.setText(
                f"Conexión exitosa (Usuarios en vivo: {u_rt} · SEO Lighthouse: {psi}/100)."
            )

    def _elegir_binario_voz(self, destino: QLineEdit) -> None:
        ruta, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar binario ejecutable",
            "/usr/bin",
            "Todos los archivos (*)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if ruta:
            destino.setText(ruta)

    def _cerrar_servicio_voz_prueba(self) -> None:
        if self._servicio_voz_prueba is not None:
            cerrar_fn = getattr(self._servicio_voz_prueba, "cerrar", None)
            if callable(cerrar_fn):
                cerrar_fn()
            self._servicio_voz_prueba = None

    def _probar_sonido_y_voz(self) -> None:
        if self.gestor_bd is None:
            return
        from fdc_skema.nucleo.servicio_voz import ServicioVoz

        self._cerrar_servicio_voz_prueba()
        motor_prev = self.gestor_ajustes.voz_motor_tts
        ruta_prev = self.gestor_ajustes.voz_ruta_binario_tts
        self.gestor_ajustes._datos["voz_motor_tts"] = str(
            self.cmb_voz_motor_tts.currentData() or "qt_nativo"
        )
        self.gestor_ajustes._datos["voz_ruta_binario_tts"] = self.ed_voz_bin_tts.text().strip()
        try:
            servicio = ServicioVoz(
                self.gestor_ajustes, self.gestor_bd, obtener_compuerta_red(), self
            )
            self._servicio_voz_prueba = servicio
            resultado = servicio.probar_sonido_y_voz()
        finally:
            self.gestor_ajustes._datos["voz_motor_tts"] = motor_prev
            self.gestor_ajustes._datos["voz_ruta_binario_tts"] = ruta_prev
        QMessageBox.information(
            self,
            "FDC-SKEMA",
            f"Prueba de asistencia por voz ejecutada (tono: {'sí' if resultado['tono'] else 'sin audio'}, "
            f"voz: {'sí' if resultado['voz'] else 'sin motor TTS'}).",
        )

    # ------------------------------------------------------------------
    # Carga fiel del estado actual
    # ------------------------------------------------------------------
    def _seleccionar_en_combo_por_dato(self, combo: QComboBox, dato: object) -> None:
        indice = combo.findData(dato)
        if indice >= 0:
            combo.setCurrentIndex(indice)

    def _cargar_monedas_en_selectores(self) -> None:
        codigos: list[str] = []
        if self._bd_disponible() and self.gestor_bd is not None:
            try:
                servicio = ServicioFinanzas(self.gestor_bd)
                codigos = [str(fila["codigo"]) for fila in servicio.listar_monedas()]
            except ErrorBovedaBloqueada:
                codigos = []

        combos_moneda: list[tuple[QComboBox, str]] = [
            (self.moneda_personal, self.gestor_ajustes.moneda_personal),
            (self.moneda_negocio, self.gestor_ajustes.moneda_negocio),
            (self._ctrl_personal["cmb_cta_moneda"], self.gestor_ajustes.moneda_personal),
            (self._ctrl_negocio["cmb_cta_moneda"], self.gestor_ajustes.moneda_negocio),
            (self._ctrl_personal["cmb_cat_moneda"], self.gestor_ajustes.moneda_personal),
            (self._ctrl_negocio["cmb_cat_moneda"], self.gestor_ajustes.moneda_negocio),
        ]
        for combo, actual in combos_moneda:
            combo.blockSignals(True)
            combo.clear()
            lista = list(codigos)
            if actual and actual not in lista:
                lista.append(actual)
            if not lista:
                lista = [actual] if actual else []
            combo.addItems(lista)
            if actual:
                combo.setCurrentText(actual)
            combo.blockSignals(False)

        # Poblar los 3 selectores del visor superior con todo el catálogo mundial + activas
        vistos: set[str] = set()
        entradas_visor: list[tuple[str, str]] = []
        for moneda in listar_catalogo_monedas():
            vistos.add(moneda.codigo)
            entradas_visor.append((f"{moneda.codigo} · {moneda.nombre}", moneda.codigo))
        for cod in codigos:
            if cod not in vistos:
                entradas_visor.append((f"{cod} (personalizada)", cod))
        visor_actual = self.gestor_ajustes.monedas_visor_superior
        base_visor = self.gestor_ajustes.moneda_base_visor
        self.cmb_moneda_base_visor.blockSignals(True)
        self.cmb_moneda_base_visor.clear()
        for etiqueta, cod in entradas_visor:
            self.cmb_moneda_base_visor.addItem(etiqueta, cod)
        idx_base = self.cmb_moneda_base_visor.findData(base_visor)
        if idx_base >= 0:
            self.cmb_moneda_base_visor.setCurrentIndex(idx_base)
        self.cmb_moneda_base_visor.blockSignals(False)

        for combo, seleccionado in zip(
            (self.cmb_visor_cfg_1, self.cmb_visor_cfg_2, self.cmb_visor_cfg_3),
            visor_actual,
        ):
            combo.blockSignals(True)
            combo.clear()
            for etiqueta, cod in entradas_visor:
                combo.addItem(etiqueta, cod)
            idx = combo.findData(seleccionado)
            if idx >= 0:
                combo.setCurrentIndex(idx)
            combo.blockSignals(False)
        self._actualizar_lectura_tasas_vivo()

    def _refrescar_tablas_ambito(self, ambito: str) -> None:
        controles = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        tabla_cuentas: QTableWidget = controles["tabla_cuentas"]
        tabla_cats: QTableWidget = controles["tabla_cats"]
        tabla_cuentas.setRowCount(0)
        tabla_cats.setRowCount(0)
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        dec = self.gestor_ajustes.decimales_monto
        servicio = ServicioFinanzas(self.gestor_bd)
        for fila in servicio.obtener_saldos_cuentas(ambito):
            i = tabla_cuentas.rowCount()
            tabla_cuentas.insertRow(i)
            item_id = QTableWidgetItem(str(fila["id"]))
            item_id.setData(Qt.ItemDataRole.UserRole, (str(fila["tipo"]), bool(fila["activa"])))
            tabla_cuentas.setItem(i, 0, item_id)
            tabla_cuentas.setItem(i, 1, QTableWidgetItem(str(fila["nombre"])))
            tabla_cuentas.setItem(i, 2, QTableWidgetItem(str(fila["tipo"]).capitalize()))
            tabla_cuentas.setItem(i, 3, QTableWidgetItem(str(fila["codigo_moneda"])))
            tabla_cuentas.setItem(
                i, 4, QTableWidgetItem(formatear_monto_contable(fila["saldo_inicial"], dec))
            )
            tabla_cuentas.setItem(
                i, 5, QTableWidgetItem(formatear_monto_contable(fila["saldo_actual"], dec))
            )
        for fila in servicio.listar_categorias(ambito=ambito):
            i = tabla_cats.rowCount()
            tabla_cats.insertRow(i)
            codigo_mon = str(fila["codigo_moneda"] or self.gestor_ajustes.moneda_personal).strip().upper()
            frec = str(fila["frecuencia_recurrencia"] or "ninguna")
            dia_val = int(fila["dia_vencimiento"] or 0)
            mes_val = int(fila["mes_recurrencia"] or 0)
            fechas_pers = str(fila["fechas_personalizadas"] or "")
            item_id = QTableWidgetItem(str(fila["id"]))
            item_id.setData(
                Qt.ItemDataRole.UserRole,
                (
                    str(fila["flujo"]),
                    str(fila["grupo_presupuesto"]),
                    codigo_mon,
                    frec,
                    dia_val,
                    mes_val,
                    fechas_pers,
                ),
            )
            tabla_cats.setItem(i, 0, item_id)
            tabla_cats.setItem(i, 1, QTableWidgetItem(str(fila["nombre"])))
            tabla_cats.setItem(i, 2, QTableWidgetItem(str(fila["flujo"]).capitalize()))
            tabla_cats.setItem(i, 3, QTableWidgetItem(str(fila["grupo_presupuesto"]).capitalize()))
            tabla_cats.setItem(i, 4, QTableWidgetItem(codigo_mon))
            tabla_cats.setItem(
                i, 5, QTableWidgetItem(formatear_monto_contable(fila["presupuesto_mensual"], dec))
            )
            tabla_cats.setItem(
                i,
                6,
                QTableWidgetItem(
                    describir_recurrencia_categoria(frec, dia_val or None, mes_val or None, fechas_pers)
                ),
            )

    def _actualizar_apariencia_botones_color(self) -> None:
        for clave, boton in self._botones_color.items():
            hex_color = self._colores_trabajo.get(clave, COLORES_PERSONALIZADOS_BASE[clave])
            boton.setText(hex_color)
            color = QColor(hex_color)
            lum = (0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()) / 255.0
            texto = "#0F172A" if lum > 0.6 else "#FFFFFF"
            boton.setStyleSheet(
                f"background-color: {hex_color}; color: {texto}; border: 1px solid #475569;"
            )

    def _actualizar_estado_seguridad(self) -> None:
        if self.gestor_bd is None:
            self.etiqueta_estado_boveda.setText("Bóveda: no conectada en esta sesión.")
            self.grupo_activar_boveda.setVisible(False)
            self.grupo_gestion_boveda.setVisible(False)
            self.grupo_totp.setVisible(False)
            return

        tiene = self.gestor_bd.tiene_boveda
        abierta = self.gestor_bd.boveda_desbloqueada
        if tiene and abierta:
            self.etiqueta_estado_boveda.setText("Estado de bóveda: Cifrada y desbloqueada en RAM.")
        elif tiene:
            self.etiqueta_estado_boveda.setText("Estado de bóveda: Cifrada y bloqueada.")
        else:
            self.etiqueta_estado_boveda.setText("Estado de bóveda: Sin cifrar (base local estándar).")

        self.grupo_activar_boveda.setVisible(not tiene)
        self.grupo_gestion_boveda.setVisible(tiene)
        self.boton_cambiar_clave.setEnabled(tiene)
        self.boton_bloquear_ahora.setEnabled(tiene and abierta)
        self.grupo_totp.setVisible(self._bd_disponible())
        if self._bd_disponible():
            activo = self.gestor_bd.totp_habilitado()
            self.etiqueta_estado_totp.setText(
                "Estado 2FA: Activado (RFC 6238)" if activo else "Estado 2FA: Desactivado"
            )
            self.boton_desactivar_totp.setEnabled(activo)

    def cargar_valores_actuales(self) -> None:
        self._cargando_valores = True
        try:
            a = self.gestor_ajustes
            self._seleccionar_en_combo_por_dato(self.cmb_idioma, a.idioma)
            self.ed_nombre_hogar.setText(a.nombre_hogar)
            self._seleccionar_en_combo_por_dato(self.cmb_ambitos, a.ambitos_activos)
            self._seleccionar_en_combo_por_dato(self.cmb_presencia, a.modo_oculto)
            self.spn_decimales_monto.setValue(a.decimales_monto)
            for controles in (self._ctrl_personal, self._ctrl_negocio):
                controles["ed_cta_saldo"].actualizar_decimales(a.decimales_monto)
                controles["ed_cat_presup"].actualizar_decimales(a.decimales_monto)
            self.ed_impuesto.actualizar_decimales(a.decimales_monto)
            self.ed_umbral_inventario.actualizar_decimales(a.decimales_monto)
            self.chk_bandeja.setChecked(a.mostrar_bandeja)
            self.chk_inicio_automatico.setChecked(a.inicio_automatico)
            self.ed_atajo_agenda.setKeySequence(QKeySequence(a.atajo_global_agenda))
            self.ed_atajo_frente.setKeySequence(QKeySequence(a.atajo_traer_frente))
            self.ed_atajo_fondo.setKeySequence(QKeySequence(a.atajo_enviar_fondo))
            self.ed_atajo_repliegue.setKeySequence(QKeySequence(a.atajo_repliegue))
            self.ed_atajo_calculadora.setKeySequence(QKeySequence(a.atajo_calculadora))

            inicio, fin = a.rango_itinerario
            self.hora_inicio.setValue(inicio)
            self.hora_fin.setValue(fin)

            territorio = a.territorio
            idx_region = self.cmb_region.findData(territorio)
            if idx_region >= 0:
                self.cmb_region.setCurrentIndex(idx_region)
            elif territorio:
                self.cmb_region.setCurrentText(territorio)
            else:
                self.cmb_region.setCurrentIndex(0)

            self.etiqueta_negocio.setCurrentText(a.etiqueta_ambito_negocio)
            self.ed_perfil_personal_nombre.setText(a.perfil_personal_nombre)
            self.ed_perfil_personal_id.setText(a.perfil_personal_identificacion)
            self.ed_perfil_personal_contacto.setText(a.perfil_personal_contacto)
            self.ed_perfil_personal_direccion.setText(a.perfil_personal_direccion)
            self._ruta_imagen_personal = a.perfil_personal_imagen
            self.ed_perfil_negocio_nombre.setText(a.perfil_negocio_nombre)
            self.ed_perfil_negocio_id.setText(a.perfil_negocio_identificacion)
            self.ed_perfil_negocio_contacto.setText(a.perfil_negocio_contacto)
            self.ed_perfil_negocio_direccion.setText(a.perfil_negocio_direccion)
            self._ruta_imagen_negocio = a.perfil_negocio_imagen
            self._actualizar_vista_previa_perfil("personal")
            self._actualizar_vista_previa_perfil("negocio")
            self.ed_impuesto.setText(formatear_texto_moneda(a.impuesto_predeterminado))
            self.ed_umbral_inventario.setText(formatear_texto_moneda(a.alerta_inventario_minimo))
            self.spn_mes_ejercicio.setValue(a.mes_inicio_ejercicio)

            self._seleccionar_en_combo_por_dato(self.cmb_tema, a.tema)
            self.chk_transparencia_widget.setChecked(a.transparencia_widget)
            self.spn_opacidad_widget.setValue(a.opacidad_widget)
            self._colores_trabajo = dict(a.colores_personalizados)
            self._actualizar_apariencia_botones_color()

            self.chk_internet.setChecked(a.permiso_internet)
            self._seleccionar_en_combo_por_dato(self.cmb_portal_tasas, a.portal_tasas)
            self.ed_url_tasas.setText(a.url_tasas)
            self._al_cambiar_portal_tasas()
            self._seleccionar_en_combo_por_dato(self.cmb_portal_tasas_cripto, a.portal_tasas_cripto)
            self.ed_url_tasas_cripto.setText(a.url_tasas_cripto)
            self._al_cambiar_portal_cripto()
            idx_frec = self.frecuencia_tasas.findData(a.frecuencia_tasas)
            if idx_frec >= 0:
                self.frecuencia_tasas.setCurrentIndex(idx_frec)
            else:
                self.frecuencia_tasas.setCurrentText(a.frecuencia_tasas)
            self.ed_url_ia.setText(a.url_motor_ia)
            self.ed_modelo_ia.setText(a.modelo_ia)
            self.chk_ia_analisis.setChecked(a.permiso_ia_analisis)
            self.chk_ia_agenda.setChecked(a.permiso_ia_agenda)
            self.chk_ia_notificaciones.setChecked(a.permiso_ia_notificaciones)
            self.chk_voz_habilitada.setChecked(a.voz_habilitada)
            self.chk_voz_dictado.setChecked(a.voz_dictado_habilitado)
            self.ed_atajo_voz.setKeySequence(QKeySequence(a.atajo_dictar_voz))
            self.chk_voz_confirmacion.setChecked(a.voz_confirmacion_hablada)
            self.chk_voz_alertas.setChecked(a.voz_alertas_proactivas)
            self.spn_voz_anticipacion.setValue(a.voz_minutos_anticipacion)
            self.chk_voz_silencio.setChecked(a.voz_horario_silencioso_activo)
            t_ini = QTime.fromString(a.voz_silencio_inicio, "HH:mm")
            t_fin = QTime.fromString(a.voz_silencio_fin, "HH:mm")
            self.tm_voz_silencio_ini.setTime(t_ini if t_ini.isValid() else QTime(21, 0))
            self.tm_voz_silencio_fin.setTime(t_fin if t_fin.isValid() else QTime(7, 30))
            self._seleccionar_en_combo_por_dato(self.cmb_voz_motor_tts, a.voz_motor_tts)
            self.ed_voz_bin_tts.setText(a.voz_ruta_binario_tts)
            self._seleccionar_en_combo_por_dato(self.cmb_voz_motor_stt, a.voz_motor_stt)
            self.ed_voz_bin_stt.setText(a.voz_ruta_binario_stt)
            self.ed_voz_args_stt.setText(a.voz_argumentos_stt)
            self.ed_voz_url_stt.setText(a.voz_url_stt_http)
            self.spn_minutos_inactividad.setValue(a.minutos_bloqueo_inactividad)

            if self._bd_disponible() and self.gestor_bd is not None:
                cfg_ia = ConfiguracionIA.desde_entorno(a, self.gestor_bd)
                self.ed_clave_api_ia.setText(cfg_ia.clave_api)
                cfg_seo = ConfiguracionWebSeo.desde_boveda(a, self.gestor_bd)
                self.chk_web_seo_habilitado.setChecked(cfg_seo.habilitado)
                self.spn_seo_intervalo.setValue(cfg_seo.intervalo_minutos)
                self.ed_seo_url_sitio.setText(cfg_seo.url_sitio)
                self.txt_seo_credencial_json.setPlainText(cfg_seo.credencial_sa_json)
                self.ed_seo_ga4_id.setText(cfg_seo.ga4_property_id)
                self.ed_seo_gsc_site.setText(cfg_seo.gsc_site_url)
                self.ed_seo_api_key.setText(cfg_seo.google_api_key)
            else:
                self.ed_clave_api_ia.clear()
                self.chk_web_seo_habilitado.setChecked(a.web_seo_habilitado)
                self.spn_seo_intervalo.setValue(a.web_seo_intervalo_minutos)
                self.ed_seo_url_sitio.clear()
                self.txt_seo_credencial_json.clear()
                self.ed_seo_ga4_id.clear()
                self.ed_seo_gsc_site.clear()
                self.ed_seo_api_key.clear()

            self._actualizar_candados_avanzado()
            self.panel_plantillas_personal.cargar_datos()
            self.panel_plantillas_negocio.cargar_datos()
            self._cargar_monedas_en_selectores()
            self._refrescar_tablas_ambito("personal")
            self._refrescar_tablas_ambito("negocio")
            self._actualizar_estado_seguridad()
            self._refrescar_archivo_historico()
        finally:
            self._cargando_valores = False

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

    def showEvent(self, evento: QShowEvent) -> None:  # noqa: N802
        super().showEvent(evento)
        self.cargar_valores_actuales()
        obtener_gestor_idioma().aplicar_a_widget(self)

    def reject(self) -> None:
        self._cerrar_servicio_voz_prueba()
        obtener_gestor_idioma().establecer_idioma(self.gestor_ajustes.idioma)
        super().reject()

    def _previsualizar_idioma(self) -> None:
        if self._cargando_valores:
            return
        idioma_sel = str(self.cmb_idioma.currentData() or "sistema")
        obtener_gestor_idioma().establecer_idioma(idioma_sel)
        obtener_gestor_idioma().aplicar_a_widget(self)

    # ------------------------------------------------------------------
    # Acciones interactivas
    # ------------------------------------------------------------------
    def _codigo_region_actual(self) -> str:
        texto = self.cmb_region.currentText().strip()
        indice = self.cmb_region.findText(texto)
        if indice >= 0:
            dato = self.cmb_region.itemData(indice)
            return str(dato or "").strip().upper()
        return texto.upper()

    def _sincronizar_festivos(self) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            QMessageBox.information(self, "FDC-SKEMA", "Desbloquea la bóveda para sincronizar festivos.")
            return
        codigo = self._codigo_region_actual() or detectar_territorio_sistema()
        if len(codigo) != 2 or not codigo.isalpha():
            QMessageBox.warning(self, "FDC-SKEMA", "Indica un código de país ISO de 2 letras (ej. VE, ES, US).")
            return
        compuerta = obtener_compuerta_red()
        compuerta.configurar(self.chk_internet.isChecked(), self._bd_disponible())
        try:
            servicio = ServicioAgenda(self.gestor_bd)
            total = servicio.sincronizar_festivos_regionales(date.today().year, codigo, compuerta)
            QMessageBox.information(self, "FDC-SKEMA", f"Festivos sincronizados para {codigo}: {total}.")
        except (ErrorRedBloqueada, ValueError, OSError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _al_cambiar_portal_tasas(self) -> None:
        id_portal = str(self.cmb_portal_tasas.currentData() or "global_cripto")
        portal = obtener_portal_tasas(id_portal)
        self.lbl_descripcion_portal.setText(portal.descripcion)
        self.ed_url_tasas.setEnabled(True)
        self.ed_url_tasas.setPlaceholderText(
            portal.url_principal or "https://.../tasas-fiat.json"
        )

    def _al_cambiar_portal_cripto(self) -> None:
        id_portal_c = str(self.cmb_portal_tasas_cripto.currentData() or "cripto_global")
        portal_c = obtener_portal_cripto(id_portal_c)
        self.lbl_descripcion_portal_cripto.setText(portal_c.descripcion)
        self.ed_url_tasas_cripto.setEnabled(True)
        self.ed_url_tasas_cripto.setPlaceholderText(
            portal_c.url_principal or "https://.../tasas-cripto.json"
        )

    def _actualizar_lectura_tasas_vivo(self) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            self.lbl_lectura_tasas_vivo.setText("Desbloquea la bóveda para consultar tasas.")
            return
        servicio = ServicioFinanzas(self.gestor_bd)
        mapa_bd = servicio.obtener_mapa_monedas()
        moneda_base = self.gestor_ajustes.moneda_base_visor or str(
            servicio.obtener_moneda_principal()["codigo"]
        ).upper()
        meta_base = buscar_moneda_catalogo(moneda_base)
        simbolo_base = (
            str(mapa_bd[moneda_base]["simbolo"])
            if moneda_base in mapa_bd
            else (meta_base.simbolo if meta_base is not None else moneda_base)
        )
        cache = self.gestor_ajustes.cache_tasas_mundiales
        dec = max(2, self.gestor_ajustes.decimales_monto)
        partes: list[str] = []
        for codigo in self.gestor_ajustes.monedas_visor_superior:
            dec_chip = dec
            try:
                tasa = servicio.convertir_entre_monedas(
                    Decimal("1"), codigo, moneda_base, cache_tasas_usd=cache, decimales=dec
                )
                if codigo != moneda_base and tasa == Decimal("0"):
                    dec_chip = max(4, dec)
                    tasa = servicio.convertir_entre_monedas(
                        Decimal("1"), codigo, moneda_base, cache_tasas_usd=cache, decimales=dec_chip
                    )
                partes.append(f"{codigo}: {simbolo_base} {formatear_monto_contable(tasa, dec_chip)}")
            except ValueError:
                partes.append(f"{codigo}: —")
        fecha = self.gestor_ajustes.fecha_actualizacion_tasas or "sin sincronizar"
        self.lbl_lectura_tasas_vivo.setText(
            f"Cotización en {moneda_base} ({simbolo_base}) → " + " · ".join(partes) + f"  ({fecha})"
        )

    def _abrir_catalogo_mundial(self, ambito: str) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            QMessageBox.information(self, "FDC-SKEMA", "Desbloquea la bóveda para abrir el catálogo mundial.")
            return
        servicio = ServicioFinanzas(self.gestor_bd)
        dialogo = DialogoTasasConversorMundial(
            servicio,
            self.gestor_ajustes,
            gestor_temas=self.gestor_temas,
            parent=self,
        )
        dialogo.tasas_o_visor_modificados.connect(self._cargar_monedas_en_selectores)
        dialogo.tasas_o_visor_modificados.connect(lambda: self._refrescar_tablas_ambito(ambito))
        dialogo.tasas_o_visor_modificados.connect(self.datos_modificados.emit)
        dialogo.exec()

    def _actualizar_tasas_ahora(self) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            QMessageBox.information(self, "FDC-SKEMA", "Desbloquea la bóveda para actualizar tasas.")
            return
        id_portal = str(self.cmb_portal_tasas.currentData() or "global_cripto")
        url_fiat = self.ed_url_tasas.text().strip()
        id_portal_cripto = str(self.cmb_portal_tasas_cripto.currentData() or "cripto_global")
        url_cripto = self.ed_url_tasas_cripto.text().strip()
        if id_portal == "personalizado" and not url_fiat:
            QMessageBox.warning(self, "FDC-SKEMA", "Indica la URL JSON para tasas de monedas Fiat.")
            return
        if id_portal_cripto == "personalizado" and not url_cripto:
            QMessageBox.warning(self, "FDC-SKEMA", "Indica la URL JSON para tasas de criptomonedas.")
            return
        compuerta = obtener_compuerta_red()
        compuerta.configurar(self.chk_internet.isChecked(), self._bd_disponible())
        try:
            tasas_usd = compuerta.obtener_tasas_portal(
                id_portal,
                url_personalizada=url_fiat,
                codigo_moneda_base="USD",
                id_portal_cripto=id_portal_cripto,
                url_cripto_personalizada=url_cripto,
            )
            if not tasas_usd:
                QMessageBox.information(self, "FDC-SKEMA", "El portal no devolvió tasas válidas.")
                return
            self.gestor_ajustes.cache_tasas_mundiales = {
                cod: formatear_tasa_moneda(val) for cod, val in tasas_usd.items()
            }
            self.gestor_ajustes.fecha_actualizacion_tasas = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")
            servicio = ServicioFinanzas(self.gestor_bd)
            principal = str(servicio.obtener_moneda_principal()["codigo"]).upper()
            tasa_base = convertir_tasa_decimal(tasas_usd.get(principal, Decimal("1.000000")))
            if principal != "USD" and tasa_base > Decimal("0.000000"):
                tasas_relativas = {
                    cod: (val / tasa_base).quantize(SEIS_DECIMALES, rounding=ROUND_HALF_UP)
                    for cod, val in tasas_usd.items()
                    if val > Decimal("0.000000")
                }
                tasas_relativas[principal] = Decimal("1.000000")
            else:
                tasas_relativas = tasas_usd
            total = servicio.actualizar_tasas_monedas(
                tasas_relativas, tasas_relativas_a_principal=True
            )
            self._actualizar_lectura_tasas_vivo()
            self.datos_modificados.emit()
            QMessageBox.information(
                self,
                "FDC-SKEMA",
                f"Tasas leídas: {len(tasas_usd)} (monedas locales actualizadas: {total}).",
            )
        except (ErrorRedBloqueada, ValueError, OSError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _cargar_cuenta_seleccionada_rapida(self, ambito: str) -> None:
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        tabla: QTableWidget = c["tabla_cuentas"]
        fila = tabla.currentRow()
        if fila < 0 or tabla.item(fila, 0) is None:
            return
        datos_extra = tabla.item(fila, 0).data(Qt.ItemDataRole.UserRole)
        tipo_real = str(datos_extra[0]) if isinstance(datos_extra, tuple) and datos_extra else ""
        c["ed_cta_nombre"].setText(tabla.item(fila, 1).text())
        indice_tipo = c["cmb_cta_tipo"].findData(tipo_real)
        if indice_tipo < 0:
            indice_tipo = c["cmb_cta_tipo"].findText(tipo_real)
        if indice_tipo >= 0:
            c["cmb_cta_tipo"].setCurrentIndex(indice_tipo)
        c["cmb_cta_moneda"].setCurrentText(tabla.item(fila, 3).text())
        c["ed_cta_saldo"].establecer_valor(tabla.item(fila, 4).text())
        c["lbl_cta_modo"].setText(f"✎ Editando cuenta: {tabla.item(fila, 1).text()}")

    def _iniciar_edicion_cuenta_rapida(self, ambito: str) -> None:
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        tabla: QTableWidget = c["tabla_cuentas"]
        if tabla.currentRow() < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona una cuenta de la lista para editar.")
            return
        self._cargar_cuenta_seleccionada_rapida(ambito)
        c["ed_cta_nombre"].setFocus()
        c["ed_cta_nombre"].selectAll()

    def _cancelar_edicion_cuenta_rapida(self, ambito: str) -> None:
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        c["tabla_cuentas"].clearSelection()
        c["tabla_cuentas"].setCurrentCell(-1, -1)
        c["ed_cta_nombre"].clear()
        c["ed_cta_saldo"].limpiar_monto()
        c["lbl_cta_modo"].setText("Modo: Crear nueva cuenta")

    def _agregar_cuenta_rapida(self, ambito: str) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        try:
            ServicioFinanzas(self.gestor_bd).agregar_cuenta(
                nombre=c["ed_cta_nombre"].text(),
                tipo=str(c["cmb_cta_tipo"].currentData() or c["cmb_cta_tipo"].currentText()),
                ambito=ambito,
                codigo_moneda=c["cmb_cta_moneda"].currentText().strip().upper(),
                saldo_inicial=c["ed_cta_saldo"].texto_canonico(),
            )
            self._cancelar_edicion_cuenta_rapida(ambito)
            self._refrescar_tablas_ambito(ambito)
            self.datos_modificados.emit()
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _editar_cuenta_rapida(self, ambito: str) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        tabla: QTableWidget = c["tabla_cuentas"]
        fila = tabla.currentRow()
        if fila < 0 or tabla.item(fila, 0) is None:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona una cuenta de la lista para editar.")
            return
        id_cuenta = int(tabla.item(fila, 0).text())
        datos_extra = tabla.item(fila, 0).data(Qt.ItemDataRole.UserRole)
        activa = bool(datos_extra[1]) if isinstance(datos_extra, tuple) and len(datos_extra) > 1 else True
        try:
            ServicioFinanzas(self.gestor_bd).editar_cuenta(
                id_cuenta=id_cuenta,
                nombre=c["ed_cta_nombre"].text(),
                tipo=str(c["cmb_cta_tipo"].currentData() or c["cmb_cta_tipo"].currentText()),
                ambito=ambito,
                codigo_moneda=c["cmb_cta_moneda"].currentText().strip().upper(),
                activa=activa,
                saldo_inicial=c["ed_cta_saldo"].texto_canonico(),
            )
            self._refrescar_tablas_ambito(ambito)
            for idx in range(tabla.rowCount()):
                item = tabla.item(idx, 0)
                if item is not None and item.text() == str(id_cuenta):
                    tabla.selectRow(idx)
                    break
            self.datos_modificados.emit()
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _registrar_movimiento_cuenta_config(self, ambito: str, tipo: str) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        servicio = ServicioFinanzas(self.gestor_bd)
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        tabla: QTableWidget = c["tabla_cuentas"]
        fila = tabla.currentRow()
        id_cuenta: int | None = None
        if fila >= 0 and tabla.item(fila, 0) is not None:
            id_cuenta = int(tabla.item(fila, 0).text())
        else:
            activas = servicio.listar_cuentas(solo_activas=True, ambito=ambito)
            if activas:
                id_cuenta = int(activas[0]["id"])
        if id_cuenta is None:
            QMessageBox.information(self, "FDC-SKEMA", "Primero crea una cuenta.")
            return
        dialogo = DialogoMovimientoCuenta(
            servicio,
            ambito=ambito,
            id_cuenta_inicial=id_cuenta,
            tipo_inicial=tipo,
            parent=self,
        )
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            self._refrescar_tablas_ambito(ambito)
            self.datos_modificados.emit()

    def _eliminar_cuenta_rapida(self, ambito: str) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        tabla: QTableWidget = c["tabla_cuentas"]
        fila = tabla.currentRow()
        if fila < 0:
            return
        try:
            ServicioFinanzas(self.gestor_bd).eliminar_cuenta(int(tabla.item(fila, 0).text()))
            self._cancelar_edicion_cuenta_rapida(ambito)
            self._refrescar_tablas_ambito(ambito)
            self.datos_modificados.emit()
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _aplicar_plantilla_categoria_rapida(self, ambito: str) -> None:
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        plantilla = c["cmb_cat_plantilla"].currentData()
        if plantilla is None:
            return
        c["ed_cat_nombre"].setText(plantilla.nombre)
        idx_flujo = c["cmb_cat_flujo"].findData(plantilla.flujo)
        if idx_flujo < 0:
            idx_flujo = c["cmb_cat_flujo"].findText(plantilla.flujo)
        if idx_flujo >= 0:
            c["cmb_cat_flujo"].setCurrentIndex(idx_flujo)
        c["cmb_cat_grupo"].setCurrentText(plantilla.grupo_presupuesto)

    def _cargar_categoria_seleccionada_rapida(self, ambito: str) -> None:
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        tabla: QTableWidget = c["tabla_cats"]
        fila = tabla.currentRow()
        if fila < 0 or tabla.item(fila, 0) is None:
            return
        datos_extra = tabla.item(fila, 0).data(Qt.ItemDataRole.UserRole)
        if not isinstance(datos_extra, tuple) or len(datos_extra) < 6:
            return
        flujo_real, grupo_real, moneda_real, frec_real, dia_real, mes_real = datos_extra[:6]
        fechas_real = str(datos_extra[6]) if len(datos_extra) >= 7 else ""
        c["ed_cat_nombre"].setText(tabla.item(fila, 1).text())
        idx_flujo = c["cmb_cat_flujo"].findData(str(flujo_real))
        if idx_flujo < 0:
            idx_flujo = c["cmb_cat_flujo"].findText(str(flujo_real))
        if idx_flujo >= 0:
            c["cmb_cat_flujo"].setCurrentIndex(idx_flujo)
        c["cmb_cat_grupo"].setCurrentText(str(grupo_real))
        c["cmb_cat_moneda"].setCurrentText(str(moneda_real))
        c["ed_cat_presup"].establecer_valor(tabla.item(fila, 5).text())
        c["sel_cat_recurrencia"].establecer_recurrencia(
            str(frec_real),
            int(dia_real) or None,
            int(mes_real) or None,
            fechas_real,
        )
        c["lbl_cat_modo"].setText(f"✎ Editando categoría: {tabla.item(fila, 1).text()}")

    def _iniciar_edicion_categoria_rapida(self, ambito: str) -> None:
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        tabla: QTableWidget = c["tabla_cats"]
        if tabla.currentRow() < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona una categoría de la lista para editar.")
            return
        self._cargar_categoria_seleccionada_rapida(ambito)
        c["ed_cat_nombre"].setFocus()
        c["ed_cat_nombre"].selectAll()

    def _cancelar_edicion_categoria_rapida(self, ambito: str) -> None:
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        c["tabla_cats"].clearSelection()
        c["tabla_cats"].setCurrentCell(-1, -1)
        c["cmb_cat_plantilla"].setCurrentIndex(0)
        c["ed_cat_nombre"].clear()
        c["ed_cat_presup"].limpiar_monto()
        c["sel_cat_recurrencia"].limpiar()
        c["lbl_cat_modo"].setText("Modo: Crear nueva categoría")

    def _agregar_categoria_rapida(self, ambito: str) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        try:
            frec, dia, mes, fechas_pers = c["sel_cat_recurrencia"].obtener_programacion()
            texto_grp = c["cmb_cat_grupo"].currentText().strip() or "necesidad"
            idx_grp = c["cmb_cat_grupo"].findText(texto_grp)
            grupo_final = (
                str(c["cmb_cat_grupo"].itemData(idx_grp) or texto_grp)
                if idx_grp >= 0
                else texto_grp
            )
            ServicioFinanzas(self.gestor_bd).agregar_categoria(
                nombre=c["ed_cat_nombre"].text(),
                flujo=str(c["cmb_cat_flujo"].currentData() or c["cmb_cat_flujo"].currentText()),
                ambito=ambito,
                grupo_presupuesto=grupo_final,
                presupuesto_mensual=c["ed_cat_presup"].texto_canonico(),
                dia_vencimiento=dia,
                codigo_moneda=c["cmb_cat_moneda"].currentText().strip().upper() or None,
                frecuencia_recurrencia=frec,
                mes_recurrencia=mes,
                fechas_personalizadas=fechas_pers,
            )
            self._cancelar_edicion_categoria_rapida(ambito)
            self._refrescar_tablas_ambito(ambito)
            self.datos_modificados.emit()
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _editar_categoria_rapida(self, ambito: str) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        tabla: QTableWidget = c["tabla_cats"]
        fila = tabla.currentRow()
        if fila < 0 or tabla.item(fila, 0) is None:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona una categoría de la lista para editar.")
            return
        id_categoria = int(tabla.item(fila, 0).text())
        try:
            frec, dia, mes, fechas_pers = c["sel_cat_recurrencia"].obtener_programacion()
            texto_grp = c["cmb_cat_grupo"].currentText().strip() or "necesidad"
            idx_grp = c["cmb_cat_grupo"].findText(texto_grp)
            grupo_final = (
                str(c["cmb_cat_grupo"].itemData(idx_grp) or texto_grp)
                if idx_grp >= 0
                else texto_grp
            )
            ServicioFinanzas(self.gestor_bd).editar_categoria(
                id_categoria=id_categoria,
                nombre=c["ed_cat_nombre"].text(),
                flujo=str(c["cmb_cat_flujo"].currentData() or c["cmb_cat_flujo"].currentText()),
                ambito=ambito,
                grupo_presupuesto=grupo_final,
                presupuesto_mensual=c["ed_cat_presup"].texto_canonico(),
                dia_vencimiento=dia,
                codigo_moneda=c["cmb_cat_moneda"].currentText().strip().upper() or None,
                frecuencia_recurrencia=frec,
                mes_recurrencia=mes,
                fechas_personalizadas=fechas_pers,
            )
            self._refrescar_tablas_ambito(ambito)
            for idx in range(tabla.rowCount()):
                item = tabla.item(idx, 0)
                if item is not None and item.text() == str(id_categoria):
                    tabla.selectRow(idx)
                    break
            self.datos_modificados.emit()
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _eliminar_categoria_rapida(self, ambito: str) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        tabla: QTableWidget = c["tabla_cats"]
        fila = tabla.currentRow()
        if fila < 0:
            return
        try:
            ServicioFinanzas(self.gestor_bd).eliminar_categoria(int(tabla.item(fila, 0).text()))
            self._cancelar_edicion_categoria_rapida(ambito)
            self._refrescar_tablas_ambito(ambito)
            self.datos_modificados.emit()
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def ejecutar_purga_datos(self, conservar_monedas: bool = False) -> Path | None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return None
        ruta_respaldo = self.gestor_bd.purgar_datos_operativos(
            conservar_monedas=conservar_monedas,
            crear_respaldo_previo=True,
        )
        for ambito in ("personal", "negocio"):
            self._cancelar_edicion_cuenta_rapida(ambito)
            self._cancelar_edicion_categoria_rapida(ambito)
        self._cargar_monedas_en_selectores()
        self._refrescar_tablas_ambito("personal")
        self._refrescar_tablas_ambito("negocio")
        self.datos_modificados.emit()
        return ruta_respaldo

    def _confirmar_y_purgar_datos(self) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            QMessageBox.information(
                self,
                "FDC-SKEMA",
                "Desbloquea la bóveda antes de purgar los datos.",
            )
            return
        conservar = self.chk_conservar_monedas_purga.isChecked()
        detalle_monedas = (
            "Se conservará tu catálogo actual de monedas."
            if conservar
            else "Se restablecerán únicamente las 3 monedas base (USD, VES, USDT)."
        )
        respuesta = QMessageBox.question(
            self,
            "Confirmar purga de datos · FDC-SKEMA",
            "Se eliminarán todas las cuentas, categorías, movimientos, contactos, "
            "inventario, metas, deudas, patrimonio, eventos y notas.\n\n"
            f"{detalle_monedas}\n"
            "Tu configuración 2FA y clave API cifrada se conservarán.\n"
            "Se creará automáticamente una copia previa en respaldos_purga/.\n\n"
            "¿Deseas continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if respuesta != QMessageBox.StandardButton.Yes:
            return
        try:
            ruta_respaldo = self.ejecutar_purga_datos(conservar_monedas=conservar)
            texto_respaldo = f"\n\nRespaldo guardado en:\n{ruta_respaldo}" if ruta_respaldo else ""
            QMessageBox.information(
                self,
                "FDC-SKEMA",
                f"Datos purgados correctamente. La aplicación quedó lista para empezar desde cero.{texto_respaldo}",
            )
        except (OSError, ValueError, ErrorBovedaBloqueada) as error:
            QMessageBox.warning(self, "FDC-SKEMA", f"No se pudo completar la purga: {error}")

    def _previsualizar_apariencia(self, *_args) -> None:
        if self._cargando_valores:
            return
        modo = str(self.cmb_tema.currentData() or "sistema")
        self.gestor_ajustes.guardar_bloque(
            {
                "tema": modo,
                "transparencia_widget": self.chk_transparencia_widget.isChecked(),
                "opacidad_widget": self.spn_opacidad_widget.value(),
            }
        )
        if self.gestor_temas is not None:
            self.gestor_temas.aplicar()

    def _previsualizar_tema(self) -> None:
        self._previsualizar_apariencia()

    def _seleccionar_color(self, clave: str) -> None:
        inicial = QColor(self._colores_trabajo.get(clave, COLORES_PERSONALIZADOS_BASE[clave]))
        color = QColorDialog.getColor(
            inicial,
            parent=self,
            options=QColorDialog.ColorDialogOption.DontUseNativeDialog,
        )
        if not color.isValid():
            return
        self._colores_trabajo[clave] = color.name()
        self._actualizar_apariencia_botones_color()
        self.gestor_ajustes.colores_personalizados = self._colores_trabajo
        if str(self.cmb_tema.currentData()) != "personalizado":
            self._cargando_valores = True
            try:
                self._seleccionar_en_combo_por_dato(self.cmb_tema, "personalizado")
            finally:
                self._cargando_valores = False
            self.gestor_ajustes.guardar_valor("tema", "personalizado")
        if self.gestor_temas is not None:
            self.gestor_temas.aplicar()

    def _activar_boveda_cifrada(self) -> None:
        if self.gestor_bd is None:
            return
        clave = self.ed_nueva_clave_boveda.text()
        conf = self.ed_conf_clave_boveda.text()
        if len(clave) < 8:
            QMessageBox.warning(self, "FDC-SKEMA", "La contraseña maestra debe tener al menos 8 caracteres.")
            return
        if clave != conf:
            QMessageBox.warning(self, "FDC-SKEMA", "Las contraseñas no coinciden.")
            return
        try:
            self.gestor_bd.migrar_a_boveda(clave)
            self.gestor_bd.desbloquear_boveda(clave)
            self.ed_nueva_clave_boveda.clear()
            self.ed_conf_clave_boveda.clear()
            self._actualizar_estado_seguridad()
            QMessageBox.information(self, "FDC-SKEMA", "Bóveda cifrada activada y desbloqueada.")
        except (OSError, ValueError, InvalidTag) as error:
            QMessageBox.warning(self, "FDC-SKEMA", f"No se pudo activar la bóveda: {error}")

    def _cambiar_contrasena_boveda(self) -> None:
        if self.gestor_bd is None:
            return
        actual = self.ed_clave_actual.text()
        nueva = self.ed_clave_nueva.text()
        if len(nueva) < 8:
            QMessageBox.warning(self, "FDC-SKEMA", "La nueva contraseña debe tener al menos 8 caracteres.")
            return
        try:
            self.gestor_bd.cambiar_contrasena_boveda(actual, nueva)
            self.ed_clave_actual.clear()
            self.ed_clave_nueva.clear()
            QMessageBox.information(self, "FDC-SKEMA", "Contraseña maestra actualizada correctamente.")
        except (InvalidTag, ValueError, OSError) as error:
            QMessageBox.warning(self, "FDC-SKEMA", f"No se pudo cambiar la contraseña: {error}")

    def _generar_qr_totp(self) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        secreto = generar_secreto_totp()
        self._secreto_totp_temporal = secreto
        uri = construir_uri_totp(secreto, cuenta="usuario", emisor="FDC-SKEMA")
        qr = generar_qr_totp_en_memoria(uri)
        self.ed_secreto_totp.setText(secreto)
        if not qr.isNull():
            self.etiqueta_qr.setPixmap(
                qr.scaled(160, 160, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
        self.ed_codigo_verif_totp.clear()
        self.ed_codigo_verif_totp.setFocus()

    def _confirmar_activar_totp(self) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        secreto = self._secreto_totp_temporal or self.ed_secreto_totp.text().strip()
        if not secreto:
            QMessageBox.warning(self, "FDC-SKEMA", "Primero pulsa «Generar QR 2FA».")
            return
        codigo = self.ed_codigo_verif_totp.text().strip()
        if not verificar_codigo_totp(secreto, codigo):
            QMessageBox.warning(self, "FDC-SKEMA", "El código 2FA no es válido. Inténtalo de nuevo.")
            return
        self.gestor_bd.activar_totp(secreto)
        self._secreto_totp_temporal = ""
        self.ed_codigo_verif_totp.clear()
        self._actualizar_estado_seguridad()
        QMessageBox.information(self, "FDC-SKEMA", "Autenticación 2FA TOTP activada correctamente.")

    def _desactivar_totp(self) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        self.gestor_bd.desactivar_totp()
        self._secreto_totp_temporal = ""
        self.ed_secreto_totp.clear()
        self.etiqueta_qr.clear()
        self.etiqueta_qr.setText("2FA desactivado.")
        self._actualizar_estado_seguridad()

    # ------------------------------------------------------------------
    # Guardado integral
    # ------------------------------------------------------------------
    def _asegurar_monedas_catalogo(self, codigos: tuple[str, ...]) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        servicio_mon = ServicioFinanzas(self.gestor_bd)
        mapa_actual = servicio_mon.obtener_mapa_monedas()
        for cod_m in codigos:
            if not cod_m or cod_m in mapa_actual:
                continue
            meta_m = buscar_moneda_catalogo(cod_m)
            if meta_m is None:
                continue
            try:
                servicio_mon.agregar_moneda(
                    meta_m.codigo, meta_m.nombre, meta_m.simbolo, "1.00", es_principal=False
                )
                mapa_actual[cod_m] = {"codigo": meta_m.codigo}
            except ValueError:
                pass

    def _recolectar_bloque_ajustes(
        self,
        inicio: int,
        fin: int,
        moneda_personal: str,
        moneda_negocio: str,
        moneda_base_visor: str,
        tema_elegido: str,
    ) -> dict[str, object]:
        return {
            "idioma": str(self.cmb_idioma.currentData() or "sistema"),
            "nombre_hogar": self.ed_nombre_hogar.text().strip() or "Mi hogar",
            "ambitos_activos": self.cmb_ambitos.currentData(),
            "modo_oculto": bool(self.cmb_presencia.currentData()),
            "decimales_monto": self.spn_decimales_monto.value(),
            "mostrar_bandeja": self.chk_bandeja.isChecked(),
            "inicio_automatico": self.chk_inicio_automatico.isChecked(),
            "atajo_global_agenda": self.ed_atajo_agenda.keySequence().toString() or "Ctrl+Alt+A",
            "atajo_traer_frente": self.ed_atajo_frente.keySequence().toString() or "Ctrl+Alt+S",
            "atajo_enviar_fondo": self.ed_atajo_fondo.keySequence().toString() or "Ctrl+Alt+F",
            "atajo_repliegue": self.ed_atajo_repliegue.keySequence().toString() or "Esc",
            "atajo_calculadora": self.ed_atajo_calculadora.keySequence().toString() or "Ctrl+Alt+C",
            "itinerario_hora_inicio": inicio,
            "itinerario_hora_fin": fin,
            "territorio": self._codigo_region_actual(),
            "etiqueta_ambito_negocio": self.etiqueta_negocio.currentText(),
            "perfil_personal_nombre": self.ed_perfil_personal_nombre.text().strip(),
            "perfil_personal_identificacion": self.ed_perfil_personal_id.text().strip(),
            "perfil_personal_contacto": self.ed_perfil_personal_contacto.text().strip(),
            "perfil_personal_direccion": self.ed_perfil_personal_direccion.text().strip(),
            "perfil_personal_imagen": self._ruta_imagen_personal,
            "perfil_negocio_nombre": self.ed_perfil_negocio_nombre.text().strip(),
            "perfil_negocio_identificacion": self.ed_perfil_negocio_id.text().strip(),
            "perfil_negocio_contacto": self.ed_perfil_negocio_contacto.text().strip(),
            "perfil_negocio_direccion": self.ed_perfil_negocio_direccion.text().strip(),
            "perfil_negocio_imagen": self._ruta_imagen_negocio,
            "moneda_personal": moneda_personal,
            "moneda_negocio": moneda_negocio,
            "impuesto_predeterminado": formatear_texto_moneda(self.ed_impuesto.texto_canonico()),
            "alerta_inventario_minimo": formatear_texto_moneda(self.ed_umbral_inventario.texto_canonico()),
            "mes_inicio_ejercicio": self.spn_mes_ejercicio.value(),
            "tema": tema_elegido,
            "transparencia_widget": self.chk_transparencia_widget.isChecked(),
            "opacidad_widget": self.spn_opacidad_widget.value(),
            "colores_personalizados": dict(self._colores_trabajo),
            "permiso_internet": self.chk_internet.isChecked(),
            "portal_tasas": str(self.cmb_portal_tasas.currentData() or "global_cripto"),
            "portal_tasas_cripto": str(self.cmb_portal_tasas_cripto.currentData() or "cripto_global"),
            "moneda_base_visor": moneda_base_visor,
            "monedas_visor_superior": [
                str(self.cmb_visor_cfg_1.currentData() or "VES"),
                str(self.cmb_visor_cfg_2.currentData() or "USD"),
                str(self.cmb_visor_cfg_3.currentData() or "USDT"),
            ],
            "url_tasas": self.ed_url_tasas.text().strip(),
            "url_tasas_cripto": self.ed_url_tasas_cripto.text().strip(),
            "frecuencia_tasas": str(self.frecuencia_tasas.currentData() or self.frecuencia_tasas.currentText()),
            "url_motor_ia": self.ed_url_ia.text().strip(),
            "modelo_ia": self.ed_modelo_ia.text().strip(),
            "permiso_ia_analisis": self.chk_ia_analisis.isChecked(),
            "permiso_ia_agenda": self.chk_ia_agenda.isChecked(),
            "permiso_ia_notificaciones": self.chk_ia_notificaciones.isChecked(),
            "voz_habilitada": self.chk_voz_habilitada.isChecked(),
            "voz_dictado_habilitado": self.chk_voz_dictado.isChecked(),
            "atajo_dictar_voz": self.ed_atajo_voz.keySequence().toString() or "Ctrl+Alt+M",
            "voz_confirmacion_hablada": self.chk_voz_confirmacion.isChecked(),
            "voz_alertas_proactivas": self.chk_voz_alertas.isChecked(),
            "voz_minutos_anticipacion": self.spn_voz_anticipacion.value(),
            "voz_horario_silencioso_activo": self.chk_voz_silencio.isChecked(),
            "voz_silencio_inicio": self.tm_voz_silencio_ini.time().toString("HH:mm"),
            "voz_silencio_fin": self.tm_voz_silencio_fin.time().toString("HH:mm"),
            "voz_motor_tts": str(self.cmb_voz_motor_tts.currentData() or "qt_nativo"),
            "voz_ruta_binario_tts": self.ed_voz_bin_tts.text().strip(),
            "voz_motor_stt": str(self.cmb_voz_motor_stt.currentData() or "cli_local"),
            "voz_ruta_binario_stt": self.ed_voz_bin_stt.text().strip(),
            "voz_argumentos_stt": self.ed_voz_args_stt.text().strip(),
            "voz_url_stt_http": self.ed_voz_url_stt.text().strip(),
            "minutos_bloqueo_inactividad": self.spn_minutos_inactividad.value(),
            "web_seo_habilitado": bool(
                self.chk_internet.isChecked() and self.chk_web_seo_habilitado.isChecked()
            ),
            "web_seo_intervalo_minutos": self.spn_seo_intervalo.value(),
        }

    def _guardar_secretos_boveda(self) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        ConfiguracionIA.guardar_clave_api_en_boveda(self.gestor_bd, self.ed_clave_api_ia.text())
        ConfiguracionWebSeo.guardar_secretos_en_boveda(
            self.gestor_bd,
            url_sitio=self.ed_seo_url_sitio.text(),
            credencial_sa_json=self.txt_seo_credencial_json.toPlainText(),
            ga4_property_id=self.ed_seo_ga4_id.text(),
            gsc_site_url=self.ed_seo_gsc_site.text(),
            google_api_key=self.ed_seo_api_key.text(),
        )

    def guardar(self) -> None:
        """Persiste todos los ajustes en JSON atómico y secretos cifrados en bóveda."""
        inicio = self.hora_inicio.value()
        fin = max(inicio, self.hora_fin.value())
        moneda_personal = self.moneda_personal.currentText().strip().upper() or self.gestor_ajustes.moneda_personal
        moneda_negocio = self.moneda_negocio.currentText().strip().upper() or self.gestor_ajustes.moneda_negocio
        moneda_base_visor = str(self.cmb_moneda_base_visor.currentData() or moneda_personal).strip().upper()
        tema_elegido = str(self.cmb_tema.currentData() or "sistema")

        self._asegurar_monedas_catalogo((moneda_personal, moneda_negocio, moneda_base_visor))
        self.gestor_ajustes.guardar_bloque(
            self._recolectar_bloque_ajustes(
                inicio, fin, moneda_personal, moneda_negocio, moneda_base_visor, tema_elegido
            )
        )
        self._guardar_secretos_boveda()
        obtener_compuerta_red().configurar(
            self.chk_internet.isChecked(),
            self.gestor_bd.boveda_desbloqueada if self.gestor_bd is not None else False,
        )
        if self.gestor_temas is not None:
            self.gestor_temas.aplicar()
        establecer_decimales_monto_ui(self.spn_decimales_monto.value())
        obtener_gestor_idioma().establecer_idioma(str(self.cmb_idioma.currentData() or "sistema"))
        self._cerrar_servicio_voz_prueba()
        self.configuracion_aplicada.emit()
        self.accept()


__all__ = ["DialogoConfiguracion"]
