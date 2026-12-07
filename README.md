# 🎅 Telegram-бот «Тайный Санта»

Полноценный Telegram-бот на русском языке для организации игры «Тайный Санта» с удобным интерфейсом на базе Telegram Inline Keyboard, хранением данных в SQLite и автоматическими напоминаниями через APScheduler.

---

## ⚡ Быстрый запуск в 1 клик (Windows)

1. Получите токен бота у [@BotFather](https://t.me/BotFather) (`/newbot`).
2. Дважды нажмите на **`start_bot.bat`** в папке `D:\secret-santa-bot`.
3. При первом запуске скрипт сам попросит вставить токен, сохранит `.env` и сразу запустит бота.

Чтобы потом поменять токен или время напоминаний — дважды нажмите **`change_token.bat`**.

---

## ✨ Возможности

- **Создание игр**: название (опционально), бюджет подарка в рублях (фиксированный или диапазон), дата вручения, описание (опционально), автоматическое добавление организатора и генерация уникальной ссылки вида `https://t.me/BOT_USERNAME?start=game_GAME_ID`.
- **Присоединение по ссылке**: пошаговый ввод имени/псевдонима и пожелания к подарку, уведомление организатора, защита от повторного входа, входа в закрытую или уже разыгранную игру.
- **Добавление участников вручную**: по `@username` или `Telegram ID` с обязательным подтверждением участия самим пользователем и понятной подсказкой, если человек ещё не нажимал `/start`.
- **Умная жеребьёвка**:
  - минимум 3 подтверждённых участника;
  - никто не дарит подарок самому себе;
  - строгая биекция (каждый дарит ровно одному и получает ровно от одного);
  - криптографически случайное распределение с избеганием повторения пар из предыдущих игр;
  - защита от повторного запуска (блокировка + транзакция SQLite);
  - личные сообщения каждому участнику и отчёт организатору при ошибках доставки.
- **Панель организатора**: список участников с пожеланиями и статусами, удаление участников и отзыв приглашений до старта, редактирование бюджета/даты/названия/описания, закрытие/открытие набора, отмена и завершение игры, просмотр полной таблицы распределения (недоступна обычным участникам).
- **Дополнительные функции**:
  - кнопка **«🎁 Мой получатель»**;
  - редактирование собственной анкеты и пожелания до старта жеребьёвки;
  - автоматические напоминания за **3 дня** до вручения и **в день вручения** (восстанавливаются после перезапуска бота);
  - защита от двойных нажатий на кнопки.

---

## 📁 Структура проекта

```text
secret-santa-bot/
├── main.py                  # Точка входа, запуск бота, middleware и lifecycle
├── config.py                # Загрузка конфигурации из .env
├── database.py              # Асинхронная работа с SQLite (aiosqlite)
├── requirements.txt         # Зависимости Python
├── .env.example             # Пример файла переменных окружения
├── handlers/
│   ├── __init__.py          # Сборка роутеров
│   ├── common.py            # Общие хелперы отображения и проверки
│   ├── start.py             # /start, deep-link, главное меню, «Мои игры», «Как играть»
│   ├── create_game.py       # FSM создания игры
│   ├── join_game.py         # FSM входа по ссылке и подтверждения ручных приглашений
│   ├── game_menu.py         # Комната игры, панель организатора, настройки, анкета
│   ├── draw.py              # Подтверждение и запуск жеребьёвки
│   └── fallback.py          # Обработка произвольных сообщений и устаревших кнопок
├── keyboards/
│   ├── __init__.py
│   ├── main_menu.py         # Клавиатуры главного меню и списка игр
│   └── game.py              # Клавиатуры комнаты игры, настроек и подтверждений
├── services/
│   ├── __init__.py
│   ├── draw_service.py      # Алгоритм случайной жеребьёвки с учётом истории пар
│   ├── game_service.py      # Бизнес-логика, рассылка результатов, ручные приглашения
│   └── scheduler_service.py # Планировщик напоминаний APScheduler
├── utils/
│   ├── __init__.py
│   ├── dates.py             # Парсинг и форматирование русских дат
│   ├── validators.py        # Валидация бюджета, имён, username, ID, экранирование HTML
│   ├── locks.py             # Блокировки и middleware от повторных нажатий
│   └── states.py            # FSM-состояния aiogram
└── tests/                   # Автоматические тесты (pytest)
```

---

## 🤖 1. Создание бота через BotFather

1. Откройте Telegram и найдите официального бота [@BotFather](https://t.me/BotFather).
2. Отправьте команду `/newbot`.
3. Введите отображаемое имя бота, например: `Тайный Санта`.
4. Введите уникальный username бота, оканчивающийся на `bot`, например: `my_secret_santa_2026_bot`.
5. Скопируйте выданный **HTTP API Token** (выглядит примерно так: `1234567890:AAF...`).
6. *(Опционально)* Через `/setdescription` и `/setuserpic` добавьте праздничное описание и аватарку.

---

## ⚙️ 2. Установка зависимостей

Требуется **Python 3.12+**.

### Windows (PowerShell)

```powershell
cd D:\secret-santa-bot
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Linux / VPS (Ubuntu / Debian)

```bash
cd /opt/secret-santa-bot
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

---

## 🔐 3. Настройка файла `.env`

Скопируйте `.env.example` в `.env` и вставьте токен из BotFather:

```powershell
Copy-Item .env.example .env
```

Пример содержимого `.env`:

```env
BOT_TOKEN=1234567890:AAExampleTokenReplaceMeWithRealBotToken
DATABASE_PATH=data/secret_santa.db
TIMEZONE=Europe/Moscow
REMINDER_HOUR=10
LOG_LEVEL=INFO
```

---

## ▶️ 4. Запуск бота

### Локально (Windows)

```powershell
cd D:\secret-santa-bot
.\.venv\Scripts\python.exe main.py
```

### Локально (Linux / macOS)

```bash
source .venv/bin/activate
python main.py
```

### Запуск на VPS как systemd-сервис (Linux)

Создайте файл `/etc/systemd/system/secret-santa-bot.service`:

```ini
[Unit]
Description=Secret Santa Telegram Bot
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/opt/secret-santa-bot
ExecStart=/opt/secret-santa-bot/.venv/bin/python /opt/secret-santa-bot/main.py
Restart=always
RestartSec=5
EnvironmentFile=/opt/secret-santa-bot/.env

[Install]
WantedBy=multi-user.target
```

Активируйте и запустите сервис:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now secret-santa-bot
sudo systemctl status secret-santa-bot
```

---

## 🧪 5. Запуск тестов

```powershell
cd D:\secret-santa-bot
.\.venv\Scripts\pytest.exe -v
```

---

## 🗄️ 6. Структура базы данных (SQLite)

База данных создаётся автоматически при первом запуске (`PRAGMA foreign_keys = ON`, `journal_mode = WAL`).

### Таблица `users`
Хранит пользователей Telegram, запускавших бота (нужна для поиска по `@username` и проверки готовности к получению личных сообщений).

| Поле | Тип | Описание |
|---|---|---|
| `telegram_id` | `INTEGER PRIMARY KEY` | Telegram ID пользователя |
| `username` | `TEXT` | Username в нижнем регистре без `@` |
| `first_name` | `TEXT` | Имя в Telegram |
| `last_name` | `TEXT` | Фамилия в Telegram |
| `has_started` | `INTEGER` | Признак запуска бота (`1` / `0`) |
| `created_at` | `TEXT` | Время первого запуска (ISO UTC) |
| `updated_at` | `TEXT` | Время последнего обновления |

### Таблица `games`
Хранит игровые комнаты и состояние напоминаний.

| Поле | Тип | Описание |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Внутренний ID игры |
| `game_code` | `TEXT UNIQUE NOT NULL` | Уникальный код пригласительной ссылки (`start=game_<game_code>`) |
| `creator_id` | `INTEGER NOT NULL` | Telegram ID организатора |
| `title` | `TEXT NOT NULL` | Название игры |
| `budget_text` | `TEXT NOT NULL` | Отображаемый бюджет (`1 500 ₽`, `от 500 до 3 000 ₽`) |
| `budget_min` | `INTEGER NOT NULL` | Минимальная сумма бюджета |
| `budget_max` | `INTEGER NOT NULL` | Максимальная сумма бюджета |
| `gift_date` | `TEXT NOT NULL` | Дата вручения подарков (`YYYY-MM-DD`) |
| `description` | `TEXT NOT NULL` | Дополнительное описание игры |
| `status` | `TEXT NOT NULL` | `open` / `drawn` / `finished` / `cancelled` |
| `is_registration_open` | `INTEGER NOT NULL` | Открыт ли набор новых участников (`1` / `0`) |
| `reminder_3d_sent` | `INTEGER NOT NULL` | Отправлено ли напоминание за 3 дня |
| `reminder_0d_sent` | `INTEGER NOT NULL` | Отправлено ли напоминание в день вручения |
| `created_at` | `TEXT NOT NULL` | Дата создания |
| `drawn_at` | `TEXT` | Время проведения жеребьёвки |
| `finished_at` | `TEXT` | Время завершения / отмены игры |

### Таблица `participants`
Подтверждённые участники игр (`UNIQUE(game_id, telegram_id)` гарантирует одно участие на аккаунт).

| Поле | Тип | Описание |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | ID записи |
| `game_id` | `INTEGER NOT NULL` | FK → `games(id) ON DELETE CASCADE` |
| `telegram_id` | `INTEGER NOT NULL` | Telegram ID участника |
| `display_name` | `TEXT NOT NULL` | Имя или псевдоним в игре |
| `wishlist` | `TEXT NOT NULL` | Пожелание к подарку |
| `status` | `TEXT NOT NULL` | `confirmed` |
| `joined_at` | `TEXT NOT NULL` | Время присоединения |

### Таблица `invitations`
Ручные приглашения, ожидающие подтверждения от пользователя (до согласия человек не попадает в `participants`).

| Поле | Тип | Описание |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | ID приглашения |
| `game_id` | `INTEGER NOT NULL` | FK → `games(id) ON DELETE CASCADE` |
| `invited_by` | `INTEGER NOT NULL` | Telegram ID организатора |
| `target_telegram_id` | `INTEGER` | Telegram ID приглашённого (если известен) |
| `target_username` | `TEXT` | Username приглашённого в нижнем регистре |
| `status` | `TEXT NOT NULL` | `pending` / `accepted` / `declined` / `cancelled` |
| `created_at` | `TEXT NOT NULL` | Время создания |
| `updated_at` | `TEXT NOT NULL` | Время обновления |

### Таблица `assignments`
Результаты жеребьёвки с жёсткими ограничениями на уровне БД:
`CHECK(giver_telegram_id != receiver_telegram_id)`, `UNIQUE(game_id, giver_telegram_id)`, `UNIQUE(game_id, receiver_telegram_id)`.

| Поле | Тип | Описание |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | ID назначения |
| `game_id` | `INTEGER NOT NULL` | FK → `games(id) ON DELETE CASCADE` |
| `giver_telegram_id` | `INTEGER NOT NULL` | Telegram ID дарителя (Тайного Санты) |
| `receiver_telegram_id` | `INTEGER NOT NULL` | Telegram ID получателя |
| `created_at` | `TEXT NOT NULL` | Время фиксации жеребьёвки |
