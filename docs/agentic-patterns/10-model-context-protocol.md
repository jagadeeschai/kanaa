# Chapter 10 — Model Context Protocol (MCP)

Target length: 7:00.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "10 · Model Context Protocol", on the first line.
- `diagram`, style `chalkboard`: four tiles "Inventory", "Courier", "Payments", "Email", each with its own differently labelled edge into an `agent` tile ("custom 1…4"), one step each; then a single `mcp` tile "One standard plug" appears, on "a standard plug".

> Shopmate needs the shop's inventory, the courier's tracking, the payments provider and the email system. Four services, four custom integrations — and if you switch AI frameworks, you write them all again.
> We've been here before, with chargers. The answer was a standard plug. For agents, that plug is the Model Context Protocol.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`, style `cards`: three `agent` tiles on the left (Shopmate, Coding assistant, Desktop app) and four service tiles on the right, all 12 edges drawn (two steps), then a `callout` "M agents × N tools".

> In chapter five, we wrote tools as functions inside our agent. That works until you have many agents and many services. Every agent framework describes tools differently. Every service needs its own wrapper for every agent. Three agents and four services means twelve integrations to build and keep working.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`, rebuilt: each agent has an `mcp` tile "MCP client" beside it (step 0), each service an `mcp` tile "MCP server" (step 1), all joined through one tile "MCP" in the middle (step 2). Then on the server: three small tiles "Tools", "Resources", "Prompts" (step 3–5, on those words). `focus_dim` 0.45, `focus_release` true.

> MCP is an open standard, introduced by Anthropic in 2024 and now supported by many AI apps and frameworks. It has two sides.
> An MCP server wraps a service and offers three kinds of things. Tools: actions the model can call, like track_parcel. Resources: data the app can read, like a product catalogue. And prompts: ready-made templates for common tasks.
> An MCP client lives inside the AI app. It connects to servers, asks what they offer, and passes the model's tool calls to them. The model sees the tools exactly as in chapter five — the protocol is the plumbing underneath.
> Now the courier writes one MCP server, and every MCP-capable agent can use it. Build once, plug in anywhere.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `courier_server.py`, all code lines. `code_steps` [3, 8, 13, 16], on "the official Python SDK", "becomes the tool's description", "One tool, one resource", "Run it". `code_result` columns ["tool", "description"], rows [["track_parcel", "Where a parcel is now and when it should arrive"]].
- `source` "Simplified for clarity" while the code is up.

```python
from mcp.server.fastmcp import FastMCP

server = FastMCP("courier")

@server.tool()
def track_parcel(tracking_id: str) -> dict:
    """Where a parcel is now and when it should arrive."""
    return courier_api.status(tracking_id)

@server.resource("rates://domestic")
def domestic_rates() -> str:
    """The current domestic delivery price list."""
    return courier_api.rates()

if __name__ == "__main__":
    server.run()
```

> This uses the official Python SDK. The function's name, type hints and docstring become the tool's description automatically. One tool, one resource. Run it, point Shopmate's MCP client at it, and track_parcel appears among Shopmate's tools — next to inventory and payments, which came from other servers, written by other people.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` of two tiles: "Local server" (`laptop`) and "Remote over HTTP + sign-in" (`cloud`, with a `lock` tile), one step each.
- Then `diagram`: `agent` —MCP→ `tool`, and `agent` —A2A→ `agent` (dashed, labelled "chapter 15").

> Servers can run locally, started by the app on your own machine — good for files and private tools — or remotely over HTTP, with proper sign-in, for shared company services. There are already servers for databases, code hosting, file systems, browsers and many business apps.
> MCP connects an agent to tools. When agents need to talk to other agents — delegate a task, negotiate, report progress — that's a different protocol, which we'll meet in chapter fifteen.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left `mcp` tile "Unknown server, every permission" with `resolve: wrong`; right `mcp` tile "Reviewed server, narrow scopes" with `resolve: right`.
- `step-list` "Trusted servers", "Narrow access", "Approve write actions", "Few servers", on the warnings.

> A standard plug doesn't make every plug safe. A server can do anything its code allows, and a tool's description is text the model reads — a malicious one can try to steer it. Use servers you trust, give them the narrowest access, and require approval for write actions. Don't connect fifty servers: the model still has to choose among all their tools.
> And for one agent with two internal functions, plain tools are simpler.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram`: one `mcp` tile with edges to three app tiles from different companies.
- Q2: `diagram` with `shape: brick`, bottom-up: "MCP (plumbing)", "Tool calls (what the model sees)".
- Q3: `diagram`, wrong / right: "One script, one function → MCP" (`resolve: wrong`) vs "Many agents share tools → MCP" (`resolve: right`).
- Each question as a small text title at the top (≤ 6 words).

> "Is MCP only for Anthropic's models?" No. It's an open standard, and clients exist across many AI apps and frameworks, from several companies.
> "Does MCP replace function calling?" No — it sits underneath it. The model still sees tools and makes tool calls; MCP standardises how those tools are found and reached.
> "Should I build an MCP server for my internal tools?" If more than one agent or app will use them, yes. If one script uses one function, plain tool calling is simpler.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Trusted servers only", "Narrowest permissions", "Approval for write tools", "Few servers per agent", "Review tool descriptions", `step_times` on each sentence, `highlight_current` true.

> The MCP checklist. Connect only servers you trust or have reviewed. Give each the narrowest permissions it needs. Require approval for tools that change things. Keep the number of connected servers small. And read the tool descriptions yourself — they're instructions your model will follow.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "One standard plug", "Tools, resources, prompts", "Trust still matters", on the three takeaways.
- A text title "Next: Goal Setting and Monitoring" for the last 4 seconds.

> One standard plug between agents and tools. Servers offer tools, resources and prompts. Trust and permissions still matter.
> Next: how does an agent know it's finished — or failing?
