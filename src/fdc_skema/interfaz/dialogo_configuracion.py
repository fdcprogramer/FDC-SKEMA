"""Centro de configuración completo en seis secciones para FDC-SKEMA."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.temas import GestorTemas, pintar_fondo_ventana
from fdc_skema.nucleo.ajustes_sistema import (
    COLORES_PERSONALIZADOS_BASE,
    FRECUENCIAS_TASA_VALIDAS,
    GestorAjustes,
    TEMAS_VALIDOS,
)
from fdc_skema.nucleo.base_datos import (
    ErrorBovedaBloqueada,
    GestorBaseDatos,
    formatear_texto_moneda,
)
from fdc_skema.nucleo.compuerta_red import (
    ErrorRedBloqueada,
    detectar_territorio_sistema,
    obtener_compuerta_red,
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
        self._cargando_valores = False
        self._divisores_config: dict[str, QSplitter] = {}

        self.setObjectName("dialogoConfiguracion")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        if self.gestor_temas is not None:
            self.gestor_temas.tema_cambiado.connect(self.update)
        self.setWindowTitle("Configuración · FDC-SKEMA")
        self.resize(860, 600)

        raiz = QVBoxLayout(self)
        self.pestanas = QTabWidget()
        raiz.addWidget(self.pestanas, 1)

        self._general = self._crear_general()
        self._personal = self._crear_personal()
        self._negocio = self._crear_negocio()
        self._apariencia = self._crear_apariencia()
        self._integracion = self._crear_integracion()
        self._seguridad = self._crear_seguridad()

        self.pestanas.addTab(self._general, "General")
        self.pestanas.addTab(self._personal, "Personal")
        self.pestanas.addTab(self._negocio, "Negocio")
        self.pestanas.addTab(self._apariencia, "Apariencia")
        self.pestanas.addTab(self._integracion, "Integración")
        self.pestanas.addTab(self._seguridad, "Seguridad")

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

        self.hora_inicio = QSpinBox()
        self.hora_inicio.setRange(0, 23)
        self.hora_inicio.setSuffix(":00 hrs")
        self.hora_fin = QSpinBox()
        self.hora_fin.setRange(0, 23)
        self.hora_fin.setSuffix(":00 hrs")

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

        formulario.addRow("Nombre del hogar:", self.ed_nombre_hogar)
        formulario.addRow("Ámbitos activos:", self.cmb_ambitos)
        formulario.addRow("Modo de presencia:", self.cmb_presencia)
        formulario.addRow("", self.chk_bandeja)
        formulario.addRow("Inicio del sistema:", self.chk_inicio_automatico)
        formulario.addRow("Atajo global agenda:", fila_agenda)
        formulario.addRow("Traer widget encima:", fila_frente)
        formulario.addRow("Enviar widget al fondo:", fila_fondo)
        formulario.addRow("Atajo salir/replegar:", fila_repliegue)
        formulario.addRow("Inicio del itinerario:", self.hora_inicio)
        formulario.addRow("Fin del itinerario:", self.hora_fin)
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

        caja_cuentas = QGroupBox("Cuentas rápidas")
        lay_cuentas = QVBoxLayout(caja_cuentas)
        fila_cta = QHBoxLayout()
        ed_cta_nombre = QLineEdit()
        ed_cta_nombre.setPlaceholderText("Nombre de cuenta")
        cmb_cta_tipo = QComboBox()
        cmb_cta_tipo.addItems(list(TIPOS_CUENTA))
        cmb_cta_moneda = QComboBox()
        cmb_cta_moneda.setEditable(True)
        ed_cta_saldo = QLineEdit("0.00")
        ed_cta_saldo.setPlaceholderText("Saldo inicial")
        btn_cta_agregar = QPushButton("Agregar")
        btn_cta_editar = QPushButton("Guardar cambios")
        btn_cta_eliminar = QPushButton("Eliminar")
        fila_cta.addWidget(ed_cta_nombre, 2)
        fila_cta.addWidget(cmb_cta_tipo, 1)
        fila_cta.addWidget(cmb_cta_moneda, 1)
        fila_cta.addWidget(ed_cta_saldo, 1)
        lay_cuentas.addLayout(fila_cta)
        fila_cta_btn = QHBoxLayout()
        fila_cta_btn.addStretch(1)
        fila_cta_btn.addWidget(btn_cta_eliminar)
        fila_cta_btn.addWidget(btn_cta_editar)
        fila_cta_btn.addWidget(btn_cta_agregar)
        lay_cuentas.addLayout(fila_cta_btn)
        tabla_cuentas = _crear_tabla_compacta(["ID", "Cuenta", "Tipo", "Moneda", "Saldo inicial"])
        tabla_cuentas.setColumnHidden(0, True)
        lay_cuentas.addWidget(tabla_cuentas, 1)

        caja_cats = QGroupBox("Categorías, presupuesto y vencimientos")
        lay_cats = QVBoxLayout(caja_cats)
        fila_cat = QHBoxLayout()
        ed_cat_nombre = QLineEdit()
        ed_cat_nombre.setPlaceholderText("Nombre categoría")
        cmb_cat_flujo = QComboBox()
        cmb_cat_flujo.addItems(list(FLUJOS_CATEGORIA))
        cmb_cat_grupo = QComboBox()
        cmb_cat_grupo.addItems(list(GRUPOS_PRESUPUESTO))
        ed_cat_presup = QLineEdit("0.00")
        ed_cat_presup.setPlaceholderText("Tope mensual")
        spn_cat_dia = QSpinBox()
        spn_cat_dia.setRange(0, 31)
        spn_cat_dia.setSpecialValueText("Sin día")
        fila_cat.addWidget(ed_cat_nombre, 2)
        fila_cat.addWidget(cmb_cat_flujo, 1)
        fila_cat.addWidget(cmb_cat_grupo, 1)
        fila_cat.addWidget(ed_cat_presup, 1)
        fila_cat.addWidget(spn_cat_dia, 1)
        lay_cats.addLayout(fila_cat)
        fila_cat_btn = QHBoxLayout()
        btn_cat_agregar = QPushButton("Agregar")
        btn_cat_editar = QPushButton("Guardar cambios")
        btn_cat_eliminar = QPushButton("Eliminar")
        fila_cat_btn.addStretch(1)
        fila_cat_btn.addWidget(btn_cat_eliminar)
        fila_cat_btn.addWidget(btn_cat_editar)
        fila_cat_btn.addWidget(btn_cat_agregar)
        lay_cats.addLayout(fila_cat_btn)
        tabla_cats = _crear_tabla_compacta(["ID", "Categoría", "Flujo", "Grupo", "Tope", "Día fijo"])
        tabla_cats.setColumnHidden(0, True)
        lay_cats.addWidget(tabla_cats, 1)

        divisor.addWidget(caja_cuentas)
        divisor.addWidget(caja_cats)
        if not self.gestor_ajustes.obtener_tamanos_divisor(nombre_divisor):
            divisor.setSizes([380, 420])

        btn_cta_agregar.clicked.connect(lambda: self._agregar_cuenta_rapida(ambito))
        btn_cta_editar.clicked.connect(lambda: self._editar_cuenta_rapida(ambito))
        btn_cta_eliminar.clicked.connect(lambda: self._eliminar_cuenta_rapida(ambito))
        tabla_cuentas.itemSelectionChanged.connect(
            lambda: self._cargar_cuenta_seleccionada_rapida(ambito)
        )
        btn_cat_agregar.clicked.connect(lambda: self._agregar_categoria_rapida(ambito))
        btn_cat_editar.clicked.connect(lambda: self._editar_categoria_rapida(ambito))
        btn_cat_eliminar.clicked.connect(lambda: self._eliminar_categoria_rapida(ambito))
        tabla_cats.itemSelectionChanged.connect(
            lambda: self._cargar_categoria_seleccionada_rapida(ambito)
        )

        controles.update(
            {
                "ed_cta_nombre": ed_cta_nombre,
                "cmb_cta_tipo": cmb_cta_tipo,
                "cmb_cta_moneda": cmb_cta_moneda,
                "ed_cta_saldo": ed_cta_saldo,
                "btn_cta_editar": btn_cta_editar,
                "tabla_cuentas": tabla_cuentas,
                "ed_cat_nombre": ed_cat_nombre,
                "cmb_cat_flujo": cmb_cat_flujo,
                "cmb_cat_grupo": cmb_cat_grupo,
                "ed_cat_presup": ed_cat_presup,
                "spn_cat_dia": spn_cat_dia,
                "btn_cat_editar": btn_cat_editar,
                "tabla_cats": tabla_cats,
            }
        )
        return divisor, controles

    def _crear_personal(self) -> QWidget:
        panel = QWidget()
        raiz = QVBoxLayout(panel)
        formulario = QFormLayout()
        self.moneda_personal = QComboBox()
        self.moneda_personal.setEditable(True)
        formulario.addRow("Moneda base personal:", self.moneda_personal)
        raiz.addLayout(formulario)

        divisor, controles = self._crear_panel_gestion_ambito("personal", "config_personal_divisor")
        self._ctrl_personal = controles
        raiz.addWidget(divisor, 1)
        return panel

    def _crear_negocio(self) -> QWidget:
        panel = QWidget()
        raiz = QVBoxLayout(panel)
        formulario = QFormLayout()
        self.etiqueta_negocio = QComboBox()
        self.etiqueta_negocio.addItems(["Negocio", "Empresa"])
        self.moneda_negocio = QComboBox()
        self.moneda_negocio.setEditable(True)
        self.ed_impuesto = QLineEdit("0.00")
        self.ed_umbral_inventario = QLineEdit("0.00")
        self.spn_mes_ejercicio = QSpinBox()
        self.spn_mes_ejercicio.setRange(1, 12)
        formulario.addRow("Etiqueta visible:", self.etiqueta_negocio)
        formulario.addRow("Moneda operativa:", self.moneda_negocio)
        formulario.addRow("Impuesto predeterminado (%):", self.ed_impuesto)
        formulario.addRow("Umbral mínimo de inventario:", self.ed_umbral_inventario)
        formulario.addRow("Mes de inicio del ejercicio:", self.spn_mes_ejercicio)
        raiz.addLayout(formulario)

        divisor, controles = self._crear_panel_gestion_ambito("negocio", "config_negocio_divisor")
        self._ctrl_negocio = controles
        raiz.addWidget(divisor, 1)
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
        self.spn_opacidad_widget.valueChanged.connect(self._previsualizar_apariencia)

        formulario.addRow("Modo de apariencia:", self.cmb_tema)
        formulario.addRow("", self.chk_transparencia_widget)
        formulario.addRow("Opacidad del cristal:", self.spn_opacidad_widget)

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
        self.ed_url_tasas = QLineEdit()
        self.ed_url_tasas.setPlaceholderText("https://.../rates")
        self.frecuencia_tasas = QComboBox()
        self.frecuencia_tasas.addItems(list(FRECUENCIAS_TASA_VALIDAS))
        self.boton_actualizar_tasas = QPushButton("Actualizar tasas ahora")
        self.boton_actualizar_tasas.clicked.connect(self._actualizar_tasas_ahora)
        fila_tasas = QHBoxLayout()
        fila_tasas.addWidget(self.frecuencia_tasas, 1)
        fila_tasas.addWidget(self.boton_actualizar_tasas)
        form_red.addRow(self.chk_internet)
        form_red.addRow("URL de tasas JSON:", self.ed_url_tasas)
        form_red.addRow("Frecuencia:", fila_tasas)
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

    def _refrescar_tablas_ambito(self, ambito: str) -> None:
        controles = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        tabla_cuentas: QTableWidget = controles["tabla_cuentas"]
        tabla_cats: QTableWidget = controles["tabla_cats"]
        tabla_cuentas.setRowCount(0)
        tabla_cats.setRowCount(0)
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        servicio = ServicioFinanzas(self.gestor_bd)
        for fila in servicio.listar_cuentas(solo_activas=False, ambito=ambito):
            i = tabla_cuentas.rowCount()
            tabla_cuentas.insertRow(i)
            item_id = QTableWidgetItem(str(fila["id"]))
            item_id.setData(Qt.ItemDataRole.UserRole, (str(fila["tipo"]), bool(fila["activa"])))
            tabla_cuentas.setItem(i, 0, item_id)
            tabla_cuentas.setItem(i, 1, QTableWidgetItem(str(fila["nombre"])))
            tabla_cuentas.setItem(i, 2, QTableWidgetItem(str(fila["tipo"]).capitalize()))
            tabla_cuentas.setItem(i, 3, QTableWidgetItem(str(fila["codigo_moneda"])))
            tabla_cuentas.setItem(i, 4, QTableWidgetItem(str(fila["saldo_inicial"])))
        for fila in servicio.listar_categorias(ambito=ambito):
            i = tabla_cats.rowCount()
            tabla_cats.insertRow(i)
            item_id = QTableWidgetItem(str(fila["id"]))
            item_id.setData(
                Qt.ItemDataRole.UserRole,
                (
                    str(fila["flujo"]),
                    str(fila["grupo_presupuesto"]),
                    int(fila["dia_vencimiento"] or 0),
                ),
            )
            tabla_cats.setItem(i, 0, item_id)
            tabla_cats.setItem(i, 1, QTableWidgetItem(str(fila["nombre"])))
            tabla_cats.setItem(i, 2, QTableWidgetItem(str(fila["flujo"]).capitalize()))
            tabla_cats.setItem(i, 3, QTableWidgetItem(str(fila["grupo_presupuesto"]).capitalize()))
            tabla_cats.setItem(i, 4, QTableWidgetItem(str(fila["presupuesto_mensual"])))
            dia = fila["dia_vencimiento"]
            tabla_cats.setItem(i, 5, QTableWidgetItem(str(dia) if dia else "—"))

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
            self.ed_nombre_hogar.setText(a.nombre_hogar)
            self._seleccionar_en_combo_por_dato(self.cmb_ambitos, a.ambitos_activos)
            self._seleccionar_en_combo_por_dato(self.cmb_presencia, a.modo_oculto)
            self.chk_bandeja.setChecked(a.mostrar_bandeja)
            self.chk_inicio_automatico.setChecked(a.inicio_automatico)
            self.ed_atajo_agenda.setKeySequence(QKeySequence(a.atajo_global_agenda))
            self.ed_atajo_frente.setKeySequence(QKeySequence(a.atajo_traer_frente))
            self.ed_atajo_fondo.setKeySequence(QKeySequence(a.atajo_enviar_fondo))
            self.ed_atajo_repliegue.setKeySequence(QKeySequence(a.atajo_repliegue))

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
            self.ed_impuesto.setText(formatear_texto_moneda(a.impuesto_predeterminado))
            self.ed_umbral_inventario.setText(formatear_texto_moneda(a.alerta_inventario_minimo))
            self.spn_mes_ejercicio.setValue(a.mes_inicio_ejercicio)

            self._seleccionar_en_combo_por_dato(self.cmb_tema, a.tema)
            self.chk_transparencia_widget.setChecked(a.transparencia_widget)
            self.spn_opacidad_widget.setValue(a.opacidad_widget)
            self._colores_trabajo = dict(a.colores_personalizados)
            self._actualizar_apariencia_botones_color()

            self.chk_internet.setChecked(a.permiso_internet)
            self.ed_url_tasas.setText(a.url_tasas)
            self.frecuencia_tasas.setCurrentText(a.frecuencia_tasas)
            self.ed_url_ia.setText(a.url_motor_ia)
            self.ed_modelo_ia.setText(a.modelo_ia)
            self.chk_ia_analisis.setChecked(a.permiso_ia_analisis)
            self.chk_ia_agenda.setChecked(a.permiso_ia_agenda)
            self.chk_ia_notificaciones.setChecked(a.permiso_ia_notificaciones)
            self.spn_minutos_inactividad.setValue(a.minutos_bloqueo_inactividad)

            if self._bd_disponible() and self.gestor_bd is not None:
                cfg_ia = ConfiguracionIA.desde_entorno(a, self.gestor_bd)
                self.ed_clave_api_ia.setText(cfg_ia.clave_api)
            else:
                self.ed_clave_api_ia.clear()

            self._cargar_monedas_en_selectores()
            self._refrescar_tablas_ambito("personal")
            self._refrescar_tablas_ambito("negocio")
            self._actualizar_estado_seguridad()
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

    def _actualizar_tasas_ahora(self) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            QMessageBox.information(self, "FDC-SKEMA", "Desbloquea la bóveda para actualizar tasas.")
            return
        url = self.ed_url_tasas.text().strip()
        if not url:
            QMessageBox.warning(self, "FDC-SKEMA", "Indica la URL JSON de tasas de cambio.")
            return
        compuerta = obtener_compuerta_red()
        compuerta.configurar(self.chk_internet.isChecked(), self._bd_disponible())
        try:
            tasas = compuerta.obtener_tasas_remotas(url)
            total = ServicioFinanzas(self.gestor_bd).actualizar_tasas_monedas(tasas)
            QMessageBox.information(self, "FDC-SKEMA", f"Tasas actualizadas: {total}.")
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
        indice_tipo = c["cmb_cta_tipo"].findText(tipo_real)
        if indice_tipo >= 0:
            c["cmb_cta_tipo"].setCurrentIndex(indice_tipo)
        c["cmb_cta_moneda"].setCurrentText(tabla.item(fila, 3).text())
        c["ed_cta_saldo"].setText(tabla.item(fila, 4).text())

    def _agregar_cuenta_rapida(self, ambito: str) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        try:
            ServicioFinanzas(self.gestor_bd).agregar_cuenta(
                nombre=c["ed_cta_nombre"].text(),
                tipo=c["cmb_cta_tipo"].currentText(),
                ambito=ambito,
                codigo_moneda=c["cmb_cta_moneda"].currentText().strip().upper(),
                saldo_inicial=c["ed_cta_saldo"].text().strip() or "0.00",
            )
            c["ed_cta_nombre"].clear()
            c["ed_cta_saldo"].setText("0.00")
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
                tipo=c["cmb_cta_tipo"].currentText(),
                ambito=ambito,
                codigo_moneda=c["cmb_cta_moneda"].currentText().strip().upper(),
                activa=activa,
                saldo_inicial=c["ed_cta_saldo"].text().strip() or "0.00",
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
            self._refrescar_tablas_ambito(ambito)
            self.datos_modificados.emit()
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))

    def _cargar_categoria_seleccionada_rapida(self, ambito: str) -> None:
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        tabla: QTableWidget = c["tabla_cats"]
        fila = tabla.currentRow()
        if fila < 0 or tabla.item(fila, 0) is None:
            return
        datos_extra = tabla.item(fila, 0).data(Qt.ItemDataRole.UserRole)
        flujo_real = str(datos_extra[0]) if isinstance(datos_extra, tuple) and datos_extra else ""
        grupo_real = str(datos_extra[1]) if isinstance(datos_extra, tuple) and len(datos_extra) > 1 else ""
        dia_real = int(datos_extra[2]) if isinstance(datos_extra, tuple) and len(datos_extra) > 2 else 0
        c["ed_cat_nombre"].setText(tabla.item(fila, 1).text())
        idx_flujo = c["cmb_cat_flujo"].findText(flujo_real)
        if idx_flujo >= 0:
            c["cmb_cat_flujo"].setCurrentIndex(idx_flujo)
        idx_grupo = c["cmb_cat_grupo"].findText(grupo_real)
        if idx_grupo >= 0:
            c["cmb_cat_grupo"].setCurrentIndex(idx_grupo)
        c["ed_cat_presup"].setText(tabla.item(fila, 4).text())
        c["spn_cat_dia"].setValue(dia_real)

    def _agregar_categoria_rapida(self, ambito: str) -> None:
        if not self._bd_disponible() or self.gestor_bd is None:
            return
        c = self._ctrl_personal if ambito == "personal" else self._ctrl_negocio
        dia = c["spn_cat_dia"].value() or None
        try:
            ServicioFinanzas(self.gestor_bd).agregar_categoria(
                nombre=c["ed_cat_nombre"].text(),
                flujo=c["cmb_cat_flujo"].currentText(),
                ambito=ambito,
                grupo_presupuesto=c["cmb_cat_grupo"].currentText(),
                presupuesto_mensual=c["ed_cat_presup"].text().strip() or "0.00",
                dia_vencimiento=dia,
            )
            c["ed_cat_nombre"].clear()
            c["ed_cat_presup"].setText("0.00")
            c["spn_cat_dia"].setValue(0)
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
        dia = c["spn_cat_dia"].value() or None
        try:
            ServicioFinanzas(self.gestor_bd).editar_categoria(
                id_categoria=id_categoria,
                nombre=c["ed_cat_nombre"].text(),
                flujo=c["cmb_cat_flujo"].currentText(),
                ambito=ambito,
                grupo_presupuesto=c["cmb_cat_grupo"].currentText(),
                presupuesto_mensual=c["ed_cat_presup"].text().strip() or "0.00",
                dia_vencimiento=dia,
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
        for controles in (self._ctrl_personal, self._ctrl_negocio):
            controles["ed_cta_nombre"].clear()
            controles["ed_cta_saldo"].setText("0.00")
            controles["ed_cat_nombre"].clear()
            controles["ed_cat_presup"].setText("0.00")
            controles["spn_cat_dia"].setValue(0)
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
        color = QColorDialog.getColor(inicial, parent=self)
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
    def guardar(self) -> None:
        inicio = self.hora_inicio.value()
        fin = max(inicio, self.hora_fin.value())
        moneda_personal = self.moneda_personal.currentText().strip().upper() or self.gestor_ajustes.moneda_personal
        moneda_negocio = self.moneda_negocio.currentText().strip().upper() or self.gestor_ajustes.moneda_negocio
        tema_elegido = str(self.cmb_tema.currentData() or "sistema")

        self.gestor_ajustes.guardar_bloque(
            {
                "nombre_hogar": self.ed_nombre_hogar.text().strip() or "Mi hogar",
                "ambitos_activos": self.cmb_ambitos.currentData(),
                "modo_oculto": bool(self.cmb_presencia.currentData()),
                "mostrar_bandeja": self.chk_bandeja.isChecked(),
                "inicio_automatico": self.chk_inicio_automatico.isChecked(),
                "atajo_global_agenda": self.ed_atajo_agenda.keySequence().toString() or "Ctrl+Alt+A",
                "atajo_traer_frente": self.ed_atajo_frente.keySequence().toString() or "Ctrl+Alt+S",
                "atajo_enviar_fondo": self.ed_atajo_fondo.keySequence().toString() or "Ctrl+Alt+F",
                "atajo_repliegue": self.ed_atajo_repliegue.keySequence().toString() or "Esc",
                "itinerario_hora_inicio": inicio,
                "itinerario_hora_fin": fin,
                "territorio": self._codigo_region_actual(),
                "etiqueta_ambito_negocio": self.etiqueta_negocio.currentText(),
                "moneda_personal": moneda_personal,
                "moneda_negocio": moneda_negocio,
                "impuesto_predeterminado": formatear_texto_moneda(self.ed_impuesto.text()),
                "alerta_inventario_minimo": formatear_texto_moneda(self.ed_umbral_inventario.text()),
                "mes_inicio_ejercicio": self.spn_mes_ejercicio.value(),
                "tema": tema_elegido,
                "transparencia_widget": self.chk_transparencia_widget.isChecked(),
                "opacidad_widget": self.spn_opacidad_widget.value(),
                "colores_personalizados": dict(self._colores_trabajo),
                "permiso_internet": self.chk_internet.isChecked(),
                "url_tasas": self.ed_url_tasas.text().strip(),
                "frecuencia_tasas": self.frecuencia_tasas.currentText(),
                "url_motor_ia": self.ed_url_ia.text().strip(),
                "modelo_ia": self.ed_modelo_ia.text().strip(),
                "permiso_ia_analisis": self.chk_ia_analisis.isChecked(),
                "permiso_ia_agenda": self.chk_ia_agenda.isChecked(),
                "permiso_ia_notificaciones": self.chk_ia_notificaciones.isChecked(),
                "minutos_bloqueo_inactividad": self.spn_minutos_inactividad.value(),
            }
        )

        if self._bd_disponible() and self.gestor_bd is not None:
            ConfiguracionIA.guardar_clave_api_en_boveda(
                self.gestor_bd,
                self.ed_clave_api_ia.text(),
            )

        obtener_compuerta_red().configurar(
            self.chk_internet.isChecked(),
            self.gestor_bd.boveda_desbloqueada if self.gestor_bd is not None else False,
        )
        if self.gestor_temas is not None:
            self.gestor_temas.aplicar()
        self.configuracion_aplicada.emit()
        self.accept()


__all__ = ["DialogoConfiguracion"]
