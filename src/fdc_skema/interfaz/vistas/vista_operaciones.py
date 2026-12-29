"""Directorio de contactos y catálogo dual de inventario con valoración y margen."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fdc_skema.interfaz.componentes.campo_monto import CampoMontoContable
from fdc_skema.interfaz.vistas._ayudantes import (
    ETIQUETAS_CLASE_INVENTARIO,
    ETIQUETAS_TIPO_CONTACTO,
    OPCIONES_CLASE_INVENTARIO,
    OPCIONES_TIPO_CONTACTO,
    crear_divisor_vista,
    crear_tabla_sola_seleccion,
    formatear_dinero,
    formatear_dinero_mapa,
    obtener_decimales_monto_ui,
)
from fdc_skema.nucleo.base_datos import convertir_a_decimal, formatear_monto_contable


class VistaOperaciones(QWidget):
    """Gestión de clientes/proveedores y catálogo dual de productos y materiales."""

    cambio_registrado = Signal()

    def __init__(self, servicio_finanzas, gestor_ajustes=None) -> None:
        super().__init__()
        self.servicio_finanzas = servicio_finanzas
        self.gestor_ajustes = gestor_ajustes
        self._ambito: str | None = None
        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(10, 10, 10, 10)
        self.pestanas = QTabWidget()
        diseno.addWidget(self.pestanas)
        self.pestanas.addTab(self._construir_panel_contactos(), "Contactos")
        self.pestanas.addTab(self._construir_panel_inventario(), "Inventario")

    # ------------------------------------------------------------------
    # Contactos
    # ------------------------------------------------------------------
    def _construir_panel_contactos(self) -> QWidget:
        divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "operaciones_divisor_contactos",
            [240, 320],
        )
        superior = QWidget()
        lay_sup = QVBoxLayout(superior)
        formulario = QFormLayout()
        self.contacto_nombre = QLineEdit()
        self.contacto_tipo = QComboBox()
        for valor, texto in OPCIONES_TIPO_CONTACTO:
            self.contacto_tipo.addItem(texto, valor)
        self.contacto_identificacion = QLineEdit()
        self.contacto_telefono = QLineEdit()
        self.contacto_correo = QLineEdit()
        self.contacto_telegram = QLineEdit()
        self.contacto_telegram.setPlaceholderText("@usuario o t.me/usuario")
        self.contacto_direccion = QLineEdit()
        self.contacto_notas = QLineEdit()
        formulario.addRow("Nombre", self.contacto_nombre)
        formulario.addRow("Tipo de relación", self.contacto_tipo)
        formulario.addRow("Identificación", self.contacto_identificacion)
        formulario.addRow("Teléfono", self.contacto_telefono)
        formulario.addRow("Correo", self.contacto_correo)
        formulario.addRow("Telegram", self.contacto_telegram)
        formulario.addRow("Dirección", self.contacto_direccion)
        formulario.addRow("Notas", self.contacto_notas)
        lay_sup.addLayout(formulario)

        fila = QHBoxLayout()
        self.filtro_tipo_contacto = QComboBox()
        self.filtro_tipo_contacto.addItem("Todos", "")
        for valor, texto in OPCIONES_TIPO_CONTACTO:
            self.filtro_tipo_contacto.addItem(texto, valor)
        self.filtro_tipo_contacto.currentIndexChanged.connect(
            lambda _i: self.refrescar_datos(self._ambito)
        )
        self.boton_contacto_agregar = QPushButton("Crear contacto")
        self.boton_contacto_guardar = QPushButton("Guardar cambios")
        self.boton_contacto_eliminar = QPushButton("Eliminar contacto")
        self.boton_contacto_agregar.clicked.connect(self._crear_contacto)
        self.boton_contacto_guardar.clicked.connect(self._guardar_contacto)
        self.boton_contacto_eliminar.clicked.connect(self._eliminar_contacto)
        fila.addWidget(self.filtro_tipo_contacto)
        fila.addStretch(1)
        for boton in (
            self.boton_contacto_eliminar,
            self.boton_contacto_guardar,
            self.boton_contacto_agregar,
        ):
            fila.addWidget(boton)
        lay_sup.addLayout(fila)

        self.tabla_contactos = crear_tabla_sola_seleccion(
            ["ID", "Nombre", "Relación", "Identificación", "Teléfono", "Correo", "Telegram", "Dirección"]
        )
        self.tabla_contactos.setColumnHidden(0, True)
        self.tabla_contactos.itemSelectionChanged.connect(self._cargar_contacto_seleccionado)
        divisor.addWidget(superior)
        divisor.addWidget(self.tabla_contactos)
        return divisor

    def _datos_contacto(self) -> dict[str, str]:
        return {
            "nombre": self.contacto_nombre.text().strip(),
            "tipo_relacion": str(self.contacto_tipo.currentData()),
            "identificacion": self.contacto_identificacion.text().strip(),
            "telefono": self.contacto_telefono.text().strip(),
            "correo": self.contacto_correo.text().strip(),
            "telegram": self.contacto_telegram.text().strip(),
            "direccion": self.contacto_direccion.text().strip(),
            "notas": self.contacto_notas.text().strip(),
            "ambito": self._ambito or "negocio",
        }

    def _crear_contacto(self) -> None:
        try:
            self.servicio_finanzas.agregar_contacto(**self._datos_contacto())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.contacto_nombre.clear()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _id_contacto_seleccionado(self) -> int | None:
        fila = self.tabla_contactos.currentRow()
        if fila < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona un contacto de la tabla.")
            return None
        return int(self.tabla_contactos.item(fila, 0).text())

    def _guardar_contacto(self) -> None:
        id_contacto = self._id_contacto_seleccionado()
        if id_contacto is None:
            return
        try:
            self.servicio_finanzas.editar_contacto(id_contacto, **self._datos_contacto())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _eliminar_contacto(self) -> None:
        id_contacto = self._id_contacto_seleccionado()
        if id_contacto is None:
            return
        try:
            self.servicio_finanzas.eliminar_contacto(id_contacto)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _cargar_contacto_seleccionado(self) -> None:
        fila = self.tabla_contactos.currentRow()
        if fila < 0:
            return
        self.contacto_nombre.setText(self.tabla_contactos.item(fila, 1).text())
        texto_relacion = self.tabla_contactos.item(fila, 2).text()
        for indice in range(self.contacto_tipo.count()):
            if self.contacto_tipo.itemText(indice) == texto_relacion:
                self.contacto_tipo.setCurrentIndex(indice)
                break
        self.contacto_identificacion.setText(self.tabla_contactos.item(fila, 3).text())
        self.contacto_telefono.setText(self.tabla_contactos.item(fila, 4).text())
        self.contacto_correo.setText(self.tabla_contactos.item(fila, 5).text())
        self.contacto_telegram.setText(self.tabla_contactos.item(fila, 6).text())
        self.contacto_direccion.setText(self.tabla_contactos.item(fila, 7).text())
        registros = self.servicio_finanzas.listar_contactos()
        registro = next(
            (c for c in registros if int(c["id"]) == int(self.tabla_contactos.item(fila, 0).text())),
            None,
        )
        self.contacto_notas.setText(str(registro["notas"] or "") if registro else "")

    # ------------------------------------------------------------------
    # Inventario dual
    # ------------------------------------------------------------------
    def _construir_panel_inventario(self) -> QWidget:
        divisor = crear_divisor_vista(
            Qt.Orientation.Vertical,
            self.gestor_ajustes,
            "operaciones_divisor_inventario",
            [270, 320],
        )
        superior = QWidget()
        lay_sup = QVBoxLayout(superior)
        self.etiqueta_resumen_inv = QLabel("")
        self.etiqueta_resumen_inv.setStyleSheet("font-weight: 600;")
        lay_sup.addWidget(self.etiqueta_resumen_inv)

        formulario = QFormLayout()
        self.articulo_codigo = QLineEdit()
        self.articulo_nombre = QLineEdit()
        self.articulo_clase = QComboBox()
        for valor, texto in OPCIONES_CLASE_INVENTARIO:
            self.articulo_clase.addItem(texto, valor)
        self.articulo_unidad = QLineEdit("unidad")
        dec = obtener_decimales_monto_ui()
        self.articulo_existencia = CampoMontoContable(decimales=dec)
        self.articulo_minima = CampoMontoContable(decimales=dec)
        self.articulo_costo = CampoMontoContable(decimales=dec)
        self.articulo_precio = CampoMontoContable(decimales=dec)
        self.articulo_proveedor = QComboBox()
        self.articulo_moneda = QComboBox()
        formulario.addRow("Código", self.articulo_codigo)
        formulario.addRow("Nombre", self.articulo_nombre)
        formulario.addRow("Clase / Unidad", self._par_widgets(self.articulo_clase, self.articulo_unidad))
        formulario.addRow("Existencia actual / mínima", self._par_widgets(self.articulo_existencia, self.articulo_minima))
        formulario.addRow("Costo unitario / precio venta", self._par_widgets(self.articulo_costo, self.articulo_precio))
        formulario.addRow("Proveedor / Divisa", self._par_widgets(self.articulo_proveedor, self.articulo_moneda))
        lay_sup.addLayout(formulario)

        fila = QHBoxLayout()
        self.filtro_clase = QComboBox()
        self.filtro_clase.addItem("Todas las clases", "")
        for valor, texto in OPCIONES_CLASE_INVENTARIO:
            self.filtro_clase.addItem(texto, valor)
        self.filtro_clase.currentIndexChanged.connect(lambda _i: self.refrescar_datos(self._ambito))
        self.boton_articulo_agregar = QPushButton("Crear artículo")
        self.boton_articulo_guardar = QPushButton("Guardar cambios")
        self.boton_articulo_eliminar = QPushButton("Eliminar artículo")
        self.boton_articulo_agregar.clicked.connect(self._crear_articulo)
        self.boton_articulo_guardar.clicked.connect(self._guardar_articulo)
        self.boton_articulo_eliminar.clicked.connect(self._eliminar_articulo)
        fila.addWidget(self.filtro_clase)
        fila.addStretch(1)
        for boton in (
            self.boton_articulo_eliminar,
            self.boton_articulo_guardar,
            self.boton_articulo_agregar,
        ):
            fila.addWidget(boton)
        lay_sup.addLayout(fila)

        self.tabla_inventario = crear_tabla_sola_seleccion(
            [
                "ID",
                "Código",
                "Nombre",
                "Clase",
                "Unidad",
                "Existencia",
                "Mínima",
                "Costo",
                "Precio",
                "Margen",
                "Divisa",
                "Estado",
            ]
        )
        self.tabla_inventario.setColumnHidden(0, True)
        self.tabla_inventario.itemSelectionChanged.connect(self._cargar_articulo_seleccionado)
        divisor.addWidget(superior)
        divisor.addWidget(self.tabla_inventario)
        return divisor

    @staticmethod
    def _par_widgets(izquierdo: QWidget, derecho: QWidget) -> QWidget:
        contenedor = QWidget()
        fila = QHBoxLayout(contenedor)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.addWidget(izquierdo, 1)
        fila.addWidget(derecho, 1)
        return contenedor

    def _datos_articulo(self) -> dict[str, object]:
        codigo_moneda = str(self.articulo_moneda.currentData() or self.articulo_moneda.currentText()).strip().upper() or None
        return {
            "nombre": self.articulo_nombre.text().strip(),
            "clase": str(self.articulo_clase.currentData()),
            "codigo": self.articulo_codigo.text().strip(),
            "unidad": self.articulo_unidad.text().strip() or "unidad",
            "existencia_actual": self.articulo_existencia.texto_canonico(),
            "existencia_minima": self.articulo_minima.texto_canonico(),
            "costo_unitario": self.articulo_costo.texto_canonico(),
            "precio_venta": self.articulo_precio.texto_canonico(),
            "id_proveedor": self.articulo_proveedor.currentData(),
            "codigo_moneda": codigo_moneda,
            "ambito": self._ambito or "negocio",
        }

    def _crear_articulo(self) -> None:
        try:
            self.servicio_finanzas.agregar_articulo(**self._datos_articulo())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.articulo_nombre.clear()
        self.articulo_codigo.clear()
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _id_articulo_seleccionado(self) -> int | None:
        fila = self.tabla_inventario.currentRow()
        if fila < 0:
            QMessageBox.information(self, "FDC-SKEMA", "Selecciona un artículo de la tabla.")
            return None
        return int(self.tabla_inventario.item(fila, 0).text())

    def _guardar_articulo(self) -> None:
        id_articulo = self._id_articulo_seleccionado()
        if id_articulo is None:
            return
        try:
            self.servicio_finanzas.editar_articulo(id_articulo, **self._datos_articulo())
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _eliminar_articulo(self) -> None:
        id_articulo = self._id_articulo_seleccionado()
        if id_articulo is None:
            return
        try:
            self.servicio_finanzas.eliminar_articulo(id_articulo)
        except ValueError as error:
            QMessageBox.warning(self, "FDC-SKEMA", str(error))
            return
        self.refrescar_datos(self._ambito)
        self.cambio_registrado.emit()

    def _cargar_articulo_seleccionado(self) -> None:
        fila = self.tabla_inventario.currentRow()
        if fila < 0:
            return
        id_art = int(self.tabla_inventario.item(fila, 0).text())
        self.articulo_codigo.setText(self.tabla_inventario.item(fila, 1).text())
        self.articulo_nombre.setText(self.tabla_inventario.item(fila, 2).text())
        texto_clase = self.tabla_inventario.item(fila, 3).text()
        for indice in range(self.articulo_clase.count()):
            if self.articulo_clase.itemText(indice) == texto_clase:
                self.articulo_clase.setCurrentIndex(indice)
                break
        self.articulo_unidad.setText(self.tabla_inventario.item(fila, 4).text())
        self.articulo_existencia.establecer_valor(self.tabla_inventario.item(fila, 5).text())
        self.articulo_minima.establecer_valor(self.tabla_inventario.item(fila, 6).text())
        self.articulo_costo.establecer_valor(self.tabla_inventario.item(fila, 7).text())
        self.articulo_precio.establecer_valor(self.tabla_inventario.item(fila, 8).text())
        indice_moneda = self.articulo_moneda.findData(self.tabla_inventario.item(fila, 10).text())
        if indice_moneda >= 0:
            self.articulo_moneda.setCurrentIndex(indice_moneda)
        art = next(
            (a for a in self.servicio_finanzas.listar_inventario() if int(a["id"]) == id_art),
            None,
        )
        if art is not None:
            idx_prov = self.articulo_proveedor.findData(art["id_proveedor"])
            self.articulo_proveedor.setCurrentIndex(idx_prov if idx_prov >= 0 else 0)

    def refrescar_datos(self, ambito: str | None) -> None:
        self._ambito = ambito
        dec = obtener_decimales_monto_ui()
        self.articulo_existencia.actualizar_decimales(dec)
        self.articulo_minima.actualizar_decimales(dec)
        self.articulo_costo.actualizar_decimales(dec)
        self.articulo_precio.actualizar_decimales(dec)

        self.tabla_contactos.setRowCount(0)
        filtro_relacion = self.filtro_tipo_contacto.currentData() or None
        contactos = self.servicio_finanzas.listar_contactos(
            tipo_relacion=filtro_relacion, ambito=ambito
        )
        for contacto in contactos:
            indice = self.tabla_contactos.rowCount()
            self.tabla_contactos.insertRow(indice)
            valores = (
                str(contacto["id"]),
                str(contacto["nombre"]),
                ETIQUETAS_TIPO_CONTACTO.get(str(contacto["tipo_relacion"]), str(contacto["tipo_relacion"])),
                str(contacto["identificacion"] or ""),
                str(contacto["telefono"] or ""),
                str(contacto["correo"] or ""),
                str(contacto["telegram"] or ""),
                str(contacto["direccion"] or ""),
            )
            for columna, texto in enumerate(valores):
                self.tabla_contactos.setItem(indice, columna, QTableWidgetItem(texto))

        prov_prev = self.articulo_proveedor.currentData()
        self.articulo_proveedor.clear()
        self.articulo_proveedor.addItem("Sin proveedor", None)
        for contacto in self.servicio_finanzas.listar_contactos():
            if str(contacto["tipo_relacion"]) in ("proveedor", "ambos"):
                self.articulo_proveedor.addItem(str(contacto["nombre"]), int(contacto["id"]))
        if prov_prev is not None:
            idx = self.articulo_proveedor.findData(prov_prev)
            if idx >= 0:
                self.articulo_proveedor.setCurrentIndex(idx)

        mapa_monedas = self.servicio_finanzas.obtener_mapa_monedas()
        moneda_prev = self.articulo_moneda.currentData()
        self.articulo_moneda.clear()
        for moneda in self.servicio_finanzas.listar_monedas():
            codigo = str(moneda["codigo"])
            self.articulo_moneda.addItem(f"{codigo} ({moneda['simbolo']})", codigo)
        if moneda_prev is not None:
            indice_moneda = self.articulo_moneda.findData(moneda_prev)
            if indice_moneda >= 0:
                self.articulo_moneda.setCurrentIndex(indice_moneda)

        resumen_inv = self.servicio_finanzas.resumen_inventario(ambito=ambito)
        simbolo_princ = str(self.servicio_finanzas.obtener_moneda_principal()["simbolo"])
        self.etiqueta_resumen_inv.setText(
            f"Artículos: {resumen_inv['total_articulos']} · "
            f"Costo: {formatear_dinero(resumen_inv['valor_costo'], simbolo_princ)} · "
            f"Venta: {formatear_dinero(resumen_inv['valor_venta'], simbolo_princ)} · "
            f"Margen esperado: {formatear_dinero(resumen_inv['margen_esperado'], simbolo_princ)} · "
            f"Bajo mínimo: {len(resumen_inv['bajo_minimo'])}"
        )

        self.tabla_inventario.setRowCount(0)
        filtro_clase = self.filtro_clase.currentData() or None
        for articulo in self.servicio_finanzas.listar_inventario(
            clase=filtro_clase, ambito=ambito
        ):
            indice = self.tabla_inventario.rowCount()
            self.tabla_inventario.insertRow(indice)
            costo = convertir_a_decimal(articulo["costo_unitario"])
            precio = convertir_a_decimal(articulo["precio_venta"])
            margen = precio - costo
            codigo_m = str(articulo["codigo_moneda"])
            bajo_minimo = convertir_a_decimal(articulo["existencia_actual"]) <= convertir_a_decimal(
                articulo["existencia_minima"]
            )
            valores = (
                str(articulo["id"]),
                str(articulo["codigo"] or ""),
                str(articulo["nombre"]),
                ETIQUETAS_CLASE_INVENTARIO.get(str(articulo["clase"]), str(articulo["clase"])),
                str(articulo["unidad"] or "unidad"),
                formatear_monto_contable(articulo["existencia_actual"], dec),
                formatear_monto_contable(articulo["existencia_minima"], dec),
                formatear_monto_contable(articulo["costo_unitario"], dec),
                formatear_monto_contable(articulo["precio_venta"], dec),
                formatear_dinero_mapa(margen, codigo_m, mapa_monedas),
                codigo_m,
                "Bajo mínimo" if bajo_minimo else "Disponible",
            )
            for columna, texto in enumerate(valores):
                casilla = QTableWidgetItem(texto)
                if bajo_minimo:
                    casilla.setBackground(QColor("#F59E0B"))
                    casilla.setForeground(QColor("#1A1206"))
                self.tabla_inventario.setItem(indice, columna, casilla)


__all__ = ["VistaOperaciones"]
