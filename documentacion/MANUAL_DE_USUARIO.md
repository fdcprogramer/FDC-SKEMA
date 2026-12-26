# Manual de Usuario — FDC-SKEMA

**FDC-SKEMA** es una aplicación de escritorio local, privada y de código abierto desarrollada por **FDC Electronics Software** bajo licencia **GNU GPLv3**. Este manual cubre el uso completo de cada sección, herramienta y ajuste.

---

## 1. Instalación y primer inicio

### Opciones de instalación en Linux (`x86_64`)

1. **Paquete `.deb` (Kubuntu, Ubuntu, Debian, Linux Mint, KDE neon):**
   ```bash
   sudo apt install ./dist/fdc-skema_0.1.0_amd64.deb
   ```
   Aparecerá en el menú de aplicaciones bajo **Oficina / Finanzas** como **FDC-SKEMA**.
2. **Paquete `.AppImage` (cualquier distribución Linux):**
   ```bash
   chmod +x ./dist/FDC-SKEMA-0.1.0-x86_64.AppImage
   ./dist/FDC-SKEMA-0.1.0-x86_64.AppImage
   ```
   No requiere `libfuse2`: si no está instalado `squashfuse`, utiliza `unsquashfs` (paquete `squashfs-tools`) para preparar una caché privada en `$XDG_CACHE_HOME/fdc-skema/` y reutilizarla en los siguientes arranques.
3. **Archivo portable `.tar.gz`:**
   ```bash
   tar -xzf ./dist/fdc-skema-0.1.0-linux-x86_64.tar.gz
   ./fdc-skema-0.1.0-linux-x86_64/fdc-skema
   ```
4. **Desde el código fuente (desarrolladores):**
   ```bash
   uv sync
   uv run fdc-skema
   ```

### Primer inicio y base de datos

- Tus datos se guardan exclusivamente en tu equipo bajo las rutas XDG privadas (`0700`):
  - Datos / base SQLite o bóveda cifrada: `~/.local/share/fdc-skema/`
  - Ajustes de interfaz (`ajustes.json`): `~/.config/fdc-skema/`
- En una instalación limpia se siembran únicamente **3 divisas iniciales de referencia** (`USD`, `VES`, `USDT`). No se crean cuentas ni movimientos falsos.
- Puedes activar la bóveda cifrada en cualquier momento desde **Configuración → Seguridad**. Si ya tienes una bóveda activa, al abrir la aplicación aparecerá la ventana de desbloqueo (con opción segura **«Iniciar base nueva…»** que respalda la bóveda previa sin borrarla si olvidaste la clave).
- Al cerrar las ventanas o pulsar `Esc`, **FDC-SKEMA** continúa residente en segundo plano (`setQuitOnLastWindowClosed(False)`). Para cerrar completamente el proceso usa **Salir** desde el icono de la bandeja del sistema.

---

## 2. El Widget Flotante (Puerta de entrada)

En **Modo Widget Flotante** (predeterminado), el calendario descansa **pegado al fondo del escritorio** sin tapar tus ventanas abiertas.

### Controles de la cabecera
- **Título (`Mes Año`):** muestra el periodo visible según la pestaña activa.
- **`‹` `Hoy` `›`:** retrocede, salta al día actual o avanza mes/año/década.
- **`⬆` / `⬇`:** alterna entre traer el widget encima (`Ctrl+Alt+S`) y devolverlo al fondo (`Ctrl+Alt+F`).
- **`☰`:** despliega o pliega el **itinerario lateral por horas**.
- **`⚙`:** abre el **Centro de Configuración**.

### Vistas `Días | Meses | Años` y marcadores por día
- Haz clic (o muévete con flechas) en cualquier día para ver sus indicadores de color:
  - **Acento:** tareas registradas.
  - **Verde:** eventos o citas.
  - **Púrpura:** fechas conmemorativas o festivos regionales.
  - **Ámbar:** vencimientos o pagos pendientes.
  - **Rojo:** compromisos vencidos.
- Al redimensionar arrastrando cualquier borde, esquina o el asidero inferior derecho, el tamaño se guarda automáticamente en `ajustes.json`.

### Itinerario lateral y acordeones en línea
- Al abrir un día se despliega el itinerario **al lado**, conservando intacta la altura actual del widget y reencuadrándolo automáticamente para que nunca salga de la pantalla.
- **Captura rápida:** elige `Tarea`, `Evento` o `Fecha`, escribe título, hora inicial/final opcionales y pulsa `Enter` o `+`.
- **Acordeón en línea:** pulsa sobre cualquier actividad para expandirla ahí mismo y editar hora, notas o eliminarla sin ventanas emergentes. Las tareas incluyen casilla de completado directa.

### Acceso a los ámbitos (`Personal` / `Negocio`)
- En la base del widget se muestran los botones **Personal** y **Negocio** (o **Empresa**, según Configuración). Si solo tienes habilitado un ámbito, solo aparece ese botón.
- Al abrir cualquiera de los dos, **el widget se oculta automáticamente** para que nunca queden ambas ventanas abiertas a la vez.

---

## 3. Espacio de Trabajo (2 Zonas con `QSplitter`)

Todas las divisiones internas son arrastrables, no colapsables y recuerdan sus proporciones en `ajustes.json`.

### Zona izquierda (~70 %) — Lienzo contable y financiero

En la cabecera puedes alternar con un clic (o `Ctrl+Alt+1` / `Ctrl+Alt+2`) entre **Personal** y **Negocio/Empresa**. Debajo se encuentra la barra de pestañas (`Ctrl+1…8`):

#### En `Personal`
1. **Resumen Financiero (`Ctrl+1`):** tarjetas métricas (Ingresos, Gastos, Flujo neto, Liquidez, Patrimonio neto y salud presupuestaria), 3 gráficos vectoriales nativos (**Ingresos vs. Gastos 6 meses**, **Gastos vs. Presupuesto** y **Liquidez por cuenta**), saldos reales, alertas y ejecución del presupuesto.
2. **Movimientos (`Ctrl+2`):** libro diario con ingresos, gastos y transferencias multimoneda limpias (las transferencias internas nunca inflan ingresos ni gastos), filtros, abonos parciales y botón para liquidar pendientes.
3. **Cuentas y Presupuestos (`Ctrl+3`):** gestión libre de monedas (`codigo`, `nombre`, `simbolo`, `tasa_referencia`, divisa principal), cuentas, categorías, presupuestos mensuales y días de vencimiento fijos (`1…31`).
4. **Metas, Deudas y Patrimonio (`Ctrl+4`):** metas de ahorro con abonos, registro de activos/pasivos, cálculo de patrimonio neto consolidado y comparador matemático de deudas (**Pago Mínimo vs. Avalancha vs. Bola de Nieve** con aporte extra mensual).
5. **Capacidad de Endeudamiento (`Ctrl+5`):** simulador bancario basado en **DTI** (*Debt-to-Income*), evaluando ingresos, gastos fijos, cuotas vigentes, tasa anual, plazo y perfil de riesgo (`conservador`, `estandar`, `flexible`) para determinar la cuota máxima segura, monto financiable y dictamen (`viable`, `limite`, `no_viable`).
6. **Reportes y Datos (`Ctrl+6`):** reportes ejecutivos imprimibles en **PDF**, importación/exportación **CSV** (deduplicación `SHA-256`), importación/exportación **iCalendar `.ics`** (RFC 5545), respaldos transaccionales SQLite, vista completa de agenda y panel de **Asistente IA** (si algún permiso IA está activo).

#### En `Negocio` / `Empresa`
Incluye todas las vistas anteriores más **Contactos e Inventario** (`Ctrl+4`):
- Directorio de clientes, proveedores y contactos mixtos.
- Inventario dual (**productos** y **materiales**). Al registrar un movimiento pagado vinculado a un artículo, su existencia se actualiza atómicamente en la misma transacción SQLite (y se revierte si se elimina). Las existencias `<= existencia_minima` generan alertas visuales en el resumen.
- En **Capacidad de Endeudamiento** (`Ctrl+6`) evalúa la salud crediticia empresarial mediante **DSCR** (*Debt Service Coverage Ratio*) y genera tabla comparativa en 6 plazos.

### Zona derecha (~30 %) — Columna temporal y Calculadora Contable
- **Mitad superior:** calendario navegador sincronizado + tarjetas de **Asuntos del día** con ajuste automático de texto (sin recortes horizontales) y acordeones desplegables.
- **Mitad inferior:** notas rápidas del día con autoguardado automático y **Calculadora Contable Profesional** (100 % `Decimal`, cero `eval()` ni `float()`):
  - Operaciones aritméticas completas, paréntesis, potencias (`^`), raíz (`raiz(x)` / `√`), porcentajes encadenados (`1000 + 16% = 1160.00`).
  - Funciones contables dedicadas: **`+Imp`**, **`-Imp`** (según `% Imp` editable), **`Margen`** (precio sobre costo para lograr el margen deseado), **`Δ%`** (variación porcentual), **`Cuota`** (amortización francesa usando capital, tasa anual y meses).
  - Memorias **`MC`**, **`MR`**, **`M+`**, **`M-`**, acumulador **`GT`** (Gran Total), cinta de auditoría y botones **`Copiar`**, **`A notas`** y **`Limpiar`**.

---

## 4. Centro de Configuración (`⚙`) — 6 Secciones

1. **General:**
   - Nombre del hogar y ámbitos activos (`Solo Personal`, `Solo Negocio`, `Personal / Negocio`).
   - Modo de presencia (`Widget Flotante` o `Modo Oculto`).
   - Icono en bandeja del sistema e **«Iniciar FDC-SKEMA automáticamente al iniciar sesión»**.
   - Atajos configurables: abrir agenda (`Ctrl+Alt+A`), traer encima (`Ctrl+Alt+S`), enviar al fondo (`Ctrl+Alt+F`) y replegar (`Esc`).
   - Rango horario del itinerario (`00:00`–`23:00`) y país/región (ISO-2) para festivos regionales.
   - **Mantenimiento de datos (empezar desde cero):** permite purgar todos los registros operativos generando primero una copia de respaldo automática en `respaldos_purga/` (cifrada `.boveda` si hay bóveda activa o `.sqlite3` si no la hay), conservando siempre 2FA TOTP y la clave API cifrada. Incluye casilla opcional para conservar tu catálogo actual de monedas.
2. **Personal:** moneda base personal, gestión rápida de cuentas y categorías personales (selecciona una fila para cargarla en el formulario y pulsa **Guardar cambios** para editarla, o usa **Agregar** / **Eliminar**).
3. **Negocio:** etiqueta visible (`Negocio` o `Empresa`), moneda operativa, impuesto predeterminado, umbral mínimo de inventario, mes de inicio de ejercicio y gestión rápida de cuentas/categorías con edición directa (**Guardar cambios**).
4. **Apariencia:** 5 modos vivos (`sistema`, `claro`, `oscuro`, `alto_contraste`, `personalizado`), interruptor de efecto cristal y nivel de opacidad, además de selectores de color `QColorDialog` para el tema personalizado.
5. **Integración:**
   - Interruptor maestro **«Permitir conexión a Internet»** (apagado por defecto).
   - URL y frecuencia para actualización de tasas de cambio JSON.
   - Configuración del motor de IA (local como Ollama u OpenAI JSON HTTP) con **clave API guardada cifrada en la bóveda** (nunca en `ajustes.json`) y **3 interruptores independientes apagados por defecto**: análisis financieros (solo agregados numéricos), control de agenda (solo JSON validado) y notificaciones del sistema.
6. **Seguridad (Modo Búnker):**
   - Activación de bóveda cifrada (`Argon2id` + `AES-256-GCM`), rotación de contraseña maestra, bloqueo manual e inactividad automática en minutos.
   - Configuración de **2FA TOTP (RFC 6238)** con generación de código QR PNG en memoria compatible con **Google Authenticator, Bitwarden, Aegis y KeePassXC**.
