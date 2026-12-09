# Chapter 19 — Evaluation and Monitoring

Target length: 7:30.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "19 · Evaluation and Monitoring", on the first line.
- `diagram`, style `chalkboard`: tiles "Prompt A" and "Prompt B", a `user` tile "3 questions: B feels better", then on "refund mistakes have doubled" tile B gets `resolve: wrong`.

> A developer tweaks Shopmate's prompt, tries three questions, and decides the new one "feels better". It ships. A week later, refund mistakes have doubled — on questions nobody tried.
> Agents need the same discipline as any product: tests before release, and monitoring after.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`: a row of eight small step tiles (prompt, tool, retrieval…) ending in a red tile "Bad answer", and a `callout` "which step?" over the third.

> Evaluating agents is harder than evaluating code. Outputs are text, so there's rarely one right answer. Runs are long and vary each time. A final answer can be right for the wrong reasons, or wrong because of one bad tool call ten steps earlier.
> So we evaluate at two levels — the final outcome and the steps along the way — and we keep doing it in production.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`, the cycle, one step each: "Eval set" (`table`) → "Run agent" (`agent`) → "Score: code · judge · people" (`evaluation`) → "Compare versions" (`dashboard`) → "Ship or fix" → "Production traces" (`stream`) → back to Eval set "new failures". Steps on the matching sentences. `focus_dim` 0.45, `focus_release` true.

> Start with an evaluation set: a few hundred real requests with what a good outcome looks like — the right action, the facts that must appear, the things that must not.
> Score each run three ways. Code checks for anything exact: did it call refund with the right amount? Is the JSON valid? A model as judge for qualities like helpfulness and tone, scored against a clear rubric. And people, on a sample, to keep the judge honest.
> Run the set on every change and compare with the last version. Ship only if nothing important got worse.
> In production, record a trace of every run — each prompt, tool call, result, cost and delay — and watch dashboards for success rate, escalations, cost and complaints. Every real failure becomes a new test.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `evaluate.py`, all code lines. `code_steps` [4, 6, 7, 9, 13], on "scored by code", "policy", "a judge model", "Steps and cost", "the release gate". `code_result` columns ["version", "success", "policy ok", "judge"], rows [["v12", "91%", "99%", "4.1"], ["v13", "92%", "95%", "4.4"]], `highlight_rows` [1].
- `source` "Simplified for clarity · example numbers" while the code is up.

```python
def evaluate(agent, cases):
    rows = []
    for case in cases:
        run = agent.run(case.input, trace=True)
        rows.append({
            "success": case.expected_action == run.final_action,          # code
            "policy_ok": all(check(run) for check in POLICY_CHECKS),       # code
            "judge": judge_llm(RUBRIC, case.input, run.answer)["score"],  # model
            "steps": len(run.steps), "cost": run.cost})
    return summarise(rows)

old, new = evaluate(v12, CASES), evaluate(v13, CASES)
assert new.policy_ok >= old.policy_ok, "v13 makes more policy mistakes"
```

> Each case is scored by code where possible and by a judge model only for what code can't measure. Steps and cost are tracked too. The final line is the release gate: version thirteen scores higher on tone, but breaks policy more often — so it doesn't ship.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` of four tiles, one step each: "Trajectory evals" (`network`), "A/B tests" (`dashboard`), "Judges on live traffic" (`evaluation`), "Alerts" (`firewall`).

> Trajectory evaluation scores the path, not just the destination: did the agent use the right tools in a sensible order, without wasted steps? A/B tests compare versions on real traffic. Judge models can score a sample of live conversations every day. And alerts fire on sudden changes — escalations doubling, costs spiking, a tool failing.
> These measurements feed everything else: learning in chapter nine, cost decisions in sixteen, guardrail tuning in eighteen.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left `evaluation` tile "Rate 1–10" with `resolve: wrong`, `resolve_note` "biased"; right `evaluation` tile "Rubric + human check" with `resolve: right`.
- `step-list` "Judges have biases", "Keep adding cases", "Read the failures", "Redact traces", on the warnings.

> Judge models have biases: they prefer longer answers and their own style. Give them specific rubrics and check them against human scores. Eval sets go stale — keep adding real cases. Don't trust one average number; look at the failures. And protect customer data in traces: redact before storing.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram`: tile "50 real cases" growing into "200" (two steps).
- Q2: `diagram`: `evaluation` "Judge" checked against `human-review` "People".
- Q3: `step-list` "Success", "Escalations", "Guardrail hits", "Cost", "Delay", "Complaints".
- Each question as a small text title at the top (≤ 6 words).

> "How many test cases do I need?" Start with fifty real ones covering your main request types and your worst past failures. Grow from there; a small set you run on every change beats a big one you never run.
> "Can I trust a model to grade another model?" For qualities like tone and helpfulness, with a clear rubric, reasonably well — but check it against human ratings regularly, and use code for anything exact.
> "What should I watch on a dashboard?" Task success, escalations to humans, policy and guardrail hits, cost per task, delay, and customer complaints. A sudden change in any of them deserves a look.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Real cases with expected outcomes", "Code checks first", "Judge with a rubric", "Release gate", "Traces and dashboards", `step_times` on each sentence, `highlight_current` true.

> The evaluation checklist. Your test set is built from real requests and real failures. Exact things are checked in code. Qualities are judged against a written rubric, checked by people. No version ships if an important score drops. And production is traced and watched, with every failure turned into a new test.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Test before shipping", "Trace in production", "Failures become tests", on the three takeaways.
- A text title "Next: Prioritization" for the last 4 seconds.

> Test before shipping, with code, judges and people. Trace everything in production. Turn every failure into a test.
> Next: when everything is urgent, what should Shopmate do first?
