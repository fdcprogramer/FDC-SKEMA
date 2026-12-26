# Política de Seguridad — FDC-SKEMA

## Modelo de seguridad (Modo Búnker)

**FDC-SKEMA** está diseñada bajo el principio de privacidad local por defecto:

- **Endurecimiento del proceso Linux:** aplica `os.umask(0o077)` (permisos privados `0600` / `0700`) y `prctl(PR_SET_DUMPABLE, 0)` al iniciar para bloquear volcados de memoria de otros procesos de usuario.
- **Bóveda cifrada local:** derivación de clave con `Argon2id` (`memory_cost = 65536` KiB, `iterations = 3`, `lanes = 4`, sal de 16 bytes) y cifrado autenticado `AES-256-GCM` (`nonce` aleatorio de 12 bytes) con escritura atómica (`tempfile` `0600` + `os.replace`).
- **Base en RAM anti-WAL:** con la bóveda desbloqueada mantiene una única conexión SQLite persistente `:memory:`, verifica el encabezado anti-WAL (`bytes 18 y 19 == 1`) antes de migrar o restaurar, y re-cifra atómicamente tras cada escritura confirmada.
- **Autenticación 2FA TOTP (RFC 6238):** secreto Base32 de 160 bits almacenado únicamente dentro de la bóveda cifrada; código QR PNG generado en memoria pura con `segno`.
- **Compuerta de red e IA:** toda salida HTTP pasa por `CompuertaRed` (apagada por defecto). Los 3 interruptores del motor de IA (`analisis`, `agenda`, `notificaciones`) inician apagados y la clave API jamás se escribe en `ajustes.json`.
- **IPC local privado:** socket Unix en `$XDG_RUNTIME_DIR/fdc-skema.sock` con permisos `0600`.

## Versiones con soporte

| Versión | Soporte |
|---|---|
| `0.1.x` | Activo |

## Reportar una vulnerabilidad

Por favor, **no** abras un *Issue* público para fallos de seguridad. Usa **Security → Report a vulnerability** (*GitHub Security Advisories*) en el repositorio o contacta de forma privada a **FDC Electronics Software** (`fdcprogramer`) incluyendo:
- Descripción técnica del problema y pasos para reproducirlo.
- Versión de FDC-SKEMA, distribución Linux y sesión gráfica (Wayland / X11).
- Impacto estimado.
