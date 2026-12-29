"""Orquestador residente del ciclo de vida de ventanas, bandeja, atajos y temporizadores."""

from __future__ import annotations

import time
from collections.abc import Callable
from decimal import Decimal

from PySide6.QtCore import QThreadPool, QTimer
from PySide6.QtGui import QAction, QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from fdc_skema.interfaz.dialogo_configuracion import DialogoConfiguracion
from fdc_skema.interfaz.dialogo_desbloqueo import DialogoDesbloqueo
from fdc_skema.interfaz.temas import GestorTemas
from fdc_skema.interfaz.traductor_ui import GestorIdioma
from fdc_skema.interfaz.ventana_espacio_trabajo import VentanaEspacioTrabajo
from fdc_skema.interfaz.vistas._ayudantes import establecer_decimales_monto_ui
from fdc_skema.interfaz.widget_calendario import WidgetCalendarioEscritorio
from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import ErrorBovedaBloqueada, GestorBaseDatos
from fdc_skema.nucleo.compuerta_red import CompuertaRed
from fdc_skema.nucleo.gestor_atajos import GestorAtajos
from fdc_skema.nucleo.servicio_agenda import ServicioAgenda


class ControladorAplicacion:
    """Coordina widget flotante, espacio de trabajo, bóveda, atajos globales y tareas periódicas."""

    def __init__(
        self,
        aplicacion: QApplication,
        icono: QIcon,
        gestor_ajustes: GestorAjustes,
        gestor_bd: GestorBaseDatos,
        gestor_temas: GestorTemas,
        gestor_idioma: GestorIdioma,
        compuerta: CompuertaRed,
        filtro_inactividad: object,
        intervalos_tasas_ms: dict[str, int],
        fabrica_tarea_tasas: Callable[..., object],
        aplicar_tasas_fn: Callable[[dict[str, Decimal], GestorAjustes, GestorBaseDatos], int],
        asegurar_desktop_fn: Callable[[str, str, str], object],
        sincronizar_autostart_fn: Callable[[bool], object],
    ) -> None:
        self.aplicacion = aplicacion
        self.gestor_ajustes = gestor_ajustes
        self.gestor_bd = gestor_bd
        self.gestor_temas = gestor_temas
        self.gestor_idioma = gestor_idioma
        self.compuerta = compuerta
        self.filtro_inactividad = filtro_inactividad
        self._intervalos_tasas_ms = intervalos_tasas_ms
        self._fabrica_tarea_tasas = fabrica_tarea_tasas
        self._aplicar_tasas_fn = aplicar_tasas_fn
        self._asegurar_desktop_fn = asegurar_desktop_fn
        self._sincronizar_autostart_fn = sincronizar_autostart_fn

        self.widget = WidgetCalendarioEscritorio(
            gestor_bd, gestor_ajustes, gestor_temas=gestor_temas
        )
        self.ventana = VentanaEspacioTrabajo(
            gestor_bd,
            etiqueta_negocio=gestor_ajustes.etiqueta_ambito_negocio,
            gestor_ajustes=gestor_ajustes,
            gestor_temas=gestor_temas,
        )
        self.dialogo_configuracion = DialogoConfiguracion(
            gestor_ajustes,
            self.widget,
            gestor_bd=gestor_bd,
            gestor_temas=gestor_temas,
        )
        self.bandeja = QSystemTrayIcon(icono, aplicacion)
        self.bandeja.setToolTip("FDC-SKEMA")
        self.menu_bandeja = QMenu()
        self.gestor_atajos = GestorAtajos()

        self.reloj_alertas = QTimer(aplicacion)
        self.reloj_alertas.setInterval(30_000)
        self.reloj_tasas = QTimer(aplicacion)
        self._estado_tasas: dict[str, object] = {"en_curso": False, "tarea_activa": None}

    def iniciar(self) -> int:
        """Registra IPC/atajos, conecta señales, arranca temporizadores y ejecuta el bucle Qt."""
        self.gestor_atajos.iniciar_servidor_ipc()
        self.gestor_atajos.registrar_atajo_global_portal(
            self.gestor_ajustes.atajo_global_agenda,
            self.gestor_ajustes.atajo_traer_frente,
            self.gestor_ajustes.atajo_enviar_fondo,
        )
        self._conectar_senales()
        self.reloj_alertas.start()
        self.programar_temporizador_tasas()
        self.reconstruir_menu_bandeja()
        self.bandeja.setContextMenu(self.menu_bandeja)
        if self.gestor_ajustes.mostrar_bandeja:
            self.bandeja.show()
        if not self.gestor_ajustes.modo_oculto:
            self.widget.mostrar_en_posicion_fija()
        return self.aplicacion.exec()

    def _conectar_senales(self) -> None:
        """Enlaza atajos globales, diálogos, widget flotante, espacio de trabajo y relojes."""
        self.gestor_atajos.agenda_solicitada.connect(self.alternar_agenda)
        self.gestor_atajos.frente_solicitado.connect(self.traer_aplicacion_al_frente)
        self.gestor_atajos.fondo_solicitado.connect(self.enviar_aplicacion_al_fondo)
        self.gestor_atajos.repliegue_solicitado.connect(self.replegar_aplicacion)
        self.gestor_atajos.bloqueo_solicitado.connect(self.bloquear_boveda_activa)
        self.gestor_atajos.ambito_personal_solicitado.connect(lambda: self.abrir_ambito("personal"))
        self.gestor_atajos.ambito_negocio_solicitado.connect(lambda: self.abrir_ambito("negocio"))

        self.dialogo_configuracion.configuracion_aplicada.connect(self.aplicar_configuracion_viva)
        self.dialogo_configuracion.datos_modificados.connect(self._refrescar_ambas_ventanas)
        self.dialogo_configuracion.bloqueo_solicitado.connect(self.bloquear_boveda_activa)

        self.widget.solicitar_configuracion.connect(lambda: self.abrir_configuracion_seccion(""))
        self.widget.solicitar_panel.connect(self.abrir_ambito)
        self.widget.dia_cambiado.connect(self.ventana.seleccionar_fecha_iso)
        self.widget.solicitar_repliegue.connect(self.replegar_aplicacion)
        self.widget.solicitar_frente.connect(self.traer_aplicacion_al_frente)
        self.widget.solicitar_fondo.connect(self.enviar_aplicacion_al_fondo)
        self.widget.agenda_modificada.connect(self.ventana.refrescar_todo)

        self.ventana.plegar_solicitado.connect(self.replegar_aplicacion)
        self.ventana.solicitar_configuracion.connect(lambda: self.abrir_configuracion_seccion(""))
        self.ventana.solicitar_configuracion_seccion.connect(self.abrir_configuracion_seccion)
        self.ventana.frente_solicitado.connect(self.traer_aplicacion_al_frente)
        self.ventana.fondo_solicitado.connect(self.enviar_aplicacion_al_fondo)
        self.ventana.cerrado_por_usuario.connect(self.restaurar_widget_tras_espacio)
        self.ventana.agenda_modificada.connect(self.widget.refrescar)

        self.reloj_alertas.timeout.connect(self.revisar_alertas_e_inactividad)
        self.reloj_tasas.timeout.connect(self.sincronizar_tasas_periodicas)

    def _refrescar_ambas_ventanas(self) -> None:
        self.widget.refrescar()
        self.ventana.refrescar_todo()

    def asegurar_desbloqueo(self) -> bool:
        """Verifica que la bóveda esté desbloqueada o solicita acceso al usuario."""
        if not self.gestor_bd.tiene_boveda or self.gestor_bd.boveda_desbloqueada:
            return True
        dialogo = DialogoDesbloqueo(self.gestor_bd, gestor_temas=self.gestor_temas)
        aceptado = dialogo.exec() == DialogoDesbloqueo.DialogCode.Accepted
        if aceptado:
            self.compuerta.configurar(self.gestor_ajustes.permiso_internet, True)
            self._refrescar_ambas_ventanas()
        return aceptado

    def restaurar_widget_tras_espacio(self) -> None:
        """Devuelve el widget flotante al cerrar u ocultar la ventana de trabajo."""
        if self.ventana.isVisible():
            return
        if self.gestor_ajustes.modo_oculto:
            self.widget.ocultar_conservando_posicion()
            return
        self.widget.refrescar()
        en_frente = self.widget.en_primer_plano
        self.widget.establecer_modo_primer_plano(en_frente)
        self.widget.mostrar_en_posicion_fija()
        if en_frente:
            self.widget.enfocar_navegacion_teclado()

    def traer_aplicacion_al_frente(self) -> None:
        """Coloca el espacio de trabajo o el widget flotante sobre las demás ventanas."""
        if not self.asegurar_desbloqueo():
            return
        if self.ventana.isVisible():
            self.widget.ocultar_conservando_posicion()
            self.ventana.raise_()
            self.ventana.activateWindow()
            if QGuiApplication.platformName() == "wayland":
                QTimer.singleShot(20, self.widget.activar_espacio_en_kwin_wayland)
            return
        self.widget.refrescar()
        self.widget.establecer_modo_primer_plano(True)
        self.widget.mostrar_en_posicion_fija()
        self.widget.enfocar_navegacion_teclado()

    def enviar_aplicacion_al_fondo(self) -> None:
        """Guarda pendientes y devuelve la aplicación a su capa de escritorio."""
        self.ventana.guardar_pendientes()
        if self.ventana.isVisible():
            self.ventana.hide()
        self.widget.establecer_modo_primer_plano(False)
        if self.gestor_ajustes.modo_oculto:
            self.widget.ocultar_conservando_posicion()
            return
        self.widget.mostrar_en_posicion_fija()

    def replegar_aplicacion(self) -> None:
        """Repliega la ventana activa o el itinerario lateral del widget."""
        self.ventana.guardar_pendientes()
        if self.ventana.isVisible():
            self.ventana.hide()
            self.restaurar_widget_tras_espacio()
            return
        self.widget.replegar()

    def alternar_agenda(self) -> None:
        """Alterna la visibilidad de la agenda al recibir el atajo global."""
        if not self.asegurar_desbloqueo():
            return
        if self.ventana.isVisible():
            self.replegar_aplicacion()
            return
        if self.widget.isVisible():
            self.widget.ocultar_conservando_posicion()
            return
        self.widget.refrescar()
        self.widget.establecer_modo_primer_plano(False)
        self.widget.mostrar_en_posicion_fija()

    def abrir_ambito(self, ambito: str) -> None:
        """Abre la ventana de espacio de trabajo en el ámbito Personal o Negocio."""
        destino = "negocio" if ambito == "negocio" else "personal"
        activos = self.gestor_ajustes.ambitos_activos
        if (destino == "personal" and activos == "solo_negocio") or (
            destino == "negocio" and activos == "solo_personal"
        ):
            return
        if not self.asegurar_desbloqueo():
            return
        self.widget.ocultar_conservando_posicion()
        self.ventana.abrir_en_ambito(destino)
        if QGuiApplication.platformName() == "wayland":
            QTimer.singleShot(25, self.widget.activar_espacio_en_kwin_wayland)

    def bloquear_boveda_activa(self) -> None:
        """Guarda cambios, oculta ventanas y limpia la bóveda en RAM."""
        self.ventana.guardar_pendientes()
        self.ventana.hide()
        self.widget.ocultar_conservando_posicion()
        if self.gestor_bd.tiene_boveda and self.gestor_bd.boveda_desbloqueada:
            self.gestor_bd.bloquear_boveda()
            self.compuerta.configurar(self.gestor_ajustes.permiso_internet, False)
            self.bandeja.showMessage(
                "FDC-SKEMA",
                "Bóveda bloqueada y memoria limpia.",
                QSystemTrayIcon.MessageIcon.Information,
                3000,
            )

    def salir_aplicacion(self) -> None:
        """Cierra ordenadamente la aplicación bloqueando la bóveda si está abierta."""
        self.ventana.guardar_pendientes()
        if self.gestor_bd.tiene_boveda and self.gestor_bd.boveda_desbloqueada:
            self.gestor_bd.bloquear_boveda()
        self.aplicacion.quit()

    def _agregar_accion_bandeja(self, texto: str, destino: Callable[[], object]) -> None:
        accion = QAction(texto, self.menu_bandeja)
        accion.triggered.connect(destino)
        self.menu_bandeja.addAction(accion)

    def reconstruir_menu_bandeja(self) -> None:
        """Regenera las acciones contextuales de la bandeja del sistema."""
        self.menu_bandeja.clear()
        self._agregar_accion_bandeja("Mostrar / ocultar agenda", self.alternar_agenda)
        self._agregar_accion_bandeja("Traer widget encima (Ctrl+Alt+S)", self.traer_aplicacion_al_frente)
        self._agregar_accion_bandeja("Enviar al fondo (Ctrl+Alt+F)", self.enviar_aplicacion_al_fondo)

        activos = self.gestor_ajustes.ambitos_activos
        if activos in ("solo_personal", "personal_negocio"):
            self._agregar_accion_bandeja(
                "Abrir Personal (Ctrl+Alt+1)", lambda: self.abrir_ambito("personal")
            )
        if activos in ("solo_negocio", "personal_negocio"):
            self._agregar_accion_bandeja(
                f"Abrir {self.gestor_ajustes.etiqueta_ambito_negocio} (Ctrl+Alt+2)",
                lambda: self.abrir_ambito("negocio"),
            )

        self.menu_bandeja.addSeparator()
        self._agregar_accion_bandeja("Configuración…", lambda: self.abrir_configuracion_seccion(""))
        if self.gestor_bd.tiene_boveda:
            self._agregar_accion_bandeja("Bloquear bóveda", self.bloquear_boveda_activa)
        self.menu_bandeja.addSeparator()
        self._agregar_accion_bandeja("Salir", self.salir_aplicacion)
        self.gestor_idioma.aplicar_a_menu(self.menu_bandeja)

    def aplicar_configuracion_viva(self) -> None:
        """Aplica cambios de configuración en caliente sobre tema, idioma, atajos y bandeja."""
        establecer_decimales_monto_ui(self.gestor_ajustes.decimales_monto)
        self.gestor_idioma.establecer_idioma(self.gestor_ajustes.idioma)
        self.compuerta.configurar(
            self.gestor_ajustes.permiso_internet,
            (not self.gestor_bd.tiene_boveda) or self.gestor_bd.boveda_desbloqueada,
        )
        self.gestor_temas.aplicar()
        self.widget.refrescar()
        self.ventana.actualizar_configuracion()
        if self.ventana.isVisible() or self.gestor_ajustes.modo_oculto:
            self.widget.ocultar_conservando_posicion()
        else:
            self.widget.mostrar_en_posicion_fija()
        self.gestor_atajos.registrar_atajo_global_portal(
            self.gestor_ajustes.atajo_global_agenda,
            self.gestor_ajustes.atajo_traer_frente,
            self.gestor_ajustes.atajo_enviar_fondo,
        )
        self._asegurar_desktop_fn(
            self.gestor_ajustes.atajo_global_agenda,
            self.gestor_ajustes.atajo_traer_frente,
            self.gestor_ajustes.atajo_enviar_fondo,
        )
        self._sincronizar_autostart_fn(self.gestor_ajustes.inicio_automatico)
        self.reconstruir_menu_bandeja()
        self.bandeja.setVisible(self.gestor_ajustes.mostrar_bandeja)
        self.programar_temporizador_tasas()

    def abrir_configuracion_seccion(self, seccion: str = "") -> None:
        """Abre el diálogo de configuración en la sección indicada tras validar acceso."""
        if not self.asegurar_desbloqueo():
            return
        if seccion:
            self.dialogo_configuracion.abrir_en_seccion(seccion)
        self.dialogo_configuracion.exec()

    def _inactividad_superada(self) -> bool:
        minutos_bloq = self.gestor_ajustes.minutos_bloqueo_inactividad
        if minutos_bloq <= 0 or not self.gestor_bd.tiene_boveda or not self.gestor_bd.boveda_desbloqueada:
            return False
        ultima = getattr(self.filtro_inactividad, "ultima_actividad", time.monotonic())
        return (time.monotonic() - ultima) >= (minutos_bloq * 60)

    def revisar_alertas_e_inactividad(self) -> None:
        """Evalúa el bloqueo por inactividad y despacha recordatorios de agenda pendientes."""
        if self._inactividad_superada():
            self.bloquear_boveda_activa()
            return
        if self.gestor_bd.tiene_boveda and not self.gestor_bd.boveda_desbloqueada:
            return
        try:
            servicio_agenda = ServicioAgenda(self.gestor_bd)
            for evento in servicio_agenda.obtener_alertas_pendientes():
                if self.bandeja.isVisible():
                    self.bandeja.showMessage(
                        f"Recordatorio · {evento.titulo}",
                        f"{evento.hora_inicio} — {evento.notas or evento.ambito.capitalize()}",
                        QSystemTrayIcon.MessageIcon.Information,
                        5000,
                    )
                servicio_agenda.marcar_evento_notificado(evento.id)
        except ErrorBovedaBloqueada:
            return

    def _al_terminar_sincronizacion_tasas(self, tasas_usd: object) -> None:
        self._estado_tasas["en_curso"] = False
        self._estado_tasas["tarea_activa"] = None
        if not isinstance(tasas_usd, dict) or not tasas_usd:
            return
        try:
            actualizadas = self._aplicar_tasas_fn(
                tasas_usd, self.gestor_ajustes, self.gestor_bd
            )
            if actualizadas > 0:
                self.ventana.refrescar_todo()
        except (ErrorBovedaBloqueada, ValueError, OSError):
            return

    def sincronizar_tasas_periodicas(self) -> None:
        """Lanza la actualización de tasas en segundo plano mediante QThreadPool."""
        if not self.compuerta.habilitada or self._estado_tasas["en_curso"]:
            return
        if self.gestor_ajustes.portal_tasas == "personalizado" and not self.gestor_ajustes.url_tasas:
            return
        self._estado_tasas["en_curso"] = True
        tarea = self._fabrica_tarea_tasas(
            compuerta=self.compuerta,
            id_portal=self.gestor_ajustes.portal_tasas,
            url_fiat=self.gestor_ajustes.url_tasas,
            id_portal_cripto=self.gestor_ajustes.portal_tasas_cripto,
            url_cripto=self.gestor_ajustes.url_tasas_cripto,
        )
        self._estado_tasas["tarea_activa"] = tarea
        tarea.senales.finalizado.connect(self._al_terminar_sincronizacion_tasas)
        QThreadPool.globalInstance().start(tarea)

    def programar_temporizador_tasas(self) -> None:
        """Configura o detiene el temporizador periódico de tasas según ajustes activos."""
        self.reloj_tasas.stop()
        intervalo = self._intervalos_tasas_ms.get(self.gestor_ajustes.frecuencia_tasas)
        portal_fiat_listo = (
            self.gestor_ajustes.portal_tasas != "personalizado"
            or bool(self.gestor_ajustes.url_tasas)
        )
        portal_cripto_listo = (
            self.gestor_ajustes.portal_tasas_cripto != "personalizado"
            or bool(self.gestor_ajustes.url_tasas_cripto)
        )
        if intervalo and self.gestor_ajustes.permiso_internet and portal_fiat_listo and portal_cripto_listo:
            self.reloj_tasas.setInterval(intervalo)
            self.reloj_tasas.start()


__all__ = ["ControladorAplicacion"]
