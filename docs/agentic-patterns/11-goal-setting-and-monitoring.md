# Chapter 11 — Goal Setting and Monitoring

Target length: 7:00.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "11 · Goal Setting and Monitoring", on the first line.
- `diagram`, style `chalkboard`: an `agent` tile with a `sync` tile "Discount again" looping back to it (`both`), and a `count-up` "tokens spent" climbing beside it; on "sold at a loss" a tile "200 unsubscribed" appears with `resolve: wrong`.

> "Clear our old stock." Shopmate starts discounting. Then discounts more. Then emails every customer twice. By evening, the old stock is gone — sold at a loss, and two hundred people have unsubscribed.
> It reached the goal we gave it. We just never said what success really meant, or when to stop.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`: tile "Vague goal" → `agent` → three tiles "Never stops", "Stops too early", "Wrong success", one step each, all red.

> Agents that run on their own for many steps need to know three things a chatbot never does: what exactly they're trying to achieve, how to tell whether they're getting closer, and when to stop — whether because they've succeeded, or because it isn't working.
> Without that, they run forever, give up too early, or hit the letter of the goal while missing its point.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram` with `shape: brick`, bottom-up, one step each: "Goal: sell 80 units", "Constraints: ≤ 25% off, 1 email", "Budget: 30 steps, $5", "Stop rules".
- Then `diagram`: `agent` loop with an `evaluation` tile "Monitor" beside it and four exits "Keep going", "Change approach", "Done", "Ask a human" (amber), one step each on those words.

> Turn a wish into a goal an agent can work with. Make it measurable: sell at least eighty units of last year's models this week. Add constraints: no discount above twenty-five percent, at most one email per customer. Set a budget: steps, time, money.
> Then monitor. After each step, a check — in code where possible, or a model judging against the criteria — answers: are we closer? Did we break a constraint? Are we still within budget?
> The monitor decides what happens next: keep going, change approach, stop with success, or stop and ask a human. This is what lets you leave an agent running and trust it.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `goal.py`, all code lines. `code_steps` [3, 6, 8, 9, 12], on "a number the code can check", "done?", "broken a rule?", "out of budget?", "stuck?".
- No chart here: there are no real figures to plot.
- `source` "Simplified for clarity" while the code is up.

```python
goal = Goal(metric=lambda: units_sold("2025-models"), target=80,
            constraints=[max_discount(0.25), emails_per_customer(1)],
            budget=Budget(steps=30, dollars=5))

while True:
    status = goal.check()               # code, not opinion
    if status.met:          return report("done", status)
    if status.violated:     return escalate(status.violated)
    if goal.budget.spent(): return report("out of budget", status)
    if status.stalled(steps=5):
        strategy = llm(f"No progress in 5 steps. Status: {status}. New approach?")
    agent.step(strategy)
```

> The goal is a number the code can check — units sold — with a target, constraints and a budget. Every loop asks the same questions in the same order: done? broken a rule? out of budget? stuck? If five steps pass without progress, we stop repeating the same move and ask for a new strategy.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram`: tile "Clear old stock" with three children "Discount", "Bundles", "Email interested" (one step each), each with a small `evaluation` tile under it.

> Big goals break into sub-goals, each with its own measure, which links to planning in chapter six. Some goals can't be measured in code — "write a helpful guide" — so a model acts as judge against a rubric; we'll go deeper in chapter nineteen. And monitoring doesn't end at the finish: after the task, check the goal still holds — were those sales returned the next week?

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left tile "Metric: emails sent" with `resolve: wrong`, `resolve_note` "you get spam"; right tile "Metric: units sold + constraints" with `resolve: right`.
- `step-list` "Measure the real outcome", "Say which goal wins", "Always a budget", on the warnings.

> Agents optimise what you measure, not what you mean. Measure emails sent, and you get spam. Choose metrics close to the real outcome and protect them with constraints. Watch for goals that conflict — fast versus cheap — and say which wins. And always keep a budget: an agent with no stop rule is a bill with no limit.
> For a single question and answer, none of this is needed.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram`: `evaluation` tile "Judge + rubric" checked against a `human-review` tile.
- Q2: `diagram`: tiles "Typical: 10 steps" → "Cap: 30".
- Q3: `step-list` "Done", "Left", "In the way".
- Each question as a small text title at the top (≤ 6 words).

> "What if success can't be measured in code?" Use a judge model with a clear rubric, and check it against human ratings now and then. A rough measure you check is better than a perfect one you can't.
> "How strict should the budget be?" Strict enough that the worst case is affordable. Set it from real runs: if typical tasks take ten steps, a cap of thirty catches loops without cutting good runs short.
> "Who should the agent report to?" Whoever owns the goal. A short progress note — what's done, what's left, what's in the way — is often more useful than the final result.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "A measurable target", "Written constraints", "A budget from real runs", "A check every step", "Clear stop and escalate rules", `step_times` on each sentence, `highlight_current` true.

> The goals checklist. The target is a number or a check, not a feeling. Constraints are written down and checked in code. The budget is set from real runs. Progress is checked after every step. And there are clear rules for stopping — on success, on failure, and on running out of budget.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Measurable goals", "Check every step", "Know when to stop", on the three takeaways.
- A text title "Next: Exception Handling and Recovery" for the last 4 seconds.

> Measurable goals, clear constraints, a budget. Check progress every step. Know when to stop.
> Next: tools fail, services go down, models make mistakes. Shopmate learns to recover.
