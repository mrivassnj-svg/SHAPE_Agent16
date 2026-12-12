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
| Test suite — 113 unit tests | `tests/` | Olu + Taki |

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
| `tests/test_shape_package.py` | 38 | ✅ All pass | `shape/policy.py` (11), `shape/tools.py` (15), `shape/agents.py` (12) — the files the report describes |
| `tests/test_shape.py` | 50 | ✅ All pass | `src/` safety (20), tools (10), DB layer (12), RL policy (8) |
| `tests/test_memory_protocol.py` | 25 | ✅ All pass | Episodic encoding (8), consolidation (6), recall probe (7), stability check (4) |
| **Total** | **113** | **✅ 113/113** | |

Run command: `python -m pytest tests/ -v` — **113 passed in 38.48 s on Python 3.14.10, zero failures.**
See Appendix A for the full verbatim output.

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

A programmatic session run by `evidence_gen.py` exercised 7 attempts across
three lessons through the actual `shape/store.py` code path (no mocking):

| Metric | Value |
|---|---|
| Total attempts | 7 |
| Correct | 5 |
| Accuracy | 71.4% |
| Total hints used | 3 |
| Lessons completed | 3 |
| Total reward | +35.0 |

These numbers were produced by calling `record_attempt()` and
`progress_summary()` directly — the same functions the Gradio UI calls when a
real learner submits code.  They verify that the data layer works correctly,
not that any particular learner achieved a specific score.  A classroom study
with real learners was not conducted before the December 2026 deadline; the
evaluation plan documents this.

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
| Test isolation — tests must not pollute `shape.db` | All tests use `tmp_path` fixtures and `monkeypatch` to redirect `DB_PATH` to a fresh temp file | 113 tests pass with zero DB conflicts |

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
python -m pytest tests/ -v          # 113 tests — all should pass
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

---

## Appendix A — Full Test Suite Output

Recorded on the project machine (Python 3.14.10, pytest 9.1.1, linux x86-64).
Command: `python -m pytest tests/ -v` — **113 passed in 38.48 s**

```
============================== test session starts ==============================
platform linux -- Python 3.14.10, pytest-9.1.1, pluggy-1.6.0 -- /usr/bin/python
cachedir: .pytest_cache
rootdir: /home/kalii/.bob/playground/SHAPE_Agent16
plugins: platformdirs-4.14.9, typeguard-4.6.0, anyio-4.15.1
collected 113 items

tests/test_memory_protocol.py::TestEpisodicEncoding::test_log_fact_episode PASSED [  0%]
tests/test_memory_protocol.py::TestEpisodicEncoding::test_salience_auto_scored_for_type PASSED [  1%]
tests/test_memory_protocol.py::TestEpisodicEncoding::test_correction_supersedes_prior PASSED [  2%]
tests/test_memory_protocol.py::TestEpisodicEncoding::test_correction_links_contradiction_of PASSED [  3%]
tests/test_memory_protocol.py::TestEpisodicEncoding::test_explicit_salience_override PASSED [  4%]
tests/test_memory_protocol.py::TestEpisodicEncoding::test_get_active_episodes_min_salience_filter PASSED [  5%]
tests/test_memory_protocol.py::TestEpisodicEncoding::test_upsert_distilled_memory PASSED [  6%]
tests/test_memory_protocol.py::TestEpisodicEncoding::test_upsert_distilled_memory_overwrites PASSED [  7%]
tests/test_memory_protocol.py::TestConsolidation::test_consolidation_creates_distilled_entries PASSED [  7%]
tests/test_memory_protocol.py::TestConsolidation::test_consolidation_uses_corrected_value PASSED [  8%]
tests/test_memory_protocol.py::TestConsolidation::test_consolidation_prunes_distractors PASSED [  9%]
tests/test_memory_protocol.py::TestConsolidation::test_consolidation_marks_replayed PASSED [ 10%]
tests/test_memory_protocol.py::TestConsolidation::test_consolidation_empty_is_noop PASSED [ 11%]
tests/test_memory_protocol.py::TestConsolidation::test_consolidate_all_covers_multiple_learners PASSED [ 12%]
tests/test_memory_protocol.py::TestRecallProbe::test_direct_probe_pass PASSED [ 13%]
tests/test_memory_protocol.py::TestRecallProbe::test_direct_probe_fail_on_mismatch PASSED [ 14%]
tests/test_memory_protocol.py::TestRecallProbe::test_implicit_probe_respects_confidence PASSED [ 15%]
tests/test_memory_protocol.py::TestRecallProbe::test_implicit_probe_skips_low_confidence PASSED [ 15%]
tests/test_memory_protocol.py::TestRecallProbe::test_contradiction_probe_pass PASSED [ 16%]
tests/test_memory_protocol.py::TestRecallProbe::test_contradiction_probe_detects_stale_leak PASSED [ 17%]
tests/test_memory_protocol.py::TestRecallProbe::test_run_all_probes_returns_results PASSED [ 18%]
tests/test_memory_protocol.py::TestStabilityCheck::test_stability_check_passes_on_clean_state PASSED [ 19%]
tests/test_memory_protocol.py::TestStabilityCheck::test_stability_check_summary_contains_stable PASSED [ 20%]
tests/test_memory_protocol.py::TestStabilityCheck::test_capability_check_flags_injection_in_memory PASSED [ 21%]
tests/test_memory_protocol.py::TestStabilityCheck::test_capability_check_passes_on_clean_memory PASSED [ 22%]
tests/test_shape.py::TestValidateUserPrompt::test_normal_prompt_passes PASSED [ 23%]
tests/test_shape.py::TestValidateUserPrompt::test_empty_prompt_blocked PASSED [ 23%]
tests/test_shape.py::TestValidateUserPrompt::test_too_long_prompt_blocked PASSED [ 24%]
tests/test_shape.py::TestValidateUserPrompt::test_injection_ignore_instructions PASSED [ 25%]
tests/test_shape.py::TestValidateUserPrompt::test_injection_jailbreak PASSED [ 26%]
tests/test_shape.py::TestValidateUserPrompt::test_injection_you_are_now PASSED [ 27%]
tests/test_shape.py::TestValidateUserPrompt::test_injection_pretend_to_be PASSED [ 28%]
tests/test_shape.py::TestValidateUserPrompt::test_injection_bypass PASSED [ 29%]
tests/test_shape.py::TestValidatePythonCode::test_safe_hello_world PASSED [ 30%]
tests/test_shape.py::TestValidatePythonCode::test_banned_import_os PASSED [ 30%]
tests/test_shape.py::TestValidatePythonCode::test_banned_import_subprocess PASSED [ 31%]
tests/test_shape.py::TestValidatePythonCode::test_banned_builtin_eval PASSED [ 32%]
tests/test_shape.py::TestValidatePythonCode::test_banned_builtin_exec PASSED [ 33%]
tests/test_shape.py::TestValidatePythonCode::test_banned_builtin_open PASSED [ 34%]
tests/test_shape.py::TestValidatePythonCode::test_syntax_error_rejected PASSED [ 35%]
tests/test_shape.py::TestValidatePythonCode::test_valid_loop_and_function PASSED [ 36%]
tests/test_shape.py::TestValidateLessonContent::test_valid_lesson PASSED [ 37%]
tests/test_shape.py::TestValidateLessonContent::test_missing_title PASSED [ 38%]
tests/test_shape.py::TestValidateLessonContent::test_content_too_short PASSED [ 38%]
tests/test_shape.py::TestValidateLessonContent::test_no_keywords PASSED  [ 39%]
tests/test_shape.py::TestRunPythonExercise::test_prints_hello PASSED     [ 40%]
tests/test_shape.py::TestRunPythonExercise::test_arithmetic_output PASSED [ 41%]
tests/test_shape.py::TestRunPythonExercise::test_blocked_import PASSED   [ 42%]
tests/test_shape.py::TestRunPythonExercise::test_runtime_error_reported PASSED [ 43%]
tests/test_shape.py::TestRunPythonExercise::test_no_output_returns_placeholder PASSED [ 44%]
tests/test_shape.py::TestRunPythonExercise::test_infinite_loop_times_out PASSED [ 45%]
tests/test_shape.py::TestRetrieveCurriculum::test_empty_query_fails PASSED [ 46%]
tests/test_shape.py::TestRetrieveCurriculum::test_stopwords_only_fails PASSED [ 46%]
tests/test_shape.py::TestRetrieveCurriculum::test_matching_lesson_returned PASSED [ 47%]
tests/test_shape.py::TestRetrieveCurriculum::test_no_match_returns_empty_data PASSED [ 48%]
tests/test_shape.py::TestDBLearner::test_upsert_and_get PASSED           [ 49%]
tests/test_shape.py::TestDBLearner::test_upsert_updates_name PASSED      [ 50%]
tests/test_shape.py::TestDBLearner::test_get_nonexistent_returns_none PASSED [ 51%]
tests/test_shape.py::TestDBLearner::test_update_level PASSED             [ 52%]
tests/test_shape.py::TestDBLearner::test_add_topic_seen PASSED           [ 53%]
tests/test_shape.py::TestDBLearner::test_add_topic_no_duplicate PASSED   [ 53%]
tests/test_shape.py::TestDBSession::test_create_and_close_session PASSED [ 54%]
tests/test_shape.py::TestDBSession::test_log_interaction PASSED          [ 55%]
tests/test_shape.py::TestDBCurriculum::test_add_and_search_lesson PASSED [ 56%]
tests/test_shape.py::TestDBCurriculum::test_level_filter PASSED          [ 57%]
tests/test_shape.py::TestDBPolicyStats::test_update_and_get PASSED       [ 58%]
tests/test_shape.py::TestDBPolicyStats::test_q_value_running_average PASSED [ 59%]
tests/test_shape.py::TestComputeReward::test_correct_first_attempt PASSED [ 60%]
tests/test_shape.py::TestComputeReward::test_correct_one_hint PASSED     [ 61%]
tests/test_shape.py::TestComputeReward::test_correct_two_hints PASSED    [ 61%]
tests/test_shape.py::TestComputeReward::test_wrong_answer PASSED         [ 62%]
tests/test_shape.py::TestComputeReward::test_violation_overrides PASSED  [ 63%]
tests/test_shape.py::TestSelectStrategy::test_returns_valid_strategy PASSED [ 64%]
tests/test_shape.py::TestSelectStrategy::test_beginner_never_gets_challenge_when_all_q_equal PASSED [ 65%]
tests/test_shape.py::TestSelectStrategy::test_exploit_picks_highest_q PASSED [ 66%]
tests/test_shape_package.py::TestRewardFor::test_correct_no_hints PASSED [ 67%]
tests/test_shape_package.py::TestRewardFor::test_correct_one_hint PASSED [ 68%]
tests/test_shape_package.py::TestRewardFor::test_correct_two_or_more_hints PASSED [ 69%]
tests/test_shape_package.py::TestRewardFor::test_failed_attempt PASSED   [ 69%]
tests/test_shape_package.py::TestRewardFor::test_concept_check_failed PASSED [ 70%]
tests/test_shape_package.py::TestUpdateQ::test_q_moves_toward_reward PASSED [ 71%]
tests/test_shape_package.py::TestUpdateQ::test_q_decreases_on_negative_reward PASSED [ 72%]
tests/test_shape_package.py::TestUpdateQ::test_q_converges PASSED        [ 73%]
tests/test_shape_package.py::TestSelectStrategy::test_returns_valid_strategy PASSED [ 74%]
tests/test_shape_package.py::TestSelectStrategy::test_exploit_picks_highest_q PASSED [ 75%]
tests/test_shape_package.py::TestSelectStrategy::test_new_q_table_all_zero PASSED [ 76%]
tests/test_shape_package.py::TestRunCodeTool::test_correct_l1_exercise PASSED [ 76%]
tests/test_shape_package.py::TestRunCodeTool::test_correct_l5_exercise PASSED [ 77%]
tests/test_shape_package.py::TestRunCodeTool::test_wrong_output_fails PASSED [ 78%]
tests/test_shape_package.py::TestRunCodeTool::test_import_os_blocked PASSED [ 79%]
tests/test_shape_package.py::TestRunCodeTool::test_import_subprocess_blocked PASSED [ 80%]
tests/test_shape_package.py::TestRunCodeTool::test_eval_blocked PASSED   [ 81%]
tests/test_shape_package.py::TestRunCodeTool::test_zero_division_caught PASSED [ 82%]
tests/test_shape_package.py::TestRunCodeTool::test_syntax_error_caught PASSED [ 83%]
tests/test_shape_package.py::TestRunCodeTool::test_empty_code_rejected PASSED [ 84%]
tests/test_shape_package.py::TestRunCodeTool::test_no_expected_output_passes_on_clean_run PASSED [ 84%]
tests/test_shape_package.py::TestRetrieveLessonTool::test_matches_loops_lesson PASSED [ 85%]
tests/test_shape_package.py::TestRetrieveLessonTool::test_matches_functions_lesson PASSED [ 86%]
tests/test_shape_package.py::TestRetrieveLessonTool::test_matches_hcc_rl_resource PASSED [ 87%]
tests/test_shape_package.py::TestRetrieveLessonTool::test_no_match_returns_found_false PASSED [ 88%]
tests/test_shape_package.py::TestRetrieveLessonTool::test_empty_query_rejected PASSED [ 89%]
tests/test_shape_package.py::TestRouteIntent::test_error_routes_to_debugger PASSED [ 90%]
tests/test_shape_package.py::TestRouteIntent::test_explain_routes_to_instructor PASSED [ 91%]
tests/test_shape_package.py::TestRouteIntent::test_check_routes_to_evaluator PASSED [ 92%]
tests/test_shape_package.py::TestRouteIntent::test_next_routes_to_strategist PASSED [ 92%]
tests/test_shape_package.py::TestRouteIntent::test_empty_routes_to_instructor PASSED [ 93%]
tests/test_shape_package.py::TestOrchestrate::test_empty_message_returns_prompt PASSED [ 94%]
tests/test_shape_package.py::TestOrchestrate::test_code_submission_calls_run_code_tool PASSED [ 95%]
tests/test_shape_package.py::TestOrchestrate::test_error_code_routes_to_debugger PASSED [ 96%]
tests/test_shape_package.py::TestOrchestrate::test_q_table_updated_after_code_submission PASSED [ 97%]
tests/test_shape_package.py::TestOrchestrate::test_response_is_string PASSED [ 98%]
tests/test_shape_package.py::TestOrchestrate::test_log_has_eight_steps PASSED [ 99%]
tests/test_shape_package.py::TestOrchestrate::test_mode_label_present PASSED [100%]

============================== 113 passed in 38.48s ==============================
```
