"""Gestión de paleta viva, 5 modos de apariencia y estilo cristal para FDC-SKEMA."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QApplication, QWidget

from fdc_skema.nucleo.rutas_sistema import obtener_ruta_socket_ipc


@dataclass
class PaletaAplicacion:
    fondo: str
    texto: str
    panel: str
    base: str
    alterno: str
    boton: str
    texto_boton: str
    acento: str
    texto_acento: str
    texto_atenuado: str = "#94A3B8"
    borde: str = "#334155"
    exito: str = "#22C55E"
    alerta: str = "#F59E0B"
    peligro: str = "#EF4444"


def color_rgba(color_hex: str, opacidad_porcentaje: int) -> str:
    color = QColor(color_hex)
    if not color.isValid():
        color = QColor("#0B1020")
    porcentaje = max(0, min(100, int(opacidad_porcentaje)))
    alfa = round(porcentaje * 255 / 100)
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alfa})"


def _texto_contraste(color_hex: str) -> str:
    color = QColor(color_hex)
    if not color.isValid():
        return "#FFFFFF"
    luminosidad = (0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()) / 255.0
    return "#0F172A" if luminosidad > 0.6 else "#FFFFFF"


def _es_color_oscuro(color: QColor) -> bool:
    if not color.isValid():
        return True
    luminosidad = (0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()) / 255.0
    return luminosidad < 0.5


def _parsear_color_rgb_kde(valor: str) -> QColor | None:
    partes = [p.strip() for p in valor.split(",")]
    if len(partes) < 3:
        return None
    try:
        rojo, verde, azul = (max(0, min(255, int(p))) for p in partes[:3])
    except ValueError:
        return None
    color = QColor(rojo, verde, azul)
    return color if color.isValid() else None


def _mezclar_hex_entero(color_a: QColor, color_b: QColor, porcentaje_b: int) -> QColor:
    """Mezcla dos colores con aritmética entera estricta (0..100)."""
    p = max(0, min(100, int(porcentaje_b)))
    inv = 100 - p
    rojo = (color_a.red() * inv + color_b.red() * p) // 100
    verde = (color_a.green() * inv + color_b.green() * p) // 100
    azul = (color_a.blue() * inv + color_b.blue() * p) // 100
    return QColor(rojo, verde, azul)


def _leer_pares_ini(ruta: Path) -> dict[tuple[str, str], str]:
    try:
        contenido = ruta.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {}
    valores: dict[tuple[str, str], str] = {}
    seccion = ""
    for linea in contenido.splitlines():
        texto = linea.strip()
        if not texto or texto.startswith(("#", ";")):
            continue
        if texto.startswith("[") and texto.endswith("]"):
            seccion = texto[1:-1].strip()
            continue
        if "=" in texto:
            clave, valor = texto.split("=", 1)
            valores[(seccion, clave.strip())] = valor.strip()
    return valores


def _parsear_color_kvantum(valor: str) -> QColor | None:
    limpio = valor.strip()
    if not limpio:
        return None
    if limpio.startswith("#") and len(limpio) == 9:
        # Formato #RRGGBBAA de Kvantum -> conservar RGB para la paleta base
        limpio = limpio[:7]
    color = QColor(limpio)
    return color if color.isValid() else None


def _leer_config_kdeglobals() -> dict[tuple[str, str], str]:
    config_xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    ruta_kde = (Path(config_xdg) if config_xdg else (Path.home() / ".config")) / "kdeglobals"
    if not ruta_kde.exists():
        return {}
    return _leer_pares_ini(ruta_kde)


def _leer_colores_kvantum(valores_kde: dict[tuple[str, str], str]) -> dict[str, QColor]:
    """Lee colores reales del tema Kvantum activo (ej. KvCyan#) cuando KDE lo utiliza."""
    estilo = valores_kde.get(("KDE", "widgetStyle"), "").strip().lower()
    if "kvantum" not in estilo:
        return {}
    config_xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    raiz_cfg = Path(config_xdg) if config_xdg else (Path.home() / ".config")
    ruta_kv = raiz_cfg / "Kvantum" / "kvantum.kvconfig"
    if not ruta_kv.exists():
        return {}
    datos_kv = _leer_pares_ini(ruta_kv)
    nombre_tema = datos_kv.get(("General", "theme"), "").strip()
    if not nombre_tema:
        return {}

    candidatos = (
        raiz_cfg / "Kvantum" / nombre_tema / f"{nombre_tema}.kvconfig",
        raiz_cfg / "Kvantum" / f"{nombre_tema}.kvconfig",
        Path("/usr/share/Kvantum") / nombre_tema / f"{nombre_tema}.kvconfig",
    )
    ruta_tema = next((r for r in candidatos if r.exists()), None)
    if ruta_tema is None:
        return {}
    pares = _leer_pares_ini(ruta_tema)
    claves = (
        "window.color",
        "base.color",
        "alt.base.color",
        "button.color",
        "light.color",
        "dark.color",
        "mid.color",
        "highlight.color",
        "link.color",
    )
    resultado: dict[str, QColor] = {}
    for clave in claves:
        bruto = pares.get(("GeneralColors", clave), "")
        color = _parsear_color_kvantum(bruto)
        if color is not None:
            resultado[clave] = color
    return resultado


def _leer_acento_kde_plasma(valores_kde: dict[tuple[str, str], str]) -> QColor | None:
    """Lee el color de acento real de KDE Plasma desde kdeglobals si está disponible."""
    for candidato in (
        ("General", "AccentColor"),
        ("Colors:Window", "DecorationFocus"),
        ("Colors:Selection", "BackgroundNormal"),
    ):
        bruto = valores_kde.get(candidato, "")
        if bruto:
            color = _parsear_color_rgb_kde(bruto)
            if color is not None:
                return color
    return None


def _paleta_sistema(paleta: QPalette) -> PaletaAplicacion:
    valores_kde = _leer_config_kdeglobals()
    colores_kv = _leer_colores_kvantum(valores_kde)
    acento = _leer_acento_kde_plasma(valores_kde)
    resalte = paleta.color(QPalette.ColorRole.Highlight)
    if acento is None and "link.color" in colores_kv:
        acento = colores_kv["link.color"]
    if acento is None:
        acento_qt = paleta.color(QPalette.ColorRole.Accent)
        if acento_qt.isValid() and acento_qt.name().lower() != "#308cc6":
            acento = acento_qt
        elif resalte.isValid():
            acento = resalte
        elif acento_qt.isValid():
            acento = acento_qt
        else:
            acento = QColor("#38BDF8")

    texto = paleta.color(QPalette.ColorRole.WindowText)
    texto_boton = paleta.color(QPalette.ColorRole.ButtonText)
    texto_acento = paleta.color(QPalette.ColorRole.HighlightedText)

    if colores_kv:
        oscuro_kv = colores_kv.get("dark.color", QColor("#131a1f"))
        ventana_kv = colores_kv.get("window.color", QColor("#385768"))
        base_kv = colores_kv.get("base.color", ventana_kv)
        boton_kv = colores_kv.get("button.color", ventana_kv)
        luz_kv = colores_kv.get("light.color", ventana_kv.lighter(130))

        fondo = _mezclar_hex_entero(oscuro_kv, ventana_kv, 28)
        panel = _mezclar_hex_entero(oscuro_kv, ventana_kv, 42)
        base = _mezclar_hex_entero(oscuro_kv, base_kv, 32)
        alterno = _mezclar_hex_entero(panel, ventana_kv, 35)
        boton = _mezclar_hex_entero(oscuro_kv, boton_kv, 62)
        borde = _mezclar_hex_entero(luz_kv, acento, 25)
        oscuro = _es_color_oscuro(fondo)
    else:
        fondo = paleta.color(QPalette.ColorRole.Window)
        base = paleta.color(QPalette.ColorRole.Base)
        alterno = paleta.color(QPalette.ColorRole.AlternateBase)
        boton = paleta.color(QPalette.ColorRole.Button)
        oscuro = _es_color_oscuro(fondo)
        if oscuro:
            panel = _mezclar_hex_entero(fondo, acento, 8)
            alterno = _mezclar_hex_entero(alterno, acento, 10)
            boton = _mezclar_hex_entero(boton, acento, 14)
            borde = _mezclar_hex_entero(base, acento, 34)
        else:
            panel = base
            borde = base.darker(118)

    texto_atenuado = texto.darker(140).name() if oscuro else texto.lighter(195).name()
    if texto_atenuado.lower() == texto.name().lower():
        texto_atenuado = "#94A3B8" if oscuro else "#64748B"

    return PaletaAplicacion(
        fondo=fondo.name(),
        texto=texto.name(),
        panel=panel.name(),
        base=base.name(),
        alterno=alterno.name(),
        boton=boton.name(),
        texto_boton=texto_boton.name(),
        acento=acento.name(),
        texto_acento=texto_acento.name(),
        texto_atenuado=texto_atenuado,
        borde=borde.name(),
        exito="#22C55E",
        alerta="#F59E0B",
        peligro="#EF4444",
    )


def pintar_fondo_ventana(
    widget: QWidget,
    paleta: PaletaAplicacion,
    transparencia: bool,
    opacidad_ventana: int,
) -> None:
    """Pinta fondo cristal translúcido (compatible con better_blur_dx) y borde fino de acento."""
    pintor = QPainter(widget)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    fondo = QColor(paleta.fondo)
    if transparencia:
        nivel = max(45, min(100, int(opacidad_ventana)))
        fondo.setAlpha(round(nivel * 255 / 100))
    else:
        fondo.setAlpha(255)
    borde = QColor(paleta.acento)
    borde.setAlpha(155 if transparencia else 220)
    rect = QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
    pintor.setBrush(fondo)
    pintor.setPen(QPen(borde, 1.0))
    pintor.drawRoundedRect(rect, 4.0, 4.0)
    pintor.end()


PALETAS_FIJAS: dict[str, dict[str, str]] = {
    "claro": {
        "fondo": "#FFFFFF",
        "texto": "#0F172A",
        "panel": "#FFFFFF",
        "base": "#FFFFFF",
        "alterno": "#F1F5F9",
        "boton": "#F1F5F9",
        "texto_boton": "#0F172A",
        "acento": "#2563EB",
        "texto_acento": "#FFFFFF",
        "texto_atenuado": "#475569",
        "borde": "#CBD5E1",
        "exito": "#15803D",
        "alerta": "#B45309",
        "peligro": "#B91C1C",
    },
    "oscuro": {
        "fondo": "#0B1020",
        "texto": "#E2E8F0",
        "panel": "#111827",
        "base": "#0F172A",
        "alterno": "#1E293B",
        "boton": "#1F2937",
        "texto_boton": "#F1F5F9",
        "acento": "#38BDF8",
        "texto_acento": "#082F49",
        "texto_atenuado": "#94A3B8",
        "borde": "#334155",
        "exito": "#22C55E",
        "alerta": "#F59E0B",
        "peligro": "#F87171",
    },
    "alto_contraste": {
        "fondo": "#000000",
        "texto": "#FFFFFF",
        "panel": "#000000",
        "base": "#000000",
        "alterno": "#1A1A1A",
        "boton": "#000000",
        "texto_boton": "#FFFFFF",
        "acento": "#FFD400",
        "texto_acento": "#000000",
        "texto_atenuado": "#E5E5E5",
        "borde": "#FFFFFF",
        "exito": "#00FF7F",
        "alerta": "#FFD400",
        "peligro": "#FF4D4D",
    },
}


def construir_qpalette(p: PaletaAplicacion) -> QPalette:
    """Construye una QPalette sincronizada con la paleta activa (claro, oscuro, sistema, etc.)."""
    qpal = QPalette()
    color_fondo = QColor(p.fondo)
    color_texto = QColor(p.texto)
    color_base = QColor(p.base)
    color_alterno = QColor(p.alterno)
    color_boton = QColor(p.boton)
    color_texto_boton = QColor(p.texto_boton)
    color_acento = QColor(p.acento)
    color_texto_acento = QColor(p.texto_acento)
    color_atenuado = QColor(p.texto_atenuado)
    color_borde = QColor(p.borde)
    color_panel = QColor(p.panel)

    roles_activos = (
        (QPalette.ColorRole.Window, color_fondo),
        (QPalette.ColorRole.WindowText, color_texto),
        (QPalette.ColorRole.Base, color_base),
        (QPalette.ColorRole.AlternateBase, color_alterno),
        (QPalette.ColorRole.Text, color_texto),
        (QPalette.ColorRole.Button, color_boton),
        (QPalette.ColorRole.ButtonText, color_texto_boton),
        (QPalette.ColorRole.Highlight, color_acento),
        (QPalette.ColorRole.HighlightedText, color_texto_acento),
        (QPalette.ColorRole.Accent, color_acento),
        (QPalette.ColorRole.ToolTipBase, color_panel),
        (QPalette.ColorRole.ToolTipText, color_texto),
        (QPalette.ColorRole.PlaceholderText, color_atenuado),
        (QPalette.ColorRole.Mid, color_borde),
        (QPalette.ColorRole.Link, color_acento),
    )
    for grupo in (
        QPalette.ColorGroup.Active,
        QPalette.ColorGroup.Inactive,
    ):
        for rol, color in roles_activos:
            qpal.setColor(grupo, rol, color)

    for rol, color in roles_activos:
        qpal.setColor(QPalette.ColorGroup.Disabled, rol, color)
    qpal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, color_atenuado)
    qpal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, color_atenuado)
    qpal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, color_atenuado)
    return qpal


def _paleta_desde_dict(datos: dict[str, str]) -> PaletaAplicacion:
    return PaletaAplicacion(**datos)


def _obtener_ruta_svg_marca(color_hex: str) -> str:
    """Genera en XDG_RUNTIME_DIR un SVG vectorial de marca ✓ para casillas QCheckBox."""
    limpio = color_hex.lstrip("#").lower() or "ffffff"
    if not all(c in "0123456789abcdef" for c in limpio) or len(limpio) not in (3, 6):
        limpio = "ffffff"
    ruta_svg = obtener_ruta_socket_ipc(f"fdc-skema-marca-{limpio}.svg")
    if not ruta_svg.exists():
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">'
            f'<path d="M3.2 8.3L6.5 11.6L12.8 4.5" fill="none" stroke="#{limpio}" '
            'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
            "</svg>\n"
        )
        try:
            ruta_svg.parent.mkdir(parents=True, exist_ok=True)
            ruta_svg.write_text(svg, encoding="utf-8")
        except OSError:
            return ""
    return str(ruta_svg).replace("\\", "/")


def _obtener_ruta_svg_flecha(color_hex: str, arriba: bool = True) -> str:
    """Genera en XDG_RUNTIME_DIR un SVG vectorial de flecha ▲/▼ para QSpinBox."""
    limpio = color_hex.lstrip("#").lower() or "e2e8f0"
    if not all(c in "0123456789abcdef" for c in limpio) or len(limpio) not in (3, 6):
        limpio = "e2e8f0"
    direccion = "arriba" if arriba else "abajo"
    ruta_svg = obtener_ruta_socket_ipc(f"fdc-skema-flecha-{direccion}-{limpio}.svg")
    if not ruta_svg.exists():
        puntos = "2,7.5 6,3.5 10,7.5" if arriba else "2,4.5 6,8.5 10,4.5"
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
            f'<polyline points="{puntos}" fill="none" stroke="#{limpio}" '
            'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
            "</svg>\n"
        )
        try:
            ruta_svg.parent.mkdir(parents=True, exist_ok=True)
            ruta_svg.write_text(svg, encoding="utf-8")
        except OSError:
            return ""
    return str(ruta_svg).replace("\\", "/")


def construir_qss(
    p: PaletaAplicacion,
    transparencia: bool = False,
    opacidad_ventana: int = 62,
) -> str:
    nivel_panel = max(32, min(65, int(opacidad_ventana) - 18))
    fondo_panel = color_rgba(p.panel, nivel_panel) if transparencia else p.panel
    fondo_base = color_rgba(p.base, max(36, min(72, nivel_panel + 8))) if transparencia else p.base
    fondo_alterno = color_rgba(p.alterno, max(30, min(64, nivel_panel))) if transparencia else p.alterno
    color_boton_mezclado = (
        p.boton
        if p.fondo.lower() == "#000000" and p.acento.lower() == "#ffd400"
        else _mezclar_hex_entero(QColor(p.boton), QColor(p.acento), 18).name()
    )
    fondo_boton = (
        color_rgba(color_boton_mezclado, max(72, min(92, nivel_panel + 28)))
        if transparencia
        else color_boton_mezclado
    )
    fondo_hover = color_rgba(p.acento, 36)
    fondo_activo = color_rgba(p.acento, 52)
    borde_suave = color_rgba(p.acento, 46) if transparencia else p.borde
    borde_control = color_rgba(p.acento, 58) if transparencia else p.borde
    borde_boton = (
        color_rgba(p.acento, 82)
        if transparencia
        else (
            p.borde
            if p.fondo.lower() == "#000000" and p.acento.lower() == "#ffd400"
            else _mezclar_hex_entero(QColor(p.borde), QColor(p.acento), 55).name()
        )
    )
    borde_casilla = (
        color_rgba(p.acento, 72)
        if transparencia
        else _mezclar_hex_entero(QColor(p.borde), QColor(p.acento), 45).name()
    )
    fondo_casilla = color_rgba(p.base, 72) if transparencia else p.base
    ruta_marca = _obtener_ruta_svg_marca(p.texto_acento)
    regla_marca = f'    image: url("{ruta_marca}");\n' if ruta_marca else ""
    ruta_flecha_arriba = _obtener_ruta_svg_flecha(p.texto, arriba=True)
    ruta_flecha_abajo = _obtener_ruta_svg_flecha(p.texto, arriba=False)
    regla_flecha_arriba = f'    image: url("{ruta_flecha_arriba}");\n' if ruta_flecha_arriba else ""
    regla_flecha_abajo = f'    image: url("{ruta_flecha_abajo}");\n' if ruta_flecha_abajo else ""
    fondo_popup = color_rgba(p.fondo, 92) if transparencia else p.panel

    regla_cristal = (
        f"""
QWidget#ventanaEspacioTrabajo,
QDialog#dialogoConfiguracion,
QDialog#dialogoDesbloqueo,
QDialog#dialogoTasasConversor,
QDialog#dialogoPosponerActividad,
QDialog#dialogoActualizarAplicacion,
QWidget#ventanaEspacioTrabajo .QWidget,
QDialog#dialogoConfiguracion .QWidget,
QDialog#dialogoDesbloqueo .QWidget,
QDialog#dialogoTasasConversor .QWidget,
QDialog#dialogoPosponerActividad .QWidget,
QDialog#dialogoActualizarAplicacion .QWidget {{
    background-color: transparent;
}}
QWidget#ventanaEspacioTrabajo QSplitter,
QWidget#ventanaEspacioTrabajo QStackedWidget,
QWidget#ventanaEspacioTrabajo QTabWidget,
QDialog#dialogoConfiguracion QSplitter,
QDialog#dialogoConfiguracion QStackedWidget,
QDialog#dialogoConfiguracion QTabWidget,
QDialog#dialogoTasasConversor QSplitter,
QDialog#dialogoTasasConversor QStackedWidget,
QDialog#dialogoTasasConversor QTabWidget {{
    background-color: transparent;
    border: none;
}}
"""
        if transparencia
        else ""
    )

    return f"""
QWidget {{
    background-color: {p.fondo};
    color: {p.texto};
    font-size: 13px;
}}
{regla_cristal}
QFrame, QGroupBox {{
    background-color: {fondo_panel};
    border: 1px solid {borde_suave};
    border-radius: 3px;
}}
QGroupBox {{
    margin-top: 8px;
    padding-top: 8px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 4px;
    color: {p.texto_atenuado};
}}
QScrollArea {{
    background-color: transparent;
    border: none;
}}
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit, QKeySequenceEdit {{
    background-color: {fondo_base};
    color: {p.texto};
    border: 1px solid {borde_control};
    border-radius: 2px;
    padding: 4px 6px;
    selection-background-color: {p.acento};
    selection-color: {p.texto_acento};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QTimeEdit:focus, QKeySequenceEdit:focus {{
    border-color: {p.acento};
}}
QSpinBox, QDoubleSpinBox {{
    padding-right: 22px;
    font-weight: 600;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 20px;
    border-left: 1px solid {borde_control};
    border-bottom: 1px solid {borde_suave};
    background-color: {fondo_boton};
    border-top-right-radius: 2px;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 20px;
    border-left: 1px solid {borde_control};
    background-color: {fondo_boton};
    border-bottom-right-radius: 2px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
    background-color: {fondo_hover};
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
{regla_flecha_arriba}    width: 10px;
    height: 10px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
{regla_flecha_abajo}    width: 10px;
    height: 10px;
}}
QComboBox QAbstractItemView {{
    background-color: {fondo_popup};
    color: {p.texto};
    border: 1px solid {borde_control};
    selection-background-color: {p.acento};
    selection-color: {p.texto_acento};
}}
QPushButton {{
    background-color: {fondo_boton};
    color: {p.texto_boton};
    border: 1px solid {borde_boton};
    border-radius: 4px;
    padding: 5px 12px;
    font-weight: 600;
    min-height: 20px;
}}
QPushButton#botonTeclaCalculadora {{
    padding: 3px 6px;
    min-height: 16px;
}}
QFrame#barraAvisoActualizacion {{
    background-color: {color_rgba(p.acento, 28)};
    border: 1px solid {p.acento};
    border-radius: 4px;
}}
QFrame#barraAvisoActualizacion QLabel {{
    background-color: transparent;
    border: none;
    color: {p.texto};
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#botonActualizarApp {{
    background-color: {p.acento};
    color: {p.texto_acento};
    border: 1px solid {p.acento};
    border-radius: 3px;
    padding: 2px 8px;
    min-height: 18px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#botonActualizarApp:hover {{
    background-color: {fondo_activo};
    color: {p.texto};
    border: 1px solid {p.acento};
}}
QPushButton#botonDescartarActualizacion {{
    background-color: transparent;
    color: {p.texto};
    border: 1px solid {borde_suave};
    border-radius: 3px;
    padding: 2px 7px;
    min-height: 18px;
    font-size: 11px;
    font-weight: 500;
}}
QPushButton#botonDescartarActualizacion:hover {{
    background-color: {fondo_hover};
    border: 1px solid {p.acento};
}}
QPushButton:hover {{
    background-color: {fondo_hover};
    border: 1px solid {p.acento};
}}
QPushButton:pressed {{
    background-color: {fondo_activo};
    border: 1px solid {p.acento};
}}
QPushButton:focus {{
    border: 1px solid {p.acento};
}}
QPushButton:checked {{
    background-color: {fondo_activo};
    color: {p.texto};
    border: 1px solid {p.acento};
    font-weight: 600;
}}
QPushButton:disabled {{
    color: {p.texto_atenuado};
    border-color: {borde_suave};
}}
QTableWidget, QListWidget {{
    background-color: {fondo_base};
    alternate-background-color: {fondo_alterno};
    color: {p.texto};
    border: 1px solid {borde_suave};
    gridline-color: {borde_suave};
    selection-background-color: {p.acento};
    selection-color: {p.texto_acento};
}}
QHeaderView::section {{
    background-color: {fondo_alterno};
    color: {p.texto};
    border: 1px solid {borde_suave};
    padding: 4px 6px;
    font-weight: 600;
}}
QTabWidget::pane {{
    border: 1px solid {borde_suave};
    background-color: {fondo_panel};
}}
QTabBar::tab {{
    border: 1px solid {borde_suave};
    border-bottom: none;
    padding: 5px 12px;
    background-color: {fondo_alterno};
    color: {p.texto_atenuado};
}}
QTabBar::tab:selected {{
    background-color: {fondo_panel};
    color: {p.acento};
    border-top: 2px solid {p.acento};
}}
QTabBar#barraNavegacionSuperior::tab {{
    padding: 6px 11px;
    margin-right: 2px;
    border-top-left-radius: 3px;
    border-top-right-radius: 3px;
    background-color: {fondo_alterno};
    color: {p.texto_atenuado};
    border: 1px solid {borde_suave};
    border-bottom: 1px solid {borde_suave};
}}
QTabBar#barraNavegacionSuperior::tab:hover {{
    color: {p.texto};
    border-color: {p.acento};
}}
QTabBar#barraNavegacionSuperior::tab:selected {{
    background-color: {fondo_panel};
    color: {p.acento};
    font-weight: 600;
    border-top: 2px solid {p.acento};
    border-bottom: 2px solid {p.acento};
}}
QFrame#tarjetaAsuntoDia {{
    background-color: {fondo_panel};
    border: 1px solid {borde_suave};
    border-radius: 3px;
}}
QFrame#tarjetaAsuntoDia:hover {{
    border-color: {p.acento};
}}
QWidget#barraAccionesHoverAgenda {{
    background-color: transparent;
}}
QPushButton#botonHoverCompletar,
QPushButton#botonHoverPosponer,
QPushButton#botonHoverEliminar {{
    padding: 2px 4px;
    min-height: 18px;
    font-size: 10px;
    font-weight: 600;
    border-radius: 3px;
    background-color: {fondo_alterno};
    border: 1px solid {borde_suave};
    color: {p.texto};
}}
QPushButton#botonHoverCompletar:hover {{
    border-color: {p.exito};
    color: {p.exito};
    background-color: {color_rgba(p.exito, 28)};
}}
QPushButton#botonHoverPosponer:hover {{
    border-color: {p.acento};
    color: {p.acento};
    background-color: {fondo_hover};
}}
QPushButton#botonHoverEliminar:hover {{
    border-color: {p.peligro};
    color: {p.peligro};
    background-color: {color_rgba(p.peligro, 30)};
}}
QLineEdit#campoMontoContable {{
    font-weight: 600;
    padding: 4px 7px;
}}
QFrame#barraVisorTasas {{
    background-color: {fondo_alterno};
    border: 1px solid {borde_suave};
    border-radius: 3px;
}}
QFrame#barraVisorTasas:hover {{
    border: 1px solid {p.acento};
    background-color: {fondo_hover};
}}
QLabel#chipMonedaVisor {{
    font-size: 11px;
    font-weight: 600;
    color: {p.texto};
    padding: 1px 3px;
}}
QLabel#separadorVisorTasas {{
    color: {p.texto_atenuado};
    font-size: 11px;
}}
QFrame#insigniaIdentidadAmbito {{
    background-color: {fondo_alterno};
    border: 1px solid {borde_suave};
    border-radius: 3px;
}}
QFrame#insigniaIdentidadAmbito:hover {{
    border: 1px solid {p.acento};
    background-color: {fondo_hover};
}}
QCalendarWidget {{
    background-color: {fondo_panel};
    border: 1px solid {borde_suave};
    border-radius: 3px;
}}
QCalendarWidget QWidget#qt_calendar_navigationbar {{
    background-color: {fondo_alterno};
    border: none;
    border-bottom: 1px solid {borde_suave};
}}
QCalendarWidget QToolButton {{
    background-color: transparent;
    color: {p.texto};
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 3px 6px;
    font-weight: 600;
}}
QCalendarWidget QToolButton:hover {{
    background-color: {fondo_hover};
    border: 1px solid {p.acento};
}}
QCalendarWidget QMenu {{
    background-color: {fondo_popup};
    color: {p.texto};
    border: 1px solid {borde_control};
}}
QCalendarWidget QSpinBox {{
    background-color: {fondo_base};
    color: {p.texto};
    border: 1px solid {borde_control};
}}
QCalendarWidget QAbstractItemView:enabled {{
    background-color: {fondo_base};
    color: {p.texto};
    selection-background-color: {fondo_activo};
    selection-color: {p.texto};
    outline: 0;
}}
QCalendarWidget QTableView,
QCalendarWidget QWidget#qt_calendar_calendarview {{
    background-color: {fondo_base};
    alternate-background-color: {fondo_alterno};
    color: {p.texto};
    selection-background-color: {p.acento};
    selection-color: {p.texto_acento};
    outline: 0;
}}
QCalendarWidget QAbstractItemView:disabled {{
    color: {p.texto_atenuado};
}}
QSplitter::handle {{
    background-color: transparent;
}}
QSplitter::handle:horizontal {{
    width: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 transparent, stop:0.33 transparent,
        stop:0.34 {borde_suave}, stop:0.66 {borde_suave},
        stop:0.67 transparent, stop:1 transparent);
}}
QSplitter::handle:vertical {{
    height: 6px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 transparent, stop:0.33 transparent,
        stop:0.34 {borde_suave}, stop:0.66 {borde_suave},
        stop:0.67 transparent, stop:1 transparent);
}}
QSplitter::handle:horizontal:hover,
QSplitter::handle:horizontal:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {color_rgba(p.acento, 28)}, stop:0.30 {color_rgba(p.acento, 45)},
        stop:0.31 {p.acento}, stop:0.69 {p.acento},
        stop:0.70 {color_rgba(p.acento, 45)}, stop:1 {color_rgba(p.acento, 28)});
}}
QSplitter::handle:vertical:hover,
QSplitter::handle:vertical:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {color_rgba(p.acento, 28)}, stop:0.30 {color_rgba(p.acento, 45)},
        stop:0.31 {p.acento}, stop:0.69 {p.acento},
        stop:0.70 {color_rgba(p.acento, 45)}, stop:1 {color_rgba(p.acento, 28)});
}}
QMenu {{
    background-color: {fondo_popup};
    color: {p.texto};
    border: 1px solid {borde_control};
    padding: 4px;
}}
QMenu::item {{
    padding: 5px 18px;
}}
QMenu::item:selected {{
    background-color: {p.acento};
    color: {p.texto_acento};
}}
QScrollBar:vertical {{
    background-color: transparent;
    width: 8px;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background-color: {borde_control};
    min-height: 24px;
    border-radius: 2px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: {p.acento};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar:horizontal {{
    background-color: transparent;
    height: 8px;
    margin: 0px;
}}
QScrollBar::handle:horizontal {{
    background-color: {borde_control};
    min-width: 24px;
    border-radius: 2px;
}}
QScrollBar::handle:horizontal:hover {{
    background-color: {p.acento};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
QProgressBar {{
    border: 1px solid {borde_suave};
    background-color: {fondo_base};
    text-align: center;
    height: 18px;
}}
QProgressBar::chunk {{
    background-color: {p.acento};
}}
QLabel {{
    background-color: transparent;
    border: none;
}}
QCheckBox {{
    background-color: transparent;
    spacing: 8px;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {borde_casilla};
    border-radius: 3px;
    background-color: {fondo_casilla};
}}
QCheckBox::indicator:hover {{
    border: 1px solid {p.acento};
    background-color: {fondo_hover};
}}
QCheckBox::indicator:checked {{
    background-color: {p.acento};
    border: 1px solid {p.acento};
{regla_marca}}}
QCheckBox::indicator:disabled {{
    border: 1px solid {borde_suave};
    background-color: transparent;
}}
"""


def construir_qss_widget_flotante(
    p: PaletaAplicacion,
    transparencia: bool = True,
    opacidad: int = 28,
) -> str:
    nivel = max(5, min(100, int(opacidad)))
    fondo_panel = color_rgba(p.fondo, max(12, min(55, nivel))) if transparencia else p.panel
    fondo_campo = color_rgba(p.base, max(20, min(68, nivel + 10))) if transparencia else p.base
    fondo_hover = color_rgba(p.acento, 28)
    fondo_activo = color_rgba(p.acento, 52)
    borde_suave = color_rgba(p.acento, 42) if transparencia else p.borde
    borde_casilla = (
        color_rgba(p.acento, 75)
        if transparencia
        else _mezclar_hex_entero(QColor(p.borde), QColor(p.acento), 45).name()
    )
    fondo_casilla = color_rgba(p.base, 65) if transparencia else p.base
    ruta_marca = _obtener_ruta_svg_marca(p.texto_acento)
    regla_marca = f'    image: url("{ruta_marca}");\n' if ruta_marca else ""
    linea_pestanas = color_rgba(p.acento, 55) if transparencia else p.borde
    return f"""
QWidget#widgetCalendarioFlotante,
QWidget#widgetCalendarioFlotante QWidget,
QWidget#widgetCalendarioFlotante QFrame,
QWidget#widgetCalendarioFlotante QStackedWidget,
QWidget#widgetCalendarioFlotante QSplitter,
QWidget#widgetCalendarioFlotante QScrollArea,
QWidget#widgetCalendarioFlotante QSizeGrip {{
    background: transparent;
    background-color: transparent;
    border: none;
    color: {p.texto};
}}
QWidget#widgetCalendarioFlotante QFrame#panelCalendario,
QWidget#widgetCalendarioFlotante QFrame#panelItinerario {{
    background-color: transparent;
    border: none;
}}
QWidget#widgetCalendarioFlotante QWidget#barraPestanasCalendario {{
    background-color: transparent;
    border: none;
    border-bottom: 1px solid {linea_pestanas};
}}
QWidget#widgetCalendarioFlotante QFrame#bloqueHora,
QWidget#widgetCalendarioFlotante QFrame#panelCapturaRapida,
QWidget#widgetCalendarioFlotante QFrame#bloqueCompromisos,
QWidget#widgetCalendarioFlotante QFrame#detalleAcordeon {{
    background-color: {fondo_panel};
    border: 1px solid {borde_suave};
    border-radius: 3px;
}}
QWidget#widgetCalendarioFlotante QLabel {{
    background-color: transparent;
    border: none;
    color: {p.texto};
}}
QWidget#widgetCalendarioFlotante QLabel#etiquetaMes {{
    font-size: 16px;
    font-weight: 600;
    color: {p.texto};
}}
QWidget#widgetCalendarioFlotante QLabel#etiquetaResumen {{
    font-size: 12px;
    color: {p.texto_atenuado};
}}
QWidget#widgetCalendarioFlotante QLabel#etiquetaDiaSemana {{
    font-size: 11px;
    font-weight: 600;
    color: {p.texto_atenuado};
}}
QWidget#widgetCalendarioFlotante QPushButton#botonCabecera {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {p.texto};
    padding: 3px 7px;
    border-radius: 2px;
}}
QWidget#widgetCalendarioFlotante QPushButton#botonCabecera:hover,
QWidget#widgetCalendarioFlotante QPushButton#botonCabecera:focus {{
    background-color: {fondo_hover};
    border: 1px solid {p.acento};
}}
QWidget#widgetCalendarioFlotante QPushButton#pestanaVista {{
    background-color: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    color: {p.texto_atenuado};
    padding: 5px 10px;
    font-weight: 500;
}}
QWidget#widgetCalendarioFlotante QPushButton#pestanaVista:hover,
QWidget#widgetCalendarioFlotante QPushButton#pestanaVista:focus {{
    color: {p.texto};
    border: 1px solid {p.acento};
    border-radius: 2px;
}}
QWidget#widgetCalendarioFlotante QPushButton#pestanaVista:checked {{
    background-color: transparent;
    color: {p.texto};
    border: none;
    border-bottom: 2px solid {p.acento};
}}
QWidget#widgetCalendarioFlotante QPushButton#pestanaVista:checked:focus {{
    background-color: {fondo_hover};
    border: 1px solid {p.acento};
    border-bottom: 2px solid {p.acento};
}}
QWidget#widgetCalendarioFlotante QPushButton#celdaPeriodo {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {p.texto};
    padding: 6px;
    border-radius: 3px;
}}
QWidget#widgetCalendarioFlotante QPushButton#celdaPeriodo:hover,
QWidget#widgetCalendarioFlotante QPushButton#celdaPeriodo:focus {{
    background-color: {fondo_hover};
    border: 1px solid {p.acento};
}}
QWidget#widgetCalendarioFlotante QPushButton#celdaPeriodo:checked {{
    background-color: {fondo_activo};
    border: 1px solid {p.acento};
}}
QWidget#widgetCalendarioFlotante QPushButton#botonAcordeon {{
    background-color: transparent;
    border: 1px solid {borde_suave};
    color: {p.texto};
    text-align: left;
    padding: 3px 6px;
    border-radius: 2px;
}}
QWidget#widgetCalendarioFlotante QPushButton#botonAcordeon:hover,
QWidget#widgetCalendarioFlotante QPushButton#botonAcordeon:checked,
QWidget#widgetCalendarioFlotante QPushButton#botonAcordeon:focus {{
    background-color: {fondo_hover};
    border: 1px solid {p.acento};
}}
QWidget#widgetCalendarioFlotante QFrame#itemItinerarioHover {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 1px;
}}
QWidget#widgetCalendarioFlotante QFrame#itemItinerarioHover:hover {{
    background-color: {color_rgba(p.base, max(18, min(55, nivel))) if transparencia else p.alterno};
    border: 1px solid {borde_suave};
}}
QWidget#widgetCalendarioFlotante QPushButton#botonHoverCompletar,
QWidget#widgetCalendarioFlotante QPushButton#botonHoverPosponer,
QWidget#widgetCalendarioFlotante QPushButton#botonHoverEliminar {{
    padding: 2px 4px;
    min-height: 18px;
    font-size: 10px;
    font-weight: 600;
    border-radius: 3px;
    background-color: {fondo_campo};
    border: 1px solid {borde_suave};
    color: {p.texto};
}}
QWidget#widgetCalendarioFlotante QPushButton#botonHoverCompletar:hover {{
    border: 1px solid {p.exito};
    color: {p.exito};
    background-color: {color_rgba(p.exito, 30)};
}}
QWidget#widgetCalendarioFlotante QPushButton#botonHoverPosponer:hover {{
    border: 1px solid {p.acento};
    color: {p.acento};
    background-color: {fondo_hover};
}}
QWidget#widgetCalendarioFlotante QPushButton#botonHoverEliminar:hover {{
    border: 1px solid {p.peligro};
    color: {p.peligro};
    background-color: {color_rgba(p.peligro, 32)};
}}
QWidget#widgetCalendarioFlotante QPushButton#botonPaneles {{
    background-color: {fondo_panel};
    border: 1px solid {borde_suave};
    color: {p.texto};
    padding: 4px 10px;
    border-radius: 3px;
}}
QWidget#widgetCalendarioFlotante QPushButton#botonPaneles:hover,
QWidget#widgetCalendarioFlotante QPushButton#botonPaneles:focus {{
    border: 1px solid {p.acento};
    background-color: {fondo_hover};
}}
QWidget#widgetCalendarioFlotante QFrame#barraAvisoActualizacion {{
    background-color: {color_rgba(p.acento, 34)};
    border: 1px solid {p.acento};
    border-radius: 4px;
}}
QWidget#widgetCalendarioFlotante QFrame#barraAvisoActualizacion QLabel {{
    background-color: transparent;
    border: none;
    color: {p.texto};
    font-size: 11px;
    font-weight: 600;
}}
QWidget#widgetCalendarioFlotante QPushButton#botonActualizarApp {{
    background-color: {p.acento};
    color: {p.texto_acento};
    border: 1px solid {p.acento};
    border-radius: 3px;
    padding: 2px 7px;
    min-height: 18px;
    font-size: 11px;
    font-weight: 600;
}}
QWidget#widgetCalendarioFlotante QPushButton#botonActualizarApp:hover {{
    background-color: {fondo_hover};
    color: {p.texto};
    border: 1px solid {p.acento};
}}
QWidget#widgetCalendarioFlotante QPushButton#botonDescartarActualizacion {{
    background-color: transparent;
    color: {p.texto};
    border: 1px solid {borde_suave};
    border-radius: 3px;
    padding: 2px 6px;
    min-height: 18px;
    font-size: 11px;
    font-weight: 500;
}}
QWidget#widgetCalendarioFlotante QPushButton#botonDescartarActualizacion:hover {{
    background-color: {fondo_hover};
    border: 1px solid {p.acento};
}}
QWidget#widgetCalendarioFlotante QLineEdit,
QWidget#widgetCalendarioFlotante QComboBox,
QWidget#widgetCalendarioFlotante QPlainTextEdit {{
    background-color: {fondo_campo};
    border: 1px solid {borde_suave};
    color: {p.texto};
    border-radius: 2px;
    padding: 3px 5px;
}}
QWidget#widgetCalendarioFlotante QLineEdit:focus,
QWidget#widgetCalendarioFlotante QComboBox:focus,
QWidget#widgetCalendarioFlotante QPlainTextEdit:focus {{
    border: 1px solid {p.acento};
}}
QWidget#widgetCalendarioFlotante QScrollArea {{
    background-color: transparent;
    border: none;
}}
QWidget#widgetCalendarioFlotante QWidget#contenidoHorario {{
    background-color: transparent;
}}
QWidget#widgetCalendarioFlotante QSplitter::handle {{
    width: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 transparent, stop:0.33 transparent,
        stop:0.34 {color_rgba(p.acento, 48)}, stop:0.66 {color_rgba(p.acento, 48)},
        stop:0.67 transparent, stop:1 transparent);
}}
QWidget#widgetCalendarioFlotante QSplitter::handle:hover,
QWidget#widgetCalendarioFlotante QSplitter::handle:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {color_rgba(p.acento, 28)}, stop:0.30 {color_rgba(p.acento, 45)},
        stop:0.31 {p.acento}, stop:0.69 {p.acento},
        stop:0.70 {color_rgba(p.acento, 45)}, stop:1 {color_rgba(p.acento, 28)});
}}
QWidget#widgetCalendarioFlotante QCheckBox {{
    background-color: transparent;
    spacing: 6px;
}}
QWidget#widgetCalendarioFlotante QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid {borde_casilla};
    border-radius: 3px;
    background-color: {fondo_casilla};
}}
QWidget#widgetCalendarioFlotante QCheckBox::indicator:hover {{
    border: 1px solid {p.acento};
    background-color: {fondo_hover};
}}
QWidget#widgetCalendarioFlotante QCheckBox::indicator:checked {{
    background-color: {p.acento};
    border: 1px solid {p.acento};
{regla_marca}}}
"""


class GestorTemas(QObject):
    tema_cambiado = Signal()

    def __init__(
        self,
        app: QApplication,
        obtener_modo,
        obtener_colores_personalizados,
        obtener_transparencia=None,
        obtener_opacidad=None,
    ) -> None:
        super().__init__(app)
        self._app = app
        self._obtener_modo = obtener_modo
        self._obtener_colores_personalizados = obtener_colores_personalizados
        self._obtener_transparencia = obtener_transparencia or (lambda: True)
        self._obtener_opacidad = obtener_opacidad or (lambda: 28)
        self._paleta_nativa = QPalette(app.palette())
        self._ultima_paleta_aplicada: QPalette | None = None
        self._aplicando = False
        self._app.installEventFilter(self)
        sugerencias = self._app.styleHints()
        if hasattr(sugerencias, "colorSchemeChanged"):
            sugerencias.colorSchemeChanged.connect(self._al_cambiar_esquema_sistema)

    def _opacidad_entera(self) -> int:
        try:
            return max(5, min(100, int(self._obtener_opacidad())))
        except (TypeError, ValueError):
            return 28

    def usa_transparencia(self) -> bool:
        modo = str(self._obtener_modo()).strip().lower()
        return (
            bool(self._obtener_transparencia())
            and modo not in ("claro", "alto_contraste")
            and self._opacidad_entera() < 100
        )

    def usa_transparencia_flotante(self) -> bool:
        modo = str(self._obtener_modo()).strip().lower()
        return (
            bool(self._obtener_transparencia())
            and modo not in ("claro", "alto_contraste")
            and self._opacidad_entera() < 100
        )

    def opacidad_ventana(self) -> int:
        if not self.usa_transparencia():
            return 100
        return max(48, min(92, self._opacidad_entera() + 34))

    def _al_cambiar_esquema_sistema(self, *_argumentos) -> None:
        paleta_actual = self._app.palette()
        if (
            self._ultima_paleta_aplicada is None
            or paleta_actual != self._ultima_paleta_aplicada
        ):
            self._paleta_nativa = QPalette(paleta_actual)
        if str(self._obtener_modo()).strip().lower() == "sistema":
            self.aplicar()

    def eventFilter(self, objeto, evento):  # noqa: N802
        if (
            objeto is self._app
            and not self._aplicando
            and evento.type() == QEvent.Type.ApplicationPaletteChange
        ):
            paleta_actual = self._app.palette()
            if (
                self._ultima_paleta_aplicada is not None
                and paleta_actual == self._ultima_paleta_aplicada
            ):
                return super().eventFilter(objeto, evento)
            self._paleta_nativa = QPalette(paleta_actual)
            if str(self._obtener_modo()).strip().lower() == "sistema":
                self.aplicar()
        return super().eventFilter(objeto, evento)

    def paleta_activa(self) -> PaletaAplicacion:
        modo = str(self._obtener_modo()).strip().lower()
        if modo == "sistema":
            return _paleta_sistema(self._paleta_nativa)
        if modo == "personalizado":
            colores = self._obtener_colores_personalizados() or {}
            fondo = str(colores.get("fondo", "#0B1020")).strip() or "#0B1020"
            panel = str(colores.get("panel", "#111827")).strip() or "#111827"
            texto = str(colores.get("texto", "#F8FAFC")).strip() or "#F8FAFC"
            acento = str(colores.get("acento", "#38BDF8")).strip() or "#38BDF8"
            oscuro = _es_color_oscuro(QColor(panel))
            alterno = QColor(panel).lighter(120).name() if oscuro else QColor(panel).darker(108).name()
            borde = QColor(panel).lighter(145).name() if oscuro else QColor(panel).darker(120).name()
            texto_atenuado = QColor(texto).darker(145).name() if oscuro else QColor(texto).lighter(185).name()
            return PaletaAplicacion(
                fondo=fondo,
                texto=texto,
                panel=panel,
                base=panel,
                alterno=alterno,
                boton=alterno,
                texto_boton=texto,
                acento=acento,
                texto_acento=_texto_contraste(acento),
                texto_atenuado=texto_atenuado,
                borde=borde,
                exito="#22C55E",
                alerta="#F59E0B",
                peligro="#EF4444",
            )
        return _paleta_desde_dict(PALETAS_FIJAS.get(modo, PALETAS_FIJAS["oscuro"]))

    def aplicar(self) -> None:
        if self._aplicando:
            return
        self._aplicando = True
        try:
            paleta = self.paleta_activa()
            qpal = construir_qpalette(paleta)
            if self._app.palette() != qpal or self._ultima_paleta_aplicada != qpal:
                self._ultima_paleta_aplicada = QPalette(qpal)
                self._app.setPalette(qpal)
            self._app.setStyleSheet(
                construir_qss(
                    paleta,
                    transparencia=self.usa_transparencia(),
                    opacidad_ventana=self.opacidad_ventana(),
                )
            )
            self.tema_cambiado.emit()
        finally:
            self._aplicando = False


__all__ = [
    "GestorTemas",
    "PALETAS_FIJAS",
    "PaletaAplicacion",
    "color_rgba",
    "construir_qpalette",
    "construir_qss",
    "construir_qss_widget_flotante",
    "pintar_fondo_ventana",
]
