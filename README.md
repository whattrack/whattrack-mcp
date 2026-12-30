# WhatTrack MCP: UK Pokémon card prices for your AI assistant

**Ask your assistant what a card is worth, and get an answer from real UK sales, in pounds.**

> What does the Umbreon ex promo sell for in the UK?

> Which cards of 30th Celebration cost more than £20?

We record what Pokémon cards really sell for in UK live shows, all day long, and put it together with other UK sales. When a card has sold in the UK in the last 90 days, its price comes from those sales: how many there were, the lowest, the highest and the day of the newest. Without a recent UK sale you get our estimate, and the answer says so. Your assistant is told to pass that on, so you always know which one you have.

It works with every assistant that speaks [MCP](https://modelcontextprotocol.io), for example Claude, Cursor or VS Code.

## Set it up

**1. Get a free key** at [whattrack.io/api/signup](https://whattrack.io/api/signup/). No payment card needed.

**2. Install [uv](https://docs.astral.sh/uv/getting-started/installation/)**, which fetches and starts the server for you.

**3. Tell your assistant about it.** In Claude Code:

```sh
claude mcp add whattrack --env WHATTRACK_KEY=wtk_... -- uvx --from git+https://github.com/whattrack/whattrack-mcp whattrack-mcp
```

Claude Desktop, Cursor and many others read a settings file like this one:

```json
{
  "mcpServers": {
    "whattrack": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/whattrack/whattrack-mcp", "whattrack-mcp"],
      "env": { "WHATTRACK_KEY": "wtk_..." }
    }
  }
}
```

In VS Code the same block goes into `.vscode/mcp.json`, with `servers` in place of `mcpServers`. If you share that file, keep your key out of it.

## What it can do

| Tool | You get | Requests |
|---|---|---|
| `find_card` | Cards by name, number or both, with their prices | 1 |
| `card_price` | All prices of one card, ungraded and graded | 1 |
| `newest_uk_sales` | The newest single sales from UK live shows. They are part of the Business plan; on other plans you get what the recent UK sales of one card add up to | 1 |
| `set_prices` | The cards of a set that have a price, 50 a page | 1 a page, and 1 to look up the set |

It only reads. It cannot buy, sell or change anything.

## Your free key

You have 100 requests a day, up to 10 a minute, and prices that are one day old. Each answer says how many requests are left. When they are used up, your assistant tells you when new ones come. The free key is for personal use. Wherever you show our prices, add a “Prices by WhatTrack” link to [whattrack.io](https://whattrack.io); the server puts that line under each answer.

Need more, current prices or the single sales? [See the plans](https://whattrack.io/api/#plans).

## Your data

The server runs on your own computer. It sends your key and the question about the card to our API, and nothing else about you. It writes nothing to your disk. Your assistant sees the answers, but never the key through this server.

## Good to know

Pokémon cards only, without pictures. Some cards have no price yet. Prices are a guide, not a valuation, so check before you spend money on the strength of one.

## Work on it

With Python 3.11 or newer. The tests need neither a key nor the internet:

```sh
pip install -e .
python -m unittest discover tests
```

It is built on our [Python client](https://github.com/whattrack/whattrack-api). The API itself is described in the [docs](https://whattrack.io/api/docs/).

## Licence

The code is under the [MIT licence](LICENSE). The prices are not part of it: they stay under the [API terms](https://whattrack.io/api/terms/).

Made by HiveCore Ltd, trading as WhatTrack. Questions: support@whattrack.io. WhatTrack is independent and not affiliated with, endorsed or sponsored by Nintendo or The Pokémon Company.
