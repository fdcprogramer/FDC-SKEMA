"""
Servicio de intercambio de archivos y reportes imprimibles de FDC-SKEMA.

Gestiona importación/exportación CSV con deduplicación SHA-256, calendarios
ICS (RFC 5545), reportes PDF vectoriales/imprimibles mediante QTextDocument y
QPrinter, y respaldos transaccionales compatibles con bóveda cifrada en RAM.
"""

from __future__ import annotations

import csv
import hashlib
import html
import sqlite3
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from PySide6.QtGui import QGuiApplication, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrinter

from fdc_skema.nucleo.base_datos import (
    GestorBaseDatos,
    convertir_a_decimal,
    convertir_tasa_decimal,
    formatear_texto_moneda,
)
from fdc_skema.nucleo.servicio_agenda import ServicioAgenda
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas

IDENTIFICADOR_PRODUCTO_ICS = "-//FDC Electronics Software//FDC-SKEMA//ES"
COLUMNAS_CSV_REQUERIDAS = ("fecha", "tipo", "monto")
COLUMNAS_CSV_SOPORTADAS = (
    "fecha",
    "tipo",
    "monto",
    "codigo_moneda",
    "descripcion",
    "estado_pago",
    "ambito",
    "categoria",
    "cuenta_origen",
    "cuenta_destino",
    "contacto",
    "articulo",
    "cantidad",
    "porcentaje_impuesto",
    "tasa_cambio",
    "etiqueta",
    "fecha_pago",
    "monto_abonado",
    "porcentaje_descuento",
    "medio_pago",
    "referencia",
)

MESES_ES = (
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)


def _asegurar_aplicacion_qt() -> QGuiApplication:
    aplicacion = QGuiApplication.instance()
    if aplicacion is None:
        aplicacion = QGuiApplication([])
    return aplicacion


def _detectar_delimitador_csv(primera_linea: str) -> str:
    punto_y_coma = primera_linea.count(";")
    coma = primera_linea.count(",")
    if punto_y_coma >= coma and punto_y_coma > 0:
        return ";"
    return ","


class ServicioArchivos:
    """Convierte datos de la base de datos a PDF, CSV, ICS y respaldos SQLite."""

    def __init__(
        self,
        gestor_bd: GestorBaseDatos,
        servicio_finanzas: ServicioFinanzas | None = None,
        servicio_agenda: ServicioAgenda | None = None,
    ) -> None:
        self.gestor_bd = gestor_bd
        self.servicio_finanzas = servicio_finanzas or ServicioFinanzas(gestor_bd)
        self.servicio_agenda = servicio_agenda or ServicioAgenda(gestor_bd)

    # ------------------------------------------------------------------
    # Reportes PDF nativos con QTextDocument + QPrinter
    # ------------------------------------------------------------------
    @staticmethod
    def _renderizar_html_a_pdf(contenido_html: str, ruta_destino: Path) -> Path:
        _asegurar_aplicacion_qt()
        ruta = Path(ruta_destino)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        impresora = QPrinter(QPrinter.PrinterMode.HighResolution)
        impresora.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        impresora.setOutputFileName(str(ruta))
        impresora.setPageSize(QPageSize(QPageSize.PageSizeId.A4))

        documento = QTextDocument()
        documento.setHtml(contenido_html)
        documento.print_(impresora)
        return ruta

    @staticmethod
    def _formatear_monto_con_simbolo(
        valor: object,
        codigo_moneda: str,
        mapa_monedas: dict[str, dict[str, object]],
    ) -> str:
        datos = mapa_monedas.get(codigo_moneda.strip().upper(), {})
        simbolo = str(datos.get("simbolo") or codigo_moneda)
        monto = convertir_a_decimal(str(valor))
        return f"{simbolo} {monto}"

    def exportar_movimientos_pdf(
        self,
        ruta_destino: Path,
        ambito: str | None = None,
        filtros: dict[str, object] | None = None,
    ) -> int:
        criterios = dict(filtros or {})
        if ambito and "ambito" not in criterios:
            criterios["ambito"] = ambito
        filas = self.servicio_finanzas.listar_movimientos(criterios or None)
        mapa_monedas = self.servicio_finanzas.obtener_mapa_monedas()
        etiqueta_ambito = html.escape((ambito or "Todos los ámbitos").capitalize())

        filas_html: list[str] = []
        for fila in filas:
            moneda = str(fila["codigo_moneda"])
            monto_txt = self._formatear_monto_con_simbolo(fila["monto"], moneda, mapa_monedas)
            filas_html.append(
                "<tr>"
                f"<td>{html.escape(str(fila['fecha']))}</td>"
                f"<td>{html.escape(str(fila['tipo']).capitalize())}</td>"
                f"<td>{html.escape(str(fila['estado_pago']).capitalize())}</td>"
                f"<td>{html.escape(str(fila['cuenta_origen_nombre'] or '—'))}</td>"
                f"<td>{html.escape(str(fila['categoria_nombre'] or '—'))}</td>"
                f"<td style='text-align:right;'>{html.escape(monto_txt)}</td>"
                f"<td>{html.escape(str(fila['descripcion'] or ''))}</td>"
                "</tr>"
            )

        cuerpo_tabla = (
            "".join(filas_html)
            if filas_html
            else "<tr><td colspan='7' style='text-align:center;'>Sin movimientos registrados.</td></tr>"
        )
        contenido_html = f"""
        <html>
        <head>
        <style>
            body {{ font-family: sans-serif; font-size: 9pt; color: #111827; }}
            h1 {{ font-size: 14pt; margin-bottom: 2px; color: #0f172a; }}
            p.sub {{ font-size: 8.5pt; color: #475569; margin-top: 0; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 10px; }}
            th {{ background-color: #e2e8f0; color: #0f172a; text-align: left; padding: 5px; border: 1px solid #cbd5e1; font-size: 8pt; }}
            td {{ padding: 4px 5px; border: 1px solid #e2e8f0; font-size: 8pt; }}
        </style>
        </head>
        <body>
            <h1>FDC-SKEMA · Reporte de Movimientos</h1>
            <p class="sub">Ámbito: {etiqueta_ambito} &nbsp;|&nbsp; Generado: {date.today().isoformat()} &nbsp;|&nbsp; Total registros: {len(filas)}</p>
            <table>
                <thead>
                    <tr>
                        <th>Fecha</th>
                        <th>Tipo</th>
                        <th>Estado</th>
                        <th>Cuenta origen</th>
                        <th>Categoría</th>
                        <th style='text-align:right;'>Monto</th>
                        <th>Descripción</th>
                    </tr>
                </thead>
                <tbody>{cuerpo_tabla}</tbody>
            </table>
        </body>
        </html>
        """
        self._renderizar_html_a_pdf(contenido_html, Path(ruta_destino))
        return len(filas)

    def exportar_reporte_financiero_pdf(
        self,
        ruta_destino: Path,
        anio: int,
        mes: int,
        ambito: str | None = None,
    ) -> Path:
        tablero = self.servicio_finanzas.obtener_resumen_tablero(anio, mes, ambito)
        saldos = self.servicio_finanzas.obtener_saldos_cuentas(ambito)
        mapa_monedas = self.servicio_finanzas.obtener_mapa_monedas()
        desde = f"{anio:04d}-{mes:02d}-01"
        hasta = f"{anio:04d}-{mes:02d}-31"
        filtros: dict[str, object] = {"desde": desde, "hasta": hasta}
        if ambito:
            filtros["ambito"] = ambito
        movimientos = self.servicio_finanzas.listar_movimientos(filtros)

        simbolo = html.escape(str(tablero["simbolo_principal"]))
        moneda = html.escape(str(tablero["moneda_principal"]))
        nombre_mes = MESES_ES[max(1, min(mes, 12)) - 1]
        etiqueta_ambito = html.escape((ambito or "Consolidado").capitalize())

        filas_saldos = "".join(
            "<tr>"
            f"<td>{html.escape(str(s['nombre']))}</td>"
            f"<td>{html.escape(str(s['tipo']).capitalize())}</td>"
            f"<td>{html.escape(str(s['codigo_moneda']))}</td>"
            f"<td style='text-align:right;'>{html.escape(str(s['simbolo_moneda']))} {s['saldo_actual']}</td>"
            "</tr>"
            for s in saldos
        ) or "<tr><td colspan='4'>Sin cuentas registradas.</td></tr>"

        filas_presupuesto = "".join(
            "<tr>"
            f"<td>{html.escape(str(e['categoria']))}</td>"
            f"<td style='text-align:right;'>{simbolo} {e['presupuesto']}</td>"
            f"<td style='text-align:right;'>{simbolo} {e['gastado']}</td>"
            f"<td style='text-align:right;'>{e['porcentaje']} %</td>"
            "</tr>"
            for e in tablero["ejecucion_presupuestaria"]
            if convertir_a_decimal(str(e["presupuesto"])) > Decimal("0.00")
            or convertir_a_decimal(str(e["gastado"])) > Decimal("0.00")
        ) or "<tr><td colspan='4'>Sin ejecución presupuestaria en el periodo.</td></tr>"

        filas_mov = "".join(
            "<tr>"
            f"<td>{html.escape(str(f['fecha']))}</td>"
            f"<td>{html.escape(str(f['tipo']).capitalize())}</td>"
            f"<td>{html.escape(str(f['cuenta_origen_nombre'] or '—'))}</td>"
            f"<td>{html.escape(str(f['categoria_nombre'] or '—'))}</td>"
            f"<td style='text-align:right;'>{html.escape(self._formatear_monto_con_simbolo(f['monto'], str(f['codigo_moneda']), mapa_monedas))}</td>"
            f"<td>{html.escape(str(f['descripcion'] or ''))}</td>"
            "</tr>"
            for f in movimientos
        ) or "<tr><td colspan='6'>Sin movimientos en este periodo.</td></tr>"

        contenido_html = f"""
        <html>
        <head>
        <style>
            body {{ font-family: sans-serif; font-size: 9pt; color: #111827; }}
            h1 {{ font-size: 15pt; margin-bottom: 2px; color: #0f172a; }}
            h2 {{ font-size: 11pt; margin-top: 14px; margin-bottom: 4px; color: #1e293b; border-bottom: 1px solid #cbd5e1; padding-bottom: 2px; }}
            p.sub {{ font-size: 8.5pt; color: #475569; margin-top: 0; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 6px; }}
            th {{ background-color: #e2e8f0; color: #0f172a; text-align: left; padding: 4px; border: 1px solid #cbd5e1; font-size: 8pt; }}
            td {{ padding: 4px; border: 1px solid #e2e8f0; font-size: 8pt; }}
            table.resumen td {{ text-align: center; padding: 8px; background-color: #f8fafc; }}
            .kpi {{ font-size: 11pt; font-weight: bold; color: #0f172a; }}
        </style>
        </head>
        <body>
            <h1>FDC-SKEMA · Reporte Financiero</h1>
            <p class="sub">{nombre_mes} de {anio} &nbsp;|&nbsp; Ámbito: {etiqueta_ambito} &nbsp;|&nbsp; Moneda base: {moneda} ({simbolo})</p>

            <table class="resumen">
                <tr>
                    <td>Ingresos<br/><span class="kpi">{simbolo} {tablero['ingresos']}</span></td>
                    <td>Gastos<br/><span class="kpi">{simbolo} {tablero['gastos']}</span></td>
                    <td>Flujo neto<br/><span class="kpi">{simbolo} {tablero['ahorro_neto']}</span></td>
                    <td>Liquidez cuentas<br/><span class="kpi">{simbolo} {tablero['liquidez_cuentas']}</span></td>
                    <td>Patrimonio neto<br/><span class="kpi">{simbolo} {tablero['patrimonio_neto']}</span></td>
                </tr>
            </table>

            <p class="sub" style="margin-top:8px;">
                Pendientes por cobrar: {simbolo} {tablero['pendientes_cobrar']} &nbsp;|&nbsp;
                Pendientes por pagar: {simbolo} {tablero['pendientes_pagar']} &nbsp;|&nbsp;
                Registros pendientes: {tablero['cantidad_pendientes']}
            </p>

            <h2>Saldos por cuenta</h2>
            <table>
                <thead><tr><th>Cuenta</th><th>Tipo</th><th>Moneda</th><th style='text-align:right;'>Saldo actual</th></tr></thead>
                <tbody>{filas_saldos}</tbody>
            </table>

            <h2>Ejecución presupuestaria</h2>
            <table>
                <thead><tr><th>Categoría</th><th style='text-align:right;'>Presupuesto</th><th style='text-align:right;'>Gastado</th><th style='text-align:right;'>%</th></tr></thead>
                <tbody>{filas_presupuesto}</tbody>
            </table>

            <h2>Movimientos del periodo</h2>
            <table>
                <thead><tr><th>Fecha</th><th>Tipo</th><th>Cuenta</th><th>Categoría</th><th style='text-align:right;'>Monto</th><th>Descripción</th></tr></thead>
                <tbody>{filas_mov}</tbody>
            </table>
        </body>
        </html>
        """
        return self._renderizar_html_a_pdf(contenido_html, Path(ruta_destino))

    # ------------------------------------------------------------------
    # Deduplicación SHA-256 para CSV
    # ------------------------------------------------------------------
    @staticmethod
    def _calcular_huella(
        fecha: str,
        tipo: str,
        monto: str | Decimal,
        codigo_moneda: str,
        descripcion: str,
    ) -> str:
        monto_normalizado = formatear_texto_moneda(monto)
        contenido = "|".join(
            [
                fecha.strip(),
                tipo.strip().lower(),
                monto_normalizado,
                codigo_moneda.strip().upper(),
                descripcion.strip(),
            ]
        )
        return hashlib.sha256(contenido.encode("utf-8")).hexdigest()

    def _existe_huella(self, huella: str) -> bool:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT 1 FROM movimientos WHERE huella_importacion = ? LIMIT 1;",
                (huella,),
            ).fetchone()
        return fila is not None

    def _existe_movimiento_equivalente(
        self,
        fecha: str,
        tipo: str,
        monto: str,
        codigo_moneda: str,
        descripcion: str,
    ) -> bool:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                """
                SELECT 1 FROM movimientos
                WHERE fecha = ? AND tipo = ? AND monto = ?
                  AND codigo_moneda = ?
                  AND TRIM(COALESCE(descripcion, '')) = TRIM(?)
                LIMIT 1;
                """,
                (fecha, tipo, monto, codigo_moneda, descripcion.strip()),
            ).fetchone()
        return fila is not None

    # ------------------------------------------------------------------
    # Mapas de resolución de nombres
    # ------------------------------------------------------------------
    def _mapa_cuentas(self) -> tuple[dict[str, int], dict[int, str]]:
        por_nombre: dict[str, int] = {}
        moneda_por_id: dict[int, str] = {}
        for fila in self.servicio_finanzas.listar_cuentas(solo_activas=False):
            ident = int(fila["id"])
            por_nombre[str(fila["nombre"]).strip().lower()] = ident
            moneda_por_id[ident] = str(fila["codigo_moneda"]).strip().upper()
        return por_nombre, moneda_por_id

    def _mapa_categorias(self) -> dict[str, int]:
        return {
            str(fila["nombre"]).strip().lower(): int(fila["id"])
            for fila in self.servicio_finanzas.listar_categorias()
        }

    def _mapa_contactos(self) -> dict[str, int]:
        return {
            str(fila["nombre"]).strip().lower(): int(fila["id"])
            for fila in self.servicio_finanzas.listar_contactos()
        }

    def _mapa_inventario(self) -> dict[str, int]:
        mapa: dict[str, int] = {}
        for fila in self.servicio_finanzas.listar_inventario():
            mapa[str(fila["nombre"]).strip().lower()] = int(fila["id"])
            if fila["codigo"]:
                mapa.setdefault(str(fila["codigo"]).strip().lower(), int(fila["id"]))
        return mapa

    # ------------------------------------------------------------------
    # Importación / exportación CSV
    # ------------------------------------------------------------------
    def exportar_movimientos_csv(self, ruta_destino: Path, ambito: str | None = None) -> int:
        return self.exportar_movimientos_a_csv(
            ruta_destino, {"ambito": ambito} if ambito else None
        )

    def importar_movimientos_csv(
        self,
        ruta_origen: Path,
        id_cuenta_por_defecto: int,
    ) -> dict[str, int]:
        resultado = self.importar_movimientos_desde_csv(
            ruta_origen,
            id_cuenta_por_defecto=id_cuenta_por_defecto,
        )
        return {
            "insertados": int(resultado["importados"]),
            "omitidos": int(resultado["duplicados"]) + int(resultado["omitidos"]),
        }

    def importar_movimientos_desde_csv(
        self,
        ruta: Path,
        id_cuenta_por_defecto: int | None = None,
    ) -> dict[str, object]:
        ruta_csv = Path(ruta)
        if not ruta_csv.exists():
            raise FileNotFoundError(f"No existe el archivo CSV: {ruta_csv}")

        mapa_cuentas, moneda_por_cuenta = self._mapa_cuentas()
        mapa_categorias = self._mapa_categorias()
        mapa_contactos = self._mapa_contactos()
        mapa_inventario = self._mapa_inventario()
        moneda_principal = str(self.servicio_finanzas.obtener_moneda_principal()["codigo"])

        importados = 0
        duplicados = 0
        omitidos = 0
        errores: list[str] = []

        with ruta_csv.open("r", encoding="utf-8-sig", newline="") as archivo:
            primera_linea = archivo.readline()
            if not primera_linea:
                raise ValueError("El archivo CSV está vacío o no tiene encabezados.")
            delimitador = _detectar_delimitador_csv(primera_linea)
            archivo.seek(0)

            lector = csv.DictReader(archivo, delimiter=delimitador)
            if lector.fieldnames is None:
                raise ValueError("El archivo CSV está vacío o no tiene encabezados.")
            encabezados = {
                str(clave).strip().lower().lstrip("\ufeff"): str(clave)
                for clave in lector.fieldnames
            }
            faltantes = [
                columna for columna in COLUMNAS_CSV_REQUERIDAS if columna not in encabezados
            ]
            if faltantes:
                raise ValueError(
                    "Faltan columnas obligatorias en el CSV: " + ", ".join(faltantes)
                )

            for numero_fila, fila in enumerate(lector, start=2):
                datos = {
                    columna: str(fila.get(clave_real, "") or "").strip()
                    for columna, clave_real in encabezados.items()
                }

                try:
                    fecha = datos.get("fecha", "")
                    date.fromisoformat(fecha)
                    tipo = datos.get("tipo", "").lower()
                    monto = convertir_a_decimal(datos.get("monto") or "0.00")
                    if monto <= Decimal("0.00"):
                        raise ValueError("El monto debe ser mayor que cero.")

                    nombre_cuenta = datos.get("cuenta_origen", "")
                    if nombre_cuenta:
                        id_cuenta = mapa_cuentas.get(nombre_cuenta.lower())
                        if id_cuenta is None:
                            raise ValueError(
                                f"cuenta de origen «{nombre_cuenta}» no encontrada."
                            )
                    elif id_cuenta_por_defecto is not None:
                        id_cuenta = int(id_cuenta_por_defecto)
                    else:
                        raise ValueError("Falta la cuenta de origen.")

                    codigo_moneda = (
                        datos.get("codigo_moneda", "").upper()
                        or moneda_por_cuenta.get(id_cuenta, "")
                        or moneda_principal
                    )
                    descripcion = datos.get("descripcion", "")
                    estado_pago = datos.get("estado_pago", "").lower() or "pagado"
                    ambito = datos.get("ambito", "").lower() or "personal"
                    cantidad = convertir_a_decimal(datos.get("cantidad") or "1.00")
                    porcentaje_impuesto = convertir_a_decimal(
                        datos.get("porcentaje_impuesto") or "0.00"
                    )
                    porcentaje_descuento = convertir_a_decimal(
                        datos.get("porcentaje_descuento") or "0.00"
                    )
                    tasa_cambio = convertir_tasa_decimal(datos.get("tasa_cambio") or "1.00")
                    if tasa_cambio <= Decimal("0.000000"):
                        tasa_cambio = Decimal("1.000000")

                    id_cuenta_destino = None
                    if tipo == "transferencia":
                        nombre_destino = datos.get("cuenta_destino", "")
                        if not nombre_destino:
                            raise ValueError("Una transferencia requiere cuenta de destino.")
                        id_cuenta_destino = mapa_cuentas.get(nombre_destino.lower())
                        if id_cuenta_destino is None:
                            raise ValueError(
                                f"cuenta de destino «{nombre_destino}» no encontrada."
                            )

                    id_categoria = None
                    nombre_categoria = datos.get("categoria", "")
                    if nombre_categoria:
                        id_categoria = mapa_categorias.get(nombre_categoria.lower())
                        if id_categoria is None:
                            raise ValueError(
                                f"categoría «{nombre_categoria}» no encontrada."
                            )

                    id_contacto = None
                    nombre_contacto = datos.get("contacto", "")
                    if nombre_contacto:
                        id_contacto = mapa_contactos.get(nombre_contacto.lower())
                        if id_contacto is None:
                            raise ValueError(
                                f"contacto «{nombre_contacto}» no encontrado."
                            )

                    id_articulo = None
                    nombre_articulo = datos.get("articulo", "")
                    if nombre_articulo:
                        id_articulo = mapa_inventario.get(nombre_articulo.lower())
                        if id_articulo is None:
                            raise ValueError(
                                f"artículo «{nombre_articulo}» no encontrado."
                            )

                    huella = self._calcular_huella(
                        fecha, tipo, monto, codigo_moneda, descripcion
                    )
                    monto_texto = formatear_texto_moneda(monto)
                    if self._existe_huella(huella) or self._existe_movimiento_equivalente(
                        fecha, tipo, monto_texto, codigo_moneda, descripcion
                    ):
                        duplicados += 1
                        continue

                    self.servicio_finanzas.agregar_movimiento(
                        fecha=fecha,
                        tipo=tipo,
                        id_cuenta_origen=id_cuenta,
                        id_cuenta_destino=id_cuenta_destino,
                        monto=monto,
                        ambito=ambito,
                        estado_pago=estado_pago,
                        id_categoria=id_categoria,
                        id_contacto=id_contacto,
                        id_articulo_inventario=id_articulo,
                        cantidad=cantidad,
                        porcentaje_impuesto=porcentaje_impuesto,
                        codigo_moneda=codigo_moneda,
                        tasa_cambio=tasa_cambio,
                        descripcion=descripcion,
                        etiqueta=datos.get("etiqueta", ""),
                        huella_importacion=huella,
                        fecha_pago=datos.get("fecha_pago", ""),
                        monto_abonado=datos.get("monto_abonado") or None,
                        porcentaje_descuento=porcentaje_descuento,
                        medio_pago=datos.get("medio_pago", ""),
                        referencia=datos.get("referencia", ""),
                    )
                    importados += 1
                except (ValueError, sqlite3.Error) as error:
                    omitidos += 1
                    errores.append(f"Fila {numero_fila}: {error}")

        return {
            "importados": importados,
            "duplicados": duplicados,
            "omitidos": omitidos,
            "errores": errores,
        }

    def exportar_movimientos_a_csv(
        self,
        ruta: Path,
        filtros: dict[str, object] | None = None,
    ) -> int:
        ruta_csv = Path(ruta)
        ruta_csv.parent.mkdir(parents=True, exist_ok=True)
        filas = self.servicio_finanzas.listar_movimientos(filtros)
        with ruta_csv.open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.writer(archivo, delimiter=";")
            escritor.writerow(COLUMNAS_CSV_SOPORTADAS)
            for fila in filas:
                escritor.writerow(
                    [
                        fila["fecha"],
                        fila["tipo"],
                        fila["monto"],
                        fila["codigo_moneda"],
                        fila["descripcion"] or "",
                        fila["estado_pago"],
                        fila["ambito"],
                        fila["categoria_nombre"] or "",
                        fila["cuenta_origen_nombre"] or "",
                        fila["cuenta_destino_nombre"] or "",
                        fila["contacto_nombre"] or "",
                        fila["articulo_nombre"] or "",
                        fila["cantidad"],
                        fila["porcentaje_impuesto"],
                        fila["tasa_cambio"],
                        fila["etiqueta"] or "",
                        fila["fecha_pago"] or "",
                        fila["monto_abonado"] or "0.00",
                        fila["porcentaje_descuento"] or "0.00",
                        fila["medio_pago"] or "",
                        fila["referencia"] or "",
                    ]
                )
        return len(filas)

    # ------------------------------------------------------------------
    # Calendario ICS (RFC 5545)
    # ------------------------------------------------------------------
    def importar_agenda_ics(self, ruta_origen: Path) -> dict[str, int]:
        resultado = self.importar_eventos_desde_ics(ruta_origen)
        return {
            "insertados": int(resultado.get("importados", 0)),
            "omitidos": int(resultado.get("duplicados", 0))
            + int(resultado.get("omitidos", 0)),
        }

    def exportar_agenda_ics(self, ruta_destino: Path) -> int:
        return self.exportar_agenda_a_ics(ruta_destino)

    @staticmethod
    def _escapar_texto_ics(texto: str) -> str:
        return (
            str(texto)
            .replace("\\", "\\\\")
            .replace(";", "\\;")
            .replace(",", "\\,")
            .replace("\r\n", "\\n")
            .replace("\n", "\\n")
        )

    @staticmethod
    def _desescapar_texto_ics(texto: str) -> str:
        resultado: list[str] = []
        escape = False
        for caracter in str(texto):
            if escape:
                resultado.append("\n" if caracter in ("n", "N") else caracter)
                escape = False
            elif caracter == "\\":
                escape = True
            else:
                resultado.append(caracter)
        return "".join(resultado)

    @staticmethod
    def _plegar_linea_ics(linea: str) -> str:
        if len(linea.encode("utf-8")) <= 75:
            return linea
        partes: list[str] = []
        restante = linea
        primera = True
        while restante:
            limite = 75 if primera else 74
            trozo = restante[:limite]
            while len(trozo.encode("utf-8")) > limite:
                trozo = trozo[:-1]
            partes.append(("" if primera else " ") + trozo)
            restante = restante[len(trozo) :]
            primera = False
        return "\r\n".join(partes)

    @staticmethod
    def _formatear_datetime_ics(valor: str) -> str:
        fecha = str(valor).strip()
        if not fecha:
            return ""
        if "T" in fecha:
            limpio = fecha.replace("Z", "").split(".")[0].replace("-", "").replace(":", "")
            return limpio[:15].ljust(15, "0")
        return fecha.replace("-", "") + "T000000"

    def exportar_agenda_a_ics(self, ruta: Path, ambito: str | None = None) -> int:
        sql = "SELECT * FROM eventos_agenda"
        parametros: list[object] = []
        if ambito:
            sql += " WHERE ambito = ?"
            parametros.append(ambito.strip().lower())
        sql += " ORDER BY fecha_inicio ASC, hora_inicio ASC;"

        lineas: list[str] = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            f"PRODID:{IDENTIFICADOR_PRODUCTO_ICS}",
            "CALSCALE:GREGORIAN",
            "METHOD:PUBLISH",
        ]

        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(sql, parametros).fetchall()
            for fila in filas:
                uid = fila["codigo_externo"]
                if not uid:
                    uid = f"skema-{int(fila['id'])}-{uuid.uuid4().hex[:12]}"
                    conexion.execute(
                        "UPDATE eventos_agenda SET codigo_externo = ? WHERE id = ?;",
                        (uid, int(fila["id"])),
                    )

                tipo_registro = str(fila["tipo_registro"] or "evento")
                hora_inicio = str(fila["hora_inicio"] or "").strip()
                fecha_inicio = str(fila["fecha_inicio"])
                fecha_fin = str(fila["fecha_fin"] or fecha_inicio)
                hora_fin = str(fila["hora_fin"] or hora_inicio).strip()

                lineas.append("BEGIN:VEVENT")
                lineas.append(f"UID:{uid}")
                lineas.append(f"X-FDC-TIPO:{tipo_registro}")

                if tipo_registro == "fecha" and not hora_inicio:
                    lineas.append(f"DTSTART;VALUE=DATE:{fecha_inicio.replace('-', '')}")
                    lineas.append(f"DTEND;VALUE=DATE:{fecha_fin.replace('-', '')}")
                else:
                    dt_inicio = self._formatear_datetime_ics(
                        fecha_inicio + (f"T{hora_inicio}" if hora_inicio else "")
                    )
                    dt_fin = self._formatear_datetime_ics(
                        fecha_fin + (f"T{hora_fin}" if hora_fin else "")
                    )
                    lineas.append(f"DTSTART:{dt_inicio}")
                    lineas.append(f"DTEND:{dt_fin}")

                lineas.append("DTSTAMP:" + datetime.now().strftime("%Y%m%dT%H%M%S"))
                lineas.append("SUMMARY:" + self._escapar_texto_ics(str(fila["titulo"])))
                notas = str(fila["notas"] or "")
                if notas:
                    lineas.append("DESCRIPTION:" + self._escapar_texto_ics(notas))
                lineas.append("CATEGORIES:" + self._escapar_texto_ics(str(fila["ambito"])))
                if int(fila["minutos_aviso"] or 0) > 0:
                    lineas.append("BEGIN:VALARM")
                    lineas.append("ACTION:DISPLAY")
                    lineas.append("DESCRIPTION:Recordatorio")
                    lineas.append(f"TRIGGER:-PT{int(fila['minutos_aviso'])}M")
                    lineas.append("END:VALARM")
                lineas.append("END:VEVENT")

        lineas.append("END:VCALENDAR")
        cuerpo = "\r\n".join(self._plegar_linea_ics(linea) for linea in lineas) + "\r\n"
        destino = Path(ruta)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(cuerpo, encoding="utf-8")
        return len(filas)

    def importar_eventos_desde_ics(self, ruta: Path) -> dict[str, object]:
        ruta_ics = Path(ruta)
        if not ruta_ics.exists():
            raise FileNotFoundError(f"No existe el archivo ICS: {ruta_ics}")

        contenido = ruta_ics.read_text(encoding="utf-8-sig", errors="replace")
        contenido = contenido.replace("\r\n", "\n").replace("\r", "\n")
        lineas_desplegadas: list[str] = []
        for linea in contenido.split("\n"):
            if linea[:1] in (" ", "\t") and lineas_desplegadas:
                lineas_desplegadas[-1] += linea[1:]
            else:
                lineas_desplegadas.append(linea)

        importados = 0
        duplicados = 0
        omitidos = 0
        errores: list[str] = []

        bloque: dict[str, str] = {}
        en_evento = False
        bloques: list[dict[str, str]] = []
        for linea in lineas_desplegadas:
            linea_limpia = linea.strip().upper()
            if linea_limpia == "BEGIN:VEVENT":
                en_evento = True
                bloque = {}
                continue
            if linea_limpia == "END:VEVENT":
                en_evento = False
                if bloque:
                    bloques.append(bloque)
                continue
            if en_evento and ":" in linea:
                clave, valor = linea.split(":", 1)
                clave_limpia = clave.split(";", 1)[0].strip().upper()
                bloque[clave_limpia] = valor.strip()

        with self.gestor_bd.conectar() as conexion:
            filas_existentes = {
                str(fila[0])
                for fila in conexion.execute(
                    "SELECT codigo_externo FROM eventos_agenda WHERE codigo_externo IS NOT NULL;"
                ).fetchall()
            }

        for bloque_evento in bloques:
            uid = bloque_evento.get("UID", "").strip()
            titulo = self._desescapar_texto_ics(bloque_evento.get("SUMMARY", "")).strip()
            dt_inicio = bloque_evento.get("DTSTART", "").strip()
            if not uid:
                uid = f"skema-ics-{uuid.uuid4().hex[:16]}"
            if not titulo:
                omitidos += 1
                errores.append("VEVENT sin SUMMARY ignorado.")
                continue
            if uid in filas_existentes:
                duplicados += 1
                continue
            try:
                fecha_inicio, hora_inicio = self._parsear_datetime_ics(dt_inicio)
                fecha_fin, hora_fin = self._parsear_datetime_ics(
                    bloque_evento.get("DTEND", "")
                )
                notas = self._desescapar_texto_ics(bloque_evento.get("DESCRIPTION", ""))
                ambito = bloque_evento.get("CATEGORIES", "").strip().lower()
                if ambito not in ("personal", "negocio"):
                    ambito = "personal"
                tipo_registro = bloque_evento.get("X-FDC-TIPO", "").strip().lower()
                if tipo_registro not in ("tarea", "evento", "fecha"):
                    tipo_registro = "fecha" if not hora_inicio else "evento"

                self.servicio_agenda.agregar_evento(
                    titulo=titulo,
                    fecha_inicio=fecha_inicio,
                    hora_inicio=hora_inicio,
                    fecha_fin=fecha_fin,
                    hora_fin=hora_fin,
                    ambito=ambito,
                    minutos_aviso=0 if tipo_registro == "fecha" else 15,
                    notas=notas,
                    codigo_externo=uid,
                    tipo_registro=tipo_registro,
                )
                filas_existentes.add(uid)
                importados += 1
            except (ValueError, sqlite3.Error) as error:
                omitidos += 1
                errores.append(f"Evento «{titulo}»: {error}")

        return {
            "importados": importados,
            "duplicados": duplicados,
            "omitidos": omitidos,
            "errores": errores,
        }

    @staticmethod
    def _parsear_datetime_ics(valor: str) -> tuple[str, str]:
        limpio = valor.strip().replace("Z", "")
        if not limpio:
            return "", ""
        if "T" in limpio:
            fecha_texto, hora_texto = limpio.split("T", 1)
            fecha_iso = f"{fecha_texto[:4]}-{fecha_texto[4:6]}-{fecha_texto[6:8]}"
            hora_iso = f"{hora_texto[:2]}:{hora_texto[2:4]}" if len(hora_texto) >= 4 else ""
            return fecha_iso, hora_iso
        fecha_iso = f"{limpio[:4]}-{limpio[4:6]}-{limpio[6:8]}"
        return fecha_iso, ""

    # ------------------------------------------------------------------
    # Respaldo y restauración compatibles con bóveda en RAM (anti-WAL)
    # ------------------------------------------------------------------
    def crear_respaldo_bd(self, ruta_destino: Path) -> Path:
        return self.respaldar_base_datos(ruta_destino)

    def restaurar_respaldo_bd(self, ruta_origen: Path) -> None:
        self.restaurar_base_datos(ruta_origen)

    def respaldar_base_datos(self, ruta_destino: Path) -> Path:
        return self.gestor_bd.respaldar_a_archivo(Path(ruta_destino))

    def restaurar_base_datos(self, ruta_respaldo: Path) -> None:
        self.gestor_bd.restaurar_desde_archivo(Path(ruta_respaldo))


__all__ = [
    "COLUMNAS_CSV_REQUERIDAS",
    "COLUMNAS_CSV_SOPORTADAS",
    "IDENTIFICADOR_PRODUCTO_ICS",
    "ServicioArchivos",
]
