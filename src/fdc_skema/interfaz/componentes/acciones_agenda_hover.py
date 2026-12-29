"""Componentes reutilizables de acciones rápidas al pasar el cursor y posposición."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QDateEdit,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.temas import GestorTemas, pintar_fondo_ventana


def _validar_hora_opcional(texto: str) -> str:
    limpio = texto.strip()
    if not limpio:
        return ""
    partes = limpio.split(":")
    if len(partes) != 2 or not (partes[0].isdigit() and partes[1].isdigit()):
        raise ValueError("Usa formato HH:MM (ej. 09:30) o deja vacío.")
    hh, mm = int(partes[0]), int(partes[1])
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError("La hora debe estar entre 00:00 y 23:59.")
    return f"{hh:02d}:{mm:02d}"


class BarraAccionesHoverAgenda(QWidget):
    """Franja compacta de acciones rápidas visible al colocar el cursor sobre un elemento."""

    completar_solicitado = Signal()
    posponer_solicitado = Signal()
    eliminar_solicitado = Signal()

    def __init__(
        self,
        completado: bool = False,
        texto_completar: str = "✓ Listo",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("barraAccionesHoverAgenda")
        self._completado = bool(completado)

        diseno = QHBoxLayout(self)
        diseno.setContentsMargins(0, 2, 0, 0)
        diseno.setSpacing(3)

        self.boton_completar = QPushButton("↺ Reabrir" if self._completado else texto_completar)
        self.boton_completar.setObjectName("botonHoverCompletar")
        self.boton_completar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_completar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.boton_completar.setToolTip(
            "Reabrir como pendiente" if self._completado else "Marcar como completado"
        )

        self.boton_posponer = QPushButton("↷ Posponer")
        self.boton_posponer.setObjectName("botonHoverPosponer")
        self.boton_posponer.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_posponer.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.boton_posponer.setToolTip("Posponer y reasignar fecha u hora")

        self.boton_eliminar = QPushButton("✕")
        self.boton_eliminar.setObjectName("botonHoverEliminar")
        self.boton_eliminar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_eliminar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.boton_eliminar.setToolTip("Eliminar de la agenda")

        self.boton_completar.clicked.connect(lambda _ok=False: self.completar_solicitado.emit())
        self.boton_posponer.clicked.connect(lambda _ok=False: self.posponer_solicitado.emit())
        self.boton_eliminar.clicked.connect(lambda _ok=False: self.eliminar_solicitado.emit())

        diseno.addWidget(self.boton_completar)
        diseno.addWidget(self.boton_posponer)
        diseno.addWidget(self.boton_eliminar)
        diseno.addStretch(1)
        self.setVisible(False)


class DialogoPosponerActividad(QDialog):
    """Diálogo compacto para posponer o reasignar fecha y hora de cualquier actividad."""

    def __init__(
        self,
        titulo_actividad: str,
        fecha_actual: date | str,
        hora_inicio: str = "",
        hora_fin: str = "",
        permite_hora: bool = True,
        gestor_temas: GestorTemas | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._permite_hora = bool(permite_hora)
        self._gestor_temas = gestor_temas
        self._hora_inicio_final = (hora_inicio or "").strip()
        self._hora_fin_final = (hora_fin or "").strip()

        self.setObjectName("dialogoPosponerActividad")
        self.setWindowTitle("Posponer / reasignar actividad")
        self.setMinimumWidth(340)
        if self._gestor_temas is not None:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        fecha_obj = (
            fecha_actual
            if isinstance(fecha_actual, date)
            else date.fromisoformat(str(fecha_actual).strip()[:10])
        )

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(14, 14, 14, 14)
        raiz.setSpacing(8)

        etiqueta_titulo = QLabel(titulo_actividad)
        etiqueta_titulo.setWordWrap(True)
        etiqueta_titulo.setStyleSheet("font-weight: 600; font-size: 13px;")
        raiz.addWidget(etiqueta_titulo)

        etiqueta_atajos = QLabel("Atajos rápidos:")
        etiqueta_atajos.setStyleSheet("font-size: 11px;")
        raiz.addWidget(etiqueta_atajos)

        fila_atajos = QHBoxLayout()
        fila_atajos.setSpacing(5)
        self.boton_mas_hora = QPushButton("+1 hora")
        self.boton_manana = QPushButton("Mañana")
        self.boton_tres_dias = QPushButton("+3 días")
        self.boton_semana = QPushButton("Próx. semana")
        for btn in (
            self.boton_mas_hora,
            self.boton_manana,
            self.boton_tres_dias,
            self.boton_semana,
        ):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_mas_hora.setVisible(self._permite_hora)
        self.boton_mas_hora.clicked.connect(self.aplicar_mas_una_hora)
        self.boton_manana.clicked.connect(lambda: self.aplicar_atajo_dias(1))
        self.boton_tres_dias.clicked.connect(lambda: self.aplicar_atajo_dias(3))
        self.boton_semana.clicked.connect(lambda: self.aplicar_atajo_dias(7))
        fila_atajos.addWidget(self.boton_mas_hora)
        fila_atajos.addWidget(self.boton_manana)
        fila_atajos.addWidget(self.boton_tres_dias)
        fila_atajos.addWidget(self.boton_semana)
        raiz.addLayout(fila_atajos)

        fila_fecha = QHBoxLayout()
        fila_fecha.addWidget(QLabel("Nueva fecha:"))
        self.selector_fecha = QDateEdit()
        self.selector_fecha.setCalendarPopup(True)
        self.selector_fecha.setDisplayFormat("dd/MM/yyyy")
        self.selector_fecha.setDate(QDate(fecha_obj.year, fecha_obj.month, fecha_obj.day))
        fila_fecha.addWidget(self.selector_fecha, 1)
        raiz.addLayout(fila_fecha)

        self.ed_hora_inicio = QLineEdit(self._hora_inicio_final)
        self.ed_hora_inicio.setPlaceholderText("HH:MM")
        self.ed_hora_fin = QLineEdit(self._hora_fin_final)
        self.ed_hora_fin.setPlaceholderText("HH:MM")
        self.boton_todo_dia = QPushButton("Sin hora")
        self.boton_todo_dia.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_todo_dia.clicked.connect(self._limpiar_horas)

        if self._permite_hora:
            fila_horas = QHBoxLayout()
            fila_horas.addWidget(QLabel("Hora:"))
            fila_horas.addWidget(self.ed_hora_inicio, 1)
            fila_horas.addWidget(QLabel("–"))
            fila_horas.addWidget(self.ed_hora_fin, 1)
            fila_horas.addWidget(self.boton_todo_dia)
            raiz.addLayout(fila_horas)

        self.etiqueta_error = QLabel("")
        self.etiqueta_error.setWordWrap(True)
        self.etiqueta_error.setStyleSheet("color: #F87171; font-size: 11px;")
        self.etiqueta_error.setVisible(False)
        raiz.addWidget(self.etiqueta_error)

        fila_botones = QHBoxLayout()
        fila_botones.addStretch(1)
        self.boton_cancelar = QPushButton("Cancelar")
        self.boton_cancelar.clicked.connect(self.reject)
        self.boton_guardar = QPushButton("Reasignar")
        self.boton_guardar.setDefault(True)
        self.boton_guardar.clicked.connect(self._confirmar)
        fila_botones.addWidget(self.boton_cancelar)
        fila_botones.addWidget(self.boton_guardar)
        raiz.addLayout(fila_botones)

    def paintEvent(self, evento) -> None:  # noqa: N802
        if self._gestor_temas is None:
            super().paintEvent(evento)
            return
        pintar_fondo_ventana(
            self,
            self._gestor_temas.paleta_activa(),
            self._gestor_temas.usa_transparencia(),
            self._gestor_temas.opacidad_ventana(),
        )

    def _fecha_seleccionada_py(self) -> date:
        f = self.selector_fecha.date()
        return date(f.year(), f.month(), f.day())

    def _establecer_fecha_py(self, fecha_obj: date) -> None:
        self.selector_fecha.setDate(QDate(fecha_obj.year, fecha_obj.month, fecha_obj.day))

    def _limpiar_horas(self) -> None:
        self.ed_hora_inicio.clear()
        self.ed_hora_fin.clear()

    def aplicar_atajo_dias(self, dias: int) -> None:
        base = max(date.today(), self._fecha_seleccionada_py()) if dias == 1 else self._fecha_seleccionada_py()
        destino = (date.today() + timedelta(days=1)) if dias == 1 else (base + timedelta(days=dias))
        self._establecer_fecha_py(destino)
        self.etiqueta_error.setVisible(False)

    def aplicar_mas_una_hora(self) -> None:
        if not self._permite_hora:
            return
        fecha_base = self._fecha_seleccionada_py()
        hora_ini_txt = self.ed_hora_inicio.text().strip()
        hora_fin_txt = self.ed_hora_fin.text().strip()
        try:
            ini_val = _validar_hora_opcional(hora_ini_txt)
            fin_val = _validar_hora_opcional(hora_fin_txt)
        except ValueError:
            ini_val = ""
            fin_val = ""

        if ini_val:
            hh, mm = int(ini_val[:2]), int(ini_val[3:5])
            instante_ini = datetime(fecha_base.year, fecha_base.month, fecha_base.day, hh, mm)
            nuevo_ini = instante_ini + timedelta(hours=1)
        else:
            ahora = datetime.now(timezone.utc).astimezone().replace(minute=0, second=0, microsecond=0)
            nuevo_ini = ahora + timedelta(hours=1)
            nuevo_ini = nuevo_ini.replace(
                year=fecha_base.year,
                month=fecha_base.month,
                day=fecha_base.day,
            )

        self._establecer_fecha_py(nuevo_ini.date())
        self.ed_hora_inicio.setText(nuevo_ini.strftime("%H:%M"))
        if fin_val:
            hf, mf = int(fin_val[:2]), int(fin_val[3:5])
            instante_fin = datetime(fecha_base.year, fecha_base.month, fecha_base.day, hf, mf)
            nuevo_fin = instante_fin + timedelta(hours=1)
            self.ed_hora_fin.setText(nuevo_fin.strftime("%H:%M"))
        self.etiqueta_error.setVisible(False)

    def _confirmar(self) -> None:
        if self._permite_hora:
            try:
                self._hora_inicio_final = _validar_hora_opcional(self.ed_hora_inicio.text())
                self._hora_fin_final = _validar_hora_opcional(self.ed_hora_fin.text())
            except ValueError as err:
                self.etiqueta_error.setText(str(err))
                self.etiqueta_error.setVisible(True)
                return
        else:
            self._hora_inicio_final = ""
            self._hora_fin_final = ""
        self.etiqueta_error.setVisible(False)
        self.accept()

    def resultado_reasignacion(self) -> tuple[str, str, str]:
        return (
            self._fecha_seleccionada_py().isoformat(),
            self._hora_inicio_final,
            self._hora_fin_final,
        )


__all__ = ["BarraAccionesHoverAgenda", "DialogoPosponerActividad"]
