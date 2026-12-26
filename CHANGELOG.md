# Registro de cambios — FDC-SKEMA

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
