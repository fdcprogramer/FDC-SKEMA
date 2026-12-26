"""Gestor multi-idioma en vivo (automático del sistema, Español e Inglés) para Qt 6."""

from __future__ import annotations

import os

from PySide6.QtCore import QEvent, QLocale, QObject, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QDialog,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QSpinBox,
    QTabBar,
    QTabWidget,
    QTableWidget,
    QTextEdit,
    QWidget,
)

from fdc_skema.interfaz.traducciones_en import (
    DICCIONARIO_ES_EN,
    VALORES_CELDA_TABLA_TRADUCIBLES,
    traducir_patron_dinamico_en,
)

ROL_ORIGEN_ES = int(Qt.ItemDataRole.UserRole) + 77


def resolver_idioma_efectivo(
    idioma_configurado: str,
    locale_sistema: str | None = None,
) -> str:
    """Devuelve 'es' o 'en' según el ajuste elegido o el idioma real del sistema."""
    limpio = str(idioma_configurado or "sistema").strip().lower()
    if limpio in ("es", "en"):
        return limpio
    candidato = (locale_sistema or "").strip().lower()
    if not candidato:
        try:
            candidato = QLocale.system().name().strip().lower()
        except Exception:
            candidato = ""
    if not candidato:
        candidato = (
            os.environ.get("LC_ALL", "")
            or os.environ.get("LANG", "")
        ).strip().lower()
    return "es" if candidato.startswith("es") else "en"


def traducir_texto(texto: str, idioma: str | None = None) -> str:
    """Traduce una cadena visible de español al idioma activo preservando datos del usuario."""
    if not texto:
        return texto
    idioma_ef = (
        resolver_idioma_efectivo(idioma)
        if idioma is not None
        else obtener_gestor_idioma().idioma_efectivo
    )
    if idioma_ef == "es":
        return texto

    directa = DICCIONARIO_ES_EN.get(texto)
    if directa is not None:
        return directa

    limpia = texto.strip()
    if limpia and limpia != texto:
        trad = traducir_texto(limpia, idioma_ef)
        if trad != limpia:
            inicio = texto.find(limpia)
            return texto[:inicio] + trad + texto[inicio + len(limpia) :]

    dinamica = traducir_patron_dinamico_en(limpia)
    if dinamica is not None:
        return dinamica

    if limpia.endswith(":") and limpia[:-1] in DICCIONARIO_ES_EN:
        return f"{DICCIONARIO_ES_EN[limpia[:-1]]}:"
    if f"{limpia}:" in DICCIONARIO_ES_EN:
        return DICCIONARIO_ES_EN[f"{limpia}:"].rstrip(":")

    return texto


def tr(texto: str, idioma: str | None = None) -> str:
    """Alias breve para traducciones directas (p. ej. QPainter.drawText)."""
    return traducir_texto(texto, idioma)


def _es_celda_traducible(texto: str) -> bool:
    if not texto:
        return False
    if texto in VALORES_CELDA_TABLA_TRADUCIBLES:
        return True
    if texto.startswith(
        (
            "Mensual · ",
            "Quincenal · ",
            "Semanal · ",
            "Bimestral · ",
            "Trimestral · ",
            "Anual · ",
        )
    ):
        return True
    return False


class GestorIdioma(QObject):
    """Aplica y revierte en vivo traducciones sobre cualquier árbol QWidget o QMenu."""

    idioma_cambiado = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._idioma_configurado: str = "sistema"
        self._idioma_efectivo: str = resolver_idioma_efectivo("sistema")
        self._app_instalada: QApplication | None = None
        self._aplicando: bool = False

    @property
    def idioma_configurado(self) -> str:
        return self._idioma_configurado

    @property
    def idioma_efectivo(self) -> str:
        return self._idioma_efectivo

    def instalar_en_aplicacion(self, aplicacion: QApplication) -> None:
        if self._app_instalada is aplicacion:
            return
        aplicacion.installEventFilter(self)
        self._app_instalada = aplicacion

    def establecer_idioma(self, idioma_configurado: str, emitir: bool = True) -> str:
        nuevo_cfg = str(idioma_configurado or "sistema").strip().lower()
        if nuevo_cfg not in ("sistema", "es", "en"):
            nuevo_cfg = "sistema"
        nuevo_ef = resolver_idioma_efectivo(nuevo_cfg)
        cambio = (nuevo_cfg != self._idioma_configurado) or (nuevo_ef != self._idioma_efectivo)
        self._idioma_configurado = nuevo_cfg
        self._idioma_efectivo = nuevo_ef

        if self._app_instalada is not None:
            for ventana in self._app_instalada.topLevelWidgets():
                self.aplicar_a_widget(ventana)
        if cambio and emitir:
            self.idioma_cambiado.emit(self._idioma_efectivo)
        return self._idioma_efectivo

    def eventFilter(self, objeto: QObject, evento: QEvent) -> bool:  # noqa: N802
        if not self._aplicando and evento.type() == QEvent.Type.Show:
            if isinstance(objeto, QMenu):
                self.aplicar_a_menu(objeto)
            elif isinstance(objeto, QDialog) or (
                isinstance(objeto, QWidget) and objeto.isWindow()
            ):
                self.aplicar_a_widget(objeto)
        return super().eventFilter(objeto, evento)

    def _sincronizar_propiedad(
        self,
        obj: QObject,
        clave: str,
        valor_actual: str,
        escritor,
    ) -> None:
        prop_es = f"_fdc_es_{clave}"
        prop_mostrado = f"_fdc_mostrado_{clave}"
        ultimo_mostrado = obj.property(prop_mostrado)
        origen_es = obj.property(prop_es)

        if origen_es is None or (
            isinstance(ultimo_mostrado, str) and valor_actual != ultimo_mostrado
        ):
            origen_es = valor_actual
            obj.setProperty(prop_es, origen_es)

        origen_str = str(origen_es)
        destino = (
            origen_str
            if self._idioma_efectivo == "es"
            else traducir_texto(origen_str, self._idioma_efectivo)
        )
        obj.setProperty(prop_mostrado, destino)
        if valor_actual != destino:
            escritor(destino)

    def aplicar_a_menu(self, menu: QMenu) -> None:
        if self._aplicando:
            return
        self._aplicando = True
        try:
            self._traducir_menu_interno(menu)
        finally:
            self._aplicando = False

    def _traducir_menu_interno(self, menu: QMenu) -> None:
        for accion in menu.actions():
            if not accion.isSeparator():
                self._sincronizar_propiedad(
                    accion, "text", accion.text(), accion.setText
                )
                if accion.toolTip():
                    self._sincronizar_propiedad(
                        accion, "toolTip", accion.toolTip(), accion.setToolTip
                    )
            submenu = accion.menu()
            if submenu is not None:
                self._traducir_menu_interno(submenu)

    def aplicar_a_widget(self, raiz: QWidget) -> None:
        if self._aplicando or raiz is None:
            return
        self._aplicando = True
        try:
            self._traducir_arbol_interno(raiz)
        finally:
            self._aplicando = False

    def _traducir_arbol_interno(self, raiz: QWidget) -> None:
        nodos: list[QWidget] = [raiz, *raiz.findChildren(QWidget)]
        for w in nodos:
            if w.windowTitle():
                self._sincronizar_propiedad(
                    w, "windowTitle", w.windowTitle(), w.setWindowTitle
                )
            if w.toolTip():
                self._sincronizar_propiedad(w, "toolTip", w.toolTip(), w.setToolTip)

            if isinstance(w, QLabel):
                self._sincronizar_propiedad(w, "text", w.text(), w.setText)
            elif isinstance(w, QAbstractButton):
                self._sincronizar_propiedad(w, "text", w.text(), w.setText)
            elif isinstance(w, QGroupBox):
                self._sincronizar_propiedad(w, "title", w.title(), w.setTitle)
            elif isinstance(w, (QLineEdit, QPlainTextEdit, QTextEdit)):
                ph = w.placeholderText()
                if ph:
                    self._sincronizar_propiedad(
                        w, "placeholderText", ph, w.setPlaceholderText
                    )
            elif isinstance(w, QProgressBar):
                fmt = w.format()
                if fmt:
                    self._sincronizar_propiedad(w, "format", fmt, w.setFormat)
            elif isinstance(w, QSpinBox):
                suf = w.suffix()
                if suf:
                    self._sincronizar_propiedad(w, "suffix", suf, w.setSuffix)
                sp = w.specialValueText()
                if sp:
                    self._sincronizar_propiedad(
                        w, "specialValueText", sp, w.setSpecialValueText
                    )
            elif isinstance(w, QTabWidget):
                for idx in range(w.count()):
                    self._sincronizar_propiedad(
                        w,
                        f"tabText_{idx}",
                        w.tabText(idx),
                        lambda txt, tw=w, i=idx: tw.setTabText(i, txt),
                    )
                    tip = w.tabToolTip(idx)
                    if tip:
                        self._sincronizar_propiedad(
                            w,
                            f"tabToolTip_{idx}",
                            tip,
                            lambda txt, tw=w, i=idx: tw.setTabToolTip(i, txt),
                        )
            elif isinstance(w, QTabBar):
                for idx in range(w.count()):
                    self._sincronizar_propiedad(
                        w,
                        f"tabBarText_{idx}",
                        w.tabText(idx),
                        lambda txt, tb=w, i=idx: tb.setTabText(i, txt),
                    )
                    tip = w.tabToolTip(idx)
                    if tip:
                        self._sincronizar_propiedad(
                            w,
                            f"tabBarToolTip_{idx}",
                            tip,
                            lambda txt, tb=w, i=idx: tb.setTabToolTip(i, txt),
                        )
            elif isinstance(w, QComboBox):
                w.blockSignals(True)
                try:
                    for idx in range(w.count()):
                        actual = w.itemText(idx)
                        guardado = w.itemData(idx, ROL_ORIGEN_ES)
                        ultimo = w.property(f"_fdc_cmb_mostrado_{idx}")
                        if guardado is None or (
                            isinstance(ultimo, str) and actual != ultimo
                        ):
                            guardado = actual
                            w.setItemData(idx, guardado, ROL_ORIGEN_ES)
                        origen_str = str(guardado)
                        destino = (
                            origen_str
                            if self._idioma_efectivo == "es"
                            else traducir_texto(origen_str, self._idioma_efectivo)
                        )
                        w.setProperty(f"_fdc_cmb_mostrado_{idx}", destino)
                        if actual != destino:
                            w.setItemText(idx, destino)
                finally:
                    w.blockSignals(False)
            elif isinstance(w, QTableWidget):
                for col in range(w.columnCount()):
                    item_h = w.horizontalHeaderItem(col)
                    if item_h is not None:
                        guardado = item_h.data(ROL_ORIGEN_ES)
                        actual = item_h.text()
                        if guardado is None:
                            guardado = actual
                            item_h.setData(ROL_ORIGEN_ES, guardado)
                        destino = (
                            str(guardado)
                            if self._idioma_efectivo == "es"
                            else traducir_texto(str(guardado), self._idioma_efectivo)
                        )
                        if actual != destino:
                            item_h.setText(destino)
                for fila in range(w.rowCount()):
                    for col in range(w.columnCount()):
                        item_c = w.item(fila, col)
                        if item_c is None:
                            continue
                        actual = item_c.text()
                        guardado = item_c.data(ROL_ORIGEN_ES)
                        if guardado is None:
                            if not _es_celda_traducible(actual):
                                continue
                            guardado = actual
                            item_c.setData(ROL_ORIGEN_ES, guardado)
                        destino = (
                            str(guardado)
                            if self._idioma_efectivo == "es"
                            else traducir_texto(str(guardado), self._idioma_efectivo)
                        )
                        if actual != destino:
                            item_c.setText(destino)
            elif isinstance(w, QListWidget):
                for fila in range(w.count()):
                    item_l = w.item(fila)
                    if item_l is None:
                        continue
                    actual = item_l.text()
                    guardado = item_l.data(ROL_ORIGEN_ES)
                    if guardado is None:
                        guardado = actual
                        item_l.setData(ROL_ORIGEN_ES, guardado)
                    destino = (
                        str(guardado)
                        if self._idioma_efectivo == "es"
                        else traducir_texto(str(guardado), self._idioma_efectivo)
                    )
                    if actual != destino:
                        item_l.setText(destino)
            elif isinstance(w, QMenu):
                self._traducir_menu_interno(w)

        for accion in raiz.findChildren(QAction):
            if accion.text():
                self._sincronizar_propiedad(
                    accion, "text", accion.text(), accion.setText
                )
            if accion.toolTip():
                self._sincronizar_propiedad(
                    accion, "toolTip", accion.toolTip(), accion.setToolTip
                )


_INSTANCIA_GESTOR_IDIOMA: GestorIdioma | None = None


def obtener_gestor_idioma() -> GestorIdioma:
    global _INSTANCIA_GESTOR_IDIOMA
    if _INSTANCIA_GESTOR_IDIOMA is None:
        _INSTANCIA_GESTOR_IDIOMA = GestorIdioma()
    return _INSTANCIA_GESTOR_IDIOMA


__all__ = [
    "GestorIdioma",
    "ROL_ORIGEN_ES",
    "obtener_gestor_idioma",
    "resolver_idioma_efectivo",
    "tr",
    "traducir_texto",
]
