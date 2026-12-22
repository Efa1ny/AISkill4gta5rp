# Памятка мейнтейнера

Репозиторий — один плагин для Claude и ChatGPT/Codex. Общая часть — `skills/`, у платформ различаются только манифесты:

- Claude: `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`
- Codex: `plugin.json`, `.agents/plugins/marketplace.json`

Папку `commands/` не добавляй: Codex её не поддерживает, входы сделаны скиллами. По той же причине не пиши в скиллах `$ARGUMENTS`.

## Где что лежит

- `skills/gta5rp-mirror-legislation/SKILL.md` — методика анализа, ядро плагина. Правовые вопросы отвечай по нему.
- `…/references/laws/` — законы, `…/references/practices/` — практика Пленума, `…/references/law-map.md` — карта «вопрос → статьи».
- `skills/gta5rp-forum-documents/`, `skills/gta5rp-forum-navigation/` — документы и форум.
- `mirror-on`, `mirror-off`, `mirror-law`, `mirror-review`, `check-claim`, `read-thread` — тонкие входы без норм внутри.

## Правила

- Законы в скиллах не пересказывай: пересказ устаревает. Пиши номер статьи, его проверит `check_law_refs.py --docs`.
- После любой правки подними `version` в обоих `plugin.json`: без этого обновление не дойдёт.
- После смены закона проверь, не устарели ли методика, таблица частых ошибок и практика (СК 35.14).

## Обновление законов

```bash
python skills/gta5rp-mirror-legislation/scripts/sync_mirror_laws.py   # нужен GTA5RP_XF_USER или --html-dir
python skills/gta5rp-mirror-legislation/scripts/build_laws_index.py --check
python skills/gta5rp-mirror-legislation/scripts/check_law_refs.py --docs
```

Просмотри `git diff`: форум иногда отдаёт списки, оторванные от статьи. Версию скрипт поднимает сам.
