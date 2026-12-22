#!/usr/bin/env python3
"""Офлайн-поиск по законам, практике Пленума и OOC-правилам сервера GTA 5 RP Mirror.

Метаданные законов (алиасы, редакции) — laws_index.json, тексты — references/laws/*.md и references/practices/*.md.
Внешних библиотек не требует (Python 3.10+).

Примеры:
  python search_mirror_law.py --list                               # все НПА, алиасы, редакции
  python search_mirror_law.py --law УК --toc                       # оглавление: выбрать соседние составы
  python search_mirror_law.py --law ПК --article 1.4 1.4.1 1.5     # статьи дословно + связи с другими нормами
  python search_mirror_law.py --query "обыск машины без ордера"    # законы + практика + OOC, с учётом склонений
  python search_mirror_law.py --ooc --query "штурм"                # только OOC-правила
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_laws_index import load_articles  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent.parent
LAWS_DIR = BASE_DIR / "references" / "laws"
PRACTICES_DIR = BASE_DIR / "references" / "practices"
INDEX_PATH = LAWS_DIR / "laws_index.json"
OOC_PATH = LAWS_DIR / "ooc_rules_mirror.md"
MAX_LINKS = 15


def load_index() -> dict:
    if not INDEX_PATH.exists():
        sys.stderr.write(f"Ошибка: Индекс законов не найден: {INDEX_PATH}\n")
        sys.exit(1)
    return json.loads(INDEX_PATH.read_text(encoding="utf-8"))


def find_law_slug(index: dict, name_or_alias: str) -> str | None:
    query = name_or_alias.strip().casefold()
    laws = index.get("laws", {})
    if query in laws:
        return query
    for slug, meta in laws.items():
        if query in [a.casefold() for a in meta.get("aliases", [])]:
            return slug
    for slug, meta in laws.items():
        title = meta.get("title", "").casefold()
        if query in title or any(query in a.casefold() for a in meta.get("aliases", [])):
            return slug
    return None


def short_name(index: dict, slug: str) -> str:
    alias = (index["laws"][slug].get("aliases") or [slug])[0]
    return alias.upper() if len(alias) <= 3 else alias


def list_laws(index: dict):
    laws = index.get("laws", {})
    print(f"=== Законодательная база сервера Mirror (Всего НПА: {len(laws)}) ===")
    print(f"{'Слаг / Код':<32} | {'Статей':<6} | {'Редакция':<12} | {'Название'}")
    print("-" * 90)
    for slug, meta in laws.items():
        aliases = ", ".join(meta.get("aliases", [])[:3])
        ed = meta.get("edition_date") or "-"
        print(f"{slug:<32} | {meta.get('articles_count', 0):<6} | {ed:<12} | {meta.get('title', '')} (Алиасы: {aliases})")


def print_toc(index: dict, slug: str):
    print(f"=== {index['laws'][slug]['title']} — оглавление ===")
    chapter = None
    for num, art in load_articles(index["laws"][slug]).items():
        if art["chapter"] != chapter:
            chapter = art["chapter"]
            print(f"\n[{chapter}]")
        head = art["text"].splitlines()[0]
        print(head if len(head) <= 110 else head[:110].rstrip() + "…")


def search_article(index: dict, slug: str, article_num: str) -> list[dict]:
    law_meta = index.get("laws", {}).get(slug)
    if not law_meta:
        return []
    articles = load_articles(law_meta)
    target = article_num.strip().rstrip(".*")
    # Точный номер, включая повторы вида «14 (Раздел 6 …)»
    results = [art for num, art in articles.items() if num == target or num.startswith(target + " (")]
    # Иначе — только вложенные пункты (17.6 → 17.6.1); подстрочные совпадения (7.1 в 17.15) не берём
    return results or [art for num, art in articles.items() if num.startswith(target + ".")]


def practice_status(raw: str) -> str:
    m = re.search(r"\*\*Статус\*\*:\s*(.+)", raw)
    return "ПРОЕКТ, не обязателен" if m and m[1].casefold().startswith("проект") else "утверждено"


def article_links(index: dict, slug: str, number: str) -> dict[str, list[str]]:
    """Связи статьи: на что ссылается она, кто ссылается на неё, где разъяснена Пленумом."""
    from check_law_refs import iter_refs  # модули зависят друг от друга

    def points_here(ref_slug: str, ref_num: str) -> bool:
        # «статья 8 Закона» — отсылка и к её пунктам 8.1, 8.2
        return ref_slug == slug and (ref_num == number or
                                     ("." not in ref_num and number.startswith(ref_num + ".")))

    outgoing: dict[str, None] = {}
    incoming: dict[str, None] = {}
    for src_slug, meta in index["laws"].items():
        for src_num, art in load_articles(meta).items():
            own = src_slug == slug and art["number"] == number
            for ref_slug, ref_num, _ in iter_refs(index, src_slug, art["text"]):
                if own and not points_here(ref_slug, ref_num):
                    outgoing[f"{short_name(index, ref_slug)} {ref_num}"] = None
                elif not own and points_here(ref_slug, ref_num):
                    incoming[f"{short_name(index, src_slug)} {src_num}"] = None
    practice = []
    for path in sorted(PRACTICES_DIR.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        if any(points_here(s, n) for s, n, _ in iter_refs(index, None, raw)):
            practice.append(f"references/practices/{path.name} ({practice_status(raw)})")
    nested = [n for n in load_articles(index["laws"][slug]) if n.startswith(number + ".")]
    return {"nested": nested, "outgoing": list(outgoing), "incoming": list(incoming), "practice": practice}


def print_links(links: dict[str, list[str]]):
    for key, label in (("nested", "Пункты той же статьи"), ("outgoing", "Отсылает к"),
                       ("incoming", "На неё ссылаются"), ("practice", "Разъяснена Пленумом")):
        items = links[key]
        if items:
            tail = f" и ещё {len(items) - MAX_LINKS}" if len(items) > MAX_LINKS else ""
            print(f"  {label}: {', '.join(items[:MAX_LINKS])}{tail}")


def normalize(text: str) -> str:
    return text.casefold().replace("ё", "е")


def query_stems(query: str) -> list[re.Pattern]:
    """Слова запроса → шаблоны начала слова без окончания («машины» → «маши…»).

    shortcut: грубый стемминг обрезкой, синонимов не знает; если промахов станет много — словарь синонимов.
    """
    words = re.findall(r"[\w.*-]+", normalize(query))
    words = [w for w in words if len(w) > 2] or words
    stems = []
    for w in words:
        if w[0].isdigit():
            stems.append(rf"(?<![\d.]){re.escape(w)}(?![\d])")
        else:
            stems.append(rf"\b{re.escape(w[:-2] if len(w) >= 6 else w[:-1] if len(w) == 5 else w)}")
    return [re.compile(s) for s in stems]


def score_text(stems: list[re.Pattern], phrase: str, title: str, text: str) -> float:
    title, text = normalize(title), normalize(text)
    hits = [len(s.findall(text)) for s in stems]
    matched = sum(1 for h in hits if h)
    if matched * 3 < len(stems) * 2:  # нужны хотя бы 2/3 слов запроса
        return 0
    score = 10 * matched / len(stems) + sum(min(h, 3) for h in hits) / len(stems)
    score += 3 * sum(1 for s in stems if s.search(title)) / len(stems)
    return score + (5 if phrase in text else 0)


def ooc_rules() -> list[tuple[str, str]]:
    """OOC-правила: (раздел, текст правила вместе с примечаниями под ним)."""
    section, rules = "", []
    for line in OOC_PATH.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("#"):
            section = s.lstrip("# ")
        elif rules and rules[-1][0] == section and re.match(r"•|Исключени|Примечани|Пример|[а-яё]", s):
            rules[-1] = (section, rules[-1][1] + "\n" + s)
        elif s:
            rules.append((section, s))
    return rules


def search_text(index: dict, query: str, law_slug: str | None = None, ooc_only: bool = False) -> list[dict]:
    stems, phrase = query_stems(query), normalize(query.strip())
    if not stems:
        return []
    results = []

    def add(source: str, slug: str, law_title: str, chapter: str, article: str, title: str, text: str):
        score = score_text(stems, phrase, title, text)
        if score:
            results.append({"source": source, "law_slug": slug, "law_title": law_title, "chapter": chapter,
                            "article": article, "title": title, "text": text, "score": round(score, 2)})

    if not ooc_only:
        for slug in [law_slug] if law_slug else index["laws"]:
            meta = index["laws"][slug]
            for num, art in load_articles(meta).items():
                add("law", slug, meta["title"], art["chapter"], num, art["title"], art["text"])
    if not ooc_only and not law_slug:
        for path in sorted(PRACTICES_DIR.glob("*.md")):
            raw = path.read_text(encoding="utf-8")
            subject = re.search(r"^(?:\*\*|# .* — )(об? .+?)(?:\*\*)?$", raw.split("\n---\n")[0], re.M | re.I)
            for par in raw.split("\n\n"):
                if re.match(r"\d+\. ", par):
                    add("practice", path.name, f"Пленум ВС: {subject[1] if subject else path.stem} [{practice_status(raw)}]", "",
                        "п. " + par.split(".")[0], "", par.strip())
    if ooc_only or not law_slug:
        for section, text in ooc_rules():
            add("ooc_rule", "ooc_rules", "OOC-правила", section, (re.match(r"\d+(?:\.\d+)*", text) or ["—"])[0], "", text)

    results.sort(key=lambda r: r["score"], reverse=True)
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Поиск по законодательству сервера Mirror GTA 5 RP")
    parser.add_argument("--list", action="store_true", help="Список всех НПА и алиасов")
    parser.add_argument("--law", "-l", help="Название, слаг или аббревиатура закона (УК, ПК, СК, ЗОТ…)")
    parser.add_argument("--article", "-a", nargs="+", help="Номера статей через пробел (1.4 1.4.1 1.5)")
    parser.add_argument("--toc", action="store_true", help="Оглавление закона (вместе с --law)")
    parser.add_argument("--query", "-q", help="Слова или фраза: законы, практика Пленума, OOC-правила")
    parser.add_argument("--ooc", action="store_true", help="Искать только по OOC-правилам")
    parser.add_argument("--json", action="store_true", help="Вывод в JSON")
    args = parser.parse_args()

    index = load_index()

    if args.list:
        list_laws(index)
        return 0

    slug = None
    if args.law:
        slug = find_law_slug(index, args.law)
        if not slug:
            sys.stderr.write(f"Закон с названием/алиасом '{args.law}' не найден. Используйте --list для списка.\n")
            return 1
    if (args.article or args.toc) and not slug:
        sys.stderr.write("Укажите закон через --law (например, --law УК --article 17.6)\n")
        return 1

    if args.toc:
        print_toc(index, slug)
        return 0

    if args.article:
        found, missing = [], []
        for num in args.article:
            matches = search_article(index, slug, num)
            if not matches:
                missing.append(num)
            found += [{**m, "links": article_links(index, slug, m["number"])} for m in matches]
        if args.json:
            print(json.dumps(found, ensure_ascii=False, indent=2))
        elif found:
            print(f"=== {index['laws'][slug]['title']} ===")
            for m in found:
                if m["chapter"]:
                    print(f"[{m['chapter']}]")
                print(m["text"])
                print_links(m["links"])
                print("-" * 50)
        for num in missing:
            sys.stderr.write(f"Статья '{num}' не найдена в {slug}.\n")
        return 1 if missing else 0

    if args.query:
        matches = search_text(index, args.query, law_slug=slug, ooc_only=args.ooc)
        if args.json:
            print(json.dumps(matches[:15], ensure_ascii=False, indent=2))
        elif not matches:
            print(f"Ничего не найдено по запросу: '{args.query}'. Попробуй синонимы или --law <закон> --toc.")
        else:
            print(f"Найдено совпадений: {len(matches)} (показано до 10 лучших)\n")
            for i, m in enumerate(matches[:10], 1):
                print(f"{i}. [{m['source'].upper()}] {m['law_title']} — {m['chapter']} / {m['article']}")
                print(m["text"][:500] + ("…" if len(m["text"]) > 500 else ""))
                print("-" * 70)
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # Windows по умолчанию пишет в cp1251 → кракозябры в пайпе
    sys.exit(main())
