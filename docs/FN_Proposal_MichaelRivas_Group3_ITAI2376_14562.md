---
title: "SHAPE --- Interactive Learning Companion"
subtitle: "Project Proposal · Option 4 · ITAI2376-14562"
author: "Michael Rivas · Cherluk Sumdin · Olubukola Kukoyi · Taki Eddine Boubekri"
date: "November 2026 · Houston Community College"
---

**Group Members**

| Full Name | GitHub | Role | Design · Coding · Reflection |
|---|---|---|---|
| **Michael Rivas** | [`mrivassnj-svg`](https://github.com/mrivassnj-svg) | Integration & Project Coordination | Architecture, Integration · Orchestrator, DB layer · Integration challenges |
| **Cherluk Sumdin** | [`yu-cyber01`](https://github.com/yu-cyber01) | Learning Design & Instructional UX | Learning Design, UX · Gradio UI, Lesson Builder · Curriculum insights |
| **Olubukola Kukoyi** | [`bukolakuks`](https://github.com/bukolakuks) | Agent Behavior & Interaction Engineering | Agent Behavior, Tools · Tool integration, Safety · Tool reliability |
| **Taki Eddine Boubekri** | [`Anis93u`](https://github.com/Anis93u) | Evaluation, Testing & Learning Analytics | Evaluation, Analytics · RL policy, Assessment · Metric design |

---

## 1. Problem Statement

Programming and AI education at the community college level faces three persistent challenges. First, students arrive with heterogeneous backgrounds — a single lecture pace leaves both ends of the spectrum behind. Second, feedback is delayed: students receive grades days after submission, losing the moment when correction is most effective. Third, instructors cannot easily inject personalised supplements mid-semester.

SHAPE addresses all three by delivering immediate, adaptive, one-on-one tutoring. It dynamically selects among five pedagogical strategies based on a persisted reinforcement learning policy, provides instant code-execution feedback through a sandboxed Python runner, and allows any team member to add curriculum content through a no-code web form without touching Python.

**Domain:** Introductory-to-intermediate Python programming and AI concepts, aligned with ITAI2376 course material.

---

## 2. Project Option

**Option 4 — Interactive Learning Companion**

| Required Feature | SHAPE Implementation |
|---|---|
| Learner profile building and adaptation | Learner records (level, topics seen) in SQLite; level promoted after 3 consecutive high-reward turns |
| Personalised content generation | Teaching strategy selected per turn by ε-greedy bandit; LLM prompt tailored to level and strategy |
| Progress assessment and feedback | Pre/post 5-question MCQ; hints and correctness tracked per attempt |
| Learning path adjustment based on performance | Evaluator and Learning Strategist sub-agents recommend path changes; level updates persisted |

---

## 3. Agent Design

SHAPE is a **multi-agent system** (Option 3 elements within Option 4) implemented via four specialised LLM personas managed by a single Python orchestrator.

```
Learner ──► Gradio UI ──► 8-Step Orchestrator
                              │
              ┌───────────────┼───────────────┐
         Instructor      Debugger       Evaluator   Strategist
              │               │
         Tool 2: Curriculum   Tool 1: Code Runner
              │               │
              └───────────────┴──► SQLite (shape.db)
                                       │
                                  LLM (OpenAI gpt-3.5-turbo)
                                  or Local Fallback
```

**Sub-agent roles:**
- **Instructor** — explains concepts via the selected teaching strategy
- **Debugger** — diagnoses code errors; gives graduated hints before showing solutions
- **Evaluator** — checks submitted answers against test cases; computes reward
- **Learning Strategist** — selects next pedagogical strategy from Q-values; recommends level promotion

**Agent patterns implemented:** ReAct (reasoning then acting via tool use), Chain-of-Thought scratchpad (Step 4), and Reflection-based Improvement (Strategist reviews recent rewards to adjust policy).

---

## 4. Tool Selection

**Tool 1 — Python Exercise Runner (`run_python_exercise`)**

Purpose: execute learner code and return immediate pass/fail feedback.
When used: whenever a fenced Python code block is submitted (detected in Step 4).
Error handling: AST scan rejects banned imports (`os`, `subprocess`, etc.) and builtins (`exec`, `eval`); execution runs in a restricted namespace with a 5-second daemon-thread timeout; all exceptions are caught and returned as results, never as crashes.
Output use: the Debugger persona receives the stdout/stderr and explains the error in plain language.

**Tool 2 — Curriculum Retrieval (`retrieve_curriculum`)**

Purpose: surface curated lesson content before the LLM generates a response.
When used: on every non-violation turn (Step 3), before the LLM call.
Error handling: empty query returns `success=False`; DB exception returns an error string; no-match returns `success=True` with empty output — the orchestrator continues safely.
Output use: top-3 lesson excerpts (≤ 600 chars each) are prepended to the user message as authoritative context.

---

## 5. Development Plan

| Milestone | Owner | Date |
|---|---|---|
| Proposal submitted | Michael Rivas | Nov 13, 2026 |
| DB schema + safety layer | Michael Rivas / Olu | Nov 17 |
| Tool 1 (runner) + Tool 2 (retrieval) | Olu | Nov 20 |
| RL policy module | Taki | Nov 22 |
| Orchestrator 8-step loop | Michael Rivas | Nov 26 |
| Gradio UI + Lesson Builder | Cherluk | Nov 28 |
| Curriculum seeded (≥ 10 lessons) | Cherluk / Olu | Nov 30 |
| Assessment module | Taki | Dec 2 |
| End-to-end testing | All | Dec 3–4 |
| Demo video | All | Dec 5 |
| Final report | All | Dec 6 |
| **Final submission** | Michael Rivas | **Dec 7** |

---

## 6. Evaluation Strategy

**Pre/Post Assessment:** 5-question MCQ taken before and after. Learning Gain = Post − Pre (target ≥ 20 percentage points).

**Hint Dependency Index (HDI):** `turns_with_hints / total_turns`. Lower HDI over time indicates stronger understanding. Target ≤ 0.30 in final 10 turns.

**Policy Convergence:** Dominant strategy Q-value ≥ 0.65 after 50 turns (tracked in Adaptive Learning tab).

**Success criteria summary:**

| Metric | Target |
|---|---|
| Learning Gain | ≥ +20 pp |
| HDI (final 10 turns) | ≤ 0.30 |
| Session length | ≥ 5 turns |
| Policy convergence | Q ≥ 0.65 |

---

## 7. Resource Requirements

| Resource | Specification |
|---|---|
| **Compute** | Google Colab (CPU runtime) or any laptop |
| **LLM API** | OpenAI `gpt-3.5-turbo` (~$0.002 / 1K tokens; dev budget < $5) |
| **Storage** | SQLite file < 10 MB for 1,000 turns |
| **Dependencies** | `openai ≥ 1.30`, `gradio ≥ 4.36`, Python 3.10+ |

Token optimisation: curriculum context capped at 3 × 600 chars; tool output capped at 2,000 chars; `max_tokens = 600`; API key stored only in Colab Secrets (never in notebook code).

---

## 8. Risk Assessment

```
┌─────────────────────────────┬────────────┬────────┬─────────────────────────────────────────┐
│ Risk                        │ Likelihood │ Impact │ Mitigation                              │
├─────────────────────────────┼────────────┼────────┼─────────────────────────────────────────┤
│ OpenAI cost overrun         │ Medium     │ High   │ gpt-3.5-turbo; billing cap $10          │
│ Learner code crashes runner │ High       │ Low    │ 5s timeout; AST scan; restricted ns     │
│ Gradio session loss         │ Medium     │ Medium │ All state in SQLite; survives refresh   │
│ LLM hallucination           │ Medium     │ Medium │ Tool 2 injects authoritative curriculum │
│ Team availability           │ Low        │ High   │ Each module is independent + testable   │
│ RL policy slow to converge  │ Low        │ Low    │ Optimistic init Q₀ = 0.5; ε = 0.15     │
└─────────────────────────────┴────────────┴────────┴─────────────────────────────────────────┘
```

---

## File Naming Compliance

All deliverables follow `TypeOfDeliverable_NameOfStudent_Group_ITAI2376_14562.ext`:

- `FN_Proposal_MichaelRivas_Group3_ITAI2376_14562.pdf` ← this document
- `FN_Report_MichaelRivas_Group3_ITAI2376_14562.pdf` ← due Dec 7
- `FN_Demo_MichaelRivas_Group3_ITAI2376_14562.mp4` ← due Dec 7

**Git repository:** https://github.com/mrivassnj-svg/SHAPE_Agent16
