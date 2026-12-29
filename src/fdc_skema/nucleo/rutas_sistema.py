"""Rutas de almacenamiento del proyecto bajo convenciones XDG."""

from __future__ import annotations

import os
from pathlib import Path

CARPETA_APLICACION = "fdc-skema"
IDENTIFICADOR_DESKTOP = "com.fdcautos.skema"


def _leer_ruta_xdg(variable: str, respaldo: Path) -> Path:
    texto = os.environ.get(variable, "").strip()
    return Path(texto) if texto else respaldo


def _asegurar_directorio_privado(ruta: Path) -> Path:
    ruta.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(ruta, 0o700)
    except OSError:
        pass
    return ruta


def obtener_directorio_datos() -> Path:
    base = _leer_ruta_xdg("XDG_DATA_HOME", Path.home() / ".local" / "share")
    return _asegurar_directorio_privado(base / CARPETA_APLICACION)


def obtener_directorio_perfiles() -> Path:
    return _asegurar_directorio_privado(obtener_directorio_datos() / "perfiles")


def obtener_directorio_documentos() -> Path:
    return _asegurar_directorio_privado(obtener_directorio_datos() / "documentos")


def obtener_directorio_configuracion() -> Path:
    base = _leer_ruta_xdg("XDG_CONFIG_HOME", Path.home() / ".config")
    return _asegurar_directorio_privado(base / CARPETA_APLICACION)


def obtener_directorio_aplicaciones_local() -> Path:
    base = _leer_ruta_xdg("XDG_DATA_HOME", Path.home() / ".local" / "share")
    ruta = base / "applications"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def obtener_directorio_autostart() -> Path:
    base = _leer_ruta_xdg("XDG_CONFIG_HOME", Path.home() / ".config")
    ruta = base / "autostart"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def obtener_ruta_autostart() -> Path:
    return obtener_directorio_autostart() / f"{IDENTIFICADOR_DESKTOP}.desktop"


def obtener_ruta_base_datos() -> Path:
    return obtener_directorio_datos() / "fdc_skema.sqlite3"


def obtener_ruta_boveda() -> Path:
    return obtener_directorio_datos() / "fdc_skema.boveda"


def obtener_ruta_ajustes() -> Path:
    return obtener_directorio_configuracion() / "ajustes.json"


def obtener_ruta_desktop() -> Path:
    return obtener_directorio_aplicaciones_local() / f"{IDENTIFICADOR_DESKTOP}.desktop"


def obtener_ruta_socket_ipc(nombre_archivo: str = "fdc-skema.sock") -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if runtime:
        return Path(runtime) / nombre_archivo
    if nombre_archivo == "fdc-skema.sock":
        return Path(f"/tmp/fdc-skema-{os.getuid()}.sock")
    return Path(f"/tmp/{os.getuid()}-{nombre_archivo}")


__all__ = [
    "CARPETA_APLICACION",
    "IDENTIFICADOR_DESKTOP",
    "obtener_directorio_datos",
    "obtener_directorio_perfiles",
    "obtener_directorio_documentos",
    "obtener_directorio_configuracion",
    "obtener_directorio_aplicaciones_local",
    "obtener_directorio_autostart",
    "obtener_ruta_base_datos",
    "obtener_ruta_boveda",
    "obtener_ruta_ajustes",
    "obtener_ruta_desktop",
    "obtener_ruta_autostart",
    "obtener_ruta_socket_ipc",
]
