#!/usr/bin/env bash
# Automatiza la verificación, empaquetado, generación de documentación HTML,
# subida de código/etiqueta a GitHub y publicación de binarios en Releases.
#
# Uso:
#   ./empaquetado/publicar_lanzamiento.sh [URL_REMOTO_GIT] [ETIQUETA]
#
# Ejemplos:
#   ./empaquetado/publicar_lanzamiento.sh git@github.com:fdcprogramer/FDC-SKEMA.git v0.1.0
#   GITHUB_TOKEN=ghp_... ./empaquetado/publicar_lanzamiento.sh https://github.com/fdcprogramer/FDC-SKEMA.git v0.1.0
#   RECONSTRUIR_PAQUETES=1 ./empaquetado/publicar_lanzamiento.sh
set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

URL_REMOTO="${1:-}"
VERSION="$(uv run python -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')"
ETIQUETA="${2:-v${VERSION}}"

if ! git config user.name >/dev/null 2>&1; then
    git config user.name "FDC Electronics Software"
fi
if ! git config user.email >/dev/null 2>&1; then
    git config user.email "fdcprogramer@users.noreply.github.com"
fi

echo "==> [1/6] Ejecutando verificaciones obligatorias..."
uv run python -m compileall -q src
QT_QPA_PLATFORM=offscreen uv run python src/fdc_skema/pruebas/prueba_nucleo_boveda.py
QT_QPA_PLATFORM=offscreen uv run python src/fdc_skema/pruebas/prueba_ui_offscreen.py

echo "==> [2/6] Generando portal HTML de documentación..."
python3 empaquetado/generar_sitio_documentacion.py

echo "==> [3/6] Comprobando paquetes Linux en dist/..."
RUTA_DEB="dist/fdc-skema_${VERSION}_amd64.deb"
RUTA_APPIMAGE="dist/FDC-SKEMA-${VERSION}-x86_64.AppImage"
if [[ "${RECONSTRUIR_PAQUETES:-0}" == "1" ]] || [[ ! -f "$RUTA_DEB" ]] || [[ ! -f "$RUTA_APPIMAGE" ]]; then
    ./empaquetado/construir_paquetes.sh
fi
(cd dist && sha256sum -c SHA256SUMS.txt)

echo "==> [4/6] Configurando remoto Git..."
if [[ -n "$URL_REMOTO" ]]; then
    if git remote get-url origin >/dev/null 2>&1; then
        git remote set-url origin "$URL_REMOTO"
    else
        git remote add origin "$URL_REMOTO"
    fi
fi
REMOTO_ACTIVO="$(git remote get-url origin 2>/dev/null || true)"

echo "==> [5/6] Preparando commit y etiqueta ${ETIQUETA}..."
if [[ -n "$(git status --porcelain)" ]]; then
    git add -A
    git commit -m "Lanzamiento FDC-SKEMA ${ETIQUETA}"
fi
git tag -a -f "${ETIQUETA}" -m "FDC-SKEMA ${ETIQUETA}"

echo "==> [6/6] Publicando en GitHub..."
if [[ -z "$REMOTO_ACTIVO" ]]; then
    echo "AVISO: no hay remoto 'origin' configurado. Pasa la URL de tu repositorio:"
    echo "  ./empaquetado/publicar_lanzamiento.sh git@github.com:USUARIO/REPOSITORIO.git ${ETIQUETA}"
    exit 0
fi

if [[ "$REMOTO_ACTIVO" == git@* ]] || [[ "$REMOTO_ACTIVO" == ssh://* ]]; then
    if ! ssh-add -l >/dev/null 2>&1; then
        if [[ -x /usr/bin/ksshaskpass ]] && { [[ -n "${WAYLAND_DISPLAY:-}" ]] || [[ -n "${DISPLAY:-}" ]]; }; then
            export SSH_ASKPASS="/usr/bin/ksshaskpass"
            export SSH_ASKPASS_REQUIRE="prefer"
            echo "    Usando /usr/bin/ksshaskpass para desbloquear tu llave SSH..."
        fi
    fi
fi

if ! { git push -u origin main && git push origin "${ETIQUETA}" --force; }; then
    echo ""
    echo "AVISO: no se pudo completar 'git push' (puede faltar desbloquear o autorizar tu llave SSH)."
    echo "       El remoto 'origin', el commit en 'main' y la etiqueta '${ETIQUETA}' quedaron listos localmente."
    echo "       Reintenta desde tu terminal con:"
    echo "         git push -u origin main && git push origin ${ETIQUETA} --force"
    exit 0
fi

if [[ -n "${GITHUB_TOKEN:-}" ]] && [[ "$REMOTO_ACTIVO" == *"github.com"* ]]; then
    echo "    Subiendo artefactos de dist/ directamente al Release vía API de GitHub..."
    ARCHIVOS_DIST=()
    for archivo in dist/*; do
        if [[ -f "$archivo" ]]; then
            ARCHIVOS_DIST+=("$archivo")
        fi
    done
    uv run python empaquetado/subir_release_github.py \
        --repositorio "$REMOTO_ACTIVO" \
        --etiqueta "$ETIQUETA" \
        --titulo "FDC-SKEMA ${ETIQUETA}" \
        --archivo-notas CHANGELOG.md \
        "${ARCHIVOS_DIST[@]}"
else
    echo "INFO: código y etiqueta ${ETIQUETA} enviados a GitHub."
    echo "      GitHub Actions construirá y publicará automáticamente los paquetes y la documentación."
    echo "      (Si defines GITHUB_TOKEN, este script también subirá dist/ directamente.)"
fi
