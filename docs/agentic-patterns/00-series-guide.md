# Agentic Design Patterns — a deep-dive series (21 chapters)

Series guide for the agent that builds the videos. Each chapter has its own script file (`01-prompt-chaining.md` … `21-exploration-and-discovery.md`).

The chapter list follows the 21 chapters of Antonio Gulli's book *Agentic Design Patterns*. The scripts are written fresh; nothing is quoted from the book.

## Format

- 1920×1080, 30 fps, English narration.
- Each chapter runs 6–8 minutes. That is 600–850 spoken words at about 130 words a minute, plus a pause of 2–4 seconds whenever a diagram builds or a code line is highlighted, about a minute in all.
- Each script uses the same nine sections, so the series feels like one course:
  0. **Cold open**: a failure the pattern fixes.
  1. **The problem**: why a single prompt is not enough.
  2. **How it works**: the diagram, built step by step.
  3. **Worked example**: Shopmate (below), with a code window.
  4. **Variations**: the common shapes of the pattern.
  5. **Pitfalls and when not to use it**.
  6. **Questions people ask**: three short questions and answers.
  7. **Design checklist**: what to check before shipping.
  8. **Recap**: three takeaways and the next chapter.
- Chapter 21 differs: its sections 4 and 5 are "Shopmate, assembled" and "Choosing patterns", and section 8 is the series close.
- There are no clock times in the scripts. Cut to the recorded voice.

## The running example: Shopmate

Every chapter uses one assistant: **Shopmate**, a customer-support and shopping agent for a small online electronics shop. It answers questions, looks up orders, issues refunds, compares products and writes emails.

Using one example means each pattern adds a piece to something the viewer already knows. Chapter 21 shows the whole Shopmate system built from all 20 earlier patterns.

## How to build each video (read this first)

**The reference to copy:** the Snowflake Architect Scenarios episodes (for example project 205, "Ep 12: The bill tripled"). Look at that project's layers before starting. Each chapter is built the same way: narrated, with real diagrams and code windows that build in step with the voice, music under the voice, and a reveal sound on each step.

**Order of work for one chapter:**
1. `create_project` with a dark, slow-moving background video (not a single still picture for 7 minutes). Use the same background for the whole series.
2. **Voice first.** Join the chapter's `>` lines into one script. Run `narration_spoken`, fix technical words with `set_pronunciation` (LLM → "L L M", JSON → "jay-son", MCP → "M C P", A2A → "A to A", RAG → "rag"), then `narration_estimate`. **Show the owner the cost and wait for a yes**, then `narrate` with that `max_cost`. This adds the voice lines and timed captions. Every other timing comes from the voice lines' start times, never from a guess.
3. Graphics, section by section, with `add_graphic`, timed to the voice line they illustrate. Set `step_times` so each diagram box or code step appears on the sentence that names it.
4. Music from the library, quiet under the voice, and a reveal sound on each diagram step (as in project 205).
5. Save. Never export without the owner asking.

**Hard rules (the first chapter 1 attempt broke all of these):**
- **Never draw a diagram or code as plain text titles.** No ASCII arrows (`\ | /`), no code split across text layers. Diagrams are `kind: diagram` and code is `kind: code`.
- **Never put narration paragraphs on screen.** Captions come only from `narrate`, a few words at a time. A text title on screen is at most 6 words.
- **Every section has a real graphic on screen while it is spoken.** No section is only a background and a caption.
- **At most one text title per section**, used as a label, not as the explanation.
- **Check `unsupported()` stays empty** for the project before saving (AGENTS.md's GPU rule).

## What each visual note in a script means, exactly

| Script says | `add_graphic` kind and settings |
|---|---|
| **Diagram** | `kind: diagram`, `style: cards`, `width` 0.84, `height` 0.4–0.6. `diagram_nodes` with `shape: tile` and Kanaa's agentic icons: `agent`, `llm`, `tool`, `memory`, `vector-store`, `retrieval`, `mcp`, `guardrail`, `prompt`, `orchestrator`, `human-review`, `evaluation`, `embedding`, plus `user`, `database`, `mail`, `api`. Edges with `flow: true` for data moving along them, `route: elbow` where they turn. Every node and edge has a `step`. Use `focus_dim: 0.45` and `focus_release: true`. |
| **Bricks** | `kind: diagram` with nodes `shape: brick`, listed bottom-up, one `step` each. |
| **Puzzle** | `kind: diagram` with nodes `shape: puzzle`, placed edge to edge; the wrong piece has `resolve: wrong`, `resolve_step`, `resolve_note`. |
| **Wrong / right** | `kind: diagram`, two `tile` nodes side by side; `resolve: wrong` on one and `resolve: right` on the other, revealed on the sentence that judges them. |
| **Code** | `kind: code`, `code_language: python`, `code_title` (e.g. `chain.py`), all `code_lines` (each ≤ 100 characters), `code_steps` = how many lines are shown after each step (follow the narration's "line two…", "line three…"), `focus_dim: 0.45`, `code_result` for the result table. Then a `kind: source` reading "Simplified for clarity". |
| **Steps** | `kind: step-list`, `steps` (2–8, ≤ 5 words each), `step_times` on the sentences that name them, `highlight_current: true`. |
| **Chapter card** | `kind: chapter-card`, `card_mode: full` for the opening, `corner` for each section after. Text is the section name. |
| **Callout** | `kind: callout` (or `circle`, `arrow-curved`) pointing at the part of the diagram or code being discussed, with a label of ≤ 5 words. |
| **Board** | A `kind: diagram` with `style: chalkboard`. Draw the idea as boxes and arrows in chalk. Don't use text titles. |
| **Compare** | Two diagrams one after the other, or a `wrong / right` diagram. (The compare divider needs two video clips; don't use it here.) |
| **Icon tiles** | `kind: diagram` with `tile` nodes and no edges, revealed one step each. |

**Style:** use the same style for the whole series. Diagrams use `style: cards`, with teal (`#2dd4bf`) for the agent and model, amber (`#fbbf24`) for the human and approvals, and red (`#f87171`) for failures. Show at most 7 boxes at once. No stock footage of robots.

**Screen time:** a diagram stays up for its whole section, and its steps land on the voice. If a section has two visuals, the second replaces the first; they never overlap.

## Code conventions in the scripts

- Python only. There is no framework, so the pattern itself stays visible.
- `llm(prompt)` stands for any chat-model call and returns text. `llm_json(prompt)` returns parsed JSON.
- Tools are plain Python functions.
- The code is illustrative and shortened for the screen. Show a "Simplified for clarity" source note on every code window.

## Voice

Narration comes from Kanaa's `narrate` tool (Google voices, paid per line): choose one voice for the whole series and keep it. The owner must approve the estimated cost before any narration is generated. If the owner would rather record it themselves, add their recording with `add_voice`, and run auto captions afterwards.

The narration is the text of the `>` lines, read in order. `Visual:` and `Graphics:` lines are build directions, never read aloud and never shown as text.

## Chapters

| # | Chapter | Core idea in one line |
|---|---|---|
| 1 | Prompt Chaining | Break one big task into a pipeline of small, checkable prompts. |
| 2 | Routing | Classify the request first, then send it to the right specialist. |
| 3 | Parallelization | Run independent sub-tasks at the same time, then combine. |
| 4 | Reflection | Draft, critique, revise. |
| 5 | Tool Use | Let the model call functions to act and to fetch facts. |
| 6 | Planning | Write the plan before doing the work; re-plan when reality differs. |
| 7 | Multi-Agent Collaboration | Several focused agents with roles, working together. |
| 8 | Memory Management | Short-term context, long-term memory, and what to forget. |
| 9 | Learning and Adaptation | Get better from feedback without retraining. |
| 10 | Model Context Protocol (MCP) | One standard plug between agents and tools. |
| 11 | Goal Setting and Monitoring | Clear goals, measurable progress, knowing when to stop. |
| 12 | Exception Handling and Recovery | Expect failure; retry, fall back, roll back. |
| 13 | Human-in-the-Loop | The right moments to ask a person. |
| 14 | Knowledge Retrieval (RAG) | Answer from your documents, not from memory. |
| 15 | Inter-Agent Communication (A2A) | Agents from different teams talking through a shared protocol. |
| 16 | Resource-Aware Optimization | Spend tokens, time and money where they matter. |
| 17 | Reasoning Techniques | Chain of thought, self-consistency, tree search, ReAct. |
| 18 | Guardrails and Safety | Checks on what comes in and what goes out. |
| 19 | Evaluation and Monitoring | Measure agents like products: evals, traces, dashboards. |
| 20 | Prioritization | Deciding what to do first when everything is urgent. |
| 21 | Exploration and Discovery | Agents that search the unknown — and Shopmate, assembled. |
