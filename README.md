# ⚔️ Blackjack Дуель — деплой на Railway

## Крок 1 — Отримай токен бота
1. Відкрий [@BotFather](https://t.me/BotFather) у Telegram
2. Напиши `/newbot`, дай ім'я боту
3. Скопіюй токен (виглядає як `123456789:ABCdef...`)

## Крок 2 — Завантаж файли на GitHub
1. Зайди на [github.com](https://github.com) → "New repository"
2. Назви репозиторій `blackjack-duel`, зроби **Public**
3. Натисни "uploading an existing file"
4. Перетягни ВСІ файли з папки (включно з папкою `static/`)
5. Натисни "Commit changes"

## Крок 3 — Задеплой на Railway
1. Зайди на [railway.app](https://railway.app) → "Start a New Project"
2. Обери "Deploy from GitHub repo"
3. Авторизуй GitHub і вибери репозиторій `blackjack-duel`
4. Railway сам знайде `Procfile` і запустить сервер
5. Після деплою: натисни на проект → "Settings" → "Networking" → "Generate Domain"
6. Скопіюй URL — він виглядає як: `https://blackjack-duel-production.up.railway.app`

## Крок 4 — Налаштуй bot.py
Відкрий `bot.py` і заміни два рядки:
```python
BOT_TOKEN   = "123456789:ABCdef..."          # ← твій токен
RAILWAY_URL = "https://blackjack-duel-production.up.railway.app"  # ← твій URL
```

## Крок 5 — Запусти бота локально
```bash
# Windows
pip install -r requirements.txt
python bot.py

# Або залиш бота теж на Railway (додай окремий сервіс)
```

## Крок 6 — Перевір що все працює
Відкрий браузер: `https://ВАШ_URL.railway.app`
Має з'явитись: `{"status": "Blackjack Duel server running ✅"}`

## Крок 7 — Грай!
1. Гравець 1: `/create` → отримує код кімнати
2. Гравець 2: `/join КОД`
3. Обидва натискають кнопку → гра починається!

---

## Як працює дуель
| Ситуація | Результат |
|---|---|
| Обидва побили дилера | Хто більше набрав → забирає обидві ставки |
| Один bust, інший переміг | Переможець отримує x2 своєї ставки |
| Нічия між гравцями | Ставки повертаються |
| Гравець банкрут ($0) | Гра завершена |
