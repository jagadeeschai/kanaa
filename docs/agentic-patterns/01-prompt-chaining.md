# Chapter 1 — Prompt Chaining

Target length: 7:00. The series' first chapter, so it also introduces Shopmate.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "1 · Prompt Chaining", on the first line.
- `diagram`, style `chalkboard`: one `prompt` tile "One giant prompt" in the middle; five `tile` nodes appear one per step around it — "Read email", "Find order", "Check policy", "Decide", "Write reply" — each with an edge into the prompt, timed to the five verbs in the first line. On "It forgets the policy", "Check policy" gets `resolve: wrong`, `resolve_note` "forgotten".

> You ask a language model to read a customer's angry email, find the order, check the refund policy, decide what to do, and write a polite reply — all in one prompt. It does most of it. It forgets the policy. And you can't tell which step went wrong.
> This series is about the patterns that turn a clever model into a dependable agent. We start with the simplest and most useful one: prompt chaining.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`, style `cards`: step 0 an `agent` tile "Shopmate" (on "Meet Shopmate"); step 1 five small `tile` nodes in a column on the left (email, order, policy, tone, format — icons `mail`, `database`, `file`, `user`, `prompt`) with `flow` edges into one big `llm` tile "One prompt"; step 2 one edge out to a `tile` "Reply?" in red. `focus_dim` 0.45.
- `callout` "Which step failed?" pointing at the `llm` tile, on "errors hide".
- `diagram` of three `tile` nodes "Attention thin", "Errors hide", "Nothing checked", one per step on "First", "Second", "Third" (replaces the previous diagram).

> Meet Shopmate, the assistant we'll build across this whole series. It handles support for a small electronics shop.
> When we give Shopmate one giant instruction, three things go wrong. First, attention spreads thin: the longer the prompt, the more likely a detail is dropped. Second, errors hide: if the reply is wrong, was it the reading, the lookup or the decision? Third, nothing can be checked along the way. The model goes from email to answer in one leap, and we only see where it landed.
> Prompt chaining fixes this by doing what any good engineer does with a big function: split it up.

## 2. How it works
Build:
- `chapter-card`, corner, "How it works".
- `diagram`, style `cards`, width 0.9: four `tile` nodes in a row — "Extract" (`llm`), "Look up" (`database`), "Decide" (`llm`), "Write" (`llm`) — joined by `flow` edges labelled "JSON". Steps follow "step one … step two … step three … step four". Then two small `round` nodes with icon `guardrail`, labelled "gate", appear on the edges after Extract and Decide, on "put a gate between steps". `focus_dim` 0.45, `focus_release` true.
- Before the diagram, during "A chain is a pipeline…", a `step-list` with "Split the task", "One job per prompt", "Pass structured output", "Check between steps", `step_times` on those phrases. It leaves when the diagram arrives.

> A chain is a pipeline. Each step is one prompt with one job, and the output of one step becomes the input to the next.
> For Shopmate's angry email: step one extracts the facts — order number, product, what the customer wants — as JSON. Step two looks up the order. Step three decides: refund, replacement or apology, given the policy. Step four writes the reply in the shop's voice.
> Two details make chains work well. Pass structured data between steps, not loose prose; JSON with named fields means the next step can't misread it. And put a gate between steps: a small check in ordinary code. Is there an order number? Is the refund amount below the limit? If a gate fails, stop early or take another path — before a bad assumption travels down the chain.

## 3. Worked example
Build:
- `chapter-card`, corner, "Worked example".
- `code`, code_title `chain.py`, code_language `python`, all 11 code lines below. `code_steps` [2, 4, 5, 8, 10, 11], landing on "Line two extracts", "first gate", "a plain database lookup", "The decision step", "A second gate", "The last step only writes". `focus_dim` 0.45. `code_result`: columns ["field", "value"], rows [["order_id", "A-1842"], ["action", "refund"], ["reason", "arrived damaged"]], on "we look at the intermediate JSON".
- `callout` "plain code, no model" at the `orders.get` line, on "not every link … a model call".
- `source` "Simplified for clarity", bottom left, for as long as the code is up.

```python
def handle_email(email):
    facts = llm_json(f"Extract order_id, product, request from:\n{email}")
    if not facts.get("order_id"):                       # gate
        return ask_for_order_number(email)
    order = orders.get(facts["order_id"])
    decision = llm_json(f"Policy:\n{POLICY}\nOrder:\n{order}\n"
                        f"Request: {facts['request']}\n"
                        "Return action (refund|replace|apologise) and reason.")
    if decision["action"] == "refund" and order.total > 200:   # gate
        decision["action"] = "escalate"
    return llm(f"Write a warm, short reply. Action: {decision}. Order: {order}")
```

> Here is the chain in code. Line two extracts the facts. Line three is our first gate: no order number, so we ask the customer instead of guessing. Then a plain database lookup — notice that not every link in the chain has to be a model call. The decision step sees only what it needs: the policy, the order and the request. A second gate keeps refunds over two hundred dollars for a human. The last step only writes; it doesn't decide anything.
> Each step is small enough to test on its own. When a reply is wrong, we look at the intermediate JSON and see exactly which link broke.

## 4. Variations
Build:
- `chapter-card`, corner, "Variations".
- `diagram`, style `cards`, three groups side by side (`diagram_groups`, dashed): "Linear" (three tiles in a row), "Branching" (one tile splitting to two), "Loop" (two tiles with an edge back, `both` true). Each group and its tiles get one step, on "A linear chain", "A chain with branches", "a chain can loop".
- Then a `diagram` of two tiles, "Small model: extract" and "Large model: decide", with a `flow` edge between them, on "Chaining also works across models".

> Chains come in a few shapes. A linear chain, like ours, runs one step after another. A chain with branches uses a gate's result to choose the next step — that idea grows into our next chapter, routing. And a chain can loop: generate, check, and go back if the check fails — which leads to reflection in chapter four.
> Chaining also works across models: a small fast model can extract, and a stronger model can decide. Each step gets the cheapest model that does its job well.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, corner, "Pitfalls".
- `diagram`, wrong / right: left `tile` "8 tiny steps, one-line answer" with `resolve: wrong`, right `tile` "3 meaningful steps" with `resolve: right`. Resolve both on "don't over-split".
- `step-list` "Split where you'd look", "Split where you'd check", on "A good rule".

> Chains have costs. Every step adds latency and tokens, and an error early on still flows downstream if you have no gates. Don't chain tasks the model already does well in one go — a short summary doesn't need four steps. And don't over-split: if two steps always need each other's full context, they belong together.
> A good rule: split where you'd want to look at the output, or where you'd want to check it with code.

## 6. Questions people ask
Build:
- `chapter-card`, corner, "Questions people ask".
- Q1: a `diagram` of two tiles, "Model: fuzzy parts" (`llm`) and "Code: order, checks, data" (`function`), on "The model handles the fuzzy parts".
- Q2: a `diagram` of four tiles "Read", "Look up", "Decide", "Write", each with a `user` icon, on "If you'd hand them to different people".
- Q3: a `diagram` with a `database` tile "State" in the middle and three step tiles reading from it with `flow` edges, on "Keep a small state object".
- Each question's words (≤ 6) as a small text title at the top while it's answered, for example "Isn't this just a program?"

> Three questions come up every time people meet chaining.
> "Isn't this just writing a normal program?" Yes — and that's the point. The model handles the fuzzy parts, like reading an angry email; ordinary code handles the order, the checks and the data. The more of the structure lives in code, the more predictable the agent is.
> "How do I know where to split?" Look for a change of job. Reading, looking up, deciding and writing are different skills. If you'd hand them to different people in an office, they're probably different steps.
> "What if a later step needs something from an early one?" Carry it forward explicitly. Keep a small state object — the facts, the order, the decision — and give each step only the fields it needs. Never rely on a model to remember something from three prompts ago.

## 7. Design checklist
Build:
- `chapter-card`, corner, "Design checklist".
- `step-list` with "One job per step", "JSON out of every step", "Gate after risky steps", "Log every result", "Test each step alone", `step_times` on each sentence, `highlight_current` true.

> Before you ship a chain, check five things. Every step has one job you can name in three words. Every step returns structured output with named fields. Risky steps are followed by a gate in code. Every intermediate result is logged, so you can replay a bad run. And every step has its own small set of test cases, so you can improve one link without breaking the others.

## 8. Recap
Build:
- `chapter-card`, corner, "Recap".
- `step-list` with "One job per prompt", "Structured data between", "Gates in plain code", on the three takeaways.
- A text title "Next: 2 · Routing" for the last 4 seconds.

> Three things to remember. One job per prompt. Structured data between steps. Gates in plain code between them.
> Next time, Shopmate meets requests that need completely different handling — and learns to route them.
