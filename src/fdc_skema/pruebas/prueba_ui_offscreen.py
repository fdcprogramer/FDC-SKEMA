"""Batería hermética offscreen de interfaz, temas, bóveda 2FA, QSplitter e IPC."""

from __future__ import annotations

import os
import shutil
import time
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from decimal import Decimal

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QKeyEvent, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QSplitter, QTabBar

from fdc_skema import asegurar_desktop_file, sincronizar_autostart_escritorio
from fdc_skema.interfaz.componentes.calculadora_contable import evaluar_expresion_contable
from fdc_skema.interfaz.componentes.lienzo_cuaderno import LienzoCuaderno
from fdc_skema.interfaz.dialogo_configuracion import DialogoConfiguracion
from fdc_skema.interfaz.dialogo_desbloqueo import DialogoDesbloqueo
from fdc_skema.interfaz.temas import (
    GestorTemas,
    PALETAS_FIJAS,
    construir_qss,
    construir_qss_widget_flotante,
)
from fdc_skema.interfaz.ventana_espacio_trabajo import VentanaEspacioTrabajo
from fdc_skema.interfaz.widget_calendario import (
    WidgetCalendarioEscritorio,
    calcular_geometria_en_pantalla,
)
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import GestorBaseDatos
from fdc_skema.nucleo.gestor_atajos import (
    COMANDO_ABRIR_NEGOCIO,
    COMANDO_ABRIR_PERSONAL,
    COMANDO_ALTERNAR_AGENDA,
    COMANDO_BLOQUEAR_BOVEDA,
    COMANDO_ENVIAR_FONDO,
    COMANDO_PLEGAR_AGENDA,
    COMANDO_TRAER_FRENTE,
    GestorAtajos,
)
from fdc_skema.nucleo.rutas_sistema import obtener_ruta_autostart, obtener_ruta_desktop
from fdc_skema.nucleo.seguridad_boveda import generar_codigo_totp, generar_secreto_totp
from fdc_skema.nucleo.servicio_agenda import ServicioAgenda
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas
from fdc_skema.nucleo.servicio_ia import ConfiguracionIA


def _asegurar(condicion: bool, mensaje: str) -> None:
    if not condicion:
        raise AssertionError(mensaje)


def _procesar_eventos(app: QApplication, repeticiones: int = 10) -> None:
    for _ in range(repeticiones):
        app.processEvents()
        time.sleep(0.01)


def _verificar_splitters_no_colapsables(raiz: object, etiqueta: str) -> list[QSplitter]:
    divisores = raiz.findChildren(QSplitter)
    _asegurar(bool(divisores), f"No se encontraron QSplitter en {etiqueta}.")
    for divisor in divisores:
        _asegurar(
            divisor.childrenCollapsible() is False,
            f"Un QSplitter en {etiqueta} permite colapsar hijos.",
        )
    return divisores


def main() -> None:
    base_tmp = Path("/tmp/fdc_skema_prueba_ui_offscreen")
    respaldo_entorno = {
        clave: os.environ.get(clave)
        for clave in (
            "XDG_DATA_HOME",
            "XDG_CONFIG_HOME",
            "XDG_RUNTIME_DIR",
            "DBUS_SESSION_BUS_ADDRESS",
        )
    }

    if base_tmp.exists():
        shutil.rmtree(base_tmp, ignore_errors=True)
    dir_datos = base_tmp / "datos"
    dir_config = base_tmp / "config"
    dir_runtime = base_tmp / "runtime"
    for carpeta in (dir_datos, dir_config, dir_runtime):
        carpeta.mkdir(parents=True, exist_ok=True)

    os.environ["XDG_DATA_HOME"] = str(dir_datos)
    os.environ["XDG_CONFIG_HOME"] = str(dir_config)
    os.environ["XDG_RUNTIME_DIR"] = str(dir_runtime)
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = ""

    gestor_bd: GestorBaseDatos | None = None
    gestor_atajos: GestorAtajos | None = None

    try:
        ruta_bd = dir_datos / "ui.sqlite3"
        ruta_boveda = dir_datos / "ui.boveda"
        ruta_ajustes = dir_config / "ajustes.json"

        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)
        _asegurar(app.quitOnLastWindowClosed() is False, "quitOnLastWindowClosed no quedó en False.")

        ajustes = GestorAjustes(ruta_ajustes)

        # ------------------------------------------------------------------
        # Bloque 1: archivo .desktop y 5 modos de apariencia
        # ------------------------------------------------------------------
        asegurar_desktop_file("Ctrl+Alt+A")
        ruta_desktop = obtener_ruta_desktop()
        _asegurar(ruta_desktop.exists(), "No se generó com.fdcautos.skema.desktop en XDG_DATA_HOME temporal.")
        contenido_desktop = ruta_desktop.read_text(encoding="utf-8")
        _asegurar("--alternar-agenda" in contenido_desktop, "Falta --alternar-agenda en el archivo .desktop.")
        _asegurar(
            "[Desktop Action AlternarAgenda]" in contenido_desktop,
            "Falta [Desktop Action AlternarAgenda] en el archivo .desktop.",
        )

        _asegurar(ajustes.tema == "sistema", "El tema por defecto no es 'sistema'.")
        gestor_temas = GestorTemas(
            app,
            lambda: ajustes.tema,
            lambda: ajustes.colores_personalizados,
        )
        colores_propios = {
            "fondo": "#101828",
            "panel": "#1D2939",
            "texto": "#F9FAFB",
            "acento": "#10B981",
        }
        ajustes.colores_personalizados = colores_propios

        for modo in ("sistema", "claro", "oscuro", "alto_contraste", "personalizado"):
            ajustes.tema = modo
            gestor_temas.aplicar()
            qss = app.styleSheet()
            _asegurar(bool(qss.strip()), f"La hoja de estilos quedó vacía en modo '{modo}'.")
            if modo in PALETAS_FIJAS:
                acento_esperado = PALETAS_FIJAS[modo]["acento"]
                _asegurar(
                    acento_esperado in qss,
                    f"El acento {acento_esperado} no aparece en el modo '{modo}'.",
                )
            elif modo == "personalizado":
                _asegurar(
                    "#10B981" in qss,
                    "El acento personalizado #10B981 no aparece en el QSS.",
                )
            qss_flotante = construir_qss_widget_flotante(
                gestor_temas.paleta_activa(),
                transparencia=True,
                opacidad=82,
            )
            _asegurar(
                "rgba(" in qss_flotante,
                f"El estilo translúcido del widget no incluye rgba( en modo '{modo}'.",
            )
            for selector in ("QStackedWidget", "QSplitter", "QSizeGrip"):
                _asegurar(
                    selector in qss_flotante,
                    f"Falta limpieza transparente de {selector} en construir_qss_widget_flotante.",
                )

        # Verificar Tema Claro 100% blanco en QPalette global
        ajustes.tema = "claro"
        gestor_temas.aplicar()
        _asegurar(
            app.palette().color(QPalette.ColorRole.Base).name().lower() == "#ffffff",
            "En Tema Claro QApplication.palette().Base debe ser #ffffff.",
        )

        ajustes.tema = "sistema"
        gestor_temas.aplicar()
        paleta_sys = gestor_temas.paleta_activa()
        _asegurar(
            paleta_sys.borde.lower() != paleta_sys.panel.lower(),
            f"El borde ({paleta_sys.borde}) colapsó al mismo color del panel ({paleta_sys.panel}).",
        )
        qss_cristal = construir_qss(paleta_sys, transparencia=True, opacidad_ventana=62)
        for selector in ("QCalendarWidget", "#ventanaEspacioTrabajo", "QCheckBox::indicator:checked"):
            _asegurar(
                selector in qss_cristal,
                f"Falta estilizado de {selector} en construir_qss(..., transparencia=True).",
            )
        qss_flotante_check = construir_qss_widget_flotante(paleta_sys, transparencia=True, opacidad=28)
        _asegurar(
            "QCheckBox::indicator:checked" in qss_flotante_check,
            "Falta estilizado de QCheckBox::indicator:checked en construir_qss_widget_flotante.",
        )
        svgs_marca = list(dir_runtime.glob("fdc-skema-marca-*.svg"))
        _asegurar(bool(svgs_marca), "No se generó el icono SVG de marca en XDG_RUNTIME_DIR temporal.")
        print("OK [1/7]: quitOnLastWindowClosed(False), .desktop KDE y 5 modos de apariencia.")

        # ------------------------------------------------------------------
        # Bloque 2: DialogoDesbloqueo (Modo Búnker + 2FA TOTP)
        # ------------------------------------------------------------------
        gestor_bd = GestorBaseDatos(ruta_bd, ruta_boveda)
        dialogo_creacion = DialogoDesbloqueo(gestor_bd, modo_creacion=True)

        # Contraseña corta rechazada
        dialogo_creacion.campo_contrasena.setText("corta")
        dialogo_creacion.campo_confirmacion.setText("corta")
        dialogo_creacion._procesar_envio()
        _asegurar(not gestor_bd.tiene_boveda, "Se creó bóveda con contraseña menor a 8 caracteres.")

        # Confirmación distinta rechazada
        dialogo_creacion.campo_contrasena.setText("ClaveMaestra#2026")
        dialogo_creacion.campo_confirmacion.setText("OtraClave#2026")
        dialogo_creacion._procesar_envio()
        _asegurar(not gestor_bd.tiene_boveda, "Se creó bóveda con contraseñas no coincidentes.")

        # Creación válida
        dialogo_creacion.campo_contrasena.setText("ClaveMaestra#2026")
        dialogo_creacion.campo_confirmacion.setText("ClaveMaestra#2026")
        dialogo_creacion._procesar_envio()
        _asegurar(
            gestor_bd.tiene_boveda and gestor_bd.boveda_desbloqueada,
            "No se creó y desbloqueó correctamente la bóveda cifrada.",
        )

        secreto_totp = generar_secreto_totp()
        gestor_bd.activar_totp(secreto_totp)
        gestor_bd.bloquear_boveda()
        _asegurar(not gestor_bd.boveda_desbloqueada, "La bóveda no se bloqueó.")

        # Desbloqueo fallido y cancelación en paso 2FA (re-bloqueo obligatorio)
        dialogo_acceso = DialogoDesbloqueo(gestor_bd, modo_creacion=False)
        dialogo_acceso.campo_contrasena.setText("ClaveIncorrecta")
        dialogo_acceso._procesar_envio()
        _asegurar(not gestor_bd.boveda_desbloqueada, "Se aceptó una contraseña incorrecta.")

        dialogo_acceso.campo_contrasena.setText("ClaveMaestra#2026")
        dialogo_acceso._procesar_envio()
        _asegurar(
            dialogo_acceso._pendiente_2fa and not dialogo_acceso.campo_totp.isHidden(),
            "No se activó el paso 2FA tras contraseña válida.",
        )
        dialogo_acceso.reject()
        _asegurar(
            not gestor_bd.boveda_desbloqueada,
            "Cancelar en el paso 2FA dejó la bóveda desbloqueada.",
        )

        # Desbloqueo completo con TOTP válido
        dialogo_acceso_ok = DialogoDesbloqueo(gestor_bd, modo_creacion=False)
        dialogo_acceso_ok.campo_contrasena.setText("ClaveMaestra#2026")
        dialogo_acceso_ok._procesar_envio()
        _asegurar(dialogo_acceso_ok._pendiente_2fa, "Falta estado pendiente 2FA.")
        dialogo_acceso_ok.campo_totp.setText(generar_codigo_totp(secreto_totp))
        dialogo_acceso_ok._procesar_envio()
        _asegurar(
            gestor_bd.boveda_desbloqueada and not dialogo_acceso_ok._pendiente_2fa,
            "No se completó el desbloqueo con código 2FA TOTP válido.",
        )

        # Opción segura 'Iniciar base nueva…' sobre bóveda auxiliar
        dir_aux = base_tmp / "aux"
        dir_aux.mkdir(parents=True, exist_ok=True)
        bd_aux = GestorBaseDatos(dir_aux / "aux.sqlite3", dir_aux / "aux.boveda")
        bd_aux.crear_boveda_nueva("ClaveTemporal#2026")
        _asegurar(bd_aux.tiene_boveda, "La bóveda auxiliar no se creó.")
        dialogo_aux = DialogoDesbloqueo(bd_aux, modo_creacion=False)
        _asegurar(hasattr(dialogo_aux, "boton_base_nueva"), "Falta el botón 'Iniciar base nueva…'.")
        carpeta_respaldo = dialogo_aux.restablecer_a_base_limpia()
        _asegurar(
            carpeta_respaldo.exists() and (carpeta_respaldo / "aux.boveda").exists(),
            "restablecer_a_base_limpia() no archivó aux.boveda.",
        )
        _asegurar(not bd_aux.tiene_boveda, "bd_aux aún conserva una bóveda tras restablecer.")
        _asegurar(
            len(ServicioFinanzas(bd_aux).listar_monedas()) == 3,
            "La base limpia no sembró las 3 monedas iniciales.",
        )
        print("OK [2/7]: DialogoDesbloqueo (creación, rechazo, re-bloqueo 2FA, TOTP y base nueva).")

        # ------------------------------------------------------------------
        # Bloque 3: DialogoConfiguracion, monedas libres, API key cifrada y QR
        # ------------------------------------------------------------------
        servicio_finanzas = ServicioFinanzas(gestor_bd)
        servicio_finanzas.agregar_moneda("EUR", "Euro", "€", "1.00", es_principal=True)
        servicio_finanzas.agregar_moneda("CLP", "Peso chileno", "CLP$", "980.00", es_principal=False)
        for codigo_base in ("USD", "VES", "USDT"):
            servicio_finanzas.eliminar_moneda(codigo_base)

        ajustes.guardar_bloque(
            {
                "itinerario_hora_inicio": 6,
                "itinerario_hora_fin": 21,
                "etiqueta_ambito_negocio": "Empresa",
                "ambitos_activos": "personal_negocio",
                "moneda_personal": "EUR",
                "moneda_negocio": "CLP",
            }
        )

        dialogo_cfg = DialogoConfiguracion(
            ajustes,
            gestor_bd=gestor_bd,
            gestor_temas=gestor_temas,
        )
        _asegurar(dialogo_cfg.pestanas.count() == 6, "DialogoConfiguracion no tiene 6 pestañas.")
        _verificar_splitters_no_colapsables(dialogo_cfg, "DialogoConfiguracion")
        _asegurar(
            dialogo_cfg.hora_inicio.value() == 6 and dialogo_cfg.hora_fin.value() == 21,
            "DialogoConfiguracion no cargó fielmente rango_itinerario (6, 21).",
        )
        codigos_combo = [
            dialogo_cfg.moneda_personal.itemText(i)
            for i in range(dialogo_cfg.moneda_personal.count())
        ]
        _asegurar(
            "EUR" in codigos_combo and "CLP" in codigos_combo and "USD" not in codigos_combo,
            f"Selectores de moneda no reflejan divisas libres: {codigos_combo}",
        )

        # QR TOTP en memoria (sin Pillow)
        dialogo_cfg._generar_qr_totp()
        _asegurar(bool(dialogo_cfg.ed_secreto_totp.text().strip()), "No se generó secreto TOTP.")
        pixmap_qr = dialogo_cfg.etiqueta_qr.pixmap()
        _asegurar(pixmap_qr is not None and not pixmap_qr.isNull(), "El QR TOTP en memoria es nulo.")

        # Alta y edición rápida de cuenta y categoría desde Configuración -> Personal
        ctrl_per = dialogo_cfg._ctrl_personal
        ctrl_per["ed_cta_nombre"].setText("Cuenta Principal EUR")
        ctrl_per["cmb_cta_moneda"].setCurrentText("EUR")
        ctrl_per["ed_cta_saldo"].setText("1500.00")
        dialogo_cfg._agregar_cuenta_rapida("personal")
        _asegurar(ctrl_per["tabla_cuentas"].rowCount() == 1, "No se agregó la cuenta rápida.")

        ctrl_per["tabla_cuentas"].selectRow(0)
        dialogo_cfg._cargar_cuenta_seleccionada_rapida("personal")
        _asegurar(
            ctrl_per["ed_cta_nombre"].text() == "Cuenta Principal EUR",
            "No se cargó la cuenta seleccionada en el formulario.",
        )
        ctrl_per["ed_cta_nombre"].setText("Cuenta Principal EUR Editada")
        ctrl_per["ed_cta_saldo"].setText("2250.50")
        dialogo_cfg._editar_cuenta_rapida("personal")
        _asegurar(
            ctrl_per["tabla_cuentas"].item(0, 1).text() == "Cuenta Principal EUR Editada"
            and ctrl_per["tabla_cuentas"].item(0, 4).text() == "2250.50",
            "No se editó correctamente la cuenta rápida en Configuración.",
        )
        ctrl_per["ed_cta_nombre"].setText("Cuenta Principal EUR")
        ctrl_per["ed_cta_saldo"].setText("1500.00")
        dialogo_cfg._editar_cuenta_rapida("personal")

        ctrl_per["ed_cat_nombre"].setText("Vivienda")
        ctrl_per["cmb_cat_flujo"].setCurrentText("gasto")
        ctrl_per["ed_cat_presup"].setText("600.00")
        ctrl_per["spn_cat_dia"].setValue(5)
        dialogo_cfg._agregar_categoria_rapida("personal")
        _asegurar(ctrl_per["tabla_cats"].rowCount() == 1, "No se agregó la categoría rápida.")

        ctrl_per["tabla_cats"].selectRow(0)
        dialogo_cfg._cargar_categoria_seleccionada_rapida("personal")
        ctrl_per["ed_cat_nombre"].setText("Vivienda y Servicios")
        ctrl_per["ed_cat_presup"].setText("750.00")
        ctrl_per["spn_cat_dia"].setValue(10)
        dialogo_cfg._editar_categoria_rapida("personal")
        _asegurar(
            ctrl_per["tabla_cats"].item(0, 1).text() == "Vivienda y Servicios"
            and ctrl_per["tabla_cats"].item(0, 4).text() == "750.00"
            and ctrl_per["tabla_cats"].item(0, 5).text() == "10",
            "No se editó correctamente la categoría rápida en Configuración.",
        )
        ctrl_per["ed_cat_nombre"].setText("Vivienda")
        ctrl_per["ed_cat_presup"].setText("600.00")
        ctrl_per["spn_cat_dia"].setValue(5)
        dialogo_cfg._editar_categoria_rapida("personal")

        # Purga con respaldo desde DialogoConfiguracion sobre base auxiliar (conservando monedas libres)
        dir_purga = base_tmp / "purga_ui"
        dir_purga.mkdir(parents=True, exist_ok=True)
        bd_purga = GestorBaseDatos(dir_purga / "purga.sqlite3", dir_purga / "purga.boveda")
        bd_purga.inicializar_esquema()
        sf_purga = ServicioFinanzas(bd_purga)
        sf_purga.agregar_moneda("EUR", "Euro", "€", "1.00", es_principal=True)
        sf_purga.agregar_cuenta("Demo UI", "banco", "personal", "EUR", "500.00")
        sf_purga.agregar_categoria("Demo Cat", "gasto", "personal", "necesidad", "100.00")
        dlg_purga = DialogoConfiguracion(ajustes, gestor_bd=bd_purga, gestor_temas=gestor_temas)
        respaldo_ui = dlg_purga.ejecutar_purga_datos(conservar_monedas=True)
        _asegurar(
            respaldo_ui is not None and respaldo_ui.exists() and respaldo_ui.suffix == ".sqlite3",
            "ejecutar_purga_datos() no generó el respaldo previo .sqlite3.",
        )
        estado_purga = bd_purga.resumen_estado_tablas()
        _asegurar(
            estado_purga["cuentas"] == 0 and estado_purga["categorias"] == 0,
            "La purga desde Configuración dejó cuentas o categorías.",
        )
        _asegurar(
            any(str(m["codigo"]) == "EUR" for m in sf_purga.listar_monedas()),
            "conservar_monedas=True no preservó EUR.",
        )

        # Clave API guardada únicamente en bóveda cifrada + autoinicio opcional
        _asegurar(ajustes.inicio_automatico is False, "inicio_automatico debe iniciar en False.")
        dialogo_cfg.chk_inicio_automatico.setChecked(True)
        clave_prueba = "sk-clave-secreta-boveda"
        dialogo_cfg.ed_clave_api_ia.setText(clave_prueba)
        dialogo_cfg.guardar()
        _asegurar(ajustes.inicio_automatico is True, "No se guardó inicio_automatico=True.")
        ruta_autostart = sincronizar_autostart_escritorio(ajustes.inicio_automatico)
        _asegurar(
            ruta_autostart == obtener_ruta_autostart() and ruta_autostart.exists(),
            "sincronizar_autostart_escritorio(True) no creó el archivo autostart .desktop.",
        )
        contenido_autostart = ruta_autostart.read_text(encoding="utf-8")
        _asegurar(
            "Exec=" in contenido_autostart and "--alternar-agenda" not in contenido_autostart,
            f"Entrada Exec de autostart inesperada: {contenido_autostart}",
        )
        sincronizar_autostart_escritorio(False)
        _asegurar(
            not ruta_autostart.exists(),
            "sincronizar_autostart_escritorio(False) no eliminó el archivo autostart.",
        )
        ajustes.inicio_automatico = False
        contenido_ajustes = ruta_ajustes.read_text(encoding="utf-8")
        _asegurar(
            clave_prueba not in contenido_ajustes,
            "La clave API se filtró en texto plano dentro de ajustes.json.",
        )
        cfg_ia = ConfiguracionIA.desde_entorno(ajustes, gestor_bd)
        _asegurar(
            cfg_ia.clave_api == clave_prueba,
            "La clave API no se recuperó correctamente desde la bóveda cifrada.",
        )
        print("OK [3/7]: DialogoConfiguracion (6 pestañas, monedas libres, QR memoria y clave API cifrada).")

        # ------------------------------------------------------------------
        # Bloque 4: WidgetCalendarioEscritorio (cristal, altura fija y acordeón)
        # ------------------------------------------------------------------
        servicio_agenda = ServicioAgenda(gestor_bd)
        hoy = date.today().isoformat()
        servicio_agenda.agregar_evento(
            titulo="Revisión diaria",
            fecha_inicio=hoy,
            hora_inicio="09:00",
            fecha_fin=hoy,
            hora_fin="09:30",
            ambito="personal",
            notas="Evento para validar acordeón",
        )

        widget = WidgetCalendarioEscritorio(gestor_bd, ajustes, gestor_temas=gestor_temas)
        widget.show()
        _procesar_eventos(app)
        _asegurar(
            widget.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground),
            "El widget flotante no tiene WA_TranslucentBackground.",
        )
        _asegurar(widget.panel_itinerario.isHidden(), "El widget debe iniciar compacto.")
        _asegurar(not widget.grab().isNull(), "El renderizado del widget flotante es nulo.")

        # Cambio de vistas Días | Meses | Años
        widget._cambiar_vista("meses")
        _asegurar(widget.pila_vistas.currentIndex() == 1, "Vista Meses no se activó.")
        widget._cambiar_vista("anos")
        _asegurar(widget.pila_vistas.currentIndex() == 2, "Vista Años no se activó.")
        widget._cambiar_vista("dias")
        _asegurar(widget.pila_vistas.currentIndex() == 0, "Vista Días no se restauró.")

        # Botones directos Personal / Negocio (según ambitos_activos)
        widget._actualizar_botones_ambitos()
        _asegurar(
            not widget.boton_ambito_personal.isHidden()
            and not widget.boton_ambito_negocio.isHidden()
            and widget.boton_ambito_negocio.text() == "Empresa",
            "En 'personal_negocio' deben verse ambos botones ('Personal' y 'Empresa').",
        )
        ajustes.ambitos_activos = "solo_personal"
        widget._actualizar_botones_ambitos()
        _asegurar(
            not widget.boton_ambito_personal.isHidden() and widget.boton_ambito_negocio.isHidden(),
            "En 'solo_personal' solo debe verse el botón 'Personal'.",
        )
        ajustes.ambitos_activos = "solo_negocio"
        widget._actualizar_botones_ambitos()
        _asegurar(
            widget.boton_ambito_personal.isHidden() and not widget.boton_ambito_negocio.isHidden(),
            "En 'solo_negocio' solo debe verse el botón 'Empresa'.",
        )
        ajustes.ambitos_activos = "personal_negocio"
        widget._actualizar_botones_ambitos()

        # Detección de bordes y esquinas para redimensionado libre
        _asegurar(
            widget._detectar_bordes_redimension(QPoint(widget.width() - 2, widget.height() - 2))
            == (Qt.Edge.RightEdge | Qt.Edge.BottomEdge),
            "No se detectó la esquina inferior derecha para redimensionar.",
        )
        _asegurar(
            widget._detectar_bordes_redimension(QPoint(2, widget.height() // 2)) == Qt.Edge.LeftEdge,
            "No se detectó el borde izquierdo para redimensionar.",
        )
        _asegurar(
            widget._detectar_bordes_redimension(QPoint(widget.width() // 2, widget.height() // 2))
            == Qt.Edge(0),
            "El centro del widget no debe detectarse como borde de redimensionado.",
        )

        # Reencuadre inteligente para que el itinerario nunca se salga de la pantalla
        nx, ny, ancho_aj = calcular_geometria_en_pantalla(
            1700, 100, 740, 360, QRect(0, 0, 1920, 1080)
        )
        _asegurar(
            nx + ancho_aj <= 1912 and ny >= 8 and nx < 1700,
            f"calcular_geometria_en_pantalla no reencuadró el borde derecho: {(nx, ny, ancho_aj)}",
        )
        area_off = widget._area_pantalla_activa()
        x_borde = max(area_off.left() + 8, area_off.right() - widget.width() - 8)
        widget.move(x_borde, area_off.top() + 20)
        _procesar_eventos(app)
        x_antes_expandir = widget.x()
        altura_inicial = widget.height()
        ancho_inicial = widget.width()
        widget._mostrar_itinerario_lateral()
        _procesar_eventos(app)
        _asegurar(not widget.panel_itinerario.isHidden(), "El panel lateral horario no se mostró.")
        _asegurar(
            widget.width() > ancho_inicial,
            "El widget no amplió su ancho al desplegar el itinerario lateral.",
        )
        _asegurar(
            widget.x() + widget.width() <= area_off.right() - 7,
            f"El widget expandido se salió de la pantalla: x={widget.x()}, w={widget.width()}, right={area_off.right()}",
        )
        _asegurar(
            widget.minimumHeight() == altura_inicial and widget.maximumHeight() == altura_inicial,
            "La altura del widget cambió al mostrar el itinerario lateral.",
        )
        _asegurar(
            widget.divisor_cuerpo.childrenCollapsible() is False,
            "divisor_cuerpo permite colapsar hijos.",
        )

        # Captura rápida en línea y acordeón
        widget.ed_rapido_titulo.setText("Tarea rápida UI")
        widget.ed_rapido_inicio.setText("10:00")
        widget._crear_entrada_rapida()
        _procesar_eventos(app)
        botones_acordeon = [
            b for b in widget.findChildren(QPushButton) if b.isCheckable() and b.objectName() == "botonAcordeon"
        ]
        textos_acordeon = [b.text() for b in botones_acordeon]
        _asegurar(
            any("Revisión diaria" in t for t in textos_acordeon),
            "Falta botón acordeón de 'Revisión diaria'.",
        )
        _asegurar(
            any("Tarea rápida UI" in t for t in textos_acordeon),
            "Falta botón acordeón de 'Tarea rápida UI'.",
        )
        botones_acordeon[0].click()
        _procesar_eventos(app)
        _asegurar(botones_acordeon[0].isChecked(), "El acordeón no se expandió al pulsar.")

        # Capa de escritorio: inicia pegado al fondo, sube con Ctrl+Alt+S y vuelve al fondo con Ctrl+Alt+F
        _asegurar(widget.en_primer_plano is False, "El widget debe iniciar pegado al fondo del escritorio.")
        widget.establecer_modo_primer_plano(True)
        _procesar_eventos(app)
        _asegurar(widget.en_primer_plano is True, "establecer_modo_primer_plano(True) no activó primer plano.")

        # Navegación 100 % por teclado en la cuadrícula de días y el itinerario
        QApplication.setActiveWindow(widget)
        widget.enfocar_navegacion_teclado()
        _procesar_eventos(app)
        _asegurar(
            widget.panel_vista_dias.hasFocus(),
            "enfocar_navegacion_teclado() debe dar foco a panel_vista_dias.",
        )
        fecha_base = widget._fecha_activa_obj
        QApplication.sendEvent(
            widget.panel_vista_dias,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier),
        )
        _asegurar(
            widget._fecha_activa_obj == fecha_base + timedelta(days=1),
            "Key_Right no avanzó +1 día en el calendario.",
        )
        QApplication.sendEvent(
            widget.panel_vista_dias,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier),
        )
        _asegurar(
            widget._fecha_activa_obj == fecha_base,
            "Key_Left no retrocedió -1 día en el calendario.",
        )
        QApplication.sendEvent(
            widget.panel_vista_dias,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier),
        )
        _asegurar(
            widget._fecha_activa_obj == fecha_base + timedelta(days=7),
            "Key_Down no avanzó +7 días en el calendario.",
        )
        QApplication.sendEvent(
            widget.panel_vista_dias,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Up, Qt.KeyboardModifier.NoModifier),
        )
        _asegurar(
            widget._fecha_activa_obj == fecha_base,
            "Key_Up no retrocedió -7 días en el calendario.",
        )
        QApplication.sendEvent(
            widget.panel_vista_dias,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier),
        )
        _procesar_eventos(app)
        _asegurar(
            not widget.panel_itinerario.isHidden() and widget.ed_rapido_titulo.hasFocus(),
            "Key_Return en panel_vista_dias debe abrir el itinerario y enfocar ed_rapido_titulo.",
        )
        QApplication.sendEvent(
            widget.ed_rapido_titulo,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier),
        )
        _procesar_eventos(app)
        _asegurar(
            widget.ed_rapido_inicio.hasFocus(),
            "Key_Down desde ed_rapido_titulo no pasó a ed_rapido_inicio.",
        )
        QApplication.sendEvent(
            widget.ed_rapido_inicio,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier),
        )
        _procesar_eventos(app)
        botones_acordeon_foco = [
            b for b in widget.contenido_horario.findChildren(QPushButton)
            if b.objectName() == "botonAcordeon" and not b.isHidden()
        ]
        _asegurar(
            bool(botones_acordeon_foco) and botones_acordeon_foco[0].hasFocus(),
            "Key_Down desde captura rápida no pasó el foco al primer acordeón del itinerario.",
        )
        QApplication.sendEvent(
            botones_acordeon_foco[0],
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier),
        )
        _procesar_eventos(app)
        _asegurar(
            widget.panel_vista_dias.hasFocus(),
            "Key_Left desde el acordeón no regresó el foco a panel_vista_dias.",
        )

        widget.establecer_modo_primer_plano(False)
        _procesar_eventos(app)
        _asegurar(widget.en_primer_plano is False, "establecer_modo_primer_plano(False) no envió al fondo.")

        # Repliegue en modo widget y modo oculto (restaura x previa al expandir)
        widget.replegar()
        _procesar_eventos(app)
        _asegurar(
            widget.isVisible() and widget.panel_itinerario.isHidden(),
            "replegar() en modo widget debe ocultar solo el itinerario lateral.",
        )
        _asegurar(
            widget.x() == x_antes_expandir,
            f"Al plegar el itinerario no se restauró x previa ({x_antes_expandir} vs {widget.x()}).",
        )
        ajustes.modo_oculto = True
        widget.replegar()
        _procesar_eventos(app)
        _asegurar(not widget.isVisible(), "replegar() en modo oculto debe ocultar el widget.")
        ajustes.modo_oculto = False
        print("OK [4/7]: WidgetCalendarioEscritorio (cristal, Días/Meses/Años, altura fija, captura y acordeón).")

        # ------------------------------------------------------------------
        # Bloque 5: Datos reales + LienzoCuaderno (borrador real y autoguardado)
        # ------------------------------------------------------------------
        id_cuenta_eur = int(servicio_finanzas.listar_cuentas(ambito="personal")[0]["id"])
        id_cat_vivienda = int(servicio_finanzas.listar_categorias(ambito="personal")[0]["id"])
        id_cat_salario = servicio_finanzas.agregar_categoria(
            "Salario", "ingreso", ambito="personal", grupo_presupuesto="operativo"
        )
        servicio_finanzas.agregar_movimiento(
            fecha=hoy,
            tipo="ingreso",
            id_cuenta_origen=id_cuenta_eur,
            monto="2400.00",
            ambito="personal",
            estado_pago="pagado",
            id_categoria=id_cat_salario,
            codigo_moneda="EUR",
            descripcion="Nómina mensual",
        )
        servicio_finanzas.agregar_movimiento(
            fecha=hoy,
            tipo="gasto",
            id_cuenta_origen=id_cuenta_eur,
            monto="450.00",
            ambito="personal",
            estado_pago="pagado",
            id_categoria=id_cat_vivienda,
            codigo_moneda="EUR",
            descripcion="Alquiler",
        )
        id_pendiente = servicio_finanzas.agregar_movimiento(
            fecha=hoy,
            tipo="gasto",
            id_cuenta_origen=id_cuenta_eur,
            monto="200.00",
            ambito="personal",
            estado_pago="pendiente",
            id_categoria=id_cat_vivienda,
            codigo_moneda="EUR",
            descripcion="Servicio pendiente",
        )
        servicio_finanzas.registrar_abono_pendiente(id_pendiente, "80.00", fecha_abono=hoy)
        servicio_finanzas.agregar_meta(
            "Fondo de reserva", "3000.00", ambito="personal", codigo_moneda="EUR", monto_acumulado="500.00"
        )
        servicio_finanzas.agregar_deuda(
            "Tarjeta bancaria", "1200.00", "24.00", "80.00", ambito="personal", codigo_moneda="EUR"
        )
        servicio_finanzas.agregar_deuda(
            "Préstamo equipo", "600.00", "12.00", "50.00", ambito="personal", codigo_moneda="EUR"
        )

        lienzo_prueba = LienzoCuaderno(gestor_ajustes=ajustes)
        _asegurar(
            lienzo_prueba.divisor_interno.childrenCollapsible() is False,
            "divisor_interno de LienzoCuaderno permite colapsar hijos.",
        )
        lienzo_prueba.guardado_solicitado.connect(
            lambda f, t, j: servicio_agenda.guardar_nota_cuaderno(f, "personal", t, j)
        )
        lienzo_prueba.cargar_hoja(hoy, "personal", "", "[]")

        # Validación de la calculadora contable profesional (Decimal puro, cero eval/float)
        _asegurar(
            evaluar_expresion_contable("1000 + 16%") == Decimal("1160.00"),
            "Porcentaje contable 1000 + 16% incorrecto.",
        )
        _asegurar(
            evaluar_expresion_contable("(800 * 1.16) - 10%") == Decimal("835.20"),
            "Expresión con paréntesis y descuento % incorrecta.",
        )
        _asegurar(
            evaluar_expresion_contable("raiz(144) + 2^3") == Decimal("20.00"),
            "Funciones raíz y potencia incorrectas.",
        )
        calc = lienzo_prueba.calculadora
        calc.ed_impuesto.setText("16.00")
        calc.ed_margen.setText("30.00")
        calc.pantalla_expresion.setText("1000")
        _asegurar(calc.aplicar_mas_impuesto() == Decimal("1160.00"), "+Imp incorrecto.")
        _asegurar(calc.aplicar_menos_impuesto() == Decimal("1000.00"), "-Imp incorrecto.")
        calc.pantalla_expresion.setText("700")
        _asegurar(calc.aplicar_margen() == Decimal("1000.00"), "Margen 30% sobre costo 700 incorrecto.")
        calc.ed_fin_capital.setText("10000")
        calc.ed_fin_tasa.setText("12")
        calc.ed_fin_meses.setText("12")
        cuota_calc = calc.calcular_cuota_prestamo()
        _asegurar(cuota_calc is not None and cuota_calc == Decimal("888.49"), f"Cuota francesa incorrecta: {cuota_calc}")
        _asegurar(calc.mostrar_gran_total() > Decimal("0.00"), "GT debe acumular resultados.")

        lienzo_prueba.editor_texto.setPlainText("Apunte verificado del cuaderno.")
        calc._enviar_a_notas()
        lienzo_prueba.forzar_autoguardado()
        nota_guardada = servicio_agenda.obtener_nota_cuaderno(hoy, "personal")
        _asegurar(
            "Apunte verificado" in nota_guardada["texto"] and "GT =" in nota_guardada["texto"],
            "forzar_autoguardado() o 'A notas' no persistió el texto en notas_cuaderno.",
        )
        _asegurar(not lienzo_prueba.grab().isNull(), "El renderizado de LienzoCuaderno es nulo.")
        print("OK [5/7]: LienzoCuaderno + CalculadoraContable (Decimal, impuestos, margen, cuota, GT y notas).")

        # ------------------------------------------------------------------
        # Bloque 6: VentanaEspacioTrabajo, 6 vistas, gráficos, €, deudas y PDF
        # ------------------------------------------------------------------
        ventana = VentanaEspacioTrabajo(
            gestor_bd,
            etiqueta_negocio=ajustes.etiqueta_ambito_negocio,
            gestor_ajustes=ajustes,
            gestor_temas=gestor_temas,
        )
        ventana.show()
        _procesar_eventos(app)
        _asegurar(
            ventana.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground),
            "VentanaEspacioTrabajo debe activar WA_TranslucentBackground para cristal KWin.",
        )
        _asegurar(not ventana.grab().isNull(), "El renderizado de VentanaEspacioTrabajo es nulo.")
        _asegurar(
            isinstance(ventana.barra_pestanas, QTabBar),
            "La navegación superior debe ser un QTabBar de pestañas.",
        )
        _asegurar(
            ventana.pestana_superior_actual() == "Resumen Financiero",
            "La zona izquierda no inicia en Resumen Financiero.",
        )
        _asegurar(ventana.pila_vistas.currentIndex() == 0, "La vista inicial no es Resumen Financiero.")
        _verificar_splitters_no_colapsables(ventana, "VentanaEspacioTrabajo")

        _asegurar(
            ventana.divisor_principal.orientation() == Qt.Orientation.Horizontal,
            "divisor_principal no es horizontal.",
        )
        _asegurar(
            ventana.divisor_derecho.orientation() == Qt.Orientation.Vertical,
            "divisor_derecho no es vertical.",
        )
        for componente in (ventana.calendario_navegador, ventana.panel_horario, ventana.lienzo):
            _asegurar(
                componente.maximumHeight() == 16777215,
                f"Altura rígida indebida en {componente.__class__.__name__}.",
            )

        _asegurar(
            not ventana.vista_tablero.graficos.grab().isNull(),
            "GraficosFinancieros devolvió un QPixmap nulo.",
        )
        texto_tarjetas = " ".join(etiqueta.text() for etiqueta in ventana.vista_tablero.tarjetas.values())
        _asegurar(
            "€" in texto_tarjetas and "USD" not in texto_tarjetas,
            f"Las tarjetas no formatean con la moneda libre €: {texto_tarjetas}",
        )

        # Tarjetas de asuntos diarios autoajustables sin barra horizontal
        _asegurar(
            ventana.panel_horario.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
            "panel_horario debe ocultar la barra horizontal y ajustar el texto.",
        )
        etiquetas_asuntos = ventana.contenedor_horario.findChildren(QLabel)
        _asegurar(
            any(e.wordWrap() and "Revisión diaria" in e.text() for e in etiquetas_asuntos),
            "Falta tarjeta autoajustable con el texto completo de 'Revisión diaria'.",
        )

        # Botones separados Personal / Empresa y atajos Ctrl+Alt+1 / Ctrl+Alt+2
        _asegurar(
            not ventana.boton_ambito_personal.isHidden()
            and not ventana.boton_ambito_negocio.isHidden()
            and ventana.boton_ambito_personal.isChecked()
            and ventana.boton_ambito_negocio.text() == "Empresa",
            "Deben verse botones separados Personal y Empresa con Personal activo.",
        )
        ventana._atajo_ambito_negocio.trigger()
        _procesar_eventos(app)
        _asegurar(
            ventana.ambito_activo == "negocio" and ventana.boton_ambito_negocio.isChecked(),
            "Ctrl+Alt+2 no cambió al ámbito Negocio/Empresa.",
        )
        ventana._atajo_ambito_personal.trigger()
        _procesar_eventos(app)
        _asegurar(
            ventana.ambito_activo == "personal" and ventana.boton_ambito_personal.isChecked(),
            "Ctrl+Alt+1 no regresó al ámbito Personal.",
        )

        # Eventos reales: Ctrl+Alt+1/2 fila superior, teclado numérico y AltGr
        mods_ca = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
        mods_ca_num = mods_ca | Qt.KeyboardModifier.KeypadModifier
        mods_altgr = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.GroupSwitchModifier
        for etiqueta_var, mods_var, tecla_neg, txt_neg, tecla_per, txt_per in (
            ("fila superior", mods_ca, Qt.Key.Key_2, "2", Qt.Key.Key_1, "1"),
            ("numpad", mods_ca_num, Qt.Key.Key_2, "2", Qt.Key.Key_1, "1"),
            ("AltGr", mods_altgr, Qt.Key.Key_twosuperior, "²", Qt.Key.Key_onesuperior, "¹"),
        ):
            QApplication.sendEvent(
                ventana.lienzo.editor_texto,
                QKeyEvent(QEvent.Type.KeyPress, tecla_neg, mods_var, txt_neg),
            )
            _procesar_eventos(app)
            _asegurar(
                ventana.ambito_activo == "negocio",
                f"Ctrl+Alt+2 ({etiqueta_var}) no cambió a Negocio/Empresa.",
            )
            QApplication.sendEvent(
                ventana.lienzo.editor_texto,
                QKeyEvent(QEvent.Type.KeyPress, tecla_per, mods_var, txt_per),
            )
            _procesar_eventos(app)
            _asegurar(
                ventana.ambito_activo == "personal",
                f"Ctrl+Alt+1 ({etiqueta_var}) no regresó a Personal.",
            )

        # También verificar Ctrl+Alt+1/2 directo sobre el widget flotante (y exclusividad visual)
        paneles_widget: list[str] = []

        def _abrir_panel_exclusivo(ambito_destino: str) -> None:
            paneles_widget.append(ambito_destino)
            widget.hide()
            ventana.abrir_en_ambito(ambito_destino)

        widget.solicitar_panel.connect(_abrir_panel_exclusivo)
        ventana.hide()
        widget.show()
        _procesar_eventos(app)
        for etiqueta_var, mods_var, tecla_neg, txt_neg, tecla_per, txt_per in (
            ("fila superior", mods_ca, Qt.Key.Key_2, "2", Qt.Key.Key_1, "1"),
            ("numpad", mods_ca_num, Qt.Key.Key_2, "2", Qt.Key.Key_1, "1"),
            ("AltGr", mods_altgr, Qt.Key.Key_twosuperior, "²", Qt.Key.Key_onesuperior, "¹"),
        ):
            ventana.hide()
            widget.show()
            _procesar_eventos(app)
            QApplication.sendEvent(
                widget.panel_vista_dias,
                QKeyEvent(QEvent.Type.KeyPress, tecla_neg, mods_var, txt_neg),
            )
            _procesar_eventos(app)
            _asegurar(
                not widget.isVisible() and ventana.isVisible(),
                f"Exclusividad falló con Ctrl+Alt+2 ({etiqueta_var}).",
            )
            ventana.hide()
            widget.show()
            _procesar_eventos(app)
            QApplication.sendEvent(
                widget.panel_vista_dias,
                QKeyEvent(QEvent.Type.KeyPress, tecla_per, mods_var, txt_per),
            )
            _procesar_eventos(app)
            _asegurar(
                not widget.isVisible() and ventana.isVisible(),
                f"Exclusividad falló con Ctrl+Alt+1 ({etiqueta_var}).",
            )
        _asegurar(
            paneles_widget == ["negocio", "personal", "negocio", "personal", "negocio", "personal"],
            f"Ctrl+Alt+1/2 en widget flotante inesperados: {paneles_widget}",
        )
        widget.solicitar_panel.disconnect(_abrir_panel_exclusivo)
        widget.hide()

        # Pestañas contextuales Personal vs Empresa, Ctrl+1..6 y capacidad de endeudamiento
        opciones_personal = ventana.titulos_pestanas_superiores()
        _asegurar(
            len(opciones_personal) == 6
            and "Capacidad de Endeudamiento" in opciones_personal
            and "Contactos e Inventario" not in opciones_personal
            and "Asistente IA" not in opciones_personal,
            f"Pestañas Personal inesperadas: {opciones_personal}",
        )
        indices_esperados = (0, 1, 2, 4, 6, 5)
        for pos, vista_esperada in enumerate(indices_esperados):
            ventana._atajos_pestanas[pos].trigger()
            _procesar_eventos(app)
            _asegurar(
                ventana.barra_pestanas.currentIndex() == pos
                and ventana.pila_vistas.currentIndex() == vista_esperada,
                f"Atajo Ctrl+{pos + 1} no saltó a la pestaña/vista esperada ({pos}, {vista_esperada}).",
            )

        # Validación bancaria de Capacidad de Endeudamiento en Personal (DTI) y Negocio (DSCR)
        res_per = servicio_finanzas.calcular_capacidad_endeudamiento(
            "3000.00", "1000.00", "300.00", "18.00", 36, "personal", "estandar", "5000.00"
        )
        _asegurar(
            res_per["dictamen"] == "viable" and res_per["cuota_nueva_maxima"] == Decimal("750.00"),
            f"Evaluación bancaria Personal inesperada: {res_per}",
        )
        res_neg = servicio_finanzas.calcular_capacidad_endeudamiento(
            "5000.00", "3200.00", "400.00", "18.00", 36, "negocio", "estandar", "0.00"
        )
        _asegurar(
            res_neg["dscr_actual"] == Decimal("4.50") and len(res_neg["escenarios_plazo"]) == 6,
            f"Evaluación bancaria Negocio inesperada: {res_neg}",
        )
        res_inv = servicio_finanzas.calcular_capacidad_endeudamiento(
            "1000.00", "900.00", "400.00", "18.00", 36, "personal", "estandar", "2000.00"
        )
        _asegurar(res_inv["dictamen"] == "no_viable", "Sin margen bancario debe ser no_viable.")

        ventana._atajos_pestanas[0].trigger()
        _procesar_eventos(app)

        ventana.abrir_en_ambito("negocio")
        _procesar_eventos(app)
        opciones_negocio = ventana.titulos_pestanas_superiores()
        _asegurar(
            len(opciones_negocio) == 7
            and "Contactos e Inventario" in opciones_negocio
            and "Capacidad de Endeudamiento" in opciones_negocio
            and ventana.boton_ambito_negocio.text() == "Empresa",
            f"Pestañas Empresa inesperadas: {opciones_negocio}",
        )

        ajustes.permiso_ia_analisis = True
        ventana.actualizar_configuracion()
        titulos_ia = ventana.titulos_pestanas_superiores()
        _asegurar("Asistente IA" in titulos_ia, "No apareció 'Asistente IA' al habilitar permiso_ia_analisis.")
        idx_ia = titulos_ia.index("Asistente IA")
        ventana._atajos_pestanas[idx_ia].trigger()
        _procesar_eventos(app)
        _asegurar(
            ventana.vista_reportes.pestanas.currentIndex() == 2,
            "Seleccionar 'Asistente IA' con Ctrl+N no abrió la pestaña de IA en VistaReportesDatos.",
        )

        # Comparador de deudas en 3 estrategias
        ventana.abrir_en_ambito("personal")
        _procesar_eventos(app)
        ventana.vista_patrimonio.campo_aporte_extra.setText("50.00")
        ventana.vista_patrimonio._comparar_estrategias()
        texto_comp = ventana.vista_patrimonio.etiqueta_comparacion.text()
        for etiqueta_estrategia in ("Pago Mínimo:", "Avalancha:", "Bola de Nieve:"):
            _asegurar(
                etiqueta_estrategia in texto_comp,
                f"Falta '{etiqueta_estrategia}' en el comparador de deudas: {texto_comp}",
            )

        # Generación PDF ejecutiva
        ruta_pdf = base_tmp / "reporte_ejecutivo.pdf"
        ventana.servicio_archivos.exportar_reporte_financiero_pdf(
            ruta_pdf, date.today().year, date.today().month, "personal"
        )
        _asegurar(
            ruta_pdf.exists() and ruta_pdf.read_bytes()[:5] == b"%PDF-",
            "El archivo PDF ejecutivo no tiene cabecera %PDF- válida.",
        )

        # Persistencia de QSplitter en ajustes.json
        ajustes.guardar_tamanos_divisor("espacio_divisor_principal", [820, 440])
        _asegurar(
            GestorAjustes(ruta_ajustes).obtener_tamanos_divisor("espacio_divisor_principal")
            == [820, 440],
            "No se persistieron los tamaños de QSplitter en ajustes.json.",
        )

        # Verificar Tema Claro en QCalendarWidget navegador de VentanaEspacioTrabajo
        ajustes.tema = "claro"
        gestor_temas.aplicar()
        _procesar_eventos(app)
        _asegurar(
            ventana.calendario_navegador.palette().color(QPalette.ColorRole.Base).name().lower() == "#ffffff",
            "QCalendarWidget navegador no adoptó fondo blanco #ffffff en Tema Claro.",
        )
        ajustes.tema = "sistema"
        gestor_temas.aplicar()
        _procesar_eventos(app)

        # Repliegue con Esc y autoguardado
        plegado = {"ok": False}

        def _replegar() -> None:
            plegado["ok"] = True
            ventana.hide()

        ventana.plegar_solicitado.connect(_replegar)
        ventana.lienzo.editor_texto.setPlainText("Guardado al pulsar Esc")
        ventana.lienzo.autoguardar()
        ventana._atajo_escape.trigger()
        _procesar_eventos(app)
        _asegurar(plegado["ok"] and not ventana.isVisible(), "Esc no replegó la VentanaEspacioTrabajo.")
        _asegurar(
            "Guardado al pulsar Esc" in servicio_agenda.obtener_nota_cuaderno(hoy, "personal")["texto"],
            "Esc no autoguardó el cuaderno antes de replegar.",
        )
        print("OK [6/7]: VentanaEspacioTrabajo (6 vistas, gráficos, €, IA dinámica, deudas, PDF y Esc).")

        # ------------------------------------------------------------------
        # Bloque 7: IPC de instancia única (7 comandos)
        # ------------------------------------------------------------------
        gestor_atajos = GestorAtajos()
        _asegurar(gestor_atajos.iniciar_servidor_ipc(), "No se pudo iniciar servidor IPC.")
        activaciones: list[str] = []
        gestor_atajos.agenda_solicitada.connect(lambda: activaciones.append(COMANDO_ALTERNAR_AGENDA))
        gestor_atajos.frente_solicitado.connect(lambda: activaciones.append(COMANDO_TRAER_FRENTE))
        gestor_atajos.fondo_solicitado.connect(lambda: activaciones.append(COMANDO_ENVIAR_FONDO))
        gestor_atajos.repliegue_solicitado.connect(lambda: activaciones.append(COMANDO_PLEGAR_AGENDA))
        gestor_atajos.bloqueo_solicitado.connect(lambda: activaciones.append(COMANDO_BLOQUEAR_BOVEDA))
        gestor_atajos.ambito_personal_solicitado.connect(
            lambda: activaciones.append(COMANDO_ABRIR_PERSONAL)
        )
        gestor_atajos.ambito_negocio_solicitado.connect(
            lambda: activaciones.append(COMANDO_ABRIR_NEGOCIO)
        )

        secuencia_ipc = [
            COMANDO_ALTERNAR_AGENDA,
            COMANDO_TRAER_FRENTE,
            COMANDO_ENVIAR_FONDO,
            COMANDO_PLEGAR_AGENDA,
            COMANDO_BLOQUEAR_BOVEDA,
            COMANDO_ABRIR_PERSONAL,
            COMANDO_ABRIR_NEGOCIO,
        ]
        for comando in secuencia_ipc:
            _asegurar(
                GestorAtajos.enviar_comando_a_instancia_activa(comando),
                f"No se pudo enviar comando IPC {comando}.",
            )
            _procesar_eventos(app, repeticiones=20)
        _asegurar(
            activaciones == secuencia_ipc,
            f"Secuencia IPC inesperada: {activaciones}",
        )
        print("OK [7/7]: IPC de instancia única (7 comandos incl. ABRIR_PERSONAL y ABRIR_NEGOCIO).")
        print("EXITO TOTAL: 7/7 bloques de la prueba UI offscreen aprobados.")
    finally:
        if gestor_bd is not None and gestor_bd.boveda_desbloqueada:
            gestor_bd.bloquear_boveda()
        for clave, valor in respaldo_entorno.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor
        shutil.rmtree(base_tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
