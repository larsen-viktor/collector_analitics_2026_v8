"""
compare_coverage.py: сравнение двух JSON-отчётов одной темы одним HTML-файлом (например, полный паспорт и лёгкий).

Запуск (из папки проекта):
  python compare_coverage.py reports\\полный.json reports\\лёгкий.json [--label-a Полный] [--label-b Лёгкий]
         [--only-source google_news] [--top 15] [--out файл.html]

Что показывает: сколько публикаций и уникальных заголовков собрал каждый запуск; сколько общих (по ссылке и по
нормализованному заголовку); покрытие главных сюжетов A запуском B и наоборот; недельную динамику двух запусков на одном
графике; домены. --only-source оставляет в сравнении публикаций только один источник (например, google_news), чтобы
случайные отказы GDELT (429) не искажали картину. Сюжеты берутся из поля events каждого отчёта целиком.
Модуль ничего не меняет в сборщике. Нужен human_report.py рядом.
"""

import argparse
import json
import re
import sys

from collections import Counter
from pathlib import Path

import human_report as hr

STOP = {"the", "and", "for", "are", "was", "has", "have", "not", "but", "its", "his", "her", "from", "with", "that",
        "this", "after", "over", "into", "about", "more", "than", "new", "says", "said", "say", "amid",
        "как", "что", "это", "для", "при", "над", "под", "или", "его", "они", "уже"}


def title_key(rec):
    return (rec.get("metadata") or {}).get("title_normalized") or str(rec.get("title", "")).lower()


def tokens(text):
    out = set()
    for w in re.findall(r"\w{3,}", str(text or "").lower()):
        if w.isdigit() or w in STOP:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.add(w)
    return out


def similar(a, b):
    common = a & b
    smaller = min(len(a), len(b))
    return bool(smaller) and len(common) >= 3 and len(common) / smaller >= 0.5


def load(path, only_source=None):
    report = json.loads(Path(path).read_text(encoding="utf-8"))
    recs = report.get("normalized_records") or []
    if only_source:
        recs = [r for r in recs if r.get("source_id") == only_source]
    return report, recs


def event_texts(event):
    texts = [event.get("title", "")] + list(event.get("other_titles") or [])
    texts += [r.get("title", "") for r in event.get("refs") or []]
    return [t for t in texts if t]


def coverage(events, other_records, top):
    """Для каждого из top главных сюжетов: есть ли в other_records похожая публикация. Возвращает список строк."""
    other = [tokens(title_key(r)) for r in other_records]
    rows = []
    for e in (events or [])[:top]:
        texts = [tokens(t) for t in event_texts(e)]
        hits = sum(1 for o in other if any(similar(t, o) for t in texts))
        rows.append({"id": e.get("event_id", ""), "title": e.get("title", ""), "first": e.get("date_first") or "",
                     "sources": e.get("sources_count", 0), "hits": hits})
    return rows


def summary(report, recs):
    days = [d for d in (hr.parse_day(r.get("published_at")) for r in recs) if d]
    titles = {title_key(r) for r in recs}
    domains = Counter(r.get("domain") or r.get("source_name") or "?" for r in recs)
    return {"records": len(recs), "unique": len(titles), "domains": len(domains), "events": len(report.get("events") or []),
            "from": min(days) if days else None, "to": max(days) if days else None, "domain_counts": domains,
            "by_source": Counter(r.get("source_id", "?") for r in recs), "titles": titles,
            "urls": {r.get("url") for r in recs if r.get("url")}}


def svg_two(weeks_a, weeks_b, w=780, h=240):
    all_weeks = sorted({x["week"] for x in weeks_a} | {x["week"] for x in weeks_b})
    if not all_weeks:
        return "<p class='muted'>Нет данных с датами.</p>"
    a = {x["week"]: x["unique"] for x in weeks_a}
    b = {x["week"]: x["unique"] for x in weeks_b}
    left, right, top, bottom = 44, 12, 12, 34
    ymax = max([1] + list(a.values()) + list(b.values()))
    step = (w - left - right) / max(len(all_weeks) - 1, 1)

    def pt(i, v):
        return left + i * step, top + (h - top - bottom) * (1 - v / ymax)

    parts = [f"<svg viewBox='0 0 {w} {h}' role='img' aria-label='Уникальные заголовки по неделям'>"]
    for frac in (0, .5, 1):
        y = top + (h - top - bottom) * (1 - frac)
        parts.append(f"<line x1='{left}' x2='{w - right}' y1='{y:.1f}' y2='{y:.1f}' class='grid'/>"
                     f"<text x='{left - 6}' y='{y + 4:.1f}' text-anchor='end' class='tick'>{int(ymax * frac)}</text>")
    every = max(len(all_weeks) // 8, 1)
    for i, wk in enumerate(all_weeks):
        if i % every == 0:
            parts.append(f"<text x='{pt(i, 0)[0]:.1f}' y='{h - 12}' text-anchor='middle' class='tick'>{wk.strftime('%d.%m')}</text>")
    for series, cls in ((a, "l1"), (b, "l3")):
        pts = " ".join("%.1f,%.1f" % pt(i, series.get(wk, 0)) for i, wk in enumerate(all_weeks))
        parts.append(f"<polyline points='{pts}' class='{cls}'/>")
    parts.append("</svg>")
    return "".join(parts)


def build_html(ra, recs_a, rb, recs_b, la, lb, top, only_source):
    sa, sb = summary(ra, recs_a), summary(rb, recs_b)
    common_urls = len(sa["urls"] & sb["urls"])
    common_titles = len(sa["titles"] & sb["titles"])
    union_titles = len(sa["titles"] | sb["titles"]) or 1
    cov_ab = coverage(ra.get("events"), recs_b, top)      # сюжеты A: есть ли в B
    cov_ba = coverage(rb.get("events"), recs_a, top)      # сюжеты B: есть ли в A
    share_ab = sum(1 for r in cov_ab if r["hits"]) / len(cov_ab) if cov_ab else 0.0
    share_ba = sum(1 for r in cov_ba if r["hits"]) / len(cov_ba) if cov_ba else 0.0
    weeks_a, weeks_b = hr.weekly_stats(recs_a), hr.weekly_stats(recs_b)
    esc = hr.esc

    def cell(v):
        return f"<td>{esc(v)}</td>"

    def period(s):
        return f"{s['from'].strftime('%d.%m.%Y')} … {s['to'].strftime('%d.%m.%Y')}" if s["from"] else "нет дат"

    out = ["<!doctype html><html lang='ru'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>",
           f"<title>Сравнение: {esc(la)} и {esc(lb)}</title><style>{hr.CSS}.l3{{fill:none;stroke:#e0782b;stroke-width:2}}.yes{{color:#2e9d5a}}.no{{color:#cc3d5a}}</style></head><body>",
           f"<h1>Сравнение запусков: {esc(la)} и {esc(lb)}</h1>",
           f"<p class='muted'>Тема A: {esc(ra.get('topic', '?'))}; тема B: {esc(rb.get('topic', '?'))}."
           + (f" В сравнении только источник «{esc(only_source)}»." if only_source else "") + "</p>",
           "<h2>Что собрал каждый запуск</h2><table><tr><th></th><th>" + esc(la) + "</th><th>" + esc(lb) + "</th></tr>"]
    for label, key in (("публикаций", "records"), ("уникальных заголовков", "unique"), ("доменов", "domains"), ("событий", "events")):
        out.append(f"<tr><td>{label}</td>{cell(sa[key])}{cell(sb[key])}</tr>")
    out.append(f"<tr><td>период публикаций</td>{cell(period(sa))}{cell(period(sb))}</tr>")
    out.append(f"<tr><td>по источникам</td>{cell(', '.join(f'{k}: {v}' for k, v in sa['by_source'].most_common()))}"
               f"{cell(', '.join(f'{k}: {v}' for k, v in sb['by_source'].most_common()))}</tr></table>")

    out.append("<h2>Пересечение</h2><div class='cards'>"
               f"<div class='card'><b>{common_titles}</b><span class='muted'>общих заголовков из {union_titles} разных</span></div>"
               f"<div class='card'><b>{common_titles / union_titles:.0%}</b><span class='muted'>доля общих заголовков</span></div>"
               f"<div class='card'><b>{common_urls}</b><span class='muted'>общих ссылок</span></div>"
               f"<div class='card'><b>{len(sa['titles'] - sb['titles'])}</b><span class='muted'>заголовков только в {esc(la)}</span></div>"
               f"<div class='card'><b>{len(sb['titles'] - sa['titles'])}</b><span class='muted'>заголовков только в {esc(lb)}</span></div></div>")

    out.append(f"<h2>Покрытие главных сюжетов (топ-{top})</h2>"
               f"<p>Главные сюжеты «{esc(la)}», найденные в публикациях «{esc(lb)}»: <b>{share_ab:.0%}</b>. "
               f"Главные сюжеты «{esc(lb)}», найденные в «{esc(la)}»: <b>{share_ba:.0%}</b>.</p>"
               f"<div class='scroll'><table><tr><th>№</th><th>Сюжет {esc(la)}</th><th>Дата</th><th>Источн.</th><th>Есть в {esc(lb)}</th></tr>")
    for r in cov_ab:
        mark = f"<span class='yes'>да ({r['hits']})</span>" if r["hits"] else "<span class='no'>нет</span>"
        out.append(f"<tr><td>{esc(r['id'])}</td><td>{esc(r['title'])}</td><td>{esc(r['first'])}</td><td>{r['sources']}</td><td>{mark}</td></tr>")
    out.append("</table></div><p class='muted'>«Есть» значит: среди публикаций второго запуска нашёлся заголовок, у которого "
               "с заголовками сюжета совпадает не меньше трёх значимых слов и половина слов короткого заголовка. Это эвристика.</p>")
    miss = [r for r in cov_ba if not r["hits"]]
    if miss:
        out.append(f"<p><b>Сюжеты «{esc(lb)}», которых нет в «{esc(la)}»:</b></p><ul>" + "".join(
            f"<li>{esc(r['id'])} ({esc(r['first'])}): {esc(r['title'])}</li>" for r in miss) + "</ul>")

    out.append("<h2>Динамика уникальных заголовков по неделям</h2>" + svg_two(weeks_a, weeks_b)
               + f"<p class='muted'>Тёмная линия: {esc(la)}. Оранжевая: {esc(lb)}.</p>")

    out.append("<h2>Домены</h2><div class='scroll'><table><tr><th>Домен</th><th>" + esc(la) + "</th><th>" + esc(lb) + "</th></tr>")
    top_domains = [d for d, _ in (sa["domain_counts"] + sb["domain_counts"]).most_common(12)]
    for d in top_domains:
        out.append(f"<tr><td>{esc(d)}</td><td>{sa['domain_counts'].get(d, 0)}</td><td>{sb['domain_counts'].get(d, 0)}</td></tr>")
    out.append("</table></div>")
    out.append("<h2>Как читать</h2><p class='muted'>Сравнение показывает, насколько два паспорта собрали одно и то же. "
               "Оно не говорит, какой точнее: общих сюжетов много, если оба паспорта верны, а расхождения нужно просмотреть "
               "глазами. Случайные различия в единицы записей между запусками нормальны (сеть, лимиты).</p></body></html>")
    return "".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description="Сравнение двух JSON-отчётов одним HTML")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--label-a", default="Полный")
    p.add_argument("--label-b", default="Лёгкий")
    p.add_argument("--only-source", default=None, help="Например google_news: сравнивать только этот источник")
    p.add_argument("--top", type=int, default=15)
    p.add_argument("--out", default=None)
    args = p.parse_args(argv)
    for path in (args.a, args.b):
        if not Path(path).is_file():
            raise SystemExit(f"Файл не найден: {path}")
    ra, recs_a = load(args.a, args.only_source)
    rb, recs_b = load(args.b, args.only_source)
    out = Path(args.out) if args.out else Path(args.b).with_name(Path(args.b).stem + "_vs_" + Path(args.a).stem[:30] + ".html")
    out.write_text(build_html(ra, recs_a, rb, recs_b, args.label_a, args.label_b, args.top, args.only_source), encoding="utf-8")
    print(f"Сравнение: {out}")


if __name__ == "__main__":
    main()
