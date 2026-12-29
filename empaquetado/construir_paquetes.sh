#!/usr/bin/env bash
# Construye los paquetes distribuibles de FDC-SKEMA para Linux x86_64:
#   - dist/fdc-skema_0.1.0_amd64.deb
#   - dist/FDC-SKEMA-0.1.0-x86_64.AppImage
#   - dist/fdc-skema-0.1.0-linux-x86_64.tar.gz
#   - dist/fdc_skema-0.1.0-py3-none-any.whl + sdist
#   - dist/SHA256SUMS.txt
#
# Licencia: GNU GPLv3 — Copyright (c) 2026 FDC Electronics Software.
set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

echo "==> [1/6] Limpiando build/ y dist/ para FDC-SKEMA..."
for herramienta in uv dpkg-deb mksquashfs gcc strip readelf; do
    if ! command -v "$herramienta" >/dev/null 2>&1; then
        echo "ERROR: falta la herramienta requerida: $herramienta" >&2
        exit 1
    fi
done

PY_VENV="$RAIZ/.venv/bin/python"
if [[ ! -x "$PY_VENV" ]]; then
    echo "    Creando entorno .venv con uv (Python 3.13)..."
    uv sync --frozen --python 3.13 --python-preference only-managed
fi
VERSION="$("$PY_VENV" -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')"
APP_ID="com.fdcautos.skema"
ARCH_DEB="amd64"
ARCH_PORTABLE="x86_64"
OFFSET_SQFS=65536

DIR_BUILD="$RAIZ/build"
DIR_DIST="$RAIZ/dist"
DIR_BASE_RUNTIME="$DIR_BUILD/runtime-base"
DIR_RUNTIME="$DIR_BASE_RUNTIME/runtime"
DIR_DEB="$DIR_BUILD/deb-pkg"
DIR_APPDIR="$DIR_BUILD/FDC-SKEMA.AppDir"
DIR_TAR="$DIR_BUILD/fdc-skema-${VERSION}-linux-${ARCH_PORTABLE}"

echo "    Versión objetivo: ${VERSION}"
rm -rf "$DIR_BUILD" "$DIR_DIST"
mkdir -p "$DIR_BUILD" "$DIR_DIST" "$DIR_RUNTIME"

echo "==> [2/6] Construyendo wheel y sdist con uv..."
uv build --wheel --sdist --out-dir "$DIR_DIST"
RUTA_WHEEL="$(find "$DIR_DIST" -maxdepth 1 -name "fdc_skema-${VERSION}-*.whl" | head -n 1)"
if [[ -z "$RUTA_WHEEL" ]]; then
    echo "ERROR: no se encontró el archivo wheel generado." >&2
    exit 1
fi

echo "==> [3/6] Preparando entorno Python 3.13 autocontenido y podando Qt6..."
PY_REAL="$(readlink -f "$PY_VENV")"
PY_BASE="$(dirname "$(dirname "$PY_REAL")")"
PY_VER="$("$PY_VENV" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
SITE_VENV="$RAIZ/.venv/lib/python${PY_VER}/site-packages"
SITE_RT="$DIR_RUNTIME/lib/python${PY_VER}/site-packages"

mkdir -p "$DIR_RUNTIME/bin" "$DIR_RUNTIME/lib" "$SITE_RT"

# Copiar binarios y stdlib de Python standalone excluyendo utilidades de desarrollo
cp -a "$PY_BASE/bin/python${PY_VER}" "$DIR_RUNTIME/bin/python${PY_VER}"
ln -sf "python${PY_VER}" "$DIR_RUNTIME/bin/python3"
cp -a "$PY_BASE/lib/." "$DIR_RUNTIME/lib/"
rm -rf \
    "$DIR_RUNTIME/include" \
    "$DIR_RUNTIME/share" \
    "$DIR_RUNTIME/lib/pkgconfig" \
    "$DIR_RUNTIME/lib/python${PY_VER}/test" \
    "$DIR_RUNTIME/lib/python${PY_VER}/tkinter" \
    "$DIR_RUNTIME/lib/python${PY_VER}/idlelib" \
    "$DIR_RUNTIME/lib/python${PY_VER}/turtledemo" \
    "$DIR_RUNTIME/lib/python${PY_VER}/ensurepip" \
    "$DIR_RUNTIME/lib/python${PY_VER}/turtle.py" \
    "$DIR_RUNTIME/lib/python${PY_VER}/config-${PY_VER}"*
find "$DIR_RUNTIME/lib" -maxdepth 2 -name "libpython*.a" -delete 2>/dev/null || true

# Copiar exclusivamente las dependencias declaradas en pyproject.toml
for item in \
    PySide6 \
    shiboken6 \
    cryptography \
    cffi \
    pycparser \
    segno \
    pyside6-*.dist-info \
    pyside6_essentials-*.dist-info \
    pyside6_addons-*.dist-info \
    shiboken6-*.dist-info \
    cryptography-*.dist-info \
    cffi-*.dist-info \
    pycparser-*.dist-info \
    segno-*.dist-info; do
    for origen in "$SITE_VENV"/$item; do
        if [[ -e "$origen" ]]; then
            cp -a "$origen" "$SITE_RT/"
        fi
    done
done
for origen in "$SITE_VENV"/_cffi_backend*; do
    if [[ -e "$origen" ]]; then
        cp -a "$origen" "$SITE_RT/"
    fi
done

# Extraer fdc_skema desde la rueda limpia (nunca editable)
"$PY_VENV" - "$RUTA_WHEEL" "$SITE_RT" <<'PY'
import sys, zipfile
wheel, destino = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(wheel, "r") as zf:
    zf.extractall(destino)
PY

# Poda segura de PySide6 usando clausura transitiva DT_NEEDED exacta
"$PY_VENV" - "$SITE_RT" <<'PY'
import pathlib, re, shutil, subprocess, sys

site = pathlib.Path(sys.argv[1])
pyside = site / "PySide6"
qt = pyside / "Qt"
qt_lib = qt / "lib"
qt_plugins = qt / "plugins"

# 1. Conservar únicamente los módulos Python de PySide6 usados por FDC-SKEMA
modulos_ok = {
    "QtCore", "QtGui", "QtWidgets", "QtDBus", "QtNetwork", "QtPrintSupport", "QtSvg", "QtOpenGL",
    "QtMultimedia", "QtTextToSpeech",
}
for entrada in list(pyside.iterdir()):
    nombre = entrada.name
    if entrada.is_file() and (
        nombre.endswith(".pyi")
        or nombre in {"qmlls", "qmlformat", "qmllint", "assistant", "linguist", "designer", "lupdate", "lrelease", "balsam", "balsamui", "svgtoqml", "qsb", "instancer"}
    ):
        entrada.unlink()
    elif (
        entrada.is_file()
        and nombre.endswith(".abi3.so")
        and not nombre.startswith("lib")
    ):
        base = nombre.split(".abi3.so", 1)[0]
        if base not in modulos_ok:
            entrada.unlink()
    elif entrada.is_dir() and nombre in {"include", "typesystems", "glue", "scripts"}:
        shutil.rmtree(entrada)

# 2. Eliminar recursos Qt pesados no usados (QML, WebEngine, 3D, Multimedia, etc.)
for sub in ("qml", "libexec", "resources", "phrasebooks"):
    carpeta = qt / sub
    if carpeta.exists():
        shutil.rmtree(carpeta)

# 3. Conservar únicamente directorios de plugins necesarios en Wayland/X11/PDF/TLS/SVG
plugins_ok = {
    "platforms",
    "platformthemes",
    "platforminputcontexts",
    "iconengines",
    "imageformats",
    "printsupport",
    "tls",
    "egldeviceintegrations",
    "xcbglintegrations",
    "wayland-decoration-client",
    "wayland-graphics-integration-client",
    "wayland-shell-integration",
    "generic",
    "multimedia",
    "texttospeech",
}
if qt_plugins.exists():
    for d in list(qt_plugins.iterdir()):
        if d.is_dir() and d.name not in plugins_ok:
            shutil.rmtree(d)

# 4. Calcular clausura transitiva exacta de bibliotecas DT_NEEDED en PySide6/Qt/lib
raices = []
for mod in sorted(modulos_ok):
    cand = pyside / f"{mod}.abi3.so"
    if cand.exists():
        raices.append(cand)
for pat in ("libpyside6*.so*", "libshiboken6*.so*"):
    raices.extend(pyside.glob(pat))
    raices.extend((site / "shiboken6").glob(pat))
raices.extend(qt_lib.glob("libQt6PrintSupport.so*"))
if qt_plugins.exists():
    for d in plugins_ok:
        dp = qt_plugins / d
        if dp.exists():
            raices.extend(dp.glob("*.so*"))

necesarias = set()
cola = list(raices)
visitados = set()
while cola:
    archivo = cola.pop()
    if archivo in visitados or not archivo.exists():
        continue
    visitados.add(archivo)
    try:
        salida = subprocess.check_output(
            ["readelf", "-d", str(archivo)],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        continue
    for coincidencia in re.finditer(r"\[(lib[^\]]+\.so[^\]]*)\]", salida):
        lib = coincidencia.group(1)
        cand_lib = qt_lib / lib
        if cand_lib.exists() and cand_lib.name not in necesarias:
            necesarias.add(cand_lib.name)
            real = cand_lib.resolve()
            if real.parent == qt_lib.resolve():
                necesarias.add(real.name)
            cola.append(cand_lib)

# Mantener también symlinks en Qt/lib cuyo destino esté en necesarias
conservar = set(necesarias)
for item in list(qt_lib.iterdir()):
    if item.is_symlink():
        destino = item.resolve()
        if destino.parent == qt_lib.resolve() and destino.name in necesarias:
            conservar.add(item.name)

eliminadas = 0
for item in list(qt_lib.iterdir()):
    if item.name not in conservar:
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()
        eliminadas += 1

# Conservar traducciones solo de español/inglés base en Qt
tr_dir = qt / "translations"
if tr_dir.exists():
    for tr in list(tr_dir.iterdir()):
        if tr.is_file() and not (
            tr.name.endswith("_es.qm")
            or tr.name.endswith("_en.qm")
            or tr.name.startswith("qt_es")
            or tr.name.startswith("qtbase_es")
        ):
            tr.unlink()

print(f"    Qt libs conservadas: {len(conservar)} | eliminadas: {eliminadas}")
PY

# Lanzador del runtime autocontenido
cat > "$DIR_RUNTIME/bin/fdc-skema" <<EOF
#!/usr/bin/env bash
set -euo pipefail
RT_DIR="\$(cd "\$(dirname "\${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
exec "\$RT_DIR/bin/python${PY_VER}" -m fdc_skema "\$@"
EOF
chmod 0755 "$DIR_RUNTIME/bin/fdc-skema"

# Precompilar bytecode de fdc_skema
"$DIR_RUNTIME/bin/python${PY_VER}" -m compileall -q "$SITE_RT/fdc_skema"

# Generar icono PNG 256x256 con el propio Qt (sin Pillow)
QT_QPA_PLATFORM=offscreen "$DIR_RUNTIME/bin/python${PY_VER}" - "$DIR_BUILD/${APP_ID}.png" <<'PY'
import sys
from PySide6.QtWidgets import QApplication
from fdc_skema import crear_icono_skema

app = QApplication([])
icono = crear_icono_skema()
pixmap = icono.pixmap(256, 256)
assert not pixmap.isNull(), "El icono generado es nulo."
assert pixmap.save(sys.argv[1], "PNG"), "No se pudo guardar el icono PNG."
PY

# Autoverificación del runtime podado
echo "    Autoverificando runtime podado..."
SALIDA_VER="$(QT_QPA_PLATFORM=offscreen "$DIR_RUNTIME/bin/fdc-skema" --version)"
echo "    -> $SALIDA_VER"
QT_QPA_PLATFORM=offscreen "$DIR_RUNTIME/bin/python${PY_VER}" -c '
import fdc_skema
from PySide6 import QtCore, QtGui, QtWidgets, QtDBus, QtNetwork, QtPrintSupport
import cryptography, segno
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PySide6.QtWidgets import QApplication
app = QApplication([])
assert app is not None
print("    -> Importación y arranque Qt6 offscreen verificados.")
'

echo "    Tamaño del runtime autocontenido: $(du -sh "$DIR_RUNTIME" | cut -f1)"

# ---------------------------------------------------------------------------
# 4. Paquete nativo Debian/Ubuntu/Kubuntu (.deb)
# ---------------------------------------------------------------------------
echo "==> [4/6] Construyendo paquete .deb (${ARCH_DEB})..."
mkdir -p \
    "$DIR_DEB/DEBIAN" \
    "$DIR_DEB/opt/fdc-skema" \
    "$DIR_DEB/usr/bin" \
    "$DIR_DEB/usr/share/applications" \
    "$DIR_DEB/usr/share/icons/hicolor/scalable/apps" \
    "$DIR_DEB/usr/share/icons/hicolor/256x256/apps" \
    "$DIR_DEB/usr/share/metainfo"

cp -a "$DIR_RUNTIME" "$DIR_DEB/opt/fdc-skema/runtime"
cp -a "$RAIZ/LICENSE" "$RAIZ/README.md" "$DIR_DEB/opt/fdc-skema/"

cat > "$DIR_DEB/usr/bin/fdc-skema" <<'EOF'
#!/usr/bin/env bash
exec /opt/fdc-skema/runtime/bin/fdc-skema "$@"
EOF
chmod 0755 "$DIR_DEB/usr/bin/fdc-skema"

cp -a "$RAIZ/empaquetado/${APP_ID}.svg" "$DIR_DEB/usr/share/icons/hicolor/scalable/apps/${APP_ID}.svg"
cp -a "$DIR_BUILD/${APP_ID}.png" "$DIR_DEB/usr/share/icons/hicolor/256x256/apps/${APP_ID}.png"
cp -a "$RAIZ/empaquetado/${APP_ID}.metainfo.xml" "$DIR_DEB/usr/share/metainfo/${APP_ID}.metainfo.xml"

cat > "$DIR_DEB/usr/share/applications/${APP_ID}.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=FDC-SKEMA
GenericName=Agenda y Finanzas
Comment=Agenda diaria, finanzas personales y contabilidad PyME con bóveda cifrada local
Exec=/usr/bin/fdc-skema --alternar-agenda
Icon=${APP_ID}
Terminal=false
Categories=Office;Finance;Utility;
Keywords=agenda;calendario;finanzas;contabilidad;boveda;presupuesto;
StartupWMClass=FDC-SKEMA
X-GNOME-UsesNotifications=true
X-KDE-Shortcuts=Ctrl+Alt+A
Actions=AlternarAgenda;TraerFrente;EnviarFondo;AbrirPersonal;AbrirNegocio;DictarVoz;

[Desktop Action AlternarAgenda]
Name=Alternar agenda FDC-SKEMA
Exec=/usr/bin/fdc-skema --alternar-agenda
X-KDE-Shortcuts=Ctrl+Alt+A

[Desktop Action TraerFrente]
Name=Traer widget encima
Exec=/usr/bin/fdc-skema --traer-frente
X-KDE-Shortcuts=Ctrl+Alt+S

[Desktop Action EnviarFondo]
Name=Enviar widget al fondo
Exec=/usr/bin/fdc-skema --enviar-fondo
X-KDE-Shortcuts=Ctrl+Alt+F

[Desktop Action AbrirPersonal]
Name=Abrir ambito Personal
Exec=/usr/bin/fdc-skema --abrir-personal
X-KDE-Shortcuts=Ctrl+Alt+1

[Desktop Action AbrirNegocio]
Name=Abrir ambito Negocio
Exec=/usr/bin/fdc-skema --abrir-negocio
X-KDE-Shortcuts=Ctrl+Alt+2

[Desktop Action DictarVoz]
Name=Comando de asistencia por voz
Exec=/usr/bin/fdc-skema --dictar-voz
X-KDE-Shortcuts=Ctrl+Alt+M
EOF

TAM_KB="$(du -sk "$DIR_DEB/opt" "$DIR_DEB/usr" | awk '{s+=$1} END {print s}')"
cat > "$DIR_DEB/DEBIAN/control" <<EOF
Package: fdc-skema
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH_DEB}
Installed-Size: ${TAM_KB}
Maintainer: FDC Electronics Software <fdcprogramer@users.noreply.github.com>
Homepage: https://github.com/fdcprogramer/FDC-SKEMA
Depends: libc6 (>= 2.34), libstdc++6, libgl1, libegl1, libdbus-1-3, libxkbcommon0, libxkbcommon-x11-0, libxcb1, libxcb-cursor0 | libxcb-util1, libfontconfig1, libfreetype6, libglib2.0-bin, libx11-6, libx11-xcb1, libwayland-client0
Recommends: libwayland-egl1, xdg-desktop-portal, libpulse0 | pipewire-pulse, speech-dispatcher, libcups2t64 | libcups2, cups-client
Description: Agenda diaria, finanzas personales y contabilidad PyME con bóveda cifrada
 FDC-SKEMA unifica widget de calendario flotante translúcido, itinerario horario,
 finanzas personales, contabilidad/operación PyME, calculadora contable en
 precisión Decimal exacta, evaluador bancario de capacidad de endeudamiento
 (DTI/DSCR), monedas libres y bóveda cifrada local (Argon2id + AES-256-GCM + 2FA TOTP).
 Desarrollado por FDC Electronics Software bajo licencia GNU GPLv3.
EOF

cat > "$DIR_DEB/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
exit 0
EOF
chmod 0755 "$DIR_DEB/DEBIAN/postinst"

cat > "$DIR_DEB/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database -q /usr/share/applications || true
    fi
    if command -v gtk-update-icon-cache >/dev/null 2>&1; then
        gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
    fi
fi
exit 0
EOF
chmod 0755 "$DIR_DEB/DEBIAN/postrm"

RUTA_DEB="$DIR_DIST/fdc-skema_${VERSION}_${ARCH_DEB}.deb"
dpkg-deb --root-owner-group -Zxz --build "$DIR_DEB" "$RUTA_DEB"

# ---------------------------------------------------------------------------
# 5. Paquete universal AppImage Tipo 2 (sin dependencia de libfuse2)
# ---------------------------------------------------------------------------
echo "==> [5/6] Construyendo AppImage universal (${ARCH_PORTABLE})..."
RUNTIME_BIN="$DIR_BUILD/runtime_appimage"
RUNTIME_PAD="$DIR_BUILD/runtime_appimage_pad.bin"
PAYLOAD_SQFS="$DIR_BUILD/payload.sqfs"

gcc -O2 -Wall -Wextra -Werror -DVERSION_RUNTIME="\"${VERSION}\"" -o "$RUNTIME_BIN" "$RAIZ/empaquetado/runtime_appimage.c"
strip "$RUNTIME_BIN"
TAM_RT="$(wc -c < "$RUNTIME_BIN")"
if (( TAM_RT > OFFSET_SQFS )); then
    echo "ERROR: runtime_appimage excede ${OFFSET_SQFS} bytes (${TAM_RT})." >&2
    exit 1
fi

"$PY_VENV" - "$RUNTIME_BIN" "$RUNTIME_PAD" "$OFFSET_SQFS" <<'PY'
import pathlib, sys
src, dst, offset = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), int(sys.argv[3])
datos = bytearray(src.read_bytes())
assert datos[:4] == b"\x7fELF" and datos[4] == 2, "El runtime no es ELF64."
# Firma mágica AppImage Type 2 (AI\x02) en bytes 8..10
datos[8:11] = b"AI\x02"
if len(datos) < offset:
    datos.extend(b"\x00" * (offset - len(datos)))
dst.write_bytes(datos)
PY

mkdir -p \
    "$DIR_APPDIR/usr/share/icons/hicolor/scalable/apps" \
    "$DIR_APPDIR/usr/share/icons/hicolor/256x256/apps" \
    "$DIR_APPDIR/usr/share/metainfo"

cp -a "$DIR_RUNTIME" "$DIR_APPDIR/usr/runtime"
cp -a "$RAIZ/empaquetado/${APP_ID}.svg" "$DIR_APPDIR/${APP_ID}.svg"
cp -a "$RAIZ/empaquetado/${APP_ID}.svg" "$DIR_APPDIR/usr/share/icons/hicolor/scalable/apps/${APP_ID}.svg"
cp -a "$DIR_BUILD/${APP_ID}.png" "$DIR_APPDIR/usr/share/icons/hicolor/256x256/apps/${APP_ID}.png"
cp -a "$DIR_BUILD/${APP_ID}.png" "$DIR_APPDIR/.DirIcon"
cp -a "$RAIZ/empaquetado/${APP_ID}.metainfo.xml" "$DIR_APPDIR/usr/share/metainfo/${APP_ID}.metainfo.xml"

cat > "$DIR_APPDIR/${APP_ID}.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=FDC-SKEMA
GenericName=Agenda y Finanzas
Comment=Agenda diaria, finanzas personales y contabilidad PyME con bóveda cifrada local
Exec=fdc-skema
Icon=${APP_ID}
Terminal=false
Categories=Office;Finance;Utility;
StartupWMClass=FDC-SKEMA
X-AppImage-Version=${VERSION}
EOF

cat > "$DIR_APPDIR/AppRun" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export XDG_DATA_DIRS="$HERE/usr/share:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
exec "$HERE/usr/runtime/bin/fdc-skema" "$@"
EOF
chmod 0755 "$DIR_APPDIR/AppRun"

mksquashfs "$DIR_APPDIR" "$PAYLOAD_SQFS" -root-owned -noappend -comp xz -no-progress >/dev/null
RUTA_APPIMAGE="$DIR_DIST/FDC-SKEMA-${VERSION}-${ARCH_PORTABLE}.AppImage"
cat "$RUNTIME_PAD" "$PAYLOAD_SQFS" > "$RUTA_APPIMAGE"
chmod 0755 "$RUTA_APPIMAGE"

# ---------------------------------------------------------------------------
# 6. Archivo portable .tar.gz y sumas SHA-256
# ---------------------------------------------------------------------------
echo "==> [6/6] Construyendo archivo portable .tar.gz y SHA256SUMS.txt..."
mkdir -p "$DIR_TAR"
cp -a "$DIR_RUNTIME" "$DIR_TAR/runtime"
cp -a "$RAIZ/LICENSE" "$RAIZ/README.md" "$DIR_TAR/"
cp -a "$RAIZ/empaquetado/${APP_ID}.svg" "$DIR_BUILD/${APP_ID}.png" "$DIR_TAR/"
cat > "$DIR_TAR/fdc-skema" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$BASE/runtime/bin/fdc-skema" "$@"
EOF
chmod 0755 "$DIR_TAR/fdc-skema"
tar -C "$DIR_BUILD" -czf "$DIR_DIST/fdc-skema-${VERSION}-linux-${ARCH_PORTABLE}.tar.gz" "$(basename "$DIR_TAR")"

(
    cd "$DIR_DIST"
    sha256sum \
        "fdc-skema_${VERSION}_${ARCH_DEB}.deb" \
        "FDC-SKEMA-${VERSION}-${ARCH_PORTABLE}.AppImage" \
        "fdc-skema-${VERSION}-linux-${ARCH_PORTABLE}.tar.gz" \
        "$(basename "$RUTA_WHEEL")" \
        > SHA256SUMS.txt
)

echo ""
echo "=================================================================="
echo "Paquetes generados en dist/:"
ls -lh "$DIR_DIST"
echo "=================================================================="
