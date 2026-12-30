"""Runs without a key and without the internet: a small server on this computer plays the API.

recorded.json is a real public answer of whattrack.io/api/demo from 30 December 2026, cut to three cards.
"""
import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from mcp import Client
from whattrack import WhatTrack

from whattrack_mcp import server

module = sys.modules["whattrack_mcp.server"]
KEY = "test-key-that-must-not-show"
RECORDED = json.loads((Path(__file__).parent / "recorded.json").read_text(encoding="utf-8"))
HEAD = {"currency": "GBP", "as_of": RECORDED["as_of"], "plan": "free"}
CARD = RECORDED["cards"][0]
ESTIMATE = {**CARD, "prices": [{"finish": "normal", "grader": None, "grade": None, "price": 120, "sales": 0, "days": None, "low": None, "high": None, "basis": "estimate", "last_sold": None}]}
SETS = [{"game": "pokemon", "lang": lang, "code": code, "name": name, "released": None, "total": 1, "cards": 1, "with_price": 1}
        for lang, code, name in [("en", "30C", "30th Celebration"), ("en", "MEP", "MEP Black Star Promos"), ("en", "SWSHP", "SWSH Black Star Promos"), ("ja", "X1", "Only Japanese")]]
LEFT = {"X-Plan": "free", "X-RateLimit-Remaining": "9", "X-Daily-Remaining": "88", "X-Daily-Reset": "7200"}


class Api(BaseHTTPRequestHandler):
    seen, answers = [], []

    def do_GET(self):
        Api.seen.append((self.path, dict(self.headers)))
        status, answer, headers = Api.answers.pop(0)
        raw = json.dumps(answer).encode()
        self.send_response(status)
        for name, value in {"Content-Length": str(len(raw)), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *_):
        pass


class Tools(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = HTTPServer(("127.0.0.1", 0), Api)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def setUp(self):
        Api.seen, Api.answers = [], []
        module._sets, module._client = None, WhatTrack(KEY, base_url=f"http://127.0.0.1:{self.http.server_port}")

    def say(self, answer, status=200, **headers):
        Api.answers.append((status, answer, {**LEFT, **{k.replace("_", "-"): v for k, v in headers.items()}}))

    def fault(self, status, code, **headers):
        self.say({"error": {"code": code, "message": "Words."}}, status, **headers)

    async def ask(self, tool, **arguments):
        async with Client(server) as c:
            r = await c.call_tool(tool, arguments)
        self.assertNotIn(KEY, r.model_dump_json())
        return r.content[0].text if r.is_error else r.structured_content

    def asked(self, n=-1):
        address = urlsplit(Api.seen[n][0])
        return address.path, {k: v[0] for k, v in parse_qs(address.query).items()}

    async def test_four_tools_that_only_read(self):
        async with Client(server) as c:
            tools = (await c.list_tools()).tools
        self.assertEqual({t.name for t in tools}, {"find_card", "card_price", "newest_uk_sales", "set_prices"})
        self.assertTrue(all(t.annotations.read_only_hint and t.description for t in tools))

    async def test_find_card(self):
        self.say({**HEAD, "found": 3, "cards": RECORDED["cards"]})
        a = await self.ask("find_card", query="umbreon ex 110", set_code="MEP", language="en")
        self.assertEqual(self.asked(), ("/v2/cards", {"q": "umbreon ex 110", "lang": "en", "set": "MEP", "limit": "10", "offset": "0"}))
        self.assertEqual(Api.seen[0][1]["Authorization"], f"Bearer {KEY}")
        card = a["cards"][0]
        self.assertEqual((card["name"], card["set"], card["page"]), ("Umbreon ex", "MEP Black Star Promos", "https://whattrack.io/card/" + CARD["id"]))
        real = CARD["prices"][0]
        self.assertEqual(card["prices"][0], {"finish": "holo", "price": f"£{real['price'] / 100:.2f}", "price_from": "real UK sales", "sales": real["sales"],
                                             "newest_sale": real["last_sold"], "lowest": f"£{real['low'] / 100:.2f}", "highest": f"£{real['high'] / 100:.2f}"})
        self.assertEqual((a["requests_left_today"], a["prices_as_of"]), (88, RECORDED["as_of"]))
        self.assertIn("https://whattrack.io", a["source"])

    async def test_an_estimate_is_called_one(self):
        self.say({**HEAD, "card": ESTIMATE})
        a = await self.ask("card_price", card_id=CARD["id"])
        self.assertEqual(a["card"]["prices"], [{"finish": "normal", "price": "£1.20", "price_from": "our estimate, no recent UK sale"}])

    async def test_no_price_yet(self):
        self.say({**HEAD, "card": {**CARD, "prices": []}})
        a = await self.ask("card_price", card_id=CARD["id"], real_sales_only=True)
        self.assertEqual((a["card"]["prices"], self.asked()[1]), ("no price yet", {"basis": "uk_sales"}))

    async def test_newest_sales(self):
        sale = {"card_id": CARD["id"], "finish": "holo", "grader": "ACE", "grade": "10", "price": 3312, "sold_at": "2026-12-17", "place": "live_show"}
        self.say({**HEAD, "sales": [sale, {**sale, "grader": None, "grade": None}], "next": None})
        a = await self.ask("newest_uk_sales", days=7)
        self.assertEqual(self.asked(), ("/v2/sales", {"days": "7", "limit": "20"}))
        self.assertEqual(a["sales"][0], {"card_id": CARD["id"], "sold": "2026-12-17", "price": "£33.12", "finish": "holo", "graded": "ACE 10"})
        self.assertNotIn("graded", a["sales"][1])

    async def test_newest_sales_without_business(self):
        self.fault(403, "plan")
        self.say({**HEAD, "card": CARD})
        a = await self.ask("newest_uk_sales", card_id=CARD["id"])
        self.assertIn("Business", a["note"])
        self.assertEqual((a["card"]["prices"][0]["newest_sale"], self.asked()[1]), (CARD["prices"][0]["last_sold"], {"basis": "uk_sales"}))
        self.fault(403, "plan")
        self.assertIn("https://whattrack.io/api/#plans", await self.ask("newest_uk_sales"))

    async def test_a_set_by_name_or_code_and_page(self):
        self.say({**HEAD, "sets": SETS})
        self.say({**HEAD, "found": 53, "cards": RECORDED["cards"]})
        a = await self.ask("set_prices", set_name="30th celebration")
        self.assertEqual(self.asked()[1], {"lang": "en", "set": "30C", "priced": "1", "limit": "50", "offset": "0"})
        self.assertEqual((a["set_code"], a["next_page"]), ("30C", 2))
        self.say({**HEAD, "found": 53, "cards": RECORDED["cards"]})
        a = await self.ask("set_prices", set_name="30c", page=2)
        self.assertEqual((self.asked()[1]["offset"], len(Api.seen)), ("50", 3))  # the list of sets was not asked for again
        self.assertNotIn("next_page", a)

    async def test_a_set_that_is_not_clear(self):
        self.say({**HEAD, "sets": SETS})
        self.assertRegex(await self.ask("set_prices", set_name="black star promos"), r"several.*MEP.*SWSHP")
        self.assertIn("No set called 'Only Japanese' in language 'en'", await self.ask("set_prices", set_name="Only Japanese"))
        self.assertEqual(len(Api.seen), 1)

    async def test_the_day_is_used_up(self):
        self.fault(429, "day_limit", X_Daily_Remaining="0", Retry_After="7200")
        text = await self.ask("find_card", query="pikachu")
        self.assertIn("Today's requests on this WhatTrack key are used up. New ones come in about 2 hours. Do not try again before that.", text)
        self.assertEqual(len(Api.seen), 1)

    async def test_too_many_in_a_minute(self):
        self.fault(429, "minute_limit", Retry_After="23")
        self.assertIn("Wait 23 seconds", await self.ask("find_card", query="pikachu"))

    async def test_wrong_key_and_unknown_card(self):
        self.fault(401, "wrong_key")
        self.assertIn("https://whattrack.io/api/signup/", await self.ask("find_card", query="pikachu"))
        self.fault(404, "no_card")
        self.assertIn("Words.", await self.ask("card_price", card_id="x"))

    async def test_wrong_arguments_never_reach_the_api(self):
        self.assertIn("limit", await self.ask("find_card", query="pikachu", limit=500))
        self.assertEqual(Api.seen, [])

    async def test_no_key(self):
        module._client = None
        with mock.patch.dict(os.environ, {"WHATTRACK_KEY": ""}):
            self.assertIn("Set WHATTRACK_KEY", await self.ask("find_card", query="pikachu"))


class Program(unittest.TestCase):
    def test_starts_without_a_key_and_speaks_only_the_protocol(self):
        hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}}
        env = {k: v for k, v in os.environ.items() if k != "WHATTRACK_KEY"}
        p = subprocess.run([sys.executable, "-m", "whattrack_mcp"], input=json.dumps(hello) + "\n", capture_output=True, text=True, timeout=30, env=env)
        lines = [json.loads(x) for x in p.stdout.splitlines()]
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "whattrack")


if __name__ == "__main__":
    unittest.main()
