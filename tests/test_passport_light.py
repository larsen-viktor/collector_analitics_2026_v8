"""Проверка passport_light.py без сети. Запуск из папки проекта: python tests\\test_passport_light.py"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import passport_light as pl

errors = []


def check(cond, text):
    if not cond:
        errors.append(text)


def raises(fn, text):
    try:
        fn()
    except pl.FormError:
        return
    errors.append(text)


form = (ROOT / "forms" / "example_sweden_election.txt").read_text(encoding="utf-8")
values = pl.parse_form(form)
passport, notes = pl.build_passport(values)

required = ["forecast_question", "resolution_criterion", "deadline", "geography", "subject", "verification_source"]
check(all(str(passport.get(f, "")).strip() for f in required), "обязательные поля паспорта не заполнены")
check(passport["deadline"] == "2026-09-30" and passport["as_of"] == "2026-08-15", "даты")
check(passport["collection_days"] == 180, "дни")
check(passport["evidence_for"] == [] and passport["evidence_against"] == [] and passport["historical_reference_group"] == "", "паспорт не слепой")
qs = passport["search_queries"]
check(sum(q["lang"] == "en" for q in qs) == 3 and sum(q["lang"] == "ru" for q in qs) == 2, f"число запросов: {len(qs)}")
check(all(q.get("gdelt_sourcelang") == "english" for q in qs if q["lang"] == "en"), "sourcelang для en")
check(all(q.get("gdelt") is False for q in qs if q["lang"] == "ru"), "gdelt выключен для ru")
check('"Sweden election"' in qs[0]["query"] and "Kristersson" in qs[0]["query"], "имена в запросе")
check(qs[0]["query"].count(" OR ") <= 3 + 4, "в запросе слишком много имён")
check(len(passport["must_have"][0]) == 10 and "Tidö Agreement" in passport["must_have"][0] and "Swedish" in passport["must_have"][0], f"must_have должен содержать имена и корни: {passport['must_have'][0]}")
check(any("первые 4" in n for n in notes), "заметка об ограничении имён")
check(isinstance(passport["must_have"][0], list) and len(passport["must_have"]) == 2, "must_have две группы")
json.dumps(passport, ensure_ascii=False)  # сериализуется

# ошибки анкеты
raises(lambda: pl.build_passport(pl.parse_form("Вопрос: x")), "нет обязательных полей")
bad = dict(values, **{"срок": "2026-08-01"})
raises(lambda: pl.build_passport(bad), "срез позже срока")
raises(lambda: pl.build_passport(dict(values, **{"срок": "31.12.2026"})), "формат даты")
raises(lambda: pl.parse_form("Что-то левое: 1"), "неизвестное поле")
raises(lambda: pl.parse_form("просто строка"), "строка без двоеточия")
raises(lambda: pl.build_passport(dict(values, **{"дней сбора": "abc"})), "дни не число")
# продолжение строк и алиас
v2 = pl.parse_form("Вопрос: a\n  b\nКритерий: c\n")
check(v2["вопрос"] == "a b" and v2["критерий да"] == "c", "продолжение/алиас")
# неизвестный класс и язык
p2, n2 = pl.build_passport(dict(values, **{"класс события": "xyz", "языки": "ro"}))
check(any("неизвестен" in n for n in n2) and any("ro" in n for n in n2), "заметки о классе и языке")
check(p2["search_queries"][0]["lang"] == "ro" and p2["search_queries"][0]["gdelt"] is False, "запрос для ro")
# без даты среза
p3, _ = pl.build_passport({k: v for k, v in values.items() if k != "дата среза"})
check("as_of" not in p3, "as_of не должен появляться без даты")
# шаблон
t = pl.make_template("deal")
check("Вопрос:" in t and "Класс события: deal" in t and "слепым" in t, "шаблон")
for k in pl.CLASSES:
    pl.make_template(k)
    pp, _ = pl.build_passport(dict(values, **{"класс события": k}))
    check(len(pp["search_queries"]) >= 3 and pp["themes"], f"класс {k}")
# ссылка Google News
check(pl.google_news_link("a b", "en").startswith("https://news.google.com/search?q=a+b"), "ссылка")

# регрессия 07.12.2026: без корней фильтр резал заголовки с «Sweden»/«Swedish»
v_no_roots = {k: v for k, v in values.items() if k != "слова фильтра"}
v_no_roots["предмет"] = "Swedish election"
p_nr, n_nr = pl.build_passport(v_no_roots)
check("Swedish" in p_nr["must_have"][0], "слово предмета должно попасть в фильтр")
check(any("Слова фильтра" in n for n in n_nr), "заметка про отсутствие корней")

# проба заголовков (нужен filters.py рядом; в проекте он есть)
try:
    import filters  # noqa: F401
    titles = ["Sweden election poll shows tight race", "Kristersson campaigns ahead of vote", "Moderates seats forecast",
              "Eurovision winner announced in Sweden", "Local cat saves child", "Sweden Democrats coalition talks",
              "Riksdag candidate list unveiled", "Football: Sweden wins election-year friendly"]
    r = pl.check_titles(passport, titles)
    check(r["total"] == 8 and r["excluded"] == 2, f"исключения: {r}")
    r2 = pl.check_titles(p_nr, ["Sweden's left bloc narrows gap in election poll", "Swedish PM faces tough campaign"])
    check(r2["passed"] >= 1, f"заголовок со Swedish должен пройти: {r2}")
    r3 = pl.check_titles(passport, ["Sweden's left bloc narrows gap in election poll"])
    check(r3["passed"] == 1, f"заголовок с Sweden должен пройти при корнях: {r3}")
    check(r["passed"] >= 4 and 0 < r["share"] < 1, f"прошли: {r}")
    check(1 in r["fails"] or 0 in r["fails"], "должна быть группа с отказами")
    check(pl.verdict(0.7).startswith("хорошо") and pl.verdict(0.4).startswith("средне") and pl.verdict(0.1).startswith("плохо"), "вердикты")
except ImportError:
    print("filters.py не найден: проба заголовков пропущена")

# файл на диск
with tempfile.TemporaryDirectory() as d:
    out = Path(d) / "x" / "p.json"
    pl.main([str(ROOT / "forms" / "example_sweden_election.txt"), "--out", str(out)])
    check(out.is_file() and json.loads(out.read_text(encoding="utf-8"))["subject"] == "Sweden election", "файл паспорта")
    # совместимость с загрузчиком проекта, если он доступен
    try:
        import passport as project_passport
        loaded = project_passport.load_forecast_passport(str(out))
        check(loaded["collection_days"] == 180, "load_forecast_passport")
    except ImportError:
        print("passport.py проекта не найден: проверка совместимости пропущена")

print(f"test_passport_light: ошибок {len(errors)}")
for e in errors:
    print("  -", e)
sys.exit(1 if errors else 0)
