"""Склейка синдикации: считает разные заголовки в событии. Запуск из папки analitics_2026_v7:
python patch_syndication.py
Если хоть один кусок кода не найден ровно один раз, ничего не меняется."""

import shutil
import sys

PATCHES = {
    "events.py": [
        ('        sources = Counter(r.get("source_name") or r.get("domain") or "?" for r in recs)\n',
         '        sources = Counter(r.get("source_name") or r.get("domain") or "?" for r in recs)\n'
         '        # перепечатки с одинаковым заголовком (без хвоста с названием издания) считаются одним\n'
         '        distinct_titles = {normalize_title(strip_source_suffix(r["title"], r.get("source_name", "")) or r["title"])\n'
         '                           for r in recs}\n'),
        ('            "sources_count": len(sources),\n',
         '            "sources_count": len(sources),\n'
         '            "titles_count": len(distinct_titles),\n'),
    ],
    "ai_pack.py": [
        ('            lines.append(f"[{event[\'event_id\']}] {span} | источников: {event[\'sources_count\']} "\n'
         '                         f"| публикаций: {event[\'records_count\']}")\n',
         '            head = (f"[{event[\'event_id\']}] {span} | источников: {event[\'sources_count\']} "\n'
         '                    f"| публикаций: {event[\'records_count\']}")\n'
         '            if event.get("titles_count", event["sources_count"]) < event["sources_count"]:\n'
         '                head += f" | разных заголовков: {event[\'titles_count\']} (одинаковые это перепечатки)"\n'
         '            lines.append(head)\n'),
    ],
}


def main():
    results = {}
    for name, pairs in PATCHES.items():
        with open(name, encoding="utf-8", newline="") as f:
            raw = f.read()
        crlf = "\r\n" in raw
        text = raw.replace("\r\n", "\n")
        if "titles_count" in text:
            sys.exit(f"{name}: правка уже есть, ничего не изменено")
        for old, new in pairs:
            if text.count(old) != 1:
                sys.exit(f"{name}: кусок найден {text.count(old)} раз, ничего не изменено:\n{old}")
            text = text.replace(old, new)
        compile(text, name, "exec")
        results[name] = text.replace("\n", "\r\n") if crlf else text
    for name, text in results.items():
        shutil.copyfile(name, name + ".bak")
        with open(name, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        print(f"{name}: изменён, копия в {name}.bak")


if __name__ == "__main__":
    main()
