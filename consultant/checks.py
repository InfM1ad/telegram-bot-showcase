import tempfile
import unittest
from unittest.mock import AsyncMock
from pathlib import Path
from aiohttp import web
from aiohttp.test_utils import TestServer
from .service import Consultant, Model, update_trip


class DemoTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.sqlite3"
        self.model = AsyncMock()
        self.model.reply.return_value = "Демо"
        self.bot = Consultant(self.path, self.model, 99)
        self.addCleanup(self.bot.db.close)

    async def msg(self, text, n=1, who=10):
        return await self.bot.handle(who, text, n)

    async def test_memory_and_restart(self):
        await self.msg("/start")
        self.assertIn("36 000", await self.msg("В Карелию на двоих", 2))
        self.bot.db.close()
        self.bot = Consultant(self.path, self.model, 99)
        self.addCleanup(self.bot.db.close)
        self.assertIn("54 000", await self.msg("А на троих?", 3))
        self.assertEqual(self.model.reply.call_args.args[1][0]["content"], "В Карелию на двоих")
        self.assertIsNone(await self.msg("А на троих?", 3))
        self.assertIn("96 000", await self.msg("А Алтай?", 4))
        self.assertIn("96 000", await self.msg("А на пять дней?", 5))
        self.assertIn("от 1 до 8", await self.msg("А на 12 человек?", 6))

    async def test_timing(self):
        await self.msg("/start")
        await self.msg("/remind", 2)
        due = self.bot.get(10)["due"]
        self.assertFalse(self.bot.take_due(due - 1))
        self.assertEqual(len(self.bot.take_due(due)), 1)
        self.assertFalse(self.bot.take_due(due + 1))

    async def test_cancel_and_lead(self):
        await self.msg("/start")
        await self.msg("/remind", 2)
        await self.msg("/stop", 3)
        self.assertIsNone(self.bot.get(10)["due"])
        await self.msg("Дагестан на 4", 4)
        await self.msg("/remind", 5)
        self.assertIn("100 000", await self.msg("/lead", 6))
        self.assertIsNone(self.bot.get(10)["due"])
        self.assertIn("Заявка", await self.msg("/clients", who=99))
        self.assertIn("для 0", await self.msg("/broadcast тест", who=99))
        await self.msg("/forget", 7)
        self.assertIsNone(self.bot.get(10))

    async def test_access(self):
        for command in ["/ask вопрос", "/clients", "/broadcast пример"]:
            self.assertIn("администратора", await self.msg(command))
        self.model.reply.assert_not_called()
        self.assertEqual("Демо", await self.msg("/ask тест", who=99))
        self.assertIsNone(self.bot.get(99))

    async def test_separate_chats(self):
        await self.msg("/start")
        await self.msg("Карелия на двоих", 2)
        await self.msg("/start", who=11)
        await self.msg("На 3", 3, 11)
        self.assertIsNone(self.bot.get(11)["route"])
        self.assertEqual(self.bot.get(10)["size"], 2)

    async def test_model_failure(self):
        self.model.reply.return_value = None
        await self.msg("/start")
        self.assertIn("недоступна", await self.msg("Алтай", 2))
        self.assertEqual("[]", self.bot.get(10)["history"])

    async def test_http_adapter(self):
        seen = []

        async def handler(request):
            seen.append(await request.json())
            if len(seen) == 1:
                return web.json_response({"choices": [{"message": {"content": "Тестовый ответ"}}]})
            return web.Response(status=429)

        app = web.Application()
        app.router.add_post("/v1/chat/completions", handler)
        async with TestServer(app) as server:
            model = Model(str(server.make_url("/v1")), None, "test-model")
            self.assertEqual(await model.reply("тест", [], "Карелия", 3), "Тестовый ответ")
            self.assertIn("54 000", seen[0]["messages"][0]["content"])
            self.assertIsNone(await model.reply("тест", [], None, None))
        self.assertEqual(update_trip("На Алтай на двоих", None, None), ("Алтай", 2))
