# Chapter 16 — Resource-Aware Optimization

Target length: 7:00.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "16 · Resource-Aware Optimization", on the first line.
- `diagram`, style `chalkboard`: a `file` tile "Monthly bill" and a large `llm` tile "Biggest model" with an edge from a tile "What time do you open?" × thousands, on "Most of it went on".

> Shopmate's first monthly bill: four thousand eight hundred dollars. Most of it went on the largest model, answering "what time do you open?" — thousands of times.
> Every call costs tokens, time and money. Resource-aware agents spend them where they matter.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram` of three linked tiles "Cost", "Latency", "Quality" (`dashboard`), edges `both` between them.

> Agents multiply costs. A single request may involve routing, retrieval, several tool calls, reflection and a final answer — ten model calls instead of one. Use the biggest model for all of them and you pay the most and wait the longest, even when a small model would do just as well.
> Optimisation is about getting the quality you need at the lowest cost and delay.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`: step 0 `user` "Request"; step 1 `database` "Cache" (hit → instant answer); step 2 `orchestrator` "Difficulty router"; step 3 two `llm` tiles "Small: fast, cheap" and "Large: careful"; step 4 `dashboard` "Budget". Steps on "Cache", "Right-size models", "route easy requests", "set budgets". `focus_dim` 0.45.
- `step-list` "Measure", "Cache", "Right-size", "Trim context", "Budget", during the four levers.

> Start by measuring: which steps use the most tokens and time? Then four levers.
> Cache: identical or near-identical questions get a stored answer, and repeated prompt prefixes — like a long system prompt — can be cached by most model providers at a discount.
> Right-size models: route easy requests to a small, fast model and hard ones to a large one — the routing pattern from chapter two, applied to cost.
> Trim the context: send only what each step needs. Retrieval and summarised memory help here.
> And set budgets: a maximum number of steps, tokens or dollars per task, so a runaway loop can't empty the account.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `budget.py`, all code lines. `code_steps` [3, 5, 7, 10, 12], on "Repeat questions hit the cache", "A small model rates difficulty", "Easy questions get the small model", "charged to a budget", "cache.set".
- No cost chart unless the agent has real measured numbers; the script's "about two thirds" is said, not charted.
- `source` "Simplified for clarity" while the code is up.

```python
def answer(question, budget):
    if hit := cache.get(normalise(question)):
        return hit                                      # free
    level = small_llm_json(f"Rate difficulty easy|hard:\n{question}")["level"]
    model = SMALL if level == "easy" else LARGE
    context = retrieve(question, k=3 if level == "easy" else 8)
    reply = call(model, question, context, max_tokens=400)
    budget.charge(reply.usage)
    if budget.exceeded():
        raise BudgetExceeded(question)
    cache.set(normalise(question), reply.text, ttl_hours=24)
    return reply.text
```

> Repeat questions hit the cache and cost nothing. A small model rates difficulty — a cheap call that saves expensive ones. Easy questions get the small model and less context; hard ones get the large model and more. Every call is charged to a budget. In our chart, the bill falls by about two thirds, and the quality scores from our evaluations — chapter nineteen — stay the same.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram`: small `llm` → `evaluation` "Confident?" → (no) large `llm`, one step each, on "A cascade". Then a `task` tile "Batch overnight" and a tile "Skip optional steps under load".

> A cascade tries the small model first and escalates only if a check fails. Batch processing runs non-urgent work — like nightly review summaries — at lower prices. Parallel calls, from chapter three, cut waiting without cutting cost. And degrade gracefully under load: when the budget or servers are stretched, skip optional steps like reflection rather than failing.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left `database` tile "Cached stock level: yesterday" with `resolve: wrong`; right tile "Cache only stable answers" with `resolve: right`.
- `step-list` "Don't cache what changes", "Careful model for money", "Measure quality", "Right first, cheap second", on the warnings.

> Don't cache things that change — stock, prices, order status. Don't save cents where a mistake costs real money: refunds and safety checks deserve the careful model. Measure quality before and after every saving, or you'll quietly make the product worse. And don't optimise before you have users; get it right first, then make it cheap.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `step-list` "Long prompts", "Repeated context", "Big models on easy work".
- Q2: `diagram`: small `llm` tile → `evaluation` tile "Your test set decides".
- Q3: `diagram` of four tiles "Smaller model", "Cache", "Parallel", "Streaming".
- Each question as a small text title at the top (≤ 6 words).

> "Where does the money usually go?" Almost always on a few things: very long prompts, repeated context, and large models doing easy work. Measure before guessing; the answer is often surprising.
> "Is the small model really good enough?" For many steps — classification, extraction, short answers — yes. Test it on your own evaluation set; let the numbers decide, not the model's reputation.
> "What about speed?" The same levers help: smaller models answer faster, caches answer instantly, parallel calls cut waiting, and streaming shows the first words while the rest is still being written.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Measure cost per step", "Cache stable answers", "Small model where it scores well", "Trim context", "Budgets and alerts", `step_times` on each sentence, `highlight_current` true.

> The resource checklist. You know the cost and delay of every step. Stable answers are cached, changing ones never are. Each step uses the smallest model that passes its tests. Prompts carry only what's needed. And every task has a budget, with alerts when spending jumps.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Measure first", "Cache, right-size, trim", "Check quality held", on the three takeaways.
- A text title "Next: Reasoning Techniques" for the last 4 seconds.

> Measure first. Cache, right-size, trim and budget. Check that quality held.
> Next: the techniques that help a model think harder when it needs to.
