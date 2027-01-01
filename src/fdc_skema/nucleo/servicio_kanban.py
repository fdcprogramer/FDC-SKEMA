"""Servicio de Tablero Kanban compacto (Personal y Negocio) y Archivo Histórico."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from fdc_skema.nucleo.base_datos import GestorBaseDatos

COLUMNAS_KANBAN: dict[str, tuple[str, str, str]] = {
    "personal": ("por_ejecutar", "ejecutandose", "terminadas"),
    "negocio": ("por_empezar", "en_ejecucion", "terminado"),
}

ETIQUETAS_COLUMNA_KANBAN: dict[str, str] = {
    "por_ejecutar": "Por ejecutar",
    "ejecutandose": "Ejecutándose",
    "terminadas": "Terminadas",
    "por_empezar": "Por empezar",
    "en_ejecucion": "En ejecución",
    "terminado": "Terminado",
}

PRIORIDADES_KANBAN = ("normal", "alta", "urgente")


def _ahora_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _normalizar_ambito(ambito: str) -> str:
    limpio = str(ambito or "personal").strip().lower()
    if limpio not in COLUMNAS_KANBAN:
        raise ValueError("El ámbito Kanban debe ser 'personal' o 'negocio'.")
    return limpio


def _mes_actual() -> str:
    hoy = date.today()
    return f"{hoy.year:04d}-{hoy.month:02d}"


def _validar_mes_referencia(mes: str) -> str:
    limpio = str(mes or "").strip() or _mes_actual()
    if len(limpio) != 7 or limpio[4] != "-":
        raise ValueError("El mes de referencia debe tener formato AAAA-MM.")
    anio = int(limpio[:4])
    num_mes = int(limpio[5:7])
    if not (2000 <= anio <= 2100 and 1 <= num_mes <= 12):
        raise ValueError("El mes de referencia está fuera de rango.")
    return f"{anio:04d}-{num_mes:02d}"


class ServicioKanban:
    """Gestiona tarjetas Kanban activas (3 columnas) y el Archivo Histórico."""

    def __init__(self, gestor_bd: GestorBaseDatos) -> None:
        self.gestor_bd = gestor_bd

    def crear_tarjeta(
        self,
        ambito: str,
        titulo: str,
        columna: str = "",
        mes_referencia: str = "",
        prioridad: str = "normal",
        detalle: str = "",
        fecha_limite: str = "",
        contacto_id: int | None = None,
        documento_id: int | None = None,
        registro_incompleto_id: int | None = None,
    ) -> int:
        ambito_l = _normalizar_ambito(ambito)
        titulo_l = str(titulo or "").strip()
        if not titulo_l:
            raise ValueError("El título de la tarjeta Kanban no puede estar vacío.")
        columnas = COLUMNAS_KANBAN[ambito_l]
        col_l = str(columna or "").strip().lower() or columnas[0]
        if col_l not in columnas:
            raise ValueError(f"Columna inválida para {ambito_l}: {col_l}.")
        prio_l = str(prioridad or "normal").strip().lower()
        if prio_l not in PRIORIDADES_KANBAN:
            prio_l = "normal"
        mes_l = _validar_mes_referencia(mes_referencia)
        fecha_lim = str(fecha_limite or "").strip()[:10]
        if fecha_lim:
            date.fromisoformat(fecha_lim)

        with self.gestor_bd.conectar() as conexion:
            fila_ord = conexion.execute(
                """
                SELECT COALESCE(MAX(orden), 0) AS max_orden
                FROM tablero_kanban
                WHERE ambito = ? AND columna = ? AND archivado = 0;
                """,
                (ambito_l, col_l),
            ).fetchone()
            nuevo_orden = int(fila_ord["max_orden"] or 0) + 1
            cur = conexion.execute(
                """
                INSERT INTO tablero_kanban (
                    ambito, titulo, detalle, columna, mes_referencia, prioridad,
                    fecha_limite, contacto_id, documento_id, registro_incompleto_id,
                    orden, archivado, fecha_archivado, creado_en
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '', ?);
                """,
                (
                    ambito_l,
                    titulo_l,
                    str(detalle or "").strip(),
                    col_l,
                    mes_l,
                    prio_l,
                    fecha_lim,
                    int(contacto_id) if contacto_id else None,
                    int(documento_id) if documento_id else None,
                    int(registro_incompleto_id) if registro_incompleto_id else None,
                    nuevo_orden,
                    _ahora_iso(),
                ),
            )
            return int(cur.lastrowid or 0)

    def editar_tarjeta(
        self,
        id_tarjeta: int,
        titulo: str | None = None,
        detalle: str | None = None,
        prioridad: str | None = None,
        fecha_limite: str | None = None,
        contacto_id: int | None = None,
        documento_id: int | None = None,
        actualizar_vinculos: bool = False,
    ) -> None:
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT * FROM tablero_kanban WHERE id = ?;", (int(id_tarjeta),)
            ).fetchone()
            if fila is None:
                raise ValueError("La tarjeta Kanban indicada no existe.")
            nuevo_titulo = str(fila["titulo"]) if titulo is None else str(titulo).strip()
            if not nuevo_titulo:
                raise ValueError("El título de la tarjeta Kanban no puede estar vacío.")
            nuevo_detalle = str(fila["detalle"]) if detalle is None else str(detalle).strip()
            nueva_prio = str(fila["prioridad"]) if prioridad is None else str(prioridad).strip().lower()
            if nueva_prio not in PRIORIDADES_KANBAN:
                nueva_prio = "normal"
            nueva_fecha = str(fila["fecha_limite"]) if fecha_limite is None else str(fecha_limite).strip()[:10]
            if nueva_fecha:
                date.fromisoformat(nueva_fecha)
            c_id = (int(contacto_id) if contacto_id else None) if actualizar_vinculos else fila["contacto_id"]
            d_id = (int(documento_id) if documento_id else None) if actualizar_vinculos else fila["documento_id"]
            conexion.execute(
                """
                UPDATE tablero_kanban
                SET titulo = ?, detalle = ?, prioridad = ?, fecha_limite = ?,
                    contacto_id = ?, documento_id = ?
                WHERE id = ?;
                """,
                (nuevo_titulo, nuevo_detalle, nueva_prio, nueva_fecha, c_id, d_id, int(id_tarjeta)),
            )

    def mover_tarjeta(self, id_tarjeta: int, destino: int | str) -> str:
        """Mueve una tarjeta por desplazamiento (-1/+1) o nombre de columna destino."""
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT id, ambito, columna FROM tablero_kanban WHERE id = ?;",
                (int(id_tarjeta),),
            ).fetchone()
            if fila is None:
                raise ValueError("La tarjeta Kanban indicada no existe.")
            ambito = str(fila["ambito"])
            columnas = COLUMNAS_KANBAN[ambito]
            col_actual = str(fila["columna"])
            idx_actual = columnas.index(col_actual) if col_actual in columnas else 0

            if isinstance(destino, int):
                nuevo_idx = max(0, min(len(columnas) - 1, idx_actual + destino))
                nueva_col = columnas[nuevo_idx]
            else:
                nueva_col = str(destino).strip().lower()
                if nueva_col not in columnas:
                    raise ValueError(f"Columna destino inválida: {nueva_col}.")

            if nueva_col == col_actual:
                return col_actual

            fila_ord = conexion.execute(
                """
                SELECT COALESCE(MAX(orden), 0) AS max_orden
                FROM tablero_kanban
                WHERE ambito = ? AND columna = ? AND archivado = 0;
                """,
                (ambito, nueva_col),
            ).fetchone()
            nuevo_orden = int(fila_ord["max_orden"] or 0) + 1
            conexion.execute(
                "UPDATE tablero_kanban SET columna = ?, orden = ? WHERE id = ?;",
                (nueva_col, nuevo_orden, int(id_tarjeta)),
            )
            return nueva_col

    def listar_tarjetas_activas(
        self,
        ambito: str,
        mes_referencia: str = "",
        texto: str = "",
    ) -> list[dict[str, Any]]:
        ambito_l = _normalizar_ambito(ambito)
        sql = """
            SELECT k.*,
                   c.nombre AS contacto_nombre,
                   d.numero_correlativo AS documento_correlativo,
                   rfi.completado AS incompleto_resuelto,
                   rfi.monto AS incompleto_monto,
                   rfi.codigo_moneda AS incompleto_moneda,
                   rfi.tipo AS incompleto_tipo,
                   rfi.fecha AS incompleto_fecha
            FROM tablero_kanban k
            LEFT JOIN contactos c ON c.id = k.contacto_id
            LEFT JOIN documentos d ON d.id = k.documento_id
            LEFT JOIN registros_financieros_incompletos rfi ON rfi.id = k.registro_incompleto_id
            WHERE k.ambito = ? AND k.archivado = 0
        """
        parametros: list[Any] = [ambito_l]
        if mes_referencia.strip():
            sql += " AND k.mes_referencia = ?"
            parametros.append(_validar_mes_referencia(mes_referencia))
        if texto.strip():
            patron = f"%{texto.strip()}%"
            sql += " AND (k.titulo LIKE ? OR k.detalle LIKE ?)"
            parametros.extend([patron, patron])
        sql += " ORDER BY k.orden ASC, k.id ASC;"
        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(sql, parametros).fetchall()
        return [dict(r) for r in filas]

    def traer_pendientes_meses_anteriores(self, mes_destino: str) -> int:
        """En ámbito personal, traslada al mes destino los asuntos no terminados previos."""
        mes_dest = _validar_mes_referencia(mes_destino)
        with self.gestor_bd.conectar() as conexion:
            cur = conexion.execute(
                """
                UPDATE tablero_kanban
                SET mes_referencia = ?
                WHERE ambito = 'personal'
                  AND archivado = 0
                  AND columna != 'terminadas'
                  AND mes_referencia < ?;
                """,
                (mes_dest, mes_dest),
            )
            return int(cur.rowcount or 0)

    def archivar_tarjeta(self, id_tarjeta: int) -> None:
        hoy = date.today().isoformat()
        with self.gestor_bd.conectar() as conexion:
            fila = conexion.execute(
                "SELECT id, ambito, columna FROM tablero_kanban WHERE id = ?;",
                (int(id_tarjeta),),
            ).fetchone()
            if fila is None:
                raise ValueError("La tarjeta Kanban indicada no existe.")
            columna_final = COLUMNAS_KANBAN[str(fila["ambito"])][2]
            if str(fila["columna"]) != columna_final:
                raise ValueError("Solo pueden archivarse elementos en la columna final.")
            conexion.execute(
                "UPDATE tablero_kanban SET archivado = 1, fecha_archivado = ? WHERE id = ?;",
                (hoy, int(id_tarjeta)),
            )

    def archivar_terminadas(self, ambito: str, mes_referencia: str = "") -> int:
        ambito_l = _normalizar_ambito(ambito)
        columna_final = COLUMNAS_KANBAN[ambito_l][2]
        hoy = date.today().isoformat()
        sql = """
            UPDATE tablero_kanban
            SET archivado = 1, fecha_archivado = ?
            WHERE ambito = ? AND columna = ? AND archivado = 0
        """
        parametros: list[Any] = [hoy, ambito_l, columna_final]
        if mes_referencia.strip():
            sql += " AND mes_referencia = ?"
            parametros.append(_validar_mes_referencia(mes_referencia))
        with self.gestor_bd.conectar() as conexion:
            cur = conexion.execute(sql, parametros)
            return int(cur.rowcount or 0)

    def listar_archivo_historico(
        self,
        ambito: str = "",
        mes_referencia: str = "",
        texto: str = "",
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT k.*,
                   c.nombre AS contacto_nombre,
                   d.numero_correlativo AS documento_correlativo,
                   rfi.completado AS incompleto_resuelto,
                   rfi.monto AS incompleto_monto,
                   rfi.codigo_moneda AS incompleto_moneda,
                   rfi.tipo AS incompleto_tipo,
                   rfi.fecha AS incompleto_fecha
            FROM tablero_kanban k
            LEFT JOIN contactos c ON c.id = k.contacto_id
            LEFT JOIN documentos d ON d.id = k.documento_id
            LEFT JOIN registros_financieros_incompletos rfi ON rfi.id = k.registro_incompleto_id
            WHERE k.archivado = 1
        """
        parametros: list[Any] = []
        if ambito.strip().lower() in COLUMNAS_KANBAN:
            sql += " AND k.ambito = ?"
            parametros.append(ambito.strip().lower())
        if mes_referencia.strip():
            sql += " AND k.mes_referencia = ?"
            parametros.append(mes_referencia.strip()[:7])
        if texto.strip():
            patron = f"%{texto.strip()}%"
            sql += " AND (k.titulo LIKE ? OR k.detalle LIKE ?)"
            parametros.extend([patron, patron])
        sql += " ORDER BY k.fecha_archivado DESC, k.id DESC;"
        with self.gestor_bd.conectar() as conexion:
            filas = conexion.execute(sql, parametros).fetchall()
        return [dict(r) for r in filas]

    def restaurar_tarjeta(self, id_tarjeta: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            conexion.execute(
                "UPDATE tablero_kanban SET archivado = 0, fecha_archivado = '' WHERE id = ?;",
                (int(id_tarjeta),),
            )

    def eliminar_tarjeta_definitivamente(self, id_tarjeta: int) -> None:
        with self.gestor_bd.conectar() as conexion:
            conexion.execute("DELETE FROM tablero_kanban WHERE id = ?;", (int(id_tarjeta),))


__all__ = [
    "COLUMNAS_KANBAN",
    "ETIQUETAS_COLUMNA_KANBAN",
    "PRIORIDADES_KANBAN",
    "ServicioKanban",
]
