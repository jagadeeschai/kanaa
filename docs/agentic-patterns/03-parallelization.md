# Chapter 3 — Parallelization

Target length: 7:00.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "3 · Parallelization", on the first line.
- `diagram`, style `chalkboard`: four `tile` nodes in a row — "Stock" (`warehouse`), "Price" (`table`), "Reviews" (`file`), "Warranty" (`lock`) — joined by edges one after another, one step each; a `count-up` from 0 to 12 with suffix " s" under it during "three seconds each".

> A customer asks Shopmate to compare three laptops. For each one it checks stock, price, reviews and warranty. Twelve lookups, one after another, three seconds each. The customer waits half a minute and leaves.
> None of those lookups needed to wait for the others. This chapter is about doing independent work at the same time.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`, wrong / right: left tile "One after another: 12 s" with `resolve: wrong`; right tile "All at once: 3 s" with `resolve: right`, on "Running them in series wastes".
- On "several independent opinions", a `diagram` of three `evaluation` tiles feeding one tile "Combined view".

> Chains are sequential by nature: step two waits for step one. That's right when step two needs step one's answer. But many agent tasks are a list of independent questions. Running them in series wastes the one thing users notice most: time.
> There's a second, subtler reason to parallelise. Sometimes we want several independent opinions on the same question, so no single answer can mislead us.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`: step 0 a tile "Request" (`user`); step 1 a tile "Split" (`orchestrator`); step 2 four worker tiles in a column — "Stock", "Price", "Reviews", "Warranty" (`tool`) — each with a `flow` edge from Split; step 3 a tile "Gather" with edges from all four; step 4 a tile "Combine" (`llm`). Steps on "sectioning", "run them at the same time", "a gather step", "combines them".
- On "The second is voting", a `diagram` of three `evaluation` tiles "Reviewer 1/2/3" into a tile "2 of 3 say hold" (amber).

> Parallelisation has two shapes.
> The first is sectioning: split a task into independent parts and run them at the same time. Stock, price, reviews and warranty for each laptop are twelve separate calls; run together, the whole comparison takes about as long as the slowest one.
> The second is voting: run the same task several times, or with several different prompts, and combine the answers. Ask three reviewers whether a reply breaks the refund policy; if two of three say yes, hold it. Voting trades extra cost for reliability.
> Either way, the pattern ends with a gather step — something that waits for all the parts and combines them: a merge in code, or a model that writes the final comparison.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `compare.py`, all code lines. `code_steps` [4, 7, 12], on "`asyncio.gather` starts every call", "Three laptops, four facts each", "one final model call". `code_result` columns ["laptop", "stock", "price", "rating"], rows [["X200", "12", "$1,099", "4.6"], ["Aero 14", "3", "$949", "4.3"], ["Nova 15", "0", "$1,249", "4.4"]].
- `callout` "12 calls in flight" at the gather line.
- `source` "Simplified for clarity" while the code is up.

```python
import asyncio

async def facts(laptop):
    stock, price, reviews, warranty = await asyncio.gather(
        get_stock(laptop), get_price(laptop),
        summarise_reviews(laptop), get_warranty(laptop))
    return dict(name=laptop, stock=stock, price=price,
                rating=reviews, warranty=warranty)

async def compare(laptops, question):
    table = await asyncio.gather(*(facts(l) for l in laptops))
    return await allm(f"Compare for: {question}\n{table}")
```

> `asyncio.gather` starts every call at once and waits for all of them. Three laptops, four facts each — twelve calls in flight together, and then one final model call writes the comparison from the finished table. What took twelve seconds now takes about three.
> Notice the structure: parallel work in the middle, sequential steps at the edges. Most real agents are a mix like this.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram`: three `evaluation` tiles into one tile "Vote" (majority / any-unsafe / judge), on "Voting comes in several flavours".
- Then `diagram`: a `file` tile "200-page manual" splits into four "Chunk" tiles, each with a `flow` edge to one "Summary" tile (`llm`), on "Map-reduce".
- Last step of that diagram adds a `guardrail` tile "Safety check" beside the main answer, on "guardrails often run in parallel".

> Voting comes in several flavours: majority vote for yes-or-no checks, "any one says unsafe" for safety, or a judge model that reads all the answers and picks the best.
> Map-reduce is sectioning for long inputs: split a two-hundred-page manual into chunks, summarise each at the same time, then summarise the summaries.
> And guardrails often run in parallel with the main answer: while Shopmate drafts a reply, a second call checks the request for abuse. We'll meet that again in chapter eighteen.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left two tiles "Price" and "Discount" side by side with `resolve: wrong`, `resolve_note` "Discount needs Price"; right the same two joined by an arrow with `resolve: right`.
- `step-list` "Only independent work", "Cap concurrency", "Handle partial failure", "Vote where it matters", on the four warnings.

> Only parallelise work that's truly independent; hidden dependencies cause confusing, inconsistent answers. Respect rate limits — fifty calls at once can get throttled; cap how many run together. Handle partial failure: if the warranty lookup fails, the comparison should still arrive, marked "warranty unknown". And remember voting multiplies cost; use it where a mistake is expensive.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram` of two tiles "Sectioning: same cost" (teal) and "Voting: more cost" (amber).
- Q2: `diagram`: many small tiles queued into a tile "At most 10 at once" (`queue`).
- Q3: `diagram`: "Warehouse: 12" (`warehouse`) with `resolve: right` and "Review says sold out" (`file`) with `resolve: wrong`, on "prefer the source that's authoritative".
- Each question as a small text title at the top (≤ 6 words).

> "Won't running everything at once cost more?" Sectioning costs the same — the same calls, just at the same time. Only voting adds cost, because you deliberately run the same work several times.
> "How many parallel calls are safe?" Check your provider's rate limits and set a cap — ten or twenty at a time is a common start. A semaphore in code is enough.
> "How do I combine answers that disagree?" Decide the rule before you run. For facts, prefer the source that's authoritative — stock comes from the warehouse, not a review. For judgements, vote or use a judge model, and when the disagreement itself matters, show it: "two of three checks flagged this reply".

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Confirm the parts are independent", "Cap concurrency", "Handle partial failure", "Decide how to combine before running", "Measure time saved", `step_times` on each sentence, `highlight_current` true.

> The parallelisation checklist. Every parallel part is truly independent. Concurrency is capped below your rate limits. A failed part produces a clear gap, not a crash. The combine rule is decided in advance — merge, vote or judge. And you measure the real time saved, because sometimes the slowest call dominates and parallelising the rest barely helps.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Fan out independent work", "Gather and combine", "Vote when errors cost", on the three takeaways.
- A text title "Next: Reflection" for the last 4 seconds.

> Fan out independent work. Gather and combine. Use voting when being wrong costs more than calling twice.
> Next: Shopmate learns to check its own work before anyone else sees it.
