"""Pestaña Sitio Web y SEO (GA4, Search Console, PageSpeed y Análisis SEO con IA)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from PySide6.QtCore import QThreadPool, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.impresion_documentos import (
    imprimir_documento_directo,
    mostrar_vista_previa_impresion,
)
from fdc_skema.interfaz.componentes.renderizador_documentos import RenderizadorDocumentos
from fdc_skema.interfaz.traductor_ui import obtener_gestor_idioma
from fdc_skema.interfaz.vistas._ayudantes import crear_divisor_vista, crear_tabla_sola_seleccion
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import GestorBaseDatos
from fdc_skema.nucleo.compuerta_red import obtener_compuerta_red
from fdc_skema.nucleo.servicio_ia import ConfiguracionIA
from fdc_skema.nucleo.servicio_web_seo import (
    AVISO_CANDADO_INTERNET,
    AVISO_CANDADO_MODELO_IA,
    ConfiguracionWebSeo,
    ServicioWebSeo,
    TareaAnalisisSeoIA,
    TareaConsultaWebSeo,
    evaluar_candado_ia_seo,
)


class VistaSitioWebSeo(QWidget):
    """Panel de monitoreo Web / SEO bajo candados estrictos de Internet e IA."""

    cambio_registrado = Signal()
    solicitar_configuracion_integracion = Signal()

    def __init__(
        self,
        gestor_ajustes: GestorAjustes | None,
        gestor_bd: GestorBaseDatos | None,
        gestor_temas: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.gestor_ajustes = gestor_ajustes
        self.gestor_bd = gestor_bd
        self.gestor_temas = gestor_temas
        self._ambito = "negocio"
        self.servicio_web_seo = ServicioWebSeo(obtener_compuerta_red())
        self.renderizador = RenderizadorDocumentos()
        self._metricas_actuales: dict[str, Any] = {
            "url_sitio": "",
            "ga4_tiempo_real": {"usuarios_activos": 0, "vistas_recientes": 0, "pantallas": []},
            "ga4_historico": {"total_vistas": 0, "total_usuarios": 0, "paginas": []},
            "gsc_consultas": {"clics_totales": 0, "impresiones_totales": 0, "posicion_media": Decimal("0.00"), "filas": []},
            "gsc_paginas": {"clics_totales": 0, "impresiones_totales": 0, "posicion_media": Decimal("0.00"), "filas": []},
            "pagespeed": {"puntaje_seo": 0, "puntaje_rendimiento": 0, "auditorias_criticas": []},
        }
        self._tarea_sync: TareaConsultaWebSeo | None = None
        self._tarea_ia: TareaAnalisisSeoIA | None = None
        self._reloj_auto = QTimer(self)
        self._reloj_auto.timeout.connect(self._sincronizar_si_visible)
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(10, 10, 10, 10)
        raiz.setSpacing(8)

        # Banner de Candado 1 (Internet)
        self.marco_candado_internet = QFrame()
        lay_c1 = QHBoxLayout(self.marco_candado_internet)
        lay_c1.setContentsMargins(8, 6, 8, 6)
        self.lbl_candado_internet = QLabel(AVISO_CANDADO_INTERNET)
        self.lbl_candado_internet.setWordWrap(True)
        self.lbl_candado_internet.setStyleSheet("font-weight: 600; color: #F59E0B;")
        self.btn_ir_integracion = QPushButton("Abrir Integración…")
        self.btn_ir_integracion.clicked.connect(self.solicitar_configuracion_integracion.emit)
        lay_c1.addWidget(self.lbl_candado_internet, 1)
        lay_c1.addWidget(self.btn_ir_integracion)
        raiz.addWidget(self.marco_candado_internet)

        # Cabecera de acciones
        barra_sup = QHBoxLayout()
        self.lbl_url_sitio_activa = QLabel("Sitio Web y SEO")
        self.lbl_url_sitio_activa.setStyleSheet("font-size: 14px; font-weight: 700;")
        self.btn_sincronizar_seo = QPushButton("Sincronizar métricas ahora")
        self.btn_pdf_seo = QPushButton("Exportar PDF SEO")
        self.btn_previa_seo = QPushButton("Vista Previa de Impresión")
        self.btn_imprimir_seo = QPushButton("Imprimir")
        self.btn_sincronizar_seo.clicked.connect(self.sincronizar_metricas)
        self.btn_pdf_seo.clicked.connect(self._exportar_pdf_seo)
        self.btn_previa_seo.clicked.connect(self._vista_previa_seo)
        self.btn_imprimir_seo.clicked.connect(self._imprimir_seo)
        barra_sup.addWidget(self.lbl_url_sitio_activa, 1)
        barra_sup.addWidget(self.btn_sincronizar_seo)
        barra_sup.addWidget(self.btn_pdf_seo)
        barra_sup.addWidget(self.btn_previa_seo)
        barra_sup.addWidget(self.btn_imprimir_seo)
        raiz.addLayout(barra_sup)

        # 6 Tarjetas KPI superiores
        rejilla_kpi = QGridLayout()
        rejilla_kpi.setSpacing(6)
        self.tarjetas_kpi: dict[str, QLabel] = {}
        definiciones = (
            ("tiempo_real", "Usuarios en Tiempo Real"),
            ("vistas_28d", "Vistas (28 días)"),
            ("clics", "Clics Orgánicos"),
            ("impresiones", "Impresiones SEO"),
            ("posicion", "Posición Media"),
            ("puntaje_seo", "Puntaje SEO Técnico (0-100)"),
        )
        for col, (clave, titulo) in enumerate(definiciones):
            caja = QFrame()
            lay_c = QVBoxLayout(caja)
            lay_c.setContentsMargins(8, 6, 8, 6)
            lbl_t = QLabel(titulo)
            lbl_t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_t.setStyleSheet("font-size: 11px;")
            lbl_v = QLabel("—")
            lbl_v.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_v.setStyleSheet("font-size: 15px; font-weight: 700;")
            lay_c.addWidget(lbl_t)
            lay_c.addWidget(lbl_v)
            rejilla_kpi.addWidget(caja, 0, col)
            self.tarjetas_kpi[clave] = lbl_v
        raiz.addLayout(rejilla_kpi)

        # Divisor vertical principal: tablas gemelas arriba + análisis IA abajo
        self.divisor_vertical = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "web_seo_divisor_vertical",
            [270, 210],
        )

        self.divisor_tablas = crear_divisor_vista(
            Qt.Orientation.Horizontal,
            self.gestor_ajustes,
            "web_seo_divisor_tablas",
            [420, 420],
        )

        grupo_pag = QGroupBox("Páginas / Posts Más Leídos (GA4)")
        lay_pag = QVBoxLayout(grupo_pag)
        self.tabla_paginas = crear_tabla_sola_seleccion(
            ["Ruta / Página", "Título", "Vistas", "Usuarios"]
        )
        lay_pag.addWidget(self.tabla_paginas, 1)

        grupo_q = QGroupBox("Consultas / Palabras Clave SEO (Search Console)")
        lay_q = QVBoxLayout(grupo_q)
        self.tabla_consultas = crear_tabla_sola_seleccion(
            ["Consulta", "Clics", "Impresiones", "CTR %", "Posición"]
        )
        lay_q.addWidget(self.tabla_consultas, 1)

        self.divisor_tablas.addWidget(grupo_pag)
        self.divisor_tablas.addWidget(grupo_q)
        self.divisor_vertical.addWidget(self.divisor_tablas)

        # Panel inferior: Análisis SEO y Recomendaciones con IA (Candado 1 + Candado 2)
        grupo_ia = QGroupBox("Análisis SEO y Recomendaciones con IA")
        lay_ia = QVBoxLayout(grupo_ia)
        self.lbl_candado_ia = QLabel(AVISO_CANDADO_MODELO_IA)
        self.lbl_candado_ia.setWordWrap(True)
        self.lbl_candado_ia.setStyleSheet("font-weight: 600; color: #F59E0B;")
        lay_ia.addWidget(self.lbl_candado_ia)

        fila_ia = QHBoxLayout()
        self.btn_ejecutar_analisis_seo = QPushButton("Generar análisis SEO y recomendaciones")
        self.btn_ejecutar_analisis_seo.clicked.connect(self.ejecutar_analisis_seo_ia)
        self.lbl_estado_seo = QLabel("")
        self.lbl_estado_seo.setStyleSheet("font-size: 11px;")
        fila_ia.addWidget(self.btn_ejecutar_analisis_seo)
        fila_ia.addWidget(self.lbl_estado_seo, 1)
        lay_ia.addLayout(fila_ia)

        self.txt_analisis_seo = QPlainTextEdit()
        self.txt_analisis_seo.setReadOnly(True)
        self.txt_analisis_seo.setPlaceholderText(
            "El diagnóstico de oportunidades SEO y recomendaciones de la IA aparecerá aquí…"
        )
        lay_ia.addWidget(self.txt_analisis_seo, 1)

        self.divisor_vertical.addWidget(grupo_ia)
        raiz.addWidget(self.divisor_vertical, 1)

    def limpiar_sesion(self) -> None:
        self._reloj_auto.stop()
        self.servicio_web_seo.limpiar_cache_token()

    def evaluar_candados(self) -> tuple[bool, bool]:
        """Actualiza los Candados 1 (Internet) y 2 (Modelo IA) en vivo."""
        internet_ok = bool(
            self.gestor_ajustes is not None
            and self.gestor_ajustes.permiso_internet
            and obtener_compuerta_red().habilitada
        )
        self.marco_candado_internet.setVisible(not internet_ok)
        self.btn_sincronizar_seo.setEnabled(internet_ok)

        if not internet_ok:
            self._reloj_auto.stop()
            self.lbl_candado_ia.setText(AVISO_CANDADO_INTERNET)
            self.lbl_candado_ia.setVisible(True)
            self.btn_ejecutar_analisis_seo.setEnabled(False)
            return False, False

        if self.gestor_ajustes is not None:
            ia_ok, aviso_ia = evaluar_candado_ia_seo(self.gestor_ajustes, self.gestor_bd)
        else:
            ia_ok, aviso_ia = False, AVISO_CANDADO_MODELO_IA

        self.lbl_candado_ia.setText(aviso_ia or AVISO_CANDADO_MODELO_IA)
        self.lbl_candado_ia.setVisible(not ia_ok)
        self.btn_ejecutar_analisis_seo.setEnabled(ia_ok)
        return True, ia_ok

    def refrescar_datos(self, ambito: str | None = None) -> None:
        self._ambito = "personal" if ambito == "personal" else "negocio"
        internet_ok, _ia_ok = self.evaluar_candados()
        if self.gestor_ajustes is not None:
            cfg = ConfiguracionWebSeo.desde_boveda(self.gestor_ajustes, self.gestor_bd)
            self.lbl_url_sitio_activa.setText(
                f"Sitio Web y SEO · {cfg.url_sitio}" if cfg.url_sitio else "Sitio Web y SEO"
            )
            if internet_ok and cfg.habilitado:
                self._reloj_auto.setInterval(max(1, cfg.intervalo_minutos) * 60 * 1000)
                if not self._reloj_auto.isActive():
                    self._reloj_auto.start()
            else:
                self._reloj_auto.stop()
        obtener_gestor_idioma().aplicar_a_widget(self)

    def _sincronizar_si_visible(self) -> None:
        if self.isVisible():
            self.sincronizar_metricas()

    def aplicar_metricas_en_ui(self, metricas: dict[str, Any]) -> None:
        """Actualiza tarjetas KPI y tablas gemelas con métricas parseadas en Decimal/int."""
        self._metricas_actuales = metricas
        rt = metricas.get("ga4_tiempo_real") or {}
        hist = metricas.get("ga4_historico") or {}
        gsc = metricas.get("gsc_consultas") or {}
        psi = metricas.get("pagespeed") or {}

        self.tarjetas_kpi["tiempo_real"].setText(str(int(rt.get("usuarios_activos", 0))))
        self.tarjetas_kpi["vistas_28d"].setText(str(int(hist.get("total_vistas", 0))))
        self.tarjetas_kpi["clics"].setText(str(int(gsc.get("clics_totales", 0))))
        self.tarjetas_kpi["impresiones"].setText(str(int(gsc.get("impresiones_totales", 0))))
        self.tarjetas_kpi["posicion"].setText(str(gsc.get("posicion_media", "0.00")))
        self.tarjetas_kpi["puntaje_seo"].setText(f"{int(psi.get('puntaje_seo', 0))} / 100")

        self.tabla_paginas.setRowCount(0)
        for pag in list(hist.get("paginas") or []):
            f = self.tabla_paginas.rowCount()
            self.tabla_paginas.insertRow(f)
            for col, val in enumerate(
                (str(pag.get("ruta", "")), str(pag.get("titulo", "")), str(pag.get("vistas", 0)), str(pag.get("usuarios", 0)))
            ):
                self.tabla_paginas.setItem(f, col, QTableWidgetItem(val))

        self.tabla_consultas.setRowCount(0)
        for q in list(gsc.get("filas") or []):
            f = self.tabla_consultas.rowCount()
            self.tabla_consultas.insertRow(f)
            for col, val in enumerate(
                (
                    str(q.get("clave", "")),
                    str(q.get("clics", 0)),
                    str(q.get("impresiones", 0)),
                    f"{q.get('ctr_pct', '0.00')} %",
                    str(q.get("posicion", "0.00")),
                )
            ):
                self.tabla_consultas.setItem(f, col, QTableWidgetItem(val))

    def sincronizar_metricas(self) -> None:
        internet_ok, _ = self.evaluar_candados()
        if not internet_ok or self.gestor_ajustes is None:
            return
        cfg = ConfiguracionWebSeo.desde_boveda(self.gestor_ajustes, self.gestor_bd)
        self.btn_sincronizar_seo.setEnabled(False)
        self.lbl_estado_seo.setText("Sincronizando métricas de Google…")
        tarea = TareaConsultaWebSeo(self.servicio_web_seo, cfg)
        self._tarea_sync = tarea
        tarea.senales.finalizado.connect(self._al_terminar_sync)
        QThreadPool.globalInstance().start(tarea)

    def _al_terminar_sync(self, datos: object, error: str) -> None:
        self._tarea_sync = None
        self.evaluar_candados()
        if error:
            self.lbl_estado_seo.setText(error)
            return
        if isinstance(datos, dict):
            self.aplicar_metricas_en_ui(datos)
            self.lbl_estado_seo.setText("Métricas web y SEO actualizadas.")

    def ejecutar_analisis_seo_ia(self) -> None:
        internet_ok, ia_ok = self.evaluar_candados()
        if not internet_ok or not ia_ok or self.gestor_ajustes is None or self.gestor_bd is None:
            return
        cfg_ia = ConfiguracionIA.desde_entorno(self.gestor_ajustes, self.gestor_bd)
        self.btn_ejecutar_analisis_seo.setEnabled(False)
        self.lbl_estado_seo.setText("Generando diagnóstico SEO con IA…")
        tarea = TareaAnalisisSeoIA(self.servicio_web_seo, cfg_ia, self._metricas_actuales)
        self._tarea_ia = tarea
        tarea.senales.finalizado.connect(self._al_terminar_analisis_ia)
        QThreadPool.globalInstance().start(tarea)

    def _al_terminar_analisis_ia(self, texto: object, error: str) -> None:
        self._tarea_ia = None
        self.evaluar_candados()
        if error:
            self.lbl_estado_seo.setText(error)
            return
        self.txt_analisis_seo.setPlainText(str(texto or ""))
        self.lbl_estado_seo.setText("Análisis SEO generado.")

    def construir_documento_informe_seo(self) -> dict[str, Any]:
        rt = self._metricas_actuales.get("ga4_tiempo_real") or {}
        hist = self._metricas_actuales.get("ga4_historico") or {}
        gsc = self._metricas_actuales.get("gsc_consultas") or {}
        psi = self._metricas_actuales.get("pagespeed") or {}
        url_sitio = str(self._metricas_actuales.get("url_sitio") or "Sitio Web")
        return {
            "ambito": self._ambito,
            "tipo": "reporte_financiero",
            "titulo_reporte": f"Informe Web y SEO · {url_sitio}",
            "subtitulo_reporte": f"Generado: {date.today().isoformat()} · Últimos 28 días",
            "numero_correlativo": date.today().isoformat(),
            "fecha_emision": date.today().isoformat(),
            "moneda_codigo": "SEO",
            "plantilla_id": 1,
            "tamano_papel": "CARTA",
            "kpis": [
                {"etiqueta": "Tiempo Real", "valor": str(int(rt.get("usuarios_activos", 0)))},
                {"etiqueta": "Vistas 28d", "valor": str(int(hist.get("total_vistas", 0)))},
                {"etiqueta": "Clics", "valor": str(int(gsc.get("clics_totales", 0)))},
                {"etiqueta": "Impresiones", "valor": str(int(gsc.get("impresiones_totales", 0)))},
                {"etiqueta": "Posición", "valor": str(gsc.get("posicion_media", "0.00"))},
                {"etiqueta": "SEO Técnico", "valor": f"{int(psi.get('puntaje_seo', 0))}/100"},
            ],
            "secciones_tablas": [
                {
                    "titulo": "Páginas / Posts Más Leídos",
                    "columnas": ["Ruta", "Título", "Vistas", "Usuarios"],
                    "filas": [
                        [str(p.get("ruta", "")), str(p.get("titulo", "")), str(p.get("vistas", 0)), str(p.get("usuarios", 0))]
                        for p in list(hist.get("paginas") or [])[:15]
                    ] or [["—", "Sin datos sincronizados", "0", "0"]],
                },
                {
                    "titulo": "Consultas SEO (Search Console)",
                    "columnas": ["Consulta", "Clics", "Impresiones", "CTR", "Posición"],
                    "filas": [
                        [str(q.get("clave", "")), str(q.get("clics", 0)), str(q.get("impresiones", 0)), f"{q.get('ctr_pct', '0.00')}%", str(q.get("posicion", "0.00"))]
                        for q in list(gsc.get("filas") or [])[:15]
                    ] or [["—", "0", "0", "0%", "0"]],
                },
            ],
            "notas_pie": self.txt_analisis_seo.toPlainText().strip()[:800],
        }

    def _perfil_y_acento(self) -> tuple[dict[str, str], str]:
        perfil = (
            self.gestor_ajustes.obtener_datos_perfil(self._ambito)
            if self.gestor_ajustes is not None
            else {}
        )
        acento = self.gestor_temas.paleta_activa().acento if self.gestor_temas is not None else "#0F4C81"
        return perfil, acento

    def _exportar_pdf_seo(self) -> None:
        ruta, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar informe Web y SEO PDF",
            "informe_web_seo.pdf",
            "PDF (*.pdf)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not ruta:
            return
        perfil, acento = self._perfil_y_acento()
        destino, _ = self.renderizador.exportar_documento_pdf(
            Path(ruta),
            self.construir_documento_informe_seo(),
            perfil_emisor=perfil,
            acento_tema=acento,
        )
        QMessageBox.information(self, "FDC-SKEMA", f"Informe SEO exportado en {destino}.")

    def _vista_previa_seo(self) -> None:
        perfil, acento = self._perfil_y_acento()
        mostrar_vista_previa_impresion(
            self,
            self.renderizador,
            self.construir_documento_informe_seo(),
            perfil_emisor=perfil,
            acento_tema=acento,
        )

    def _imprimir_seo(self) -> None:
        perfil, acento = self._perfil_y_acento()
        imprimir_documento_directo(
            self,
            self.renderizador,
            self.construir_documento_informe_seo(),
            perfil_emisor=perfil,
            acento_tema=acento,
        )


__all__ = ["VistaSitioWebSeo"]
