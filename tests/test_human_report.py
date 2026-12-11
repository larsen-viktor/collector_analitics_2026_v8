"""Проверка human_report.py на синтетическом отчёте (без сети). Запуск из папки проекта: python tests\\test_human_report.py"""
import json
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import human_report as hr

errors = []


def check(cond, text):
    if not cond:
        errors.append(text)


def make_report():
    recs = []
    # 10 недель; в одной неделе всплеск и много перепечаток одного заголовка
    for w in range(10):
        n = 40 if w == 6 else 5
        for i in range(n):
            day = f"2026-{1 + (w * 7 + i % 7) // 30:02d}-{1 + (w * 7 + i % 7) % 28:02d}"
            title = "Same story copied" if w == 6 and i % 2 else f"Story {w}-{i}"
            recs.append({"record_id": f"{w}-{i}", "source_id": "google_news" if i % 3 else "gdelt", "title": title,
                         "domain": f"site{i % 6}.com", "published_at": day.replace("-", "") + "T120000Z",
                         "metadata": {"title_normalized": title.lower()}})
    events = [{"event_id": "E01", "date_first": "2026-02-10", "date_last": "2026-02-14", "title": "<b>Big</b> story",
               "records_count": 30, "sources_count": 12, "theme": "Регуляторы",
               "refs": [{"url": "https://www.justice.gov/x"}, {"url": "https://x.com/y"}]},
              {"event_id": "E02", "date_first": None, "date_last": None, "title": "No date", "records_count": 1,
               "sources_count": 1, "theme": None, "refs": []}]
    return {"topic": "Тест", "passport": {"forecast_question": "Будет ли X?"}, "normalized_records": recs,
            "events": events, "trusted_domains": [], "google_news_windows": [
                {"start": "2026-02-02", "end": "2026-02-09", "at_limit": True}],
            "digest": {"gdelt": {"received": 10, "off_topic": 9}, "google_news": {"any_window_at_limit": True}},
            "diagnostics": {"gdelt": {"error": "HTTP 429"}}, "gdelt_articles": [],
            "extra_sources": {"status": [["bloomberg", "0 записей"]]},
            "as_of": {"date": "2026-06-30", "cut": {"total": 4}}}


class P(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.bad = [], False
    def handle_starttag(self, tag, attrs):
        if tag not in ("meta", "br", "line", "rect", "polyline", "i", "input"):
            self.stack.append(tag)
    def handle_endtag(self, tag):
        if tag in ("meta", "br", "line", "rect", "polyline", "i", "input"):
            return
        if not self.stack or self.stack.pop() != tag:
            self.bad = True


rep = make_report()
weeks = hr.weekly_stats(rep["normalized_records"])
check(len(weeks) >= 8, "недель мало")
check(any(w["raw"] > w["unique"] for w in weeks), "перепечатки не видны: raw должен быть больше unique")
check(len(hr.find_spike_weeks(weeks)) >= 1, "всплеск не найден")
check(hr.parse_day("20260731T223000Z").isoformat() == "2026-07-31", "parse_day 1")
check(hr.parse_day("2026-13-45") is None, "parse_day невозможная дата")
check(hr.parse_day("") is None, "parse_day пусто")
check(hr.is_official("www.justice.gov") and hr.is_official("x.europa.eu") and not hr.is_official("x.com"), "is_official")
check(len(hr.incomplete_weeks(rep["google_news_windows"])) >= 1, "окно с лимитом не распознано")
html_text = hr.build_html(rep)
check("&lt;b&gt;Big" in html_text and "<b>Big</b>" not in html_text, "заголовок не экранирован")
check("justice.gov" in html_text, "официальный домен не показан")
check("429" in html_text and "GDELT не дал" in html_text, "нет предупреждений")
check("2026-06-30" in html_text, "нет даты as_of")
p = P(); p.feed(html_text)
check(not p.bad and not p.stack, f"HTML не сбалансирован: {p.stack}")
# пустой отчёт не падает
empty = hr.build_html({})
check("<html" in empty, "пустой отчёт упал")
# запись файла
with tempfile.TemporaryDirectory() as d:
    j = Path(d) / "r.json"
    j.write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8")
    hr.main([str(j), "--csv"])
    check((Path(d) / "r_human.html").is_file(), "файл не создан")
    wk = Path(d) / "r_human_weekly.csv"
    rc = Path(d) / "r_human_records.csv"
    check(wk.is_file() and rc.is_file(), "CSV не созданы")
    if wk.is_file():
        rows = wk.read_text(encoding="utf-8-sig").splitlines()
        check(rows[0].startswith("неделя_с;") and len(rows) >= 9, f"CSV недель: {rows[:2]}")
    if rc.is_file():
        rows = rc.read_text(encoding="utf-8-sig").splitlines()
        check(len(rows) == len(rep["normalized_records"]) + 1, "CSV публикаций: число строк")

print(f"test_human_report: ошибок {len(errors)}")
for e in errors:
    print("  -", e)
sys.exit(1 if errors else 0)
