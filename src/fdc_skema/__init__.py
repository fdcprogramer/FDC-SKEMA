"""Punto de entrada y orquestador residente en escritorio de FDC-SKEMA."""

from __future__ import annotations

import os
import shutil
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QRectF, QRunnable, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication

from fdc_skema.controlador_aplicacion import ControladorAplicacion
from fdc_skema.interfaz.dialogo_desbloqueo import DialogoDesbloqueo
from fdc_skema.interfaz.temas import GestorTemas
from fdc_skema.interfaz.traductor_ui import obtener_gestor_idioma
from fdc_skema.interfaz.vistas._ayudantes import establecer_decimales_monto_ui
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import (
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
    COMANDO_DICTAR_VOZ,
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
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

VERSION_APLICACION = "0.2.3"

MAPA_BANDERAS_IPC: tuple[tuple[str, str], ...] = (
    ("--alternar-agenda", COMANDO_ALTERNAR_AGENDA),
    ("--traer-frente", COMANDO_TRAER_FRENTE),
    ("--enviar-fondo", COMANDO_ENVIAR_FONDO),
    ("--plegar-agenda", COMANDO_PLEGAR_AGENDA),
    ("--bloquear-boveda", COMANDO_BLOQUEAR_BOVEDA),
    ("--abrir-personal", COMANDO_ABRIR_PERSONAL),
    ("--abrir-negocio", COMANDO_ABRIR_NEGOCIO),
    ("--dictar-voz", COMANDO_DICTAR_VOZ),
)

INTERVALOS_TASAS_MS: dict[str, int] = {
    "15_min": 15 * 60 * 1000,
    "1_hora": 60 * 60 * 1000,
    "6_horas": 6 * 60 * 60 * 1000,
    "24_horas": 24 * 60 * 60 * 1000,
}


class _SenalesSincronizacionTasas(QObject):
    """Señales Qt emitidas al concluir la consulta HTTP en segundo plano."""

    finalizado = Signal(object)


class _TareaSincronizacionTasas(QRunnable):
    """Ejecuta la consulta HTTP de tasas en QThreadPool sin bloquear la interfaz Qt."""

    def __init__(
        self,
        compuerta: object,
        id_portal: str,
        url_fiat: str,
        id_portal_cripto: str,
        url_cripto: str,
        urls_prueba: dict[str, str] | None = None,
    ) -> None:
        super().__init__()
        self._compuerta = compuerta
        self._id_portal = id_portal
        self._url_fiat = url_fiat
        self._id_portal_cripto = id_portal_cripto
        self._url_cripto = url_cripto
        self._urls_prueba = urls_prueba
        self.senales = _SenalesSincronizacionTasas()

    def run(self) -> None:
        tasas_usd: dict[str, Decimal] = {}
        try:
            tasas_usd = self._compuerta.obtener_tasas_portal(
                self._id_portal,
                url_personalizada=self._url_fiat,
                codigo_moneda_base="USD",
                id_portal_cripto=self._id_portal_cripto,
                url_cripto_personalizada=self._url_cripto,
                urls_prueba=self._urls_prueba,
            )
        except (ErrorRedBloqueada, ValueError, OSError):
            tasas_usd = {}
        self.senales.finalizado.emit(tasas_usd)


def aplicar_tasas_sincronizadas_en_memoria(
    tasas_usd: dict[str, Decimal],
    gestor_ajustes: GestorAjustes,
    gestor_bd: GestorBaseDatos,
) -> int:
    """Aplica tasas recibidas desde el hilo trabajador en el hilo principal de Qt."""
    if not tasas_usd or (gestor_bd.tiene_boveda and not gestor_bd.boveda_desbloqueada):
        return 0
    gestor_ajustes.cache_tasas_mundiales = {
        cod: formatear_tasa_moneda(val) for cod, val in tasas_usd.items()
    }
    gestor_ajustes.fecha_actualizacion_tasas = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")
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
    return servicio.actualizar_tasas_monedas(tasas_relativas, tasas_relativas_a_principal=True)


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
    atajo_voz: str = "Ctrl+Alt+M",
) -> None:
    ruta = obtener_ruta_desktop()
    ejecutable = resolver_comando_ejecutable()
    atajo = (atajo_agenda or "Ctrl+Alt+A").strip() or "Ctrl+Alt+A"
    frente = (atajo_frente or "Ctrl+Alt+S").strip() or "Ctrl+Alt+S"
    fondo = (atajo_fondo or "Ctrl+Alt+F").strip() or "Ctrl+Alt+F"
    voz = (atajo_voz or "Ctrl+Alt+M").strip() or "Ctrl+Alt+M"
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
            "Actions=AlternarAgenda;TraerFrente;EnviarFondo;AbrirPersonal;AbrirNegocio;DictarVoz;",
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
            "[Desktop Action DictarVoz]",
            "Name=Dictado rápido por voz",
            f"Exec={_formatear_comando_desktop(ejecutable, '--dictar-voz')}",
            f"X-KDE-Shortcuts={voz}",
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
                "  --dictar-voz        Inicia/detiene el dictado rápido por voz sin robar foco",
                "  --bloquear-boveda   Bloquea la bóveda cifrada y limpia la clave en RAM",
                "  --version, -v       Muestra la versión instalada",
                "  --ayuda, --help, -h Muestra esta ayuda",
            ]
        )
    )


def _procesar_banderas_cli(argumentos: list[str]) -> bool:
    """Atiende banderas CLI informativas o comandos IPC hacia una instancia activa."""
    if any(bandera in argumentos for bandera in ("--version", "-v")):
        print(f"FDC-SKEMA {VERSION_APLICACION} — FDC Electronics Software (GNU GPLv3)")
        return True
    if any(bandera in argumentos for bandera in ("--ayuda", "--help", "-h")):
        _imprimir_ayuda_cli()
        return True
    for bandera, comando in MAPA_BANDERAS_IPC:
        if bandera in argumentos and GestorAtajos.enviar_comando_a_instancia_activa(comando):
            return True
    return False


def main() -> None:
    """Punto de entrada principal de FDC-SKEMA."""
    if _procesar_banderas_cli(sys.argv[1:]):
        return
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
        gestor_ajustes.atajo_dictar_voz,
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

    filtro_inactividad = _FiltroInactividad(aplicacion)
    aplicacion.installEventFilter(filtro_inactividad)

    controlador = ControladorAplicacion(
        aplicacion=aplicacion,
        icono=icono,
        gestor_ajustes=gestor_ajustes,
        gestor_bd=gestor_bd,
        gestor_temas=gestor_temas,
        gestor_idioma=gestor_idioma,
        compuerta=compuerta,
        filtro_inactividad=filtro_inactividad,
        intervalos_tasas_ms=INTERVALOS_TASAS_MS,
        fabrica_tarea_tasas=_TareaSincronizacionTasas,
        aplicar_tasas_fn=aplicar_tasas_sincronizadas_en_memoria,
        asegurar_desktop_fn=asegurar_desktop_file,
        sincronizar_autostart_fn=sincronizar_autostart_escritorio,
        version_aplicacion=VERSION_APLICACION,
    )
    sys.exit(controlador.iniciar())


if __name__ == "__main__":
    main()


__all__ = [
    "ControladorAplicacion",
    "VERSION_APLICACION",
    "asegurar_desktop_file",
    "crear_icono_skema",
    "main",
    "resolver_comando_ejecutable",
    "sincronizar_autostart_escritorio",
]
