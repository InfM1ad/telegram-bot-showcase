"""SQLite state and a Chat Completions-compatible LLM adapter."""
import json
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlparse

import aiohttp

ROOT = Path(__file__).resolve().parents[1]
GUIDE = json.loads((ROOT / "docs/ai/guide.js").read_text(encoding="utf-8").removeprefix("const GUIDE = "))
ROUTES = {r["name"]: r for r in GUIDE["routes"]}


def update_trip(text, route, size):
    s = text.lower().replace("ё", "е")
    hits = [name for name, r in ROUTES.items() if r["stem"] in s]
    if len(hits) == 1:
        route = hits[0]
    groups = ("один одна одного одну", "двое двоих два две вдвоем двух",
              "трое троих втроем три трех", "четверо четверых четыре вчетвером",
              "пять пятеро пятерых", "шесть шестеро шестерых", "семь семеро семерых", "восемь восьмерых")
    s = re.sub(r"\w+ (?:дня|дней|день|ночи|ночей|тысяч|тыс|рублей|часа|часов)\b", "", s)
    words = set(re.findall(r"[а-я]+", s))
    for n, names in enumerate(groups, 1):
        if words.intersection(names.split()):
            size = n
            break
    number = re.search(r"\b([1-8])(?:\s*(?:чел|взрос|гост)|[.?! ]*$)", s)
    if number:
        size = int(number[1])
    return route, size


def price(route, size):
    if route and size:
        return f"{route} · гостей {size} · {ROUTES[route]['price'] * size:,} ₽".replace(",", " ")
    return "Для расчёта нужны направление и число гостей от 1 до 8."


class Model:
    def __init__(self, base, key, model):
        u = urlparse(base)
        if not (u.scheme == "https" or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1"))):
            raise ValueError("Укажите HTTPS API или локальный сервер.")
        self.url = base.rstrip("/") + "/chat/completions"
        self.key = key
        self.model = model

    async def reply(self, text, history, route, size):
        facts = json.dumps(GUIDE["routes"], ensure_ascii=False)
        prompt = (
            "Ты Ася, консультант демонстрационного проекта Север. Отвечай кратко по-русски. "
            "Цена указана на одного человека. Доверяй только этому каталогу: " + facts + ". "
            + GUIDE["included"] + f" Направление: {route or 'не задано'}, гостей: {size or 'не указано'}. "
            "Расчёт: " + price(route, size) + " "
            "Не придумывай даты или наличие мест. Не запрашивай контакты, не обещай оплату, "
            "рассылку или бронь. Заявка создаётся только командой /lead, напоминание — /remind."
        )
        payload = {"model": self.model, "messages": [
            {"role": "system", "content": prompt}, *history[-10:], {"role": "user", "content": text}],
            "max_tokens": 350, "temperature": 0.2}
        headers = {"Authorization": "Bearer " + self.key} if self.key else {}
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as session:
                async with session.post(self.url, json=payload, headers=headers, allow_redirects=False) as res:
                    if res.status != 200:
                        return None
                    data = await res.json()
                    result = data["choices"][0]["message"]["content"]
                    if isinstance(result, str) and result.strip():
                        return result.strip()[:2900]
        except (aiohttp.ClientError, TimeoutError, ValueError, LookupError, TypeError):
            pass
        return None


class Consultant:
    def __init__(self, path, model, admin):
        self.model, self.admin = model, admin
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS visitors(
            chat INTEGER PRIMARY KEY, route TEXT, size INTEGER, status TEXT DEFAULT 'Новый',
            history TEXT DEFAULT '[]', due INTEGER, last_id INTEGER DEFAULT -1)""")

    def get(self, chat):
        return self.db.execute("SELECT * FROM visitors WHERE chat=?", (chat,)).fetchone()

    async def manage(self, command, arg):
        if command == "/clients":
            rows = self.db.execute("SELECT * FROM visitors ORDER BY rowid DESC LIMIT 25")
            return "\n".join(f"{r['chat']} · {r['status']} · {r['route'] or '—'} · "
                             f"гостей {r['size'] or '—'}" for r in rows) or "Клиентов пока нет."
        if command == "/broadcast":
            count = self.db.execute("SELECT count(*) FROM visitors WHERE status='Выбирает'").fetchone()[0]
            return f"Предпросмотр для {count} клиентов в статусе «Выбирает»\n{arg}\nОтправлено 0."
        if not arg:
            return "Пример: /ask Что входит в тур на Алтай?"
        route, size = update_trip(arg, None, None)
        return await self.model.reply(arg, [], route, size) or "Модель недоступна."

    async def handle(self, chat, text, msg_id):
        text = text.strip()[:1000]
        head, _, arg = text.partition(" ")
        cmd = head.split("@")[0].lower()
        if cmd in ("/ask", "/clients", "/broadcast"):
            if chat != self.admin:
                return "Команда администратора."
            return await self.manage(cmd, arg)
        if cmd == "/forget":
            with self.db:
                self.db.execute("DELETE FROM visitors WHERE chat=?", (chat,))
            return "Локальная история и напоминание удалены."
        if cmd == "/id":
            return f"Ваш ID — {chat}"
        if cmd == "/start" or not self.get(chat):
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO visitors(chat) VALUES (?)", (chat,))
            return ("Север · учебный бот. Туры и заявки тестовые. Текст и последние реплики передаются "
                    "подключённой модели. Не вводите личные данные.\n"
                    "Напишите «Хочу в Карелию на двоих».\n/lead — тестовая заявка\n"
                    "/remind — напомнить один раз через сутки\n/stop — отключить\n/forget — удалить историю")
        row = self.get(chat)
        if row["last_id"] >= msg_id:
            return None
        route, size = row["route"], row["size"]
        status, due = row["status"], row["due"]
        history = json.loads(row["history"])
        if cmd == "/stop":
            due, result = None, "Напоминание отключено."
        elif cmd == "/remind":
            if status == "Заявка":
                return "Заявка уже создана. Напоминание не требуется."
            due, result = int(time.time()) + 86400, "Напомню через сутки. Для отмены — /stop."
        elif cmd == "/lead":
            if not (route and size):
                return price(route, size)
            status, due = "Заявка", None
            result = "Тестовая заявка. " + price(route, size) + ". Реального бронирования нет."
        elif cmd.startswith("/"):
            return "Доступные команды — /start"
        else:
            if re.search(r"\b(?:на |для |нас )?(?:0|9|\d{2,})\s*(?:чел|гост|взрос|[.?! ]*$)", text.lower()):
                return "В демо можно указать от 1 до 8 гостей."
            route, size = update_trip(text, route, size)
            if status == "Новый" or (route, size) != (row["route"], row["size"]):
                status = "Выбирает"
            reply = await self.model.reply(text, history, route, size)
            if not reply:
                return "Модель сейчас недоступна. Попробуйте позже.\n" + price(route, size)
            result = reply + ("\n\nРасчёт · " + price(route, size) if route and size else "")
            history.extend([{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
            # Не восстанавливаем напоминание, уже забранное планировщиком во время запроса к модели.
            due = self.get(chat)["due"]
        with self.db:
            self.db.execute("""UPDATE visitors SET route=?,size=?,status=?,history=?,due=?,last_id=?
                               WHERE chat=?""", (route, size, status, json.dumps(history[-10:]), due, msg_id, chat))
        return result

    def take_due(self, now):
        """One process, at-most-once. Claim before send to avoid duplicate messages."""
        with self.db:
            rows = self.db.execute("SELECT chat,route FROM visitors WHERE due<=? LIMIT 20", (now,)).fetchall()
            self.db.executemany("UPDATE visitors SET due=NULL WHERE chat=?", [(r["chat"],) for r in rows])
        return [(r["chat"], "Вернёмся к выбору тура? " + (r["route"] or "")) for r in rows]
