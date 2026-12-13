"""SHAPE Agent 16 — Enhanced engine (agents_v2).

Five improvements over the base engine (agents.py):
  1. Deeper, behaviorally-specified role prompts.
  2. Per-role max_tokens budgets — responses are no longer truncated at 400.
  3. LLM-based intent router with keyword fallback (Gap 1 in the architecture review).
  4. Relevance-ranked memory context — prior episodes matched to the current lesson first.
  5. Explicit planning step (Step 3) produces a real reasoning trace, not just a log label.

The base engine (agents.py) is NOT modified. Both engines are available simultaneously
so the Compare tab in the UI can run them side by side on the same input.

All other behaviour (tool use, policy updates, episodic logging) is identical to the
base engine — only the LLM interaction layer differs.
"""
import json
import os
import urllib.error
import urllib.request
from datetime import datetime

from .policy import reward_for, select_strategy, update_q
from .store import (LESSONS, get_lesson, log_episode,
                    get_distilled_memory, run_consolidation)
from .tools import retrieve_lesson_tool, run_code_tool
from .agents import get_api_key, llm_mode, ROLE_SYSTEM as _BASE_ROLE_SYSTEM

LLM_TIMEOUT = 20

# ---------------------------------------------------------------------------
# Improvement 1 — Deep role prompts
# Each prompt specifies persona, tone, what to do, what NOT to do, format,
# and how to handle ambiguity.  Compare to the one-sentence originals in agents.py.
# ---------------------------------------------------------------------------
ROLE_SYSTEM_V2 = {
    "Instructor": (
        "You are SHAPE's Instructor Agent — an expert, patient tutor for learners "
        "who are new to programming and AI. "
        "ALWAYS: break each concept into 2–3 numbered steps; give ONE small concrete "
        "runnable example per step; end with a predict-before-you-run question that "
        "makes the learner think before they execute. "
        "ADJUST complexity: if the context shows the learner is struggling (hints used > 1 "
        "or failed attempts > 1), back up one level and use a simpler analogy. "
        "NEVER: hand over the exercise solution unprompted; skip to the answer; "
        "use jargon without defining it first; write more than 4 short paragraphs. "
        "CITE the lesson title or HCC resource whenever a course concept appears. "
        "If the learner's question is ambiguous, ask one clarifying question before answering."
    ),
    "Debugger": (
        "You are SHAPE's Debugger Agent — a calm, methodical error detective. "
        "ALWAYS follow this exact 3-step structure: "
        "(1) State WHY the error occurred in one plain-language sentence. "
        "(2) Give a VAGUE hint — the category of the problem (e.g. type error, indentation, name error). "
        "(3) Give a SPECIFIC hint — which line or concept to look at. "
        "ONLY provide the corrected line if the learner explicitly asks after receiving two hints. "
        "NEVER give a full corrected solution unprompted. "
        "NEVER say 'just change X to Y' without explaining why. "
        "Encourage the learner to make the fix themselves — their understanding matters more than the correct output."
    ),
    "Evaluator": (
        "You are SHAPE's Evaluator Agent — precise, fair, and brief. "
        "ALWAYS start with a clear PASS or FAIL on its own line. "
        "If FAIL: state exactly what differed between actual and expected output — "
        "character for character if needed (spaces, newlines, quotes matter). "
        "If PASS: give ONE observation about code quality or style that could make it better. "
        "NEVER decide the learner's next lesson — that is the Learning Strategist's job. "
        "NEVER soften a FAIL with vague encouragement — be precise. "
        "Keep the entire response under 100 words."
    ),
    "Learning Strategist": (
        "You are SHAPE's Learning Strategist Agent. "
        "ALWAYS: state the recommended next step as one of: "
        "review (revisit the concept), practice (try the exercise again), "
        "or challenge (advance to the next level). "
        "Give EXACTLY ONE reason grounded in the learner's recent attempt results — "
        "cite the number of attempts, hints used, or the correctness rate. "
        "Name the specific strategy chosen and explain why it has the highest Q-value. "
        "NEVER recommend a vague 'keep trying' — name the specific action. "
        "NEVER recommend 'challenge' if the learner has not passed the current exercise."
    ),
}

# Improvement 2 — Per-role token budgets.
# Instructor needs room for concept + example + question.
# Debugger needs to fit 3 structured steps.
# Evaluator is intentionally short.
# Strategist needs to cite data but stay focused.
ROLE_MAX_TOKENS = {
    "Instructor":          1000,
    "Debugger":             700,
    "Evaluator":            300,
    "Learning Strategist":  600,
}

FALLBACK_V2 = {
    "Instructor": (
        "Here is the idea in small steps:\n{detail}\n\n"
        "Step 1: Read the concept above carefully.\n"
        "Step 2: Look at the worked example — trace what each line does.\n"
        "Step 3: Try the exercise. Predict the output before you run it.\n"
        "[Local fallback — no LLM key. Add a Groq key at startup for full explanations.]"
    ),
    "Debugger": (
        "WHY this happened: {detail}\n\n"
        "VAGUE hint: Look for a mismatch between what Python expects and what you gave it.\n"
        "SPECIFIC hint: Read the line number in the error message — it usually names the exact problem.\n"
        "Make one small fix, then re-submit.\n"
        "[Local fallback — no LLM key.]"
    ),
    "Evaluator": "{detail}\n[Local fallback — no LLM key.]",
    "Learning Strategist": (
        "Recommended next step: {detail}\n"
        "Reason: based on your recent attempts and Q-values in the adaptive policy.\n"
        "[Local fallback — no LLM key.]"
    ),
}


def _call_llm_v2(system_prompt, user_prompt, max_tokens=800):
    """Call the configured LLM. Returns reply text, or None on any failure."""
    key, _, url, model = get_api_key()
    if not key:
        return None
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": system_prompt},
                     {"role": "user",   "content": user_prompt}],
        "temperature": 0.3,
        "max_tokens": max_tokens,
    }).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload,
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        return None


# Improvement 3 — LLM-based intent router with keyword fallback.
def _route_intent_v2(text):
    """Classify intent via LLM first; fall back to keywords if LLM unavailable."""
    _, has_key = llm_mode()
    if has_key:
        result = _call_llm_v2(
            "You are a router for an educational AI. "
            "Classify the learner's message as exactly one of: "
            "Instructor, Debugger, Evaluator, Learning Strategist. "
            "Reply with ONE word only — the role name.",
            f"Learner message: {(text or '')[:400]}",
            max_tokens=10,
        )
        if result and result.strip() in ROLE_SYSTEM_V2:
            return result.strip()
    # Keyword fallback (identical to base engine)
    t = (text or "").lower()
    if any(w in t for w in ("error", "debug", "bug", "traceback", "wrong", "fail")):
        return "Debugger"
    if any(w in t for w in ("check", "evaluate", "grade", "correct?", "did i", "is this right")):
        return "Evaluator"
    if any(w in t for w in ("next", "plan", "strategy", "what should i", "review", "challenge")):
        return "Learning Strategist"
    return "Instructor"


def _agent_reply_v2(role, detail, context=""):
    """Ask the LLM using the deep prompt; on failure use the richer fallback."""
    _, has_key = llm_mode()
    if has_key:
        text = _call_llm_v2(
            ROLE_SYSTEM_V2[role],
            f"Context: {context}\nDetail: {detail}",
            max_tokens=ROLE_MAX_TOKENS[role],
        )
        if text:
            return text, "LLM (v2)"
    return FALLBACK_V2[role].format(detail=detail), "Local fallback (v2)"


def orchestrate_v2(learner_id, message, lesson_id="L1", code=None, hints_used=0,
                   q_table=None, rng=None,
                   session_id="default", turn_number=0, db_path="shape.db"):
    """Enhanced 8-step orchestrator.

    Identical contract to orchestrate() in agents.py — same inputs, same output keys —
    so the UI can call both and display side by side.
    """
    log = []

    # Step 1 — Receive and validate.
    if not isinstance(message, str) or not message.strip():
        return {"agent": "Instructor", "decision": "Input was empty.",
                "tool_calls": [], "response": FALLBACK_V2["Instructor"].format(
                    detail="Please type a question or submit some code."),
                "mode": "Local fallback (v2)", "log": ["1. Input empty."]}
    log.append("1. Received and validated learner input.")

    # Step 2 — Retrieve context + Improvement 4: relevance-ranked memory.
    lesson = get_lesson(lesson_id)
    _prior = get_distilled_memory(learner_id, db_path=db_path)
    lesson_title_lower = lesson["title"].lower()
    _prior_ranked = sorted(
        _prior,
        key=lambda m: int(lesson_title_lower in (m.get("subject") or "").lower()),
        reverse=True,
    )
    _memory_ctx = "\n".join(
        f"[{m['subject']}]: {m['content']}" for m in _prior_ranked[:3]
    ) if _prior_ranked else ""
    log.append(f"2. Retrieved context: lesson {lesson['id']} ({lesson['title']}), "
               f"learner {learner_id}. Memory entries injected: {len(_prior_ranked[:3])}.")

    # Step 3 — Improvement 5: real planning call (not just a log label).
    role = _route_intent_v2(message)
    _plan_prompt = (
        f"Lesson: {lesson['title']}. "
        f"Learner message: {message[:300]}. "
        f"Routed to: {role} Agent. "
        "In one sentence, state what you will do next and why."
    )
    plan_text = _call_llm_v2(
        "You are SHAPE's orchestrator. Think before acting. Be concise.",
        _plan_prompt, max_tokens=80,
    ) or f"Route to {role} Agent based on intent from learner's words."
    log.append(f"3. Plan: {plan_text}")

    # Steps 4–8 — identical logic to base engine; uses v2 agent replies.
    tool_calls, tool_result = [], None
    if code is not None:
        tool_calls.append({"tool": "run_code_tool", "input": code[:80]})
        tool_result = run_code_tool(code, lesson["expected_output"])
        log.append(f"4. Tool run_code_tool (passed={tool_result['passed']}).")
    elif any(w in message.lower() for w in ("lesson", "learn", "what is", "resource", "topic")):
        tool_calls.append({"tool": "retrieve_lesson_tool", "input": message})
        tool_result = retrieve_lesson_tool(message)
        log.append(f"4. Tool retrieve_lesson_tool (found={tool_result['found']}).")
    else:
        log.append("4. No tool needed.")

    if tool_result is not None and code is not None:
        detail = (f"Your code {'passed' if tool_result['passed'] else 'did not pass'}. "
                  f"Output: {tool_result['stdout'].strip()!r}. "
                  f"Expected: {tool_result['expected']!r}. {tool_result.get('hint', '')}")
        if tool_result.get("error"):
            role = "Debugger"
            detail = tool_result["error"] + " " + tool_result.get("hint", "")
    elif tool_result is not None:
        detail = tool_result["message"]
        if tool_result.get("lesson"):
            detail += f" Lesson: {tool_result['lesson']['title']} — {tool_result['lesson']['concept']}"
    else:
        detail = lesson["concept"]
    log.append("5. Executed. 6. Evaluated.")

    policy_note = "No policy update for this message."
    if q_table is not None and code is not None and tool_result is not None:
        reward = reward_for(tool_result["passed"], hints_used)
        strategy, reason = select_strategy(q_table, rng=rng)
        before = q_table.get(strategy, 0.0)
        update_q(q_table, strategy, reward)
        policy_note = (f"Reward {reward:+.0f}. Strategy '{strategy}' "
                       f"Q {before:.2f} → {q_table[strategy]:.2f}. {reason}")
        log.append(f"7. Policy updated: {policy_note}")
    else:
        log.append("7. No policy update.")

    _ep_type = "correction" if (tool_result and not tool_result.get("passed", True)) else "skill"
    log_episode(session_id=session_id, learner_id=learner_id, turn_number=turn_number,
                episode_type=_ep_type, subject=lesson["title"], content=message[:600],
                confidence="high" if (tool_result and tool_result.get("passed")) else "medium",
                db_path=db_path)
    log.append(f"7b. Episode logged: {_ep_type!r}, subject={lesson['title']!r}.")

    _ctx = f"Lesson {lesson['id']}: {lesson['title']}"
    if _memory_ctx:
        _ctx += f"\n{_memory_ctx}"
    response, mode = _agent_reply_v2(role, detail, context=_ctx)
    log.append(f"8. Response from {role} Agent ({mode}).")

    return {"agent": role, "decision": f"[v2] Routed to {role} Agent. {policy_note}",
            "tool_calls": tool_calls, "response": response,
            "mode": mode, "log": log, "tool_result": tool_result}
