"""Punto de entrada y orquestador residente en escritorio de FDC-SKEMA."""

from __future__ import annotations

import os
import shutil
import sys
import time
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QRectF, QTimer, Qt
from PySide6.QtGui import QAction, QColor, QFont, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from fdc_skema.interfaz.dialogo_configuracion import DialogoConfiguracion
from fdc_skema.interfaz.dialogo_desbloqueo import DialogoDesbloqueo
from fdc_skema.interfaz.temas import GestorTemas
from fdc_skema.interfaz.traductor_ui import obtener_gestor_idioma
from fdc_skema.interfaz.ventana_espacio_trabajo import VentanaEspacioTrabajo
from fdc_skema.interfaz.vistas._ayudantes import establecer_decimales_monto_ui
from fdc_skema.interfaz.widget_calendario import WidgetCalendarioEscritorio
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import (
    ErrorBovedaBloqueada,
    GestorBaseDatos,
    SEIS_DECIMALES,
    convertir_tasa_decimal,
    formatear_tasa_moneda,
)
from fdc_skema.nucleo.compuerta_red import ErrorRedBloqueada, obtener_compuerta_red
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
from fdc_skema.nucleo.rutas_sistema import (
    IDENTIFICADOR_DESKTOP,
    obtener_ruta_autostart,
    obtener_ruta_desktop,
)
from fdc_skema.nucleo.seguridad_boveda import endurecer_proceso_linux
from fdc_skema.nucleo.servicio_agenda import ServicioAgenda
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

VERSION_APLICACION = "0.1.7"

INTERVALOS_TASAS_MS: dict[str, int] = {
    "15_min": 15 * 60 * 1000,
    "1_hora": 60 * 60 * 1000,
    "6_horas": 6 * 60 * 60 * 1000,
    "24_horas": 24 * 60 * 60 * 1000,
}


class _FiltroInactividad(QObject):
    """Registra la última interacción del usuario para bloqueo automático por inactividad."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.ultima_actividad = time.monotonic()

    def eventFilter(self, objeto: QObject, evento: QEvent) -> bool:  # noqa: N802
        if evento.type() in (
            QEvent.Type.KeyPress,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseMove,
            QEvent.Type.Wheel,
            QEvent.Type.TabletPress,
        ):
            self.ultima_actividad = time.monotonic()
        return super().eventFilter(objeto, evento)


def crear_icono_skema() -> QIcon:
    icono = QIcon()
    ruta_svg = Path(f"/usr/share/icons/hicolor/scalable/apps/{IDENTIFICADOR_DESKTOP}.svg")
    if ruta_svg.exists():
        icono_svg = QIcon(str(ruta_svg))
        if not icono_svg.isNull():
            return icono_svg

    for lado in (32, 64, 256):
        lienzo = QPixmap(lado, lado)
        lienzo.fill(Qt.GlobalColor.transparent)
        pintor = QPainter(lienzo)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)

        margen = lado * 0.06
        radio = lado * 0.14
        rect = QRectF(margen, margen, lado - margen * 2, lado - margen * 2)
        pintor.setBrush(QColor("#0B1020"))
        pintor.setPen(QPen(QColor("#00D2FF"), max(1.2, lado * 0.032)))
        pintor.drawRoundedRect(rect, radio, radio)

        franja_alto = lado * 0.20
        rect_franja = QRectF(
            margen + lado * 0.03,
            margen + lado * 0.03,
            lado - (margen + lado * 0.03) * 2,
            franja_alto,
        )
        pintor.setBrush(QColor(0, 210, 255, 42))
        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.drawRoundedRect(rect_franja, radio * 0.65, radio * 0.65)

        color_linea = QColor(0, 210, 255, 110)
        pintor.setPen(QPen(color_linea, max(1.0, lado * 0.014)))
        y_sep = margen + lado * 0.03 + franja_alto
        pintor.drawLine(
            int(margen + lado * 0.04),
            int(y_sep),
            int(lado - margen - lado * 0.04),
            int(y_sep),
        )

        # Anillas superiores estilo calendario
        pintor.setBrush(QColor("#00D2FF"))
        pintor.setPen(Qt.PenStyle.NoPen)
        ancho_anilla = max(2.0, lado * 0.06)
        alto_anilla = max(2.0, lado * 0.075)
        y_anilla = margen + lado * 0.095
        for fx in (0.28, 0.72):
            pintor.drawRoundedRect(
                QRectF(lado * fx - ancho_anilla / 2, y_anilla, ancho_anilla, alto_anilla),
                ancho_anilla * 0.4,
                ancho_anilla * 0.4,
            )

        fuente = QFont("Sans Serif")
        fuente.setPixelSize(max(10, round(lado * 0.38)))
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(QColor("#E2E8F0"))
        rect_texto = QRectF(margen, y_sep, lado - margen * 2, lado - margen - y_sep)
        pintor.drawText(rect_texto, Qt.AlignmentFlag.AlignCenter, "FS")
        pintor.end()
        icono.addPixmap(lienzo)
    return icono


def resolver_comando_ejecutable() -> str:
    appimage = os.environ.get("APPIMAGE", "").strip()
    if appimage and Path(appimage).exists():
        return str(Path(appimage).resolve())
    ejecutable_py = str(Path(sys.executable).resolve())
    if ejecutable_py.startswith("/opt/fdc-skema/") and Path("/usr/bin/fdc-skema").exists():
        return "/usr/bin/fdc-skema"
    candidato = Path(sys.executable).parent / "fdc-skema"
    if candidato.exists():
        return str(candidato.resolve())
    return shutil.which("fdc-skema") or str(Path(sys.argv[0]).resolve())


def _formatear_comando_desktop(ejecutable: str, argumento: str = "") -> str:
    base = f'"{ejecutable}"' if " " in ejecutable else ejecutable
    if argumento:
        return f"{base} {argumento}"
    return base


def asegurar_desktop_file(
    atajo_agenda: str = "Ctrl+Alt+A",
    atajo_frente: str = "Ctrl+Alt+S",
    atajo_fondo: str = "Ctrl+Alt+F",
) -> None:
    ruta = obtener_ruta_desktop()
    ejecutable = resolver_comando_ejecutable()
    atajo = (atajo_agenda or "Ctrl+Alt+A").strip() or "Ctrl+Alt+A"
    frente = (atajo_frente or "Ctrl+Alt+S").strip() or "Ctrl+Alt+S"
    fondo = (atajo_fondo or "Ctrl+Alt+F").strip() or "Ctrl+Alt+F"
    contenido = "\n".join(
        [
            "[Desktop Entry]",
            "Type=Application",
            "Name=FDC-SKEMA",
            "Comment=Agenda diaria, finanzas personales y contabilidad PyME con bóveda cifrada",
            f"Exec={_formatear_comando_desktop(ejecutable, '--alternar-agenda')}",
            f"Icon={IDENTIFICADOR_DESKTOP}",
            "Terminal=false",
            "Categories=Office;Finance;Utility;",
            "X-GNOME-UsesNotifications=true",
            f"X-KDE-Shortcuts={atajo}",
            "Actions=AlternarAgenda;TraerFrente;EnviarFondo;AbrirPersonal;AbrirNegocio;",
            "",
            "[Desktop Action AlternarAgenda]",
            "Name=Alternar agenda FDC-SKEMA",
            f"Exec={_formatear_comando_desktop(ejecutable, '--alternar-agenda')}",
            f"X-KDE-Shortcuts={atajo}",
            "",
            "[Desktop Action TraerFrente]",
            "Name=Traer widget encima",
            f"Exec={_formatear_comando_desktop(ejecutable, '--traer-frente')}",
            f"X-KDE-Shortcuts={frente}",
            "",
            "[Desktop Action EnviarFondo]",
            "Name=Enviar widget al fondo",
            f"Exec={_formatear_comando_desktop(ejecutable, '--enviar-fondo')}",
            f"X-KDE-Shortcuts={fondo}",
            "",
            "[Desktop Action AbrirPersonal]",
            "Name=Abrir ambito Personal",
            f"Exec={_formatear_comando_desktop(ejecutable, '--abrir-personal')}",
            "X-KDE-Shortcuts=Ctrl+Alt+1",
            "",
            "[Desktop Action AbrirNegocio]",
            "Name=Abrir ambito Negocio",
            f"Exec={_formatear_comando_desktop(ejecutable, '--abrir-negocio')}",
            "X-KDE-Shortcuts=Ctrl+Alt+2",
            "",
        ]
    )
    ruta.write_text(contenido, encoding="utf-8")


def sincronizar_autostart_escritorio(activo: bool) -> Path:
    ruta = obtener_ruta_autostart()
    if not activo:
        try:
            if ruta.exists():
                ruta.unlink()
        except OSError:
            pass
        return ruta

    ejecutable = resolver_comando_ejecutable()
    contenido = "\n".join(
        [
            "[Desktop Entry]",
            "Type=Application",
            "Name=FDC-SKEMA",
            "Comment=Agenda diaria, finanzas personales y contabilidad PyME con bóveda cifrada",
            f"Exec={_formatear_comando_desktop(ejecutable)}",
            f"Icon={IDENTIFICADOR_DESKTOP}",
            "Terminal=false",
            "Categories=Office;Finance;Utility;",
            "X-GNOME-Autostart-enabled=true",
            "X-KDE-autostart-after=panel",
            "StartupNotify=false",
            "",
        ]
    )
    ruta.write_text(contenido, encoding="utf-8")
    return ruta


def _imprimir_ayuda_cli() -> None:
    print(
        "\n".join(
            [
                f"FDC-SKEMA {VERSION_APLICACION} — FDC Electronics Software (GNU GPLv3)",
                "",
                "Uso: fdc-skema [opción]",
                "",
                "Opciones:",
                "  --alternar-agenda   Alterna la visibilidad de la agenda/widget",
                "  --traer-frente      Trae el widget o espacio de trabajo encima",
                "  --enviar-fondo      Envía la aplicación al fondo del escritorio",
                "  --plegar-agenda     Repliega la ventana/itinerario y autoguarda",
                "  --abrir-personal    Abre directamente el ámbito Personal",
                "  --abrir-negocio     Abre directamente el ámbito Negocio/Empresa",
                "  --bloquear-boveda   Bloquea la bóveda cifrada y limpia la clave en RAM",
                "  --version, -v       Muestra la versión instalada",
                "  --ayuda, --help, -h Muestra esta ayuda",
            ]
        )
    )


def main() -> None:
    if any(flag in sys.argv[1:] for flag in ("--version", "-v")):
        print(f"FDC-SKEMA {VERSION_APLICACION} — FDC Electronics Software (GNU GPLv3)")
        return
    if any(flag in sys.argv[1:] for flag in ("--ayuda", "--help", "-h")):
        _imprimir_ayuda_cli()
        return

    if "--alternar-agenda" in sys.argv and GestorAtajos.enviar_comando_a_instancia_activa(
        COMANDO_ALTERNAR_AGENDA
    ):
        return
    if "--traer-frente" in sys.argv and GestorAtajos.enviar_comando_a_instancia_activa(
        COMANDO_TRAER_FRENTE
    ):
        return
    if "--enviar-fondo" in sys.argv and GestorAtajos.enviar_comando_a_instancia_activa(
        COMANDO_ENVIAR_FONDO
    ):
        return
    if "--plegar-agenda" in sys.argv and GestorAtajos.enviar_comando_a_instancia_activa(
        COMANDO_PLEGAR_AGENDA
    ):
        return
    if "--bloquear-boveda" in sys.argv and GestorAtajos.enviar_comando_a_instancia_activa(
        COMANDO_BLOQUEAR_BOVEDA
    ):
        return
    if "--abrir-personal" in sys.argv and GestorAtajos.enviar_comando_a_instancia_activa(
        COMANDO_ABRIR_PERSONAL
    ):
        return
    if "--abrir-negocio" in sys.argv and GestorAtajos.enviar_comando_a_instancia_activa(
        COMANDO_ABRIR_NEGOCIO
    ):
        return

    # Instancia única estricta si se invoca sin banderas IPC
    if GestorAtajos.enviar_comando_a_instancia_activa(COMANDO_TRAER_FRENTE):
        return

    endurecer_proceso_linux()
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs, True)
    aplicacion = QApplication(sys.argv)
    QGuiApplication.setDesktopFileName(IDENTIFICADOR_DESKTOP)
    aplicacion.setApplicationName("FDC-SKEMA")
    aplicacion.setOrganizationName("FDC Electronics Software")
    aplicacion.setQuitOnLastWindowClosed(False)

    icono = crear_icono_skema()
    aplicacion.setWindowIcon(icono)

    gestor_ajustes = GestorAjustes()
    establecer_decimales_monto_ui(gestor_ajustes.decimales_monto)
    gestor_idioma = obtener_gestor_idioma()
    gestor_idioma.instalar_en_aplicacion(aplicacion)
    gestor_idioma.establecer_idioma(gestor_ajustes.idioma, emitir=False)
    asegurar_desktop_file(
        gestor_ajustes.atajo_global_agenda,
        gestor_ajustes.atajo_traer_frente,
        gestor_ajustes.atajo_enviar_fondo,
    )
    sincronizar_autostart_escritorio(gestor_ajustes.inicio_automatico)
    gestor_bd = GestorBaseDatos()

    gestor_temas = GestorTemas(
        aplicacion,
        lambda: gestor_ajustes.tema,
        lambda: gestor_ajustes.colores_personalizados,
        lambda: gestor_ajustes.transparencia_widget,
        lambda: gestor_ajustes.opacidad_widget,
    )
    gestor_temas.aplicar()

    if gestor_bd.tiene_boveda:
        dialogo_acceso = DialogoDesbloqueo(gestor_bd, gestor_temas=gestor_temas)
        if dialogo_acceso.exec() != DialogoDesbloqueo.DialogCode.Accepted:
            return
    else:
        gestor_bd.inicializar_esquema()

    compuerta = obtener_compuerta_red()
    compuerta.configurar(
        gestor_ajustes.permiso_internet,
        (not gestor_bd.tiene_boveda) or gestor_bd.boveda_desbloqueada,
    )

    widget = WidgetCalendarioEscritorio(gestor_bd, gestor_ajustes, gestor_temas=gestor_temas)
    ventana = VentanaEspacioTrabajo(
        gestor_bd,
        etiqueta_negocio=gestor_ajustes.etiqueta_ambito_negocio,
        gestor_ajustes=gestor_ajustes,
        gestor_temas=gestor_temas,
    )
    dialogo_configuracion = DialogoConfiguracion(
        gestor_ajustes,
        widget,
        gestor_bd=gestor_bd,
        gestor_temas=gestor_temas,
    )

    filtro_inactividad = _FiltroInactividad(aplicacion)
    aplicacion.installEventFilter(filtro_inactividad)

    bandeja = QSystemTrayIcon(icono, aplicacion)
    bandeja.setToolTip("FDC-SKEMA")
    menu_bandeja = QMenu()

    def asegurar_desbloqueo() -> bool:
        if not gestor_bd.tiene_boveda or gestor_bd.boveda_desbloqueada:
            return True
        dialogo = DialogoDesbloqueo(gestor_bd, gestor_temas=gestor_temas)
        aceptado = dialogo.exec() == DialogoDesbloqueo.DialogCode.Accepted
        if aceptado:
            compuerta.configurar(gestor_ajustes.permiso_internet, True)
            widget.refrescar()
            ventana.refrescar_todo()
        return aceptado

    def restaurar_widget_tras_espacio() -> None:
        if ventana.isVisible():
            return
        if gestor_ajustes.modo_oculto:
            widget.hide()
            return
        widget.refrescar()
        widget.show()
        if widget.en_primer_plano:
            widget.establecer_modo_primer_plano(True)
            widget.enfocar_navegacion_teclado()
        else:
            widget.establecer_modo_primer_plano(False)

    def traer_aplicacion_al_frente() -> None:
        if not asegurar_desbloqueo():
            return
        if ventana.isVisible():
            widget.hide()
            ventana.raise_()
            ventana.activateWindow()
            if QGuiApplication.platformName() == "wayland":
                QTimer.singleShot(20, widget.activar_espacio_en_kwin_wayland)
            return
        widget.refrescar()
        widget.establecer_modo_primer_plano(True)
        widget.enfocar_navegacion_teclado()

    def enviar_aplicacion_al_fondo() -> None:
        ventana.guardar_pendientes()
        if ventana.isVisible():
            ventana.hide()
        if gestor_ajustes.modo_oculto:
            widget.establecer_modo_primer_plano(False)
            widget.hide()
            return
        widget.establecer_modo_primer_plano(False)
        widget.show()

    def replegar_aplicacion() -> None:
        ventana.guardar_pendientes()
        if ventana.isVisible():
            ventana.hide()
            restaurar_widget_tras_espacio()
            return
        widget.replegar()

    def alternar_agenda() -> None:
        if not asegurar_desbloqueo():
            return
        if ventana.isVisible():
            replegar_aplicacion()
            return
        if widget.isVisible():
            widget.hide()
            return
        widget.refrescar()
        widget.show()
        widget.establecer_modo_primer_plano(False)

    def abrir_ambito(ambito: str) -> None:
        destino = "negocio" if ambito == "negocio" else "personal"
        activos = gestor_ajustes.ambitos_activos
        if destino == "personal" and activos == "solo_negocio":
            return
        if destino == "negocio" and activos == "solo_personal":
            return
        if not asegurar_desbloqueo():
            return
        widget.hide()
        ventana.abrir_en_ambito(destino)
        if QGuiApplication.platformName() == "wayland":
            QTimer.singleShot(25, widget.activar_espacio_en_kwin_wayland)

    def bloquear_boveda_activa() -> None:
        ventana.guardar_pendientes()
        ventana.hide()
        widget.hide()
        if gestor_bd.tiene_boveda and gestor_bd.boveda_desbloqueada:
            gestor_bd.bloquear_boveda()
            compuerta.configurar(gestor_ajustes.permiso_internet, False)
            bandeja.showMessage("FDC-SKEMA", "Bóveda bloqueada y memoria limpia.", QSystemTrayIcon.MessageIcon.Information, 3000)

    def salir_aplicacion() -> None:
        ventana.guardar_pendientes()
        if gestor_bd.tiene_boveda and gestor_bd.boveda_desbloqueada:
            gestor_bd.bloquear_boveda()
        aplicacion.quit()

    def reconstruir_menu_bandeja() -> None:
        menu_bandeja.clear()
        acc_alternar = QAction("Mostrar / ocultar agenda", menu_bandeja)
        acc_alternar.triggered.connect(alternar_agenda)
        menu_bandeja.addAction(acc_alternar)

        acc_frente = QAction("Traer widget encima (Ctrl+Alt+S)", menu_bandeja)
        acc_frente.triggered.connect(traer_aplicacion_al_frente)
        menu_bandeja.addAction(acc_frente)

        acc_fondo = QAction("Enviar al fondo (Ctrl+Alt+F)", menu_bandeja)
        acc_fondo.triggered.connect(enviar_aplicacion_al_fondo)
        menu_bandeja.addAction(acc_fondo)

        activos = gestor_ajustes.ambitos_activos
        if activos in ("solo_personal", "personal_negocio"):
            acc_per = QAction("Abrir Personal (Ctrl+Alt+1)", menu_bandeja)
            acc_per.triggered.connect(lambda: abrir_ambito("personal"))
            menu_bandeja.addAction(acc_per)
        if activos in ("solo_negocio", "personal_negocio"):
            acc_neg = QAction(
                f"Abrir {gestor_ajustes.etiqueta_ambito_negocio} (Ctrl+Alt+2)",
                menu_bandeja,
            )
            acc_neg.triggered.connect(lambda: abrir_ambito("negocio"))
            menu_bandeja.addAction(acc_neg)

        menu_bandeja.addSeparator()
        acc_cfg = QAction("Configuración…", menu_bandeja)
        acc_cfg.triggered.connect(lambda: (asegurar_desbloqueo() and dialogo_configuracion.exec()))
        menu_bandeja.addAction(acc_cfg)

        if gestor_bd.tiene_boveda:
            acc_bloq = QAction("Bloquear bóveda", menu_bandeja)
            acc_bloq.triggered.connect(bloquear_boveda_activa)
            menu_bandeja.addAction(acc_bloq)

        menu_bandeja.addSeparator()
        acc_salir = QAction("Salir", menu_bandeja)
        acc_salir.triggered.connect(salir_aplicacion)
        menu_bandeja.addAction(acc_salir)
        gestor_idioma.aplicar_a_menu(menu_bandeja)

    gestor_atajos = GestorAtajos()
    gestor_atajos.iniciar_servidor_ipc()
    gestor_atajos.registrar_atajo_global_portal(
        gestor_ajustes.atajo_global_agenda,
        gestor_ajustes.atajo_traer_frente,
        gestor_ajustes.atajo_enviar_fondo,
    )
    gestor_atajos.agenda_solicitada.connect(alternar_agenda)
    gestor_atajos.frente_solicitado.connect(traer_aplicacion_al_frente)
    gestor_atajos.fondo_solicitado.connect(enviar_aplicacion_al_fondo)
    gestor_atajos.repliegue_solicitado.connect(replegar_aplicacion)
    gestor_atajos.bloqueo_solicitado.connect(bloquear_boveda_activa)
    gestor_atajos.ambito_personal_solicitado.connect(lambda: abrir_ambito("personal"))
    gestor_atajos.ambito_negocio_solicitado.connect(lambda: abrir_ambito("negocio"))

    def aplicar_configuracion_viva() -> None:
        establecer_decimales_monto_ui(gestor_ajustes.decimales_monto)
        gestor_idioma.establecer_idioma(gestor_ajustes.idioma)
        compuerta.configurar(
            gestor_ajustes.permiso_internet,
            (not gestor_bd.tiene_boveda) or gestor_bd.boveda_desbloqueada,
        )
        gestor_temas.aplicar()
        widget.refrescar()
        ventana.actualizar_configuracion()
        if ventana.isVisible() or gestor_ajustes.modo_oculto:
            widget.hide()
        else:
            widget.show()
        gestor_atajos.registrar_atajo_global_portal(
            gestor_ajustes.atajo_global_agenda,
            gestor_ajustes.atajo_traer_frente,
            gestor_ajustes.atajo_enviar_fondo,
        )
        asegurar_desktop_file(
            gestor_ajustes.atajo_global_agenda,
            gestor_ajustes.atajo_traer_frente,
            gestor_ajustes.atajo_enviar_fondo,
        )
        sincronizar_autostart_escritorio(gestor_ajustes.inicio_automatico)
        reconstruir_menu_bandeja()
        if gestor_ajustes.mostrar_bandeja:
            bandeja.show()
        else:
            bandeja.hide()
        programar_temporizador_tasas()

    def abrir_configuracion_seccion(seccion: str = "") -> None:
        if not asegurar_desbloqueo():
            return
        if seccion:
            dialogo_configuracion.abrir_en_seccion(seccion)
        dialogo_configuracion.exec()

    dialogo_configuracion.configuracion_aplicada.connect(aplicar_configuracion_viva)
    dialogo_configuracion.datos_modificados.connect(
        lambda: (widget.refrescar(), ventana.refrescar_todo())
    )
    dialogo_configuracion.bloqueo_solicitado.connect(bloquear_boveda_activa)
    widget.solicitar_configuracion.connect(lambda: abrir_configuracion_seccion(""))
    widget.solicitar_panel.connect(abrir_ambito)
    widget.dia_cambiado.connect(ventana.seleccionar_fecha_iso)
    widget.solicitar_repliegue.connect(replegar_aplicacion)
    widget.solicitar_frente.connect(traer_aplicacion_al_frente)
    widget.solicitar_fondo.connect(enviar_aplicacion_al_fondo)
    widget.agenda_modificada.connect(ventana.refrescar_todo)
    ventana.plegar_solicitado.connect(replegar_aplicacion)
    ventana.solicitar_configuracion.connect(lambda: abrir_configuracion_seccion(""))
    ventana.solicitar_configuracion_seccion.connect(abrir_configuracion_seccion)
    ventana.frente_solicitado.connect(traer_aplicacion_al_frente)
    ventana.fondo_solicitado.connect(enviar_aplicacion_al_fondo)
    ventana.cerrado_por_usuario.connect(restaurar_widget_tras_espacio)
    ventana.agenda_modificada.connect(widget.refrescar)

    # Alertas de agenda (30 s) e inactividad
    def revisar_alertas_e_inactividad() -> None:
        minutos_bloq = gestor_ajustes.minutos_bloqueo_inactividad
        if (
            minutos_bloq > 0
            and gestor_bd.tiene_boveda
            and gestor_bd.boveda_desbloqueada
            and (time.monotonic() - filtro_inactividad.ultima_actividad) >= (minutos_bloq * 60)
        ):
            bloquear_boveda_activa()
            return

        if gestor_bd.tiene_boveda and not gestor_bd.boveda_desbloqueada:
            return
        try:
            servicio_agenda = ServicioAgenda(gestor_bd)
            for evento in servicio_agenda.obtener_alertas_pendientes():
                if bandeja.isVisible():
                    bandeja.showMessage(
                        f"Recordatorio · {evento.titulo}",
                        f"{evento.hora_inicio} — {evento.notas or evento.ambito.capitalize()}",
                        QSystemTrayIcon.MessageIcon.Information,
                        5000,
                    )
                servicio_agenda.marcar_evento_notificado(evento.id)
        except ErrorBovedaBloqueada:
            return

    reloj_alertas = QTimer(aplicacion)
    reloj_alertas.setInterval(30_000)
    reloj_alertas.timeout.connect(revisar_alertas_e_inactividad)
    reloj_alertas.start()

    reloj_tasas = QTimer(aplicacion)

    def sincronizar_tasas_periodicas() -> None:
        if not compuerta.habilitada:
            return
        if gestor_ajustes.portal_tasas == "personalizado" and not gestor_ajustes.url_tasas:
            return
        try:
            tasas_usd = compuerta.obtener_tasas_portal(
                gestor_ajustes.portal_tasas,
                url_personalizada=gestor_ajustes.url_tasas,
                codigo_moneda_base="USD",
                id_portal_cripto=gestor_ajustes.portal_tasas_cripto,
                url_cripto_personalizada=gestor_ajustes.url_tasas_cripto,
            )
            if not tasas_usd:
                return
            gestor_ajustes.cache_tasas_mundiales = {
                cod: formatear_tasa_moneda(val) for cod, val in tasas_usd.items()
            }
            gestor_ajustes.fecha_actualizacion_tasas = datetime.now().strftime("%Y-%m-%d %H:%M")
            servicio = ServicioFinanzas(gestor_bd)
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
            servicio.actualizar_tasas_monedas(tasas_relativas, tasas_relativas_a_principal=True)
            ventana.refrescar_todo()
        except (ErrorRedBloqueada, ValueError, OSError):
            return

    def programar_temporizador_tasas() -> None:
        reloj_tasas.stop()
        intervalo = INTERVALOS_TASAS_MS.get(gestor_ajustes.frecuencia_tasas)
        portal_fiat_listo = (
            gestor_ajustes.portal_tasas != "personalizado"
            or bool(gestor_ajustes.url_tasas)
        )
        portal_cripto_listo = (
            gestor_ajustes.portal_tasas_cripto != "personalizado"
            or bool(gestor_ajustes.url_tasas_cripto)
        )
        if intervalo and gestor_ajustes.permiso_internet and portal_fiat_listo and portal_cripto_listo:
            reloj_tasas.setInterval(intervalo)
            reloj_tasas.start()

    reloj_tasas.timeout.connect(sincronizar_tasas_periodicas)
    programar_temporizador_tasas()

    reconstruir_menu_bandeja()
    bandeja.setContextMenu(menu_bandeja)
    if gestor_ajustes.mostrar_bandeja:
        bandeja.show()

    if not gestor_ajustes.modo_oculto:
        widget.show()
    sys.exit(aplicacion.exec())


if __name__ == "__main__":
    main()


__all__ = [
    "VERSION_APLICACION",
    "asegurar_desktop_file",
    "crear_icono_skema",
    "main",
    "resolver_comando_ejecutable",
    "sincronizar_autostart_escritorio",
]
