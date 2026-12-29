"""Batería integral hermética de pruebas de núcleo, bóveda cifrada y servicios en /tmp."""

from __future__ import annotations

import http.server
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import threading
import unittest.mock
import urllib.parse
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from PySide6.QtGui import QColor, QGuiApplication, QImage

from fdc_skema.nucleo.ajustes_sistema import GestorAjustes
from fdc_skema.nucleo.base_datos import (
    ErrorBovedaBloqueada,
    GestorBaseDatos,
    convertir_a_decimal,
    convertir_tasa_decimal,
    formatear_monto_contable,
    formatear_tasa_moneda,
    parsear_monto_es,
)
from fdc_skema.nucleo.catalogo_monedas import (
    describir_recurrencia_categoria,
    listar_catalogo_monedas,
    listar_plantillas_categorias,
)
from fdc_skema.nucleo.compuerta_red import (
    CompuertaRed,
    ErrorRedBloqueada,
    detectar_territorio_sistema,
)
from fdc_skema.nucleo.gestor_atajos import (
    COMANDO_ALTERNAR_AGENDA,
    COMANDO_BLOQUEAR_BOVEDA,
    COMANDO_PLEGAR_AGENDA,
    GestorAtajos,
)
from fdc_skema.nucleo.rutas_sistema import (
    IDENTIFICADOR_DESKTOP,
    obtener_directorio_configuracion,
    obtener_directorio_datos,
    obtener_ruta_socket_ipc,
)
from fdc_skema.nucleo.seguridad_boveda import (
    InvalidTag,
    PaqueteCifrado,
    construir_uri_totp,
    descifrar_bytes,
    endurecer_proceso_linux,
    generar_codigo_totp,
    generar_qr_totp_en_memoria,
    generar_secreto_totp,
    verificar_codigo_totp,
)
from fdc_skema.nucleo.servicio_agenda import ServicioAgenda
from fdc_skema.nucleo.servicio_archivos import ServicioArchivos
from fdc_skema.nucleo.servicio_finanzas import ServicioFinanzas
from fdc_skema.nucleo.servicio_ia import (
    ConfiguracionIA,
    ErrorEsquemaIA,
    ErrorPermisoIA,
    ServicioIA,
)


def _asegurar(condicion: bool, mensaje: str) -> None:
    if not condicion:
        raise AssertionError(mensaje)


def _iniciar_servidor_local_pruebas(
    cuerpos_recibidos: list[dict[str, object]],
    anio_festivo: int,
) -> tuple[http.server.ThreadingHTTPServer, threading.Thread, str]:
    class ManejadorLocal(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _responder_json(self, carga: object, codigo: int = 200) -> None:
            crudo = json.dumps(carga, ensure_ascii=False).encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(crudo)))
            self.end_headers()
            self.wfile.write(crudo)

        def do_GET(self) -> None:
            ruta = urllib.parse.urlparse(self.path).path
            if ruta == "/tasas":
                self._responder_json({"rates": {"EUR": 0.9, "VES": 40}})
                return
            if ruta == "/portal-global":
                self._responder_json(
                    {"date": "2026-12-26", "usd": {"ves": 50.0, "usdt": 1.0, "eur": 0.90}}
                )
                return
            if ruta == "/portal-bcv":
                self._responder_json({"fuente": "oficial", "promedio": 52.50})
                return
            if ruta == "/portal-cripto-cg":
                self._responder_json(
                    {"tether": {"usd": 1.0}, "bitcoin": {"usd": 100000.0}, "ethereum": {"usd": 2500.0}}
                )
                return
            if ruta == "/portal-paralelo-ve":
                self._responder_json({"fuente": "paralelo", "promedio": 65.00})
                return
            if ruta == "/gigante":
                cuerpo = b"A" * 4096
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)
                return
            if ruta == "/redir-file":
                self.send_response(302)
                self.send_header("Location", "file:///etc/passwd")
                self.end_headers()
                return
            if ruta == "/redir-linklocal":
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
                self.end_headers()
                return
            if ruta == "/redir-bucle":
                self.send_response(302)
                self.send_header("Location", "/redir-bucle")
                self.end_headers()
                return
            if ruta == f"/PublicHolidays/{anio_festivo}/VE":
                self._responder_json(
                    [
                        {
                            "date": f"{anio_festivo:04d}-07-05",
                            "localName": "Día de la Independencia",
                            "name": "Independence Day",
                        }
                    ]
                )
                return
            self._responder_json({"error": "no encontrado"}, codigo=404)

        def do_POST(self) -> None:
            longitud = int(self.headers.get("Content-Length", "0") or 0)
            texto = self.rfile.read(longitud).decode("utf-8") if longitud > 0 else "{}"
            carga = json.loads(texto)
            cuerpos_recibidos.append({"ruta": self.path, "carga": carga})
            if self.path == "/ia/analisis":
                self._responder_json(
                    {"choices": [{"message": {"content": "Flujo positivo controlado."}}]}
                )
                return
            if self.path == "/ia/agenda":
                contenido_json = json.dumps(
                    {
                        "acciones": [
                            {
                                "accion": "crear",
                                "tipo_registro": "tarea",
                                "titulo": "Conciliar cierre IA",
                                "fecha_inicio": date.today().isoformat(),
                                "hora_inicio": "11:15",
                                "hora_fin": "",
                                "minutos_aviso": 10,
                                "notas": "Creada por prueba local",
                            }
                        ]
                    },
                    ensure_ascii=False,
                )
                self._responder_json({"message": {"content": contenido_json}})
                return
            self._responder_json({"error": "ruta desconocida"}, codigo=404)

    servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ManejadorLocal)
    puerto = servidor.server_address[1]
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    return servidor, hilo, f"http://127.0.0.1:{puerto}"


def _bloque_auditoria_estatica() -> None:
    raiz_nucleo = Path(__file__).resolve().parents[1] / "nucleo"
    archivos = sorted(raiz_nucleo.glob("*.py"))
    _asegurar(len(archivos) >= 10, "Faltan módulos en src/fdc_skema/nucleo/.")
    for ruta in archivos:
        texto = ruta.read_text(encoding="utf-8")
        _asegurar(
            not re.search(r"CAST\([^)]*AS\s+REAL\)", texto, re.IGNORECASE),
            f"CAST(... AS REAL) prohibido detectado en {ruta.name}.",
        )
        _asegurar("float(" not in texto, f"Uso de float() detectado en {ruta.name}.")
        _asegurar("TODO" not in texto and "FIXME" not in texto, f"Marcador pendiente en {ruta.name}.")
        _asegurar(
            "NotImplementedError" not in texto,
            f"NotImplementedError detectado en {ruta.name}.",
        )
    print("OK [1/9]: auditoría estática de nucleo/ limpia (sin float, CAST AS REAL ni marcadores).")


def _bloque_rutas_y_ajustes(base_tmp: Path) -> GestorAjustes:
    endurecer_proceso_linux()
    dir_datos = obtener_directorio_datos()
    dir_config = obtener_directorio_configuracion()
    _asegurar(dir_datos.is_relative_to(base_tmp), "XDG_DATA_HOME no redirigido a /tmp.")
    _asegurar(dir_config.is_relative_to(base_tmp), "XDG_CONFIG_HOME no redirigido a /tmp.")
    _asegurar(stat.S_IMODE(dir_datos.stat().st_mode) == 0o700, "Directorio de datos sin permisos 0700.")
    _asegurar(stat.S_IMODE(dir_config.stat().st_mode) == 0o700, "Directorio de config sin permisos 0700.")
    _asegurar(IDENTIFICADOR_DESKTOP == "com.fdcautos.skema", "Identificador .desktop incorrecto.")

    ruta_ajustes = dir_config / "ajustes.json"
    ruta_ajustes.write_text("{json_corrupto", encoding="utf-8")
    ajustes = GestorAjustes(ruta_ajustes)
    _asegurar(ruta_ajustes.with_suffix(".json.corrupto").exists(), "No respaldó ajustes corruptos.")
    ajustes.guardar_tamanos_divisor("principal", [680, 320])
    _asegurar(stat.S_IMODE(ruta_ajustes.stat().st_mode) == 0o600, "ajustes.json sin permisos 0600.")
    ajustes_re = GestorAjustes(ruta_ajustes)
    _asegurar(ajustes_re.obtener_tamanos_divisor("principal") == [680, 320], "Divisores no persistieron.")

    os.environ["XDG_SESSION_TYPE"] = "wayland"
    ajustes.guardar_geometria_widget(420, 360, 150, 90)
    ajustes.guardar_geometria_widget(420, 360, 0, 0)
    _asegurar(
        ajustes.pos_x_widget == 150 and ajustes.pos_y_widget == 90,
        "Wayland sobrescribió la posición guardada con (0, 0).",
    )
    ajustes.moneda_personal = "clp"
    _asegurar(ajustes.moneda_personal == "CLP", "Moneda libre en ajustes no se normalizó.")
    ajustes.moneda_personal = "USD"
    ajustes.decimales_monto = 4
    _asegurar(ajustes.decimales_monto == 4, "decimales_monto no persistió.")
    ajustes.decimales_monto = 2
    ajustes.portal_tasas = "bcv_venezuela"
    _asegurar(ajustes.portal_tasas == "bcv_venezuela", "portal_tasas no persistió.")
    ajustes.monedas_visor_superior = ["eur", "usd", "ves"]
    _asegurar(ajustes.monedas_visor_superior == ["EUR", "USD", "VES"], "monedas_visor_superior falló.")
    ajustes.cache_tasas_mundiales = {"VES": "50.00", "EUR": "0.90"}
    _asegurar(ajustes.cache_tasas_mundiales["VES"] == "50.00", "cache_tasas_mundiales falló.")
    print("OK [2/9]: proceso endurecido, rutas XDG 0700 y GestorAjustes atómico 0600.")
    return ajustes


def _bloque_boveda_anti_wal(base_tmp: Path) -> tuple[GestorBaseDatos, str]:
    ruta_bd = base_tmp / "principal.sqlite3"
    gestor_bd = GestorBaseDatos(ruta_bd)
    ruta_boveda = gestor_bd.ruta_boveda
    _asegurar(ruta_boveda == base_tmp / "principal.boveda", "ruta_boveda no derivada de ruta_personalizada.")
    gestor_bd.inicializar_esquema()

    conexion_wal = sqlite3.connect(ruta_bd)
    try:
        conexion_wal.execute("PRAGMA journal_mode=WAL;")
        conexion_wal.execute("CREATE TABLE IF NOT EXISTS prueba_wal (id INTEGER PRIMARY KEY, nota TEXT);")
        conexion_wal.execute("INSERT INTO prueba_wal (nota) VALUES ('ok');")
        conexion_wal.commit()
    finally:
        conexion_wal.close()

    ruta_wal = ruta_bd.with_name(f"{ruta_bd.name}-wal")
    ruta_shm = ruta_bd.with_name(f"{ruta_bd.name}-shm")
    contrasena_1 = "Clave-Segura-123"
    gestor_bd.migrar_a_boveda(contrasena_1)
    _asegurar(ruta_boveda.exists(), "La bóveda cifrada no fue creada.")
    _asegurar(stat.S_IMODE(ruta_boveda.stat().st_mode) == 0o600, "Bóveda sin permisos 0600.")
    _asegurar(not ruta_bd.exists() and not ruta_wal.exists() and not ruta_shm.exists(), "Quedaron archivos planos.")

    bytes_descifrados = descifrar_bytes(contrasena_1, ruta_boveda.read_bytes())
    _asegurar(bytes_descifrados[18] == 1 and bytes_descifrados[19] == 1, "Encabezado SQLite descifrado en WAL.")

    gestor_bd.desbloquear_boveda(contrasena_1)
    id_conn = id(gestor_bd._conexion_memoria)
    with gestor_bd.conectar() as conexion:
        conexion.execute("CREATE TABLE IF NOT EXISTS prueba_deserialize (clave TEXT PRIMARY KEY, valor TEXT);")
        conexion.execute(
            "INSERT INTO prueba_deserialize (clave, valor) VALUES ('auto', 'persistido');"
        )
        conexion.close()
    _asegurar(id(gestor_bd._conexion_memoria) == id_conn, "close() destruyó _conexion_memoria.")

    gestor_bd.bloquear_boveda()
    _asegurar(gestor_bd._conexion_memoria is None, "_conexion_memoria no quedó en None al bloquear.")
    try:
        gestor_bd.conectar()
        raise AssertionError("Debió lanzar ErrorBovedaBloqueada al acceder bloqueado.")
    except ErrorBovedaBloqueada:
        pass
    _asegurar(not ruta_bd.exists(), "conectar() bloqueado creó una base plana.")

    try:
        PaqueteCifrado.desde_bytes(b"x" * 43)
        raise AssertionError("PaqueteCifrado aceptó menos de 44 bytes.")
    except ValueError:
        pass
    try:
        gestor_bd.desbloquear_boveda("contrasena-incorrecta")
        raise AssertionError("Se esperaba InvalidTag con contraseña incorrecta.")
    except InvalidTag:
        pass

    gestor_bd.desbloquear_boveda(contrasena_1)
    with gestor_bd.conectar() as conexion:
        fila = conexion.execute("SELECT valor FROM prueba_deserialize WHERE clave = 'auto';").fetchone()
    _asegurar(fila is not None and fila["valor"] == "persistido", "Auto-persistencia en bóveda falló.")

    contrasena_2 = "Clave-Rotada-456!"
    gestor_bd.cambiar_contrasena_boveda(contrasena_1, contrasena_2)
    gestor_bd.bloquear_boveda()
    try:
        gestor_bd.desbloquear_boveda(contrasena_1)
        raise AssertionError("La contraseña anterior no debió abrir la bóveda rotada.")
    except InvalidTag:
        pass
    gestor_bd.desbloquear_boveda(contrasena_2)

    id_conn_caliente = id(gestor_bd._conexion_memoria)
    ruta_respaldo = base_tmp / "caliente.sqlite3"
    gestor_bd.respaldar_a_archivo(ruta_respaldo)
    datos_respaldo = ruta_respaldo.read_bytes()
    _asegurar(datos_respaldo[18] == 1 and datos_respaldo[19] == 1, "Respaldo no está en modo DELETE.")
    gestor_bd.guardar_configuracion_segura("marca_caliente", "modificada")
    gestor_bd.restaurar_desde_archivo(ruta_respaldo)
    _asegurar(id(gestor_bd._conexion_memoria) == id_conn_caliente, "Restauración cerró _conexion_memoria.")
    _asegurar(gestor_bd.obtener_configuracion_segura("marca_caliente") == "", "Restauración en caliente falló.")

    print("OK [3/9]: anti-WAL, bóveda Argon2id+AESGCM, rotación y respaldo/restauración en caliente.")
    return gestor_bd, contrasena_2


def _bloque_totp(gestor_bd: GestorBaseDatos) -> None:
    app = QGuiApplication.instance() or QGuiApplication([])
    secreto = generar_secreto_totp()
    instante = 1700000000
    codigo = generar_codigo_totp(secreto, instante=instante)
    _asegurar(codigo.isdigit() and len(codigo) == 6, "Código TOTP inválido.")
    _asegurar(verificar_codigo_totp(secreto, codigo, instante=instante), "TOTP exacto rechazado.")
    _asegurar(
        verificar_codigo_totp(secreto, generar_codigo_totp(secreto, instante=instante - 30), instante=instante, ventana=1),
        "TOTP en ventana -1 rechazado.",
    )
    _asegurar(
        verificar_codigo_totp(secreto, generar_codigo_totp(secreto, instante=instante + 30), instante=instante, ventana=1),
        "TOTP en ventana +1 rechazado.",
    )
    _asegurar(
        not verificar_codigo_totp(secreto, generar_codigo_totp(secreto, instante=instante + 120), instante=instante, ventana=1),
        "TOTP fuera de ventana fue aceptado.",
    )
    uri = construir_uri_totp(secreto, cuenta="usuario prueba", emisor="FDC-SKEMA")
    _asegurar("usuario%20prueba" in uri, "URI TOTP sin codificación URL correcta.")
    qr = generar_qr_totp_en_memoria(uri)
    _asegurar(not qr.isNull(), "No se pudo generar QR TOTP PNG en memoria.")
    app.processEvents()

    gestor_bd.activar_totp(secreto)
    _asegurar(gestor_bd.totp_habilitado() and gestor_bd.obtener_secreto_totp() == secreto, "Fallo activar_totp.")
    gestor_bd.desactivar_totp()
    _asegurar(not gestor_bd.totp_habilitado() and gestor_bd.obtener_secreto_totp() == "", "Fallo desactivar_totp.")
    print("OK [4/9]: 2FA TOTP RFC 6238, ventana ±1 y QR PNG en memoria validados.")


def _bloque_monedas_libres(base_tmp: Path, sf: ServicioFinanzas) -> None:
    sf.agregar_moneda("EUR", "Euro", "€", "1.10", es_principal=False)
    sf.agregar_moneda("CLP", "Peso chileno", "CL$", "0.001", es_principal=False)
    sf.agregar_moneda("ORO", "Gramo de oro", "gAu", "85.00", es_principal=False)
    _asegurar({"USD", "VES", "USDT", "EUR", "CLP", "ORO"} <= {str(m["codigo"]) for m in sf.listar_monedas()}, "Faltan monedas libres.")
    sf.eliminar_moneda("ORO")
    _asegurar("ORO" not in {str(m["codigo"]) for m in sf.listar_monedas()}, "No eliminó moneda libre sin uso.")
    _asegurar(sf.convertir_a_moneda_principal("10.00", "EUR") == Decimal("11.00"), "Conversión EUR->USD incorrecta.")
    catalogo = listar_catalogo_monedas()
    codigos_catalogo = {m.codigo for m in catalogo}
    _asegurar(len(catalogo) >= 155, f"Catálogo mundial insuficiente: {len(catalogo)}.")
    _asegurar({"VES", "USD", "USDT", "EUR", "BTC"} <= codigos_catalogo, "Faltan monedas clave en catálogo.")
    _asegurar(len(listar_plantillas_categorias()) >= 10, "Plantillas de categorías insuficientes.")
    _asegurar(formatear_monto_contable("1000000", 2) == "1.000.000,00", "Formato 1.000.000,00 falló.")
    _asegurar(formatear_monto_contable("1000000", 0) == "1.000.000", "Formato 0 decimales falló.")
    _asegurar(formatear_monto_contable("1000000", 4) == "1.000.000,0000", "Formato 4 decimales falló.")
    _asegurar(parsear_monto_es("1.000.000,50", 2) == Decimal("1000000.50"), "parsear_monto_es falló.")
    _asegurar(
        sf.convertir_entre_monedas("10", "USD", "VES", cache_tasas_usd={"VES": "50.00"}, decimales=2)
        == Decimal("500.00"),
        "convertir_entre_monedas USD->VES con caché falló.",
    )
    _asegurar(
        sf.convertir_entre_monedas("10", "EUR", "USD", decimales=2) == Decimal("11.00"),
        "convertir_entre_monedas EUR->USD desde BD falló.",
    )
    _asegurar(
        sf.convertir_entre_monedas("10", "EUR", "VES", cache_tasas_usd={"VES": "50.00"}, decimales=2)
        == Decimal("550.00"),
        "convertir_entre_monedas EUR->VES cruce mixto falló.",
    )
    sf.agregar_moneda("GBP", "Libra esterlina", "£", "1.25", es_principal=False)
    id_cat_gbp = sf.agregar_categoria(
        "Suscripción GBP", "gasto", "personal", "deseo", "20.00", codigo_moneda="GBP"
    )
    try:
        sf.eliminar_moneda("GBP")
        raise AssertionError("Permitió borrar GBP referenciada por una categoría.")
    except ValueError:
        pass
    sf.eliminar_categoria(id_cat_gbp)
    sf.eliminar_moneda("GBP")

    ruta_vacia = base_tmp / "sin_monedas.sqlite3"
    gb_vacia = GestorBaseDatos(ruta_vacia)
    gb_vacia.crear_boveda_nueva("Clave-Monedas-0!")
    with gb_vacia.conectar() as conexion:
        conexion.execute("DELETE FROM monedas;")
    gb_vacia.bloquear_boveda()
    gb_vacia.desbloquear_boveda("Clave-Monedas-0!")
    with gb_vacia.conectar() as conexion:
        total = int(conexion.execute("SELECT COUNT(*) FROM monedas;").fetchone()[0])
    _asegurar(total == 0, f"Se resembraron monedas tras borrarlas manualmente: {total}.")
    gb_vacia.bloquear_boveda()
    print("OK [5/9]: monedas 100 % libres y bloqueo de resiembra tras borrado validados.")


def _bloque_finanzas_decimal(sf: ServicioFinanzas) -> dict[str, int]:
    hoy = date.today()
    hoy_iso = hoy.isoformat()
    _asegurar(convertir_a_decimal("1.250,50") == Decimal("1250.50"), "Parseo 1.250,50 falló.")
    _asegurar(convertir_a_decimal("1,250.50") == Decimal("1250.50"), "Parseo 1,250.50 falló.")
    _asegurar(convertir_tasa_decimal("36,5123456") == Decimal("36.512346"), "Tasa decimal falló.")
    _asegurar(formatear_tasa_moneda("1") == "1.00", "Formato tasa mínimo 2 decimales falló.")

    id_caja = sf.agregar_cuenta("Caja USD", "efectivo", "personal", "USD", "100.00")
    id_banco = sf.agregar_cuenta("Banco USD", "banco", "personal", "USD", "50.00")
    id_neg_usd = sf.agregar_cuenta("Negocio USD", "banco", "negocio", "USD", "200.00")
    id_neg_ves = sf.agregar_cuenta("Negocio VES", "banco", "negocio", "VES", "0.00")

    try:
        sf.eliminar_moneda("VES")
        raise AssertionError("Permitió borrar VES en uso por cuenta.")
    except ValueError:
        pass

    id_cat_ing = sf.agregar_categoria("Ventas", "ingreso", "personal", "operativo", "0.00")
    id_cat_gas_nec = sf.agregar_categoria("Hogar", "gasto", "personal", "necesidad", "200.00", dia_vencimiento=hoy.day)
    id_cat_gas_des = sf.agregar_categoria("Ocio", "gasto", "personal", "deseo", "100.00")
    id_cat_neg_v = sf.agregar_categoria("Facturación", "ingreso", "negocio", "operativo", "0.00")
    id_cat_neg_g = sf.agregar_categoria("Insumos", "gasto", "negocio", "operativo", "300.00")
    id_prod = sf.agregar_articulo("Producto X", "producto", "PX-1", "10.00", "2.00", "5.00", "12.00", "USD", ambito="personal")
    id_mat = sf.agregar_articulo("Tornillo M6", "material", "TM-6", "4.00", "5.00", "1.00", "2.00", "USD", ambito="negocio")
    id_contacto = sf.agregar_contacto("Proveedor Secreto SA", "proveedor", ambito="negocio")

    m_ing = sf.agregar_movimiento(
        hoy_iso, "ingreso", id_caja, "25.10", ambito="personal",
        id_categoria=id_cat_ing, id_articulo_inventario=id_prod, cantidad="2.00", codigo_moneda="USD",
    )
    sf.agregar_movimiento(
        hoy_iso, "gasto", id_caja, "15.00", ambito="personal",
        id_categoria=id_cat_gas_nec, id_articulo_inventario=id_prod, cantidad="3.00", codigo_moneda="USD",
    )
    m_des = sf.agregar_movimiento(
        hoy_iso, "gasto", id_caja, "5.05", ambito="personal",
        id_categoria=id_cat_gas_des, codigo_moneda="USD",
    )
    sf.eliminar_movimiento(m_des)
    sf.agregar_movimiento(
        hoy_iso, "gasto", id_caja, "5.05", ambito="personal",
        id_categoria=id_cat_gas_des, codigo_moneda="USD",
    )
    _asegurar(m_ing > 0, "No creó movimiento de ingreso.")
    inv_prod = [a for a in sf.listar_inventario(clase="producto") if int(a["id"]) == id_prod][0]
    _asegurar(Decimal(str(inv_prod["existencia_actual"])) == Decimal("11.00"), "Ajuste de stock incorrecto.")
    _asegurar(len(sf.listar_inventario(clase="material", solo_bajo_minimo=True)) == 1, "No detectó material bajo mínimo.")

    sf.transferir(hoy_iso, id_caja, id_banco, "20.00", codigo_moneda="USD", ambito="personal")
    sf.transferir(hoy_iso, id_neg_usd, id_neg_ves, "10.00", codigo_moneda="USD", tasa_cambio="45.50", ambito="negocio")
    _asegurar(sf.calcular_saldo_cuenta(id_caja) == Decimal("85.05"), "Saldo Caja USD incorrecto.")
    _asegurar(sf.calcular_saldo_cuenta(id_banco) == Decimal("70.00"), "Saldo Banco USD incorrecto.")
    _asegurar(sf.calcular_saldo_cuenta(id_neg_usd) == Decimal("190.00"), "Saldo Negocio USD incorrecto.")
    _asegurar(sf.calcular_saldo_cuenta(id_neg_ves) == Decimal("455.00"), "Saldo Negocio VES incorrecto.")

    res_per = sf.resumen_mes(hoy.year, hoy.month, "personal")
    _asegurar(res_per["total_principal"]["ingresos"] == Decimal("25.10"), "Ingresos personales inflados.")
    _asegurar(res_per["total_principal"]["gastos"] == Decimal("20.05"), "Gastos personales inflados.")
    _asegurar(res_per["total_principal"]["balance"] == Decimal("5.05"), "Balance personal incorrecto.")

    id_pend = sf.agregar_movimiento(
        hoy_iso, "ingreso", id_neg_usd, "100.00", ambito="negocio", estado_pago="pendiente",
        id_categoria=id_cat_neg_v, id_contacto=id_contacto, id_articulo_inventario=id_mat,
        cantidad="2.00", porcentaje_impuesto="16.00", codigo_moneda="USD", referencia="FAC-900",
    )
    ab1 = sf.registrar_abono_pendiente(id_pend, "30.00", hoy_iso)
    _asegurar(ab1["estado_pago"] == "pendiente" and ab1["saldo_restante"] == Decimal("70.00"), "Abono 1 incorrecto.")
    ab2 = sf.registrar_abono_pendiente(id_pend, "70.00", hoy_iso)
    _asegurar(ab2["estado_pago"] == "pagado" and ab2["liquidado"] is True, "Abono 2 no liquidó.")
    inv_mat = [a for a in sf.listar_inventario(clase="material") if int(a["id"]) == id_mat][0]
    _asegurar(Decimal(str(inv_mat["existencia_actual"])) == Decimal("2.00"), "Stock de material no ajustó 1 sola vez.")

    sf.agregar_movimiento(
        hoy_iso, "gasto", id_neg_usd, "50.00", ambito="negocio",
        id_categoria=id_cat_neg_g, porcentaje_impuesto="16.00", codigo_moneda="USD",
    )
    imp = sf.calcular_balance_impuestos(hoy.year, hoy.month, "negocio")
    _asegurar(imp["impuesto_cobrado"] == Decimal("16.00") and imp["impuesto_pagado"] == Decimal("8.00"), "Impuestos incorrectos.")

    id_meta = sf.agregar_meta("Reserva", "1000.00", (hoy + timedelta(days=90)).isoformat(), id_banco, ambito="personal", monto_acumulado="200.00")
    prog = sf.calcular_progreso_meta(id_meta)
    _asegurar(prog["porcentaje"] == Decimal("20.00") and prog["faltante"] == Decimal("800.00"), "Progreso meta incorrecto.")

    id_d1 = sf.agregar_deuda("Tarjeta cara", "1000.00", "24.00", "50.00", ambito="personal", dia_corte=hoy.day, codigo_moneda="USD")
    sf.agregar_deuda("Crédito bajo", "500.00", "6.00", "50.00", ambito="personal", codigo_moneda="USD")
    tabla = sf.simular_amortizacion(id_d1, "20.00")
    _asegurar(len(tabla) > 0 and tabla[-1]["saldo_restante"] == Decimal("0.00"), "Amortización no liquidó deuda.")
    plan = sf.calcular_plan_deudas(Decimal("100.00"), ambito="personal")
    _asegurar(plan["avalancha"]["intereses"] < plan["pago_minimo"]["intereses"], "Avalancha no ahorró intereses.")
    _asegurar(plan["bola_de_nieve"]["meses"] < plan["pago_minimo"]["meses"], "Bola de nieve no redujo plazo.")

    sf.agregar_deuda("Deuda riesgosa", "10000.00", "36.00", "100.00", ambito="negocio", codigo_moneda="USD")
    plan_neg = sf.calcular_plan_deudas(Decimal("0.00"), ambito="negocio")
    _asegurar(plan_neg["pago_minimo"]["pago_insuficiente"] is True, "No detectó pago mínimo insuficiente.")

    sf.agregar_elemento_patrimonio("Equipo", "activo", "1500.00", ambito="negocio", codigo_moneda="USD", clase="equipo")
    consol = sf.calcular_patrimonio_consolidado("negocio")
    _asegurar(consol["activos_patrimonio"] == Decimal("1500.00"), "Patrimonio consolidado incorrecto.")
    serie = sf.obtener_serie_mensual(6, ambito="negocio", hasta_anio=hoy.year, hasta_mes=hoy.month)
    _asegurar(len(serie) == 6, "Serie mensual no tiene 6 meses.")
    salud = sf.obtener_distribucion_50_30_20(hoy.year, hoy.month, "personal")
    _asegurar(0 <= salud["puntaje_salud"] <= 100, "Puntaje de salud fuera de rango.")
    tablero = sf.obtener_resumen_tablero(hoy.year, hoy.month, "negocio")
    _asegurar(tablero["ingresos"] == Decimal("100.00") and tablero["gastos"] == Decimal("50.00"), "Tablero inconsistente.")

    print("OK [6/9]: contabilidad Decimal, transferencias multimoneda, abonos, impuestos, deudas y tablero.")
    return {"id_caja": id_caja, "id_neg_usd": id_neg_usd}


def _bloque_agenda_y_cuaderno(sa: ServicioAgenda, sf: ServicioFinanzas) -> None:
    hoy = date.today()
    hoy_iso = hoy.isoformat()
    ahora = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
    sf.agregar_categoria("Internet hogar", "gasto", "personal", "necesidad", "45.00", dia_vencimiento=hoy.day)
    sf.agregar_categoria(
        "Hosting nube",
        "gasto",
        "personal",
        "servicios_cloud",
        "120.00",
        dia_vencimiento=1,
        codigo_moneda="VES",
        frecuencia_recurrencia="quincenal",
    )
    sf.agregar_categoria(
        "Mercado semanal",
        "gasto",
        "personal",
        "alimentacion_libre",
        "80.00",
        dia_vencimiento=hoy.isoweekday(),
        codigo_moneda="VES",
        frecuencia_recurrencia="semanal",
    )
    _asegurar(
        "Quincenal" in describir_recurrencia_categoria("quincenal", 1),
        "Descripción quincenal inválida.",
    )
    id_t = sa.agregar_evento("Revisar facturas", hoy_iso, "10:10", tipo_registro="tarea", ambito="negocio")
    sa.agregar_evento("Reunión semanal", hoy_iso, "15:00", hora_fin="16:00", tipo_registro="evento", ambito="negocio")
    sa.agregar_evento("Fecha patria", hoy_iso, tipo_registro="fecha", ambito="personal", es_festivo_regional=True)
    sa.editar_evento(id_t, "Revisar facturas urgentes", hoy_iso, "10:10", ambito="negocio", minutos_aviso=15)

    ind = sa.obtener_indicadores_mes(hoy.year, hoy.month, "negocio")[hoy.day]
    _asegurar(ind.total_tareas == 1 and ind.total_citas == 1 and ind.total_fechas == 1 and ind.tiene_festivo_regional, "Indicadores mensuales erróneos.")
    res_per = sa.obtener_resumen_dia(hoy_iso, ambito="personal")
    _asegurar(any(c.origen == "corte_deuda" for c in res_per.compromisos), "Falta corte de deuda en resumen diario.")
    _asegurar(
        any(c.origen == "pago_fijo" and "Internet hogar" in c.concepto and c.codigo_moneda == "USD" for c in res_per.compromisos),
        "Falta pago fijo no pagado en resumen diario.",
    )
    _asegurar(
        any(c.origen == "pago_fijo" and "Mercado semanal" in c.concepto and c.codigo_moneda == "VES" for c in res_per.compromisos),
        "Falta pago semanal en VES en resumen diario.",
    )
    res_q = sa.obtener_resumen_dia(date(hoy.year, hoy.month, 15).isoformat(), ambito="personal")
    _asegurar(
        any(c.origen == "pago_fijo" and "Hosting nube" in c.concepto and c.codigo_moneda == "VES" for c in res_q.compromisos),
        "Falta pago quincenal el día 15 en VES.",
    )
    _asegurar(
        all("Hogar" != c.concepto.removeprefix("Pago fijo: ") for c in res_per.compromisos if c.origen == "pago_fijo"),
        "Un pago fijo ya pagado este mes no debió proyectarse.",
    )

    alertas = sa.obtener_alertas_pendientes(momento_actual=ahora)
    _asegurar(any(e.id == id_t for e in alertas), "No detectó alerta próxima.")
    sa.marcar_evento_notificado(id_t)
    _asegurar(all(e.id != id_t for e in sa.obtener_alertas_pendientes(momento_actual=ahora)), "Alerta notificada reapareció.")

    sa.guardar_nota_cuaderno(hoy_iso, "personal", "Apunte diario", '[{"puntos":[[1,1],[5,5]]}]')
    nota = sa.obtener_nota_cuaderno(hoy_iso, "personal")
    _asegurar(nota["texto"] == "Apunte diario" and "puntos" in nota["trazos_json"], "Cuaderno no persistió.")

    # Validación de posponer_evento (duración multidía, cambio de hora y reinicio de notificado)
    manana = hoy + timedelta(days=1)
    id_multi = sa.agregar_evento(
        "Viaje trabajo",
        hoy_iso,
        hora_inicio="08:00",
        fecha_fin=manana.isoformat(),
        hora_fin="18:00",
        ambito="personal",
        tipo_registro="evento",
    )
    sa.marcar_evento_notificado(id_multi)
    destino_ev = hoy + timedelta(days=3)
    sa.posponer_evento(id_multi, destino_ev, nueva_hora_inicio="10:30", nueva_hora_fin="20:30")
    ev_pospuesto = next(e for e in sa.listar_eventos(ambito="personal") if e.id == id_multi)
    _asegurar(
        ev_pospuesto.fecha_inicio == destino_ev.isoformat()
        and ev_pospuesto.fecha_fin == (destino_ev + timedelta(days=1)).isoformat()
        and ev_pospuesto.hora_inicio == "10:30"
        and ev_pospuesto.hora_fin == "20:30"
        and ev_pospuesto.notificado is False,
        f"posponer_evento no actualizó correctamente fecha/duración/hora/notificado: {ev_pospuesto}",
    )
    sa.eliminar_evento(id_multi)

    # Validación de acciones sobre compromisos financieros (pago_fijo, corte_deuda y movimiento_pendiente)
    res_hoy_antes = sa.obtener_resumen_dia(hoy_iso, ambito="personal")
    comp_fijo = next(c for c in res_hoy_antes.compromisos if c.origen == "pago_fijo" and "Internet hogar" in c.concepto)
    fecha_destino_comp = (hoy + timedelta(days=2)).isoformat()
    sa.posponer_compromiso_dia(comp_fijo, fecha_destino_comp, fecha_actual=hoy_iso)
    _asegurar(
        all(c.clave_ocurrencia != comp_fijo.clave_ocurrencia for c in sa.obtener_resumen_dia(hoy_iso, ambito="personal").compromisos),
        "El pago fijo pospuesto no desapareció de su fecha original.",
    )
    res_destino_comp = sa.obtener_resumen_dia(fecha_destino_comp, ambito="personal")
    comp_fijo_mov = next((c for c in res_destino_comp.compromisos if c.clave_ocurrencia == comp_fijo.clave_ocurrencia), None)
    _asegurar(comp_fijo_mov is not None, "El pago fijo pospuesto no apareció en su nueva fecha.")
    if (hoy + timedelta(days=2)).month == hoy.month:
        ind_dest = sa.obtener_indicadores_mes(hoy.year, hoy.month, "personal").get((hoy + timedelta(days=2)).day)
        _asegurar(ind_dest is not None and (ind_dest.total_pendientes + ind_dest.total_vencidos) >= 1, "El indicador mensual no reflejó el pago fijo pospuesto.")
    sa.completar_compromiso_dia(comp_fijo_mov, fecha_destino_comp)
    _asegurar(
        all(c.clave_ocurrencia != comp_fijo.clave_ocurrencia for c in sa.obtener_resumen_dia(fecha_destino_comp, ambito="personal").compromisos),
        "El pago fijo marcado como completado siguió proyectándose.",
    )

    comp_deuda = next(c for c in sa.obtener_resumen_dia(hoy_iso, ambito="personal").compromisos if c.origen == "corte_deuda")
    sa.eliminar_compromiso_dia(comp_deuda, fecha_actual=hoy_iso)
    _asegurar(
        all(c.clave_ocurrencia != comp_deuda.clave_ocurrencia for c in sa.obtener_resumen_dia(hoy_iso, ambito="personal").compromisos),
        "El corte de deuda eliminado de la agenda siguió proyectándose.",
    )

    id_cta_pend = int(sf.listar_cuentas(ambito="personal")[0]["id"])
    id_mov_pend = sf.agregar_movimiento(
        fecha=hoy_iso,
        tipo="gasto",
        id_cuenta_origen=id_cta_pend,
        monto="25.00",
        ambito="personal",
        estado_pago="pendiente",
        codigo_moneda="USD",
        descripcion="Recibo prueba hover",
    )
    comp_mov = next(c for c in sa.obtener_resumen_dia(hoy_iso, ambito="personal").compromisos if c.origen == "movimiento_pendiente" and c.id_referencia == id_mov_pend)
    sa.posponer_compromiso_dia(comp_mov, fecha_destino_comp, fecha_actual=hoy_iso)
    _asegurar(
        any(c.id_referencia == id_mov_pend for c in sa.obtener_resumen_dia(fecha_destino_comp, ambito="personal").compromisos),
        "El movimiento pendiente pospuesto no se movió a la nueva fecha.",
    )
    sa.completar_compromiso_dia(comp_mov, fecha_destino_comp)
    _asegurar(
        all(c.id_referencia != id_mov_pend for c in sa.obtener_resumen_dia(fecha_destino_comp, ambito="personal").compromisos),
        "El movimiento pendiente liquidado siguió figurando como pendiente.",
    )
    id_mov_pend_b = sf.agregar_movimiento(
        fecha=hoy_iso,
        tipo="gasto",
        id_cuenta_origen=id_cta_pend,
        monto="12.00",
        ambito="personal",
        estado_pago="pendiente",
        codigo_moneda="USD",
        descripcion="Recibo eliminar hover",
    )
    comp_mov_b = next(c for c in sa.obtener_resumen_dia(hoy_iso, ambito="personal").compromisos if c.origen == "movimiento_pendiente" and c.id_referencia == id_mov_pend_b)
    sa.eliminar_compromiso_dia(comp_mov_b, fecha_actual=hoy_iso)
    _asegurar(
        all(c.id_referencia != id_mov_pend_b for c in sa.obtener_resumen_dia(hoy_iso, ambito="personal").compromisos),
        "El movimiento pendiente eliminado siguió apareciendo.",
    )
    print("OK [7/9]: agenda (tarea/evento/fecha), posposición, acciones de compromisos y cuaderno validados.")


def _bloque_archivos_y_reportes(base_tmp: Path, gb: GestorBaseDatos, sarch: ServicioArchivos, sa: ServicioAgenda, ids: dict[str, int]) -> None:
    hoy = date.today()
    pdf_mov = base_tmp / "movimientos.pdf"
    pdf_fin = base_tmp / "financiero.pdf"
    _asegurar(sarch.exportar_movimientos_pdf(pdf_mov, "negocio") >= 2, "PDF movimientos vacío.")
    sarch.exportar_reporte_financiero_pdf(pdf_fin, hoy.year, hoy.month, "negocio")
    for ruta in (pdf_mov, pdf_fin):
        _asegurar(ruta.read_bytes()[:5] == b"%PDF-" and ruta.stat().st_size > 500, f"PDF inválido: {ruta.name}")

    ruta_csv = base_tmp / "movs_punto_coma.csv"
    sarch.exportar_movimientos_a_csv(ruta_csv, {"ambito": "negocio"})
    dup = sarch.importar_movimientos_desde_csv(ruta_csv)
    _asegurar(dup["importados"] == 0 and dup["duplicados"] >= 2, "Deduplicación SHA-256 CSV (;) falló.")

    ruta_csv_coma = base_tmp / "movs_coma.csv"
    ruta_csv_coma.write_text(f"fecha,tipo,monto,descripcion\n{hoy.isoformat()},gasto,9.99,Té oficina\n", encoding="utf-8")
    imp1 = sarch.importar_movimientos_csv(ruta_csv_coma, ids["id_neg_usd"])
    imp2 = sarch.importar_movimientos_csv(ruta_csv_coma, ids["id_neg_usd"])
    _asegurar(imp1["insertados"] == 1 and imp2["insertados"] == 0 and imp2["omitidos"] == 1, "CSV (,) no deduplicó.")

    # Prove-It F-002: neutralización CSV Formula Injection + round-trip exacto
    id_mov_formula = sarch.servicio_finanzas.agregar_movimiento(
        fecha=hoy.isoformat(),
        tipo="gasto",
        id_cuenta_origen=ids["id_neg_usd"],
        monto="1.25",
        ambito="negocio",
        estado_pago="pagado",
        codigo_moneda="USD",
        descripcion="=CMD|' /C calc'!A0",
        referencia="@SUM(1+1)",
    )
    try:
        ruta_csv_seg = base_tmp / "formula_segura.csv"
        sarch.exportar_movimientos_a_csv(ruta_csv_seg, {"ambito": "negocio"})
        crudo_csv = ruta_csv_seg.read_text(encoding="utf-8")
        _asegurar(
            "'=CMD|' /C calc'!A0" in crudo_csv and "'@SUM(1+1)" in crudo_csv,
            "exportar_movimientos_a_csv no neutralizó prefijos de fórmula CSV.",
        )
        ruta_est_seg = base_tmp / "estado_formula_segura.csv"
        sarch.exportar_estado_cuenta_csv(ruta_est_seg, ids["id_neg_usd"])
        crudo_est = ruta_est_seg.read_text(encoding="utf-8")
        _asegurar(
            "'=CMD|' /C calc'!A0" in crudo_est and "'@SUM(1+1)" in crudo_est,
            "exportar_estado_cuenta_csv no neutralizó prefijos de fórmula CSV.",
        )
        dup_formula = sarch.importar_movimientos_desde_csv(ruta_csv_seg)
        _asegurar(
            dup_formula["importados"] == 0 and dup_formula["duplicados"] >= 1,
            "El round-trip de CSV sanitizado generó duplicados en lugar de deshacer el escape.",
        )
    finally:
        sarch.servicio_finanzas.eliminar_movimiento(id_mov_formula)

    ruta_ics = base_tmp / "agenda.ics"
    exportados = sarch.exportar_agenda_a_ics(ruta_ics)
    _asegurar(exportados == 3, "Cantidad exportada ICS incorrecta.")
    contenido_ics = ruta_ics.read_text(encoding="utf-8")
    _asegurar("X-FDC-TIPO:tarea" in contenido_ics and "VALUE=DATE:" in contenido_ics, "Faltan etiquetas ICS.")
    # Prove-It F-007: DTSTAMP en UTC con sufijo Z (RFC 5545 §3.8.7.2)
    _asegurar(
        re.search(r"DTSTAMP:\d{8}T\d{6}Z", contenido_ics) is not None,
        "DTSTAMP exportado en .ics no cumple formato UTC terminado en 'Z'.",
    )
    dup_ics = sarch.importar_eventos_desde_ics(ruta_ics)
    _asegurar(dup_ics["importados"] == 0 and dup_ics["duplicados"] == 3, "Deduplicación UID ICS falló.")

    # Prove-It F-006: obtener_saldos_cuentas en O(1) consultas SQL sin N+1
    consultas_sql: list[str] = []
    gb._conexion_memoria.set_trace_callback(consultas_sql.append)
    try:
        saldos_lote = sarch.servicio_finanzas.obtener_saldos_cuentas()
    finally:
        gb._conexion_memoria.set_trace_callback(None)
    selects = [q for q in consultas_sql if q.lstrip().upper().startswith("SELECT")]
    _asegurar(
        len(saldos_lote) >= 3 and len(selects) <= 4,
        f"obtener_saldos_cuentas ejecutó demasiadas consultas SELECT ({len(selects)}) para {len(saldos_lote)} cuentas.",
    )
    for item_saldo in saldos_lote:
        _asegurar(
            item_saldo["saldo_actual"] == sarch.servicio_finanzas.calcular_saldo_cuenta(int(item_saldo["id"])),
            f"Saldo en lote difiere de calcular_saldo_cuenta para cuenta {item_saldo['id']}.",
        )

    id_conn = id(gb._conexion_memoria)
    respaldo = base_tmp / "respaldo_servicio.sqlite3"
    sarch.crear_respaldo_bd(respaldo)
    sa.agregar_evento("Registro temporal", hoy.isoformat(), ambito="personal")
    sarch.restaurar_respaldo_bd(respaldo)
    _asegurar(id(gb._conexion_memoria) == id_conn, "ServicioArchivos cerró _conexion_memoria.")
    _asegurar(all(e.titulo != "Registro temporal" for e in sa.listar_eventos()), "No restauró respaldo desde ServicioArchivos.")
    print("OK [8/9]: PDF (QPrinter), CSV (; y , SHA-256), ICS (RFC 5545) y respaldo en caliente validados.")


def _bloque_red_ia_e_ipc(
    base_tmp: Path,
    gb: GestorBaseDatos,
    ajustes: GestorAjustes,
    sf: ServicioFinanzas,
    sa: ServicioAgenda,
) -> None:
    hoy = date.today()
    cuerpos_ia: list[dict[str, object]] = []
    servidor, hilo_servidor, url_base = _iniciar_servidor_local_pruebas(cuerpos_ia, hoy.year)
    try:
        class CompuertaLocal(CompuertaRed):
            def obtener_festivos_regionales(
                self,
                anio: int,
                codigo_pais: str,
                url_base: str = f"{url_base}/PublicHolidays",
                timeout: float = 10.0,
            ) -> list[dict[str, str]]:
                return super().obtener_festivos_regionales(
                    anio, codigo_pais, url_base=url_base, timeout=timeout
                )

        compuerta = CompuertaLocal()
        compuerta.configurar(False, True)
        try:
            compuerta.abrir(f"{url_base}/tasas", timeout=1.0)
            raise AssertionError("Compuerta permitió acceso con permiso apagado.")
        except ErrorRedBloqueada:
            pass
        compuerta.configurar(True, True)
        try:
            compuerta.abrir("file:///etc/passwd", timeout=1.0)
            raise AssertionError("Compuerta permitió esquema file://.")
        except ValueError:
            pass

        # Prove-It F-001: límite de bytes y bloqueo de redirecciones inseguras / bucle
        compuerta.maximo_bytes_respuesta = 1024
        try:
            compuerta.abrir(f"{url_base}/gigante", timeout=2.0)
            raise AssertionError("Compuerta permitió respuesta HTTP superior al límite de bytes.")
        except ValueError:
            pass
        finally:
            compuerta.maximo_bytes_respuesta = 2 * 1024 * 1024

        for ruta_insegura in ("/redir-file", "/redir-linklocal", "/redir-bucle"):
            try:
                compuerta.abrir(f"{url_base}{ruta_insegura}", timeout=2.0)
                raise AssertionError(f"Compuerta permitió redirección insegura: {ruta_insegura}")
            except ValueError:
                pass

        # Prove-It F-004: verificación de os.fsync en escritura atómica de bóveda y ajustes
        llamadas_fsync: list[int] = []
        fsync_real = os.fsync

        def _espiar_fsync(fd: int) -> None:
            llamadas_fsync.append(fd)
            fsync_real(fd)

        with unittest.mock.patch("os.fsync", side_effect=_espiar_fsync):
            gb.guardar_configuracion_segura("prueba_fsync", "ok")
            ajustes.guardar()
        _asegurar(
            len(llamadas_fsync) >= 4,
            f"Se esperaban llamadas os.fsync en bóveda y ajustes (archivo + dir), obtenidas: {len(llamadas_fsync)}",
        )
        gb.eliminar_configuracion_segura("prueba_fsync")

        tasas = compuerta.obtener_tasas_remotas(f"{url_base}/tasas", timeout=2.0)
        _asegurar(tasas["VES"] == Decimal("40.000000"), "Lectura remota de tasas incorrecta.")
        tasas_portal = compuerta.obtener_tasas_portal(
            "bcv_venezuela",
            urls_prueba={
                "global_cripto": f"{url_base}/portal-global",
                "bcv_venezuela": f"{url_base}/portal-bcv",
            },
            timeout=2.0,
        )
        _asegurar(
            tasas_portal["VES"] == Decimal("52.500000")
            and tasas_portal["EUR"] == Decimal("0.900000")
            and tasas_portal["USDT"] == Decimal("1.000000"),
            f"obtener_tasas_portal bcv_venezuela falló: {tasas_portal}",
        )
        # Separación real de URL Fiat y URL Cripto (CoinGecko + Paralelo USDT sin pisar VES oficial)
        tasas_mix_cg = compuerta.obtener_tasas_portal(
            "bcv_venezuela",
            urls_prueba={
                "global_cripto": f"{url_base}/portal-global",
                "bcv_venezuela": f"{url_base}/portal-bcv",
                "personalizado_cripto": f"{url_base}/portal-cripto-cg",
            },
            id_portal_cripto="personalizado",
            url_cripto_personalizada=f"{url_base}/portal-cripto-cg",
            timeout=2.0,
        )
        _asegurar(
            tasas_mix_cg["VES"] == Decimal("52.500000")
            and tasas_mix_cg["BTC"] == Decimal("0.000010")
            and tasas_mix_cg["ETH"] == Decimal("0.000400"),
            f"Combinación Fiat + CoinGecko falló: {tasas_mix_cg}",
        )
        tasas_mix_par = compuerta.obtener_tasas_portal(
            "bcv_venezuela",
            urls_prueba={
                "global_cripto": f"{url_base}/portal-global",
                "bcv_venezuela": f"{url_base}/portal-bcv",
                "usdt_venezuela": f"{url_base}/portal-paralelo-ve",
            },
            id_portal_cripto="usdt_venezuela",
            timeout=2.0,
        )
        _asegurar(
            tasas_mix_par["VES"] == Decimal("52.500000")
            and tasas_mix_par["USDT"] == Decimal("0.807692"),
            f"Cálculo USDT paralelo sin pisar VES oficial falló: {tasas_mix_par}",
        )
        actualizadas = sf.actualizar_tasas_monedas(tasas, tasas_relativas_a_principal=True)
        _asegurar(actualizadas >= 2, "No actualizó tasas de monedas.")
        festivos_sync = sa.sincronizar_festivos_regionales(hoy.year, "VE", compuerta_red=compuerta)
        _asegurar(festivos_sync == 1, "No sincronizó festivo regional local.")
        _asegurar(isinstance(detectar_territorio_sistema(), str), "Territorio inválido.")

        sia = ServicioIA(compuerta)
        ConfiguracionIA.guardar_clave_api_en_boveda(gb, "clave-api-boveda-999")
        cfg = ConfiguracionIA.desde_entorno(ajustes, gb)
        _asegurar(cfg.clave_api == "clave-api-boveda-999", "No recuperó clave API desde bóveda.")
        for fn in (
            lambda: sia.solicitar_analisis_financiero(cfg, sf, hoy.year, hoy.month, "personal", "Hola"),
            lambda: sia.proponer_acciones_agenda(cfg, "Crear tarea", "personal"),
            lambda: sia.preparar_notificacion_sistema(cfg, "Aviso", "Detalle"),
        ):
            try:
                fn()
                raise AssertionError("Interruptor IA apagado no bloqueó la operación.")
            except ErrorPermisoIA:
                pass

        cfg.url = f"{url_base}/ia/analisis"
        cfg.modelo = "modelo-local"
        cfg.permitir_analisis = True
        respuesta_ia = sia.solicitar_analisis_financiero(cfg, sf, hoy.year, hoy.month, "personal", "¿Cómo voy?")
        _asegurar("positivo" in respuesta_ia.lower(), "Respuesta IA de análisis inesperada.")
        texto_enviado = json.dumps(cuerpos_ia[-1]["carga"], ensure_ascii=False)
        for prohibido in ("clave-api-boveda-999", "Proveedor Secreto SA", "FAC-900", str(base_tmp)):
            _asegurar(prohibido not in texto_enviado, f"Fuga hacia IA detectada: {prohibido}")

        cfg.url = f"{url_base}/ia/agenda"
        cfg.permitir_agenda = True
        acciones = sia.proponer_acciones_agenda(cfg, "Crea tarea de cierre", "negocio", hoy.isoformat())
        creados = sia.aplicar_acciones_agenda(cfg, sa, acciones, "negocio")
        _asegurar(len(creados) == 1, "No aplicó acción validada de agenda IA.")
        try:
            sia.validar_acciones_agenda_json(
                '{"acciones":[{"accion":"crear","sql":"DROP TABLE monedas","titulo":"x","fecha_inicio":"2026-01-01"}]}',
                "personal",
            )
            raise AssertionError("No rechazó payload JSON con clave SQL.")
        except ErrorEsquemaIA:
            pass

        cfg.permitir_notificaciones = True
        aviso = sia.preparar_notificacion_sistema(cfg, "Recordatorio", "Revisar cierre")
        _asegurar(aviso["titulo"] == "Recordatorio", "Notificación IA inválida.")
    finally:
        servidor.shutdown()
        servidor.server_close()
        hilo_servidor.join(timeout=2)

    app = QGuiApplication.instance() or QGuiApplication([])
    nombre_sock = f"fdc-skema-gate-{os.getpid()}.sock"
    ruta_sock = obtener_ruta_socket_ipc(nombre_sock)
    ruta_sock.unlink(missing_ok=True)
    atajos = GestorAtajos(nombre_servidor=nombre_sock)
    recibidos: list[str] = []
    atajos.agenda_solicitada.connect(lambda: recibidos.append(COMANDO_ALTERNAR_AGENDA))
    atajos.repliegue_solicitado.connect(lambda: recibidos.append(COMANDO_PLEGAR_AGENDA))
    atajos.bloqueo_solicitado.connect(lambda: recibidos.append(COMANDO_BLOQUEAR_BOVEDA))
    _asegurar(atajos.iniciar_servidor_ipc(), "No inició servidor IPC.")
    _asegurar(stat.S_IMODE(ruta_sock.stat().st_mode) == 0o600, "Socket IPC sin permisos 0600.")
    for comando in (COMANDO_ALTERNAR_AGENDA, COMANDO_PLEGAR_AGENDA, COMANDO_BLOQUEAR_BOVEDA):
        _asegurar(GestorAtajos.enviar_comando_a_instancia_activa(comando, nombre_sock), f"Falló envío IPC {comando}.")
        for _ in range(10):
            app.processEvents()
    _asegurar(recibidos == [COMANDO_ALTERNAR_AGENDA, COMANDO_PLEGAR_AGENDA, COMANDO_BLOQUEAR_BOVEDA], "Comandos IPC incompletos.")
    atajos.registrar_atajo_global_portal("Ctrl+Alt+A")
    ruta_sock.unlink(missing_ok=True)
    print("OK [9/9]: CompuertaRed (HTTP local), ServicioIA (3 interruptores + esquema) e IPC 0600 validados.")


def _bloque_actualizacion_estados_cuenta_y_perfiles(base_tmp: Path) -> None:
    # 1. Actualización sin pérdida desde esquema v0.1.0 (sin conciliado ni version_esquema)
    dir_leg = base_tmp / "migracion_v010"
    dir_leg.mkdir(parents=True, exist_ok=True)
    ruta_leg = dir_leg / "usuario_v010.sqlite3"
    conexion = sqlite3.connect(ruta_leg)
    try:
        conexion.executescript(
            """
            CREATE TABLE monedas (
                codigo TEXT PRIMARY KEY,
                nombre TEXT NOT NULL,
                simbolo TEXT NOT NULL,
                tasa_referencia TEXT NOT NULL DEFAULT '1.00',
                es_principal INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE cuentas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL UNIQUE,
                tipo TEXT NOT NULL,
                ambito TEXT NOT NULL DEFAULT 'personal',
                codigo_moneda TEXT NOT NULL DEFAULT 'USD',
                saldo_inicial TEXT NOT NULL DEFAULT '0.00',
                activa INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE categorias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                flujo TEXT NOT NULL,
                ambito TEXT NOT NULL DEFAULT 'personal',
                grupo_presupuesto TEXT NOT NULL DEFAULT 'necesidad',
                presupuesto_mensual TEXT NOT NULL DEFAULT '0.00',
                dia_vencimiento INTEGER,
                UNIQUE(nombre, ambito, flujo)
            );
            CREATE TABLE movimientos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT NOT NULL,
                tipo TEXT NOT NULL,
                ambito TEXT NOT NULL DEFAULT 'personal',
                estado_pago TEXT NOT NULL DEFAULT 'pagado',
                id_categoria INTEGER,
                id_cuenta_origen INTEGER NOT NULL,
                id_cuenta_destino INTEGER,
                id_contacto INTEGER,
                id_articulo_inventario INTEGER,
                cantidad TEXT NOT NULL DEFAULT '1.00',
                monto TEXT NOT NULL DEFAULT '0.00',
                porcentaje_impuesto TEXT NOT NULL DEFAULT '0.00',
                codigo_moneda TEXT NOT NULL DEFAULT 'USD',
                tasa_cambio TEXT NOT NULL DEFAULT '1.00',
                cuota_actual INTEGER,
                cuotas_totales INTEGER,
                descripcion TEXT DEFAULT '',
                etiqueta TEXT DEFAULT '',
                huella_importacion TEXT UNIQUE
            );
            INSERT INTO monedas VALUES ('USD', 'Dólar', '$', '1.00', 1);
            INSERT INTO cuentas (nombre, tipo, ambito, codigo_moneda, saldo_inicial, activa)
                VALUES ('Banco Legacy', 'banco', 'personal', 'USD', '1000.00', 1);
            INSERT INTO categorias (nombre, flujo, ambito, grupo_presupuesto, presupuesto_mensual)
                VALUES ('Ventas Legacy', 'ingreso', 'personal', 'operativo', '0.00');
            INSERT INTO movimientos (fecha, tipo, ambito, estado_pago, id_categoria, id_cuenta_origen, monto, codigo_moneda, descripcion)
                VALUES ('2026-11-15', 'ingreso', 'personal', 'pagado', 1, 1, '500.00', 'USD', 'Ingreso previo');
            """
        )
        conexion.commit()
    finally:
        conexion.close()

    bd_leg = GestorBaseDatos(ruta_leg, dir_leg / "usuario_v010.boveda")
    bd_leg.inicializar_esquema()
    respaldos_act = list((dir_leg / "respaldos_actualizacion").glob("respaldo_previo_*.sqlite3"))
    _asegurar(bool(respaldos_act), "No se creó el respaldo automático previo a la migración de versión.")
    sf_leg = ServicioFinanzas(bd_leg)
    sa_leg = ServicioAgenda(bd_leg)
    sarch_leg = ServicioArchivos(bd_leg, sf_leg, sa_leg)

    id_cta = int(sf_leg.listar_cuentas(ambito="personal")[0]["id"])
    _asegurar(
        sf_leg.calcular_saldo_cuenta(id_cta) == Decimal("1500.00"),
        "La migración desde v0.1.0 alteró el saldo existente del usuario.",
    )

    # 2. Estado de cuenta cronológico, conciliación y ajuste
    hoy = date.today().isoformat()
    id_mov_gasto = sf_leg.agregar_movimiento(
        fecha=hoy,
        tipo="gasto",
        id_cuenta_origen=id_cta,
        monto="200.00",
        ambito="personal",
        estado_pago="pagado",
        codigo_moneda="USD",
        descripcion="Compra oficina",
    )
    estado = sf_leg.obtener_estado_cuenta(id_cta, desde=f"{hoy[:7]}-01", hasta=f"{hoy[:7]}-31")
    _asegurar(estado["saldo_apertura"] == Decimal("1500.00"), f"Saldo apertura incorrecto: {estado['saldo_apertura']}")
    _asegurar(estado["total_egresos"] == Decimal("200.00"), f"Total egresos incorrecto: {estado['total_egresos']}")
    _asegurar(
        estado["saldo_final"] == sf_leg.calcular_saldo_cuenta(id_cta) == Decimal("1300.00"),
        "El saldo corrido final no coincide con calcular_saldo_cuenta.",
    )
    sf_leg.cambiar_conciliacion_movimiento(id_mov_gasto, True)
    estado_post_c = sf_leg.obtener_estado_cuenta(id_cta)
    _asegurar(
        estado_post_c["cantidad_conciliados"] == 1 and estado_post_c["cantidad_sin_conciliar"] == 1,
        f"Conteo de conciliación inesperado: {estado_post_c}",
    )
    ids_pend = [int(l["id"]) for l in estado_post_c["lineas"] if not l["conciliado"]]
    sf_leg.conciliar_movimientos_lote(ids_pend, True)
    estado_cuadrado = sf_leg.obtener_estado_cuenta(id_cta)
    _asegurar(
        estado_cuadrado["saldo_conciliado"] == Decimal("1300.00"),
        "Al conciliar en lote el saldo conciliado debe igualar el saldo final.",
    )
    id_aj = sf_leg.registrar_ajuste_conciliacion(id_cta, "-10.00")
    _asegurar(
        id_aj is not None and sf_leg.calcular_saldo_cuenta(id_cta) == Decimal("1290.00"),
        "El ajuste de conciliación no actualizó el saldo correctamente.",
    )

    # 3. Plantilla CSV, importación flexible a una cuenta, exportación CSV y PDF con imagen de perfil
    ruta_plantilla = dir_leg / "plantilla.csv"
    sarch_leg.generar_plantilla_csv_cuenta(ruta_plantilla, id_cuenta=id_cta)
    _asegurar(
        ruta_plantilla.exists() and "fecha;tipo;monto" in ruta_plantilla.read_text(encoding="utf-8"),
        "La plantilla CSV no tiene el encabezado esperado.",
    )
    ruta_extracto = dir_leg / "extracto.csv"
    ruta_extracto.write_text(
        "fecha;descripcion;monto;categoria;referencia;conciliado\n"
        f"{hoy};Pago cliente ABC;300,00;Consultoria Libre;EXT-01;si\n"
        f"26/12/2026;Comision bancaria;-15,50;Comisiones Banco;EXT-02;no\n",
        encoding="utf-8",
    )
    res_imp = sarch_leg.importar_movimientos_desde_csv(
        ruta_extracto,
        id_cuenta_por_defecto=id_cta,
        forzar_cuenta_destino=True,
        crear_categorias_faltantes=True,
    )
    _asegurar(
        res_imp["importados"] == 2 and res_imp["omitidos"] == 0,
        f"Falló la importación CSV a cuenta individual: {res_imp}",
    )
    _asegurar(
        sf_leg.calcular_saldo_cuenta(id_cta) == Decimal("1574.50"),
        f"Saldo tras importación CSV inesperado: {sf_leg.calcular_saldo_cuenta(id_cta)}",
    )
    # Verificar consolidación del tablero y saldos en una moneda base distinta (ej. VES)
    res_ves = sf_leg.obtener_resumen_tablero(
        date.today().year,
        date.today().month,
        "personal",
        codigo_moneda_base="VES",
        cache_tasas_usd={"USD": "1.00", "VES": "50.00"},
    )
    saldos_ves = sf_leg.obtener_saldos_cuentas(
        "personal",
        codigo_moneda_base="VES",
        cache_tasas_usd={"USD": "1.00", "VES": "50.00"},
    )
    _asegurar(
        res_ves["moneda_principal"] == "VES"
        and res_ves["simbolo_principal"] == "Bs."
        and res_ves["liquidez_cuentas"] == Decimal("78725.00")
        and saldos_ves[0]["saldo_en_principal"] == Decimal("78725.00")
        and "saldo_inicial_en_principal" in saldos_ves[0],
        f"Conversión del tablero/saldos a VES inesperada: {res_ves['liquidez_cuentas']} / {saldos_ves[0]}",
    )
    ruta_exp_csv = dir_leg / "estado_cuenta.csv"
    filas_exp = sarch_leg.exportar_estado_cuenta_csv(ruta_exp_csv, id_cta)
    _asegurar(
        filas_exp == 5 and "saldo_corrido" in ruta_exp_csv.read_text(encoding="utf-8"),
        "La exportación CSV del estado de cuenta falló.",
    )

    ruta_avatar = dir_leg / "avatar.png"
    img = QImage(64, 64, QImage.Format.Format_ARGB32)
    img.fill(QColor("#0284C7"))
    _asegurar(img.save(str(ruta_avatar), "PNG"), "No se pudo crear PNG temporal de prueba.")
    ruta_pdf_ec = dir_leg / "estado_cuenta.pdf"
    sarch_leg.exportar_estado_cuenta_pdf(
        ruta_pdf_ec,
        id_cta,
        decimales=2,
        datos_perfil={
            "ambito": "personal",
            "etiqueta_ambito": "Personal",
            "nombre": "Ana Pérez",
            "identificacion": "V-12345678",
            "contacto": "ana@ejemplo.local",
            "ruta_imagen": str(ruta_avatar),
        },
    )
    _asegurar(
        ruta_pdf_ec.exists() and ruta_pdf_ec.read_bytes()[:5] == b"%PDF-",
        "El PDF de estado de cuenta con imagen de perfil no es válido.",
    )

    # 4. Migración posterior a bóveda cifrada conservando todos los movimientos y conciliaciones
    bd_leg.migrar_a_boveda("ClaveMigracion#2026")
    bd_leg.desbloquear_boveda("ClaveMigracion#2026")
    try:
        _asegurar(
            sf_leg.calcular_saldo_cuenta(id_cta) == Decimal("1574.50"),
            "Tras migrar a bóveda cifrada no se conservó el saldo exacto.",
        )
    finally:
        bd_leg.bloquear_boveda()
    print("OK [10/10]: Actualización v0.1.0 sin pérdida, estado de cuenta, conciliación, CSV y PDF con perfil.")


def main() -> None:
    base_tmp = Path(tempfile.mkdtemp(prefix="fdc_skema_prueba_nucleo_"))

    entorno_previo = {
        clave: os.environ.get(clave)
        for clave in (
            "XDG_DATA_HOME",
            "XDG_CONFIG_HOME",
            "XDG_RUNTIME_DIR",
            "DBUS_SESSION_BUS_ADDRESS",
            "XDG_SESSION_TYPE",
        )
    }
    os.environ["XDG_DATA_HOME"] = str(base_tmp / "datos")
    os.environ["XDG_CONFIG_HOME"] = str(base_tmp / "config")
    os.environ["XDG_RUNTIME_DIR"] = str(base_tmp / "runtime")
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = ""
    (base_tmp / "runtime").mkdir(parents=True, exist_ok=True, mode=0o700)

    gestor_bd: GestorBaseDatos | None = None
    try:
        _bloque_auditoria_estatica()
        ajustes = _bloque_rutas_y_ajustes(base_tmp)
        gestor_bd, _contrasena = _bloque_boveda_anti_wal(base_tmp)
        _bloque_totp(gestor_bd)
        sf = ServicioFinanzas(gestor_bd)
        sa = ServicioAgenda(gestor_bd)
        sarch = ServicioArchivos(gestor_bd, sf, sa)
        _bloque_monedas_libres(base_tmp, sf)
        ids = _bloque_finanzas_decimal(sf)
        _bloque_agenda_y_cuaderno(sa, sf)
        _bloque_archivos_y_reportes(base_tmp, gestor_bd, sarch, sa, ids)
        _bloque_red_ia_e_ipc(base_tmp, gestor_bd, ajustes, sf, sa)
        _bloque_actualizacion_estados_cuenta_y_perfiles(base_tmp)
        # Verificar purga segura con respaldo previo cifrado conservando 2FA TOTP
        secreto_purga = generar_secreto_totp()
        gestor_bd.activar_totp(secreto_purga)
        ruta_respaldo_purga = gestor_bd.purgar_datos_operativos(
            conservar_monedas=False,
            crear_respaldo_previo=True,
        )
        _asegurar(
            ruta_respaldo_purga is not None
            and ruta_respaldo_purga.exists()
            and ruta_respaldo_purga.suffix == ".boveda",
            "purgar_datos_operativos() no creó el respaldo .boveda previo.",
        )
        estado_post = gestor_bd.resumen_estado_tablas()
        for tabla_op in (
            "cuentas",
            "categorias",
            "contactos",
            "inventario",
            "movimientos",
            "metas_ahorro",
            "deudas",
            "elementos_patrimonio",
            "eventos_agenda",
            "notas_cuaderno",
        ):
            _asegurar(estado_post[tabla_op] == 0, f"La tabla {tabla_op} no quedó vacía tras purgar.")
        _asegurar(estado_post["monedas"] == 3, "Debieron restablecerse las 3 monedas base.")
        _asegurar(gestor_bd.totp_habilitado() is True, "La purga no conservó 2FA TOTP.")
        gestor_bd.bloquear_boveda()
        gestor_bd = None
        print("OK: compuerta Hito 4 completada al 100 % en /tmp.")
    finally:
        if gestor_bd is not None:
            gestor_bd.bloquear_boveda()
        for clave, valor in entorno_previo.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor
        if base_tmp.exists():
            shutil.rmtree(base_tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
