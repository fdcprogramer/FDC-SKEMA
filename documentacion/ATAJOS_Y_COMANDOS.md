# Atajos de Teclado y Comandos CLI/IPC — FDC-SKEMA

Referencia completa de todos los atajos de teclado (globales y locales), navegación completa dentro del widget, operación de la calculadora y comandos de línea de comandos.

---

## 1. Atajos globales del sistema (Wayland / KDE Plasma 6)

Se registran automáticamente en `org.kde.kglobalaccel` bajo el componente `fdc_skema` (y con respaldo en `xdg-desktop-portal` / comandos CLI). Funcionan incluso cuando tienes otra aplicación enfocada.

| Atajo por defecto | Acción global | Editable en Configuración |
|---|---|---|
| `Ctrl+Alt+A` | Alternar visibilidad de la agenda / widget (o replegar si el Espacio de Trabajo está abierto) | Sí (`General → Atajo global agenda`) |
| `Ctrl+Alt+S` | Traer el widget encima de las aplicaciones y enfocar la cuadrícula de días (o activar el Espacio de Trabajo si ya está abierto) | Sí (`General → Traer widget encima`) |
| `Ctrl+Alt+F` | Guardar pendientes, ocultar el Espacio de Trabajo y enviar el widget al fondo del escritorio | Sí (`General → Enviar widget al fondo`) |
| `Ctrl+Alt+1` / `Ctrl+Alt+Num+1` | Abrir directamente el ámbito **Personal** (oculta el widget) | Fijo (soporta fila superior, NumPad y `AltGr`) |
| `Ctrl+Alt+2` / `Ctrl+Alt+Num+2` | Abrir directamente el ámbito **Negocio / Empresa** (oculta el widget) | Fijo (soporta fila superior, NumPad y `AltGr`) |

> **Nota sobre teclado numérico (`NumPad`) y `AltGr`:** `Ctrl+Alt+1` y `Ctrl+Alt+2` reconocen automáticamente fila superior, teclado numérico (con `NumLock` activo o inactivo) y `AltGr` en distribuciones `us (altgr-intl)` o equivalentes.

---

## 2. Navegación 100 % por teclado en el Widget Flotante

Al pulsar `Ctrl+Alt+S`, el foco se ubica automáticamente sobre la cuadrícula de días (resaltada con doble borde de acento).

### En la cuadrícula de días
| Tecla | Acción |
|---|---|
| `←` / `→` | Retroceder / avanzar **1 día** |
| `↑` / `↓` | Retroceder / avanzar **7 días** (una semana) |
| `PageUp` / `PageDown` | Retroceder / avanzar **1 mes** |
| `Home` | Saltar al día de **Hoy** |
| `Enter` / `Espacio` | Desplegar el itinerario lateral del día seleccionado y enfocar captura rápida |
| `Backspace` | Subir el foco a la pestaña **Días** |
| `Alt+↑` | Subir el foco a las pestañas **Días \| Meses \| Años** |
| `Alt+↓` | Bajar el foco a los botones **Personal / Negocio** |
| `Alt+→` | Saltar al itinerario lateral (si está abierto) |
| `Esc` | Plegar el itinerario lateral (o ocultar el widget en *Modo Oculto*) |

### En las pestañas `Días | Meses | Años` y botones de cabecera
| Tecla | Acción |
|---|---|
| `←` / `→` | Cambiar entre pestañas (`Días`, `Meses`, `Años`) o recorrer botones de cabecera (`‹`, `Hoy`, `›`, `⬆/⬇`, `☰`, `⚙`) |
| `↓` / `Enter` | Desde pestañas: entrar directo a la cuadrícula. Desde cabecera: bajar a la pestaña activa |
| `↑` | Desde pestañas: subir al botón `Hoy` |

### En las cuadrículas de `Meses` y `Años` (4×3)
| Tecla | Acción |
|---|---|
| `←` / `→` / `↑` / `↓` | Mover el foco por la matriz 4×3 (cambia de año o década al cruzar el primer o último elemento) |
| `Enter` / `Espacio` | Confirmar el mes (salta a **Días**) o el año (salta a **Meses**) |

### En los botones inferiores `Personal / Negocio`
| Tecla | Acción |
|---|---|
| `←` / `→` | Alternar entre botones visibles (o pasar al itinerario si está abierto) |
| `↑` | Regresar el foco a la cuadrícula activa |
| `Enter` | Abrir el ámbito seleccionado (y ocultar el widget) |

### En el itinerario lateral
| Tecla | Acción |
|---|---|
| `↓` (en título de captura) | Pasar al campo de hora inicial |
| `↑` (en hora/botón `+`) | Regresar al título de captura |
| `↓` (en hora/botón `+`) | Saltar al primer acordeón visible del día |
| `↑` / `↓` (en acordeones) | Recorrer actividades del día (regresa a captura rápida desde el primero) |
| `←` (en acordeones) | Regresar el foco a la cuadrícula de días |
| `Enter` | Expandir o contraer la tarjeta acordeón |

---

## 3. Atajos en el Espacio de Trabajo (`Personal` y `Negocio`)

| Atajo | Acción |
|---|---|
| `Ctrl+Alt+1` / `Ctrl+Alt+Num+1` | Cambiar al ámbito **Personal** |
| `Ctrl+Alt+2` / `Ctrl+Alt+Num+2` | Cambiar al ámbito **Negocio / Empresa** |
| `Ctrl+1` … `Ctrl+9` | Saltar directamente a la pestaña superior correspondiente (soporta `Ctrl+Num+1…9`) |
| `Ctrl+Alt+S` | Traer la ventana del Espacio de Trabajo al frente |
| `Ctrl+Alt+F` | Guardar apuntes, cerrar Espacio de Trabajo y enviar widget al fondo |
| `Ctrl+Alt+C` *(editable)* | Saltar rápidamente del cuerpo/panel activo a la **Calculadora Contable** y, al pulsarlo nuevamente, devolver el foco al mismo campo del panel sin usar el ratón |
| `Ctrl+Alt+V` | Alternar la vista previa en miniatura del documento en el área de la calculadora |
| `Esc` *(editable)* | Autoguardar apuntes pendientes, ocultar Espacio de Trabajo y volver al widget |

### Distribución de pestañas por ámbito
- **Personal:** `Ctrl+1` Resumen Financiero · `Ctrl+2` Movimientos · `Ctrl+3` Cuentas y Presupuestos · `Ctrl+4` Estados de Cuenta · `Ctrl+5` Metas, Deudas y Patrimonio · `Ctrl+6` Capacidad de Endeudamiento · `Ctrl+7` Reportes y Datos · `Ctrl+8` Asistente IA *(solo si algún permiso IA está habilitado)*.
- **Negocio / Empresa:** `Ctrl+1` Resumen Financiero · `Ctrl+2` Movimientos y Operación · `Ctrl+3` Cuentas e Impuestos · `Ctrl+4` Estados de Cuenta · `Ctrl+5` Contactos e Inventario · `Ctrl+6` Obligaciones y Patrimonio · `Ctrl+7` Capacidad de Endeudamiento · `Ctrl+8` Reportes y Datos · `Ctrl+9` Asistente IA *(si está habilitado)*.

---

## 4. Calculadora Contable Profesional (`Decimal` puro)

Pulsa `Ctrl+Alt+C` *(configurable en `General → Saltar a calculadora / panel`)* desde cualquier panel del Espacio de Trabajo para saltar directo al campo de expresión, calcula pulsando `Enter` o `=` y vuelve a pulsar `Ctrl+Alt+C` para regresar al mismo campo donde estabas trabajando sin tocar el ratón.

| Entrada / Botón | Función | Ejemplo |
|---|---|---|
| `+`, `-`, `*`, `/` | Operaciones aritméticas exactas (`Decimal`) | `1250 + 450 * 2` → `2150.00` |
| `^` | Potencia | `(1 + 0.02)^12` → `1.27` |
| `raiz(x)` / `√` | Raíz cuadrada exacta con `Decimal.sqrt()` | `raiz(144) + 2^3` → `20.00` |
| `%` | Porcentaje contable contextual | `1000 + 16%` → `1160.00` · `(800 * 1.16) - 10%` → `835.20` |
| `+Imp` / `-Imp` | Sumar o desglosar el impuesto (`Imp%`) | `1000` → `+Imp (16%)` → `1160.00` |
| `Margen` | Calcular precio de venta desde costo para margen deseado (`Mrg%`) | `700` con `30%` → `1000.00` |
| `Δ%` | Variación porcentual respecto al resultado anterior | — |
| `Cuota` | Cuota mensual de préstamo (sistema francés) | Capital `10000`, Tasa `12%`, `12` meses → `888.49` |
| `MC` / `MR` / `M+` / `M-` | Gestión de memoria contable | — |
| `GT` | Mostrar y acumular el Gran Total en la cinta | — |
| `A notas` | Insertar la cinta/resumen de la calculadora en las notas del día | — |

---

## 5. Comandos CLI e IPC de instancia única

Si ya hay una instancia de **FDC-SKEMA** en ejecución, estas banderas envían la orden al socket Unix privado (`$XDG_RUNTIME_DIR/fdc-skema.sock`, permisos `0600`) en milisegundos sin duplicar el proceso.

| Opción CLI | Comando IPC | Descripción |
|---|---|---|
| *(sin argumentos)* | `TRAER_FRENTE` *(si ya corre)* | Inicia la app o trae la instancia activa encima |
| `--alternar-agenda` | `ALTERNAR_AGENDA` | Alterna visibilidad del widget o repliega si el Espacio de Trabajo está visible |
| `--traer-frente` | `TRAER_FRENTE` | Trae el widget o Espacio de Trabajo encima |
| `--enviar-fondo` | `ENVIAR_FONDO` | Guarda apuntes y envía la aplicación al fondo |
| `--plegar-agenda` | `PLEGAR_AGENDA` | Repliega el espacio/itinerario y autoguarda |
| `--abrir-personal` | `ABRIR_PERSONAL` | Abre directamente el ámbito **Personal** |
| `--abrir-negocio` | `ABRIR_NEGOCIO` | Abre directamente el ámbito **Negocio / Empresa** |
| `--bloquear-boveda` | `BLOQUEAR_BOVEDA` | Bloquea la bóveda cifrada y limpia la clave en RAM |
| `--version`, `-v` | *(no IPC)* | Imprime la versión y licencia |
| `--ayuda`, `--help`, `-h` | *(no IPC)* | Muestra la ayuda CLI en español |

### Opciones específicas del paquete `.AppImage`
| Bandera | Efecto |
|---|---|
| `--appimage-offset` | Muestra el desplazamiento del sistema SquashFS (`65536`) |
| `--appimage-version` | Muestra la versión del runtime ELF64 |
| `--appimage-extract` | Extrae todo el contenido en `./squashfs-root` |
| `--appimage-extract-and-run` | Fuerza ejecución mediante caché extraída sin FUSE |
