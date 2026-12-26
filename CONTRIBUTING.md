# Guía de Contribución — FDC-SKEMA

Gracias por contribuir a **FDC-SKEMA**, desarrollado por **FDC Electronics Software** bajo licencia **GNU GPLv3**.

## Reglas obligatorias del proyecto

Antes de enviar cualquier cambio, revisa [AGENTS.md](AGENTS.md). Los pilares innegociables son:

1. **Nomenclatura 100 % en español natural** en paquetes, archivos, clases, métodos, variables, señales Qt, SQL y textos visibles (salvo palabras reservadas de Python/SQL, `XDG_*`, `main()` y métodos virtuales C++ de Qt 6).
2. **Dependencias estrictamente controladas:** únicamente `PySide6`, `cryptography`, `segno` y biblioteca estándar de Python 3.13.
3. **Precisión monetaria absoluta (`Decimal`):** cero `float`, cero `eval()` y cero `CAST(... AS REAL)`.
4. **Monedas 100 % libres** definidas por el usuario en la tabla `monedas`.
5. **Estándar Qt 6 estricto** con enumeraciones completamente calificadas, `setQuitOnLastWindowClosed(False)` y `QSplitter` arrastrables persistidos en `ajustes.json`.
6. **Seguridad Modo Búnker y regla anti-WAL en RAM** al operar con la bóveda cifrada.

## Flujo de desarrollo

```bash
uv sync
uv run fdc-skema
```

## Verificación obligatoria antes de cada Pull Request

```bash
uv run python -m compileall -q src
QT_QPA_PLATFORM=offscreen uv run python src/fdc_skema/pruebas/prueba_nucleo_boveda.py
QT_QPA_PLATFORM=offscreen uv run python src/fdc_skema/pruebas/prueba_ui_offscreen.py
```

Si modificas la documentación o el empaquetado:

```bash
python3 empaquetado/generar_sitio_documentacion.py
./empaquetado/construir_paquetes.sh
```
