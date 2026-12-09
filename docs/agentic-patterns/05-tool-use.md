# Chapter 5 — Tool Use

Target length: 7:30. The key chapter of the series: tool use is what makes a model an agent.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "5 · Tool Use", on the first line.
- `diagram`, style `chalkboard`: one `llm` tile "Model" in the middle; around it greyed tiles "Your database" (`database`), "Today's date" (`task`), "Refund button" (`api`), each `resolve: wrong` with `resolve_note` "can't reach", on "never seen", "can't check today's date", "can't press the refund button".

> Ask a model "where is order 4417?" and it will politely make something up. It has never seen your database. It can't open it, can't check today's date, can't press the refund button.
> A model on its own can only produce text. Tool use gives it hands and eyes.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`, style `cards`: `llm` tile in the middle, five tiles around it — "Database" (`database`), "Payments" (`api`), "Calendar" (`task`), "Calculator" (`function`), "Web" (`network`) — one step each, no edges yet; `focus_dim` 0.3 so they stay grey.

> Models know only what was in their training data, frozen at some date. They're unreliable at exact arithmetic. And they can't change anything in the world. For Shopmate, that's almost everything that matters: order status, stock levels, refunds, delivery dates.
> We don't fix this by training the model on our database. We let it ask for what it needs, and we run that request ourselves.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`, the loop, one step per number: step 0 a `file` tile "Tool list" into the `llm` tile; step 1 an edge "tool call: get_order(4417)" to a `function` tile "Your code"; step 2 an edge from Your code to a `database` tile "Orders"; step 3 an edge "result" back to the `llm`; step 4 an edge "answer" to a `user` tile "Customer". `focus_dim` 0.45, `focus_release` true.
- `callout` "The model never runs code. Your program does." at "Your code", on "the model doesn't run anything".

> Tool use is a conversation with a loop in it. First, we describe our tools to the model: a name, what it does, and the arguments it takes, as a small schema. When the model decides it needs one, instead of a normal reply it returns a tool call — say, get_order with order_id 4417.
> Here's the key point: the model doesn't run anything. Our program reads that call, checks it, runs the real function and sends the result back. The model reads the result and either answers or asks for another tool.
> This loop is the heart of almost every agent you'll meet. The model reasons; your code acts. That separation is also your safety boundary: you decide which tools exist and what each one is allowed to do.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `agent.py`, all code lines. `code_steps` [4, 8, 10, 13], on "One tool, described by a JSON schema", "If the model wants a tool", "run it with the model's arguments", "When the model stops asking". `code_result` columns ["step", "model", "tool result"], rows [["1", "get_order('4417')", "shipped, Thursday"], ["2", "answer", "—"]].
- `source` "Simplified for clarity" while the code is up.

```python
TOOLS = [{"name": "get_order", "description": "Look up an order by id",
          "input_schema": {"type": "object",
                           "properties": {"order_id": {"type": "string"}},
                           "required": ["order_id"]}}]

def agent(messages):
    while True:
        reply = model.create(messages=messages, tools=TOOLS)
        if reply.stop_reason != "tool_use":
            return reply.text
        call = reply.tool_call
        result = REGISTRY[call.name](**call.input)      # our code runs it
        messages += [reply.message, tool_result(call.id, result)]
```

> One tool, described by a JSON schema. The loop sends the conversation and the tools. If the model wants a tool, we look up the real function, run it with the model's arguments, and append both the call and the result to the conversation. Then we go round again. When the model stops asking for tools, its text is the answer.
> In the table: "Where's order 4417?" leads to get_order, which returns "shipped, arriving Thursday", and the answer says exactly that — grounded, not guessed.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` with three `diagram_groups`: "Read" (tiles "Search", "Lookup"), "Write" (tiles "Refund", "Email", amber), "Compute" (tiles "Calculator", "Run code"), one group per step.
- Last step: three `tool` tiles side by side with `flow` edges from the `llm` at once, on "run them in parallel".

> Tools fall into three families. Read tools fetch information. Write tools change things — they need the most care. Compute tools do what models do badly, like exact maths or running code.
> Models can request several tools at once; run them in parallel, as in chapter three. And a tool can be another agent — Shopmate's product expert can be a tool the main agent calls. In chapter ten, MCP gives us a standard way to plug in tools from anywhere.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left tile "run_sql(query)" with `resolve: wrong`, `resolve_note` "too powerful"; right tiles "get_order(order_id)" and "refund(order_id, ≤ $200)" with `resolve: right`.
- `step-list` "Clear names", "Narrow tools", "Validate in code", "Helpful errors", "Approval for risky", on the five pieces of advice.

> Design tools like an API for a new colleague. Clear names and descriptions matter more than you'd think — the model chooses tools by reading them. Prefer narrow tools over powerful ones: get_order is safer than run_any_sql. Validate every argument in code, because the model can produce bad ones. Return useful errors — "order not found, check the number" lets the model recover. Put limits on write tools, and require approval for risky ones; that's chapter thirteen.
> And keep the tool list short. Twenty overlapping tools confuse the model; five clear ones don't.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram`: a `file` tile "name + description + schema" with a `flow` edge into the `llm`.
- Q2: `diagram`: a `guardrail` tile "Registry" between the `llm` and the tools; a tile "made-up tool" bounces off with `resolve: wrong`.
- Q3: `diagram`, wrong / right: "40-field row" (`resolve: wrong`) vs "5 fields + clear error" (`resolve: right`).
- Each question as a small text title at the top (≤ 6 words).

> "How does the model know which tool to use?" Only from what you tell it: the name, the description and the argument schema. Write descriptions as you would for a new colleague — what it does, when to use it, and when not to.
> "Can the model call a tool I didn't give it?" It can try to write one, but your code only runs functions in your registry. That's why the registry is the security boundary — anything not in it simply doesn't exist.
> "What should a tool return?" Just what the model needs, in a compact form. A whole database row with forty fields wastes tokens and distracts. Return the five fields that matter, plus a clear error message when something goes wrong.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Few, narrow tools", "Clear names and descriptions", "Validate arguments in code", "Compact results, helpful errors", "Limits and approval on write tools", `step_times` on each sentence, `highlight_current` true.

> The tool checklist. Keep the list short and each tool narrow. Write names and descriptions a newcomer would understand. Validate every argument in code before running anything. Return compact results and errors the model can act on. And put limits — and, for risky actions, a person — in front of every tool that changes something.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "The model asks, code acts", "Clear, narrow tools", "Validate every call", on the three takeaways.
- A text title "Next: Planning" for the last 4 seconds.

> The model asks; your code acts. Describe tools clearly and keep them narrow. Validate every call and make errors helpful.
> Next: when a request needs ten tool calls in the right order, Shopmate learns to plan.
