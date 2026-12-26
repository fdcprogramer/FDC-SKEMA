#!/usr/bin/env python3
"""Generador estático HTML5 para la documentación de FDC-SKEMA (stdlib pura)."""

from __future__ import annotations

import html
import re
import shutil
from pathlib import Path

RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
DIR_SALIDA = RAIZ_PROYECTO / "build" / "sitio-docs"

PAGINAS: tuple[tuple[Path, str, str], ...] = (
    (RAIZ_PROYECTO / "README.md", "index.html", "Inicio"),
    (RAIZ_PROYECTO / "documentacion" / "MANUAL_DE_USUARIO.md", "manual.html", "Manual de usuario"),
    (RAIZ_PROYECTO / "documentacion" / "ATAJOS_Y_COMANDOS.md", "atajos.html", "Atajos y comandos"),
    (RAIZ_PROYECTO / "documentacion" / "ARQUITECTURA_Y_EMPAQUETADO.md", "arquitectura.html", "Arquitectura"),
    (RAIZ_PROYECTO / "CHANGELOG.md", "versiones.html", "Versiones"),
)

MAPA_ENLACES_MD: dict[str, str] = {
    "README.md": "index.html",
    "../README.md": "index.html",
    "documentacion/MANUAL_DE_USUARIO.md": "manual.html",
    "MANUAL_DE_USUARIO.md": "manual.html",
    "documentacion/ATAJOS_Y_COMANDOS.md": "atajos.html",
    "ATAJOS_Y_COMANDOS.md": "atajos.html",
    "documentacion/ARQUITECTURA_Y_EMPAQUETADO.md": "arquitectura.html",
    "ARQUITECTURA_Y_EMPAQUETADO.md": "arquitectura.html",
    "CHANGELOG.md": "versiones.html",
    "../CHANGELOG.md": "versiones.html",
}

ESTILO_CSS = """\
:root {
  --fondo: #0b1020;
  --panel: #111a2e;
  --borde: #1f3352;
  --texto: #e2e8f0;
  --atenuado: #94a3b8;
  --acento: #00d2ff;
  --codigo-fondo: #080d1a;
  --enlace: #38bdf8;
}
@media (prefers-color-scheme: light) {
  :root {
    --fondo: #f8fafc;
    --panel: #ffffff;
    --borde: #cbd5e1;
    --texto: #0f172a;
    --atenuado: #475569;
    --acento: #0284c7;
    --codigo-fondo: #f1f5f9;
    --enlace: #0369a1;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, "Noto Sans", sans-serif;
  background: var(--fondo);
  color: var(--texto);
  line-height: 1.65;
}
.barra-superior {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 1rem;
  padding: 0.85rem 1.5rem;
  background: var(--panel);
  border-bottom: 1px solid var(--borde);
  position: sticky;
  top: 0;
  z-index: 10;
}
.marca {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  text-decoration: none;
  color: var(--texto);
  font-weight: 700;
  letter-spacing: 0.02em;
}
.marca img { width: 28px; height: 28px; }
nav.navegacion {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin-left: auto;
}
nav.navegacion a {
  text-decoration: none;
  color: var(--atenuado);
  padding: 0.35rem 0.7rem;
  border-radius: 4px;
  border: 1px solid transparent;
  font-size: 0.92rem;
}
nav.navegacion a:hover {
  color: var(--texto);
  border-color: var(--acento);
}
nav.navegacion a.activo {
  color: var(--acento);
  border-color: var(--acento);
  font-weight: 600;
}
main.contenido {
  max-width: 960px;
  margin: 1.75rem auto 3rem;
  padding: 1.75rem 2rem;
  background: var(--panel);
  border: 1px solid var(--borde);
  border-radius: 6px;
}
@media (max-width: 680px) {
  main.contenido { margin: 0.75rem; padding: 1.1rem; }
  nav.navegacion { margin-left: 0; width: 100%; }
}
h1, h2, h3, h4 {
  color: var(--texto);
  line-height: 1.3;
  margin-top: 1.6em;
  margin-bottom: 0.6em;
}
h1 { margin-top: 0; border-bottom: 2px solid var(--acento); padding-bottom: 0.35rem; }
h2 { border-bottom: 1px solid var(--borde); padding-bottom: 0.25rem; }
a { color: var(--enlace); }
code {
  font-family: ui-monospace, "JetBrains Mono", "Cascadia Code", monospace;
  font-size: 0.9em;
  background: var(--codigo-fondo);
  border: 1px solid var(--borde);
  border-radius: 3px;
  padding: 0.1em 0.35em;
}
pre {
  background: var(--codigo-fondo);
  border: 1px solid var(--borde);
  border-radius: 5px;
  padding: 0.9rem 1rem;
  overflow-x: auto;
}
pre code {
  border: none;
  padding: 0;
  background: transparent;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin: 1rem 0;
  display: block;
  overflow-x: auto;
}
th, td {
  border: 1px solid var(--borde);
  padding: 0.5rem 0.7rem;
  text-align: left;
  vertical-align: top;
}
th {
  background: var(--codigo-fondo);
  font-weight: 600;
}
blockquote {
  margin: 1rem 0;
  padding: 0.5rem 1rem;
  border-left: 3px solid var(--acento);
  background: var(--codigo-fondo);
  color: var(--atenuado);
}
hr {
  border: none;
  border-top: 1px solid var(--borde);
  margin: 1.75rem 0;
}
footer.pie {
  max-width: 960px;
  margin: 0 auto 2.5rem;
  padding: 0 1rem;
  text-align: center;
  color: var(--atenuado);
  font-size: 0.88rem;
}
"""


def generar_ancla(texto: str) -> str:
    limpio = re.sub(r"[`*_]", "", texto.strip().lower())
    limpio = re.sub(r"[^a-z0-9áéíóúüñ\s-]", "", limpio)
    return re.sub(r"\s+", "-", limpio).strip("-") or "seccion"


def formatear_en_linea(texto: str) -> str:
    """Convierte código en línea, enlaces Markdown, negritas y cursivas de forma segura."""
    fragmentos: dict[str, str] = {}

    def guardar_codigo(coincidencia: re.Match[str]) -> str:
        clave = f"\x00COD{len(fragmentos)}\x00"
        fragmentos[clave] = f"<code>{html.escape(coincidencia.group(1))}</code>"
        return clave

    procesado = re.sub(r"`([^`]+)`", guardar_codigo, texto)
    procesado = html.escape(procesado)

    def convertir_enlace(coincidencia: re.Match[str]) -> str:
        etiqueta = coincidencia.group(1)
        destino = html.unescape(coincidencia.group(2)).strip()
        destino_sin_ancla, separador, ancla = destino.partition("#")
        destino_final = MAPA_ENLACES_MD.get(destino_sin_ancla, destino_sin_ancla)
        if separador:
            destino_final = f"{destino_final}#{ancla}"
        return f'<a href="{html.escape(destino_final, quote=True)}">{etiqueta}</a>'

    procesado = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", convertir_enlace, procesado)
    procesado = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", procesado)
    procesado = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", procesado)

    for clave, valor in fragmentos.items():
        procesado = procesado.replace(clave, valor)
    return procesado


def dividir_celdas_tabla(linea: str) -> list[str]:
    limpia = linea.strip()
    if limpia.startswith("|"):
        limpia = limpia[1:]
    if limpia.endswith("|"):
        limpia = limpia[:-1]
    return [celda.strip() for celda in limpia.split("|")]


def es_separador_tabla(linea: str) -> bool:
    celdas = dividir_celdas_tabla(linea)
    if not celdas:
        return False
    return all(bool(re.fullmatch(r":?-{2,}:?", c)) for c in celdas)


def convertir_markdown_a_html(markdown: str) -> str:
    lineas = markdown.splitlines()
    salida: list[str] = []
    i = 0
    total = len(lineas)

    while i < total:
        linea = lineas[i]
        recorte = linea.strip()

        if not recorte:
            i += 1
            continue

        # Bloque de código
        if recorte.startswith("```"):
            lenguaje = recorte[3:].strip()
            bloque: list[str] = []
            i += 1
            while i < total and not lineas[i].strip().startswith("```"):
                bloque.append(lineas[i])
                i += 1
            i += 1
            clase = f' class="language-{html.escape(lenguaje, quote=True)}"' if lenguaje else ""
            salida.append(f"<pre><code{clase}>{html.escape(chr(10).join(bloque))}</code></pre>")
            continue

        # Regla horizontal
        if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", recorte):
            salida.append("<hr>")
            i += 1
            continue

        # Encabezados
        enc = re.match(r"^(#{1,4})\s+(.+)$", recorte)
        if enc:
            nivel = len(enc.group(1))
            contenido = enc.group(2).strip()
            ancla = generar_ancla(contenido)
            salida.append(
                f'<h{nivel} id="{html.escape(ancla, quote=True)}">'
                f"{formatear_en_linea(contenido)}</h{nivel}>"
            )
            i += 1
            continue

        # Tabla GFM
        if "|" in linea and i + 1 < total and es_separador_tabla(lineas[i + 1]):
            encabezados = dividir_celdas_tabla(linea)
            filas_html = [
                "<thead><tr>"
                + "".join(f"<th>{formatear_en_linea(c)}</th>" for c in encabezados)
                + "</tr></thead>"
            ]
            i += 2
            cuerpo: list[str] = []
            while i < total and lineas[i].strip() and "|" in lineas[i]:
                celdas = dividir_celdas_tabla(lineas[i])
                cuerpo.append(
                    "<tr>"
                    + "".join(f"<td>{formatear_en_linea(c)}</td>" for c in celdas)
                    + "</tr>"
                )
                i += 1
            if cuerpo:
                filas_html.append("<tbody>" + "".join(cuerpo) + "</tbody>")
            salida.append("<table>" + "".join(filas_html) + "</table>")
            continue

        # Cita
        if recorte.startswith(">"):
            cita: list[str] = []
            while i < total and lineas[i].strip().startswith(">"):
                cita.append(lineas[i].strip().lstrip(">").strip())
                i += 1
            salida.append(f"<blockquote>{formatear_en_linea(' '.join(cita))}</blockquote>")
            continue

        # Lista con viñetas
        if re.match(r"^[-*+]\s+", recorte):
            items: list[str] = []
            while i < total and re.match(r"^\s*[-*+]\s+", lineas[i]):
                texto_item = re.sub(r"^\s*[-*+]\s+", "", lineas[i]).strip()
                items.append(f"<li>{formatear_en_linea(texto_item)}</li>")
                i += 1
            salida.append("<ul>" + "".join(items) + "</ul>")
            continue

        # Lista numerada
        if re.match(r"^\d+\.\s+", recorte):
            items_num: list[str] = []
            while i < total and re.match(r"^\s*\d+\.\s+", lineas[i]):
                texto_item = re.sub(r"^\s*\d+\.\s+", "", lineas[i]).strip()
                items_num.append(f"<li>{formatear_en_linea(texto_item)}</li>")
                i += 1
            salida.append("<ol>" + "".join(items_num) + "</ol>")
            continue

        # Párrafo
        parrafo: list[str] = []
        while i < total:
            actual = lineas[i].strip()
            if (
                not actual
                or actual.startswith("```")
                or actual.startswith("#")
                or actual.startswith(">")
                or re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", actual)
                or re.match(r"^[-*+]\s+", actual)
                or re.match(r"^\d+\.\s+", actual)
                or ("|" in lineas[i] and i + 1 < total and es_separador_tabla(lineas[i + 1]))
            ):
                break
            parrafo.append(actual)
            i += 1
        salida.append(f"<p>{formatear_en_linea(' '.join(parrafo))}</p>")

    return "\n".join(salida)


def construir_pagina_html(titulo_pagina: str, archivo_activo: str, cuerpo_html: str) -> str:
    enlaces_nav = []
    for _, archivo_html, etiqueta in PAGINAS:
        clase = ' class="activo"' if archivo_html == archivo_activo else ""
        enlaces_nav.append(f'<a href="{archivo_html}"{clase}>{html.escape(etiqueta)}</a>')
    nav_html = "\n      ".join(enlaces_nav)
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(titulo_pagina)} · FDC-SKEMA</title>
  <link rel="icon" type="image/svg+xml" href="icono.svg">
  <link rel="stylesheet" href="estilo.css">
</head>
<body>
  <header class="barra-superior">
    <a class="marca" href="index.html">
      <img src="icono.svg" alt="FDC-SKEMA">
      <span>FDC-SKEMA</span>
    </a>
    <nav class="navegacion" aria-label="Navegación principal">
      {nav_html}
    </nav>
  </header>
  <main class="contenido">
{cuerpo_html}
  </main>
  <footer class="pie">
    FDC-SKEMA · FDC Electronics Software (<code>fdcprogramer</code>) · Licencia GNU GPLv3
  </footer>
</body>
</html>
"""


def generar_sitio() -> Path:
    if DIR_SALIDA.exists():
        shutil.rmtree(DIR_SALIDA)
    DIR_SALIDA.mkdir(parents=True, exist_ok=True)

    (DIR_SALIDA / "estilo.css").write_text(ESTILO_CSS, encoding="utf-8")
    (DIR_SALIDA / ".nojekyll").write_text("", encoding="utf-8")
    ruta_icono = RAIZ_PROYECTO / "empaquetado" / "com.fdcautos.skema.svg"
    if ruta_icono.exists():
        shutil.copy2(ruta_icono, DIR_SALIDA / "icono.svg")

    for ruta_md, archivo_html, titulo in PAGINAS:
        if not ruta_md.exists():
            raise FileNotFoundError(f"No se encontró el documento fuente: {ruta_md}")
        cuerpo = convertir_markdown_a_html(ruta_md.read_text(encoding="utf-8"))
        html_final = construir_pagina_html(titulo, archivo_html, cuerpo)
        (DIR_SALIDA / archivo_html).write_text(html_final, encoding="utf-8")

    return DIR_SALIDA


def main() -> None:
    destino = generar_sitio()
    archivos = sorted(p.name for p in destino.iterdir())
    print(f"Sitio HTML generado en {destino}: {', '.join(archivos)}")


if __name__ == "__main__":
    main()
