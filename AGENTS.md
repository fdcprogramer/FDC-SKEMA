# AGENTS.md — Reglas Maestras de FDC-SKEMA

Este archivo ancla de forma permanente las reglas de arquitectura, seguridad y calidad de **FDC-SKEMA**, desarrollado por **FDC Electronics Software** (`fdcprogramer`) bajo licencia **GNU GPLv3**, para **Linux (Kubuntu 26.04.1 / KDE Plasma 6 en Wayland y X11)** con **Python 3.13+** y **PySide6 (Qt 6)**.

Todo cambio futuro debe respetar estrictamente estas reglas sin excepción.

---

## 1. Nomenclatura 100 % en español natural

- Todos los paquetes (`nucleo`, `interfaz`, `interfaz/componentes`, `interfaz/vistas`, `pruebas`), archivos `.py`, clases, métodos, funciones, parámetros, variables, señales Qt, tablas SQL, columnas y textos visibles deben estar en español natural.
- Prohibido usar anglicismos, *spanglish*, nombres genéricos de plantillas o referencias a terceros.
- **Únicas excepciones técnicas permitidas:**
  - Palabras reservadas de Python y SQL.
  - Variables de entorno estándar de Linux (`XDG_DATA_HOME`, `XDG_CONFIG_HOME`, `XDG_RUNTIME_DIR`).
  - El punto de entrada `main()` declarado en `pyproject.toml`.
  - Métodos virtuales C++ de Qt 6 (`paintEvent`, `resizeEvent`, `moveEvent`, `closeEvent`, `changeEvent`, `keyPressEvent`, `mousePressEvent`, `mouseMoveEvent`, `mouseReleaseEvent`, `tabletEvent`, `eventFilter`).

---

## 2. Dependencias estrictamente controladas

- Dependencias permitidas **exclusivamente**: `PySide6` (`QtWidgets`, `QtCore`, `QtGui`, `QtDBus`, `QtNetwork`, `QtPrintSupport`), `cryptography` y `segno`, además de la biblioteca estándar de Python 3.13.
- **Prohibido** instalar cualquier otro paquete externo —ni siquiera en dependencias de desarrollo— (`Pillow`, `argon2-cffi`, `pynput`, `keyboard`, `matplotlib`, `requests`, `pandas`, `sqlalchemy`, `pytest`, `ruff`, etc.).

---

## 3. Monedas 100 % libres definidas por el usuario

- **Prohibido** restringir la aplicación a listas cerradas o *hardcodeadas* de divisas en selectores o servicios.
- En una base nueva solo se siembran las 3 divisas iniciales de referencia (`USD`, `VES`, `USDT`) cuando la tabla `monedas` está vacía.
- El usuario puede crear, editar, marcar como principal o eliminar **cualquier moneda** libremente (`codigo`, `nombre`, `simbolo`, `tasa_referencia`, `es_principal`), siempre que no esté referenciada por registros existentes.
- Todos los selectores de divisa (Configuración *Personal*/*Negocio*, movimientos, cuentas, inventario, deudas, patrimonio y metas) se pueblan dinámicamente desde la tabla `monedas`, y todo formateo monetario utiliza el `simbolo` definido por el usuario.

---

## 4. Precisión monetaria absoluta (`Decimal`)

- **Prohibido** usar `float` o `CAST(... AS REAL)` en SQL para dinero, tasas de cambio, impuestos, descuentos, presupuestos o existencias.
- Los valores decimales se almacenan en SQLite como `TEXT` formateado a `'0.00'` y se calculan siempre en Python con `Decimal` y redondeo `ROUND_HALF_UP`.
- **Transferencias limpias:** Una `transferencia` pagada resta `monto` en `id_cuenta_origen` y acredita `monto * tasa_cambio` (cuantizado a `0.01`) en `id_cuenta_destino` cuando las cuentas difieren en moneda (o `monto` si comparten moneda). Las transferencias internas nunca inflan ingresos ni gastos del periodo.

---

## 5. Estándar Qt 6, Temas Vivos y Divisiones Internas Redimensionables (`QSplitter`)

- Usar únicamente enumeraciones Qt 6 completamente calificadas (`Qt.AlignmentFlag.AlignCenter`, `QPalette.ColorRole.Accent`, `QFrame.Shape.NoFrame`, `QHeaderView.ResizeMode.Stretch`, `QAbstractItemView.SelectionBehavior.SelectRows`, `QAbstractItemView.EditTrigger.NoEditTriggers`, `Qt.ShortcutContext.WindowShortcut`). Prohibida sintaxis heredada de PyQt5.
- Establecer obligatoriamente `aplicacion.setQuitOnLastWindowClosed(False)` en `main()`; solo la acción explícita `"Salir"` cierra el proceso residente.
- **5 modos de apariencia:** `'sistema'` (predeterminado, leyendo en vivo `QApplication.palette()`, `QPalette.ColorRole.Accent` con respaldo a `Highlight`, suscrito a `colorSchemeChanged` y `ApplicationPaletteChange`), `'claro'`, `'oscuro'`, `'alto_contraste'` y `'personalizado'`. El widget flotante soporta acabado translúcido tipo cristal con borde fino de `1px`.
- **Paneles y divisiones internas libremente redimensionables (`QSplitter`):**
  - Todos los paneles compuestos (zona izquierda vs. derecha de `VentanaEspacioTrabajo`, calendario navegador vs. `LienzoCuaderno`, editor de notas vs. superficie de dibujo en `LienzoCuaderno`, calendario vs. itinerario lateral en `WidgetCalendarioEscritorio` y subpaneles compuestos de las vistas) deben usar `QSplitter` arrastrables por el usuario.
  - Configurar `setChildrenCollapsible(False)` y evitar `setFixedHeight`/`setFixedWidth` rígidos que impidan arrastrar las divisiones internas.
  - Persistir las proporciones/tamaños de los divisores en `ajustes.json` para restaurar la disposición elegida por el usuario.
  - **Excepción geométrica del widget flotante:** Al desplegar lateralmente el itinerario horario dentro de `WidgetCalendarioEscritorio`, se amplía únicamente `width()` conservando intacto el `height()` actual del widget y recorriendo las horas mediante `QScrollArea`.

---

## 6. Seguridad Modo Búnker y Regla Crítica Anti-WAL en RAM

- Al arrancar el proceso en Linux, aplicar `os.umask(0o077)` (permisos `0600`) y `ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)` (`PR_SET_DUMPABLE = 0`).
- **Cifrado de bóveda:** Derivar clave de 256 bits con `Argon2id(salt=sal_16_bytes, length=32, iterations=3, lanes=4, memory_cost=64 * 1024)` (`memory_cost` en KiB = 64 MiB) y cifrar con `AESGCM` + `nonce` aleatorio de 12 bytes.
- **Regla anti-WAL antes de `deserialize()`:** SQLite prohíbe usar bases marcadas en modo `WAL` con `deserialize()` (`SQLITE_CANTOPEN`).
  1. Antes de migrar `fdc_skema.sqlite3` a `fdc_skema.boveda` (o restaurar un respaldo en bóveda), ejecutar `PRAGMA wal_checkpoint(TRUNCATE);` y `PRAGMA journal_mode = DELETE;`, verificar que los bytes `18` y `19` del encabezado SQLite sean `1` (nunca `2`) y luego eliminar `.sqlite3`, `-wal` y `-shm` planos.
  2. Con bóveda desbloqueada, `GestorBaseDatos` mantiene **una única conexión persistente en RAM** (`self._conexion_memoria = sqlite3.connect(":memory:")`) configurada con `PRAGMA foreign_keys = ON; PRAGMA journal_mode = MEMORY; PRAGMA temp_store = MEMORY;`. Nunca abrir conexiones `:memory:` sueltas por consulta ni activar `WAL` en RAM.
  3. Tras cada escritura confirmada, serializar con `self._conexion_memoria.serialize()`, cifrar con `AESGCM` y escribir atómicamente (archivo temporal `0600` + `os.replace`) en `fdc_skema.boveda`. Nunca cerrar `_conexion_memoria` al crear respaldos o restaurar.
  4. Al bloquear (manual o por inactividad), cerrar `_conexion_memoria`, limpiarla a `None`, borrar la clave en memoria y cerrar `CompuertaRed`, IA y notificaciones.
- **2FA TOTP (RFC 6238):** Secreto Base32 de 160 bits almacenado en `configuracion_segura` dentro de SQLite cifrado; QR PNG generado en memoria pura con `segno` + `io.BytesIO` + `QPixmap.loadFromData(..., "PNG")` (sin Pillow).
- **Compuerta de red e IA:** Toda salida HTTP pasa exclusivamente por `CompuertaRed` (bloqueada si `permiso_internet = False` o la bóveda está bloqueada). La integración IA está gobernada por 3 interruptores independientes apagados por defecto (`permiso_ia_analisis`, `permiso_ia_agenda`, `permiso_ia_notificaciones`).

---

## 7. Cero código de relleno y Política de Verificación

- **Prohibido** dejar `TODO`, `FIXME`, `pass` vacíos, `NotImplementedError`, diálogos de "En construcción", gráficos estáticos simulados o cuentas/categorías ficticias sembradas a la fuerza.
- No avanzar de la capa de núcleo a la interfaz gráfica sin pasar antes al 100 % las pruebas de núcleo y bóveda en `/tmp`.
- Antes de cerrar cualquier hito o entrega final deben pasar sin errores:
  1. `uv run python -m compileall -q src`
  2. `QT_QPA_PLATFORM=offscreen uv run python src/fdc_skema/pruebas/prueba_nucleo_boveda.py`
  3. `QT_QPA_PLATFORM=offscreen uv run python src/fdc_skema/pruebas/prueba_ui_offscreen.py`
