# Arquitectura Técnica y Empaquetado — FDC-SKEMA

Documento de referencia para desarrolladores y mantenedores de **FDC-SKEMA** (`FDC Electronics Software`, licencia **GNU GPLv3**).

---

## 1. Principios de arquitectura y reglas maestras

Las reglas permanentes viven en [AGENTS.md](../AGENTS.md):
- **Nomenclatura 100 % en español natural** (paquetes, módulos, clases, métodos, variables, señales Qt, SQL y textos visibles; excepciones: palabras reservadas Python/SQL, `XDG_*`, `main()` y métodos virtuales C++ de Qt 6).
- **Dependencias estrictamente controladas:** únicamente `PySide6`, `cryptography` y `segno`, más la biblioteca estándar de Python 3.13.
- **Monedas 100 % libres:** tabla `monedas` editable; siembra única de `USD`, `VES` y `USDT` en base vacía.
- **Precisión monetaria absoluta (`Decimal`):** almacenamiento `TEXT` `'0.00'`, redondeo `ROUND_HALF_UP`, cero `float`, cero `eval()`, cero `CAST(... AS REAL)`.
- **Estándar Qt 6 estricto:** enumeraciones completamente calificadas, `setQuitOnLastWindowClosed(False)` y `QSplitter` arrastrables con `setChildrenCollapsible(False)` persistidos en `ajustes.json`.

---

## 2. Inventario de módulos (`src/fdc_skema/`)

### Punto de entrada
- **`__init__.py`:** endurecimiento del proceso Linux (`umask 0077`, `PR_SET_DUMPABLE = 0`), opciones CLI/IPC, instancia única estricta, icono vectorial multi-resolución, creación de `~/.local/share/applications/com.fdcautos.skema.desktop`, sincronización de autoinicio (`~/.config/autostart/com.fdcautos.skema.desktop`), bandeja del sistema, alertas periódicas (30 s), bloqueo por inactividad y exclusividad visual entre `WidgetCalendarioEscritorio` y `VentanaEspacioTrabajo`.
- **`__main__.py`:** punto de entrada para `python -m fdc_skema`.

### Capa de núcleo (`nucleo/`)
| Archivo | Responsabilidad |
|---|---|
| `rutas_sistema.py` | Rutas XDG privadas (`0700`), base SQLite, bóveda, `ajustes.json`, `.desktop`, `autostart` y socket IPC. |
| `ajustes_sistema.py` | `GestorAjustes` con escritura atómica (`0600`), divisores `QSplitter`, presencia, `inicio_automatico`, atajos, temas, red e IA. |
| `seguridad_boveda.py` | `PR_SET_DUMPABLE = 0`, `Argon2id` (`memory_cost=65536` KiB, `iterations=3`, `lanes=4`), `AES-256-GCM` (`nonce` 12 bytes), TOTP RFC 6238 y QR PNG en memoria (`segno`). |
| `base_datos.py` | `GestorBaseDatos` (disco o única conexión `:memory:` serializable anti-WAL), migraciones, utilidades `Decimal` y creación del esquema SQLite. |
| `compuerta_red.py` | Única puerta de salida HTTP/HTTPS (bloqueada si `permiso_internet=False` o bóveda bloqueada), tasas de cambio remotas y festivos regionales. |
| `gestor_atajos.py` | Servidor/cliente IPC (`QLocalServer`/`QLocalSocket` `0600`), registro nativo KDE `org.kde.kglobalaccel` vía `gdbus` (firma exacta `asaiu`, incluyendo fila superior + NumPad) y respaldo `xdg-desktop-portal`. |
| `servicio_finanzas.py` | Monedas libres, cuentas, categorías, movimientos, transferencias multimoneda, abonos parciales, contactos, inventario dual atómico, metas, deudas (3 estrategias), evaluador bancario `DTI`/`DSCR` y tablero. |
| `servicio_agenda.py` | Tareas, eventos, fechas regionales, cruces con pagos fijos/pendientes, indicadores mensuales, alertas y notas diarias. |
| `servicio_archivos.py` | Exportación PDF (`QTextDocument` + `QPrinter`), importación/exportación CSV con deduplicación `SHA-256`, ICS (RFC 5545) y respaldos transaccionales en caliente. |
| `servicio_ia.py` | Motor IA aislado con 3 interruptores apagados por defecto (`analisis`, `agenda` JSON estricto, `notificaciones`) y clave API guardada únicamente en la bóveda cifrada. |

### Capa de interfaz (`interfaz/`)
| Archivo | Responsabilidad |
|---|---|
| `temas.py` | 5 modos (`sistema`, `claro`, `oscuro`, `alto_contraste`, `personalizado`), lectura en vivo de KDE/Kvantum, QSS cristal translúcido, estilos `:focus` y casillas `QCheckBox` con marca SVG en `$XDG_RUNTIME_DIR`. |
| `dialogo_desbloqueo.py` | Creación/desbloqueo de bóveda cifrada, segundo paso 2FA TOTP con re-bloqueo si se cancela y opción segura «Iniciar base nueva…». |
| `dialogo_configuracion.py` | Centro de configuración en 6 secciones (`General`, `Personal`, `Negocio`, `Apariencia`, `Integración`, `Seguridad`). |
| `widget_calendario.py` | Widget flotante translúcido, `Días \| Meses \| Años`, itinerario lateral de altura fija, reencuadre inteligente KWin Wayland, redimensionado en 4 bordes/esquinas, navegación 100 % por teclado y detector `detectar_atajo_ambito_teclado`. |
| `ventana_espacio_trabajo.py` | Ventana principal en 2 zonas con `QSplitter`, botones `Personal`/`Negocio`, `QTabBar` (`Ctrl+1…8`), tarjetas de asuntos diarios autoajustables y columna temporal. |
| `componentes/calculadora_contable.py` | Evaluador aritmético seguro (`Decimal` puro, sin `eval()` ni `float()`), impuestos, margen, `Δ%`, cuota francesa, memorias y gran total. |
| `componentes/graficos_financieros.py` | Gráficos vectoriales nativos con `QPainter` antialias y colores del tema activo. |
| `componentes/lienzo_cuaderno.py` | Panel de notas rápidas con autoguardado y `CalculadoraContable` integrada en un `QSplitter` vertical. |
| `vistas/_ayudantes.py` | Formateo monetario con símbolos libres y creación de divisores persistentes. |
| `vistas/vista_tablero.py` | Resumen financiero con métricas, gráficos, saldos reales y alertas. |
| `vistas/vista_movimientos.py` | Libro diario, transferencias multimoneda, filtros, abonos parciales y liquidación. |
| `vistas/vista_cuentas_categorias.py` | Monedas libres, catálogo mundial, cuentas, impuestos, categorías con divisa y recurrencias reales. |
| `vistas/vista_estados_cuenta.py` | Estado de cuenta individual con saldo corrido, conciliación bancaria, plantilla/importación/exportación CSV por cuenta y PDF. |
| `vistas/vista_operaciones.py` | Directorio de contactos e inventario dual (productos y materiales). |
| `vistas/vista_patrimonio_deudas.py` | Metas de ahorro, activos/pasivos, patrimonio neto y comparador de deudas en 3 estrategias. |
| `vistas/vista_capacidad_endeudamiento.py` | Simulador bancario de capacidad de endeudamiento (`DTI` Personal / `DSCR` Negocio). |
| `vistas/vista_reportes_datos.py` | Reportes PDF, portabilidad CSV/ICS, respaldos, agenda completa y panel IA contextual. |

---

## 3. Esquema SQLite (12 tablas)

La base de datos utiliza `PRAGMA foreign_keys = ON` y almacena todos los montos y tasas como `TEXT` formateado `'0.00'`:

1. `monedas` — catálogo 100 % libre (`codigo`, `nombre`, `simbolo`, `tasa_referencia`, `es_principal`).
2. `cuentas` — cuentas bancarias, efectivo, tarjetas, billeteras e inversiones por ámbito.
3. `categorias` — categorías de gasto, ingreso, ahorro y transferencia con presupuesto y `dia_vencimiento`.
4. `contactos` — directorio (`cliente`, `proveedor`, `ambos`, `personal`).
5. `inventario` — catálogo dual (`producto` y `material`) con existencia actual y mínima.
6. `movimientos` — ingresos, gastos y transferencias multimoneda, `estado_pago`, impuesto, abonos y `huella_importacion` (`SHA-256`).
7. `metas_ahorro` — objetivos financieros y progreso acumulado.
8. `deudas` — obligaciones con tasa anual, pago mínimo y día de corte.
9. `elementos_patrimonio` — activos y pasivos consolidados.
10. `eventos_agenda` — tareas, eventos y fechas regionales con `codigo_externo` (`UID` iCalendar).
11. `notas_cuaderno` — notas diarias por fecha y ámbito.
12. `configuracion_segura` — secreto 2FA TOTP, clave API IA y bandera de siembra única (`monedas_inicializadas`).

---

## 4. Seguridad Modo Búnker y regla crítica anti-WAL en RAM

1. **Aislamiento del proceso Linux:** al arrancar ejecuta `os.umask(0o077)` y `ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)` (`PR_SET_DUMPABLE = 0`).
2. **Cifrado autenticado:** `Argon2id(salt=16B, length=32, iterations=3, lanes=4, memory_cost=65536)` + `AESGCM` (`nonce` aleatorio de 12 B) + escritura atómica (`tempfile` `0600` + `os.replace`).
3. **Regla anti-WAL:** antes de migrar o restaurar en bóveda, ejecuta `PRAGMA wal_checkpoint(TRUNCATE)` y `PRAGMA journal_mode = DELETE`, verifica que los bytes `18` y `19` del encabezado SQLite sean `1` y elimina `.sqlite3`, `-wal` y `-shm` planos. Con la bóveda abierta mantiene **una única conexión persistente `:memory:`** (`journal_mode = MEMORY; temp_store = MEMORY;`) y la re-serializa y cifra tras cada escritura confirmada.
4. **Bloqueo:** cierra la conexión `:memory:`, limpia la clave en memoria y apaga `CompuertaRed`, IA y notificaciones.

---

## 5. Integración KDE Plasma 6 / Wayland

- **Cristal y capas:** el widget flotante se registra como ventana sin marco con `WA_TranslucentBackground`, y en Wayland utiliza scripts temporales `0600` ejecutados en `org.kde.KWin` (`/Scripting`) para aplicar `keepBelow`, `keepAbove`, `skipTaskbar`, `onAllDesktops` y reencuadrar dentro del monitor activo (`workspace.stackingOrder`).
- **Atajos globales:** `PySide6.QtDBus` llama `doRegister` y `gdbus call` invoca `org.kde.KGlobalAccel.setShortcut` con la firma estricta `asaiu` (`uint32 6`), conectando `globalShortcutPressed` en `/component/fdc_skema`.
- **Por qué `.deb` / `.AppImage` y no Snap/Flatpak:** los *sandboxes* de Snap y Flatpak bloquean el acceso D-Bus directo a `org.kde.KWin` y `org.kde.kglobalaccel`, lo que impediría las capas de escritorio y los atajos globales nativos.

---

## 6. Arquitectura de empaquetado (`empaquetado/`)

El script reproducible [`empaquetado/construir_paquetes.sh`](../empaquetado/construir_paquetes.sh) construye sin herramientas Python externas:

1. **Rueda limpia y sdist:** `uv build --wheel --sdist --out-dir dist`.
2. **Runtime Python 3.13 autocontenido y podado:** copia la instalación base de Python 3.13 + únicamente `PySide6`, `shiboken6`, `cryptography`, `cffi`, `pycparser`, `segno` y `fdc_skema`. Calcula con `readelf -d` la **clausura transitiva exacta `DT_NEEDED`** en `PySide6/Qt/lib` para eliminar `WebEngine`, `FFmpeg`, `3D`, `Designer`, `QML` y herramientas de desarrollo sin perder ninguna biblioteca requerida en Wayland, X11, PDF, TLS o SVG.
3. **`.deb` (`dist/fdc-skema_0.2.1_amd64.deb`):** instala en `/opt/fdc-skema/runtime/`, expone `/usr/bin/fdc-skema`, entrada `.desktop`, iconos SVG/PNG (`hicolor`) y metadatos AppStream. Desinstalar o actualizar conserva intactos los datos del usuario.
4. **`.AppImage` Tipo 2 (`dist/FDC-SKEMA-0.2.1-x86_64.AppImage`):** utiliza `empaquetado/runtime_appimage.c` (ELF64 puro compilado solo contra `libc`, firma `AI\x02` en bytes `8..10` y SquashFS XZ en offset `65536`). Monta vía `squashfuse` si está disponible o extrae automáticamente en caché XDG con `unsquashfs`, funcionando sin `libfuse2`.
5. **`.tar.gz` portable y `SHA256SUMS.txt`:** empaqueta el mismo runtime relocalizable para usuarios que prefieran extracción manual.

---

## 7. Automatización de GitHub (CI/CD, Releases y GitHub Pages)

- **[`../.github/workflows/integracion_y_lanzamiento.yml`](../.github/workflows/integracion_y_lanzamiento.yml):** en cada `push`/`pull_request` ejecuta auditoría AST, `compileall`, `prueba_nucleo_boveda.py` y `prueba_ui_offscreen.py`. En `push` a `main`, etiquetas `v*` o disparo manual (`workflow_dispatch`), ejecuta `./empaquetado/construir_paquetes.sh`, verifica los instaladores, los publica como artefactos descargables (compatibles con repositorios privados) y crea/actualiza el **GitHub Release** en etiquetas `v*` o al activar `publicar_release`.
- **[`../.github/workflows/publicar_documentacion.yml`](../.github/workflows/publicar_documentacion.yml):** genera el sitio estático HTML5 en `build/sitio-docs/` usando [`../empaquetado/generar_sitio_documentacion.py`](../empaquetado/generar_sitio_documentacion.py) (biblioteca estándar pura), lo sube como artefacto descargable y lo despliega automáticamente en **GitHub Pages** cuando el repositorio tiene Pages habilitado.
- **[`../empaquetado/publicar_lanzamiento.sh`](../empaquetado/publicar_lanzamiento.sh):** automatización local en un solo comando (`./empaquetado/publicar_lanzamiento.sh [URL_REMOTO_GIT] [ETIQUETA]`). Valida pruebas, genera HTML y paquetes, configura `origin`, crea commit/etiqueta y empuja a GitHub; si `GITHUB_TOKEN` está presente, invoca [`../empaquetado/subir_release_github.py`](../empaquetado/subir_release_github.py) para subir los activos de `dist/` directamente vía API REST.
