# Chapter 12 — Exception Handling and Recovery

Target length: 7:00.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "12 · Exception Handling and Recovery", on the first line.
- `diagram`, style `chalkboard`: tiles "Refund issued" → "Book pickup" → "Email", one step each; "Book pickup" gets `resolve: wrong`, `resolve_note` "courier down"; on "nobody knows" "Refund issued" turns red too (`resolve: wrong`, note "money gone").

> Shopmate refunds a customer, then calls the courier to arrange the return pickup. The courier's service is down. The agent crashes. The refund is gone, the pickup never booked, and nobody knows.
> In production, failure isn't an edge case. It's Tuesday.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram` of six red tiles, one step each: "Timeout" (`network`), "Rate limit" (`queue`), "Bad arguments" (`function`), "Broken JSON" (`file`), "Missing data" (`database`), "Half-done actions" (`task`).

> Agents fail in more ways than normal programs. Services time out and rate-limit. The model passes a tool bad arguments, or returns JSON that doesn't parse. Data is missing or wrong. And unlike a script, an agent may be halfway through a sequence of real actions when it fails — leaving the world in a half-changed state.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram` with `shape: brick`, bottom-up, one step each on those words: "Retry", "Fix and retry", "Fall back", "Undo", "Escalate" (amber).

> Recovery starts with detection: check every tool result and every model output, never assume success. Then classify the failure, because each kind needs a different response.
> Temporary failures — timeouts, rate limits — get a retry with a growing wait. Fixable failures — bad arguments, broken JSON — go back to the model with the error message, so it can correct itself. Missing capabilities get a fallback: a second courier, a simpler model, a cached answer. If a step can't complete, undo what came before — cancel the refund, or record it as pending — so the world stays consistent. And when none of that works, escalate to a person with the full story.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `recover.py`, all code lines. `code_steps` [5, 7, 9, 13, 17], on "Temporary errors retry", "Bad arguments go back to the model", "If booking the pickup still fails", "we reverse the refund", "hand it to a person". `code_result` columns ["attempt", "error", "action"], rows [["1", "timeout", "wait 1 s"], ["2", "timeout", "wait 2 s"], ["3", "failed", "reverse refund, escalate"]].
- `source` "Simplified for clarity" while the code is up.

```python
def call_tool(name, args, attempts=3):
    for n in range(attempts):
        try:
            return REGISTRY[name](**validate(name, args))
        except Temporary as e:                      # timeout, rate limit
            sleep(2 ** n)
        except BadArguments as e:                   # let the model fix it
            args = llm_json(f"Tool {name} rejected {args}: {e}. Corrected args?")
    raise Failed(name, args)

def return_and_refund(order):
    refund = call_tool("refund", {"order_id": order.id})
    try:
        call_tool("book_pickup", {"order_id": order.id})
    except Failed:
        call_tool("cancel_refund", {"refund_id": refund.id})   # compensate
        escalate(order, "pickup failed; refund reversed")
```

> Temporary errors retry with waits of one, two, four seconds. Bad arguments go back to the model with the actual error, which usually fixes them. If booking the pickup still fails, we reverse the refund — the compensating action — and hand it to a person, so the order is never left half done.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram`: a row of step tiles with `task` tiles "checkpoint" between them (one step), then a `firewall` tile "Circuit breaker: switch to fallback" (next step), then a tile "Same request ID → no double refund" (`key`).

> For long tasks, save checkpoints, so a failure at step forty resumes there instead of starting over. Make actions idempotent where you can — a refund with a request ID can be safely retried without paying twice. A circuit breaker stops calling a service that keeps failing and switches to the fallback for a while. And the agent's plan itself can be the recovery: on failure, re-plan around it, as in chapter six.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left `function` tile "except: pass" with `resolve: wrong`, `resolve_note` "silent"; right tile "Logged, classified, next step" with `resolve: right`.
- `callout` "the answer comes from the tool, not the model's hopes", on "your pickup is booked!".

> The worst handling is silent: catching an error and carrying on as if it worked. The model is especially good at covering failure with a confident sentence — "your pickup is booked!" — so the answer must come from the tool result, not the model's hopes. Don't retry forever; don't retry actions that aren't safe to repeat; and log every failure, because the patterns in those logs are your next improvements.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram` of two groups: "Code: retries, timeouts, undo" and "Model: fix args, new approach, explain".
- Q2: `step-list` "What happened", "What's being done", "When you'll hear back".
- Q3: `diagram`: tile "Tests that break tools on purpose" (`evaluation`) → tile "Consistent end state" (`resolve: right`).
- Each question as a small text title at the top (≤ 6 words).

> "Should the model handle errors, or my code?" Both, with a clear split. Code handles what's mechanical — retries, timeouts, undoing actions. The model handles what needs judgement — fixing arguments, choosing another approach, explaining the delay to the customer.
> "What should the customer hear when things fail?" The truth, simply: what happened, what's being done, and when they'll hear back. Never a cheerful confirmation of something that didn't happen.
> "How do I test recovery?" Break things on purpose. Make tools fail, time out and return nonsense in your tests, and check the agent ends in a consistent state every time.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Check every result", "Classify the failure", "Retry, fix, fall back or undo", "Tell the truth", "Test with injected failures", `step_times` on each sentence, `highlight_current` true.

> The recovery checklist. Every tool result is checked, never assumed. Failures are classified, and each class has a planned response. Multi-step actions can be undone. Customers are told the truth. And your tests inject failures deliberately, so recovery is tested as often as success.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Detect and classify", "Retry, fix, fall back, undo", "Never hide a failure", on the three takeaways.
- A text title "Next: Human-in-the-Loop" for the last 4 seconds.

> Detect and classify every failure. Retry, fix, fall back — or undo. Never leave the world half changed, and never hide a failure.
> Next: some moments call for a person, not a retry.
