from datetime import date, timedelta
import unittest
from unittest.mock import patch

from bot import process, poll
from flows import connect, step


class Bots(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        self.day = (date.today() + timedelta(days=2)).isoformat()

    def say(self, bot, *texts, user=1):
        for text in texts:
            replies = process(self.db, bot, user, text, admin=99)
        return replies[0][1]

    def count(self):
        return self.db.execute("SELECT COUNT(*) FROM requests").fetchone()[0]

    def test_studio(self):
        self.assertIn("галерею", self.say("studio", "Частые вопросы", "Когда будут фото?"))
        self.assertIn("буквами", self.say("studio", "Оставить заявку", "123"))
        self.assertIn("@username", self.say("studio", "Лена", "Портрет", "@a"))
        self.say("studio", "@example")
        self.assertEqual(self.count(), 0)
        replies = process(self.db, "studio", 1, "Подтвердить", 12, 99)
        self.assertEqual(replies[1][0], 99)
        self.assertIn("Лена", replies[1][1])
        self.assertEqual(process(self.db, "studio", 1, "Подтвердить", 12, 99), [])
        self.assertEqual(self.count(), 1)
        self.assertNotIn("Лена", self.say("studio", "/recent", user=3))
        self.assertIn("Лена", self.say("studio", "/recent", user=99))

    def test_cart(self):
        body = self.say("shop", "Худи", "Графит", "L", "Добавить", "@example")
        self.assertIn("HD-GR-L", body)
        self.assertIn("4400", body)
        self.say("shop", "Подтвердить", "Подтвердить")
        self.assertEqual(self.count(), 1)

    def test_reset(self):
        self.say("shop", "Футболка", "Графит", "XL", "Без шопера", "@example",
                 "/cancel", "Подтвердить")
        self.assertEqual(self.count(), 0)

    def test_booking_race(self):
        for user in (1, 2):
            self.say("lake", "Мостик", self.day, "@example", user=user)
        self.say("lake", "Подтвердить")
        self.assertIn("заняли", self.say("lake", "Подтвердить", user=2))
        self.assertEqual(self.count(), 1)
        self.assertIn("недоступна", self.say("lake", "Мостик", self.day, user=2))
        self.assertIn("сохранена", self.say("lake", "/start", "Беседка", self.day,
                                           "@example", "Подтвердить", user=2))

    def test_cancel_only_own(self):
        self.say("lake", "Мостик", self.day, "@example", "Подтвердить")
        self.say("lake", "Мои брони", "Отменить №1", "Да, отменить", user=3)
        self.assertEqual(self.count(), 1)
        self.say("lake", "Мои брони", "Отменить №1", "Да, отменить")
        self.assertEqual(self.count(), 0)
        self.assertIn("сохранена", self.say("lake", "Мостик", self.day, "@example", "Подтвердить"))

    def test_date_rollover(self):
        state = {}
        for msg in ("Беседка", self.day, "@example"):
            step(self.db, "lake", 1, state, msg)
        self.assertIn("наступила", step(self.db, "lake", 1, state, "Подтвердить",
                                       date.fromisoformat(self.day))[0])
        self.assertEqual(self.count(), 0)

    @patch("bot.api")
    def test_poll_private_only(self, fake):
        updates = [{"update_id": n, "message": {"chat": {"id": n, "type": kind}, "text": "/start"}}
                   for n, kind in enumerate(("group", "private"), 5)]
        fake.side_effect = [updates, {}, KeyboardInterrupt()]
        with self.assertRaises(KeyboardInterrupt):
            poll(self.db, "shop", "dummy", None)
        self.assertEqual(fake.call_count, 3)
        self.assertEqual(fake.call_args_list[1].kwargs["chat_id"], 6)
        self.assertEqual(fake.call_args_list[2].kwargs["offset"], 7)

    def test_id_does_not_reset_order(self):
        self.say("shop", "Худи")
        self.assertIn("ID — 1", self.say("shop", "/id"))
        self.assertIn("размер", self.say("shop", "Графит"))

    def test_conflict_does_not_notify_manager(self):
        for user in (1, 2):
            self.say("lake", "Мостик", self.day, "@example", user=user)
        self.say("lake", "Подтвердить")
        self.assertEqual(len(process(self.db, "lake", 2, "Подтвердить", admin=99)), 1)