# Chapter 2 — Routing

Target length: 7:00.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "2 · Routing", on the first line.
- `diagram`, style `chalkboard`: four `tile` nodes on the left — "Where's my order?" (`mail`), "Best laptop?" (`laptop`), "Forgot password" (`lock`), "Birthday poem" (`file`) — one step each as they are read, all with edges into one `prompt` tile "One prompt" on the right. On "a little badly", that tile gets `resolve: wrong`, `resolve_note` "does all four badly".

> "Where's my order?" "Which laptop is best for video editing?" "I forgot my password." "Write me a birthday poem." Four messages, four completely different jobs. If Shopmate handles them all with one prompt, it does all of them a little badly.
> The fix is the oldest idea in customer service: send each request to the right desk. That's routing.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`, style `cards`: one big `prompt` tile "Do everything" with four small tiles stacked inside a dashed group "Context": "Refund policy" (`file`), "Catalogue" (`database`), "Account rules" (`lock`), "Tone guide" (`file`), one step each as they are named.
- `callout` "40,000 tokens — for a password reset" pointing at the group, on "It costs tokens on every call".

> A one-size prompt has to carry everything: the refund policy, the product catalogue, the account rules, the tone guide. Most of it is irrelevant to any one request. It costs tokens on every call, it slows every answer, and it confuses the model — product facts leak into refund answers.
> Worse, every improvement is risky. Tweak the instructions for product advice and you may break refunds. One prompt, many owners, constant regressions.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`, width 0.9: step 0 a `user` tile "Customer"; step 1 a `orchestrator` tile "Router" with a `flow` edge from the customer; steps 2–5 four tiles on the right — "Orders" (`database`), "Products" (`laptop`), "Account" (`lock`), "Out of scope" (`agent`) — each with an elbow edge from the router, on "Then the request goes to a specialist"; step 6 a tile "Not sure? Ask" (`human-review`, amber) with a dashed edge from the router, on "I don't know". `focus_dim` 0.45, `focus_release` true.
- `step-list` "Classify", "Dispatch", "Specialist answers", "Fallback when unsure" during "The router itself can be many things", before the diagram's last step.

> Routing splits the work in two stages. First a router looks at the request and decides what kind it is. Then the request goes to a specialist built for that kind — its own prompt, its own tools, maybe its own model.
> The router itself can be many things. It can be a language model asked to pick a category. It can be an embedding search that finds the closest known intent. It can even be plain rules — if the message contains an order number, it goes to Orders. Many good systems combine them: cheap rules first, a model for the rest.
> The most important route is the one people forget: "I don't know". When the router isn't confident, it should send the request somewhere safe — a general assistant, a clarifying question, or a human — rather than forcing a guess.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `router.py`, all code lines. `code_steps` [2, 6, 9, 15], on "A regular expression", "a small, fast model", "Below seventy percent", "an unknown route falls back". `focus_dim` 0.45. `code_result` columns ["message", "route", "confidence"], rows [["Is the X200 good for editing?", "products", "0.94"], ["Order A-1842 status", "orders", "1.00"], ["It's broken", "—", "0.41"]], on "In the table".
- `source` "Simplified for clarity" while the code is up.

```python
ROUTES = {"orders": orders_agent, "products": product_agent,
          "account": account_agent, "other": general_agent}

def route(message):
    if ORDER_ID.search(message):                 # cheap rule first
        return "orders", 1.0
    r = llm_json("Classify into orders|products|account|other. "
                 f"Return route and confidence 0-1.\n{message}")
    return r["route"], r["confidence"]

def handle(message):
    name, confidence = route(message)
    if confidence < 0.7:
        return ask_clarifying_question(message)
    return ROUTES.get(name, general_agent)(message)
```

> A regular expression catches order numbers for free. Everything else goes to a small, fast model that returns a route and a confidence. Below seventy percent, we ask the customer what they mean instead of guessing. And an unknown route falls back to the general agent — the dictionary's default.
> In the table, "Is the X200 good for editing?" goes to Products with high confidence. "It's broken" scores low — broken what? So Shopmate asks.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` of three `tile` nodes, "Rules" (`function`), "Embeddings" (`embedding`), "LLM" (`llm`), one step each.
- Then a `diagram`: "Support" router (`orchestrator`) → "Orders" router (`orchestrator`) → "Refund" and "Tracking" tiles, one level per step, on "Routes can nest". A last step adds a tile "Small model / Large model" (`llm`) on "Routing can also choose a model".

> Routes can nest: a top router picks Support or Sales, and Support has its own router for refunds and tracking. Routing can also choose a model rather than a prompt — easy questions to a small model, hard ones to a large one; we'll return to that in chapter sixteen, resource-aware optimisation. And routing can pick tools: only the tools a route needs are given to its specialist, which keeps the model focused and safer.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram` with `shape: puzzle`: two pieces side by side, "Orders" and "Products"; a third piece "Broken laptop + recommend one" slides in, gets `resolve: wrong`, `resolve_note` "belongs to two routes", on "Mixed requests".
- `step-list` "Split mixed requests", "Keep routes distinct", "Test the router alone", on the three warnings.

> Watch for three things. Mixed requests — "my laptop arrived broken, can you recommend a better one?" — belong to two routes; split them, or let one specialist hand off to another. Route drift: as you add categories, they start to overlap; keep the list short and clearly distinct. And measure the router on its own with a set of labelled examples, because a misroute ruins an answer before any specialist sees it.
> If your requests are genuinely all the same kind, you don't need a router.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: a `diagram` of a small `llm` tile "Small router" (teal) and a big `llm` tile "Big specialist", with "every request" on the edge between them, on "Usually small".
- Q2: a `diagram` of five or so `tile` route nodes, then a sixth added and marked `resolve: wrong` "overlaps", on "you have too many".
- Q3: a `diagram`: "Router" → "Product agent" → back edge labelled "hand back" → "Orders agent", on "Give specialists a way out".
- Each question as a small text title at the top (≤ 6 words) while it is answered.

> "Should the router be a big model or a small one?" Usually small. Classifying a short message is an easy job, and the router runs on every single request, so its speed and cost matter more than anywhere else.
> "How many routes is too many?" When people can't agree which route a message belongs to, you have too many. Five to eight clear routes is common; past that, nest them.
> "What happens when the router is wrong?" Give specialists a way out. If the product agent receives a refund question, it should hand back to the router — or forward to the right specialist — instead of answering badly. A misroute that's caught costs a second; one that isn't costs a customer.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Short list of distinct routes", "Cheap rules before the model", "A confidence threshold", "A safe fallback route", "A labelled test set for the router alone", `step_times` on each sentence, `highlight_current` true.

> The routing checklist. Routes are few and clearly different. Cheap rules catch the obvious cases before any model is called. The router returns a confidence, and low confidence goes somewhere safe. Specialists can hand a request back. And you measure the router on its own with labelled examples, every time you change it.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Classify first", "Only what each needs", "A safe route for unsure", on the three takeaways.
- A text title "Next: Parallelization" for the last 4 seconds.

> Classify first, then dispatch. Give every specialist only what it needs. And always have a safe route for "not sure".
> Next: when a request has several independent parts, Shopmate stops doing them one by one.
