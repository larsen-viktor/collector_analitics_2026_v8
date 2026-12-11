"""
passport_light.py: лёгкий паспорт. Человек заполняет короткую анкету (текстовый файл «поле: значение»), скрипт собирает
из неё полный паспорт сборщика (JSON), который читает main.py как обычно (--passport-file). Без ИИ, без интернета.

Три режима:
  python passport_light.py --template [класс] [--out forms\\мой_кейс.txt]   пустая анкета с подсказками
  python passport_light.py forms\\мой_кейс.txt [--out passports\\мой_кейс_passport_v1.json]   анкета -> паспорт
  python passport_light.py --check passports\\мой_кейс_passport_v1.json titles.txt   проба: какая доля заголовков
      из файла titles.txt (по строке на заголовок, скопируй 30-50 из поиска Google News) проходит фильтры паспорта

Классы событий: election, deal, regulator, launch, price, negotiations, other.
Паспорт «слепой»: полей evidence_for/evidence_against нет, исход не подсказывается.
Любой сгенерированный паспорт можно открыть и править вручную: это обычный JSON.
"""

import argparse
import json
import re
import sys

from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

# --------------------------------------------------------------------------------------------
# Шаблоны по классам событий. kw_en/kw_ru: группы слов запроса; must: слова класса для must_have
# (короткие слова до 4 знаков ищутся как целые, длинные как основы: см. filters.py); themes: темы отчёта.
# --------------------------------------------------------------------------------------------
CLASSES = {
    "election": {
        "title": "выборы, голосования, опросы",
        "kw_en": [("опросы", "(poll OR polling OR survey OR approval)"),
                  ("выборы", "(election OR vote OR ballot OR seats OR results OR turnout)"),
                  ("кандидаты", "(candidate OR coalition OR campaign OR nominee OR forecast)")],
        "kw_ru": [("опросы", "(опрос OR рейтинг OR социология)"), ("выборы", "(выборы OR голосование OR мандаты OR коалиция)")],
        "must": ["poll", "survey", "election", "vote", "ballot", "seats", "coalition", "candidate", "campaign",
                 "опрос", "выбор", "голосован", "мандат", "коалиц", "кандидат"],
        "themes": {"Опросы": ["poll", "polling", "survey", "approval", "опрос"],
                   "Кандидаты и партии": ["candidate", "nominee", "party", "coalition", "кандидат", "партия"],
                   "Правила и суды": ["court", "ruling", "law", "ballot access", "redistricting", "суд"],
                   "Деньги и реклама": ["fundraising", "ad spending", "donors"],
                   "Повестка": ["economy", "inflation", "security", "immigration", "экономик"]}},
    "deal": {
        "title": "сделка слияния или поглощения",
        "kw_en": [("сделка", "(merger OR acquisition OR takeover OR bid OR offer OR deal)"),
                  ("регуляторы", "(antitrust OR approval OR regulator OR lawsuit OR review OR \"European Commission\")"),
                  ("закрытие", "(shareholders OR vote OR financing OR closing OR \"expected to close\")")],
        "kw_ru": [("сделка", "(слияние OR поглощение OR сделка OR предложение)")],
        "must": ["merger", "acquisition", "acquire", "takeover", "bid", "offer", "deal", "buyout", "слиян", "поглощ", "сделк"],
        "themes": {"Условия сделки": ["offer", "bid", "per share", "billion", "financing", "valuation"],
                   "Регуляторы и суды": ["antitrust", "regulator", "approval", "lawsuit", "court", "european commission"],
                   "Акционеры": ["shareholder", "stockholder", "vote", "board"],
                   "Конкуренты и альтернативы": ["rival", "competing", "counterbid", "alternative"],
                   "Закрытие": ["closing", "close", "completed", "finalize"]}},
    "regulator": {
        "title": "решение регулятора, правило, суд",
        "kw_en": [("решение", "(decision OR ruling OR approve OR approval OR reject OR deadline)"),
                  ("проект правила", "(proposal OR draft OR rule OR rulemaking OR comment)"),
                  ("суды и сроки", "(court OR appeal OR lawsuit OR delay OR postponed OR schedule)")],
        "kw_ru": [("решение", "(решение OR одобрение OR запрет OR срок OR суд)")],
        "must": ["decision", "ruling", "approve", "approval", "reject", "proposal", "rule", "court", "appeal", "решени", "одобрен", "суд"],
        "themes": {"Решения": ["decision", "ruling", "approve", "reject", "order"],
                   "Проекты и сроки": ["proposal", "draft", "deadline", "schedule", "comment"],
                   "Суды": ["court", "appeal", "lawsuit", "injunction"],
                   "Политика": ["congress", "white house", "lawmakers", "senator"],
                   "Отрасль": ["industry", "companies", "lobby"]}},
    "launch": {
        "title": "запуск, релиз, анонс продукта",
        "kw_en": [("анонс", "(launch OR release OR announce OR unveil OR \"release date\")"),
                  ("сроки", "(delay OR postponed OR schedule OR date OR rumor)"),
                  ("подготовка", "(production OR testing OR supply OR approval OR prototype)")],
        "kw_ru": [("анонс", "(запуск OR релиз OR анонс OR презентация)")],
        "must": ["launch", "release", "announce", "unveil", "delay", "production", "testing", "запуск", "релиз", "анонс"],
        "themes": {"Сроки": ["delay", "postponed", "schedule", "date", "target"],
                   "Производство": ["production", "supply", "factory", "components"],
                   "Испытания и допуски": ["test", "approval", "license", "certification"],
                   "Слухи и утечки": ["rumor", "leak", "report says", "analyst"],
                   "Конкуренты": ["rival", "competitor", "competing"]}},
    "price": {
        "title": "цена актива, курс, индекс",
        "kw_en": [("цена", "(price OR rally OR drop OR forecast OR record OR \"all-time high\")"),
                  ("спрос", "(demand OR flows OR supply OR ETF OR inventory OR positioning)"),
                  ("макро", "(rates OR inflation OR regulation OR dollar OR yields)")],
        "kw_ru": [("цена", "(цена OR курс OR рекорд OR прогноз OR падение)")],
        "must": ["price", "rally", "drop", "forecast", "record", "demand", "flows", "etf", "цена", "курс", "рекорд"],
        "themes": {"Цена и уровни": ["price", "record", "support", "resistance", "high", "low"],
                   "Спрос и потоки": ["demand", "flows", "etf", "inflows", "outflows"],
                   "Макро": ["rates", "inflation", "dollar", "yields", "fed"],
                   "Регулирование": ["regulation", "sec", "ban", "tax"],
                   "Прогнозы": ["forecast", "target", "analyst", "predict"]}},
    "negotiations": {
        "title": "переговоры, перемирие, соглашение",
        "kw_en": [("переговоры", "(talks OR negotiations OR summit OR ceasefire OR agreement)"),
                  ("позиции", "(sanctions OR concessions OR demands OR mediator OR guarantees)"),
                  ("прогресс", "(breakdown OR progress OR deadline OR proposal OR plan)")],
        "kw_ru": [("переговоры", "(переговоры OR перемирие OR соглашение OR саммит)")],
        "must": ["talks", "negotiations", "summit", "ceasefire", "agreement", "peace", "переговор", "перемир", "соглашен"],
        "themes": {"Переговоры": ["talks", "negotiations", "summit", "envoy", "mediation"],
                   "Условия сторон": ["demands", "concessions", "territory", "guarantees", "conditions"],
                   "Давление": ["sanctions", "tariffs", "pressure", "threat"],
                   "Обстановка": ["strike", "attack", "offensive", "front"],
                   "Посредники": ["mediator", "united nations", "trump", "european"]}},
    "other": {
        "title": "другое (общие слова)",
        "kw_en": [("новости", "(news OR report OR announce OR plan OR decision)"), ("прогнозы", "(forecast OR outlook OR expected OR analysts)")],
        "kw_ru": [("новости", "(новости OR сообщили OR план OR решение)")],
        "must": ["announce", "report", "plan", "decision", "forecast", "outlook", "expected", "сообщ", "решени", "прогноз"],
        "themes": {"Решения и планы": ["decision", "plan", "announce", "approve"],
                   "Прогнозы": ["forecast", "outlook", "expected", "analysts"],
                   "Сроки": ["deadline", "delay", "schedule", "date"]}},
}

# (ключ анкеты, поле, обязательное, подсказка)
GENERIC_WORDS = {"election", "elections", "merger", "acquisition", "takeover", "launch", "release", "price", "prices", "deal",
                 "news", "report", "decision", "talks", "negotiations", "vote", "poll", "polling", "ceasefire", "agreement"}

FIELDS = [
    ("вопрос", "question", True, "Одна фраза, на которую можно ответить ДА или НЕТ, со сроком. Пример: Будет ли до 30.11.2026 объявлено о закрытии сделки X?"),
    ("критерий да", "criterion", True, "Что именно считается ДА и что НЕ считается (слухи, планы, подписание). Иначе НЕТ."),
    ("срок", "deadline", True, "Дата, к которой событие должно наступить: ГГГГ-ММ-ДД."),
    ("дата среза", "as_of", False, "Только для проверки прошлого: ГГГГ-ММ-ДД, данные собираются до этой даты. Пусто = сегодня."),
    ("класс события", "klass", False, "election / deal / regulator / launch / price / negotiations / other. Пусто = other."),
    ("предмет", "subject", True, "2-3 слова на английском: о чём пишут новости. Пример: Warner Bros Discovery"),
    ("участники", "entities", False, "Главные имена и организации, через запятую."),
    ("синонимы", "aliases", False, "Другие написания и сокращения, через запятую."),
    ("слова фильтра", "roots", False, "Корни слов, которые почти всегда есть в заголовках по теме, через запятую (страна, город, главное слово). Без них фильтр пропускает только заголовки с точной фразой предмета или с именами. Пример: Sweden, Swedish"),
    ("исключить", "exclude", False, "Слова-мусор, через запятую (например: trailer, football)."),
    ("языки", "languages", False, "Коды через запятую. Поддержаны en и ru; для других языков запрос строится только по именам. Пусто = en."),
    ("география", "geography", False, "Где происходит событие. Пусто = не указана."),
    ("где проверить", "verification", True, "Официальный источник результата: сайт, реестр, пресс-релиз."),
    ("дней сбора", "days", False, "Сколько дней назад от даты среза собирать. Пусто = 180."),
]
KEY_ALIASES = {"критерий": "критерий да", "срок (ггг-мм-дд)": "срок"}


class FormError(Exception):
    pass


def make_template(klass="other"):
    info = CLASSES.get(klass, CLASSES["other"])
    out = ["# Анкета лёгкого паспорта. Строки с # игнорируются. Заполни значения после двоеточия.",
           f"# Класс «{klass}»: {info['title']}.", "# Доводы за и против НЕ пиши: паспорт должен быть слепым.", ""]
    for key, _, required, hint in FIELDS:
        value = klass if key == "класс события" else ""
        out.append(f"# {'ОБЯЗАТЕЛЬНО. ' if required else ''}{hint}")
        out.append(f"{key.capitalize()}: {value}")
        out.append("")
    return "\n".join(out)


def parse_form(text):
    """{ключ анкеты: значение}. Продолжение значения: следующие строки с отступом."""
    values, current = {}, None
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] in " \t" and current:
            values[current] = (values[current] + " " + line.strip()).strip()
            continue
        m = re.match(r"^\s*([^:]+?)\s*:\s*(.*)$", line)
        if not m:
            raise FormError(f"Строка не похожа на «поле: значение»: {line.strip()[:60]}")
        key = m.group(1).strip().lower()
        key = KEY_ALIASES.get(key, key)
        if key not in {f[0] for f in FIELDS}:
            raise FormError(f"Неизвестное поле «{m.group(1).strip()}». Допустимы: " + ", ".join(f[0] for f in FIELDS))
        current = key
        values[key] = m.group(2).strip()
    return values


def split_list(value):
    return [x.strip() for x in str(value or "").split(",") if x.strip()]


def parse_date(value, label):
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise FormError(f"«{label}»: нужна дата ГГГГ-ММ-ДД, сейчас «{value}»")


def quoted(term):
    return f'"{term}"' if re.search(r"\s", term) else term


def who_expr(terms):
    return "(" + " OR ".join(quoted(t) for t in terms) + ")"


def build_passport(values):
    """Из значений анкеты собирает полный паспорт (dict). Ошибки анкеты: FormError."""
    notes = []
    data = {code: values.get(key, "").strip() for key, code, _, _ in FIELDS}
    missing = [key for key, code, req, _ in FIELDS if req and not data[code]]
    if missing:
        raise FormError("Не заполнено: " + ", ".join(missing))
    deadline = parse_date(data["deadline"], "срок")
    as_of = parse_date(data["as_of"], "дата среза") if data["as_of"] else None
    if as_of and as_of >= deadline:
        raise FormError(f"Дата среза {as_of} должна быть раньше срока {deadline}")
    klass = (data["klass"] or "other").lower()
    if klass not in CLASSES:
        notes.append(f"Класс «{klass}» неизвестен, взят other.")
        klass = "other"
    info = CLASSES[klass]
    try:
        days = int(data["days"] or 180)
        if days <= 0:
            raise ValueError
    except ValueError:
        raise FormError("«Дней сбора»: нужно целое число больше нуля")
    languages = [l.lower() for l in split_list(data["languages"])] or ["en"]
    subject = data["subject"]
    if not re.search(r"[A-Za-z]", subject):
        notes.append("Предмет без латиницы: для английских запросов лучше написать его по-английски.")
    entities, aliases = split_list(data["entities"]), split_list(data["aliases"])
    roots = split_list(data["roots"])
    subject_words = [w for w in re.findall(r"[^\W\d_]{5,}", subject) if w.lower() not in GENERIC_WORDS]
    all_names = []
    for t in [subject] + entities + aliases:
        if t and t.lower() not in [n.lower() for n in all_names]:
            all_names.append(t)
    filter_words = list(all_names)
    for t in roots + subject_words:
        if t.lower() not in [x.lower() for x in filter_words]:
            filter_words.append(t)
    if not roots:
        notes.append("«Слова фильтра» не заданы: в фильтр добавлены только слова предмета ("
                     + (", ".join(subject_words) or "нет") + "). Заголовки с «Sweden», а не «Swedish», могут не пройти: впиши корни слов.")
    query_names = all_names[:4]   # в запрос не больше четырёх имён: длинные OR-цепочки хуже работают в GDELT
    if len(all_names) > 4:
        notes.append(f"В запросы вошли первые 4 имени из {len(all_names)}; в фильтр must_have вошли все.")
    who = who_expr(query_names)

    queries = []
    for lang in languages:
        if lang == "en":
            for label, kw in info["kw_en"]:
                queries.append({"label": label, "lang": "en", "query": f"{who} {kw}", "gdelt_sourcelang": "english"})
        elif lang == "ru":
            for label, kw in info["kw_ru"]:
                queries.append({"label": f"{label} (ru)", "lang": "ru", "query": f"{who} {kw}", "gdelt": False})
        else:
            queries.append({"label": f"имена ({lang})", "lang": lang, "query": who, "gdelt": False})
            notes.append(f"Язык «{lang}»: запрос только по именам, слов класса для него нет.")
    if len(queries) > 6:
        notes.append("Запросов больше шести: сбор будет долгим из-за пауз GDELT.")

    passport = {
        "forecast_question": data["question"], "resolution_criterion": data["criterion"],
        "deadline": deadline.isoformat(), "geography": data["geography"] or "не указана", "subject": subject,
        "verification_source": data["verification"], "search_query": queries[0]["query"], "search_queries": queries,
        "entities": entities, "aliases": aliases, "exclude_terms": split_list(data["exclude"]) or ["horoscope", "giveaway"],
        "must_have": [filter_words, list(info["must"])],
        "themes": info["themes"], "required_data": [], "rss_feeds": [], "official_pages": [], "federal_register_queries": [],
        "launch_library": None, "prediction_markets": [], "site_searches": [], "sources": [], "source_settings": {},
        "evidence_for": [], "evidence_against": [], "historical_reference_group": "", "collection_days": days,
    }
    if as_of:
        passport["as_of"] = as_of.isoformat()
    return passport, notes


def google_news_link(query, lang):
    hl, gl, ceid = ("ru", "RU", "RU:ru") if lang == "ru" else ("en-US", "US", "US:en")
    return f"https://news.google.com/search?q={quote_plus(query)}&hl={hl}&gl={gl}&ceid={ceid}"


def check_titles(passport, titles):
    """Проба: доля заголовков, прошедших исключения и must_have; какая группа слов режет больше всего."""
    import filters
    groups = filters.normalize_must_have(passport.get("must_have"))
    exclude = filters.clean_exclude_terms(passport.get("exclude_terms"))
    themes = filters.normalize_themes(passport.get("themes"))
    passed, excluded, fails, examples, theme_count = 0, 0, Counter(), defaultdict_list(), Counter()
    for title in titles:
        if filters.matches_exclude(exclude, title):
            excluded += 1
            continue
        ok = True
        for i, group in enumerate(groups):
            if not any(filters.term_matches(title, t) for t in group):
                fails[i] += 1
                if len(examples[i]) < 3:
                    examples[i].append(title)
                ok = False
        if ok:
            passed += 1
            theme_count[filters.theme_of(title, themes)] += 1
    total = len(titles)
    share = passed / total if total else 0.0
    return {"total": total, "passed": passed, "excluded": excluded, "share": share, "fails": dict(fails),
            "examples": dict(examples), "themes": dict(theme_count)}


def defaultdict_list():
    from collections import defaultdict
    return defaultdict(list)


def verdict(share):
    if share >= 0.6:
        return "хорошо: фильтры пропускают большую часть заголовков по теме"
    if share >= 0.3:
        return "средне: добавь синонимы и слова класса или проверь, что в файле заголовки именно по теме"
    return "плохо: фильтры режут почти всё; проверь написание предмета и обязательные слова"


def run_check(passport_path, titles_path):
    passport = json.loads(Path(passport_path).read_text(encoding="utf-8"))
    titles = [t.strip() for t in Path(titles_path).read_text(encoding="utf-8").splitlines() if t.strip()]
    if not titles:
        raise SystemExit("В файле нет заголовков.")
    r = check_titles(passport, titles)
    print(f"Заголовков: {r['total']}; прошли: {r['passed']} ({r['share']:.0%}); исключено словами-мусором: {r['excluded']}")
    print("Вывод:", verdict(r["share"]))
    names = ["слова предмета и участников", "слова класса события"]
    for i, n in sorted(r["fails"].items()):
        label = names[i] if i < len(names) else f"группа {i + 1}"
        print(f"Не прошли по группе «{label}»: {n}")
        for ex in r["examples"].get(i, []):
            print("   -", ex[:110])
    if r["themes"]:
        print("Темы прошедших:", ", ".join(f"{k}: {v}" for k, v in sorted(r["themes"].items(), key=lambda x: -x[1])))


def run_build(form_path, out_path):
    values = parse_form(Path(form_path).read_text(encoding="utf-8"))
    passport, notes = build_passport(values)
    out = Path(out_path) if out_path else Path("passports") / (re.sub(r"[^\w]+", "_", passport["subject"]).strip("_").lower() + "_passport_v1.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(passport, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Паспорт создан: {out}")
    print(f"Запросов: {len(passport['search_queries'])}; период: {passport['collection_days']} дней"
          + (f"; срез: {passport['as_of']}" if passport.get("as_of") else ""))
    shown = set()
    for q in passport["search_queries"]:
        print(f"  [{q['lang']}] {q['label']}: {q['query']}")
        if q["lang"] not in shown:
            shown.add(q["lang"])
            print(f"       проверить вручную: {google_news_link(q['query'], q['lang'])}")
    for n in notes:
        print("Внимание:", n)
    print("Дальше: python passport_light.py --check", out, "titles.txt   (30-50 заголовков из поиска) для пробы фильтров.")


def main(argv=None):
    p = argparse.ArgumentParser(description="Лёгкий паспорт сборщика")
    p.add_argument("form", nargs="?", help="Файл анкеты")
    p.add_argument("--template", nargs="?", const="other", metavar="КЛАСС", help="Создать пустую анкету")
    p.add_argument("--check", nargs=2, metavar=("ПАСПОРТ", "ЗАГОЛОВКИ"), help="Проба фильтров на заголовках")
    p.add_argument("--out", default=None)
    args = p.parse_args(argv)
    try:
        if args.template is not None:
            text = make_template(args.template)
            if args.out:
                Path(args.out).parent.mkdir(parents=True, exist_ok=True)
                Path(args.out).write_text(text, encoding="utf-8")
                print(f"Анкета создана: {args.out}")
            else:
                print(text)
        elif args.check:
            run_check(*args.check)
        elif args.form:
            run_build(args.form, args.out)
        else:
            p.print_help()
    except FormError as exc:
        raise SystemExit(f"Ошибка анкеты: {exc}")


if __name__ == "__main__":
    main()
