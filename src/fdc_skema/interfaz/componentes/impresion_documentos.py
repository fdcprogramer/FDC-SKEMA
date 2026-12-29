"""Impresión física directa y vista previa de impresión (QtPrintSupport + respaldo CUPS)."""

from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path
from typing import Any

from PySide6.QtCore import QProcess
from PySide6.QtGui import QPageLayout
from PySide6.QtWidgets import QDialog, QMessageBox, QWidget

from fdc_skema.interfaz.componentes.renderizador_documentos import (
    RenderizadorDocumentos,
    construir_layout_pagina,
)
from fdc_skema.nucleo.rutas_sistema import obtener_directorio_documentos

try:
    from PySide6.QtPrintSupport import (
        QPrintDialog,
        QPrintPreviewDialog,
        QPrinter,
        QPrinterInfo,
    )

    QT_IMPRESION_DISPONIBLE = True
except ImportError:
    QPrintDialog = None
    QPrintPreviewDialog = None
    QPrinter = None
    QPrinterInfo = None
    QT_IMPRESION_DISPONIBLE = False


def _margenes_personalizados(documento: dict[str, Any], plantilla_pers: dict[str, Any] | None) -> tuple[int, int, int, int] | None:
    p = plantilla_pers if isinstance(plantilla_pers, dict) else documento.get("plantilla_personalizada")
    if not isinstance(p, dict):
        return None
    return (
        int(p.get("margen_izq_mm", 15)),
        int(p.get("margen_sup_mm", 35)),
        int(p.get("margen_der_mm", 15)),
        int(p.get("margen_inf_mm", 20)),
    )


def configurar_impresora_para_documento(
    impresora: Any,
    documento: dict[str, Any],
    plantilla_personalizada: dict[str, Any] | None = None,
) -> None:
    """Configura tamaño de papel (ExactMatch en térmicos) y márgenes en milímetros enteros."""
    layout = construir_layout_pagina(
        str(documento.get("tamano_papel") or "CARTA"),
        cantidad_lineas=len(documento.get("lineas") or []),
        notas_pie=str(documento.get("notas_pie") or ""),
        margenes_mm=_margenes_personalizados(documento, plantilla_personalizada),
    )
    impresora.setPageSize(layout.pageSize())
    impresora.setPageMargins(layout.margins(), QPageLayout.Unit.Millimeter)
    impresora.setDocName(f"FDC-SKEMA · {documento.get('numero_correlativo') or documento.get('titulo_reporte') or 'Documento'}")


def pintar_documento_en_impresora(
    impresora: Any,
    renderizador: RenderizadorDocumentos,
    documento: dict[str, Any],
    **kwargs: Any,
) -> int:
    """Pinta el documento sobre QPrinter leyendo dinámicamente logicalDpiX()."""
    return renderizador.dibujar_en_dispositivo_paginado(
        impresora,
        documento=documento,
        **kwargs,
    )


def mostrar_vista_previa_impresion(
    parent: QWidget | None,
    renderizador: RenderizadorDocumentos,
    documento: dict[str, Any],
    **kwargs: Any,
) -> bool:
    """Abre QPrintPreviewDialog nativo de Qt 6 conectado al renderizador independiente de DPI."""
    if not QT_IMPRESION_DISPONIBLE or QPrinter is None or QPrintPreviewDialog is None:
        QMessageBox.information(
            parent,
            "FDC-SKEMA",
            "El módulo QtPrintSupport no está disponible en este entorno. Usa Exportar PDF.",
        )
        return False

    impresora = QPrinter(QPrinter.PrinterMode.HighResolution)
    configurar_impresora_para_documento(
        impresora,
        documento,
        plantilla_personalizada=kwargs.get("plantilla_personalizada"),
    )
    dialogo = QPrintPreviewDialog(impresora, parent)
    dialogo.setWindowTitle("Vista previa de impresión · FDC-SKEMA")
    dialogo.paintRequested.connect(
        lambda p: pintar_documento_en_impresora(p, renderizador, documento, **kwargs)
    )
    return dialogo.exec() == QDialog.DialogCode.Accepted


def _enviar_pdf_a_cups_lp(ruta_pdf: Path, impresora_nombre: str = "") -> bool:
    """Envía un PDF protegido (0600) a CUPS mediante /usr/bin/lp con QProcess sin shell."""
    bin_lp = shutil.which("lp") or "/usr/bin/lp"
    if not Path(bin_lp).is_file():
        return False
    args: list[str] = []
    if impresora_nombre.strip():
        args.extend(["-d", impresora_nombre.strip()])
    args.append(str(ruta_pdf))
    proceso = QProcess()
    proceso.start(bin_lp, args)
    if not proceso.waitForStarted(5000):
        return False
    proceso.waitForFinished(15000)
    return proceso.exitStatus() == QProcess.ExitStatus.NormalExit and proceso.exitCode() == 0


def imprimir_documento_directo(
    parent: QWidget | None,
    renderizador: RenderizadorDocumentos,
    documento: dict[str, Any],
    **kwargs: Any,
) -> bool:
    """Abre QPrintDialog nativo para imprimir directamente o degrada a CUPS (/usr/bin/lp) 0600."""
    if QT_IMPRESION_DISPONIBLE and QPrinter is not None and QPrintDialog is not None:
        impresora = QPrinter(QPrinter.PrinterMode.HighResolution)
        configurar_impresora_para_documento(
            impresora,
            documento,
            plantilla_personalizada=kwargs.get("plantilla_personalizada"),
        )
        dialogo = QPrintDialog(impresora, parent)
        dialogo.setWindowTitle("Imprimir · FDC-SKEMA")
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return False
        pintar_documento_en_impresora(impresora, renderizador, documento, **kwargs)
        return True

    # Respaldo sin QtPrintSupport: PDF protegido 0600 en carpeta XDG + envío por /usr/bin/lp
    carpeta_docs = obtener_directorio_documentos()
    carpeta_docs.mkdir(parents=True, exist_ok=True, mode=0o700)
    ruta_spool = carpeta_docs / f".impresion_{uuid.uuid4().hex[:8]}.pdf"
    try:
        renderizador.exportar_documento_pdf(ruta_spool, documento, **kwargs)
        try:
            os.chmod(ruta_spool, 0o600)
        except OSError:
            pass
        ok = _enviar_pdf_a_cups_lp(ruta_spool)
        if not ok:
            QMessageBox.warning(
                parent,
                "FDC-SKEMA",
                "No se encontró backend de impresión Qt ni servicio CUPS (/usr/bin/lp) activo.",
            )
        return ok
    finally:
        try:
            if ruta_spool.exists():
                ruta_spool.unlink()
        except OSError:
            pass


__all__ = [
    "QT_IMPRESION_DISPONIBLE",
    "configurar_impresora_para_documento",
    "imprimir_documento_directo",
    "mostrar_vista_previa_impresion",
    "pintar_documento_en_impresora",
]
