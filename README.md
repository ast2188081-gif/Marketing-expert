# ИИ-агент контента для Instagram

Агент для эксперта: **контент-план → сценарии рилс → дизайн каруселей → монтаж видео → публикация**.
Тексты пишет Claude (Anthropic) от вашего лица по профилю из `brand.yaml`,
видео монтирует ffmpeg, слайды верстаются по фирменному шаблону, публикация идёт через официальный Instagram API.

## Что умеет

| Шаг | Команда | Результат |
|---|---|---|
| Контент-план | `plan` | таблица на N дней: дата, формат (рилс/карусель), рубрика, тема, хук, цель, тезисы, CTA → `.md`, `.csv` (Excel/Google Таблицы), `.json` |
| Сценарий рилс | `script` | раскадровка по сценам: что в кадре, что говорить, надписи, обложка, музыка, советы по съёмке, подпись и хештеги |
| Карусель | `carousel` | тексты 6–10 слайдов + готовые JPEG 1080×1350 в вашем стиле и подпись |
| Монтаж | `edit` | из исходников с телефона: кадр 9:16, вырезка пауз (джамп-каты), субтитры с подсветкой слов, хук на первые 3 сек, музыка с приглушением под голос, нормализация громкости, обложка |
| Публикация | `publish` | карусель или рилс в Instagram (всегда спрашивает подтверждение) |
| Диалог | `chat` | пишете задачу своими словами — агент сам вызывает нужные шаги |

## Веб-версия (Vercel)

Контент-план, сценарии рилс и карусели работают прямо в браузере, без установки.
Монтаж видео и публикация в Instagram пока доступны только на компьютере (см. ниже).

В Vercel → проект → Settings → Environment Variables нужны две переменные:
- `ANTHROPIC_API_KEY` — ключ с console.anthropic.com;
- `APP_PASSWORD` — придумайте пароль: без него сайт не пустит (чтобы никто чужой не тратил ваш баланс Claude).

После изменения переменных: Deployments → последний деплой → Redeploy.
Профиль эксперта на сайте редактируется во вкладке «Профиль» и хранится в вашем браузере.

## Установка на компьютер (один раз)

1. Python 3.10+ и ffmpeg (`brew install ffmpeg` на Mac, `winget install ffmpeg` на Windows).
2. В папке проекта:
   ```bash
   python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   playwright install chromium
   ```
3. Доступ к Claude: `ant auth login` (вход через браузер) **или** ключ из console.anthropic.com в `.env`.
4. `cp .env.example .env` и заполните (Instagram и хранилище нужны только для публикации).
5. Заполните **`brand.yaml`** — это главное: ниша, аудитория, боли, продукты, тон, рубрики, цвета.
6. Необязательно, для точных субтитров по речи: `pip install faster-whisper`.

## Рабочий цикл

```bash
# 1. План на месяц (можно задать фокус, напр. запуск продукта)
python main.py plan --days 30 --focus "запуск наставничества 20 января"
#   → output/plans/plan_2026-12-13.md / .csv / .json

# 2. Карусель по 3-й публикации плана — тексты + готовые слайды
python main.py carousel --plan output/plans/plan_2026-12-13.json --id 3
#   поправили текст в carousel.json → перерисовать:
python main.py render output/carousels/<тема>/carousel.json

# 3. Сценарий рилс по 1-й публикации
python main.py script --plan output/plans/plan_2026-12-13.json --id 1
#   снимаете по раскадровке на телефон (можно одним дублем или несколькими клипами)

# 4. Монтаж
python main.py edit IMG_0001.MOV IMG_0002.MOV --script output/scripts/<тема>.json --music music.mp3

# 5. Публикация
python main.py publish carousel output/carousels/<тема>
python main.py publish reel output/videos/<тема>
python main.py quota   # лимит публикаций на сутки
```

Или всё словами: `python main.py chat` →
«Сделай план на 2 недели, потом карусель по второй теме и сценарий рилс по первой».

## Настройка публикации в Instagram

Нужен **профессиональный аккаунт** (Автор или Бизнес).

1. developers.facebook.com → Create App → продукт **Instagram** → «API setup with Instagram login».
2. Добавьте свой аккаунт, сгенерируйте токен с правами `instagram_business_basic`, `instagram_business_content_publish`.
3. В `.env`: `IG_USER_ID`, `IG_ACCESS_TOKEN`, `IG_GRAPH_HOST=graph.instagram.com`.
   (Если используете вход через Facebook-страницу — `graph.facebook.com`.)
4. Instagram скачивает файлы по публичной ссылке, поэтому нужно хранилище: любой S3-совместимый бакет
   с публичным чтением (Cloudflare R2, Yandex Object Storage, AWS S3, Selectel). Заполните `S3_*` в `.env`.

Лимит API — 50 публикаций в сутки. Долгоживущий токен действует 60 дней, затем его нужно обновить.

## Стиль каруселей

`brand.yaml → design`: шаблон `bold` (тёмный, контрастный) или `light` (светлый), цвета фона/текста/акцента,
шрифт, подпись-ник. Вёрстка — в `agent/templates/slide.html.j2` (обычный HTML/CSS, можно менять под себя).
Примеры: `examples/preview/`.

## Важно знать

- **Музыка:** через API нельзя добавить треки из библиотеки Instagram. Используйте музыку без авторских
  ограничений (royalty-free) или публикуйте без музыки и добавляйте трек в приложении.
- **Субтитры:** без `faster-whisper` они строятся из текста сценария с приблизительным таймингом —
  хорошо, если говорите близко к тексту. С `faster-whisper` — точно по речи.
- **Модель:** по умолчанию Claude Opus 5.5 (`CLAUDE_MODEL` в `.env` меняет). Если модель откажет по
  соображениям безопасности, API автоматически повторит запрос на резервной модели.
- Всё, что создаёт агент, лежит в `output/` — можно проверить и поправить перед публикацией.

## Структура

```
brand.yaml            профиль эксперта и фирменный стиль
main.py               точка входа (CLI)
agent/
  planner.py          контент-план
  scripts.py          сценарии рилс
  carousel.py         тексты и рендер слайдов
  templates/          HTML-шаблон слайда
  video.py            автомонтаж (ffmpeg)
  instagram.py        публикация (Instagram Graph API)
  hosting.py          загрузка медиа в S3-хранилище
  chat.py             диалоговый режим
  llm.py, prompts.py, models.py   работа с Claude
```
