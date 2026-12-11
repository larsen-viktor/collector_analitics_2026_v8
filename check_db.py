"""Диагностика архива. Запуск из папки проекта: python check_db.py [путь_к_базе]"""
import sqlite3
import sys
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else "data/trends_v17.db")
print("файл:", path.resolve(), "| существует:", path.is_file(), "| байт:", path.stat().st_size if path.is_file() else 0)
if not path.is_file():
    sys.exit(1)
print("заголовок:", path.read_bytes()[:16])
con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
rows = con.execute("select type, name, sql from sqlite_master").fetchall()
print("объектов в схеме:", len(rows))
for t, name, sql in rows:
    print("-" * 60)
    print(t, name)
    print(sql)
    if t == "table":
        n = con.execute(f'select count(*) from "{name}"').fetchone()[0]
        print("строк:", n)
