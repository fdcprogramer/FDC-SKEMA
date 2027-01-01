"""Funciones de seguridad para bóveda cifrada y autenticación TOTP (RFC 6238)."""

from __future__ import annotations

import base64
import ctypes
import hashlib
import hmac
import io
import os
import struct
import time
import urllib.parse
from dataclasses import dataclass

import segno
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from PySide6.QtGui import QPixmap

ENCABEZADO_BOVEDA_V2 = b"FDCSKEMA2"
LONGITUD_SAL = 16
LONGITUD_NONCE = 12
LONGITUD_ETIQUETA_GCM = 16
LONGITUD_MINIMA_PAQUETE = LONGITUD_SAL + LONGITUD_NONCE + LONGITUD_ETIQUETA_GCM


def endurecer_proceso_linux() -> None:
    os.umask(0o077)
    try:
        ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)
    except (OSError, AttributeError):
        return


def limpiar_secreto_memoria(bufer: bytearray | None) -> None:
    if bufer is None:
        return
    for indice in range(len(bufer)):
        bufer[indice] = 0
    bufer.clear()


@dataclass(frozen=True)
class PaqueteCifrado:
    sal: bytes
    nonce: bytes
    cifrado: bytes
    encabezado: bytes = b""

    def datos_asociados(self) -> bytes | None:
        if self.encabezado == ENCABEZADO_BOVEDA_V2:
            return self.encabezado + self.sal + self.nonce
        return None

    def serializar(self) -> bytes:
        return self.encabezado + self.sal + self.nonce + self.cifrado

    @classmethod
    def desde_bytes(cls, datos: bytes) -> "PaqueteCifrado":
        if len(datos) < LONGITUD_MINIMA_PAQUETE:
            raise ValueError("Paquete cifrado inválido o incompleto")
        if datos.startswith(ENCABEZADO_BOVEDA_V2):
            largo_enc = len(ENCABEZADO_BOVEDA_V2)
            if len(datos) < largo_enc + LONGITUD_MINIMA_PAQUETE:
                raise ValueError("Paquete cifrado v2 inválido o incompleto")
            cuerpo = datos[largo_enc:]
            return cls(
                sal=cuerpo[:LONGITUD_SAL],
                nonce=cuerpo[LONGITUD_SAL : LONGITUD_SAL + LONGITUD_NONCE],
                cifrado=cuerpo[LONGITUD_SAL + LONGITUD_NONCE :],
                encabezado=ENCABEZADO_BOVEDA_V2,
            )
        return cls(
            sal=datos[:LONGITUD_SAL],
            nonce=datos[LONGITUD_SAL : LONGITUD_SAL + LONGITUD_NONCE],
            cifrado=datos[LONGITUD_SAL + LONGITUD_NONCE :],
            encabezado=b"",
        )


def derivar_clave_argon2id(contrasena: str, sal: bytes) -> bytes:
    if not contrasena:
        raise ValueError("La contraseña maestra no puede estar vacía")
    if len(sal) != LONGITUD_SAL:
        raise ValueError("La sal debe medir exactamente 16 bytes")
    derivador = Argon2id(
        salt=sal,
        length=32,
        iterations=3,
        lanes=4,
        memory_cost=64 * 1024,
    )
    return derivador.derive(contrasena.encode("utf-8"))


def cifrar_con_clave(clave: bytes, sal: bytes, plano: bytes) -> bytes:
    if len(clave) != 32:
        raise ValueError("La clave AES-256 debe medir exactamente 32 bytes")
    if len(sal) != LONGITUD_SAL:
        raise ValueError("La sal debe medir exactamente 16 bytes")
    nonce = os.urandom(LONGITUD_NONCE)
    datos_asociados = ENCABEZADO_BOVEDA_V2 + sal + nonce
    cifrado = AESGCM(clave).encrypt(nonce, plano, datos_asociados)
    return PaqueteCifrado(
        sal=sal,
        nonce=nonce,
        cifrado=cifrado,
        encabezado=ENCABEZADO_BOVEDA_V2,
    ).serializar()


def descifrar_paquete_con_clave(contrasena: str, paquete: bytes) -> tuple[bytes, bytes, bytes]:
    datos = PaqueteCifrado.desde_bytes(paquete)
    clave = derivar_clave_argon2id(contrasena, datos.sal)
    datos_asociados = datos.datos_asociados()
    plano = AESGCM(clave).decrypt(datos.nonce, datos.cifrado, datos_asociados)
    return plano, clave, datos.sal


def cifrar_bytes(contrasena: str, plano: bytes) -> bytes:
    sal = os.urandom(LONGITUD_SAL)
    clave = derivar_clave_argon2id(contrasena, sal)
    return cifrar_con_clave(clave, sal, plano)


def descifrar_bytes(contrasena: str, paquete: bytes) -> bytes:
    plano, _clave, _sal = descifrar_paquete_con_clave(contrasena, paquete)
    return plano


def generar_secreto_totp() -> str:
    return base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")


def generar_codigo_totp(secreto_base32: str, instante: int | None = None, periodo: int = 30) -> str:
    limpio = secreto_base32.strip().replace(" ", "").upper()
    if not limpio:
        raise ValueError("El secreto TOTP está vacío")
    instante_real = (time.time_ns() // 1_000_000_000) if instante is None else int(instante)
    contador = instante_real // periodo
    relleno = "=" * ((8 - (len(limpio) % 8)) % 8)
    clave = base64.b32decode(limpio + relleno)
    mensaje = struct.pack(">Q", contador)
    resumen = hmac.new(clave, mensaje, hashlib.sha1).digest()
    desplazamiento = resumen[-1] & 0x0F
    binario = struct.unpack(">I", resumen[desplazamiento : desplazamiento + 4])[0] & 0x7FFFFFFF
    return f"{binario % 1_000_000:06d}"


def verificar_codigo_totp(
    secreto_base32: str,
    codigo_usuario: str,
    instante: int | None = None,
    periodo: int = 30,
    ventana: int = 1,
) -> bool:
    limpio = codigo_usuario.strip().replace(" ", "")
    if len(limpio) != 6 or not limpio.isdigit():
        return False
    instante_base = (time.time_ns() // 1_000_000_000) if instante is None else int(instante)
    coincide = False
    for paso in range(-max(0, ventana), max(0, ventana) + 1):
        esperado = generar_codigo_totp(
            secreto_base32,
            instante=instante_base + (paso * periodo),
            periodo=periodo,
        )
        if hmac.compare_digest(esperado, limpio):
            coincide = True
    return coincide


def construir_uri_totp(secreto: str, cuenta: str = "usuario", emisor: str = "FDC-SKEMA") -> str:
    etiqueta_codificada = urllib.parse.quote(f"{emisor}:{cuenta}", safe=":")
    emisor_codificado = urllib.parse.quote(emisor, safe="")
    secreto_limpio = secreto.strip().replace(" ", "").upper()
    return (
        f"otpauth://totp/{etiqueta_codificada}"
        f"?secret={secreto_limpio}&issuer={emisor_codificado}&algorithm=SHA1&digits=6&period=30"
    )


def generar_qr_totp_en_memoria(uri: str) -> QPixmap:
    flujo_memoria = io.BytesIO()
    segno.make(uri, micro=False).save(flujo_memoria, kind="png", scale=5)
    imagen_qr = QPixmap()
    imagen_qr.loadFromData(flujo_memoria.getvalue(), "PNG")
    return imagen_qr


__all__ = [
    "ENCABEZADO_BOVEDA_V2",
    "InvalidTag",
    "LONGITUD_MINIMA_PAQUETE",
    "LONGITUD_NONCE",
    "LONGITUD_SAL",
    "PaqueteCifrado",
    "cifrar_bytes",
    "cifrar_con_clave",
    "construir_uri_totp",
    "derivar_clave_argon2id",
    "descifrar_bytes",
    "descifrar_paquete_con_clave",
    "endurecer_proceso_linux",
    "generar_codigo_totp",
    "generar_qr_totp_en_memoria",
    "generar_secreto_totp",
    "limpiar_secreto_memoria",
    "verificar_codigo_totp",
]
