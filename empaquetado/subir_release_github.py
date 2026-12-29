#!/usr/bin/env python3
"""Publica o actualiza un Release en GitHub y sube instaladores usando stdlib pura."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_GITHUB = "https://api.github.com"


def normalizar_repositorio(valor: str) -> str:
    limpio = valor.strip()
    coincidencia_ssh = re.match(r"^git@github\.com:([^/]+/[^/]+?)(?:\.git)?$", limpio)
    if coincidencia_ssh:
        return coincidencia_ssh.group(1)
    coincidencia_https = re.match(r"^https?://github\.com/([^/]+/[^/]+?)(?:\.git)?/?$", limpio)
    if coincidencia_https:
        return coincidencia_https.group(1)
    if re.fullmatch(r"[^/\s]+/[^/\s]+", limpio):
        return limpio.removesuffix(".git")
    raise ValueError(f"No se pudo interpretar el repositorio de GitHub: {valor}")


def peticion_json(
    url: str,
    token: str,
    metodo: str = "GET",
    cuerpo: dict[str, object] | None = None,
) -> tuple[int, dict[str, object] | list[object]]:
    datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
    cabeceras = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "FDC-SKEMA-Publicador/0.1.8",
    }
    if datos is not None:
        cabeceras["Content-Type"] = "application/json"

    solicitud = urllib.request.Request(url, data=datos, headers=cabeceras, method=metodo)
    try:
        with urllib.request.urlopen(solicitud, timeout=30) as respuesta:
            contenido = respuesta.read().decode("utf-8").strip()
            return respuesta.status, json.loads(contenido) if contenido else {}
    except urllib.error.HTTPError as error:
        detalle = error.read().decode("utf-8", errors="ignore").strip()
        if error.code == 404:
            return 404, {"message": detalle}
        raise RuntimeError(f"Error HTTP {error.code} en {metodo} {url}: {detalle}") from error


def subir_activo(
    url_subida_plantilla: str,
    ruta_archivo: Path,
    token: str,
) -> None:
    url_base = url_subida_plantilla.split("{", 1)[0]
    parametros = urllib.parse.urlencode({"name": ruta_archivo.name})
    url_final = f"{url_base}?{parametros}"
    contenido = ruta_archivo.read_bytes()
    cabeceras = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "FDC-SKEMA-Publicador/0.1.8",
        "Content-Type": "application/octet-stream",
        "Content-Length": str(len(contenido)),
    }
    solicitud = urllib.request.Request(url_final, data=contenido, headers=cabeceras, method="POST")
    with urllib.request.urlopen(solicitud, timeout=300) as respuesta:
        respuesta.read()


def extraer_notas_version(texto_changelog: str, etiqueta: str) -> str:
    """Extrae únicamente la sección ## [X.Y.Z] correspondiente a la etiqueta del lanzamiento."""
    version = etiqueta.strip().lstrip("vV")
    patron = re.compile(
        rf"(?m)^##\s+\[?{re.escape(version)}\]?[^\n]*\n(.*?)(?=^##\s+|\Z)",
        re.DOTALL,
    )
    coincidencia = patron.search(texto_changelog)
    if coincidencia:
        bloque = coincidencia.group(0).strip()
        if bloque:
            return bloque
    return texto_changelog.strip()


def main() -> None:
    analizador = argparse.ArgumentParser(
        description="Crea o actualiza un Release en GitHub y adjunta los paquetes de dist/."
    )
    analizador.add_argument(
        "--repositorio",
        required=True,
        help="Repositorio en formato propietario/nombre o URL SSH/HTTPS de GitHub.",
    )
    analizador.add_argument("--etiqueta", required=True, help="Etiqueta Git (ej. v0.1.0).")
    analizador.add_argument("--titulo", default="", help="Título del Release.")
    analizador.add_argument("--archivo-notas", default="CHANGELOG.md", help="Markdown con notas.")
    analizador.add_argument("--borrador", action="store_true", help="Crear o mantener como borrador.")
    analizador.add_argument("archivos", nargs="+", help="Archivos a adjuntar al Release.")
    args = analizador.parse_args()

    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        raise SystemExit("ERROR: define la variable de entorno GITHUB_TOKEN antes de ejecutar.")

    repo = normalizar_repositorio(args.repositorio)
    etiqueta = args.etiqueta.strip()
    titulo = args.titulo.strip() or f"FDC-SKEMA {etiqueta}"
    ruta_notas = Path(args.archivo_notas)
    if ruta_notas.exists():
        notas_completas = ruta_notas.read_text(encoding="utf-8")
        notas = extraer_notas_version(notas_completas, etiqueta)
    else:
        notas = f"Lanzamiento {etiqueta}."

    rutas_activos = [Path(p) for p in args.archivos]
    for ruta in rutas_activos:
        if not ruta.is_file():
            raise SystemExit(f"ERROR: archivo no encontrado: {ruta}")

    url_por_tag = f"{API_GITHUB}/repos/{repo}/releases/tags/{urllib.parse.quote(etiqueta)}"
    codigo, respuesta = peticion_json(url_por_tag, token, metodo="GET")

    carga_release: dict[str, object] = {
        "tag_name": etiqueta,
        "name": titulo,
        "body": notas,
        "draft": bool(args.borrador),
    }

    if codigo == 404 or not isinstance(respuesta, dict) or "id" not in respuesta:
        _, release = peticion_json(
            f"{API_GITHUB}/repos/{repo}/releases",
            token,
            metodo="POST",
            cuerpo=carga_release,
        )
        print(f"Release creado: {titulo} ({etiqueta})")
    else:
        id_release = int(respuesta["id"])
        _, release = peticion_json(
            f"{API_GITHUB}/repos/{repo}/releases/{id_release}",
            token,
            metodo="PATCH",
            cuerpo=carga_release,
        )
        print(f"Release existente actualizado: {titulo} ({etiqueta})")

    if not isinstance(release, dict):
        raise RuntimeError("Respuesta inesperada al crear o actualizar el Release.")

    url_subida = str(release.get("upload_url", ""))
    activos_existentes = release.get("assets", [])
    por_nombre: dict[str, int] = {}
    if isinstance(activos_existentes, list):
        for item in activos_existentes:
            if isinstance(item, dict) and "name" in item and "id" in item:
                por_nombre[str(item["name"])] = int(item["id"])

    for ruta in rutas_activos:
        if ruta.name in por_nombre:
            id_activo = por_nombre[ruta.name]
            peticion_json(
                f"{API_GITHUB}/repos/{repo}/releases/assets/{id_activo}",
                token,
                metodo="DELETE",
            )
            print(f"  Reemplazando activo previo: {ruta.name}")
        print(f"  Subiendo: {ruta.name} ({ruta.stat().st_size} bytes)...")
        subir_activo(url_subida, ruta, token)

    print(f"Publicación completada: {release.get('html_url', '')}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
