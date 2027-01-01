# Registro de cambios — FDC-SKEMA

## [0.2.3] — 2027-01-01

Agendamiento flexible por **cuotas y fechas personalizadas** (`1..120` cuotas), **captura financiera rápida (`+ Ingreso` / `− Egreso`) en el widget flotante** con seguimiento automático de **actividades sin cuenta en Kanban → Asuntos Pendientes**, conversión **multimoneda exacta** al completar registros pendientes y **correcciones integrales de la auditoría línea a línea con `masterpython`**.

### Novedades y mejoras
- **Agendamiento flexible unificado (`SQLite v6`):**
  - Soporte para **Fecha fija única**, **Frecuencia constante** (incluyendo **`Todos los 1.º de cada mes`** y **`Todos los últimos de cada mes (fin de mes)`**) y **`Personalizado`** (`DialogoFechasCuotasPersonalizadas` para `1..120` cuotas con fechas arbitrarias y montos opcionales repartidos en `Decimal` exacto).
  - Integrado en **Categorías**, **Deudas**, **Configuración**, **Movimientos** (`SelectorProgramacionMovimiento`), **DialogoMovimientoCuenta**, **ServicioAgenda** y **Resumen Financiero**.
- **Captura financiera rápida en el widget flotante (`SQLite v7`):**
  - Nuevo panel lateral compacto **`PanelFinanzasRapidoWidget`** con conmutador **`Itinerario` | `+ Ingreso` | `− Egreso`** (y accesos directos desde el combo de tipo) dentro de `QScrollArea`, conservando intacto el `height()` del widget.
  - Se adapta automáticamente a `ambitos_activos` (`solo_personal`, `solo_negocio` o selector explícito `Personal` / `<Negocio>`), refrescándose en vivo al cambiar la configuración.
  - Primera opción fija en cuenta afectada: **`⏳ Pendiente definir cuenta (completar luego)`**. Si se guarda sin cuenta, no altera ningún saldo: se almacena cifrado en RAM (`registros_financieros_incompletos`), aparece como pendiente en **Agenda / Espacio de Trabajo**, alerta en **Resumen Financiero** y **Movimientos**, y crea automáticamente una tarjeta de prioridad alta en **Kanban → Asuntos Pendientes** con botón **`Completar cuenta…`**.
  - Al asignar la cuenta desde **`DialogoCompletarRegistroIncompleto`** (con soporte de **`+ Nueva cuenta`** rápida y **tasa de cambio multimoneda**), se asienta el movimiento real atómicamente, se actualiza el saldo exacto y la tarjeta Kanban pasa automáticamente a **`Terminadas` / `Terminado`**.
- **Correcciones y limpieza integral (Auditoría línea a línea `masterpython`):**
  - Corregida regresión en `DialogoMovimientoCuenta` al alternar `+ Ingreso` / `− Egreso` con programación múltiple activa (evita dejar `selector_estado` vacío o con señales bloqueadas).
  - Cálculo y aplicación automática de **`tasa_cambio`** multimoneda en captura rápida y completado de registros incompletos (`calcular_tasa_hacia_moneda_cuenta`).
  - Limpieza segura de ciclo de vida `QProcess` (`kill` + `waitForFinished(300)` + `deleteLater`) y separador `--` al invocar `spd-say` en `MotorTTS`.
  - Renombrado `calcular_balance_impuestos` → `calcular_saldo_impuestos` (`0` hallazgos `medium` en `masterpython`), eliminadas las `9` claves duplicadas en `traducciones_en.py` y limpiados imports/variables sin uso y reglas `ruff` en `generar_sitio_documentacion.py`.

### Verificación
- `masterpython`: `CPython 3.13 errores=0`, `Floor Guard=PASS`, `0` código muerto, `0` duplicados AST, `0` fugas de recursos, `0` hallazgos `medium` y complejidad reducida a `52`.
- Suite completa: `12/12` pruebas de núcleo/bóveda (incluyendo simulación de flujo completo `FDCSKEMA2`, cuotas y `USD → VES @ 950.00`) y `16/16` pruebas UI offscreen.

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.2.3_amd64.deb` — instalador nativo Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.2.3-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.2.3-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.2.3-py3-none-any.whl` y `fdc_skema-0.2.3.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.

---

## [0.2.2] — 2026-12-31

Formularios diferenciados por flujo contable (**`+ Ingreso / Cobro`**, **`− Egreso / Salida`** y **`⇄ Transferencia`**), botones directos para sumar ingresos o registrar egresos desde cualquier vista de cuentas sin editar la cuenta completa, y **endurecimiento criptográfico y limpieza integral auditada con `masterpython`**.

### Novedades y mejoras
- **Formularios diferenciados por flujo en `Movimientos` (`VistaMovimientos`):**
  - Estilos semánticos propios para **`+ Ingreso / Cobro`** (esmeralda `#10B981`), **`− Egreso / Salida`** (coral `#EF4444`) y **`⇄ Transferencia`** (azul `#0284C7`), con tarjetas `QGroupBox` organizadas por flujo, categorías filtradas automáticamente, cuentas de origen filtradas por ámbito y vista previa en vivo del impacto en saldo con `Decimal`.
- **Registro directo de ingresos y egresos desde las 3 vistas de cuentas (`DialogoMovimientoCuenta`):**
  - Botones **`+ Ingreso / Cobro`** y **`− Egreso / Salida`** integrados en **`Cuentas y Presupuestos`**, **`Estados de Cuenta`** y **`Configuración → Personal / Negocio`** (añadiendo además la columna **`Saldo actual`** junto a `Saldo inicial`).
  - Creación rápida de categoría (`+`) y vista previa en vivo `Saldo actual → Nuevo saldo` en `Decimal` exacto.
- **Endurecimiento criptográfico y calidad de código (Auditoría `masterpython`):**
  - **Bóveda AEAD `FDCSKEMA2` con `AAD` (`seguridad_boveda.py`):** autentica `encabezado + sal + nonce` con `AESGCM`; mantiene apertura retrocompatible transparente de bóvedas `v1` (`AAD=None`) y las actualiza automáticamente a `FDCSKEMA2` en la siguiente escritura. Tiempos TOTP basados en enteros puros (`time.time_ns() // 1_000_000_000`).
  - **SQL 100 % estático parametrizado (`0` `f-string` SQL):** sentencias literales constantes en `base_datos.py` y `servicio_agenda.py`, e interpolación dinámica sustituida por `json_each(?)` y consultas parametrizadas en `servicio_finanzas.py`.
  - **Léxico 100 % en español y arquitectura limpia:** renombrado `_validar_bytes_sqlite_delete` → `_validar_bytes_sqlite_sin_wal`, eliminados los `2` clústeres de duplicación AST mediante `VistaPanelFinancieroBase` y `_ejecutar_listado_catalogo`, y reducida por debajo de `15` la complejidad ciclomática de los módulos de cuentas y movimientos (`0` código muerto, `0` fugas de recursos, `0` desajustes en grafo `E1..E5`).

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.2.2_amd64.deb` — instalador nativo Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.2.2-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.2.2-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.2.2-py3-none-any.whl` y `fdc_skema-0.2.2.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.

---

## [0.2.1] — 2026-12-29

Corrección inmediata de los **atajos globales en KDE Plasma 6 / Wayland (`KGlobalAccel`)** para que **`Ctrl+Alt+S`** (traer la aplicación encima de cualquier ventana abierta) y el resto de atajos globales respondan siempre desde cualquier navegador o aplicación en primer plano.

### Correcciones
- **Restauración de `SetPresent | NoAutoloading` (`uint32 6`) en `GestorAtajos`:** al añadir el atajo de voz en `v0.2.0`, la bandera de `org.kde.KGlobalAccel.setShortcut` había quedado en `uint32 4` (solo `NoAutoloading` sin `SetPresent`), dejando `/component/fdc_skema` inactivo (`Component.isActive == false`). Se restauró la constante explícita `BANDERAS_ATAJO_ACTIVO_KDE = "uint32 6"` junto con una prueba automatizada de regresión en la suite UI offscreen.
- **Elevación reforzada del Espacio de Trabajo en KWin 6 Wayland (`activar_espacio_en_kwin_wayland`):** al pulsar `Ctrl+Alt+S` con el Espacio de Trabajo abierto detrás de otra aplicación, KWin aplica un pulso `keepAbove` + `workspace.raiseWindow(w)` + `workspace.activeWindow = w` para superar la prevención de robo de foco y traer la ventana inmediatamente al frente.

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.2.1_amd64.deb` — instalador nativo Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.2.1-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.2.1-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.2.1-py3-none-any.whl` y `fdc_skema-0.2.1.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.

---

## [0.2.0] — 2026-12-29

Gran actualización de productividad operativa para **Linux (`x86_64`)** con **sistema completo de documentos personalizables (5 formatos × 5 plantillas + membretes/HTML cifrados)**, **impresión física directa (`QtPrintSupport` + CUPS)**, **mensajería web no invasiva (`WhatsApp Web`, `Telegram Web` y `Correo`)**, **Tablero Kanban compacto + Archivo Histórico**, **asistencia por voz y alertas habladas en RAM**, **panel `Avanzado` de Sitio Web y SEO (GA4, Search Console y PageSpeed)**, **verificador no invasivo de actualizaciones** y **salto rápido sin ratón Panel ↔ Calculadora (`Ctrl+Alt+C`)**, con migración SQLite aditiva sin pérdida de datos y auditoría integral `fdc-audit` (`8/8` pilares, `0` vulnerabilidades).

### Novedades y mejoras
- **Sistema de Documentos Comerciales y Contables (5 tipos × 5 plantillas + plantillas personalizadas cifradas):**
  - Formatos semánticos diferenciados para **Cotizaciones**, **Facturas**, **Notas de Entrega** (doble firma obligatoria y valorización opcional), **Recibos** y **Reportes Financieros**, con inyección automática de cabecera desde el perfil activo (`Personal` o `Negocio`).
  - Motor vectorial independiente de DPI (`300 / 600 / 1200 DPI` en aritmética entera/Decimal), salto multipágina real (`newPage()`) y tickets térmicos `80 mm` / `58 mm` (`QPageSize.SizeMatchPolicy.ExactMatch`).
  - Carga segura de membretes gráficos (`PNG`, `JPG`, `SVG` `<= 5 MiB`) y plantillas `HTML/CSS` (`DocumentoHtmlSeguro` anti-LFI/SSRF que bloquea `file://`, `http://` y `https://`) almacenadas cifradas dentro de la bóveda en `plantillas_personalizadas`, administrables en **Configuración → Personal / Negocio** y con vista previa en miniatura (`Ctrl+Alt+V`).
- **Automatización Documentos ↔ Agenda ↔ Cuentas por Cobrar e Inventario:**
  - Las Cotizaciones generan alertas automáticas en `eventos_agenda`; al convertirse en Factura se cierra la alerta previa, se crea el evento de facturación/cobro y el asiento en **Cuentas por Cobrar**, descontando stock con candado atómico `inventario_descontado` (evitando doble descuento en Notas de Entrega derivadas).
  - Trazabilidad visible en agenda de aplazamientos (`[APLAZADO xN]`) y anulaciones (`[ANULADO]`) con reversión contable y restitución única de existencias.
- **Impresión Física Directa y Vista Previa (`QtPrintSupport` + CUPS):** botones **`Vista Previa de Impresión`** e **`Imprimir`** (`Ctrl+P`) en Documentos, Reportes Financieros, Estados de Cuenta e Informe SEO, con respaldo seguro `/usr/bin/lp` (`0600`) sin `shell=True`.
- **Mensajería Web No Invasiva (`WhatsApp Web`, `Telegram Web` y `Correo RFC 6068`):** copia sincrónica de imagen `300 DPI` en `QClipboard` antes de `openUrl` (compatible con Wayland), normalización telefónica `E.164` según país ISO-2 y saneamiento estricto `urllib.parse.quote`.
- **Tablero Kanban Compacto (`Personal` y `Negocio`) + Archivo Histórico:** barras horizontales de alta densidad con captura inmediata, atajos `Alt+←` / `Alt+→`, arrastre de pendientes de meses anteriores y archivado limpio con restauración y borrado en **Configuración → Archivo Histórico**.
- **Asistencia por Voz y Alertas Habladas en RAM (`Configuración → Integración`):** síntesis PCM entera pura en RAM (`QAudioSink`, cero `float`, cero `/tmp`), captura de micrófono en RAM (`QAudioSource`), `QTextToSpeech` o motores locales offline (`piper`, `spd-say`, `whisper-cli`), indicador flotante sin robo de foco (`--dictar-voz` / `Ctrl+Alt+M`), horario silencioso y bloqueo total con bóveda cerrada.
- **Sección `Avanzado` y Pestaña `Sitio Web y SEO`:** cliente nativo OAuth2 JWT `RS256` (`cryptography` + `time.time_ns()`) para **Google Analytics 4** (Tiempo Real e Histórico 28 días), **Google Search Console** y **PageSpeed Insights v5**, gobernado por **Candado 1** (Internet activo en `Integración`) y **Candado 2** (Modelo IA configurado para diagnóstico y recomendaciones SEO).
- **Verificador No Invasivo de Actualizaciones:** barra contextual `Actualización disponible` en widget y Espacio de Trabajo visible únicamente si Internet está autorizado y existe una versión oficial superior en GitHub Releases.
- **Salto Rápido sin Ratón Panel ↔ Calculadora (`Ctrl+Alt+C`):** atajo bidireccional editable en `Configuración → General` que salta desde cualquier campo del cuerpo principal hacia la `CalculadoraContable` y devuelve el foco exactamente al mismo campo al pulsarlo nuevamente.
- **Auditoría Integral `fdc-audit` (`8/8` pilares):** `0` vulnerabilidades de seguridad caja blanca, `0` usos de `float()`/`eval()`, SQL 100 % estático parametrizado y `floor_guard` aprobado.

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.2.0_amd64.deb` — instalador nativo Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.2.0-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.2.0-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.2.0-py3-none-any.whl` y `fdc_skema-0.2.0.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.

---

## [0.1.8] — 2026-12-28

Fijación permanente de la **posición y esquina del widget flotante** al desplegar el Espacio de Trabajo (`Personal` / `Negocio`) y replegar con **`Esc`** (o `Ctrl+Alt+A` / bandeja) en **KDE Plasma 6 Wayland (`KWin`)** y **X11**, junto con el **endurecimiento integral de seguridad, durabilidad, rendimiento y arquitectura** verificado al `100 %` (`11/11` hallazgos resueltos) por la auditoría `fdc-audit`.

### Correcciones
- **Vigilante residente en KWin 6 Wayland (`workspace.windowAdded` + `interactiveMoveResizeFinished`):** intercepta la creación de la superficie `xdg_toplevel` en el instante en que se vuelve a mostrar el widget tras `Esc` y la ubica directamente en la esquina elegida por el usuario en el primer fotograma (sin saltar nunca al centro de la pantalla), además de capturar cada arrastre interactivo y sincronizarlo por D-Bus hacia `ajustes.json`.
- **Protección de coordenadas en monitores secundarios y escalado fraccional (Wayland):** bloquea que `moveEvent`/`resizeEvent` de Qt Wayland sobrescriban `pos_x_widget` y `pos_y_widget` con el origen del monitor (`screen.geometry().topLeft()`), y conserva intactas las dimensiones lógicas en pantallas con escala fraccional (`135 %`, `125 %`, etc.).
- **Transiciones explícitas `ocultar_conservando_posicion()` y `mostrar_en_posicion_fija()` (Wayland y X11):** preserva tanto la posición compacta en la esquina como la posición previa a expandir el itinerario lateral (`_pos_previa_expansion`) a través de múltiples ciclos de apertura y cierre del Espacio de Trabajo.

### Seguridad, rendimiento y arquitectura (Auditoría `fdc-audit` 11/11)
- **Compuerta HTTP endurecida (`CompuertaRed`):** lectura acotada a `2 MiB` máximo contra agotamiento de memoria, límite de 3 redirecciones `3xx` con revalidación estricta de esquema `http`/`https` y bloqueo de direcciones link-local/metadatos (`169.254.0.0/16`, `fe80::/10`, `0.0.0.0`, `::`).
- **Protección contra *CSV Formula Injection* (`ServicioArchivos`):** neutralización automática de celdas de texto libre iniciadas por `=`, `+`, `-`, `@`, `\t` o `\r` al exportar movimientos y estados de cuenta CSV, con reversión transparente al reimportar preservando la deduplicación `SHA-256`.
- **Desbloqueo 2FA TOTP resistente a fuerza bruta (`DialogoDesbloqueo`):** retardo progresivo con `QTimer` desde el 3.er intento fallido (`2 s`, `5 s`, `10 s`) y re-bloqueo automático de la bóveda al alcanzar 5 códigos 2FA inválidos.
- **Durabilidad física ante cortes eléctricos (`GestorBaseDatos` y `GestorAjustes`):** `flush()` + `os.fsync()` sobre el archivo temporal y el directorio contenedor al escribir atómicamente `fdc_skema.boveda` y `ajustes.json`.
- **Actualización de tasas asíncrona sin congelar la interfaz:** despacho HTTP periódico mediante `_TareaSincronizacionTasas(QRunnable)` en `QThreadPool`.
- **Rendimiento SQL `O(1)` y estándar RFC 5545:** eliminación del patrón `N+1` en `obtener_saldos_cuentas()`, emisión de `DTSTAMP` en UTC terminado en `Z` al exportar `.ics`, `0` usos de `datetime.now()` naive, `0` imports sin usar, mínimo privilegio en GitHub Actions (`contents: read` global), inyección automática de `VERSION_RUNTIME` al compilar el AppImage y modularización de `ControladorAplicacion` y servicios críticos (`0` funciones con complejidad `>= 50`).

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.1.8_amd64.deb` — instalador nativo Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.1.8-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.1.8-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.1.8-py3-none-any.whl` y `fdc_skema-0.1.8.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.

---

## [0.1.7] — 2026-12-26

Corrección definitiva del **reencuadre multimonitor** del widget flotante al desplegar el itinerario lateral cerca de los bordes del monitor (`KDE Plasma 6 / KWin Wayland` y `X11`).

### Correcciones
- **Bloqueo de propagación de clic en celdas de día (`_CeldaDiaCalendario`):** acepta explícitamente el clic izquierdo (`evento.accept()`) y `WidgetCalendarioEscritorio.mousePressEvent` ignora clics sobre celdas de día para que nunca disparen `startSystemMove()` al abrir el itinerario.
- **Selección determinista del monitor de origen y área útil `PlacementArea` (KWin 6 Wayland y X11):** calcula el punto de anclaje del calendario compacto antes de expandirse, elige el monitor real (o el más cercano si estaba arrastrado fuera de borde) y acota la expansión a su `PlacementArea` descontando paneles de Plasma — evitando saltos al monitor vecino o recortes en los bordes.
- **Reencuadre en dos tiempos tras commit de superficie Wayland y rescate al iniciar:** aplica el ajuste tras cargar el itinerario (`25 ms` y `120 ms`), reencuadra incluso cuando el itinerario ya estaba abierto, y rescata posiciones previas fuera de pantalla en `showEvent`.

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.1.7_amd64.deb` — instalador nativo Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.1.7-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.1.7-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.1.7-py3-none-any.whl` y `fdc_skema-0.1.7.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.

---

## [0.1.6] — 2026-12-26

Soporte **multi-idioma nativo y en vivo (`Automático del sistema` / `Español` / `English`)** en toda la interfaz de **FDC-SKEMA** (`Linux x86_64`), permitiendo a usuarios de cualquier país utilizar la aplicación en inglés o español desde el primer arranque o cambiar de idioma en caliente sin reiniciar ni perder datos.

### Novedades y mejoras
- **Selector de idioma en `Configuración → General` (`Idioma de la interfaz`):**
  - `Automático del sistema (Español / English)` (predeterminado): detecta el idioma del sistema operativo (`es_*` → Español; cualquier otro → English).
  - `Español` e `English` con **previsualización instantánea** en toda la interfaz (y reversión limpia si cierras sin guardar).
- **Cobertura completa e instantánea (`GestorIdioma` + `traducciones_en.py`):** traduce en vivo el widget flotante, itinerario, Espacio de Trabajo, calendario navegador (`QLocale`), las 8 vistas contables, gráficos vectoriales (`QPainter`), calculadora contable, acciones hover, diálogo de posposición, conversor mundial, Configuración, Desbloqueo, alertas, mensajes de diálogo y menú de bandeja del sistema — **sin alterar nunca los datos propios del usuario**.
- **Blindaje de selectores `QComboBox` por `itemData`:** cuentas, categorías, flujos, frecuencias de tasas y filtros de región operan por identificador interno independientemente del idioma mostrado.
- **Compatibilidad KWin Wayland bilingüe:** los scripts de capa reconocen tanto `"Espacio de trabajo"` como `"Workspace"`.

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.1.6_amd64.deb` — instalador nativo Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.1.6-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.1.6-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.1.6-py3-none-any.whl` y `fdc_skema-0.1.6.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.

---

## [0.1.5] — 2026-12-26

Corrección integral del recorte horizontal del **calendario navegador** y liberación de **todos los divisores verticales y horizontales** (`QSplitter` reales, con área de agarre de `6 px`, incl. las divisiones internas de los gráficos de **Resumen Financiero**) para `Linux x86_64`, preservando íntegramente los datos de usuarios existentes.

### Correcciones y mejoras
- **Calendario navegador sin recorte horizontal (`VentanaEspacioTrabajo`):**
  - `self.pila_vistas` usa `QSizePolicy.Policy.Ignored` para impedir que la pestaña más ancha (`VistaEstadosCuenta`) empuje y bloquee la columna derecha.
  - La cuadrícula interna (`qt_calendar_calendarview`) desactiva las barras de desplazamiento, ajusta `minimumSectionSize` (`28 px` horizontal / `20 px` vertical) con `ResizeMode.Stretch` y fija el desplazamiento horizontal en `0` para mostrar siempre las 7 columnas (`dom`–`sáb`) completas.
- **Divisores reales en `Resumen Financiero` (`GraficosFinancieros`):** las líneas fijas entre `Gastos vs. Presupuesto`, `Liquidez por cuenta` e `Ingresos vs. Gastos (6 meses)` ahora son **`QSplitter` reales**, no colapsables, arrastrables y persistidos en `ajustes.json` (`tablero_graficos_horizontal` y `tablero_graficos_derecha`).
- **Divisores cómodos de arrastrar en toda la aplicación (`temas.py`):** se amplió la zona interactiva de `QSplitter::handle` de `2 px` a **`6 px`** manteniendo una línea central nítida de `~2 px` que se resalta con el color de acento al pasar o pulsar el cursor.
- **Compactación responsiva:** `VistaEstadosCuenta`, `VistaCuentasCategorias`, `LienzoCuaderno` y `CalculadoraContable` permiten arrastrar los divisores con amplio recorrido en cualquier dirección; claves de divisor actualizadas (`v3` / `v2`) para sustituir proporciones antiguas bloqueadas.

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.1.5_amd64.deb` — instalador nativo Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.1.5-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.1.5-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.1.5-py3-none-any.whl` y `fdc_skema-0.1.5.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.

---

## [0.1.4] — 2026-12-26

Acciones rápidas al pasar el cursor sobre cualquier actividad agendada o compromiso financiero tanto en el **itinerario del Modo Widget** como en el **panel lateral Asuntos** del **Espacio de Trabajo** (`Linux x86_64`, preservando íntegramente los datos de usuarios existentes).

### Novedades y mejoras
- **Barra de acciones emergente al pasar el cursor (`BarraAccionesHoverAgenda`):** al situar el puntero sobre cualquier tarea, evento, fecha o compromiso financiero (`Pago fijo`, `Movimiento pendiente`, `Corte de deuda`), aparecen 3 controles compactos:
  1. **`✓ Listo` / `↺ Reabrir` / `✓ Liquidar`:** marca como completada o reabre la actividad (y liquida directamente movimientos pendientes).
  2. **`↷ Posponer`:** abre el diálogo compacto **`DialogoPosponerActividad`** con atajos rápidos (`+1 hora`, `Mañana`, `+3 días`, `Próx. semana`), selector de fecha y ajuste de hora (`HH:MM` o `Sin hora`).
  3. **`✕` (Eliminar):** elimina la actividad de la agenda o descarta la ocurrencia del compromiso en esa fecha sin borrar la categoría recurrente ni la deuda.
- **Reasignación real y sin duplicados en ambos calendarios (`ServicioAgenda`):** `posponer_evento` conserva la duración multidía y reinicia el aviso (`notificado = 0`), y los compromisos recurrentes pospuestos o completados se persisten bajo `agenda_ajustes_compromisos` en `configuracion_segura`, actualizando al instante indicadores mensuales y resúmenes diarios.
- **Sincronización bidireccional:** los cambios hechos en el itinerario del widget actualizan inmediatamente el Espacio de Trabajo y viceversa.

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.1.4_amd64.deb` — instalador nativo Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.1.4-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.1.4-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.1.4-py3-none-any.whl` y `fdc_skema-0.1.4.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.

---

## [0.1.3] — 2026-12-26

Corrección de la cotización en moneda base, nuevo diseño compacto de **Resumen Financiero** y visibilidad inmediata del panel lateral **Asuntos** sin maximizar la ventana (`Linux x86_64`, preservando íntegramente los datos de usuarios existentes).

### Correcciones y mejoras
- **Cotización correcta en la moneda base del usuario (`BarraVisorTasas` y conversor):** si el usuario elige `VES` (`Bs.`) como moneda base y selecciona `USD`, `EUR` y `USDT` en el visor superior, cada ficha muestra cuánto vale **1 unidad** de esa divisa en su moneda base (`USD Bs. 948,97 | EUR Bs. 1.016,31 | USDT Bs. 948,29`).
- **Selector `Moneda base de referencia` y consolidación del tablero por ámbito:** en **Configuración → Integración** ahora puedes elegir explícitamente la moneda base del visor (por defecto hereda `moneda_personal`), y `Resumen Financiero` consolida métricas, saldos y presupuestos en la moneda base del ámbito activo (`Personal` o `Negocio`).
- **Reorganización visual de `Resumen Financiero` (`VistaTablero` + `GraficosFinancieros`):**
  - Izquierda superior: **`Ejecución del presupuesto mensual por categoría`** (con `QScrollArea`, siempre visible sin bajar).
  - Centro superior: **`Gastos vs. Presupuesto`**.
  - Derecha superior (arriba): **`Liquidez por cuenta`** en formato compacto de **doble barra lateral** (`Actual` vs. `Inicial` + porcentaje y total).
  - Derecha superior (abajo, justo debajo de `Liquidez por cuenta`): **`Ingresos vs. Gastos (6 meses)`**.
  - Franja inferior: **`Saldos reales por cuenta`** | **`Alertas y próximos vencimientos`**.
- **Panel `Asuntos · DD/MM` visible sin maximizar:** tamaño inicial adaptable al monitor disponible, tipografía compacta en el calendario navegador, anchos mínimos equilibrados (`panel_horario ≥ 190 px`, `divisor_derecho ≥ 435 px`) y claves de divisor actualizadas (`v2`).

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.1.3_amd64.deb` — instalador nativo Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.1.3-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.1.3-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.1.3-py3-none-any.whl` y `fdc_skema-0.1.3.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.

---

## [0.1.2] — 2026-12-26

Ajustes de usabilidad visual, carga de imágenes de perfil/logo y separación de fuentes Fiat/Cripto para **Linux (`x86_64`)**, preservando íntegramente los datos y ajustes de usuarios existentes.

### Correcciones y mejoras
- **Subida de foto de perfil y logo funcional bajo Modo Búnker:** se desactivan los diálogos nativos vía portal (`AA_DontUseNativeDialogs` + `QFileDialog.Option.DontUseNativeDialog`) para evitar el bloqueo de `xdg-desktop-portal` causado por `prctl(PR_SET_DUMPABLE, 0)`, se guarda al instante la imagen seleccionada y ahora un clic directo sobre la miniatura también abre el selector.
- **Botones nítidos y visibles en Configuración:** se corrigió la regla QSS de cristal usando `.QWidget` (clase exacta) en lugar de `QWidget`, restaurando fondo y borde claro en todos los botones (`Restablecer`, `Sincronizar festivos ahora`, `Actualizar tasas ahora`, `Abrir conversor multimoneda…`, etc.).
- **Cuadro numérico real para decimales y campos numéricos compactos:** `Decimales en montos` ahora muestra un selector numérico compacto (`78 px`, sin texto interno) con flechas SVG `▲`/`▼` estilizadas y ejemplo en vivo (`1.000.000,00`) al lado.
- **Fuentes y URLs independientes para monedas Fiat y Criptomonedas:** nueva sección separada en **Configuración → Integración** con `Portal monedas Fiat` / `URL monedas Fiat (JSON)` y `Portal criptomonedas` / `URL criptomonedas (JSON)` siempre habilitados (soporta CoinGecko, Binance, paralelo USDT sin pisar la tasa oficial Fiat y endpoints JSON propios).
- **Cabecera del Espacio de Trabajo más limpia:** se eliminó el botón redundante `⚙` de `VentanaEspacioTrabajo`, manteniendo la insignia de perfil/negocio como único acceso directo a Configuración (el widget flotante conserva su `⚙`).

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.1.2_amd64.deb` — instalador nativo Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.1.2-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.1.2-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.1.2-py3-none-any.whl` y `fdc_skema-0.1.2.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.

---

## [0.1.1] — 2026-12-26

Actualización mayor funcional y visual para **Linux (`x86_64`)** que preserva íntegramente los datos y ajustes de usuarios existentes (`v0.1.0 → v0.1.1`).

### Novedades principales
- **Estados de cuenta por cuenta individual (`Estados de Cuenta`):** consulta cronológica con saldo de apertura, entradas (`+`), salidas (`−`), **saldo corrido** línea por línea, saldo final en libros y saldo conciliado.
- **Conciliación bancaria integrada:** ingreso de saldo según extracto bancario (`CampoMontoContable`), diferencia en vivo, marcado individual con doble clic (`✓`), conciliación masiva del periodo y registro de ajuste por diferencia.
- **Intercambio CSV oficial por cuenta:** descarga de plantilla oficial `;`-delimited, subida directa de extractos CSV a una cuenta (acepta fechas `DD/MM/YYYY` o ISO, montos con formato español, columnas `entrada`/`salida` o monto con signo, creación automática de categorías faltantes y deduplicación `SHA-256`), exportación CSV de la cuenta individual y exportación CSV global.
- **Identidad Personal y de Negocio (foto y logo):** configuración de nombre/razón social, documento/ID fiscal, contacto y foto/logo PNG (`QImage`/`QPixmap`, cero Pillow) visible en la cabecera del Espacio de Trabajo y embebido automáticamente en los encabezados de todos los **reportes PDF** (ejecutivo, movimientos y estado de cuenta).
- **Blindaje de actualizaciones sin pérdida de datos:** control `version_esquema` (`v3`) en `GestorBaseDatos` con respaldo automático previo en `respaldos_actualizacion/` (`.boveda` cifrada si hay bóveda o `.sqlite3` si es plana, conservando las 5 copias más recientes) antes de migrar esquemas antiguos.
- **Catálogo mundial de 160+ monedas y portales de tasas:** catálogo ISO-4217 + `USDT`, `USDC`, `BTC`, `ETH`, selector de portales (`global_cripto`, `bcv_venezuela`, `paralelo_venezuela`, `open_er_api`, `bce_frankfurter`, `personalizado`) y visor superior en vivo de **3 monedas simultáneas** que despliega el conversor mundial instantáneo.
- **Formato contable español y `CampoMontoContable`:** separador de miles `.`, separador decimal `,`, cantidad configurable de decimales (`0…6`) y entrada con desplazamiento automático manteniendo `,00` fijo salvo coma explícita.
- **Edición directa, categorías libres con moneda, recurrencias reales y engranaje `⚙`:** flujo explícito `Editar` / `Guardar cambios` / `Cancelar` en Configuración y vistas, categorías libres con divisa asignada y selector real de recurrencia (mensual, quincenal, semanal, bimestral, trimestral, anual), y acceso directo `⚙` desde el Espacio de Trabajo.

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.1.1_amd64.deb` — instalador nativo Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.1.1-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.1.1-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.1.1-py3-none-any.whl` y `fdc_skema-0.1.1.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.

---

## [0.1.0] — 2026-12-26

Primera versión distribuible para **Linux (`x86_64`)**, desarrollada por **FDC Electronics Software** (`fdcprogramer`) bajo licencia **GNU GPLv3**.

### Funcionalidades principales
- **Widget flotante cristal translúcido:** fijado al escritorio (`keepBelow`) con vistas `Días | Meses | Años`, marcadores visuales por día, redimensionado libre en los 4 bordes y esquinas, reencuadre inteligente en KWin Wayland, itinerario lateral de altura fija (`QScrollArea`), captura rápida y acordeones editables en línea.
- **Navegación 100 % por teclado y capas rápidas:** `Ctrl+Alt+S` (traer encima y enfocar cuadrícula de días), `Ctrl+Alt+F` (enviar al fondo), flechas direccionales en cuadrículas e itinerario, `Enter`/`Espacio`, `PageUp`/`PageDown`, `Home` y `Esc`.
- **Exclusividad visual widget ↔ espacio de trabajo:** al abrir **Personal** (`Ctrl+Alt+1` / `Ctrl+Alt+Num+1`) o **Negocio/Empresa** (`Ctrl+Alt+2` / `Ctrl+Alt+Num+2`) se oculta el widget, y al replegar vuelve automáticamente.
- **Espacio de trabajo contable en 2 zonas (`QSplitter` persistentes):**
  - Barra superior de pestañas (`Ctrl+1…8`) en **Personal** y **Negocio/Empresa**.
  - **Resumen Financiero** con métricas `Decimal` y 3 gráficos vectoriales nativos (`QPainter`).
  - **Movimientos** con transferencias multimoneda limpias, abonos parciales y liquidación de pendientes.
  - **Cuentas, Presupuestos e Impuestos** con **monedas 100 % libres** definidas por el usuario.
  - **Contactos e Inventario dual** (productos y materiales) con ajuste atómico y alertas de stock mínimo.
  - **Metas, Deudas y Patrimonio** con comparador matemático **Pago Mínimo vs. Avalancha vs. Bola de Nieve**.
  - **Capacidad de Endeudamiento** bancaria (**DTI** en Personal y **DSCR** en Negocio).
  - **Reportes y Datos:** PDF imprimible (`QPrinter`), CSV (`SHA-256`), iCalendar `.ics` (RFC 5545), respaldos transaccionales en caliente y asistente IA opcional.
- **Calculadora Contable Profesional (`Decimal` puro):** `+Imp`, `-Imp`, `Margen`, `Δ%`, `Cuota`, `MC`/`MR`/`M+`/`M-`, `GT`, cinta de auditoría y botón `A notas`.
- **5 modos de apariencia viva:** `sistema` (lee `QApplication.palette()`, `kdeglobals` y Kvantum en vivo), `claro`, `oscuro`, `alto_contraste` y `personalizado`.
- **Seguridad Modo Búnker:** `os.umask(0o077)`, `PR_SET_DUMPABLE = 0`, bóveda cifrada `Argon2id` (64 MiB) + `AES-256-GCM` con regla anti-WAL en RAM, 2FA TOTP (RFC 6238) con QR PNG en memoria (`segno`), compuerta de red apagada por defecto e IA aislada con 3 interruptores independientes.
- **Autoinicio de sesión:** casilla en **Configuración → General** sincronizada con `$XDG_CONFIG_HOME/autostart/com.fdcautos.skema.desktop`.
- **Edición directa y purga con respaldo en Configuración:** botones **Guardar cambios** para editar cuentas y categorías seleccionadas en **Personal** y **Negocio**, y opción **Purgar todos los datos y empezar de cero…** en **General** (crea respaldo automático previo en `respaldos_purga/`, conserva 2FA/API key cifrada y permite conservar opcionalmente el catálogo de monedas).

### Paquetes incluidos en este lanzamiento (`dist/`)
- `fdc-skema_0.1.0_amd64.deb` — instalador nativo para Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon.
- `FDC-SKEMA-0.1.0-x86_64.AppImage` — ejecutable universal Tipo 2 sin `libfuse2`.
- `fdc-skema-0.1.0-linux-x86_64.tar.gz` — archivo portable para cualquier distribución Linux `x86_64`.
- `fdc_skema-0.1.0-py3-none-any.whl` y `fdc_skema-0.1.0.tar.gz` — distribución Python estándar.
- `SHA256SUMS.txt` — sumas de verificación criptográfica.
