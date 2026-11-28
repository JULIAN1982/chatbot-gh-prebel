"""Copia el historial de SQLite (data/history.db) a SQL Server (esquema historial).

Uso (con el entorno virtual activado, desde la carpeta del proyecto):
    python -m scripts.migrate_history_to_sqlserver --solo-revisar   # cuenta, no escribe
    python -m scripts.migrate_history_to_sqlserver                  # copia
    python -m scripts.migrate_history_to_sqlserver --origen otra\\ruta\\history.db

- Antes: ejecutar scripts\\create_history_tables.sql.
- Usa la conexión de las métricas (METRICS_DB_* del .env).
- Se puede ejecutar varias veces: las personas que ya están en SQL Server se
  saltan (con sus mensajes), así nada se duplica.
- NO borra data/history.db: queda como respaldo hasta que confirmes que todo
  está bien. Luego lo borras tú.
"""

import argparse
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from app.config import get_settings
from app.storage.history_sqlserver import DEFAULT_SCHEMA, _to_db
from app.storage.metrics import MetricsRecorder


@dataclass
class Report:
    users_copied: int = 0
    users_skipped: int = 0
    messages_copied: int = 0
    processed_copied: int = 0
    processed_skipped: int = 0


def read_sqlite(path: Path) -> tuple[list[dict], dict[str, list[dict]], list[dict]]:
    """Lee el archivo SQLite sin modificarlo (modo solo lectura)."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        users = [dict(r) for r in conn.execute("SELECT * FROM users")] if "users" in tables else []
        messages: dict[str, list[dict]] = {}
        if "messages" in tables:
            for r in conn.execute("SELECT user_key, role, content, created_at FROM messages ORDER BY id"):
                messages.setdefault(r["user_key"], []).append(dict(r))
        processed = ([dict(r) for r in conn.execute("SELECT message_id, processed_at FROM processed_messages")]
                     if "processed_messages" in tables else [])
    finally:
        conn.close()
    return users, messages, processed


def _dt(value: str) -> datetime:
    return _to_db(datetime.fromisoformat(value))


def migrate(sqlite_path: Path, connect: Callable[[], Any], schema: str = DEFAULT_SCHEMA,
            dry_run: bool = False) -> Report:
    users, messages, processed = read_sqlite(sqlite_path)
    report = Report()
    connection = connect()
    try:
        cursor = connection.cursor()
        for user in users:
            key = user["user_key"]
            cursor.execute(f"SELECT 1 FROM {schema}.usuarios WHERE huella = ?", key)
            if cursor.fetchone():
                report.users_skipped += 1
                continue
            report.users_copied += 1
            report.messages_copied += len(messages.get(key, []))
            if dry_run:
                continue
            cursor.execute(
                f"INSERT INTO {schema}.usuarios (huella, tipo_personal, sede, primer_contacto, ultimo_contacto, "
                f"pregunta_abierta, texto_pendiente, tipo_personal_preguntado) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                key, user.get("staff_type"), user.get("site"), _dt(user["first_seen_at"]), _dt(user["last_seen_at"]),
                user.get("pending_action"), user.get("pending_text"), int(bool(user.get("staff_type_asked"))),
            )
            for m in messages.get(key, []):
                cursor.execute(
                    f"INSERT INTO {schema}.mensajes (huella, rol, contenido, creado_en) VALUES (?, ?, ?, ?)",
                    key, m["role"], m["content"], _dt(m["created_at"]),
                )
        for item in processed:
            cursor.execute(f"SELECT 1 FROM {schema}.mensajes_procesados WHERE id_mensaje = ?", item["message_id"])
            if cursor.fetchone():
                report.processed_skipped += 1
                continue
            report.processed_copied += 1
            if not dry_run:
                cursor.execute(
                    f"INSERT INTO {schema}.mensajes_procesados (id_mensaje, procesado_en) VALUES (?, ?)",
                    item["message_id"], _dt(item["processed_at"]),
                )
        if dry_run:
            connection.rollback()
        else:
            connection.commit()  # Todo o nada: si algo falla, no queda una copia a medias.
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Copia el historial de SQLite a SQL Server.")
    parser.add_argument("--origen", default="", help="Archivo SQLite (por defecto, HISTORY_DB_PATH del .env).")
    parser.add_argument("--solo-revisar", action="store_true", help="Solo cuenta lo que copiaría; no escribe.")
    args = parser.parse_args()
    try:
        settings = get_settings()
    except ValidationError as exc:
        print(f"❌ Revisa el .env: {exc.errors()[0].get('msg', exc)}")
        return 1

    source = Path(args.origen) if args.origen else settings.history_db_file
    if not source.exists():
        print(f"❌ No encontré el archivo {source}.")
        return 1
    connect = MetricsRecorder.from_settings(settings).connection_factory
    if connect is None:
        print("❌ METRICS_DB_SERVER está vacío en el .env: no sé a qué SQL Server copiar.")
        return 1

    try:
        report = migrate(source, connect, dry_run=args.solo_revisar)
    except Exception as exc:  # noqa: BLE001
        print(f"❌ No se pudo copiar: {str(exc)[:300]}")
        print("   ¿Ejecutaste scripts\\create_history_tables.sql? No se copió nada (todo o nada).")
        return 1

    action = "Copiaría" if args.solo_revisar else "Copié"
    print(f"Origen: {source}")
    print(f"{action}: {report.users_copied} persona(s) con {report.messages_copied} mensaje(s) "
          f"y {report.processed_copied} ID(s) de WhatsApp procesados.")
    if report.users_skipped or report.processed_skipped:
        print(f"Ya estaban en SQL Server (se saltan): {report.users_skipped} persona(s), "
              f"{report.processed_skipped} ID(s) de WhatsApp.")
    if args.solo_revisar:
        print("ℹ️  No se escribió nada. Ejecuta sin --solo-revisar para copiar.")
    else:
        print("✅ Listo. data/history.db no se borró: guárdalo como respaldo hasta confirmar que todo funciona.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
