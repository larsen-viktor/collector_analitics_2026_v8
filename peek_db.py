"""Что лежит в архиве: темы, диапазоны дат, примеры. Запуск: python peek_db.py [путь_к_базе]"""
import sqlite3
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "data/trends_v17.db"
con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)

PLAN = [
    ("news_rss", "published"),
    ("articles", "seen"),
    ("wiki_views", "date"),
]
for table, datecol in PLAN:
    print("=" * 60)
    print(table)
    rows = con.execute(
        f"select topic, count(*), min({datecol}), max({datecol}) from {table} group by topic"
    ).fetchall()
    for r in rows:
        print("  тема:", r[0], "| строк:", r[1], "| от:", r[2], "| до:", r[3])
    print("  примеры:")
    for r in con.execute(f"select {datecol} from {table} order by random() limit 3"):
        print("   ", r[0])
    if table == "news_rss":
        print("  источники (топ-8):")
        for r in con.execute("select source, count(*) c from news_rss group by source order by c desc limit 8"):
            print("   ", r[0], r[1])
        print("  запросы:")
        for r in con.execute("select query, count(*) from news_rss group by query order by 2 desc limit 8"):
            print("   ", r[0], r[1])
