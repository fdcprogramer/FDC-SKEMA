"""Gestión e insignia visual de identidad Personal y de Negocio sin dependencias externas."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.rutas_sistema import obtener_directorio_perfiles


def _iniciales_nombre(texto: str) -> str:
    palabras = [p for p in str(texto or "").strip().split() if p]
    if not palabras:
        return "FS"
    if len(palabras) == 1:
        return palabras[0][:2].upper()
    return (palabras[0][0] + palabras[1][0]).upper()


def importar_imagen_perfil(ruta_origen: Path, ambito: str) -> str:
    """Escala y almacena una foto de perfil o logo de negocio en formato PNG privado (0600)."""
    origen = Path(ruta_origen)
    if not origen.is_file():
        raise ValueError("El archivo de imagen seleccionado no existe.")
    imagen = QImage(str(origen))
    if imagen.isNull():
        raise ValueError("No se pudo leer la imagen. Usa PNG, JPG, WEBP o SVG válido.")

    if imagen.width() > 256 or imagen.height() > 256:
        imagen = imagen.scaled(
            256,
            256,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    directorio = obtener_directorio_perfiles()
    nombre_archivo = "logo_negocio.png" if ambito == "negocio" else "perfil_personal.png"
    destino = directorio / nombre_archivo
    descriptor, ruta_temporal = tempfile.mkstemp(
        prefix="perfil-",
        suffix=".png",
        dir=str(directorio),
    )
    os.close(descriptor)
    try:
        if not imagen.save(ruta_temporal, "PNG"):
            raise ValueError("No se pudo guardar la imagen de perfil en formato PNG.")
        os.chmod(ruta_temporal, 0o600)
        os.replace(ruta_temporal, destino)
    finally:
        if os.path.exists(ruta_temporal):
            try:
                os.unlink(ruta_temporal)
            except OSError:
                pass
    return str(destino)


def generar_pixmap_identidad(
    ruta_imagen: str,
    texto_nombre: str,
    lado: int = 32,
    circular: bool = True,
    color_acento: str = "#0284C7",
) -> QPixmap:
    """Genera una miniatura circular (Personal) o redondeada (Negocio) con respaldo de iniciales."""
    dimension = max(16, int(lado))
    lienzo = QPixmap(dimension, dimension)
    lienzo.fill(Qt.GlobalColor.transparent)

    pintor = QPainter(lienzo)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintor.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    rect_exterior = QRectF(0.75, 0.75, dimension - 1.5, dimension - 1.5)
    ruta_recorte = QPainterPath()
    if circular:
        ruta_recorte.addEllipse(rect_exterior)
    else:
        radio = dimension * 0.22
        ruta_recorte.addRoundedRect(rect_exterior, radio, radio)

    acento = QColor(color_acento)
    if not acento.isValid():
        acento = QColor("#0284C7")

    pintor.save()
    pintor.setClipPath(ruta_recorte)

    imagen_cargada = False
    texto_ruta = str(ruta_imagen or "").strip()
    if texto_ruta and Path(texto_ruta).is_file():
        imagen = QImage(texto_ruta)
        if not imagen.isNull():
            ancho = imagen.width()
            alto = imagen.height()
            lado_src = min(ancho, alto)
            if circular:
                x_ini = (ancho - lado_src) // 2
                y_ini = (alto - lado_src) // 2
                recortada = imagen.copy(QRect(x_ini, y_ini, lado_src, lado_src))
                escalada = recortada.scaled(
                    dimension,
                    dimension,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
            else:
                fondo_logo = QColor(255, 255, 255, 235)
                pintor.fillRect(rect_exterior, fondo_logo)
                escalada = imagen.scaled(
                    max(8, dimension - 4),
                    max(8, dimension - 4),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            px = (dimension - escalada.width()) / 2.0
            py = (dimension - escalada.height()) / 2.0
            pintor.drawImage(QRectF(px, py, escalada.width(), escalada.height()), escalada)
            imagen_cargada = True

    if not imagen_cargada:
        fondo_iniciales = QColor(acento)
        fondo_iniciales.setAlpha(46)
        pintor.fillRect(rect_exterior, fondo_iniciales)
        fuente = QFont()
        fuente.setPixelSize(max(9, round(dimension * 0.39)))
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(acento)
        pintor.drawText(rect_exterior, Qt.AlignmentFlag.AlignCenter, _iniciales_nombre(texto_nombre))

    pintor.restore()

    borde = QColor(acento)
    borde.setAlpha(185)
    pintor.setPen(QPen(borde, 1.1))
    pintor.setBrush(Qt.BrushStyle.NoBrush)
    pintor.drawPath(ruta_recorte)
    pintor.end()
    return lienzo


class WidgetIdentidadAmbito(QFrame):
    """Insignia compacta en cabecera con foto/nombre Personal o logo/nombre de Negocio."""

    identidad_pulsada = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ambito = "personal"
        self.setObjectName("insigniaIdentidadAmbito")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        diseno = QHBoxLayout(self)
        diseno.setContentsMargins(6, 2, 8, 2)
        diseno.setSpacing(6)

        self.lbl_icono = QLabel()
        self.lbl_icono.setFixedSize(28, 28)
        self.lbl_icono.setAlignment(Qt.AlignmentFlag.AlignCenter)
        diseno.addWidget(self.lbl_icono)

        columna_txt = QVBoxLayout()
        columna_txt.setContentsMargins(0, 0, 0, 0)
        columna_txt.setSpacing(0)

        self.lbl_nombre = QLabel("Mi hogar")
        self.lbl_nombre.setStyleSheet("font-size: 12px; font-weight: 600;")
        self.lbl_subtitulo = QLabel("")
        self.lbl_subtitulo.setStyleSheet("font-size: 10px;")
        self.lbl_subtitulo.setVisible(False)
        columna_txt.addWidget(self.lbl_nombre)
        columna_txt.addWidget(self.lbl_subtitulo)
        diseno.addLayout(columna_txt)

    def actualizar_identidad(
        self,
        ambito: str,
        gestor_ajustes: GestorAjustes | None,
        color_acento: str = "#0284C7",
    ) -> None:
        self._ambito = "negocio" if ambito == "negocio" else "personal"
        if gestor_ajustes is not None:
            perfil = gestor_ajustes.obtener_datos_perfil(self._ambito)
        else:
            perfil = {
                "ambito": self._ambito,
                "etiqueta_ambito": "Negocio" if self._ambito == "negocio" else "Personal",
                "nombre": "Negocio" if self._ambito == "negocio" else "Mi hogar",
                "identificacion": "",
                "contacto": "",
                "ruta_imagen": "",
            }

        nombre = perfil["nombre"]
        identificacion = perfil["identificacion"]
        self.lbl_nombre.setText(nombre)
        self.lbl_subtitulo.setText(identificacion)
        self.lbl_subtitulo.setVisible(bool(identificacion))

        pixmap = generar_pixmap_identidad(
            perfil["ruta_imagen"],
            nombre,
            lado=28,
            circular=(self._ambito == "personal"),
            color_acento=color_acento,
        )
        self.lbl_icono.setPixmap(pixmap)

        etiqueta_tipo = "logo y datos del negocio" if self._ambito == "negocio" else "foto y datos personales"
        self.setToolTip(f"{nombre} — Clic para configurar {etiqueta_tipo}")

    def mousePressEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        if evento.button() == Qt.MouseButton.LeftButton:
            self.identidad_pulsada.emit(self._ambito)
            evento.accept()
            return
        super().mousePressEvent(evento)


__all__ = [
    "WidgetIdentidadAmbito",
    "generar_pixmap_identidad",
    "importar_imagen_perfil",
]
