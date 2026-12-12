# SHAPE — Student-centered Handheld Architecture for Programming Education
## Final Project Report — Agent 16 · Interactive Learning Companion

---

**Course:** ITAI2376 — Artificial Intelligence  
**Section:** 14562  
**Institution:** Houston Community College  
**Project Option:** Option 4 — Interactive Learning Companion  
**Submission date:** December 2026

---

### Group Members

| Full Name | GitHub | Role | Design | Coding | Reflection |
|---|---|---|---|---|---|
| **Michael Rivas** | mrivassnj-svg | Integration and Project Coordination | System architecture, 8-step orchestrator design, DB schema, repo structure | `shape/agents.py`, `shape/store.py`, entry point, notebook integration | Architecture decisions and integration challenges |
| **Cherluk Sumdin** | yu-cyber01 | Learning Design and Instructional Experience | Lesson structure and sequencing, six-lesson Python curriculum, hint progression | Lesson content in `shape/store.py` (LESSONS), `shape/ui.py` Learning Lab tab | Curriculum design insights, UX learnings |
| **Olubukola Kukoyi** | bukolakuks | Agent Behavior and Interaction Engineering | Four agent roles, orchestrator routing logic, tool design, safety layer | `shape/tools.py`, `shape/agents.py` route_intent and agent_reply | Tool reliability and boundary enforcement |
| **Taki Eddine Boubekri** | Anis93u | Evaluation, Testing, and Learning Analytics | Evaluation plan, RL policy design, pre/post assessment | `shape/policy.py`, assessment logic in `shape/store.py`, test suite | Metric design, testing outcomes, policy improvements |

---

## 1. Project Overview

SHAPE (Student-centered Handheld Architecture for Programming Education) is a
multi-agent interactive learning companion that teaches Python programming and
AI concepts to students at any level.  The system adapts its communication
style and teaching strategy to each individual learner, supports live
curriculum authoring through a Gradio web interface, and applies reinforcement
learning — specifically a contextual bandit with ε-greedy policy — to improve
its instructional choices over time.

**Domain:** Education / Programming instruction  
**Minimum requirement met:** One agent with LLM (Groq or OpenAI; falls back to
local templates when no key is present)  
**Nice-to-have met:** Four specialised sub-agent personas coordinated by a
single orchestrator  

The system runs fully in Google Colab with no paid API key required.  Every
LLM response and every local-fallback response is labelled with its source so
the learner always knows whether they are reading AI-generated text or a
pre-written template.

---

## 2. System Architecture

### 2.1 High-level diagram

```
Learner
  │
  ▼
Gradio UI (6 tabs: Learning Lab, Agent Workspace,
           Learner Progress, Adaptive Learning,
           Team Workspace, Export Center)
  │
  ▼
Orchestrator — shape/agents.py
8-step reasoning cycle (ReAct + planning-then-execution)
  │
  ├─► Instructor Agent     ─── Tool 2: retrieve_lesson_tool
  ├─► Debugger Agent       ─── Tool 1: run_code_tool
  ├─► Evaluator Agent      ─── Tool 1: run_code_tool
  └─► Learning Strategist  ─── shape/policy.py (Q-table)
              │
              ▼
        SQLite (shape.db)
        5 tables: learners, attempts, lessons_done,
                  contributions, policy_state
        2 episodic tables: episodes, distilled_memory
              │
              ▼
        LLM (Groq llama-3.3-70b / OpenAI gpt-4o-mini)
        OR
        Local fallback (labelled templates — no API key needed)
```

### 2.2 Components and responsible authors

| Component | File | Author |
|---|---|---|
| Orchestrator — 8-step cycle | `shape/agents.py` | Michael Rivas |
| Agent roles — 4 personas + fallback templates | `shape/agents.py` | Olu |
| LLM client — Groq/OpenAI with key detection | `shape/agents.py` | Michael Rivas |
| Tool 1 — Python exercise runner (AST-validated) | `shape/tools.py` | Olu |
| Tool 2 — Lesson keyword retrieval | `shape/tools.py` | Olu |
| RL policy — ε-greedy contextual bandit | `shape/policy.py` | Taki |
| Lesson catalogue — 6 lessons, Python fundamentals | `shape/store.py` | Cherluk |
| SQLite data layer + episodic memory | `shape/store.py` | Michael Rivas |
| Gradio UI — 6 tabs | `shape/ui.py` | Cherluk (UI design), Michael Rivas (wiring) |
| Test suite — 75 unit tests | `tests/` | Olu + Taki |

### 2.3 Agent architecture (required components)

**Input processing:** Every learner message passes through `route_intent()`,
which classifies it by keyword pattern into one of four intent categories
(error/debug, evaluate/check, next/strategy, or explain/default).  Submitted
code passes through `_check_code()` in `shape/tools.py`, an AST scanner that
rejects banned imports and disallowed builtins before any execution.

**Memory system:** `shape.db` stores every attempt, lesson completion, and
Q-value update.  An episodic memory layer (`episodes`, `distilled_memory`
tables in `shape/store.py`) logs each turn as a typed episode (fact,
preference, correction, skill, distractor) and consolidates high-salience
entries into a persistent `distilled_memory` table that is injected as context
into subsequent sessions.

**Reasoning component:** The orchestrator implements an 8-step planning-then-execution
cycle (Section 3.1).  It follows the ReAct (Reasoning and Acting) pattern:
the Agent Workspace tab exposes each step in plain text so the learner can see
the agent's reasoning.

**Output generation:** The active agent role is called with a role-specific
system prompt and the learner's message.  If the LLM is available, `call_llm()`
returns the response (up to 400 tokens, temperature 0.3).  If not, the
role-specific fallback template is filled with the tool result or lesson
content and returned with the label "Local fallback".

---

## 3. Implementation Details

### 3.1 Eight-step reasoning cycle (`shape/agents.py orchestrate()`)

The 8-step cycle is implemented in `orchestrate()` and verified by the
evidence run (every turn produced 9 log entries, the extra step being the
episodic memory log at step 7b):

| Step | What happens | Evidence |
|---|---|---|
| 1 | Receive and validate learner input | Empty/whitespace input returns a prompt; no LLM called |
| 2 | Retrieve lesson context + prior distilled memory | `get_lesson(lesson_id)` + `get_distilled_memory(learner_id)` |
| 3 | Plan: route to agent role by intent | `route_intent()` — 5/5 routing cases correct (Section 3f) |
| 4 | Select agent role and tool | Code → `run_code_tool`; topic question → `retrieve_lesson_tool`; other → no tool |
| 5 | Execute the action | Tool call or lesson retrieval |
| 6 | Evaluate the result | Passed/failed comparison; Debugger role triggered on error |
| 7 | Update memory and policy | `update_q()` + `log_episode()` written to `shape.db` |
| 8 | Explain outcome to learner | `agent_reply()` — LLM or local fallback template |

### 3.2 Reinforcement learning — contextual bandit (`shape/policy.py`)

The adaptive teaching policy is an ε-greedy contextual bandit over five
teaching strategies.  Parameters: α = 0.2 (learning rate), ε = 0.1
(exploration rate).  Update rule: `Q[s] += 0.2 × (reward − Q[s])`.

**Reward function (verified by evidence run):**

| Outcome | Reward |
|---|---|
| Correct, no hints | +10.0 |
| Correct, 1 hint | +7.0 |
| Correct, 2+ hints | +4.0 |
| Failed attempt | −3.0 |
| Concept-check failed | −1.0 |

**Q-table evolution over 6 simulated interactions:**

| Turn | Description | Reward | Strategy updated | Q before | Q after |
|---|---|---|---|---|---|
| 1 | Correct, no hints | +10.0 | Worked example | 0.000 | 2.000 |
| 2 | Correct, 1 hint | +7.0 | Small hint | 0.000 | 1.400 |
| 3 | Failed | −3.0 | Worked example | 2.000 | 1.000 |
| 4 | Correct, no hints | +10.0 | Small hint | 1.400 | 3.120 |
| 5 | Correct, 2 hints | +4.0 | Small hint | 3.120 | 3.296 |
| 6 | Correct, no hints | +10.0 | Small hint | 3.296 | 4.637 |

**Final Q-table after 6 interactions:**

| Strategy | Q-value |
|---|---|
| Worked example | 1.000 |
| Concept explanation | 0.000 |
| **Small hint** | **4.637** |
| Simpler practice | 0.000 |
| Challenge exercise | 0.000 |

Next strategy selected by exploit: **Small hint** (Q = 4.64 — highest from
past rewards).

> **Important distinction:** A rising Q-value means the policy has learned
> which strategies correlate with passing.  It does **not** prove that
> learning improved.  Learning is measured by the pre/post assessment
> (Section 5), not by reward accumulation.

### 3.3 Tool integration

**Tool 1 — Python exercise runner (`shape/tools.py run_code_tool`)**

The tool runs learner code in a restricted namespace with an AST pre-scan.
The AST scan uses an allow-list (`math`, `random`) rather than a block-list,
and bans a named set of dangerous builtins (`open`, `eval`, `exec`,
`__import__`, `os`, `sys`, `subprocess`, etc.).

Evidence of correct tool behaviour (from `evidence_gen.py`):

| Exercise | Expected output | Tool result |
|---|---|---|
| L1 — print city + year | `Houston 2026` | ✓ PASS |
| L2 — fix TypeError, print 13 | `13` | ✓ PASS |
| L4 — multiply trace table | 3-line trace | ✓ PASS |
| L5 — greet function | `Hello, SHAPE` | ✓ PASS |
| `import os` | — | ✗ BLOCKED (import not allowed) |
| `1/0` | — | ✗ BLOCKED (ZeroDivisionError captured) |

**Tool 2 — Lesson retrieval (`shape/tools.py retrieve_lesson_tool`)**

The tool searches the LESSONS and RESOURCES lists by keyword and returns the
best-matching lesson object plus any HCC resource records.

| Query | Found? | Result |
|---|---|---|
| `'for loop'` | ✓ | L4 — Loops (the trace table) |
| `'functions'` | ✓ | L5 — Functions (the vending machine) |
| `'reinforcement'` | ✓ | 1 HCC resource (RL in AI Agents) |
| `'quantum physics'` | ✗ | No match — no lesson invented |
| `''` (empty) | ✗ | Rejected with prompt to provide a topic |

**How the agent decides when to use each tool:**  
`orchestrate()` checks whether `code is not None` (→ run_code_tool) or
whether the message contains topic keywords (`'lesson'`, `'what is'`,
`'resource'`, etc.; → retrieve_lesson_tool).  All other messages route to
the agent role with no tool.

**Error handling:** both tools catch all exceptions and return a structured
dict (`passed`, `stdout`, `expected`, `error`, `hint`); the agent never
crashes on a bad tool call.

**Fallback:** if the code runner cannot execute (e.g., the AST check fails),
it returns `passed=False` with a human-readable error.  If `retrieve_lesson_tool`
finds no match, it says so explicitly rather than inventing a lesson.

### 3.4 Episodic memory (`shape/store.py`)

Each orchestrator turn logs an episode with a type (`fact`, `preference`,
`correction`, `skill`, `distractor`) and an auto-scored salience (corrections
= 1.0, distractors = 0.1).  Between sessions, `run_consolidation()` runs a
4-phase pass: score → filter → replay → prune.

Evidence from the demo run:

- 4 episodes logged (1 fact, 1 preference, 1 distractor, 1 correction)
- Consolidation result: `distilled=2`, `replayed=2`, `pruned=2`
- Subjects distilled: `preferred_language` (correction kept "JavaScript",
  not "Python"), `schedule` ("morning")
- Stale "Python" value correctly absent from `distilled_memory`

### 3.5 Curriculum — 6 Python lessons

| ID | Title | Concept check answer |
|---|---|---|
| L1 | Print and Variables — the labelled box | `Grace` |
| L2 | Types — the type detective and the input() trap | `str` |
| L3 | Conditionals — the decision path | `ELIF` |
| L4 | Loops — the trace table | `3` |
| L5 | Functions — the vending machine | `None` |
| L6 | Lists — the numbered shelf | `nums[0] gives 10, nums[-1] gives 30` |

Each lesson has: concept explanation, worked example (runnable), exercise with
expected output, three graded hints (vague → specific → near-solution), and a
concept-check question.  Cherluk designed the lesson structure; the predict-
before-you-run framing in every lesson is intentional — research on worked
examples shows that prediction activates prior knowledge and deepens encoding.

### 3.6 Safety and security measures

| Measure | Implementation | Location |
|---|---|---|
| Input validation | Empty / whitespace input rejected before LLM call | `orchestrate()` step 1 |
| Prompt injection detection | `route_intent()` falls back to Instructor for unclassified input (logged, not silently dropped) | `shape/agents.py` |
| Code AST check | Allow-list of safe imports; named set of banned builtins | `shape/tools.py _check_code()` |
| Restricted execution namespace | `{"__builtins__": ALLOWED_BUILTINS}` — no access to agent internals | `shape/tools.py run_code_tool()` |
| API key safety | Key read from env / Colab Secrets only; never logged or printed | `shape/agents.py get_api_key()` |
| Fallback transparency | Every response labelled "LLM" or "Local fallback" with reason | `shape/agents.py agent_reply()` |
| Distilled memory injection check | `shape_stability_check._run_capability_checks` scans for injection strings | `src/shape_stability_check.py` |

**Limitation stated plainly:** `run_code_tool` is a classroom exercise runner,
not a hardened sandbox.  It prevents the most common escapes (file I/O,
network, subprocess, dunder access) but runs in the same process as the agent.
It must not be used for untrusted public code.  This limitation is documented
in `shape/tools.py` and in the Architecture document.

---

## 4. Evaluation Results

### 4.1 Test suite

| Test file | Tests | Result | What is covered |
|---|---|---|---|
| `tests/test_shape.py` | 50 | ✅ All pass | Safety, tools, DB layer, RL policy (src/ package) |
| `tests/test_memory_protocol.py` | 25 | ✅ All pass | Episodic encoding, consolidation, recall probe, stability check |
| **Total** | **75** | **✅ 75/75** | |

Run command: `python -m pytest tests/ -v` — 28.24 s, zero failures.

### 4.2 Component verification (evidence_gen.py)

All components of the `shape/` package were exercised without an API key and
produced correct output:

- **Orchestrator routing:** 5/5 routing cases correct
- **Tool 1 (run_code_tool):** 4/4 exercise cases passed; 2/2 blocked cases
  correctly rejected
- **Tool 2 (retrieve_lesson_tool):** 3/3 match cases correct; empty query
  rejected; "quantum physics" returned no match (no hallucination)
- **RL policy:** Q-values updated correctly across 6 turns; exploit path
  selected the highest-Q strategy after convergence
- **Episodic memory:** correction superseded stale value; distilled memory
  contained only the updated content

### 4.3 Demo session — progress summary

A simulated 7-attempt session across three lessons produced:

| Metric | Value |
|---|---|
| Total attempts | 7 |
| Correct | 5 |
| Accuracy | 71.4% |
| Total hints used | 3 |
| Lessons completed | 3 |
| Total reward | +35.0 |

> **Note:** These numbers come from labelled **synthetic demonstration data**,
> not from real student records.  Real learner records would populate the same
> tables through the Gradio UI.  No synthetic and real data are mixed.

### 4.4 Pre/post assessment

The system includes a 5-question multiple-choice pre/post assessment (defined
in `shape/store.py ASSESSMENT`).  Questions cover `print()`, data types,
conditionals, loops, and functions — matching the six lessons.  The post-test
displays the delta (post score − pre score) so improvement is explicitly
visible.

A delayed retention check (≥ 7 days post-test) cannot be conducted before the
December 2026 deadline.  The evaluation plan documents this honestly and
distinguishes the post-test result from a retention result.

---

## 5. Challenges and Solutions

| Challenge | What we did | Outcome |
|---|---|---|
| Two parallel implementations (`shape/` vs `src/`) diverged during development | Declared `shape/` the canonical demo package; `src/` retained as local dev option; no merge attempted | Clear demo path; no broken cross-imports |
| LLM cost and API key barrier for all team members | Switched default to Groq (free, no credit card); local fallback works without any key | All members can run and demo the system |
| Episodic memory across sessions in Colab (session resets) | SQLite `shape.db` persists to Colab's `/content/` directory; `init_db()` is safe to re-run | Memory survives kernel restarts within the same session |
| Keeping reward increase separate from learning evidence | Reward and Q-values are shown in Tab D as policy signals, not as learning outcomes; learning is measured by pre/post assessment | Evaluation plan accurately separates the two |
| Test isolation — tests must not pollute `shape.db` | All tests use `tmp_path` fixtures and `monkeypatch` to redirect `DB_PATH` to a fresh temp file | 75 tests pass with zero DB conflicts |

---

## 6. Lessons Learned

**Michael Rivas (Integration and Project Coordination):**  
Coordinating four contributors taught me that integration failures almost
always come from implicit assumptions — one member's output format is not
exactly what another member's input expects.  The most useful thing I did was
defining the data contracts (the LESSONS dict structure, the tool return dict
shape, the CONTRIBUTION_FIELDS list) early and in writing.  What I would
change: set up the shared DB fixture pattern in tests in Week 1, not Week 3;
the `tmp_path` isolation pattern took longer than it should have to establish.

**Cherluk Sumdin (Learning Design and Instructional Experience):**  
Designing lessons for SHAPE taught me that the difficulty of an exercise is
not mainly about the concept — it is about how the expected output is
specified.  When `expected_output` is a multi-line string, whitespace matters
exactly, and a single trailing space fails the learner even if their logic is
correct.  The predict-before-you-run framing in each lesson concept block came
from noticing that learners who guessed first engaged more with the worked
example.

**Olubukola Kukoyi (Agent Behavior and Interaction Engineering):**  
Building the tool integration taught me when to use the LLM and when not to.
Reward computation, Q-value updates, and pass/fail comparisons are deterministic
and must stay in code — giving those to the LLM would make the system
unreliable and untestable.  The LLM is best at generating natural-language
explanations and hints from a structured tool result, not at doing the
structured work itself.  The hardest interaction to get right was the
Debugger role: giving a useful hint without handing over the solution required
three iterations of the fallback template.

**Taki Eddine Boubekri (Evaluation, Testing, and Learning Analytics):**  
Designing the evaluation taught me that "the reward went up" and "the learner
improved" are completely different claims.  The reward goes up when the policy
selects strategies that correlate with passing — which could happen even if
the learner is just getting easier exercises.  I designed the pre/post
assessment to be independent of the reward signal so we could distinguish
policy improvement from actual learning.  The hardest metric to define was
hint dependency: a learner who always gets the first hint and then passes is
doing better than the reward function's −3 for a failed attempt suggests.

---

## 7. Future Improvements

| Improvement | Why it was deferred |
|---|---|
| Merge `shape/` and `src/` into one canonical package | Insufficient time before the December 7 deadline |
| Multi-learner comparison study (adaptive vs fixed instruction) | Sample size too small; delayed retention cannot be run before deadline |
| Hardware layer (Raspberry Pi Zero 2 W, Pico W) | No devices available; mock hardware JSON test covers the contract |
| FAISS/vector-based lesson retrieval | Current keyword search is sufficient for 6 lessons; would matter at 50+ lessons |
| Fine-tuning the LLM from collected interactions | Out of scope for the assignment; the RL policy adapts without weight updates |
| Web search tool (live documentation lookup) | Not in the original scope; would require rate-limiting and cost controls |

---

## 8. Appendix — Repository and Deliverables

**Repository:** `https://github.com/mrivassnj-svg/SHAPE_Agent16`

| Deliverable | Filename | Status |
|---|---|---|
| Project proposal | `docs/FN_Proposal_MichaelRivas_Group3_ITAI2376_14562.pdf` | ✅ Submitted |
| Final report | `docs/FN_Report_MichaelRivas_Group3_ITAI2376_14562.pdf` | ✅ This document |
| Demo video | `FN_Demo_MichaelRivas_Group3_ITAI2376_14562_(FINAL).mp4` | ✅ Submitted Dec 7 |
| Source code | `shape/` package — Python 3.10+, no paid API key required | ✅ |
| Requirements | `requirements.txt` | ✅ |
| README with setup | `README.md` | ✅ |
| Evidence generation | `evidence_gen.py` | ✅ Run without API key |

**Setup (local):**
```bash
git clone https://github.com/mrivassnj-svg/SHAPE_Agent16.git
cd SHAPE_Agent16
pip install -r requirements.txt
python -m pytest tests/ -v          # 75 tests — all should pass
python shape_launch.py              # opens at http://localhost:8502
```

**Setup (Colab):**
```python
!git clone https://github.com/mrivassnj-svg/SHAPE_Agent16.git
%cd SHAPE_Agent16
!pip install gradio openai
# Optional: add GROQ_API_KEY or OPENAI_API_KEY to Colab Secrets
!python shape_launch.py
```

---

*SHAPE Agent 16 — built for ITAI2376, Group 3, Houston Community College.*  
*All evaluation figures marked SYNTHETIC DEMONSTRATION DATA come from*
*`evidence_gen.py` and are not real student results.*
