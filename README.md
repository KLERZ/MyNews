<div align="center">

# 📰 MyNews Bot

**Telegram-бот для автоматического парсинга, перевода и публикации IT-новостей**

[![Python](https://img.shields.io/badge/Python-3.14-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?style=flat-square&logo=docker&logoColor=white)](https://www.docker.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg?style=flat-square)](LICENSE)

</div>

---

## 🔥 Возможности

- 📡 **Автоматический парсинг** RSS-лент (Habr, Xakep и другие)
- 🌍 **74 настроенных источника**: 44 RSS, 20 Reddit-сообществ и 10 Telegram-каналов, плюс Hacker News API
- 🤖 **AI-суммаризация** через OpenRouter (Gemini / любая модель)
- 🌐 **Перевод на русский** через бесплатный MyMemory; DeepL можно подключить отдельно
- 📝 **Telegram HTML** — жирный, курсив, код, цитаты
- 👍👎 **Голосование** — лайки и дизлайки на каждую новость
- 📖 **Подробнее** — AI-саммари по клику с тоглом "Оригинал"
- 📅 **Автопостинг** — запланированная публикация в канал
- 🛡️ **Fallback** — если переводчик недоступен, сохраняется оригинал; если ИИ недоступен, строится локальное extractive-саммари
- 📤 **Экспорт для ИИ** — команда `/exportai` отправляет администратору JSON со 100 последними новостями, ссылками и оценкой интересности
- 🖼️ **Обложка Habr** — отдельная кнопка удаляет метаданные, конвертирует картинку в WebP и гарантирует размер меньше 1 МБ
- ➕ **Свои RSS** — администратор добавляет и удаляет ленты кнопками в боте; адрес проверяется, настройки сохраняются в PostgreSQL
- 🧹 **Анонимайзер файлов** — удаление метаданных (EXIF) и рандомное имя

---

## 📸 Скриншоты

<!-- Замените пути на реальные скриншоты -->

<table>
  <tr>
    <td align="center"><b>🏠 Главная</b></td>
    <td align="center"><b>📄 Лента новостей</b></td>
    <td align="center"><b>📅 Автопостинг</b></td>
  </tr>
  <tr>
    <td><img src="screenshots/mainpage.avif" width="250"></td>
    <td><video src="https://github.com/user-attachments/assets/5c1e1503-c8ca-4fc7-9d02-2c39a6dc61c7" width="250" autoplay loop muted playsinline></video></td>
    <td><img src="screenshots/autopublic.avif" width="250"></td>
  </tr>
  <tr>
    <td align="center"><b>⏰ Выбор времени</b></td>
    <td align="center"><b>📆 Календарь</b></td>
    <td align="center"><b>🧹 Анонимайзер</b></td>
  </tr>
  <tr>
    <td><img src="screenshots/hour.avif" width="250"></td>
    <td><img src="screenshots/calendar.avif" width="250"></td>
    <td><img src="screenshots/clearmetadata.avif" width="250"></td>
  </tr>
</table>

---

## 🚀 Быстрый старт

### 🐳 Podman/Docker (локально)

```bash
# Клонируйте репозиторий
git clone https://github.com/your-username/mynews.git
cd mynews

# Создайте единственный файл настроек для Compose и заполните его
cp src/.env.example .env
nano .env
```

Для локального запуска через Compose и VPS приложение и PostgreSQL запускаются
вместе; данные БД сохраняются в Docker volume `postgres_data`. Установите
`DB_PASSWORD` в корневом `.env`; Compose передаст его приложению и PostgreSQL.
Не нужно создавать второй `src/.env` для контейнерного запуска.

```env
# .env — корень проекта, общие настройки бота и PostgreSQL
BOT_TOKEN=токен-от-BotFather
DEFAULT_ADMIN_ID=ваш-telegram-id
GROUP_ID=id-группы
CHANNEL_ID=id-канала
DB_PASSWORD=тот-же-длинный-случайный-пароль
DB_NAME=news_db
```

```bash
# Соберите образ и запустите контейнеры (миграции БД применятся автоматически)
docker compose up -d

# Полезные команды
docker compose logs -f app    # логи бота
docker compose down           # остановить контейнеры
docker compose up -d --build  # пересобрать образ после изменений
```

> 💡 Настройте `BOT_TOKEN`, `DEFAULT_ADMIN_ID`, `GROUP_ID` и `CHANNEL_ID`.
> В `.env` задайте `DB_HOST=db`, `DB_USER`, `DB_PASSWORD` и
> `DB_NAME`. Не коммитьте файлы `.env`. Habr RSS исключён по умолчанию;
> при необходимости установите `EXCLUDE_HABR=false`.

После запуска администратора открой `/start`, чтобы увидеть кнопки управления.
В «Управление RSS-лентами» можно добавить публичную RSS/Atom ссылку в формате
`Название | https://example.com/feed.xml`. Перевод заголовка и описания выполняется
отдельно: если бесплатный сервис упирается в лимит на длинном описании, успешный
перевод заголовка сохраняется, а оригинал описания остаётся как фолбек. Перевод
выполняется через MyMemory; при сбое исходное поле сохраняется, причина попадает в лог.

Обложка Habr кодируется в WebP. Сначала бот пробует lossless; если файл не помещается
в 1 МБ, он подбирает максимальное качество и при необходимости уменьшает размеры.
В ответе бот указывает, получилось ли сохранить пиксели без потерь.

### ☁️ Railway Free

Если не удаётся зарегистрироваться в OCI, можно попробовать Railway Free:
текущий тариф даёт $5 месячного использования без привязки карты. MyNews с
Telegram long polling должен работать постоянно, поэтому расходует этот лимит;
после исчерпания сервис остановится до следующего расчётного месяца. Это
подходит для бесплатного старта, но не гарантирует непрерывную работу при любом
объёме ресурсов.

Railway PostgreSQL и бот должны быть в одном проекте, база остаётся приватной.
В Railway добавь PostgreSQL, подключи репозиторий и установи `DB_URL_OVERRIDE`
как `${{Postgres.DATABASE_URL}}`. Добавь остальные переменные из
`src/.env.example`. Собери и запусти сервис из корня репозитория командой
`railway up`.

Для бесплатного облачного запуска без постоянно работающего контейнера можно
перенести бота на Cloudflare Workers с Telegram webhook, Cron Triggers и D1.
Это потребует переписать Python/aiogram приложение; текущий MyNews так запустить
нельзя. Railway подходит для запуска текущего контейнера, но его месячный
бесплатный кредит ограничен. Условия тарифов могут меняться.

### 💻 Локальная установка

```bash
cd src
pip install uv
uv sync
alembic upgrade head
python main.py
```

---

## ⚙️ Конфигурация

| Переменная | Описание | По умолчанию |
|-----------|----------|--------------|
| `BOT_TOKEN` | 🔑 Токен Telegram бота | — |
| `GROUP_ID` | 📢 ID группы для публикации | — |
| `CHANNEL_ID` | 📺 ID канала для автопостинга | — |
| `OPENROUTER_API_KEY` | 🤖 Ключ OpenRouter | — |
| `PARSER_TRANSLATION_REQUIRED` | Продолжать публикацию исходного текста при сбое перевода | `false` |
| `AI_EXTRACTIVE_FALLBACK_ENABLED` | Использовать локальное саммари при сбое ИИ | `true` |
| `PARSER_MIN_INTEREST_SCORE` | Минимальная оценка новости для публикации в группу (0–100) | `12` |
| `REDDIT_REQUEST_DELAY_SECONDS` | Пауза между запросами сабреддитов | `3` |
| `EXCLUDE_HABR` | Исключить все ленты Habr | `true` |
| `PROXY_URL` | 🌐 Необязательный SOCKS5 прокси | пусто |
| `AI_LANGUAGE` | 🌍 Язык суммаризации | `Russian` |
| `AI_SUMMARY_MAX_CHARS` | 📏 Макс. длина саммари | `2500` |

> 📋 Полный список в [`.env.example`](src/.env.example)

---

## 🌐 Прокси

Если хостинг требует SOCKS5-прокси, укажи его в переменной `PROXY_URL`:

```env
PROXY_URL=socks5://127.0.0.1:2080
```

По умолчанию бот подключается к Telegram напрямую.

---

## 🗄️ База данных

PostgreSQL автоматически разворачивается в Docker. Для хранения данных на SSD
укажите в корневом `.env`:

```env
SSD_MOUNT=/mnt/ssd
```

Каталог PostgreSQL монтируется в `/var/lib/postgresql`, как требуется
официальным Docker-образом PostgreSQL 18+. Файлы кластера PostgreSQL 18
сохраняются в `/mnt/ssd/postgres/18/docker/`.

---

## 🏗️ Структура

```
mynews/
├── src/
│   ├── ai/           🤖 AI (суммаризация, извлечение текста)
│   ├── bot/          🤖 Бот (хендлеры, клавиатуры, сервисы)
│   ├── core/         ⚙️ Конфигурация, БД, планировщик
│   ├── parser/       📡 RSS-парсеры
│   ├── utils/        🔧 Утилиты (перевод, календарь, инлайн)
│   ├── api/          🌐 FastAPI (вебхуки)
│   └── migrations/   🗃️ Миграции
├── Dockerfile        🐳 Multi-stage build
├── docker-compose.yml
└── README.md
```

---

## 🛠️ Стек

| Компонент | Технология |
|-----------|-----------|
| 🐍 Язык | Python 3.14 |
| 🤖 Бот | aiogram 3 |
| 🗄️ БД | PostgreSQL 18 |
| 🔄 ORM | SQLAlchemy + Alembic |
| 📡 Парсинг | feedparser + trafilatura |
| 🌐 Перевод | MyMemory API |
| 🧠 AI | OpenRouter |
| 🧹 Метаданные | Pillow |
| 🐳 Контейнеры | Docker Compose |

---

## 📄 Лицензия

[MIT](LICENSE)

---

<div align="center">

**⭐ Если проект понравился — поставьте звёздочку!**

</div>
