"""Сценарии трёх ботов. Каждый шаг возвращает текст и кнопки."""
from datetime import date, timedelta
import re
import sqlite3

TITLES = {"studio": "Форма · заявка", "lake": "Плёс · бронь", "shop": "Нить · заказ"}
FAQ = {
    "Сколько стоит?": "Съёмка от 3 000 ₽ за час. Аренда зала включена.",
    "Когда будут фото?": "Отправим ссылку на галерею в течение 7 дней.",
    "Можно с питомцем?": "Да, предупредите фотографа при согласовании даты.",
}
PRODUCTS = {"Футболка": ("TS", 1900), "Худи": ("HD", 3900)}
COLORS = {"Графит": "GR", "Молочный": "ML"}
PLACES = ["Мостик", "Беседка"]
MENU = "В начало"


def connect(path):
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bot TEXT NOT NULL, chat INTEGER NOT NULL,
            body TEXT NOT NULL, slot TEXT UNIQUE,
            created TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS sessions (
            bot TEXT, chat INTEGER, data TEXT NOT NULL,
            PRIMARY KEY (bot, chat)
        );
        CREATE TABLE IF NOT EXISTS offsets (bot TEXT PRIMARY KEY, next_id INTEGER);
    """)
    return db


def home(bot, state):
    state.clear()
    if bot == "studio":
        return "Фотостудия «Форма». Чем помочь?", ["Оставить заявку", "Частые вопросы"]
    if bot == "lake":
        return "Плёс · отдых у озера. Выберите место на день.", PLACES + ["Мои брони"]
    return "Нить · базовая одежда. Что посмотрим?", list(PRODUCTS)


def dates(today):
    return [(today + timedelta(days=i)).isoformat() for i in range(1, 8)]


def available(db, place, today):
    taken = {r[0] for r in db.execute("SELECT slot FROM requests WHERE slot IS NOT NULL")}
    return [day for day in dates(today) if place + " " + day not in taken]


def step(db, bot, chat, state, text, today=None):
    """Состояние относится только к одной паре бот + личный чат."""
    today = today or date.today()
    text = text.strip()
    stage = state.get("stage", "start")
    if text in ("/start", "/cancel", MENU):
        return home(bot, state)
    if stage == "start":
        if bot == "studio":
            if text == "Частые вопросы":
                state["stage"] = "faq"
                return "Что хотите узнать?", list(FAQ) + [MENU]
            if text == "Оставить заявку":
                state["stage"] = "name"
                return "1/3 · Как вас зовут?", [MENU]
        elif bot == "lake":
            if text == "Мои брони":
                rows = db.execute("SELECT id, slot FROM requests WHERE bot=? AND chat=?",
                                  (bot, chat))
                ids = {f"Отменить №{i}": i for i, slot in rows if slot.split()[-1] > today.isoformat()}
                if not ids:
                    return "Предстоящих броней нет.", PLACES + [MENU]
                state.update(stage="cancel", ids=ids)
                entries = [f"№{i} · {slot}" for i, slot in db.execute(
                    "SELECT id, slot FROM requests WHERE bot=? AND chat=?", (bot, chat))
                    if i in ids.values()]
                return "Ваши брони\n" + "\n".join(entries), list(ids) + [MENU]
            if text in PLACES:
                state.update(stage="date", place=text)
                return "Свободные даты на неделю", available(db, text, today) + [MENU]
        elif text in PRODUCTS:
            state.update(stage="color", product=text)
            return f"{text} · {PRODUCTS[text][1]} ₽. Выберите цвет.", list(COLORS) + [MENU]
        return home(bot, state)

    if stage == "faq" and text in FAQ:
        return FAQ[text], list(FAQ) + ["Оставить заявку", MENU]
    if stage == "faq" and text == "Оставить заявку":
        state["stage"] = "name"
        return "1/3 · Как вас зовут?", [MENU]
    if stage == "name":
        if not (2 <= len(text) <= 40 and text[0].isalpha()
                and all(c.isalpha() or c in " -" for c in text)):
            return "Введите имя буквами, от 2 до 40 знаков.", [MENU]
        state.update(stage="service", name=text)
        return "2/3 · Какая съёмка нужна?", ["Портрет", "Семейная", "Для бренда", MENU]
    if stage == "service" and text in ("Портрет", "Семейная", "Для бренда"):
        state.update(stage="contact", body=f"{state['name']} · {text}")
        return "3/3 · Оставьте свой @username для связи.", [MENU]

    if stage == "cancel" and text in state["ids"]:
        state.update(stage="delete", number=state["ids"][text])
        return f"Освободить место по брони №{state['number']}?", ["Да, отменить", MENU]
    if stage == "delete" and text == "Да, отменить":
        removed = db.execute("DELETE FROM requests WHERE bot=? AND chat=? AND id=?",
                             (bot, chat, state["number"])).rowcount
        state.clear()
        return ("Бронь отменена." if removed else "Бронь не найдена."), [MENU]
    if stage == "date":
        options = available(db, state["place"], today)
        if text not in options:
            return "Эта дата недоступна. Выберите свободную.", options + [MENU]
        slot = state["place"] + " " + text
        state.update(stage="contact", body=slot, slot=slot)
        return "Оставьте свой @username для связи по брони.", [MENU]

    if stage == "color" and text in COLORS:
        state.update(stage="size", color=text)
        return "Выберите размер.", ["S", "M", "L", "XL", MENU]
    if stage == "size" and text in ("S", "M", "L", "XL"):
        code, price = PRODUCTS[state["product"]]
        sku = f"{code}-{COLORS[state['color']]}-{text}"
        state.update(stage="extra", price=price,
                     body=f"{state['product']} · {state['color']} · {text}\nАртикул {sku}")
        return "Добавить шопер за 500 ₽?", ["Добавить", "Без шопера", MENU]
    if stage == "extra" and text in ("Добавить", "Без шопера"):
        if text == "Добавить":
            state["price"] += 500
            state["body"] += "\n+ Шопер"
        state["body"] += f"\nИтого {state['price']} ₽"
        state["stage"] = "contact"
        return state["body"] + "\nВаш @username для связи?", [MENU]

    if stage == "contact":
        if not re.fullmatch(r"@[a-zA-Z][a-zA-Z0-9_]{4,31}", text):
            return "Укажите контакт в формате @username.", [MENU]
        state.update(stage="confirm", body=state["body"] + "\nКонтакт " + text)
        return "Проверьте данные перед отправкой менеджеру\n" + state["body"], ["Подтвердить", MENU]
    if stage == "confirm" and text == "Подтвердить":
        slot = state.get("slot")
        if slot and slot.split()[-1] <= today.isoformat():
            state.clear()
            return "Дата уже наступила. Выберите новую.", [MENU]
        try:
            row = db.execute("INSERT INTO requests(bot,chat,body,slot) VALUES(?,?,?,?)",
                             (bot, chat, state["body"], slot))
        except sqlite3.IntegrityError:
            state.clear()
            return "Эту дату уже заняли. Выберите другую.", [MENU]
        state.clear()
        status = "сохранён" if bot == "shop" else "сохранена"
        return f"{TITLES[bot]} №{row.lastrowid} {status}.", [MENU]
    return "Выберите действие на клавиатуре или вернитесь в начало.", [MENU]