"""Запуск без зависимостей. python bot.py studio [--demo]"""
import argparse
from getpass import getpass
import json
import os
import time
from urllib.request import Request, urlopen

from flows import TITLES, connect, step


def process(db, bot, chat, text, update_id=None, admin=None):
    """Фиксируем диалог и номер обновления в одной транзакции."""
    with db:
        if update_id is not None:
            if update_id < offset(db, bot):
                return []
            db.execute("INSERT OR REPLACE INTO offsets VALUES (?,?)", (bot, update_id + 1))
        if chat is None:
            return []
        if text == "/id":
            return [(chat, f"Ваш Telegram ID — {chat}", [])]
        if text == "/recent" and chat == admin:
            rows = db.execute("SELECT id,body FROM requests WHERE bot=? ORDER BY id DESC LIMIT 10",
                              (bot,))
            lines = [f"№{i} · {body}" for i, body in rows]
            return [(chat, "\n\n".join(lines) or "Заявок пока нет.", [])]
        saved = db.execute("SELECT data FROM sessions WHERE bot=? AND chat=?", (bot, chat)).fetchone()
        state = json.loads(saved[0]) if saved else {}
        before = state.copy()
        changes = db.total_changes
        reply, buttons = step(db, bot, chat, state, text)
        changed = db.total_changes > changes
        db.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?)", (bot, chat, json.dumps(state)))
        messages = [(chat, reply, buttons)]
        if admin and before.get("stage") == "confirm" and changed:
            messages.append((admin, reply + "\n" + before["body"], []))
        if admin and before.get("stage") == "delete" and changed:
            messages.append((admin, f"Отменена бронь №{before['number']}", []))
        return messages


def offset(db, bot):
    row = db.execute("SELECT next_id FROM offsets WHERE bot=?", (bot,)).fetchone()
    return row[0] if row else 0


def api(token, method, **data):
    url = f"https://api.telegram.org/bot{token}/{method}"
    request = Request(url, data=json.dumps(data).encode(), headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=40) as response:
        payload = json.load(response)
    if not payload.get("ok"):
        raise ValueError("Telegram API")
    return payload["result"]


def poll(db, bot, token, admin):
    while True:
        try:
            updates = api(token, "getUpdates", offset=offset(db, bot), timeout=25,
                          allowed_updates=["message"])
        except (OSError, ValueError) as error:
            code = getattr(error, "code", None)
            if code in (401, 404, 409):
                raise SystemExit(f"Telegram {code}. Проверьте токен, webhook и вторую копию бота.")
            print("Нет ответа от Telegram. Повтор через 5 секунд.")
            time.sleep(5)
            continue
        for update in updates:
            message = update.get("message", {})
            chat = message.get("chat", {})
            personal = chat.get("type") == "private" and "text" in message
            replies = process(db, bot, chat["id"] if personal else None,
                              message.get("text", ""), update["update_id"], admin)
            for recipient, text, buttons in replies:
                args = dict(chat_id=recipient, text=text)
                if buttons:
                    args["reply_markup"] = {
                        "keyboard": [[{"text": label}] for label in buttons],
                        "resize_keyboard": True,
                    }
                try:
                    api(token, "sendMessage", **args)
                except (OSError, ValueError):
                    print("Не удалось доставить сообщение. Заявки доступны через /recent.")


def demo(bot):
    db = connect(":memory:")
    text = "/start"
    while True:
        for chat, reply, buttons in process(db, bot, 1, text, admin=2):
            print("\n" + ("Менеджер" if chat == 2 else "Бот") + " → " + reply)
            for n, label in enumerate(buttons, 1):
                print(f"{n}. {label}")
            if chat == 1:
                choices = buttons
        text = input("Номер, текст или /exit > ").strip()
        if text == "/exit":
            return
        if text.isdecimal() and len(text) <= 2 and 1 <= int(text) <= len(choices):
            text = choices[int(text) - 1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bot", choices=TITLES)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    if args.demo:
        demo(args.bot)
    else:
        secret = os.getenv("BOT_TOKEN") or getpass("Токен Telegram (ввод скрыт) > ").strip()
        if not secret.partition(":")[0].isdecimal() or not secret.partition(":")[2]:
            raise SystemExit("Нужен токен от BotFather.")
        owner = int(os.getenv("ADMIN_CHAT_ID") or 0) or None
        if owner is not None and owner <= 0:
            raise SystemExit("Для уведомлений укажите ID личного чата.")
        print("Запущен", TITLES[args.bot], "· остановка Ctrl+C")
        poll(connect(args.bot + ".sqlite3"), args.bot, secret, owner)