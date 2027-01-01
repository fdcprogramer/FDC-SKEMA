"""Batería hermética offscreen de interfaz, temas, bóveda 2FA, QSplitter e IPC."""

from __future__ import annotations

import http.server
import json
import os
import shutil
import threading
import time
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from decimal import Decimal

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QEnterEvent, QKeyEvent, QMouseEvent, QPalette, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QSplitter, QTabBar, QTableView

from fdc_skema import asegurar_desktop_file, sincronizar_autostart_escritorio
from fdc_skema.interfaz.componentes.acciones_agenda_hover import (
    DialogoPosponerActividad,
)
from fdc_skema.interfaz.componentes.calculadora_contable import evaluar_expresion_contable
from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.componentes.lienzo_cuaderno import LienzoCuaderno
from fdc_skema.interfaz.componentes.panel_tasas_conversor import (
    BarraVisorTasas,
    DialogoTasasConversorMundial,
)
from fdc_skema.interfaz.dialogo_configuracion import DialogoConfiguracion
from fdc_skema.interfaz.dialogo_desbloqueo import DialogoDesbloqueo
from fdc_skema.interfaz.temas import (
    GestorTemas,
    PALETAS_FIJAS,
    construir_qss,
    construir_qss_widget_flotante,
)
from fdc_skema.interfaz.traductor_ui import (
    obtener_gestor_idioma,
    resolver_idioma_efectivo,
    tr,
)
from fdc_skema.interfaz.ventana_espacio_trabajo import (
    VentanaEspacioTrabajo,
    _TarjetaAsuntoDia,
    _TarjetaCompromisoDia,
)
from fdc_skema.interfaz.widget_calendario import (
    WidgetCalendarioEscritorio,
    _ContenedorItemItinerario,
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
        _asegurar(ajustes.idioma == "sistema", "El idioma por defecto debe ser 'sistema'.")
        ajustes.idioma = "es"
        gestor_idioma = obtener_gestor_idioma()
        gestor_idioma.instalar_en_aplicacion(app)
        gestor_idioma.establecer_idioma("es", emitir=False)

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

        # Prove-It F-003: backoff progresivo desde el 3er intento y re-bloqueo al 5to fallo 2FA
        dialogo_limite = DialogoDesbloqueo(gestor_bd, modo_creacion=False)
        dialogo_limite.campo_contrasena.setText("ClaveMaestra#2026")
        dialogo_limite._procesar_envio()
        _asegurar(
            dialogo_limite._pendiente_2fa and gestor_bd.boveda_desbloqueada,
            "No entró en fase 2FA para la prueba de límite de intentos.",
        )
        for intento in range(1, 6):
            dialogo_limite.campo_totp.setText("000000")
            dialogo_limite._procesar_envio()
            if intento < 3:
                _asegurar(
                    not dialogo_limite.esta_en_espera_seguridad(),
                    f"No debería aplicar retardo en el intento {intento}.",
                )
            elif intento < 5:
                _asegurar(
                    dialogo_limite.esta_en_espera_seguridad()
                    and not dialogo_limite.boton_confirmar.isEnabled(),
                    f"No activó espera de seguridad en el intento {intento}.",
                )
                dialogo_limite._temporizador_retardo.stop()
                dialogo_limite._restaurar_tras_retardo()
            else:
                _asegurar(
                    not gestor_bd.boveda_desbloqueada
                    and not dialogo_limite._pendiente_2fa
                    and dialogo_limite.esta_en_espera_seguridad(),
                    "Al 5to fallo 2FA no se re-bloqueó la bóveda ni se aplicó retardo.",
                )
        dialogo_limite._temporizador_retardo.stop()
        dialogo_limite._restaurar_tras_retardo()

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
        _asegurar(dialogo_cfg.pestanas.count() == 8, "DialogoConfiguracion no tiene 8 pestañas.")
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

        _asegurar(dialogo_cfg.spn_decimales_monto.value() == 2, "spn_decimales_monto debe iniciar en 2.")
        _asegurar(
            dialogo_cfg.spn_decimales_monto.suffix() == ""
            and dialogo_cfg.spn_decimales_monto.width() <= 100,
            "spn_decimales_monto debe ser un cuadro numérico compacto sin sufijo de texto.",
        )
        _asegurar(dialogo_cfg.cmb_portal_tasas.count() >= 6, "cmb_portal_tasas debe listar >=6 portales.")
        _asegurar(
            dialogo_cfg.cmb_portal_tasas_cripto.count() >= 4
            and dialogo_cfg.ed_url_tasas.isEnabled()
            and dialogo_cfg.ed_url_tasas_cripto.isEnabled(),
            "Las URLs Fiat y Cripto deben existir por separado y permanecer habilitadas.",
        )
        # Verificar renderizado real (fondo y borde) de botones en Configuración bajo tema sistema translúcido
        ajustes.tema = "sistema"
        gestor_temas.aplicar()
        dialogo_cfg.show()
        _procesar_eventos(app)
        for nombre_btn, btn_chk in (
            ("boton_sincronizar_festivos", dialogo_cfg.boton_sincronizar_festivos),
            ("boton_actualizar_tasas", dialogo_cfg.boton_actualizar_tasas),
            ("boton_abrir_conversor_cfg", dialogo_cfg.boton_abrir_conversor_cfg),
        ):
            img_btn = btn_chk.grab().toImage()
            color_centro = img_btn.pixelColor(min(8, img_btn.width() - 1), img_btn.height() // 2)
            _asegurar(
                color_centro.alpha() > 0,
                f"El botón {nombre_btn} se renderizó con fondo completamente transparente.",
            )
        dialogo_cfg.ed_url_tasas.setText("https://fiat.ejemplo.local/rates")
        dialogo_cfg.ed_url_tasas_cripto.setText("https://cripto.ejemplo.local/simple/price")
        dialogo_cfg.guardar()
        _asegurar(
            ajustes.url_tasas == "https://fiat.ejemplo.local/rates"
            and ajustes.url_tasas_cripto == "https://cripto.ejemplo.local/simple/price",
            "No se persistieron por separado url_tasas y url_tasas_cripto.",
        )
        dialogo_cfg.ed_url_tasas.clear()
        dialogo_cfg.ed_url_tasas_cripto.clear()
        dialogo_cfg.guardar()
        dialogo_cfg.hide()

        # Alta y edición rápida de cuenta y categoría desde Configuración -> Personal
        ctrl_per = dialogo_cfg._ctrl_personal
        ctrl_per["ed_cta_nombre"].setText("Cuenta Principal EUR")
        ctrl_per["cmb_cta_moneda"].setCurrentText("EUR")
        ctrl_per["ed_cta_saldo"].establecer_valor("1500.00")
        dialogo_cfg._agregar_cuenta_rapida("personal")
        _asegurar(ctrl_per["tabla_cuentas"].rowCount() == 1, "No se agregó la cuenta rápida.")

        ctrl_per["tabla_cuentas"].selectRow(0)
        dialogo_cfg._cargar_cuenta_seleccionada_rapida("personal")
        _asegurar(
            ctrl_per["ed_cta_nombre"].text() == "Cuenta Principal EUR",
            "No se cargó la cuenta seleccionada en el formulario.",
        )
        ctrl_per["ed_cta_nombre"].setText("Cuenta Principal EUR Editada")
        ctrl_per["ed_cta_saldo"].establecer_valor("2250.50")
        dialogo_cfg._editar_cuenta_rapida("personal")
        _asegurar(
            ctrl_per["tabla_cuentas"].item(0, 1).text() == "Cuenta Principal EUR Editada"
            and ctrl_per["tabla_cuentas"].item(0, 4).text() == "2.250,50",
            f"No se editó correctamente la cuenta rápida en Configuración: {ctrl_per['tabla_cuentas'].item(0, 4).text()!r}",
        )
        ctrl_per["ed_cta_nombre"].setText("Cuenta Principal EUR")
        ctrl_per["ed_cta_saldo"].establecer_valor("1500.00")
        dialogo_cfg._editar_cuenta_rapida("personal")

        ctrl_per["ed_cat_nombre"].setText("Vivienda")
        ctrl_per["cmb_cat_flujo"].setCurrentText("gasto")
        ctrl_per["cmb_cat_moneda"].setCurrentText("EUR")
        ctrl_per["ed_cat_presup"].establecer_valor("600.00")
        ctrl_per["sel_cat_recurrencia"].establecer_recurrencia("mensual", 5)
        dialogo_cfg._agregar_categoria_rapida("personal")
        _asegurar(ctrl_per["tabla_cats"].rowCount() == 1, "No se agregó la categoría rápida.")

        ctrl_per["tabla_cats"].selectRow(0)
        dialogo_cfg._cargar_categoria_seleccionada_rapida("personal")
        ctrl_per["ed_cat_nombre"].setText("Vivienda y Servicios")
        ctrl_per["ed_cat_presup"].establecer_valor("750.00")
        ctrl_per["sel_cat_recurrencia"].establecer_recurrencia("quincenal", 1)
        dialogo_cfg._editar_categoria_rapida("personal")
        _asegurar(
            ctrl_per["tabla_cats"].item(0, 1).text() == "Vivienda y Servicios"
            and ctrl_per["tabla_cats"].item(0, 4).text() == "EUR"
            and ctrl_per["tabla_cats"].item(0, 5).text() == "750,00"
            and "Quincenal" in ctrl_per["tabla_cats"].item(0, 6).text(),
            "No se editó correctamente la categoría rápida con moneda y recurrencia en Configuración.",
        )
        ctrl_per["ed_cat_nombre"].setText("Vivienda")
        ctrl_per["ed_cat_presup"].establecer_valor("600.00")
        ctrl_per["sel_cat_recurrencia"].establecer_recurrencia("mensual", 5)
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
        _asegurar(
            not ventana.grab().isNull(), "El renderizado de VentanaEspacioTrabajo es nulo."
        )
        # Sin engranaje redundante: solo insignia de identidad abre Configuración + visor superior de 3 monedas
        _asegurar(
            not hasattr(ventana, "boton_configuracion"),
            "VentanaEspacioTrabajo no debe repetir el botón de engranaje redundante.",
        )
        clic_seccion: list[str] = []
        ventana.solicitar_configuracion_seccion.connect(clic_seccion.append)
        ventana.insignia_identidad.identidad_pulsada.emit("personal")
        _asegurar(
            clic_seccion == ["personal"],
            f"La insignia de perfil debe emitir solicitar_configuracion_seccion('personal'): {clic_seccion}",
        )
        _asegurar(
            not ventana.visor_tasas.isHidden(),
            "El visor superior de 3 monedas debe ser visible en VentanaEspacioTrabajo.",
        )

        # VistaCuentasCategorias: catálogo mundial y categoría libre con moneda y recurrencia
        vista_cc = ventana.vista_cuentas
        _asegurar(
            vista_cc.selector_catalogo_monedas.count() >= 155,
            "selector_catalogo_monedas debe contener >=155 divisas mundiales.",
        )
        vista_cc.categoria_nombre.setText("Streaming Familiar")
        vista_cc.categoria_grupo.setCurrentText("entretenimiento_libre")
        vista_cc.categoria_presupuesto.establecer_valor("25.00")
        vista_cc.categoria_recurrencia.establecer_recurrencia("mensual", 1)
        vista_cc._crear_categoria()
        _asegurar(
            any(
                vista_cc.tabla_categorias.item(r, 1).text() == "Streaming Familiar"
                and "Mensual" in vista_cc.tabla_categorias.item(r, 7).text()
                for r in range(vista_cc.tabla_categorias.rowCount())
            ),
            "No se creó/mostró la categoría libre con recurrencia mensual en VistaCuentasCategorias.",
        )
        fila_stream = next(
            r
            for r in range(vista_cc.tabla_categorias.rowCount())
            if vista_cc.tabla_categorias.item(r, 1).text() == "Streaming Familiar"
        )
        vista_cc.tabla_categorias.selectRow(fila_stream)
        vista_cc._cargar_categoria_seleccionada()
        vista_cc.categoria_nombre.setText("Streaming Editado")
        vista_cc.categoria_recurrencia.establecer_recurrencia("quincenal", 1)
        vista_cc._guardar_categoria()
        _asegurar(
            any(
                vista_cc.tabla_categorias.item(r, 1).text() == "Streaming Editado"
                and "Quincenal" in vista_cc.tabla_categorias.item(r, 7).text()
                for r in range(vista_cc.tabla_categorias.rowCount())
            ),
            "No se editó correctamente la categoría libre en VistaCuentasCategorias.",
        )
        fila_stream_ed = next(
            r
            for r in range(vista_cc.tabla_categorias.rowCount())
            if vista_cc.tabla_categorias.item(r, 1).text() == "Streaming Editado"
        )
        vista_cc.tabla_categorias.selectRow(fila_stream_ed)
        vista_cc._eliminar_categoria()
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
        _asegurar(
            not ventana.isMaximized() and ventana.panel_horario.width() >= 185,
            f"panel_horario salió recortado sin maximizar: width={ventana.panel_horario.width()}",
        )
        _asegurar(
            ventana.vista_tablero.divisor_vertical.count() == 2
            and ventana.vista_tablero.divisor_superior.count() == 2,
            "VistaTablero debe tener 2 franjas verticales con presupuesto + gráficos lado a lado.",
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

        # Pestañas contextuales Personal vs Empresa, Ctrl+1..9/0 y capacidad de endeudamiento
        opciones_personal = ventana.titulos_pestanas_superiores()
        _asegurar(
            len(opciones_personal) == 8
            and "Estados de Cuenta" in opciones_personal
            and "Capacidad de Endeudamiento" in opciones_personal
            and "Tablero Kanban" in opciones_personal
            and "Documentos y Reportes" in opciones_personal
            and "Contactos e Inventario" not in opciones_personal
            and "Asistente IA" not in opciones_personal,
            f"Pestañas Personal inesperadas: {opciones_personal}",
        )
        indices_esperados = (0, 1, 2, 7, 4, 6, 8, 5)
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
            len(opciones_negocio) == 9
            and "Estados de Cuenta" in opciones_negocio
            and "Contactos e Inventario" in opciones_negocio
            and "Capacidad de Endeudamiento" in opciones_negocio
            and "Tablero Kanban" in opciones_negocio
            and "Documentos y Reportes" in opciones_negocio
            and ventana.boton_ambito_negocio.text() == "Empresa",
            f"Pestañas Empresa inesperadas: {opciones_negocio}",
        )

        ajustes.permiso_ia_analisis = True
        ventana.actualizar_configuracion()
        titulos_ia = ventana.titulos_pestanas_superiores()
        _asegurar("Asistente IA" in titulos_ia and len(titulos_ia) == 10, "No apareció 'Asistente IA' (10.ª pestaña) al habilitar permiso_ia_analisis.")
        idx_ia = titulos_ia.index("Asistente IA")
        ventana._atajos_pestanas[idx_ia].trigger()
        _procesar_eventos(app)
        _asegurar(
            ventana.vista_reportes.pestanas.currentIndex() == 4,
            "Seleccionar 'Asistente IA' con Ctrl+0 no abrió la pestaña de IA en VistaReportesDatos.",
        )
        ventana.ciclar_pestana_superior(+1)
        _procesar_eventos(app)
        _asegurar(ventana.barra_pestanas.currentIndex() == 0, "Ctrl+Tab no cicló a la primera pestaña.")
        ventana.ciclar_pestana_superior(-1)
        _procesar_eventos(app)
        _asegurar(ventana.barra_pestanas.currentIndex() == 9, "Ctrl+Shift+Tab no cicló a la última pestaña.")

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
        # ------------------------------------------------------------------
        # Bloque 8: CampoMontoContable + BarraVisorTasas + DialogoTasasConversorMundial
        # ------------------------------------------------------------------
        campo_monto = CampoMontoContable(decimales=2)
        _asegurar(campo_monto.text() == "0,00", f"CampoMontoContable debe iniciar en '0,00', obtuvo {campo_monto.text()!r}.")
        for digito in "1000000":
            QApplication.sendEvent(
                campo_monto,
                QKeyEvent(QEvent.Type.KeyPress, getattr(Qt.Key, f"Key_{digito}"), Qt.KeyboardModifier.NoModifier, digito),
            )
        _asegurar(
            campo_monto.text() == "1.000.000,00" and campo_monto.valor_decimal() == Decimal("1000000.00"),
            f"Desplazamiento entero falló: {campo_monto.text()!r} / {campo_monto.valor_decimal()}",
        )
        for tecla_txt, tecla_qt in ((",", Qt.Key.Key_Comma), ("5", Qt.Key.Key_5), ("8", Qt.Key.Key_8)):
            QApplication.sendEvent(
                campo_monto,
                QKeyEvent(QEvent.Type.KeyPress, tecla_qt, Qt.KeyboardModifier.NoModifier, tecla_txt),
            )
        _asegurar(
            campo_monto.text() == "1.000.000,58" and campo_monto.valor_decimal() == Decimal("1000000.58"),
            f"Entrada decimal explícita con ',' falló: {campo_monto.text()!r} / {campo_monto.valor_decimal()}",
        )
        for _ in range(4):
            QApplication.sendEvent(
                campo_monto,
                QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier),
            )
        _asegurar(
            campo_monto.text() == "100.000,00",
            f"Backspace en CampoMontoContable falló: obtuvo {campo_monto.text()!r}.",
        )
        campo_monto.actualizar_decimales(0)
        _asegurar(campo_monto.text() == "100.000", f"actualizar_decimales(0) falló: {campo_monto.text()!r}.")
        campo_monto.actualizar_decimales(4)
        _asegurar(campo_monto.text() == "100.000,0000", f"actualizar_decimales(4) falló: {campo_monto.text()!r}.")

        ajustes.cache_tasas_mundiales = {
            "USD": "1.00",
            "VES": "50.00",
            "USDT": "1.00",
            "EUR": "0.80",
            "JPY": "155.00",
        }
        ajustes.moneda_personal = "VES"
        ajustes.moneda_base_visor = "VES"
        ajustes.monedas_visor_superior = ["USD", "EUR", "USDT"]
        barra_visor = BarraVisorTasas(servicio_finanzas, ajustes, gestor_temas=gestor_temas)
        textos_visor = [chip.text() for chip in barra_visor.etiquetas_monedas]
        _asegurar(
            len(textos_visor) == 3
            and "USD" in textos_visor[0] and "50,00" in textos_visor[0]
            and "EUR" in textos_visor[1] and "62,50" in textos_visor[1]
            and "USDT" in textos_visor[2] and "50,00" in textos_visor[2],
            f"BarraVisorTasas no mostró 1 divisa -> moneda base (VES): {textos_visor}",
        )
        _asegurar(not barra_visor.grab().isNull(), "El renderizado de BarraVisorTasas es nulo.")
        ajustes.cache_tasas_mundiales = {
            "USD": "1.00",
            "VES": "52.50",
            "USDT": "1.00",
            "EUR": "0.90",
            "JPY": "155.00",
        }

        dialogo_tasas = DialogoTasasConversorMundial(servicio_finanzas, ajustes, gestor_temas=gestor_temas)
        _verificar_splitters_no_colapsables(dialogo_tasas, "DialogoTasasConversorMundial")
        _asegurar(
            dialogo_tasas.tabla_tasas.rowCount() >= 155,
            f"El conversor mundial debe listar >=155 monedas, obtuvo {dialogo_tasas.tabla_tasas.rowCount()}.",
        )
        idx_usd_origen = dialogo_tasas.combo_moneda_origen.findData("USD")
        _asegurar(idx_usd_origen >= 0, "USD no apareció en combo_moneda_origen.")
        dialogo_tasas.combo_moneda_origen.setCurrentIndex(idx_usd_origen)
        dialogo_tasas.campo_monto_conversion.establecer_valor("10")
        dialogo_tasas.campo_buscar_moneda.setText("VES")
        _asegurar(dialogo_tasas.tabla_tasas.rowCount() >= 1, "No encontró VES al filtrar tabla_tasas.")
        equiv_ves = ""
        for r in range(dialogo_tasas.tabla_tasas.rowCount()):
            if dialogo_tasas.tabla_tasas.item(r, 0).text() == "VES":
                equiv_ves = dialogo_tasas.tabla_tasas.item(r, 5).text()
                break
        _asegurar(
            "525,00" in equiv_ves,
            f"Conversión 10 USD -> VES esperada con '525,00', obtuvo {equiv_ves!r}.",
        )
        dialogo_tasas.campo_buscar_moneda.setText("JPY")
        fila_jpy = next(
            (r for r in range(dialogo_tasas.tabla_tasas.rowCount()) if dialogo_tasas.tabla_tasas.item(r, 0).text() == "JPY"),
            -1,
        )
        _asegurar(fila_jpy >= 0, "No encontró JPY en tabla_tasas.")
        dialogo_tasas.tabla_tasas.selectRow(fila_jpy)
        _asegurar(dialogo_tasas.activar_moneda_seleccionada(), "No se pudo activar JPY desde el conversor.")
        _asegurar(
            any(str(m["codigo"]) == "JPY" for m in servicio_finanzas.listar_monedas()),
            "JPY no quedó registrada en la tabla monedas tras activarla.",
        )
        servicio_finanzas.eliminar_moneda("JPY")
        print("OK [8/8]: CampoMontoContable (1.000.000,00), BarraVisorTasas y DialogoTasasConversorMundial.")

        # ------------------------------------------------------------------
        # Bloque 9: Perfiles con foto/logo y VistaEstadosCuenta
        # ------------------------------------------------------------------
        ruta_foto_per = base_tmp / "foto_personal_ui.png"
        ruta_logo_neg = base_tmp / "logo_negocio_ui.png"
        px_per = QPixmap(80, 80)
        px_per.fill(QColor("#0284C7"))
        _asegurar(px_per.save(str(ruta_foto_per), "PNG"), "No se pudo guardar foto personal temporal.")
        px_neg = QPixmap(80, 80)
        px_neg.fill(QColor("#10B981"))
        _asegurar(px_neg.save(str(ruta_logo_neg), "PNG"), "No se pudo guardar logo negocio temporal.")

        dialogo_cfg.ed_perfil_personal_nombre.setText("Carlos Méndez")
        dialogo_cfg.ed_perfil_personal_id.setText("V-20405060")
        dialogo_cfg.establecer_imagen_perfil("personal", ruta_foto_per)
        dialogo_cfg.ed_perfil_negocio_nombre.setText("FDC Electronics C.A.")
        dialogo_cfg.ed_perfil_negocio_id.setText("J-12345678-9")
        dialogo_cfg.establecer_imagen_perfil("negocio", ruta_logo_neg)
        dialogo_cfg.guardar()

        ventana.actualizar_configuracion()
        ventana.cambiar_a_ambito("personal")
        _asegurar(
            ventana.insignia_identidad.lbl_nombre.text() == "Carlos Méndez"
            and ventana.insignia_identidad.lbl_subtitulo.text() == "V-20405060"
            and not ventana.insignia_identidad.lbl_icono.pixmap().isNull(),
            "Insignia Personal no mostró nombre, ID ni foto.",
        )
        ventana.cambiar_a_ambito("negocio")
        _asegurar(
            ventana.insignia_identidad.lbl_nombre.text() == "FDC Electronics C.A."
            and ventana.insignia_identidad.lbl_subtitulo.text() == "J-12345678-9"
            and not ventana.insignia_identidad.lbl_icono.pixmap().isNull(),
            "Insignia Negocio no mostró razón social, ID fiscal ni logo.",
        )

        ventana.cambiar_a_ambito("personal")
        vista_ec = ventana.vista_estados_cuenta
        _verificar_splitters_no_colapsables(vista_ec, "VistaEstadosCuenta")
        _asegurar(
            vista_ec.selector_cuenta.count() >= 1 and vista_ec.tabla_estado.rowCount() >= 2,
            f"VistaEstadosCuenta no cargó cuentas/movimientos: filas={vista_ec.tabla_estado.rowCount()}",
        )
        vista_ec.tabla_estado.selectRow(0)
        vista_ec._alternar_conciliacion_seleccionado()
        _asegurar(
            vista_ec.tabla_estado.item(0, 1).text() == "✓",
            "No se marcó la fila como conciliada en VistaEstadosCuenta.",
        )
        vista_ec._conciliar_todo_periodo()
        saldo_conc_txt = vista_ec.tarjetas["conciliado"].text()
        vista_ec.campo_saldo_banco.establecer_valor(vista_ec._estado_actual["saldo_conciliado"])
        _asegurar(
            "Cuadrado ✓ (0,00)" in vista_ec.etiqueta_estado_conciliacion.text(),
            f"Se esperaba cuenta cuadrada, obtuvo: {vista_ec.etiqueta_estado_conciliacion.text()} / {saldo_conc_txt}",
        )
        ruta_ec_pdf = base_tmp / "estado_cuenta_ui.pdf"
        ventana.servicio_archivos.exportar_estado_cuenta_pdf(
            ruta_ec_pdf,
            int(vista_ec._id_cuenta_actual()),
            datos_perfil=ajustes.obtener_datos_perfil("personal"),
        )
        _asegurar(
            ruta_ec_pdf.exists() and ruta_ec_pdf.read_bytes()[:5] == b"%PDF-",
            "No se generó el PDF de estado de cuenta desde UI.",
        )
        print("OK [9/9]: Perfiles con foto/logo en cabecera y VistaEstadosCuenta (conciliación + PDF).")

        # ------------------------------------------------------------------
        # Bloque 10: Acciones rápidas hover (completar, posponer, eliminar)
        #            en WidgetCalendarioEscritorio y VentanaEspacioTrabajo
        # ------------------------------------------------------------------
        manana_iso = (date.today() + timedelta(days=1)).isoformat()
        id_ev_hover = servicio_agenda.agregar_evento(
            titulo="Actividad Hover Widget",
            fecha_inicio=hoy,
            hora_inicio="11:00",
            hora_fin="11:30",
            ambito="personal",
            tipo_registro="evento",
        )
        # Hover y acciones en itinerario del widget
        widget.show()
        widget._mostrar_itinerario_lateral()
        widget._cargar_itinerario_dia()
        _procesar_eventos(app)
        item_widget = next(
            (
                it
                for it in widget.contenido_horario.findChildren(_ContenedorItemItinerario)
                if any("Actividad Hover Widget" in b.text() for b in it.findChildren(QPushButton))
            ),
            None,
        )
        _asegurar(item_widget is not None, "No se encontró el contenedor hover en el itinerario del widget.")
        _asegurar(
            not item_widget.barra_hover.isVisible(),
            "La barra de acciones hover debe iniciar oculta en el itinerario.",
        )
        QApplication.sendEvent(
            item_widget,
            QEnterEvent(QPointF(10, 10), QPointF(10, 10), QPointF(10, 10)),
        )
        _procesar_eventos(app)
        _asegurar(
            item_widget.barra_hover.isVisible(),
            "Al entrar el cursor en el item del itinerario deben aparecer las acciones hover.",
        )
        QApplication.sendEvent(item_widget, QEvent(QEvent.Type.Leave))
        _procesar_eventos(app)
        _asegurar(
            not item_widget.barra_hover.isVisible(),
            "Al salir el cursor del item del itinerario deben ocultarse las acciones hover.",
        )
        # Completar desde barra hover en widget
        item_widget.barra_hover.boton_completar.click()
        _procesar_eventos(app)
        ev_post_ok = next(e for e in servicio_agenda.listar_eventos(ambito="personal") if e.id == id_ev_hover)
        _asegurar(ev_post_ok.completado is True, "boton_completar del widget no marcó completado.")

        # Validar diálogo de posposición (+1 hora, Mañana, reasignación)
        dlg_pos = DialogoPosponerActividad(
            titulo_actividad="Actividad Hover Widget",
            fecha_actual=hoy,
            hora_inicio="11:00",
            hora_fin="11:30",
            permite_hora=True,
            gestor_temas=gestor_temas,
        )
        dlg_pos.aplicar_mas_una_hora()
        dlg_pos.aplicar_atajo_dias(1)
        dlg_pos._confirmar()
        f_res, hi_res, hf_res = dlg_pos.resultado_reasignacion()
        _asegurar(
            f_res == manana_iso and hi_res == "12:00" and hf_res == "12:30",
            f"DialogoPosponerActividad arrojó resultado inesperado: {(f_res, hi_res, hf_res)}",
        )
        servicio_agenda.posponer_evento(id_ev_hover, f_res, hi_res, hf_res)
        _asegurar(
            any(e.id == id_ev_hover for e in servicio_agenda.obtener_resumen_dia(manana_iso, "personal").eventos),
            "La actividad pospuesta no apareció en el día siguiente.",
        )
        servicio_agenda.eliminar_evento(id_ev_hover)

        # Hover en VentanaEspacioTrabajo -> Asuntos del día (evento y compromiso financiero)
        id_ev_panel = servicio_agenda.agregar_evento(
            titulo="Reunión Hover Panel",
            fecha_inicio=hoy,
            hora_inicio="15:00",
            ambito="personal",
            tipo_registro="tarea",
        )
        id_mov_hover = servicio_finanzas.agregar_movimiento(
            fecha=hoy,
            tipo="gasto",
            id_cuenta_origen=id_cuenta_eur,
            monto="35.00",
            ambito="personal",
            estado_pago="pendiente",
            codigo_moneda="EUR",
            descripcion="Factura Hover Panel",
        )
        ventana.show()
        ventana.cambiar_a_ambito("personal")
        ventana.seleccionar_fecha_iso(hoy)
        ventana._refrescar_panel_horario()
        _procesar_eventos(app)

        tarjeta_ev = next(
            (
                t
                for t in ventana.contenedor_horario.findChildren(_TarjetaAsuntoDia)
                if "Reunión Hover Panel" in t.etiqueta_titulo.text()
            ),
            None,
        )
        _asegurar(tarjeta_ev is not None, "Falta _TarjetaAsuntoDia para 'Reunión Hover Panel'.")
        _asegurar(not tarjeta_ev.barra_hover.isVisible(), "barra_hover debe iniciar oculta en panel.")
        QApplication.sendEvent(
            tarjeta_ev,
            QEnterEvent(QPointF(10, 10), QPointF(10, 10), QPointF(10, 10)),
        )
        _procesar_eventos(app)
        _asegurar(tarjeta_ev.barra_hover.isVisible(), "barra_hover no apareció al hacer hover en _TarjetaAsuntoDia.")
        QApplication.sendEvent(tarjeta_ev, QEvent(QEvent.Type.Leave))
        _procesar_eventos(app)
        _asegurar(not tarjeta_ev.barra_hover.isVisible(), "barra_hover no se ocultó al salir de _TarjetaAsuntoDia.")

        tarjeta_comp = next(
            (
                t
                for t in ventana.contenedor_horario.findChildren(_TarjetaCompromisoDia)
                if any("Factura Hover Panel" in lbl.text() for lbl in t.findChildren(QLabel))
            ),
            None,
        )
        _asegurar(tarjeta_comp is not None, "Falta _TarjetaCompromisoDia para 'Factura Hover Panel'.")
        QApplication.sendEvent(
            tarjeta_comp,
            QEnterEvent(QPointF(10, 10), QPointF(10, 10), QPointF(10, 10)),
        )
        _procesar_eventos(app)
        _asegurar(tarjeta_comp.barra_hover.isVisible(), "barra_hover no apareció al hacer hover en _TarjetaCompromisoDia.")

        # Ejecutar eliminar y completar en panel derecho
        tarjeta_ev.barra_hover.boton_eliminar.click()
        _procesar_eventos(app)
        _asegurar(
            all(e.id != id_ev_panel for e in servicio_agenda.listar_eventos(ambito="personal")),
            "boton_eliminar del panel derecho no borró la tarea.",
        )
        tarjeta_comp_actual = next(
            (
                t
                for t in ventana.contenedor_horario.findChildren(_TarjetaCompromisoDia)
                if any("Factura Hover Panel" in lbl.text() for lbl in t.findChildren(QLabel))
            ),
            None,
        )
        _asegurar(tarjeta_comp_actual is not None, "No se encontró nuevamente la tarjeta del compromiso.")
        tarjeta_comp_actual.barra_hover.boton_completar.click()
        _procesar_eventos(app)
        _asegurar(
            all(c.id_referencia != id_mov_hover for c in servicio_agenda.obtener_resumen_dia(hoy, "personal").compromisos),
            "boton_completar del panel derecho no liquidó el compromiso pendiente.",
        )
        print("OK [10/10]: Acciones rápidas hover (completar, posponer, eliminar) en Widget y Espacio de Trabajo.")

        # ------------------------------------------------------------------
        # Bloque 11: Calendario sin recorte horizontal y divisores QSplitter
        #            con zona de agarre >= 6 px y recorrido real libre
        # ------------------------------------------------------------------
        ventana.cambiar_a_ambito("personal")
        ventana.activar_pestana_por_indice(0)
        ventana.resize(1480, 820)
        ventana.show()
        _procesar_eventos(app)

        vista_cal = ventana.calendario_navegador.findChild(QTableView, "qt_calendar_calendarview")
        _asegurar(vista_cal is not None, "No se encontró qt_calendar_calendarview.")
        anchos_cols = [vista_cal.columnWidth(c) for c in range(7)]
        _asegurar(
            vista_cal.horizontalScrollBar().value() == 0
            and vista_cal.horizontalScrollBar().maximum() == 0,
            f"El calendario navegador tiene desplazamiento horizontal oculto: val={vista_cal.horizontalScrollBar().value()}, max={vista_cal.horizontalScrollBar().maximum()}",
        )
        _asegurar(
            all(w >= 28 for w in anchos_cols) and sum(anchos_cols) <= vista_cal.viewport().width() + 2,
            f"Columnas del calendario recortadas: cols={anchos_cols}, viewport={vista_cal.viewport().width()}",
        )

        # Verificar que cada divisor tiene childrenCollapsible=False, agarre >= 6 px y recorrido real >= 50 px
        divisores_clave = [
            ("divisor_principal", ventana.divisor_principal, [700, 760], [1000, 460]),
            ("divisor_calendario_dia", ventana.divisor_calendario_dia, [240, 260], [340, 160]),
            ("divisor_derecho", ventana.divisor_derecho, [230, 570], [350, 450]),
            ("vista_tablero.divisor_superior", ventana.vista_tablero.divisor_superior, [220, 460], [360, 320]),
            ("graficos.divisor_graficos_horizontal", ventana.vista_tablero.graficos.divisor_graficos_horizontal, [180, 280], [290, 170]),
            ("graficos.divisor_graficos_derecha", ventana.vista_tablero.graficos.divisor_graficos_derecha, [90, 170], [160, 100]),
        ]
        for nombre_div, div, pos_a, pos_b in divisores_clave:
            _asegurar(div.childrenCollapsible() is False, f"{nombre_div} permite colapsar hijos.")
            agarre = div.handle(1)
            medida_agarre = agarre.width() if div.orientation() == Qt.Orientation.Horizontal else agarre.height()
            _asegurar(
                medida_agarre >= 6,
                f"El agarre de {nombre_div} es muy estrecho: {medida_agarre}px (esperado >= 6px).",
            )
            div.setSizes(pos_a)
            _procesar_eventos(app, 6)
            tam_a = div.sizes()[0]
            div.setSizes(pos_b)
            _procesar_eventos(app, 6)
            tam_b = div.sizes()[0]
            _asegurar(
                abs(tam_b - tam_a) >= 50,
                f"{nombre_div} no tiene suficiente recorrido real: {tam_a} -> {tam_b}",
            )

        # Verificar que al achicar calendario a su mínimo (225px) sigue sin recortar columnas
        ventana.divisor_calendario_dia.setSizes([225, 290])
        _procesar_eventos(app, 6)
        anchos_min = [vista_cal.columnWidth(c) for c in range(7)]
        _asegurar(
            vista_cal.horizontalScrollBar().value() == 0
            and sum(anchos_min) <= vista_cal.viewport().width() + 2,
            f"Calendario recortado al ancho mínimo: cols={anchos_min}, viewport={vista_cal.viewport().width()}",
        )
        print("OK [11/11]: Calendario sin recorte y todos los divisores (incl. gráficos) ajustables >= 6px.")

        # ------------------------------------------------------------------
        # Bloque 12: Soporte Multi-Idioma (Automático / Español / English)
        # ------------------------------------------------------------------
        _asegurar(resolver_idioma_efectivo("sistema", "es_VE.UTF-8") == "es", "es_VE debe resolver a 'es'.")
        _asegurar(resolver_idioma_efectivo("sistema", "en_US.UTF-8") == "en", "en_US debe resolver a 'en'.")
        _asegurar(resolver_idioma_efectivo("sistema", "fr_FR.UTF-8") == "en", "fr_FR debe resolver a 'en'.")

        dialogo_cfg.cargar_valores_actuales()
        idx_en = dialogo_cfg.cmb_idioma.findData("en")
        _asegurar(idx_en >= 0, "Falta la opción English ('en') en cmb_idioma.")
        dialogo_cfg.cmb_idioma.setCurrentIndex(idx_en)
        dialogo_cfg.guardar()
        _procesar_eventos(app)
        _asegurar(ajustes.idioma == "en", "ajustes.idioma no persistió 'en'.")
        _asegurar(
            widget.boton_hoy.text() == "Today"
            and widget.boton_vista_dias.text() == "Days"
            and widget.boton_vista_meses.text() == "Months"
            and widget.boton_vista_anos.text() == "Years",
            f"Widget no se tradujo al inglés: {(widget.boton_hoy.text(), widget.boton_vista_dias.text())}",
        )
        titulos_en = ventana.titulos_pestanas_superiores()
        _asegurar(
            ventana.windowTitle() == "FDC-SKEMA · Workspace"
            and "Financial Summary" in titulos_en
            and "Transactions" in titulos_en
            and "Account Statements" in titulos_en
            and "Debt Capacity" in titulos_en
            and "Kanban Board" in titulos_en
            and "Documents & Reports" in titulos_en
            and ventana.boton_plegar.text() == "Minimize (Esc)",
            f"VentanaEspacioTrabajo no se tradujo completamente al inglés: {ventana.windowTitle()} / {titulos_en} / {ventana.boton_plegar.text()}",
        )
        _asegurar(
            ventana.lienzo.etiqueta.text().startswith("Daily Sheet · "),
            f"Etiqueta de cuaderno no traducida: {ventana.lienzo.etiqueta.text()}",
        )
        _asegurar(
            tr("Gastos vs. Presupuesto", "en") == "Expenses vs. Budget"
            and not ventana.vista_tablero.graficos.grab().isNull(),
            "Traducción o renderizado de gráficos financieros en inglés falló.",
        )
        _asegurar(
            dialogo_cfg.pestanas.tabText(0) == "General"
            and dialogo_cfg.pestanas.tabText(2) == "Business"
            and dialogo_cfg.pestanas.tabText(3) == "Appearance"
            and dialogo_cfg.pestanas.tabText(4) == "Integration"
            and dialogo_cfg.pestanas.tabText(5) == "Security",
            "Las pestañas de DialogoConfiguracion no se tradujeron al inglés.",
        )
        # Verificar que los datos propios del usuario no se alteraron
        ventana.cambiar_a_ambito("personal")
        _asegurar(
            ventana.insignia_identidad.lbl_nombre.text() == "Carlos Méndez",
            "La traducción alteró el nombre del perfil del usuario.",
        )
        # Revertir en vivo a español
        idx_es = dialogo_cfg.cmb_idioma.findData("es")
        dialogo_cfg.cmb_idioma.setCurrentIndex(idx_es)
        dialogo_cfg.guardar()
        _procesar_eventos(app)
        _asegurar(
            widget.boton_hoy.text() == "Hoy"
            and widget.boton_vista_dias.text() == "Días"
            and "Resumen Financiero" in ventana.titulos_pestanas_superiores()
            and ventana.boton_plegar.text() == "Replegar (Esc)",
            "No se restauró correctamente el idioma español en vivo.",
        )
        print("OK [12/12]: Soporte Multi-Idioma (sistema, Español e English en vivo) validado.")

        # ------------------------------------------------------------------
        # Bloque 13: Reencuadre multimonitor del widget y clic sin arrastre
        # ------------------------------------------------------------------
        widget.replegar()
        widget.show()
        _procesar_eventos(app)
        celda_prueba = widget._celdas_dias[15]
        evento_clic = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(10, 10),
            QPointF(10, 10),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(celda_prueba, evento_clic)
        _procesar_eventos(app)
        _asegurar(
            evento_clic.isAccepted(),
            "_CeldaDiaCalendario debe aceptar el clic izquierdo para no propagarlo a startSystemMove().",
        )
        _asegurar(
            not widget.panel_itinerario.isHidden(),
            "Pulsar una celda de día debe abrir el itinerario lateral.",
        )
        _asegurar(
            widget._arrastre_origen is None,
            "Pulsar una celda de día no debe activar el arrastre de ventana.",
        )
        # Reencuadre en borde izquierdo (-180) y derecho (1700)
        area_chk = widget._area_pantalla_activa()
        widget.move(area_chk.left() - 180, area_chk.top() + 20)
        widget._mostrar_itinerario_lateral()
        _procesar_eventos(app)
        _asegurar(
            widget.x() >= area_chk.left() + 8,
            f"El widget con itinerario abierto no se rescató del borde izquierdo: x={widget.x()}, left={area_chk.left()}",
        )
        nx_der, _ny_der, w_der = calcular_geometria_en_pantalla(
            1700, 20, 740, 350, QRect(0, 0, 1920, 1080)
        )
        _asegurar(
            nx_der >= 8 and nx_der + w_der <= 1913,
            f"Reencuadre borde derecho falló: {(nx_der, w_der)}",
        )
        nx_izq, _ny_izq, w_izq = calcular_geometria_en_pantalla(
            -200, 20, 740, 350, QRect(0, 0, 1920, 1080)
        )
        _asegurar(
            nx_izq == 8 and nx_izq + w_izq <= 1913,
            f"Reencuadre borde izquierdo falló: {(nx_izq, w_izq)}",
        )
        print("OK [13/14]: Reencuadre en bordes y bloqueo de propagación de clic en celdas validados.")

        # ------------------------------------------------------------------
        # Bloque 14: Posición fija del widget en su esquina al desplegar y replegar (Esc)
        # ------------------------------------------------------------------
        widget.replegar()
        _procesar_eventos(app)
        area_esq = widget._area_pantalla_activa()
        x_esquina = max(area_esq.left() + 4, area_esq.right() - widget.width() - 12)
        y_esquina = area_esq.top() + 18
        widget.move(x_esquina, y_esquina)
        _procesar_eventos(app)
        _asegurar(
            widget.x() == x_esquina and widget.y() == y_esquina,
            f"No se pudo colocar inicialmente el widget en la esquina: {(widget.x(), widget.y())}",
        )
        _asegurar(
            ajustes.pos_x_widget == x_esquina and ajustes.pos_y_widget == y_esquina,
            f"ajustes.json no guardó la esquina del widget: {(ajustes.pos_x_widget, ajustes.pos_y_widget)}",
        )

        # Simular 3 ciclos completos: desplegar Personal/Negocio -> gestor intenta centrar -> Esc
        for ambito_ciclo in ("personal", "negocio", "personal"):
            widget.ocultar_conservando_posicion()
            ventana.abrir_en_ambito(ambito_ciclo)
            _procesar_eventos(app)
            # Simular que el compositor/WM re-centra la superficie desmapeada mientras está oculta
            widget._bloqueando_geometria = True
            widget.move(area_esq.center().x() - widget.width() // 2, area_esq.center().y() - widget.height() // 2)
            widget._bloqueando_geometria = False
            ventana.hide()
            widget.refrescar()
            widget.establecer_modo_primer_plano(False)
            widget.mostrar_en_posicion_fija()
            _procesar_eventos(app)
            _asegurar(
                widget.isVisible() and widget.x() == x_esquina and widget.y() == y_esquina,
                f"El widget se movió de la esquina tras replegar '{ambito_ciclo}' con Esc: esperado {(x_esquina, y_esquina)}, actual {(widget.x(), widget.y())}",
            )

        # Ciclo con itinerario lateral abierto desde esquina derecha -> abrir espacio -> Esc -> Esc
        widget._mostrar_itinerario_lateral()
        _procesar_eventos(app)
        x_expandida = widget.x()
        _asegurar(
            ajustes.pos_x_widget == x_esquina and ajustes.pos_y_widget == y_esquina,
            f"Expandir itinerario no debe sobrescribir la esquina compacta en ajustes.json: {(ajustes.pos_x_widget, ajustes.pos_y_widget)} vs {(x_esquina, y_esquina)}",
        )
        widget.ocultar_conservando_posicion()
        ventana.abrir_en_ambito("personal")
        _procesar_eventos(app)
        ventana.hide()
        widget.mostrar_en_posicion_fija()
        _procesar_eventos(app)
        _asegurar(
            widget.x() == x_expandida and widget.y() == y_esquina,
            f"Con itinerario abierto no conservó la posición expandida tras Esc: {(widget.x(), widget.y())} vs {(x_expandida, y_esquina)}",
        )
        widget.replegar()
        _procesar_eventos(app)
        _asegurar(
            widget.panel_itinerario.isHidden() and widget.x() == x_esquina and widget.y() == y_esquina,
            f"Segundo Esc (plegar itinerario) no devolvió el widget a la esquina original: {(widget.x(), widget.y())} vs {(x_esquina, y_esquina)}",
        )

        # Sincronización real desde KWin Wayland (D-Bus) con arrastre interactivo
        respaldo_wayland = os.environ.get("XDG_SESSION_TYPE")
        os.environ["XDG_SESSION_TYPE"] = "wayland"
        try:
            widget._al_recibir_posicion_real_kwin(2210, 1092, 1)
            _asegurar(
                widget._pos_escritorio_conocida == QPoint(2210, 1092)
                and ajustes.pos_x_widget == 2210
                and ajustes.pos_y_widget == 1092,
                f"Sincronización KWin Wayland no persistió coordenadas reales: {(ajustes.pos_x_widget, ajustes.pos_y_widget)}",
            )
        finally:
            if respaldo_wayland is None:
                os.environ.pop("XDG_SESSION_TYPE", None)
            else:
                os.environ["XDG_SESSION_TYPE"] = respaldo_wayland

        # Prove-It F-008: verificar exportación limpia de ControladorAplicacion y banderas CLI
        from fdc_skema import ControladorAplicacion, _procesar_banderas_cli

        _asegurar(
            callable(ControladorAplicacion) and _procesar_banderas_cli(["--version"]) is True,
            "ControladorAplicacion o _procesar_banderas_cli no respondieron correctamente.",
        )

        # Prove-It F-005: sincronización de tasas en segundo plano (QThreadPool) sin bloquear UI
        from PySide6.QtCore import QThreadPool
        from fdc_skema import _TareaSincronizacionTasas, aplicar_tasas_sincronizadas_en_memoria
        from fdc_skema.nucleo.compuerta_red import CompuertaRed

        class _ManejadorLentoTasas(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def do_GET(self) -> None:
                time.sleep(0.12)
                cuerpo = json.dumps(
                    {"date": "2026-12-28", "usd": {"ves": 55.0, "eur": 0.91, "usdt": 1.0}}
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

        servidor_tasas = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _ManejadorLentoTasas)
        puerto_tasas = servidor_tasas.server_address[1]
        hilo_tasas = threading.Thread(target=servidor_tasas.serve_forever, daemon=True)
        hilo_tasas.start()
        try:
            compuerta_async = CompuertaRed()
            compuerta_async.configurar(True, True)
            resultados_async: list[object] = []
            tarea_async = _TareaSincronizacionTasas(
                compuerta=compuerta_async,
                id_portal="global_cripto",
                url_fiat="",
                id_portal_cripto="ninguno",
                url_cripto="",
                urls_prueba={"global_cripto": f"http://127.0.0.1:{puerto_tasas}/usd.json"},
            )
            tarea_async.senales.finalizado.connect(resultados_async.append)
            inicio_despacho = time.monotonic()
            QThreadPool.globalInstance().start(tarea_async)
            duracion_despacho = time.monotonic() - inicio_despacho
            _asegurar(
                duracion_despacho < 0.08,
                f"El despacho de sincronización bloqueó el hilo Qt ({duracion_despacho:.3f} s).",
            )
            limite_espera = time.monotonic() + 3.0
            while not resultados_async and time.monotonic() < limite_espera:
                _procesar_eventos(app, 1)
                time.sleep(0.02)
            _asegurar(
                bool(resultados_async) and isinstance(resultados_async[0], dict) and "VES" in resultados_async[0],
                f"La señal asíncrona de tasas no entregó el resultado esperado: {resultados_async}",
            )
            aplicadas = aplicar_tasas_sincronizadas_en_memoria(
                resultados_async[0],
                ajustes,
                gestor_bd,
            )
            _asegurar(
                aplicadas >= 0
                and ajustes.cache_tasas_mundiales.get("VES") == "55.00"
                and ajustes.cache_tasas_mundiales.get("EUR") == "0.91",
                f"aplicar_tasas_sincronizadas_en_memoria no actualizó cache/tasas: {ajustes.cache_tasas_mundiales}",
            )
        finally:
            servidor_tasas.shutdown()
            servidor_tasas.server_close()
            hilo_tasas.join(timeout=2)

        print("OK [14/14]: Fijación permanente de esquina del widget tras desplegar y replegar (Esc) validada.")

        # ------------------------------------------------------------------
        # Bloque 15 (v0.2.0): 5 plantillas PDF/PNG 300 DPI (45 líneas multipágina + térmicos),
        # QClipboard antes de openUrl, Kanban UI + Archivo Histórico y HUD de voz sin foco
        # ------------------------------------------------------------------
        from fdc_skema.interfaz.componentes.indicador_voz import IndicadorVozFlotante
        from fdc_skema.interfaz.componentes.renderizador_documentos import RenderizadorDocumentos
        from fdc_skema.nucleo.mensajeria_web import (
            compartir_documento_mensajeria,
            construir_uri_whatsapp,
        )
        from fdc_skema.nucleo.servicio_voz import ServicioVoz

        render = RenderizadorDocumentos()
        lineas_45 = [
            {
                "codigo_sku": f"SKU-{i:03d}",
                "descripcion": f"Servicio técnico especializado ítem #{i}",
                "cantidad": "1.00",
                "precio_unitario": "10.00",
                "descuento_pct": "0.00",
                "impuesto_pct": "16.00",
                "total_linea": "11.60",
            }
            for i in range(1, 46)
        ]
        doc_base_pdf = {
            "ambito": "negocio",
            "tipo": "factura",
            "numero_correlativo": "FAC-0045",
            "fecha_emision": "2026-12-28",
            "fecha_compromiso": "2027-01-05",
            "receptor_nombre": "Industrias Prueba C.A.",
            "receptor_documento": "J-12345678-9",
            "receptor_telefono": "+584125551234",
            "receptor_correo": "compras@industrias.test",
            "receptor_telegram": "@industrias_test",
            "receptor_direccion": "Zona Industrial Norte",
            "moneda_codigo": "EUR",
            "subtotal": "450.00",
            "descuento_total": "0.00",
            "impuesto_total": "72.00",
            "total": "522.00",
            "estado": "pendiente",
            "color_primario": "#0F4C81",
            "notas_pie": "Validez 15 días. Entrega inmediata.",
        }
        for pid in (1, 2, 3, 4, 5):
            papel_p = "TERMICO_80" if pid == 5 else "CARTA"
            doc_p = dict(
                doc_base_pdf,
                plantilla_id=pid,
                tamano_papel=papel_p,
                lineas=lineas_45 if pid == 1 else lineas_45[:4],
            )
            ruta_p = base_tmp / f"plantilla_{pid}.pdf"
            destino_p, num_pags = render.exportar_documento_pdf(
                ruta_p, doc_p, perfil_emisor={"nombre": "FDC Test"}
            )
            crudo_p = destino_p.read_bytes()
            _asegurar(crudo_p.startswith(b"%PDF-"), f"Plantilla {pid} no generó PDF válido.")
            _asegurar((destino_p.stat().st_mode & 0o777) == 0o600, f"PDF plantilla {pid} sin permisos 0600.")
            if pid == 1:
                _asegurar(num_pags >= 2, f"Documento de 45 líneas debía generar >=2 páginas, generó {num_pags}.")
        for papel_term in ("TERMICO_80", "TERMICO_58"):
            doc_t = dict(doc_base_pdf, plantilla_id=5, tamano_papel=papel_term, lineas=lineas_45[:6])
            ruta_t = base_tmp / f"ticket_{papel_term}.pdf"
            destino_t, _p = render.exportar_documento_pdf(ruta_t, doc_t)
            _asegurar(destino_t.read_bytes().startswith(b"%PDF-"), f"Ticket {papel_term} inválido.")

        # Wayland strict order: QClipboard imageData sin text ANTES de openUrl
        img_doc = render.renderizar_primera_pagina_imagen(
            dict(doc_base_pdf, plantilla_id=1, tamano_papel="CARTA", lineas=lineas_45[:3])
        )
        _asegurar(not img_doc.isNull(), "renderizar_primera_pagina_imagen devolvió QImage nula.")
        orden_wayland: list[tuple[bool, bool, str]] = []

        def _abridor_espia(qurl) -> bool:
            mime_cb = QApplication.clipboard().mimeData()
            orden_wayland.append(
                (bool(mime_cb and mime_cb.hasImage()), bool(mime_cb and mime_cb.hasText()), qurl.toString())
            )
            return True

        compartir_documento_mensajeria(
            construir_uri_whatsapp("04125551234", "Factura lista", "VE"),
            imagen_documento=img_doc,
            abridor_url_fn=_abridor_espia,
        )
        _asegurar(
            len(orden_wayland) == 1
            and orden_wayland[0][0] is True
            and orden_wayland[0][1] is False
            and orden_wayland[0][2].startswith("https://wa.me/584125551234?text="),
            f"Secuencia Wayland QClipboard->openUrl falló: {orden_wayland}",
        )
        QApplication.clipboard().clear()

        # Kanban UI (exactamente 3 columnas) + Archivo Histórico en DialogoConfiguracion
        ventana.abrir_en_ambito("personal")
        _procesar_eventos(app)
        _asegurar(
            ventana.vista_kanban.divisor_columnas.count() == 3,
            "VistaKanban debe tener exactamente 3 columnas (nunca 4.ª columna).",
        )
        ventana.vista_kanban.ed_titulo_rapido.setText("Revisar estado mensual")
        ventana.vista_kanban._crear_rapido()
        tarjetas_act = ventana.vista_kanban.servicio_kanban.listar_tarjetas_activas("personal")
        _asegurar(len(tarjetas_act) == 1, "No se creó la tarjeta Kanban desde la UI.")
        id_tk_ui = int(tarjetas_act[0]["id"])
        ventana.vista_kanban._mover_tarjeta(id_tk_ui, +1)
        ventana.vista_kanban._mover_tarjeta(id_tk_ui, +1)
        ventana.vista_kanban._archivar_tarjeta(id_tk_ui)
        dialogo_cfg.abrir_en_seccion("archivo")
        dialogo_cfg._refrescar_archivo_historico()
        _asegurar(
            dialogo_cfg.tabla_archivo_historico.rowCount() >= 1,
            "Archivo Histórico en Configuración no mostró la tarjeta archivada.",
        )
        dialogo_cfg.tabla_archivo_historico.selectRow(0)
        dialogo_cfg._restaurar_archivo_historico()
        _asegurar(
            len(ventana.vista_kanban.servicio_kanban.listar_tarjetas_activas("personal")) == 1,
            "Restaurar desde Archivo Histórico en Configuración falló.",
        )

        # Vista previa en miniatura del documento justo en el área de la calculadora con Ctrl+Alt+V
        _asegurar(
            not ventana.lienzo.vista_previa_documento_activa(),
            "LienzoCuaderno debe iniciar mostrando la calculadora contable.",
        )
        ventana._atajo_vista_previa_doc.trigger()
        _procesar_eventos(app)
        _asegurar(
            ventana.lienzo.vista_previa_documento_activa()
            and ventana.lienzo.visor_documento_miniatura.tiene_paginas,
            "Ctrl+Alt+V debe abrir la vista previa en miniatura del documento en el área de la calculadora.",
        )
        _asegurar(
            not ventana.lienzo.visor_documento_miniatura.grab().isNull(),
            "El renderizado de VisorMiniaturaDocumento en miniatura es nulo.",
        )
        ventana._atajo_vista_previa_doc.trigger()
        _procesar_eventos(app)
        _asegurar(
            not ventana.lienzo.vista_previa_documento_activa(),
            "Pulsar Ctrl+Alt+V de nuevo debe devolver la calculadora contable.",
        )

        # Indicador de voz sin robo de foco y degradación limpia en offscreen
        hud_voz = IndicadorVozFlotante()
        _asegurar(
            bool(hud_voz.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus)
            and hud_voz.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating),
            "IndicadorVozFlotante debe configurar WindowDoesNotAcceptFocus y WA_ShowWithoutActivating.",
        )
        hud_voz.mostrar_mensaje("Escuchando dictado…", permitir_deshacer=True)
        _procesar_eventos(app)
        hud_voz.hide()
        sv_ui = ServicioVoz(ajustes, gestor_bd, CompuertaRed(), app)
        res_voz = sv_ui.probar_sonido_y_voz()
        sv_ui.cerrar()
        _asegurar(isinstance(res_voz, dict) and "tono" in res_voz and "voz" in res_voz, "Prueba voz offscreen falló.")

        # Aviso de actualización disponible (widget flotante + panel desplegado + diálogo + descartar)
        from fdc_skema.interfaz.componentes.barra_actualizacion import DialogoActualizarAplicacion
        from fdc_skema.nucleo.servicio_actualizaciones import InfoActualizacionDisponible

        _asegurar(
            widget.barra_actualizacion.isHidden() and ventana.barra_actualizacion.isHidden(),
            "Las barras de actualización deben iniciar ocultas.",
        )
        alto_widget_previo = widget.height()
        info_act_ui = InfoActualizacionDisponible(
            version_actual="0.2.0",
            version_nueva="0.2.1",
            etiqueta="v0.2.1",
            titulo="FDC-SKEMA v0.2.1",
            notas="Mejoras de estabilidad y correcciones.",
            fecha_publicacion="2026-12-30",
            url_pagina="https://github.com/fdcprogramer/FDC-SKEMA/releases/tag/v0.2.1",
            url_deb="https://github.com/fdcprogramer/FDC-SKEMA/releases/download/v0.2.1/fdc-skema_0.2.1_amd64.deb",
            url_appimage="https://github.com/fdcprogramer/FDC-SKEMA/releases/download/v0.2.1/FDC-SKEMA-0.2.1-x86_64.AppImage",
        )
        ajustes.version_actualizacion_descartada = ""
        # Regla estricta: con Internet desactivado jamás aparece barra en widget ni en panel
        ajustes.permiso_internet = False
        widget.establecer_estado_actualizacion(info_act_ui)
        ventana.establecer_estado_actualizacion(info_act_ui)
        _procesar_eventos(app)
        _asegurar(
            widget.barra_actualizacion.isHidden() and ventana.barra_actualizacion.isHidden(),
            "Con permiso_internet=False no debe aparecer ninguna barra de actualización.",
        )

        # Solo con Internet activo y nueva versión confirmada aparece la barra en widget y panel
        ajustes.permiso_internet = True
        widget.establecer_estado_actualizacion(info_act_ui)
        ventana.establecer_estado_actualizacion(info_act_ui)
        _procesar_eventos(app)
        _asegurar(
            not widget.barra_actualizacion.isHidden()
            and not ventana.barra_actualizacion.isHidden()
            and "Actualización disponible · v0.2.1" in widget.barra_actualizacion.etiqueta_aviso.text()
            and widget.barra_actualizacion.boton_actualizar.text() == "Actualizar"
            and widget.barra_actualizacion.boton_descartar.text() == "Descartar"
            and widget.height() == alto_widget_previo,
            "La barra de actualización en widget/panel no mostró estado, botones o alteró el alto del widget.",
        )

        # Traducción en caliente a inglés de la barra de actualización
        gestor_idioma.establecer_idioma("en")
        gestor_idioma.aplicar_a_widget(widget.barra_actualizacion)
        _procesar_eventos(app)
        _asegurar(
            "Update available · v0.2.1" in widget.barra_actualizacion.etiqueta_aviso.text()
            and widget.barra_actualizacion.boton_actualizar.text() == "Update"
            and widget.barra_actualizacion.boton_descartar.text() == "Dismiss",
            f"Traducción EN de barra de actualización inesperada: {widget.barra_actualizacion.etiqueta_aviso.text()}",
        )
        gestor_idioma.establecer_idioma("es")

        # Diálogo de actualización con espía de URL y acción Descartar
        urls_abiertas_spy: list[str] = []
        dlg_act = DialogoActualizarAplicacion(
            info_act_ui,
            gestor_temas=gestor_temas,
            formato_instalacion="deb",
            abridor_url=lambda u: (urls_abiertas_spy.append(u), True)[1],
            parent=ventana,
        )
        dlg_act.boton_descargar.click()
        _asegurar(
            urls_abiertas_spy == [info_act_ui.url_deb],
            f"DialogoActualizarAplicacion no abrió la URL .deb esperada: {urls_abiertas_spy}",
        )

        # Descartar versión oculta ambas barras y persiste; versión más nueva vuelve a mostrarse
        ajustes.version_actualizacion_descartada = "0.2.1"
        widget.establecer_estado_actualizacion(info_act_ui)
        ventana.establecer_estado_actualizacion(info_act_ui)
        _asegurar(
            widget.barra_actualizacion.isHidden() and ventana.barra_actualizacion.isHidden(),
            "Al descartar v0.2.1 deben ocultarse las barras en widget y panel.",
        )
        info_act_ui_2 = InfoActualizacionDisponible(
            version_actual="0.2.0",
            version_nueva="0.2.2",
            etiqueta="v0.2.2",
            titulo="FDC-SKEMA v0.2.2",
            notas="Nueva versión posterior.",
            fecha_publicacion="2027-01-05",
            url_pagina="https://github.com/fdcprogramer/FDC-SKEMA/releases/tag/v0.2.2",
        )
        widget.establecer_estado_actualizacion(info_act_ui_2)
        ventana.establecer_estado_actualizacion(info_act_ui_2)
        _asegurar(
            not widget.barra_actualizacion.isHidden() and not ventana.barra_actualizacion.isHidden(),
            "Una versión posterior (v0.2.2) debe volver a mostrarse aunque v0.2.1 haya sido descartada.",
        )

        # Al desactivar Internet nuevamente, las barras desaparecen de inmediato
        ajustes.permiso_internet = False
        widget.establecer_estado_actualizacion(info_act_ui_2)
        ventana.establecer_estado_actualizacion(info_act_ui_2)
        _asegurar(
            widget.barra_actualizacion.isHidden() and ventana.barra_actualizacion.isHidden(),
            "Al desactivar Internet deben ocultarse inmediatamente las barras de actualización.",
        )
        _asegurar(
            not hasattr(dialogo_cfg, "boton_comprobar_actualizaciones"),
            "DialogoConfiguracion no debe agregar controles permanentes de actualización.",
        )

        # Panel de plantillas en Configuración + Botones de impresión + Candados estrictos Avanzado / Web SEO
        from fdc_skema.nucleo.compuerta_red import obtener_compuerta_red
        from fdc_skema.nucleo.servicio_web_seo import AVISO_CANDADO_INTERNET, AVISO_CANDADO_MODELO_IA

        dialogo_cfg.panel_plantillas_negocio.cargar_datos()
        dialogo_cfg.panel_plantillas_personal.cargar_datos()
        _asegurar(
            dialogo_cfg.panel_plantillas_negocio.lbl_miniatura.pixmap() is not None
            and not dialogo_cfg.panel_plantillas_negocio.lbl_miniatura.pixmap().isNull(),
            "PanelConfiguracionPlantillasAmbito no renderizó la miniatura en vivo.",
        )
        _asegurar(
            hasattr(ventana.vista_reportes.panel_emitir_documento, "btn_imprimir")
            and hasattr(ventana.vista_reportes.panel_emitir_documento, "btn_previa_impresion")
            and hasattr(ventana.vista_reportes, "boton_imprimir_rep")
            and hasattr(ventana.vista_estados_cuenta, "boton_imprimir_estado_cuenta"),
            "Faltan botones de Vista Previa / Impresión en Documentos, Reportes o Estados de Cuenta.",
        )

        # Candado 1: con Internet apagado, Avanzado bloquea activación y muestra aviso exacto
        dialogo_cfg.chk_internet.setChecked(False)
        dialogo_cfg._actualizar_candados_avanzado()
        _asegurar(
            not dialogo_cfg.chk_web_seo_habilitado.isEnabled()
            and not dialogo_cfg.lbl_banner_candado_internet.isHidden()
            and dialogo_cfg.lbl_banner_candado_internet.text() == AVISO_CANDADO_INTERNET,
            "Candado 1 en Configuración -> Avanzado no bloqueó o no mostró el aviso exacto.",
        )

        # VistaSitioWebSeo con Internet apagado -> bloquea sincronización e IA con AVISO_CANDADO_INTERNET
        ajustes.permiso_internet = False
        obtener_compuerta_red().configurar(False, True)
        ventana.vista_web_seo.evaluar_candados()
        _asegurar(
            not ventana.vista_web_seo.marco_candado_internet.isHidden()
            and ventana.vista_web_seo.lbl_candado_internet.text() == AVISO_CANDADO_INTERNET
            and not ventana.vista_web_seo.btn_sincronizar_seo.isEnabled()
            and not ventana.vista_web_seo.btn_ejecutar_analisis_seo.isEnabled(),
            "Candado 1 en VistaSitioWebSeo no bloqueó correctamente con Internet desactivado.",
        )

        # Candado 2: con Internet activo pero sin modelo IA configurado -> métricas habilitadas, IA SEO bloqueada
        ajustes.permiso_internet = True
        ajustes.url_motor_ia = ""
        ajustes.modelo_ia = ""
        obtener_compuerta_red().configurar(True, True)
        dialogo_cfg.chk_internet.setChecked(True)
        dialogo_cfg._actualizar_candados_avanzado()
        _asegurar(
            dialogo_cfg.chk_web_seo_habilitado.isEnabled(),
            "Al activar Internet en Integración debe habilitarse el interruptor en Avanzado.",
        )
        ventana.vista_web_seo.evaluar_candados()
        _asegurar(
            ventana.vista_web_seo.marco_candado_internet.isHidden()
            and ventana.vista_web_seo.btn_sincronizar_seo.isEnabled()
            and not ventana.vista_web_seo.btn_ejecutar_analisis_seo.isEnabled()
            and ventana.vista_web_seo.lbl_candado_ia.text() == AVISO_CANDADO_MODELO_IA,
            "Candado 2 en VistaSitioWebSeo no bloqueó el análisis IA sin modelo configurado.",
        )

        # Al configurar modelo local (Ollama/Basalt), se desbloquea el análisis SEO IA
        ajustes.url_motor_ia = "http://127.0.0.1:11434/api/chat"
        ajustes.modelo_ia = "llama3.2"
        ventana.vista_web_seo.evaluar_candados()
        _asegurar(
            ventana.vista_web_seo.btn_ejecutar_analisis_seo.isEnabled()
            and ventana.vista_web_seo.lbl_candado_ia.isHidden(),
            "Con Internet y modelo IA local configurados debe habilitarse el análisis SEO IA.",
        )
        ajustes.permiso_internet = False
        obtener_compuerta_red().configurar(False, True)

        # Salto bidireccional sin ratón entre el cuerpo de la app y la calculadora contable (Ctrl+Alt+C)
        from PySide6.QtWidgets import QLineEdit
        from fdc_skema.nucleo.gestor_atajos import BANDERAS_ATAJO_ACTIVO_KDE

        _asegurar(
            BANDERAS_ATAJO_ACTIVO_KDE == "uint32 6"
            and (int(BANDERAS_ATAJO_ACTIVO_KDE.split()[1]) & 2) == 2,
            "KGlobalAccel debe usar uint32 6 (SetPresent | NoAutoloading) para activar Ctrl+Alt+S.",
        )

        _asegurar(
            dialogo_cfg.ed_atajo_calculadora.keySequence().toString() == "Ctrl+Alt+C",
            "DialogoConfiguracion debe exponer el atajo predeterminado Ctrl+Alt+C para la calculadora.",
        )
        ventana.show()
        ventana.activar_pestana_por_indice(1)
        _procesar_eventos(app)
        campo_cuerpo = next(
            (
                w
                for w in ventana.vista_movimientos.findChildren(QLineEdit)
                if w.isVisible() and w.isEnabled() and w.objectName() != "qt_spinbox_lineedit"
            ),
            ventana.barra_pestanas,
        )
        campo_cuerpo.setFocus()
        _procesar_eventos(app)
        foco_esperado_cuerpo = ventana._widget_foco_actual()
        ventana.lienzo.mostrar_vista_previa_documento(True)
        _procesar_eventos(app)
        salto_a_calc = ventana._atajo_calculadora.trigger()
        _procesar_eventos(app)
        _asegurar(
            salto_a_calc is None
            and not ventana.lienzo.vista_previa_documento_activa()
            and ventana.foco_en_calculadora()
            and ventana._widget_foco_actual()
            is ventana.lienzo.calculadora.pantalla_expresion,
            "Ctrl+Alt+C debe descubrir la calculadora y enfocar su campo de expresión.",
        )
        ventana.lienzo.calculadora.pantalla_expresion.setText("250*4")
        ventana.lienzo.calculadora.evaluar()
        _procesar_eventos(app)
        ventana._atajo_calculadora.trigger()
        _procesar_eventos(app)
        _asegurar(
            not ventana.foco_en_calculadora()
            and ventana._widget_foco_actual() is foco_esperado_cuerpo,
            "Pulsar Ctrl+Alt+C nuevamente desde la calculadora debe devolver el foco al mismo campo del cuerpo.",
        )

        # Formularios diferenciados de Ingreso / Egreso / Transferencia y DialogoMovimientoCuenta en áreas de cuentas
        from fdc_skema.interfaz.componentes.dialogo_movimiento_cuenta import DialogoMovimientoCuenta

        vm = ventana.vista_movimientos
        ventana.cambiar_a_ambito("personal")
        ventana.activar_pestana_por_indice(1)
        _procesar_eventos(app)

        vm.boton_modo_ingreso.click()
        _procesar_eventos(app)
        _asegurar(
            vm.selector_tipo.currentData() == "ingreso"
            and "Receptora" in vm.caja_bloque_cuenta.title()
            and "#10B981" in vm.marco_identidad_formulario.styleSheet()
            and vm.contenedor_cuotas.isHidden()
            and vm.selector_cuenta_destino.isHidden(),
            "VistaMovimientos no activó correctamente el estilo de formulario de Ingreso.",
        )

        vm.boton_modo_gasto.click()
        _procesar_eventos(app)
        _asegurar(
            vm.selector_tipo.currentData() == "gasto"
            and "Pagadora" in vm.caja_bloque_cuenta.title()
            and "#EF4444" in vm.marco_identidad_formulario.styleSheet()
            and not vm.contenedor_cuotas.isHidden(),
            "VistaMovimientos no activó correctamente el estilo de formulario de Egreso.",
        )

        vm.boton_modo_transferencia.click()
        _procesar_eventos(app)
        _asegurar(
            vm.selector_tipo.currentData() == "transferencia"
            and "#0284C7" in vm.marco_identidad_formulario.styleSheet()
            and not vm.selector_cuenta_destino.isHidden()
            and vm.contenedor_categoria.isHidden(),
            "VistaMovimientos no activó correctamente el estilo de formulario de Transferencia.",
        )

        # Registrar cobro directo en cuenta Personal desde VistaMovimientos sin tocar saldo_inicial
        sf = ventana.servicio_finanzas
        mon_test = str(sf.obtener_moneda_principal()["codigo"])
        id_cta_per = sf.agregar_cuenta("Banco Ingreso Test", "banco", "personal", mon_test, "100.00")
        id_cta_neg = sf.agregar_cuenta("Caja Cobro Negocio", "efectivo", "negocio", mon_test, "250.00")
        id_cat_ing = sf.agregar_categoria("Cobro Test", "ingreso", "personal", "operativo", "0.00")
        vm.refrescar_datos("personal")
        vm.boton_modo_ingreso.click()
        idx_cta_per = vm.selector_cuenta_origen.findData(id_cta_per)
        _asegurar(idx_cta_per >= 0, "No apareció la cuenta Personal en selector_cuenta_origen.")
        vm.selector_cuenta_origen.setCurrentIndex(idx_cta_per)
        _asegurar(
            vm.selector_categoria.findData(id_cat_ing) >= 0,
            "Las categorías de ingreso deben aparecer al usar el formulario de Ingreso.",
        )
        vm.campo_monto.establecer_valor("40.00")
        vm.campo_descripcion.setText("Cobro prueba ingreso")
        vm._guardar()
        saldo_per_tras_vm = sf.calcular_saldo_cuenta(id_cta_per)
        _asegurar(
            saldo_per_tras_vm == Decimal("140.00"),
            f"El ingreso desde VistaMovimientos debía dejar saldo en 140.00 y dio {saldo_per_tras_vm}.",
        )

        # DialogoMovimientoCuenta: sumar saldo en Personal y Negocio y validar presencia de botones en las 3 áreas
        dlg_ing_per = DialogoMovimientoCuenta(sf, ambito="personal", id_cuenta_inicial=id_cta_per, tipo_inicial="ingreso")
        dlg_ing_per.campo_monto.establecer_valor("60.00")
        dlg_ing_per.campo_descripcion.setText("Abono cliente personal")
        _asegurar(
            "#10B981" in dlg_ing_per.marco_impacto.styleSheet()
            and dlg_ing_per.registrar() is not None
            and sf.calcular_saldo_cuenta(id_cta_per) == Decimal("200.00"),
            "DialogoMovimientoCuenta en Personal no sumó correctamente 60.00 al saldo actual.",
        )

        dlg_ing_neg = DialogoMovimientoCuenta(sf, ambito="negocio", id_cuenta_inicial=id_cta_neg, tipo_inicial="ingreso")
        dlg_ing_neg.campo_monto.establecer_valor("150.00")
        dlg_ing_neg.campo_descripcion.setText("Cobro factura negocio")
        _asegurar(
            dlg_ing_neg.registrar() is not None
            and sf.calcular_saldo_cuenta(id_cta_neg) == Decimal("400.00"),
            "DialogoMovimientoCuenta en Negocio no sumó correctamente 150.00 al saldo actual.",
        )

        cta_per_row = next(c for c in sf.obtener_saldos_cuentas("personal") if int(c["id"]) == id_cta_per)
        _asegurar(
            Decimal(str(cta_per_row["saldo_inicial"])) == Decimal("100.00"),
            "Registrar ingresos no debe modificar saldo_inicial de la cuenta.",
        )

        dialogo_cfg._refrescar_tablas_ambito("personal")
        _asegurar(
            hasattr(ventana.vista_cuentas, "boton_cuenta_ingreso")
            and hasattr(ventana.vista_cuentas, "boton_cuenta_egreso")
            and hasattr(ventana.vista_estados_cuenta, "boton_registrar_ingreso_cuenta")
            and hasattr(ventana.vista_estados_cuenta, "boton_registrar_egreso_cuenta")
            and "btn_cta_ingreso" in dialogo_cfg._ctrl_personal
            and "btn_cta_egreso" in dialogo_cfg._ctrl_negocio
            and dialogo_cfg._ctrl_personal["tabla_cuentas"].columnCount() == 6,
            "Faltan botones + Ingreso / − Egreso o la columna Saldo actual en las áreas de cuentas.",
        )

        # Validación de DialogoFechasCuotasPersonalizadas, SelectorRecurrenciaCategoria y cuotas en UI
        from fdc_skema.interfaz.componentes.dialogo_cuotas_personalizadas import (
            DialogoFechasCuotasPersonalizadas,
        )
        from fdc_skema.interfaz.componentes.selector_recurrencia import (
            SelectorRecurrenciaCategoria,
        )

        dlg_cuotas = DialogoFechasCuotasPersonalizadas(
            monto_referencia=Decimal("600.00"),
        )
        dlg_cuotas.spin_cantidad.setValue(6)
        dlg_cuotas._repartir_monto_total()
        dlg_cuotas._validar_y_aceptar()
        cuotas_6 = dlg_cuotas.obtener_cuotas()
        _asegurar(
            len(cuotas_6) == 6
            and sum((Decimal(str(c["monto"])) for c in cuotas_6), Decimal("0.00")) == Decimal("600.00"),
            "DialogoFechasCuotasPersonalizadas no repartió 600.00 en 6 cuotas exactas.",
        )

        sel_prog = SelectorRecurrenciaCategoria()
        sel_prog.establecer_recurrencia("mensual", 31)
        _asegurar(
            sel_prog.obtener_programacion() == ("mensual", 31, None, ""),
            "SelectorRecurrenciaCategoria no preservó opción 'Todos los últimos de cada mes' (31).",
        )
        sel_prog.establecer_recurrencia("personalizado", None, None, dlg_cuotas.obtener_json_cuotas())
        frec_p, dia_p, mes_p, json_p = sel_prog.obtener_programacion()
        _asegurar(
            frec_p == "personalizado" and dia_p is None and mes_p is None and "20" in json_p,
            "SelectorRecurrenciaCategoria no cargó el plan personalizado de 6 cuotas.",
        )
        _asegurar(
            sel_prog.chk_personalizado.isChecked() and "6 cuotas" in sel_prog.boton_editar_cuotas.text(),
            "El botón de cuotas no mostró el resumen '6 cuotas'.",
        )

        # Deuda con 6 cuotas personalizadas en VistaPatrimonioDeudas
        vista_pat = ventana.vista_patrimonio
        vista_pat.refrescar_datos("personal")
        vista_pat.deuda_nombre.setText("Curso 6 cuotas")
        vista_pat.deuda_saldo.establecer_valor("600.00")
        vista_pat.deuda_minimo.establecer_valor("100.00")
        vista_pat.deuda_programacion.establecer_recurrencia(
            "personalizado", None, None, dlg_cuotas.obtener_json_cuotas()
        )
        vista_pat._crear_deuda()
        _asegurar(
            vista_pat.tabla_deudas.columnCount() == 8
            and any(
                vista_pat.tabla_deudas.item(r, 1).text() == "Curso 6 cuotas"
                and "6 cuotas" in vista_pat.tabla_deudas.item(r, 7).text()
                for r in range(vista_pat.tabla_deudas.rowCount())
            ),
            "VistaPatrimonioDeudas no registró ni mostró la deuda con 6 cuotas personalizadas.",
        )

        # Gasto programado en 4 cuotas personalizadas desde VistaMovimientos
        vista_mov = ventana.vista_movimientos
        vista_mov._seleccionar_tipo("gasto")
        vista_mov.selector_cuenta_origen.setCurrentIndex(
            max(0, vista_mov.selector_cuenta_origen.findData(id_cta_per))
        )
        vista_mov.campo_monto.establecer_valor("50.00")
        vista_mov.campo_descripcion.setText("Seguro UI cuotas")
        cuotas_4 = [
            {"cuota": i, "fecha": f"2027-0{i}-10", "monto": "50.00"}
            for i in range(1, 5)
        ]
        vista_mov.selector_programacion.establecer_cuotas_personalizadas(cuotas_4)
        vista_mov._guardar()
        movs_seguro = [
            m for m in sf.listar_movimientos({"ambito": "personal"})
            if "Seguro UI cuotas" in str(m["descripcion"] or "")
        ]
        _asegurar(
            len(movs_seguro) == 4
            and all(m["cuotas_totales"] == 4 for m in movs_seguro),
            f"VistaMovimientos debió crear 4 cuotas de 'Seguro UI cuotas', creó {len(movs_seguro)}.",
        )

        # Captura financiera rápida en WidgetCalendarioEscritorio + registros incompletos
        from fdc_skema.interfaz.componentes.dialogo_completar_incompleto import (
            DialogoCompletarRegistroIncompleto,
        )

        widget_rap = WidgetCalendarioEscritorio(gestor_bd, ajustes, gestor_temas=gestor_temas)
        widget_rap.show()
        _procesar_eventos(app)
        widget_rap._mostrar_itinerario_lateral()
        _procesar_eventos(app)
        alto_fijo_widget = widget_rap.height()

        # Verificar los 3 modos de ambitos_activos
        ajustes.ambitos_activos = "solo_personal"
        widget_rap._cambiar_modo_panel_lateral("gasto")
        _procesar_eventos(app)
        _asegurar(
            widget_rap.height() == alto_fijo_widget
            and widget_rap.panel_finanzas_widget.cmb_seccion.isHidden()
            and widget_rap.panel_finanzas_widget.lbl_seccion_fija.text() == "Gasto Personal",
            "En solo_personal el panel rápido debe fijar Gasto Personal sin alterar height().",
        )

        ajustes.ambitos_activos = "solo_negocio"
        widget_rap._cambiar_modo_panel_lateral("ingreso")
        _procesar_eventos(app)
        _asegurar(
            widget_rap.height() == alto_fijo_widget
            and widget_rap.panel_finanzas_widget.cmb_seccion.isHidden()
            and widget_rap.panel_finanzas_widget.lbl_seccion_fija.text().startswith("Ingreso de "),
            "En solo_negocio el panel rápido debe fijar Ingreso de <Negocio> sin alterar height().",
        )

        ajustes.ambitos_activos = "personal_negocio"
        widget_rap._cambiar_modo_panel_lateral("gasto")
        _procesar_eventos(app)
        _asegurar(
            widget_rap.height() == alto_fijo_widget
            and not widget_rap.panel_finanzas_widget.cmb_seccion.isHidden()
            and widget_rap.panel_finanzas_widget.cmb_seccion.count() == 2,
            "En personal_negocio el panel rápido debe mostrar selector dual sin alterar height().",
        )

        # Guardar egreso de 30.00 sin cuenta desde el widget
        pfw = widget_rap.panel_finanzas_widget
        pfw.cmb_seccion.setCurrentIndex(pfw.cmb_seccion.findData("personal"))
        pfw.cmb_cuenta.setCurrentIndex(0)
        _asegurar(
            pfw.cmb_cuenta.currentData() is None,
            "La primera opción del selector de cuenta en el widget debe ser pendiente (None).",
        )
        pfw.campo_monto.establecer_valor("30.00")
        pfw.ed_nota.setText("Pago técnico widget UI")
        pfw.btn_guardar.click()
        _procesar_eventos(app)

        _asegurar(
            sf.contar_registros_incompletos("personal") == 1,
            "Guardar sin cuenta desde el widget debe crear 1 registro financiero incompleto.",
        )

        ventana.vista_tablero.refrescar_datos("personal")
        _asegurar(
            any(
                "sin cuenta asignada: 1" in ventana.vista_tablero.lista_alertas.item(i).text().lower()
                for i in range(ventana.vista_tablero.lista_alertas.count())
            ),
            "VistaTablero debe mostrar la alerta de actividad financiera sin cuenta asignada.",
        )

        vista_mov.refrescar_datos("personal")
        _asegurar(
            not vista_mov.marco_incompletos.isHidden(),
            "VistaMovimientos debe mostrar el banner de registros incompletos pendientes.",
        )

        ventana.vista_kanban.refrescar_datos("personal")
        from fdc_skema.nucleo.servicio_kanban import ServicioKanban

        sk_ui = ServicioKanban(gestor_bd)
        inc_rows = sf.listar_registros_incompletos(ambito="personal", solo_pendientes=True)
        id_inc_ui = int(inc_rows[0]["id"])
        dlg_comp = DialogoCompletarRegistroIncompleto(sf, id_inc_ui, gestor_ajustes=ajustes)
        idx_c = dlg_comp.cmb_cuenta.findData(id_cta_per)
        _asegurar(idx_c >= 0, "DialogoCompletarRegistroIncompleto no listó la cuenta personal.")
        dlg_comp.cmb_cuenta.setCurrentIndex(idx_c)
        dlg_comp._confirmar()
        _procesar_eventos(app)
        _asegurar(
            dlg_comp.movimiento_creado_id is not None
            and sf.contar_registros_incompletos("personal") == 0,
            "DialogoCompletarRegistroIncompleto debió completar el registro pendiente.",
        )
        vista_mov.refrescar_datos("personal")
        _asegurar(
            vista_mov.marco_incompletos.isHidden(),
            "El banner de registros incompletos debe ocultarse tras completar la cuenta.",
        )
        tarjetas_ui_fin = [
            t for t in sk_ui.listar_tarjetas_activas("personal")
            if int(t.get("registro_incompleto_id") or 0) == id_inc_ui
        ]
        _asegurar(
            len(tarjetas_ui_fin) == 1 and tarjetas_ui_fin[0]["columna"] == "terminadas",
            "La tarjeta Kanban del registro completado debió pasar a 'terminadas'.",
        )
        widget_rap.close()

        print("OK [15/15]: v0.2.0 UI offscreen (5x5 plantillas, impresión, Kanban+Archivo, Voz HUD, Actualizaciones y Web/SEO).")

        # Bloque 16/16: Simulación de flujo completo + regresión DialogoMovimientoCuenta múltiple + USD->VES
        ajustes.cache_tasas_mundiales = {"USD": "1.00", "VES": "950.00"}
        sf.agregar_moneda("VES", "Bolívar", "Bs.", "0.00105263", es_principal=False)
        id_cta_ves_ui = sf.agregar_cuenta("Banco Mercantil UI", "banco", "personal", "VES", "100000.00")

        # Regresión: alternar + Ingreso / − Egreso con programación múltiple activa en DialogoMovimientoCuenta
        dlg_multi = DialogoMovimientoCuenta(sf, ambito="personal", id_cuenta_inicial=id_cta_per, tipo_inicial="gasto")
        dlg_multi.selector_programacion.combo_modalidad.setCurrentIndex(
            dlg_multi.selector_programacion.combo_modalidad.findData("constante")
        )
        dlg_multi.selector_programacion.spin_pagos.setValue(3)
        dlg_multi._establecer_modo("ingreso")
        _asegurar(
            dlg_multi.selector_estado.count() == 2
            and not dlg_multi.selector_estado.signalsBlocked()
            and "#10B981" in dlg_multi.marco_impacto.styleSheet()
            and dlg_multi.boton_confirmar.text() == "Agendar cuotas / pagos",
            "Regresión en DialogoMovimientoCuenta: _establecer_modo('ingreso') con cuotas dejó estado/estilo roto.",
        )
        dlg_multi._establecer_modo("gasto")
        _asegurar(
            dlg_multi.selector_estado.count() == 2
            and not dlg_multi.selector_estado.signalsBlocked()
            and "#EF4444" in dlg_multi.marco_impacto.styleSheet()
            and dlg_multi.boton_confirmar.text() == "Agendar cuotas / pagos",
            "Regresión en DialogoMovimientoCuenta: _establecer_modo('gasto') con cuotas dejó estado/estilo roto.",
        )
        dlg_multi.campo_monto.establecer_valor("15.00")
        dlg_multi.campo_descripcion.setText("Cuota regresion multi")
        _asegurar(
            dlg_multi.registrar() is not None,
            "DialogoMovimientoCuenta con programación múltiple no registró las cuotas.",
        )

        # Flujo Widget -> gasto 30 USD sin cuenta -> DialogoCompletarRegistroIncompleto en VES (tasa 950)
        widget_sim = WidgetCalendarioEscritorio(gestor_bd, ajustes, gestor_temas=gestor_temas)
        widget_sim.show()
        _procesar_eventos(app)
        widget_sim._mostrar_itinerario_lateral()
        alto_sim = widget_sim.height()
        widget_sim._cambiar_modo_panel_lateral("gasto")
        _procesar_eventos(app)
        _asegurar(widget_sim.height() == alto_sim, "El widget cambió height() al abrir − Egreso.")
        pfw_s = widget_sim.panel_finanzas_widget
        pfw_s.cmb_seccion.setCurrentIndex(pfw_s.cmb_seccion.findData("personal"))
        idx_usd_s = pfw_s.cmb_moneda.findData("USD")
        if idx_usd_s >= 0:
            pfw_s.cmb_moneda.setCurrentIndex(idx_usd_s)
        pfw_s.cmb_cuenta.setCurrentIndex(0)
        pfw_s.campo_monto.establecer_valor("30.00")
        pfw_s.ed_nota.setText("Técnico aire UI")
        pfw_s.btn_guardar.click()
        _procesar_eventos(app)

        pend_ui = sf.listar_registros_incompletos(ambito="personal", solo_pendientes=True)
        _asegurar(len(pend_ui) == 1, "Debe existir 1 registro incompleto tras guardar sin cuenta en simulación.")
        id_inc_s = int(pend_ui[0]["id"])
        dlg_c_ves = DialogoCompletarRegistroIncompleto(sf, id_inc_s, gestor_ajustes=ajustes)
        idx_ves_s = dlg_c_ves.cmb_cuenta.findData(id_cta_ves_ui)
        _asegurar(idx_ves_s >= 0, "No apareció la cuenta VES en DialogoCompletarRegistroIncompleto.")
        dlg_c_ves.cmb_cuenta.setCurrentIndex(idx_ves_s)
        _procesar_eventos(app)
        _asegurar(
            not dlg_c_ves.lbl_tasa.isHidden() and not dlg_c_ves.cont_tasa.isHidden(),
            "Al elegir una cuenta en distinta divisa debe mostrarse el campo de tasa de cambio.",
        )
        dlg_c_ves.ed_tasa.setText("950.00")
        dlg_c_ves._confirmar()
        _procesar_eventos(app)
        _asegurar(
            sf.calcular_saldo_cuenta(id_cta_ves_ui) == Decimal("71500.00"),
            f"Saldo VES tras 30 USD @ 950 debió ser 71500.00 y dio {sf.calcular_saldo_cuenta(id_cta_ves_ui)}.",
        )
        widget_sim.close()

        print("OK [16/16]: simulación integral UI (regresión DialogoMovimientoCuenta múltiple + Widget→Kanban→VES@950).")
        print("EXITO TOTAL: 16/16 bloques de la prueba UI offscreen aprobados.")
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
