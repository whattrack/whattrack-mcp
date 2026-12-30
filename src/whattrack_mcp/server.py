"""The MCP server: four tools that read the WhatTrack price API with the user's own key.

The key comes from the environment variable WHATTRACK_KEY and goes to the API only.
Nothing is written to disk; only the list of sets is kept in memory while the server runs.
"""
from __future__ import annotations

import functools
import threading
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field
from whattrack import LimitReached, PlanNeeded, WhatTrack, WhatTrackError, pounds

Answer = dict[str, Any]
CREDIT = "Prices by WhatTrack, https://whattrack.io"
SETS_FOR = 12 * 3600  # seconds the list of sets is used again

server = MCPServer(
    "whattrack",
    title="WhatTrack: UK Pokémon card prices",
    website_url="https://whattrack.io/api/",
    instructions=(
        "UK prices of Pokémon cards in pounds. Start with find_card: it gives the card id and already shows the prices. "
        "Always tell the user whether a price comes from real UK sales or is an estimate, as price_from says, "
        "and name the source with its link: " + CREDIT + ". "
        "Prices are a guide, not a valuation. A free key has 100 requests a day, so do not ask twice for the same thing."
    ),
)

_client: WhatTrack | None = None
_sets: tuple[float, list[Answer]] | None = None
_lock = threading.Lock()


def _api() -> WhatTrack:
    global _client
    with _lock:
        if _client is None:
            _client = WhatTrack()
        return _client


def _wait(seconds: int) -> str:
    if seconds < 120:
        return f"{seconds} seconds"
    minutes = round(seconds / 60)
    return f"{minutes} minutes" if minutes < 120 else f"about {round(minutes / 60)} hours"


def _words(e: WhatTrackError) -> str:
    """The sentence the assistant reads when something is wrong."""
    if isinstance(e, LimitReached) and e.code == "day_limit":
        limits = _client.limits if _client else {}
        resets = limits.get("day_resets_in") or e.retry_after
        left = limits.get("day_left")
        first = f"This needs more requests than the {left} left today on this key." if left else "Today's requests on this WhatTrack key are used up."
        return first + (f" New ones come in {_wait(resets)}." if resets else " New ones come tomorrow.") + " Do not try again before that. More a day: https://whattrack.io/api/#plans"
    if isinstance(e, LimitReached):
        return f"Too many requests in one minute. Wait {_wait(e.retry_after or 60)}, then ask again."
    return str(e)


def _tool(title: str) -> Callable[[Callable[..., Answer]], Callable[..., Answer]]:
    """Registers a tool that only reads, puts the source under each answer and turns API errors into plain sentences."""

    def wrap(ask: Callable[..., Answer]) -> Callable[..., Answer]:
        @functools.wraps(ask)
        def run(*args: Any, **kwargs: Any) -> Answer:
            try:
                answer = ask(*args, **kwargs)
            except WhatTrackError as e:
                raise ToolError(_words(e)) from None
            left = _client.limits.get("day_left") if _client else None
            return {**answer, **({"requests_left_today": left} if left is not None else {}), "source": CREDIT}

        server.tool(title=title, annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True))(run)
        return run

    return wrap


def _price(p: Answer) -> Answer:
    out: Answer = {"finish": p["finish"], "price": pounds(p["price"])}
    if p["grader"]:
        out["graded"] = f"{p['grader']} {p['grade']}"
    if p["basis"] == "uk_sales":
        out |= {"price_from": "real UK sales", "sales": p["sales"], "newest_sale": p["last_sold"]}
        if p["low"] is not None and p["high"] is not None:
            out |= {"lowest": pounds(p["low"]), "highest": pounds(p["high"])}
    else:
        out["price_from"] = "our estimate, no recent UK sale"
    return out


def _card(c: Answer) -> Answer:
    s = c["set"]
    out = {
        "id": c["id"], "name": c["name"], "printed_name": c["name_local"], "number": c["number"], "variant": c["variant"], "rarity": c["rarity"],
        "language": c["lang"], "set": s["name"], "set_code": s["code"], "page": f"https://whattrack.io/card/{c['id']}",
    }
    return {k: v for k, v in out.items() if v is not None} | {"prices": [_price(p) for p in c["prices"]] or "no price yet"}


def _when(a: Answer) -> Answer:
    """The moment the prices are of: on a free key that is a day ago."""
    return {"prices_as_of": a["as_of"]} if a.get("as_of") else {}


def _all_sets() -> list[Answer]:
    global _sets
    if _sets is None or time.monotonic() - _sets[0] > SETS_FOR:
        _sets = (time.monotonic(), _api().sets()["sets"])
    return _sets[1]


def _find_set(wanted: str, lang: str) -> Answer:
    """The one set that is meant, by code or name; otherwise an error that names the choices."""
    w = wanted.strip().casefold()
    known = [s for s in _all_sets() if s["lang"] == lang and s["code"]]
    fit = [s for s in known if s["code"].casefold() == w] or [s for s in known if (s["name"] or "").casefold() == w]
    fit = fit or [s for s in known if w and w in (s["name"] or "").casefold()]
    if not fit:
        raise ToolError(f"No set called '{wanted}' in language '{lang}'. Try the code printed on the card, or another language (en, ja, ko, zh-Hans, zh-Hant).")
    if len({s["code"] for s in fit}) > 1:
        raise ToolError(f"'{wanted}' fits several sets. Ask again with one of these codes: " + ", ".join(f"{s['code']} ({s['name']})" for s in fit[:15]))
    return fit[0]


Lang = Annotated[str, Field(description="Language of the card: en, ja, ko, zh-Hans or zh-Hant")]
CardId = Annotated[str, Field(description="The id of the card, from find_card")]
RealOnly = Annotated[bool, Field(description="True = only prices from real UK sales, no estimates")]


@_tool("Find a card")
def find_card(
    query: Annotated[str, Field(description="Name, number or both, for example 'charizard 199'", min_length=1, max_length=100)],
    language: Annotated[str | None, Field(description="Only this language: en, ja, ko, zh-Hans or zh-Hant")] = None,
    set_code: Annotated[str | None, Field(description="Only this set, by its code, for example MEW")] = None,
    limit: Annotated[int, Field(description="How many cards at most", ge=1, le=50)] = 10,
) -> Answer:
    """Find Pokémon cards by name, number or both. Gives each card's id and its UK prices in pounds. Costs one request."""
    a = _api().search(query, lang=language, set=set_code, limit=limit)
    return {"found": a["found"], **_when(a), "cards": [_card(c) for c in a["cards"]]}


@_tool("Price of a card")
def card_price(card_id: CardId, real_sales_only: RealOnly = False) -> Answer:
    """All UK prices of one card in pounds, ungraded and graded. Each says whether it comes from real UK sales or is an estimate. Costs one request."""
    a = _api().card(card_id, basis="uk_sales" if real_sales_only else None)
    return {**_when(a), "card": _card(a["card"])}


@_tool("Newest UK sales")
def newest_uk_sales(
    card_id: Annotated[str | None, Field(description="The id of a card, from find_card. Leave it out for the newest sales of all cards")] = None,
    days: Annotated[int, Field(description="How many days back", ge=1, le=365)] = 30,
    limit: Annotated[int, Field(description="How many sales at most", ge=1, le=100)] = 20,
) -> Answer:
    """The newest single sales we recorded in UK live shows, of one card or of all cards.

    Single sales need the Business plan. On another plan you get, for one card, what its UK sales add up to and the day of the newest one.
    """
    api = _api()
    try:
        a = api.sales(card_id, days=days, limit=limit)
    except PlanNeeded:
        if not card_id:
            raise
        a = api.card(card_id, basis="uk_sales")
        return {"note": "Single sales are part of the Business plan. This is what the card's recent UK sales add up to.", **_when(a), "card": _card(a["card"])}
    return {**_when(a), "sales": [
        {"card_id": s["card_id"], "sold": s["sold_at"], "price": pounds(s["price"]), "finish": s["finish"]} | ({"graded": f"{s['grader']} {s['grade']}"} if s["grader"] else {})
        for s in a["sales"]
    ]}


@_tool("Prices of a set")
def set_prices(
    set_name: Annotated[str, Field(description="Code or name of the set, for example MEW or 'Destined Rivals'", min_length=1, max_length=100)],
    language: Lang = "en",
    real_sales_only: RealOnly = False,
    page: Annotated[int, Field(description="50 cards a page, starting with 1", ge=1, le=100)] = 1,
) -> Answer:
    """The cards of one set that have a UK price, 50 a page. Costs one request a page, and one more the first time to look up the set."""
    s = _find_set(set_name, language)
    start = (page - 1) * 50
    a = _api().search(set=s["code"], lang=language, priced=True, basis="uk_sales" if real_sales_only else None, limit=50, offset=start)
    cards = [{k: v for k, v in _card(c).items() if k not in ("set", "set_code", "language", "page")} for c in a["cards"]]
    more = {"next_page": page + 1} if start + len(cards) < a["found"] and cards else {}
    return {"set": s["name"], "set_code": s["code"], "language": language, "cards_with_a_price": a["found"], "page": page, **more, **_when(a), "cards": cards}


def main() -> None:
    server.run("stdio")
