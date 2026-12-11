"""
human_report.py: отчёт для человека (один HTML-файл) по готовому JSON-отчёту сборщика.

Запуск (из папки проекта):  python human_report.py reports\\имя_отчёта.json [--out файл.html] [--csv]
Без --out файл создаётся рядом с JSON: имя_отчёта_human.html. Без интернета, только стандартная библиотека.

Что внутри: цифры сбора; динамика публикаций по неделям (все публикации и уникальные заголовки отдельно, перепечатки
не раздувают линию); недели всплесков; доли тем по неделям; главные сюжеты с признаками (сколько источников, сколько
дней живёт, есть ли официальный сайт среди ссылок); раздел «что собрано и чего нет» с предупреждениями.
Вероятностей и оценок «за/против» здесь нет: это материал для человека.

Модуль только читает JSON и ничего не меняет в сборщике. Поля JSON, которых нет, пропускаются без ошибки.
"""

import argparse
import csv
import html
import json
import re
import statistics
import sys

from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

PALETTE = ["#2a6fdb", "#e0782b", "#2e9d5a", "#a24bd0", "#cc3d5a", "#8a8d00", "#17a2b8", "#7a5c3e", "#6b7280"]


def parse_day(value):
    """Дата из ГГГГММДД[...] или ГГГГ-ММ-ДД[...] как date; иначе None."""
    m = re.match(r"^\s*(\d{4})-?(\d{2})-?(\d{2})", str(value or ""))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def monday(day):
    return day - timedelta(days=day.weekday())


def is_official(domain, trusted=()):
    d = str(domain or "").lower().removeprefix("www.")
    if not d:
        return False
    if d.endswith(".gov") or ".gov." in d or d.endswith(".mil") or d.endswith(".int") or d == "europa.eu" \
            or d.endswith(".europa.eu"):
        return True
    return any(d == t or d.endswith("." + t) for t in trusted)


def domain_of(url):
    m = re.match(r"^\w+://([^/]+)", str(url or ""))
    return m.group(1).lower().removeprefix("www.") if m else ""


def weekly_stats(records):
    """По неделям (понедельник): всего публикаций, уникальных заголовков, уникальных доменов. Пропуски заполняются нулями."""
    raw, titles, domains = Counter(), defaultdict(set), defaultdict(set)
    for r in records:
        day = parse_day(r.get("published_at"))
        if not day:
            continue
        week = monday(day)
        raw[week] += 1
        key = (r.get("metadata") or {}).get("title_normalized") or str(r.get("title", "")).lower()
        titles[week].add(key)
        domains[week].add(r.get("domain") or r.get("source_name") or "")
    if not raw:
        return []
    weeks, cur, last = [], min(raw), max(raw)
    while cur <= last:
        weeks.append({"week": cur, "raw": raw.get(cur, 0), "unique": len(titles.get(cur, ())),
                      "domains": len(domains.get(cur, ()))})
        cur += timedelta(days=7)
    return weeks


def find_spike_weeks(weeks, key="unique"):
    """Недели, где значение выше среднего + 1,5 стандартных отклонения (нужно не меньше 5 недель)."""
    values = [w[key] for w in weeks]
    if len(values) < 5:
        return []
    mean, std = statistics.mean(values), statistics.pstdev(values)
    if std == 0:
        return []
    return [w for w in weeks if w[key] > mean + 1.5 * std]


def incomplete_weeks(windows):
    """Недели, пересекающиеся с окнами Google News, где достигнут лимит выдачи (формат окна читается осторожно)."""
    bad = set()
    for w in windows or []:
        if not isinstance(w, dict):
            continue
        flagged = any("limit" in str(k).lower() and v is True for k, v in w.items())
        start = next((parse_day(w[k]) for k in ("start", "from", "since", "begin", "window_start") if k in w), None)
        end = next((parse_day(w[k]) for k in ("end", "to", "until", "window_end") if k in w), None)
        if flagged and start and end:
            cur = monday(start)
            while cur < end:
                bad.add(cur)
                cur += timedelta(days=7)
    return bad


def theme_name(event):
    t = event.get("theme")
    if isinstance(t, (list, tuple)):
        t = ", ".join(str(x) for x in t)
    return str(t) if t else "Прочее"


def theme_weekly(events):
    """{неделя: {тема: публикаций}} по неделе первой даты события (приближение: события растянуты во времени)."""
    out = defaultdict(Counter)
    for e in events or []:
        day = parse_day(e.get("date_first"))
        if day:
            out[monday(day)][theme_name(e)] += int(e.get("records_count") or 1)
    return out


def story_rows(events, trusted, limit=15):
    rows = []
    for e in (events or [])[:limit]:
        d1, d2 = parse_day(e.get("date_first")), parse_day(e.get("date_last"))
        lifetime = (d2 - d1).days + 1 if d1 and d2 else None
        official = [domain_of(r.get("url")) for r in e.get("refs") or [] if is_official(domain_of(r.get("url")), trusted)]
        rows.append({"id": e.get("event_id", ""), "first": e.get("date_first") or "", "last": e.get("date_last") or "",
                     "title": e.get("title", ""), "records": e.get("records_count", 0),
                     "sources": e.get("sources_count", 0), "lifetime": lifetime,
                     "official": sorted(set(official)), "theme": theme_name(e)})
    return rows


def warnings(report, weeks, dup_ratio):
    out = []
    diag = report.get("diagnostics") or {}
    gd = (report.get("digest") or {}).get("gdelt") or {}
    if not report.get("gdelt_articles"):
        out.append("GDELT не дал ни одной пригодной публикации (возможен лимит запросов 429). Данные только из остальных источников.")
    elif gd.get("received") and gd.get("off_topic", 0) > 0.8 * gd["received"]:
        out.append(f"GDELT: {gd['off_topic']} из {gd['received']} записей отсеяны как не по теме. Проверьте запросы и обязательные слова.")
    if (report.get("digest") or {}).get("google_news", {}).get("any_window_at_limit"):
        out.append("Google News: в части окон достигнут лимит 100 записей, часть публикаций потеряна. Недели помечены на графике.")
    if dup_ratio >= 1.5:
        out.append(f"Много перепечаток: публикаций в {dup_ratio:.1f} раза больше, чем уникальных заголовков. Число источников у сюжетов завышено.")
    for name, value in diag.items():
        if isinstance(value, dict) and value.get("error"):
            out.append(f"Источник {name} завершился сбоем: {value['error']}")
    if weeks and len(weeks) < 4:
        out.append("Период сбора короче четырёх недель: динамика малоинформативна.")
    for name, text in (report.get("extra_sources") or {}).get("status") or []:
        if re.search(r"отключ|нет данных|ошибк|0 ", str(text)):
            out.append(f"Доп. источник {name}: {text}")
    return out


def esc(value):
    return html.escape(str(value), quote=True)


def svg_lines(weeks, bad, w=780, h=240):
    """Две линии: уникальные заголовки (тёмная) и все публикации (светлая); серые полосы: недели с лимитом."""
    if not weeks:
        return "<p class='muted'>Нет данных с датами.</p>"
    left, right, top, bottom = 44, 12, 12, 34
    ymax = max(max(x["raw"] for x in weeks), 1)
    step = (w - left - right) / max(len(weeks) - 1, 1)

    def pt(i, v):
        return left + i * step, top + (h - top - bottom) * (1 - v / ymax)

    parts = [f"<svg viewBox='0 0 {w} {h}' role='img' aria-label='Публикации по неделям'>"]
    for i, wk in enumerate(weeks):
        if wk["week"] in bad:
            x = left + i * step - step / 2
            parts.append(f"<rect x='{x:.1f}' y='{top}' width='{step:.1f}' height='{h - top - bottom}' class='bad'/>")
    for frac in (0, .5, 1):
        y = top + (h - top - bottom) * (1 - frac)
        parts.append(f"<line x1='{left}' x2='{w - right}' y1='{y:.1f}' y2='{y:.1f}' class='grid'/>"
                     f"<text x='{left - 6}' y='{y + 4:.1f}' text-anchor='end' class='tick'>{int(ymax * frac)}</text>")
    every = max(len(weeks) // 8, 1)
    for i, wk in enumerate(weeks):
        if i % every == 0:
            x, _ = pt(i, 0)
            parts.append(f"<text x='{x:.1f}' y='{h - 12}' text-anchor='middle' class='tick'>{wk['week'].strftime('%d.%m')}</text>")
    for key, cls in (("raw", "l2"), ("unique", "l1")):
        pts = " ".join("%.1f,%.1f" % pt(i, wk[key]) for i, wk in enumerate(weeks))
        parts.append(f"<polyline points='{pts}' class='{cls}'/>")
    parts.append("</svg>")
    return "".join(parts)


def svg_stack(by_week, w=780, h=240):
    weeks = sorted(by_week)
    if not weeks:
        return "<p class='muted'>События без дат.</p>", []
    totals = Counter()
    for c in by_week.values():
        totals.update(c)
    names = [n for n, _ in totals.most_common(len(PALETTE))]
    left, right, top, bottom = 44, 12, 12, 34
    bw = (w - left - right) / len(weeks)
    parts = [f"<svg viewBox='0 0 {w} {h}' role='img' aria-label='Доли тем по неделям'>"]
    for i, wk in enumerate(weeks):
        total = sum(by_week[wk].values()) or 1
        y = h - bottom
        for j, n in enumerate(names):
            part = by_week[wk].get(n, 0) / total * (h - top - bottom)
            if part <= 0:
                continue
            y -= part
            parts.append(f"<rect x='{left + i * bw + 1:.1f}' y='{y:.1f}' width='{max(bw - 2, 1):.1f}' height='{part:.1f}' fill='{PALETTE[j]}'/>")
    every = max(len(weeks) // 8, 1)
    for i, wk in enumerate(weeks):
        if i % every == 0:
            parts.append(f"<text x='{left + i * bw + bw / 2:.1f}' y='{h - 12}' text-anchor='middle' class='tick'>{wk.strftime('%d.%m')}</text>")
    for frac in (0, .5, 1):
        parts.append(f"<text x='{left - 6}' y='{top + (h - top - bottom) * (1 - frac) + 4:.1f}' text-anchor='end' class='tick'>{int(frac * 100)}%</text>")
    parts.append("</svg>")
    return "".join(parts), [(n, PALETTE[j]) for j, n in enumerate(names)]


CSS = """
:root{--bg:#fff;--fg:#1d2330;--muted:#5b6475;--card:#f3f5f9;--line:#d5dae3;--l1:#1d2330;--l2:#9aa6bd;--bad:#e4e7ee}
@media (prefers-color-scheme:dark){:root{--bg:#14171d;--fg:#e6e9f0;--muted:#98a1b3;--card:#1e222b;--line:#333a47;--l1:#e6e9f0;--l2:#5f6b82;--bad:#2a2f3b}}
body{font:15px/1.5 system-ui,Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--fg);max-width:880px;margin:0 auto;padding:20px 16px 60px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:30px 0 8px;border-bottom:1px solid var(--line);padding-bottom:4px}
.muted{color:var(--muted)}.cards{display:flex;flex-wrap:wrap;gap:10px}.card{background:var(--card);border-radius:8px;padding:10px 14px;min-width:120px}
.card b{display:block;font-size:20px}table{border-collapse:collapse;width:100%;font-size:13.5px}th,td{border-bottom:1px solid var(--line);padding:5px 6px;text-align:left;vertical-align:top}
svg{width:100%;height:auto}.grid{stroke:var(--line)}.tick{fill:var(--muted);font-size:11px}.l1{fill:none;stroke:var(--l1);stroke-width:2}.l2{fill:none;stroke:var(--l2);stroke-width:2}
.bad{fill:var(--bad)}.legend span{display:inline-block;margin:2px 12px 2px 0}.sw{display:inline-block;width:10px;height:10px;margin-right:5px;border-radius:2px}
.warn{background:var(--card);border-left:4px solid #e0782b;padding:8px 12px;margin:6px 0;border-radius:4px}.scroll{overflow-x:auto}
"""


def build_html(report):
    passport = report.get("passport") or {}
    records = report.get("normalized_records") or []
    events = report.get("events") or []
    trusted = report.get("trusted_domains") or []
    weeks = weekly_stats(records)
    bad = incomplete_weeks(report.get("google_news_windows"))
    spikes = find_spike_weeks(weeks)
    raw_total = len(records)
    unique_titles = len({(r.get("metadata") or {}).get("title_normalized") or str(r.get("title", "")).lower() for r in records})
    dup_ratio = raw_total / unique_titles if unique_titles else 1.0
    domains = Counter(r.get("domain") or r.get("source_name") or "?" for r in records)
    by_source = Counter(r.get("source_id", "?") for r in records)
    days = [d for d in (parse_day(r.get("published_at")) for r in records) if d]
    asof = report.get("as_of") or {}
    stack_svg, legend = svg_stack(theme_weekly(events))

    def card(label, value):
        return f"<div class='card'><b>{esc(value)}</b><span class='muted'>{esc(label)}</span></div>"

    out = ["<!doctype html><html lang='ru'><head><meta charset='utf-8'>",
           "<meta name='viewport' content='width=device-width,initial-scale=1'>",
           f"<title>{esc(report.get('topic', 'Отчёт'))}</title><style>{CSS}</style></head><body>",
           f"<h1>{esc(report.get('topic', 'Отчёт сборщика'))}</h1>"]
    if passport.get("forecast_question"):
        out.append(f"<p>{esc(passport['forecast_question'])}</p>")
    meta = []
    if days:
        meta.append(f"публикации с {min(days).strftime('%d.%m.%Y')} по {max(days).strftime('%d.%m.%Y')}")
    if asof.get("date"):
        meta.append(f"режим «на дату»: {asof['date']}, всё позже отсечено (отсечено {asof.get('cut', {}).get('total', 0)})")
    if meta:
        out.append(f"<p class='muted'>{esc('; '.join(meta))}</p>")
    out.append("<div class='cards'>" + card("публикаций", raw_total) + card("уникальных заголовков", unique_titles)
               + card("доменов", len(domains)) + card("событий", len(events)) + card("перепечаток на заголовок", f"{dup_ratio:.1f}")
               + "</div>")

    out.append("<h2>Динамика публикаций по неделям</h2>")
    out.append(svg_lines(weeks, bad))
    out.append("<p class='muted'>Тёмная линия: уникальные заголовки. Светлая: все публикации с перепечатками. "
               "Серые полосы: недели, где источник упёрся в лимит выдачи, данные там неполные.</p>")
    if spikes:
        out.append("<p><b>Недели всплесков</b> (заметно выше среднего):</p><table><tr><th>Неделя с</th><th>Уникальных</th><th>Всего</th><th>Доменов</th></tr>")
        for w in spikes:
            out.append(f"<tr><td>{w['week'].strftime('%d.%m.%Y')}</td><td>{w['unique']}</td><td>{w['raw']}</td><td>{w['domains']}</td></tr>")
        out.append("</table>")

    out.append("<h2>Доли тем по неделям</h2>" + stack_svg)
    out.append("<p class='legend'>" + "".join(f"<span><i class='sw' style='background:{c}'></i>{esc(n)}</span>" for n, c in legend) + "</p>")
    out.append("<p class='muted'>Событие относится к неделе своей первой публикации; тема назначена по словам из паспорта.</p>")

    out.append("<h2>Главные сюжеты</h2><div class='scroll'><table><tr><th>№</th><th>Даты</th><th>Сюжет</th><th>Публ.</th>"
               "<th>Источн.</th><th>Дней</th><th>Официальный сайт</th></tr>")
    for r in story_rows(events, trusted):
        dates = r["first"] if r["first"] == r["last"] else f"{r['first']} … {r['last']}"
        off = ", ".join(r["official"]) if r["official"] else "нет в ссылках"
        out.append(f"<tr><td>{esc(r['id'])}</td><td>{esc(dates)}</td><td>{esc(r['title'])}<br><span class='muted'>{esc(r['theme'])}</span></td>"
                   f"<td>{r['records']}</td><td>{r['sources']}</td><td>{r['lifetime'] or ''}</td><td>{esc(off)}</td></tr>")
    out.append("</table></div><p class='muted'>Число источников считает названия изданий, а не оригиналы: копии одной новости "
               "на региональных сайтах считаются отдельно. Официальный сайт ищется только среди восьми ссылок сюжета.</p>")

    out.append("<h2>Что собрано и чего нет</h2><div class='cards'>")
    for src, n in by_source.most_common():
        out.append(card(f"источник {src}", n))
    out.append("</div>")
    for text in warnings(report, weeks, dup_ratio):
        out.append(f"<div class='warn'>{esc(text)}</div>")
    out.append("<p><b>Крупнейшие домены:</b> " + esc(", ".join(f"{d} ({n})" for d, n in domains.most_common(10))) + "</p>")
    out.append("<h2>Как читать</h2><p class='muted'>Отчёт показывает, о чём писали и когда. Он не оценивает правдивость, не взвешивает "
               "важность новостей и не даёт вероятностей. Всплеск публикаций говорит о шуме вокруг новости, а не о том, что произойдёт.</p>")
    out.append("</body></html>")
    return "".join(out)


def write_csv(report, base):
    """Таблицы для Excel и Google Таблиц: <base>_weekly.csv (недели) и <base>_records.csv (все публикации).
    Кодировка utf-8 с BOM, разделитель «;» (так Excel открывает русские заголовки без настройки)."""
    records = report.get("normalized_records") or []
    weekly, rec_path = Path(str(base) + "_weekly.csv"), Path(str(base) + "_records.csv")
    with weekly.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["неделя_с", "всего_публикаций", "уникальных_заголовков", "доменов"])
        for x in weekly_stats(records):
            w.writerow([x["week"].isoformat(), x["raw"], x["unique"], x["domains"]])
    with rec_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["дата", "источник", "домен", "заголовок", "ссылка"])
        for r in sorted(records, key=lambda r: str(r.get("published_at") or "")):
            day = parse_day(r.get("published_at"))
            w.writerow([day.isoformat() if day else "", r.get("source_id", ""), r.get("domain") or r.get("source_name") or "",
                        r.get("title", ""), r.get("url", "")])
    return weekly, rec_path


def main(argv=None):
    parser = argparse.ArgumentParser(description="HTML-отчёт для человека по JSON сборщика")
    parser.add_argument("json_path", help="Путь к JSON-отчёту")
    parser.add_argument("--out", default=None, help="Куда записать HTML (по умолчанию рядом с JSON)")
    parser.add_argument("--csv", action="store_true", help="Ещё и таблицы CSV для Excel: недели и все публикации")
    args = parser.parse_args(argv)
    path = Path(args.json_path)
    if not path.is_file():
        raise SystemExit(f"Файл не найден: {path}")
    report = json.loads(path.read_text(encoding="utf-8"))
    out = Path(args.out) if args.out else path.with_name(path.stem + "_human.html")
    out.write_text(build_html(report), encoding="utf-8")
    print(f"Отчёт для человека: {out}")
    if args.csv:
        for p in write_csv(report, out.with_suffix("")):
            print(f"Таблица: {p}")


if __name__ == "__main__":
    main()
