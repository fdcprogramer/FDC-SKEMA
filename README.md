# FDC-SKEMA

Aplicación de escritorio local, privada y de código abierto desarrollada por **FDC Electronics Software** (`fdcprogramer`) bajo licencia **GNU GPLv3**, construida con **Python 3.13+** y **PySide6 (Qt 6)** para **Linux (Wayland y X11, optimizada para KDE Plasma 6 / Kubuntu 26.04.1)**.

Unifica **Agenda Diaria**, **Finanzas Personales**, **Contabilidad y Operación de Negocio (PyME)**, **Calculadora Contable Profesional** y **Evaluador Bancario de Capacidad de Endeudamiento** bajo una bóveda cifrada local y una interfaz que respeta el aspecto nativo del sistema.

---

## Características principales

- **Widget flotante cristal translúcido fijado al escritorio:** permanece debajo de las aplicaciones abiertas (`keepBelow`) con vistas `Días | Meses | Años`, marcadores visuales por día (`Tarea`, `Evento`, `Fecha regional` y vencimientos financieros), itinerario lateral desplegable de altura fija (`QScrollArea`), captura rápida y acordeones editables en línea.
- **Navegación 100 % por teclado y capas rápidas:** `Ctrl+Alt+S` trae el widget o espacio de trabajo encima y enfoca directamente la cuadrícula de días para moverse con flechas (`←`/`→`/`↑`/`↓`, `Enter`, `PageUp`/`PageDown`, `Home`); `Ctrl+Alt+F` envía la aplicación de vuelta al fondo.
- **Exclusividad visual widget ↔ espacio de trabajo:** al abrir **Personal** (`Ctrl+Alt+1`) o **Negocio/Empresa** (`Ctrl+Alt+2`, ambos compatibles con teclado numérico), el widget se oculta automáticamente y reaparece al replegar con `Esc` o cerrar la ventana.
- **Espacio de trabajo en 2 zonas con `QSplitter` persistentes:**
  - *Zona izquierda (~70 %):* cabecera con botones `Personal`/`Negocio`, **insignia de identidad con foto/logo** (acceso directo a Configuración) y **visor superior en vivo de 3 monedas** (con conversor mundial de 160+ divisas); barra superior de pestañas (`Ctrl+1…9`) con `Resumen Financiero`, `Movimientos`, `Cuentas y Presupuestos` / `Cuentas e Impuestos`, **`Estados de Cuenta`** (saldo corrido, conciliación bancaria, plantilla/importación/exportación CSV por cuenta y PDF), `Contactos e Inventario`, `Metas, Deudas y Patrimonio`, `Capacidad de Endeudamiento` (`DTI`/`DSCR`) y `Reportes y Datos` (PDF con identidad/logo, CSV SHA-256, ICS RFC 5545, respaldos en caliente y asistente IA opcional).
  - *Zona derecha (~30 %):* calendario navegador sincronizado, tarjetas de asuntos diarios autoajustables sin recortes, notas rápidas del día y **Calculadora Contable Profesional en `Decimal` puro** (`+Imp`, `-Imp`, `Margen`, `Δ%`, `Cuota`, `M+/M-/MR/MC`, `GT`, cinta de auditoría y botón `A notas`).
- **Monedas 100 % libres, catálogo mundial y precisión absoluta (`Decimal`):** catálogo de 160+ divisas + cripto (`USDT`, `USDC`, `BTC`, `ETH`), portales de tasas seleccionables, formato español universal (`1.000.000,00`) con decimales configurables (`0…6`) y `CampoMontoContable`. Cero `float`, cero `eval()`, cero `CAST(... AS REAL)`.
- **5 modos de apariencia viva:** `sistema` (lee `QApplication.palette()`, `QPalette.ColorRole.Accent`, `kdeglobals` y Kvantum en vivo), `claro`, `oscuro`, `alto_contraste` y `personalizado`.
- **Seguridad Modo Búnker:** `os.umask(0o077)`, `PR_SET_DUMPABLE = 0`, bóveda cifrada con `Argon2id` (64 MiB) + `AES-256-GCM`, **regla anti-WAL en RAM** (única conexión `:memory:` persistente), 2FA TOTP (RFC 6238) con QR PNG en memoria pura (`segno`), compuerta de red apagada por defecto e IA aislada con 3 interruptores independientes.
- **Inicio automático opcional:** casilla en **Configuración → General** que sincroniza `$XDG_CONFIG_HOME/autostart/com.fdcautos.skema.desktop`.

---

## Instalación en Linux (`x86_64`)

Todos los paquetes incluyen un entorno **Python 3.13 autocontenido** con únicamente `PySide6`, `cryptography` y `segno`. No requieren `uv` ni `pip` en el equipo del usuario final.

### 1. Debian / Ubuntu / Kubuntu / Linux Mint / KDE neon (`.deb`)

```bash
sudo apt install ./dist/fdc-skema_0.1.4_amd64.deb
```

Desinstalación limpia (conserva tus datos y bóveda en `~/.local/share/fdc-skema/`):

```bash
sudo apt remove fdc-skema
```

### 2. Cualquier distribución Linux (`.AppImage` universal, sin `libfuse2`)

```bash
chmod +x ./dist/FDC-SKEMA-0.1.4-x86_64.AppImage
./dist/FDC-SKEMA-0.1.4-x86_64.AppImage
```

> El runtime ELF64 propio monta vía `squashfuse` si está disponible o extrae automáticamente una única vez en caché XDG (`$XDG_CACHE_HOME/fdc-skema/`) usando `unsquashfs`, por lo que funciona en Kubuntu 26.04, Fedora, Arch, openSUSE y entornos sin `libfuse2`.

### 3. Archivo portable (`.tar.gz`)

```bash
tar -xzf ./dist/fdc-skema-0.1.4-linux-x86_64.tar.gz
./fdc-skema-0.1.4-linux-x86_64/fdc-skema
```

### 4. Ejecución desde el código fuente (`uv`)

```bash
uv sync
uv run fdc-skema
```

---

## Documentación completa

- [Manual de usuario](documentacion/MANUAL_DE_USUARIO.md): instalación, primer inicio, widget flotante, módulos de `Personal` y `Negocio`/`Empresa`, calculadora contable, capacidad de endeudamiento, configuración, temas e integración IA/Seguridad 2FA.
- [Atajos de teclado y comandos CLI/IPC](documentacion/ATAJOS_Y_COMANDOS.md): referencia exhaustiva de atajos globales, navegación completa por teclado en el widget, atajos del espacio de trabajo, calculadora y opciones de línea de comandos.
- [Arquitectura y empaquetado](documentacion/ARQUITECTURA_Y_EMPAQUETADO.md): inventario de módulos, esquema de las 12 tablas SQLite, criptografía Modo Búnker anti-WAL, integración Wayland/KDE y construcción de paquetes.
- [Registro de cambios](CHANGELOG.md) · [Guía de contribución](CONTRIBUTING.md) · [Política de seguridad](SECURITY.md)

---

## Automatización de GitHub (CI/CD, Releases y Documentación)

El repositorio incluye workflows listos en `.github/workflows/` y un script local de publicación en 1 comando:

- **`.github/workflows/integracion_y_lanzamiento.yml`:** audita AST (`0` `eval`/`float`), ejecuta `compileall`, las pruebas de núcleo y UI `offscreen`, construye `.deb`, `.AppImage`, `.tar.gz` y wheel en `ubuntu-latest`, los sube como artefactos descargables y publica automáticamente el **GitHub Release** al enviar una etiqueta `v*` (o mediante ejecución manual).
- **`.github/workflows/publicar_documentacion.yml`:** genera el portal web estático HTML (`build/sitio-docs/`) con `empaquetado/generar_sitio_documentacion.py`, lo sube como artefacto descargable y lo despliega en **GitHub Pages** cuando está habilitado.

Para subir código, etiqueta y paquetes en un solo paso:

```bash
./empaquetado/publicar_lanzamiento.sh git@github.com:fdcprogramer/FDC-SKEMA.git v0.1.4
```

*(Si además defines `GITHUB_TOKEN`, el script sube directamente todos los instaladores de `dist/` al Release mediante la API REST de GitHub.)*

---

## Construcción de paquetes distribuibles

```bash
./empaquetado/construir_paquetes.sh
```

Genera en `dist/`:
- `fdc-skema_0.1.4_amd64.deb`
- `FDC-SKEMA-0.1.4-x86_64.AppImage`
- `fdc-skema-0.1.4-linux-x86_64.tar.gz`
- `fdc_skema-0.1.4-py3-none-any.whl` y `fdc_skema-0.1.4.tar.gz`
- `SHA256SUMS.txt`

---

## Estructura del proyecto

```text
FDC-Skema/
├── AGENTS.md
├── CHANGELOG.md
├── CONTRIBUTING.md
├── LICENSE                                  # GNU GPLv3
├── README.md
├── SECURITY.md
├── pyproject.toml                           # fdc-skema = "fdc_skema:main"
├── .github/workflows/
│   ├── integracion_y_lanzamiento.yml        # CI + empaquetado + GitHub Releases
│   └── publicar_documentacion.yml           # Portal HTML + GitHub Pages
├── documentacion/
│   ├── MANUAL_DE_USUARIO.md
│   ├── ATAJOS_Y_COMANDOS.md
│   └── ARQUITECTURA_Y_EMPAQUETADO.md
├── empaquetado/
│   ├── construir_paquetes.sh                # Generador reproducible (.deb, .AppImage, .tar.gz, wheel)
│   ├── publicar_lanzamiento.sh              # Publicación local en 1 comando
│   ├── generar_sitio_documentacion.py       # Generador estático HTML5 (stdlib pura)
│   ├── subir_release_github.py              # Cliente GitHub Releases API (stdlib pura)
│   ├── runtime_appimage.c                   # Runtime ELF64 sin libfuse2 (squashfuse / unsquashfs)
│   ├── com.fdcautos.skema.svg               # Icono vectorial oficial
│   └── com.fdcautos.skema.metainfo.xml      # Metadatos AppStream
└── src/fdc_skema/
    ├── __init__.py                          # Arranque, bandeja, IPC, autostart, CLI e icono
    ├── __main__.py                          # Soporte `python -m fdc_skema`
    ├── nucleo/
    │   ├── rutas_sistema.py
    │   ├── ajustes_sistema.py
    │   ├── seguridad_boveda.py
    │   ├── base_datos.py
    │   ├── compuerta_red.py
    │   ├── gestor_atajos.py
    │   ├── servicio_finanzas.py
    │   ├── servicio_agenda.py
    │   ├── servicio_archivos.py
    │   └── servicio_ia.py
    ├── interfaz/
    │   ├── temas.py
    │   ├── dialogo_desbloqueo.py
    │   ├── dialogo_configuracion.py
    │   ├── widget_calendario.py
    │   ├── ventana_espacio_trabajo.py
    │   ├── componentes/
    │   │   ├── calculadora_contable.py
    │   │   ├── graficos_financieros.py
    │   │   └── lienzo_cuaderno.py
    │   └── vistas/
    │       ├── _ayudantes.py
    │       ├── vista_tablero.py
    │       ├── vista_movimientos.py
    │       ├── vista_cuentas_categorias.py
    │       ├── vista_operaciones.py
    │       ├── vista_patrimonio_deudas.py
    │       ├── vista_capacidad_endeudamiento.py
    │       └── vista_reportes_datos.py
    └── pruebas/
        ├── prueba_nucleo_boveda.py
        └── prueba_ui_offscreen.py
```

---

## Verificación

Dependencias permitidas exclusivamente: `PySide6`, `cryptography` y `segno` (más biblioteca estándar de Python 3.13).

```bash
uv run python -m compileall -q src
QT_QPA_PLATFORM=offscreen uv run python src/fdc_skema/pruebas/prueba_nucleo_boveda.py
QT_QPA_PLATFORM=offscreen uv run python src/fdc_skema/pruebas/prueba_ui_offscreen.py
```

---

## Licencia

GNU GPLv3 — Copyright © 2026 FDC Electronics Software (`fdcprogramer`). Ver [LICENSE](LICENSE).
