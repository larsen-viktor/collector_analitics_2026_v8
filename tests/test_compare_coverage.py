"""Проверка compare_coverage.py на синтетике. Запуск из папки проекта: python tests\\test_compare_coverage.py"""
import json
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import compare_coverage as cc

errors = []


def check(cond, text):
    if not cond:
        errors.append(text)


def rec(i, title, day, src="google_news", dom="a.com"):
    return {"record_id": str(i), "source_id": src, "title": title, "domain": dom, "url": f"https://{dom}/{i}",
            "published_at": day, "metadata": {"title_normalized": title.lower()}}


A = {"topic": "A", "normalized_records": [
    rec(1, "Sweden election poll shows left bloc ahead", "20260801"), rec(2, "Kristersson coalition talks continue", "20260802"),
    rec(3, "Volvo profit", "20260803", "gdelt", "b.com"), rec(4, "Moderates slip in new poll", "20260810")],
    "events": [{"event_id": "E01", "title": "Sweden election poll shows left bloc ahead", "date_first": "2026-08-01", "sources_count": 5,
                "other_titles": [], "refs": []},
               {"event_id": "E02", "title": "Moderates slip in new poll", "date_first": "2026-08-10", "sources_count": 3, "other_titles": [], "refs": []},
               {"event_id": "E03", "title": "Completely unrelated fishing quota dispute", "date_first": "2026-08-11", "sources_count": 2, "other_titles": [], "refs": []}]}
B = {"topic": "B", "normalized_records": [
    rec(11, "Sweden election poll shows left bloc ahead", "20260801", dom="c.com"), rec(12, "Swedish Social Democrats unveil campaign", "20260805"),
    rec(13, "Moderates slip in new poll", "20260810", dom="c.com")],
    "events": [{"event_id": "E01", "title": "Swedish Social Democrats unveil campaign", "date_first": "2026-08-05", "sources_count": 1, "other_titles": [], "refs": []}]}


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


check(cc.similar(cc.tokens("Sweden election poll shows left bloc ahead"), cc.tokens("Sweden election poll shows left bloc ahead today")), "similar")
check(not cc.similar(cc.tokens("Volvo profit"), cc.tokens("Sweden election poll")), "not similar")
cov = cc.coverage(A["events"], B["normalized_records"], 15)
check([bool(r["hits"]) for r in cov] == [True, True, False], f"покрытие: {cov}")
html_text = cc.build_html(A, A["normalized_records"], B, B["normalized_records"], "Полный", "Лёгкий", 15, None)
check("Полный" in html_text and "Лёгкий" in html_text and "fishing quota" in html_text, "содержимое")
check("67%" in html_text, "доля покрытия 2 из 3 должна быть 67%")
pp = P(); pp.feed(html_text)
check(not pp.bad and not pp.stack, f"HTML не сбалансирован {pp.stack}")
with tempfile.TemporaryDirectory() as d:
    a, b = Path(d) / "a.json", Path(d) / "b.json"
    a.write_text(json.dumps(A), encoding="utf-8"); b.write_text(json.dumps(B), encoding="utf-8")
    cc.main([str(a), str(b), "--only-source", "google_news"])
    outs = list(Path(d).glob("*_vs_*.html"))
    check(len(outs) == 1, "файл не создан")
    _, recs = cc.load(a, "google_news")
    check(len(recs) == 3, "фильтр источника")
print(f"test_compare_coverage: ошибок {len(errors)}")
for e in errors:
    print("  -", e)
sys.exit(1 if errors else 0)
