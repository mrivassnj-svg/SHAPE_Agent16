"""SHAPE — Gradio interface (learner-first layout).

Learner tabs:  1. Learn   2. My Progress   3. Assessment
Dev/Instructor panel: collapsed Accordion at the bottom with
  Agent Workspace, Adaptive Policy, Team Workspace, Export Center.

Branding: SHAPE (base) powered by Agent 16 extension.
"""
import csv
import io
import json
import os
import random
import uuid

import gradio as gr
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from .agents import (agent_reply, generate_report_draft, handle_device_message,
                     llm_mode, orchestrate, team_evidence_summary)
from .agents_v2 import orchestrate_v2
from .policy import (STRATEGIES, new_q_table, q_table_rows, reward_for,
                     select_strategy, update_q)
from .store import (ASSESSMENT, CATEGORIES, CONTRIBUTION_FIELDS, COURSES,
                    COURSE_CHOICES, LEVELS, LESSONS,
                    MEMBER_NAMES, PATHWAY, RESOURCES, get_attempts,
                    get_contributions, get_course, get_lesson,
                    get_lessons_for_course, init_db, load_policy,
                    progress_summary, record_attempt, save_contribution,
                    save_policy)
from .tools import retrieve_lesson_tool, run_code_tool

DB = "shape.db"


def _lesson_choices():
    return [(f"{l['id']} — {l['title']}", l["id"]) for l in LESSONS]


def _progress_figure(learner_id):
    attempts = get_attempts(DB, learner_id)
    fig, ax = plt.subplots(figsize=(6, 3))
    if not attempts:
        ax.text(0.5, 0.5, "No attempts yet — submit code in the Learn tab.",
                ha="center", va="center")
        ax.set_title("Your progress")
    else:
        xs = list(range(1, len(attempts) + 1))
        ax.plot(xs, [a["passed"] for a in attempts], marker="o", label="Correct (1=yes)")
        ax.plot(xs, [a["hints_used"] for a in attempts], marker="s", label="Hints used")
        ax.set_xlabel("Attempt")
        ax.set_ylabel("Count")
        ax.set_title(f"Progress — {learner_id} ({len(attempts)} attempts)")
        ax.set_ylim(-0.2, max(2, max(a["hints_used"] for a in attempts) + 1))
        ax.legend(fontsize=8)
        ax.grid(True, alpha=0.3)
    fig.tight_layout()
    return fig


def _synthetic_figure():
    """SYNTHETIC DEMO ONLY — never real student results."""
    fig, ax = plt.subplots(figsize=(6, 3))
    groups = ["Fixed instruction", "Adaptive SHAPE"]
    pre = [52, 53]
    post = [61, 74]
    x = range(len(groups))
    ax.bar([i - 0.2 for i in x], pre, 0.4, label="Pre-test (synthetic)")
    ax.bar([i + 0.2 for i in x], post, 0.4, label="Post-test (synthetic)")
    ax.set_xticks(list(x))
    ax.set_xticklabels(groups)
    ax.set_ylabel("Mean score (%)")
    ax.set_title("SYNTHETIC DEMO ONLY — fixed vs adaptive (made-up data)")
    ax.set_ylim(0, 100)
    ax.legend(fontsize=8)
    fig.tight_layout()
    return fig


def _attempts_df(learner_id):
    rows = get_attempts(DB, learner_id)
    if not rows:
        return pd.DataFrame(columns=["lesson", "passed", "hints", "reward", "strategy"])
    return pd.DataFrame([{"lesson": r["lesson_id"], "passed": r["passed"],
                          "hints": r["hints_used"], "reward": r["reward"],
                          "strategy": r["strategy"]} for r in rows])


def _contrib_df():
    rows = get_contributions(DB)
    if not rows:
        return pd.DataFrame(columns=CONTRIBUTION_FIELDS)
    return pd.DataFrame([{k: r.get(k, "") for k in CONTRIBUTION_FIELDS} for r in rows])


def _splash_html(mode_text: str) -> str:
    """Build the animated in-app banner HTML.
    Uses splash.png from assets/ if it exists, otherwise a CSS gradient."""
    import base64, pathlib
    splash_path = pathlib.Path(__file__).parent.parent / "assets" / "splash.png"
    if splash_path.exists():
        data = base64.b64encode(splash_path.read_bytes()).decode()
        bg_style = (f"background-image: url('data:image/png;base64,{data}');"
                    "background-size: cover; background-position: center;")
    else:
        bg_style = "background: linear-gradient(135deg, #0f172a 0%, #1e3a5f 60%, #2d1b69 100%);"

    return f"""
<style>
@keyframes shape-drop {{
  0%   {{ opacity:0; transform:translateY(-22px) scale(0.97); }}
  65%  {{ opacity:1; transform:translateY(3px)  scale(1.01); }}
  100% {{ opacity:1; transform:translateY(0)    scale(1);    }}
}}
@keyframes shape-fadein {{
  from {{ opacity:0; }} to {{ opacity:1; }}
}}
#shape-banner {{
  {bg_style}
  border-radius: 12px;
  padding: 32px 32px 24px;
  margin-bottom: 10px;
  animation: shape-drop 0.75s cubic-bezier(.22,.68,0,1.2) forwards;
  position: relative;
  overflow: hidden;
}}
#shape-banner::after {{
  content: '';
  position: absolute; inset: 0;
  background: linear-gradient(to bottom,
    rgba(0,0,0,0.0) 0%, rgba(0,0,0,0.65) 100%);
  border-radius: 12px;
  pointer-events: none;
}}
#shape-inner {{
  position: relative; z-index: 1;
}}
#shape-banner h1 {{
  font-family: -apple-system,"Segoe UI",system-ui,sans-serif;
  font-size: 2rem; font-weight: 800;
  letter-spacing: 0.08em; margin: 0 0 4px;
  background: linear-gradient(90deg,#60a5fa,#a78bfa,#34d399);
  -webkit-background-clip: text; -webkit-text-fill-color: transparent;
  animation: shape-fadein 0.6s ease 0.4s both;
}}
#shape-banner .tagline {{
  color: #e2e8f0; font-size: 0.88rem;
  font-family: -apple-system,"Segoe UI",system-ui,sans-serif;
  margin: 0 0 14px;
  animation: shape-fadein 0.6s ease 0.7s both;
}}
#shape-banner .pills {{
  display:flex; flex-wrap:wrap; gap:6px;
  animation: shape-fadein 0.6s ease 1.0s both;
}}
#shape-banner .pill {{
  background: rgba(255,255,255,0.12);
  border: 1px solid rgba(255,255,255,0.22);
  border-radius: 20px; padding: 3px 11px;
  font-size: 0.72rem; color: #bfdbfe;
  font-family: -apple-system,"Segoe UI",system-ui,sans-serif;
}}
#shape-mode {{
  margin-top: 12px; font-size: 0.75rem; color: #6ee7b7;
  font-family: -apple-system,"Segoe UI",system-ui,sans-serif;
  animation: shape-fadein 0.6s ease 1.4s both;
}}
</style>
<div id="shape-banner">
  <div id="shape-inner">
    <h1>&#9670; SHAPE</h1>
    <p class="tagline">Student-centered Handheld Architecture for Programming Education</p>
    <div class="pills">
      <span class="pill">SHAPE Core engine</span>
      <span class="pill">Agent 16 extension</span>
      <span class="pill">ITAI2376 / 14562</span>
      <span class="pill">Houston Community College</span>
      <span class="pill">Option 4 — Interactive Learning Companion</span>
      <span class="pill">Michael Rivas · Cherluk Sumdin · Olubukola Kukoyi · Taki Eddine Boubekri</span>
    </div>
    <p id="shape-mode">&#9679; {mode_text}</p>
  </div>
</div>
"""


def build_demo():
    init_db(DB)
    q_table = load_policy(DB, new_q_table())
    policy_before = dict(q_table)
    mode_text, _ = llm_mode()

    with gr.Blocks(title="SHAPE") as demo:

        # ── Animated splash banner ────────────────────────────────────────────
        gr.HTML(_splash_html(mode_text))

        # ── Shared state ──────────────────────────────────────────────────────
        hint_state     = gr.State(0)
        pre_state      = gr.State(None)
        session_state  = gr.State("")
        turn_state     = gr.State(0)
        level_state    = gr.State("none")   # current comprehension level id
        course_state   = gr.State("python_basics")  # current course id

        # ══════════════════════════════════════════════════════════════════════
        # LEARNER TABS
        # ══════════════════════════════════════════════════════════════════════
        with gr.Tabs():

            # ── 1. Learn ──────────────────────────────────────────────────────
            with gr.Tab("1. Learn"):

                # ── Step 1: Learner ID + Course picker ────────────────────────
                with gr.Row():
                    learner_id = gr.Textbox(
                        label="Your learner ID (use a code, not your real name — e.g. learner-01)",
                        value="learner-01", scale=2)
                    course_dd = gr.Dropdown(
                        choices=COURSE_CHOICES,
                        value=COURSES[0]["id"],
                        label="Course", scale=1)

                # ── Step 2: Probe — show one example from the course ──────────
                with gr.Group(visible=True) as probe_group:
                    gr.Markdown("---")
                    gr.Markdown("### Before we start — quick check")
                    gr.Markdown(
                        "_Look at this example from the course. Answer honestly "
                        "so SHAPE can pitch the material at the right level for you._")
                    probe_code  = gr.Code(label="Example", language="python",
                                          lines=3, interactive=False)
                    probe_q     = gr.Markdown()
                    probe_radio = gr.Radio(choices=[], label="Your answer")
                    probe_btn   = gr.Button("Set my level →", variant="primary")
                    probe_out   = gr.Markdown(visible=False)

                # ── Step 3: Level badge (shown after probe) ───────────────────
                level_badge = gr.Markdown(visible=False)

                # ── Step 4: Lesson material (hidden until level is set) ───────
                with gr.Group(visible=False) as lesson_group:
                    gr.Markdown("---")
                    with gr.Row():
                        lesson_dd = gr.Dropdown(
                            choices=_lesson_choices(), value="L1",
                            label="Lesson", scale=1)

                    with gr.Row():
                        with gr.Column(scale=1):
                            gr.Markdown("### Concept")
                            concept_box  = gr.Textbox(label="", lines=7, show_label=False)
                            gr.Markdown("### Worked example")
                            example_box  = gr.Code(label="", language="python", lines=8)
                            gr.Markdown("### Exercise")
                            exercise_box = gr.Textbox(label="", lines=4, show_label=False)
                            tweak_box    = gr.Textbox(
                                label="🔧 Tweak challenge", lines=2,
                                interactive=False, visible=False)

                        with gr.Column(scale=1):
                            gr.Markdown("### Your code")
                            code_box = gr.Code(label="", language="python", lines=10)
                            with gr.Row():
                                submit_btn = gr.Button("▶ Submit code", variant="primary")
                                hint_btn   = gr.Button("💡 Get a hint")
                            feedback_box = gr.Textbox(label="Feedback", lines=5)
                            hint_box     = gr.Textbox(label="Hint", lines=2)

                    gr.Markdown("---")
                    gr.Markdown("### Concept check")
                    check_q   = gr.Textbox(label="Question", lines=2, interactive=False)
                    check_a   = gr.Textbox(label="Your answer")
                    check_btn = gr.Button("Check answer")
                    check_out = gr.Textbox(label="Result", lines=2)

                # ── Callbacks ─────────────────────────────────────────────────

                def _level_label(level_id):
                    for lv in LEVELS:
                        if lv["id"] == level_id:
                            return lv["label"]
                    return level_id

                def on_course_change(cid):
                    """When course changes: reload probe, hide lesson material."""
                    course = get_course(cid)
                    choices = course["probe_options"]
                    q_md = f"**{course['probe_question']}**"
                    return (
                        course["probe_example"],  # probe_code
                        q_md,                     # probe_q
                        gr.update(choices=choices, value=None),  # probe_radio
                        gr.update(visible=False),  # probe_out
                        gr.update(visible=False),  # level_badge
                        gr.update(visible=False),  # lesson_group
                        "none",                    # level_state
                        cid,                       # course_state
                    )

                course_dd.change(
                    on_course_change, inputs=[course_dd],
                    outputs=[probe_code, probe_q, probe_radio,
                             probe_out, level_badge, lesson_group,
                             level_state, course_state])

                def on_probe(answer, cid):
                    """Score the probe answer, map to a level, reveal lesson material."""
                    course  = get_course(cid)
                    correct = (answer == course["probe_answer"])

                    # Map probe answer → starting level
                    if answer == "I'm not sure":
                        level_id = "none"
                    elif correct:
                        level_id = "familiar"
                    else:
                        level_id = "some"

                    lv = next(l for l in LEVELS if l["id"] == level_id)

                    result_md = (
                        f"{'✓ Correct!' if correct else '✗ Not quite — but that is fine.'}\n\n"
                        f"**Starting level set to: {lv['label']}**\n\n"
                        f"_{lv['description']}_\n\n"
                        "You can change your level at any time using the dropdown below."
                    )
                    badge_md = (
                        f"**Course:** {course['title']} &nbsp;·&nbsp; "
                        f"**Level:** {lv['label']}"
                    )

                    # Build lesson choices filtered for this course
                    course_lessons = get_lessons_for_course(cid)
                    lesson_choices = [(l["title"], l["id"]) for l in course_lessons]
                    first_lid = course_lessons[0]["id"] if course_lessons else "L1"
                    first     = get_lesson(first_lid)

                    tweak = first.get("tweak", "")
                    return (
                        gr.update(value=result_md, visible=True),   # probe_out
                        gr.update(value=badge_md, visible=True),    # level_badge
                        gr.update(visible=True,                     # lesson_group
                                  elem_id="lesson-group"),
                        gr.update(choices=lesson_choices,           # lesson_dd
                                  value=first_lid),
                        first["concept"],    # concept_box
                        first["example"],    # example_box
                        first["exercise"],   # exercise_box
                        gr.update(value=tweak, visible=bool(tweak)),  # tweak_box
                        first["concept_check_q"],  # check_q
                        "", "", 0,           # feedback, hint, hint_state
                        level_id,            # level_state
                    )

                probe_btn.click(
                    on_probe,
                    inputs=[probe_radio, course_state],
                    outputs=[probe_out, level_badge, lesson_group,
                             lesson_dd, concept_box, example_box,
                             exercise_box, tweak_box, check_q,
                             feedback_box, hint_box, hint_state,
                             level_state])

                def on_lesson(lid):
                    lesson = get_lesson(lid)
                    tweak = lesson.get("tweak", "")
                    return (
                        lesson["concept"], lesson["example"], lesson["exercise"],
                        gr.update(value=tweak, visible=bool(tweak)),
                        lesson["concept_check_q"], "", "", 0,
                    )

                lesson_dd.change(on_lesson, inputs=[lesson_dd],
                                 outputs=[concept_box, example_box, exercise_box,
                                          tweak_box, check_q,
                                          feedback_box, hint_box, hint_state])

                def on_submit(learner, lid, code, hints, sess, turn, level_id):
                    if not sess:
                        sess = uuid.uuid4().hex
                    turn = int(turn or 0) + 1
                    # Pass level as extra context to the orchestrator
                    lv_label = _level_label(level_id)
                    result = orchestrate(
                        learner,
                        f"[level:{lv_label}] check my code",
                        lesson_id=lid,
                        code=code, hints_used=int(hints or 0), q_table=q_table,
                        session_id=sess, turn_number=turn, db_path=DB)
                    tr = result.get("tool_result")
                    reward = reward_for(tr["passed"], int(hints or 0)) if tr else 0.0
                    record_attempt(DB, learner, lid, code,
                                   tr["passed"] if tr else False,
                                   int(hints or 0), reward, result["agent"])
                    save_policy(DB, q_table)
                    passed = tr["passed"] if tr else False
                    text = (
                        f"{'✓ Correct!' if passed else '✗ Not yet correct.'}\n"
                        f"Output:   {tr['stdout'].strip()!r}\n"
                        f"Expected: {tr['expected']!r}\n"
                        f"Reward: {reward:+.0f} · Agent: {result['agent']} · "
                        f"Level: {lv_label}\n\n"
                        f"{result['response']}"
                    )
                    return text, 0, sess, turn

                submit_btn.click(
                    on_submit,
                    inputs=[learner_id, lesson_dd, code_box, hint_state,
                            session_state, turn_state, level_state],
                    outputs=[feedback_box, hint_state, session_state, turn_state])

                def on_hint(lid, hints):
                    lesson = get_lesson(lid)
                    n = int(hints or 0)
                    if n >= len(lesson["hints"]):
                        return "No more hints — try the worked example again.", n
                    return f"Hint {n+1}/{len(lesson['hints'])}: {lesson['hints'][n]}", n + 1

                hint_btn.click(on_hint, inputs=[lesson_dd, hint_state],
                               outputs=[hint_box, hint_state])

                def on_check(lid, answer):
                    lesson = get_lesson(lid)
                    ok = (lesson["concept_check_a"].lower() in (answer or "").lower()
                          or (answer or "").lower() in lesson["concept_check_a"].lower())
                    if ok:
                        return "✓ Correct."
                    return f"Not quite. Expected idea: {lesson['concept_check_a']}"

                check_btn.click(on_check, inputs=[lesson_dd, check_a], outputs=[check_out])

            # ── 2. My Progress ────────────────────────────────────────────────
            with gr.Tab("2. My Progress"):
                prog_learner = gr.Textbox(label="Learner ID", value="learner-01")
                refresh_btn  = gr.Button("Refresh", variant="primary")
                prog_summary = gr.Markdown()
                prog_plot    = gr.Plot(label="Attempts over time")
                prog_df      = gr.Dataframe(label="All attempts", interactive=False)

                def on_refresh(learner):
                    s = progress_summary(DB, learner)
                    md = (
                        f"**Attempts:** {s['attempts']} · "
                        f"**Correct:** {s['correct']} · "
                        f"**Accuracy:** {s['accuracy']}% · "
                        f"**Hints used:** {s['hints']} · "
                        f"**Lessons completed:** {s['lessons_done']} / {len(LESSONS)} · "
                        f"**Total reward:** {s['total_reward']}"
                    )
                    return md, _progress_figure(learner), _attempts_df(learner)

                refresh_btn.click(on_refresh, inputs=[prog_learner],
                                  outputs=[prog_summary, prog_plot, prog_df])

            # ── 3. Assessment ─────────────────────────────────────────────────
            with gr.Tab("3. Assessment"):
                gr.Markdown(
                    "### Pre / post assessment\n\n"
                    "**Step 1** — Take the pre-test *before* you start any lessons.  \n"
                    "**Step 2** — Work through the Learn tab.  \n"
                    "**Step 3** — Return here for the post-test.  \n"
                    "**Step 4** — Generate your personalised exercise notebook.  \n\n"
                    "_A score change is not proof of learning on its own — "
                    "the notebook gives you targeted practice to close the gaps._")

                # ── Questions ─────────────────────────────────────────────────
                assess_inputs = []
                for i, item in enumerate(ASSESSMENT):
                    assess_inputs.append(
                        gr.Radio(choices=item["options"],
                                 label=f"Q{i+1}. {item['q']}"))

                with gr.Row():
                    pre_btn  = gr.Button("Score pre-test",  variant="secondary")
                    post_btn = gr.Button("Score post-test", variant="primary")

                assess_out  = gr.Textbox(label="Score result", lines=3)

                # ── Notebook generation (shown after post-test) ───────────────
                with gr.Group(visible=False) as nb_group:
                    gr.Markdown("---")
                    gr.Markdown(
                        "### 📓 Your personalised exercise notebook\n\n"
                        "SHAPE has analysed your assessment and attempt history.  \n"
                        "Click **Generate** to build a Jupyter notebook targeted at your gaps.  \n"
                        "The notebook works offline — open it in JupyterLab, VS Code, or Colab.")
                    with gr.Row():
                        nb_learner_box = gr.Textbox(label="Learner ID", scale=1,
                                                    interactive=True)
                        nb_level_box   = gr.Textbox(label="Level", scale=1,
                                                    interactive=False)
                    nb_gen_btn  = gr.Button("Generate my exercise notebook ✨",
                                            variant="primary")
                    nb_status   = gr.Markdown(visible=False)
                    nb_download = gr.File(label="Download notebook (.ipynb)",
                                         visible=False)

                # State that carries answers through to notebook gen
                post_answers_state = gr.State([])
                post_score_state   = gr.State(None)

                # ── Callbacks ─────────────────────────────────────────────────

                def on_pre(*answers):
                    score = sum(1 for a, item in zip(answers, ASSESSMENT)
                                if a == item["answer"])
                    result_md = (
                        f"**Pre-test: {score}/5 correct.**  \n"
                        "Return here after finishing the lessons to take the post-test."
                    )
                    return result_md, score

                def on_post(*args):
                    *answers, pre = args
                    score = sum(1 for a, item in zip(answers, ASSESSMENT)
                                if a == item["answer"])
                    if pre is None:
                        result_md = (
                            f"**Post-test: {score}/5 correct.**  \n"
                            "_No pre-test score was recorded in this session — "
                            "run the pre-test first next time for a comparison._"
                        )
                    else:
                        change     = score - int(pre)
                        sign       = "+" if change >= 0 else ""
                        bar_filled = "█" * score
                        bar_empty  = "░" * (5 - score)
                        result_md  = (
                            f"**Post-test: {score}/5**  [{bar_filled}{bar_empty}]  \n"
                            f"Pre-test: {pre}/5 · Change: **{sign}{change}**  \n\n"
                        )
                        if change > 0:
                            result_md += "✓ Score improved — great work."
                        elif change == 0:
                            result_md += "Score unchanged — the notebook will target your gaps."
                        else:
                            result_md += "Score dipped — happens. The notebook will help."

                    return (
                        result_md,          # assess_out
                        pre,                # pre_state (unchanged)
                        list(answers),      # post_answers_state
                        score,              # post_score_state
                        gr.update(visible=True),   # nb_group
                    )

                def on_generate(learner, level_id, pre_sc, post_sc, answers_list):
                    from .notebook_gen import build_notebook
                    from .store import LEVELS
                    lv_label = next(
                        (lv["label"] for lv in LEVELS if lv["id"] == level_id),
                        "Somewhat familiar")
                    try:
                        path = build_notebook(
                            learner_id  = learner,
                            db_path     = DB,
                            pre_score   = pre_sc,
                            post_score  = post_sc,
                            answers     = answers_list or [],
                            level_label = lv_label,
                            output_dir  = ".",
                        )
                        status = (
                            f"✓ Notebook generated: `{path}`  \n"
                            f"Open in JupyterLab, VS Code, or upload to Google Colab."
                        )
                        return (
                            gr.update(value=status, visible=True),
                            gr.update(value=path,   visible=True),
                        )
                    except Exception as e:
                        return (
                            gr.update(value=f"⚠ Error: {e}", visible=True),
                            gr.update(visible=False),
                        )

                pre_btn.click(on_pre,
                              inputs=assess_inputs,
                              outputs=[assess_out, pre_state])

                post_btn.click(on_post,
                               inputs=assess_inputs + [pre_state],
                               outputs=[assess_out, pre_state,
                                        post_answers_state, post_score_state,
                                        nb_group])

                # Sync learner ID and level into the notebook section
                learner_id.change(lambda v: v,
                                  inputs=[learner_id],
                                  outputs=[nb_learner_box])

                nb_gen_btn.click(
                    on_generate,
                    inputs=[nb_learner_box, level_state,
                            pre_state, post_score_state,
                            post_answers_state],
                    outputs=[nb_status, nb_download])

                # Keep level badge in nb_level_box in sync
                level_state.change(
                    lambda lid: next(
                        (lv["label"] for lv in LEVELS if lv["id"] == lid),
                        lid),
                    inputs=[level_state],
                    outputs=[nb_level_box])

            # ── 4. Bootcamp ───────────────────────────────────────────────────
            with gr.Tab("4. Bootcamp 🥾"):
                gr.Markdown(
                    "### Covert syntax training\n\n"
                    "You are NOT writing code here — you are playing scenarios.\n"
                    "Each scenario tricks you into typing valid Python by framing "
                    "it as a real-world situation.\n\n"
                    "_Pick a topic that felt hard, read the story, type your answer, "
                    "and collect the memory hook that makes the syntax stick._")

                with gr.Row():
                    bc_concept_dd = gr.Dropdown(
                        choices=[], label="Topic", scale=1)
                    bc_scenario_idx = gr.State(0)
                    bc_scenarios_state = gr.State([])

                bc_story_box   = gr.Markdown(visible=False)
                bc_hint_md     = gr.Markdown(visible=False)
                bc_answer_box  = gr.Code(
                    label="Your answer (type naturally — no pressure)",
                    language="python", lines=6)
                with gr.Row():
                    bc_submit_btn = gr.Button("Send it ▶", variant="primary")
                    bc_next_btn   = gr.Button("Next scenario →", visible=False)
                bc_feedback_md = gr.Markdown(visible=False)

                # ── Bootcamp callbacks ────────────────────────────────────────

                def _bc_load_concepts():
                    from .bootcamp import BOOTCAMP_CONCEPTS
                    return gr.update(choices=BOOTCAMP_CONCEPTS,
                                     value=BOOTCAMP_CONCEPTS[0] if BOOTCAMP_CONCEPTS else None)

                def on_bc_concept(concept):
                    from .bootcamp import get_scenarios_for_concept
                    scenarios = get_scenarios_for_concept(concept)
                    if not scenarios:
                        return (gr.update(visible=False),  # story
                                gr.update(visible=False),  # hint
                                [], 0)
                    s = scenarios[0]
                    story_md = (
                        f"## 🎭 {s['title']}\n\n"
                        f"**Topic:** {s['concept']}\n\n"
                        f"---\n\n{s['story']}"
                    )
                    return (
                        gr.update(value=story_md, visible=True),   # story
                        gr.update(visible=False),                   # hint (hidden until submit)
                        scenarios, 0,                               # state
                    )

                bc_concept_dd.change(
                    on_bc_concept,
                    inputs=[bc_concept_dd],
                    outputs=[bc_story_box, bc_hint_md,
                             bc_scenarios_state, bc_scenario_idx])

                def on_bc_submit(answer, scenarios, idx):
                    from .bootcamp import evaluate_answer
                    if not scenarios:
                        return (gr.update(value="Pick a topic first.", visible=True),
                                gr.update(visible=False),
                                gr.update(visible=False),
                                scenarios, idx)
                    scenario = scenarios[int(idx)]
                    result   = evaluate_answer(scenario, answer or "")

                    if result.passed:
                        fb = (
                            f"### ✅ Nailed it!\n\n"
                            f"{result.celebration}\n\n"
                            f"**What just happened:**  {result.reveal}\n\n"
                            f"---\n"
                            f"*{result.hint}*"
                        )
                        show_next = int(idx) + 1 < len(scenarios)
                        return (
                            gr.update(value=fb, visible=True),    # feedback
                            gr.update(value=result.hint,
                                      visible=True),              # hint badge
                            gr.update(visible=show_next),         # next btn
                            scenarios, idx,
                        )
                    else:
                        # Failed — show hint, leave scenario open
                        err   = result.error or "Output didn't match."
                        got   = f"`{result.stdout}`" if result.stdout else "_(nothing)_"
                        want  = f"`{scenario.get('expected', '?')}`"
                        fb = (
                            f"### 🔄 Not quite yet\n\n"
                            f"**Got:** {got}  \n"
                            f"**Expected:** {want}  \n\n"
                            f"{err if result.error else ''}\n\n"
                            f"---\n\n{result.hint}"
                        )
                        return (
                            gr.update(value=fb, visible=True),
                            gr.update(value=result.hint, visible=True),
                            gr.update(visible=False),
                            scenarios, idx,
                        )

                bc_submit_btn.click(
                    on_bc_submit,
                    inputs=[bc_answer_box, bc_scenarios_state, bc_scenario_idx],
                    outputs=[bc_feedback_md, bc_hint_md, bc_next_btn,
                             bc_scenarios_state, bc_scenario_idx])

                def on_bc_next(scenarios, idx):
                    next_idx = int(idx) + 1
                    if next_idx >= len(scenarios):
                        return (gr.update(visible=False),
                                gr.update(visible=False),
                                gr.update(visible=False),
                                "", scenarios, next_idx)
                    s = scenarios[next_idx]
                    story_md = (
                        f"## 🎭 {s['title']}\n\n"
                        f"**Topic:** {s['concept']}\n\n"
                        f"---\n\n{s['story']}"
                    )
                    return (
                        gr.update(value=story_md, visible=True),   # story
                        gr.update(visible=False),                   # feedback hidden
                        gr.update(visible=False),                   # next hidden
                        "",                                         # clear answer
                        scenarios, next_idx,
                    )

                bc_next_btn.click(
                    on_bc_next,
                    inputs=[bc_scenarios_state, bc_scenario_idx],
                    outputs=[bc_story_box, bc_feedback_md, bc_next_btn,
                             bc_answer_box, bc_scenarios_state, bc_scenario_idx])

                # Pre-load concept list on demo load (handled via demo.load below)

        # ══════════════════════════════════════════════════════════════════════
        # DEV / INSTRUCTOR PANEL  (collapsed by default)
        # ══════════════════════════════════════════════════════════════════════
        with gr.Accordion("⚙ Instructor / Developer Panel", open=False):
            gr.Markdown(
                "_This panel is for instructors, developers, and graders. "
                "Learners do not need to open it._")

            with gr.Tabs():

                # ── Agent Workspace ───────────────────────────────────────────
                with gr.Tab("Agent Workspace"):
                    gr.Markdown(
                        "Send any message through the full 8-step orchestrator and "
                        "inspect every decision. Useful for debugging and grading.")
                    ws_learner  = gr.Textbox(label="Learner ID", value="learner-01")
                    ws_lesson   = gr.Dropdown(choices=_lesson_choices(), value="L1",
                                              label="Lesson context")
                    ws_msg      = gr.Textbox(
                        label="Message (try: 'explain loops', 'debug my code', "
                              "'what should I do next?')", lines=3)
                    ws_code     = gr.Code(
                        label="Optional code (leave blank for a plain question)",
                        language="python", lines=4)
                    ask_btn     = gr.Button("Run orchestrator", variant="primary")
                    with gr.Row():
                        ws_agent    = gr.Textbox(label="Agent role")
                        ws_mode     = gr.Textbox(label="LLM or fallback?")
                    ws_decision = gr.Textbox(label="Instructional decision", lines=2)
                    ws_tools    = gr.Textbox(label="Tool activity", lines=2)
                    ws_log      = gr.Textbox(label="8-step reasoning log", lines=10)
                    ws_resp     = gr.Textbox(label="Response", lines=5)

                    def on_ask(learner, lid, message, code):
                        code_arg = code if code and code.strip() else None
                        out = orchestrate(learner, message, lesson_id=lid,
                                          code=code_arg, q_table=q_table)
                        tools = ("\n".join(f"{t['tool']}: {t['input']}"
                                           for t in out["tool_calls"])
                                 or "No tool used.")
                        return (out["agent"], out["mode"], out["decision"],
                                tools, "\n".join(out["log"]), out["response"])

                    ask_btn.click(on_ask,
                                  inputs=[ws_learner, ws_lesson, ws_msg, ws_code],
                                  outputs=[ws_agent, ws_mode, ws_decision,
                                           ws_tools, ws_log, ws_resp])

                # ── Adaptive Policy ───────────────────────────────────────────
                with gr.Tab("Adaptive Policy"):
                    gr.Markdown(
                        "A reward increase is **not** proof of learning. "
                        "Learning is measured independently with the Assessment tab.")
                    adapt_refresh   = gr.Button("Refresh policy")
                    adapt_table     = gr.Dataframe(
                        label="Q-table (strategy → Q-value before / now)",
                        headers=["Strategy", "Q before", "Q now"],
                        interactive=False)
                    adapt_strategy  = gr.Textbox(
                        label="Next strategy the policy would select, and why",
                        lines=3)
                    adapt_plot      = gr.Plot(label="Synthetic evaluation (demo data only)")

                    def on_adapt():
                        rows = [[s,
                                 round(float(policy_before.get(s, 0.0)), 3),
                                 round(float(q_table.get(s, 0.0)), 3)]
                                for s in STRATEGIES]
                        choice, reason = select_strategy(q_table, rng=random.Random(0))
                        return (pd.DataFrame(rows, columns=["Strategy", "Q before", "Q now"]),
                                f"Selected: {choice}. {reason}",
                                _synthetic_figure())

                    adapt_refresh.click(on_adapt, inputs=[],
                                        outputs=[adapt_table, adapt_strategy, adapt_plot])

                # ── Team Workspace ────────────────────────────────────────────
                with gr.Tab("Team Workspace"):
                    gr.Markdown(
                        "Record Design, Coding, Testing, and Reflection contributions. "
                        "Full names for Cherluk, Olu, and Taki are editable — not invented here.")
                    with gr.Row():
                        tw_member = gr.Dropdown(choices=MEMBER_NAMES,
                                                label="Member")
                        tw_full   = gr.Textbox(label="Full name (editable)")
                        tw_date   = gr.Textbox(label="Date (YYYY-MM-DD)",
                                               value="2026-11-22")
                    with gr.Row():
                        tw_stream = gr.Textbox(label="Workstream", value="SHAPE")
                        tw_cat    = gr.Dropdown(choices=CATEGORIES, label="Category")
                    tw_task     = gr.Textbox(label="Task completed")
                    tw_contrib  = gr.Textbox(label="Specific contribution", lines=3)
                    with gr.Row():
                        tw_evidence   = gr.Textbox(label="Evidence description", lines=2)
                        tw_link       = gr.Textbox(label="Evidence link / filename")
                    tw_decisions  = gr.Textbox(label="Technical decisions", lines=2)
                    tw_challenges = gr.Textbox(label="Challenges", lines=2)
                    tw_outcome    = gr.Textbox(label="Outcome", lines=2)
                    tw_reflection = gr.Textbox(label="Reflection", lines=3)
                    with gr.Row():
                        tw_save    = gr.Button("Save contribution", variant="primary")
                        tw_refresh = gr.Button("Refresh list")
                    tw_status = gr.Textbox(label="Status", lines=1)
                    tw_df     = gr.Dataframe(label="Contribution log", interactive=False)
                    tw_file   = gr.File(label="Import CSV")
                    tw_import = gr.Button("Import CSV")

                    def on_save(member, full, date_, stream, cat, task, contrib,
                                ev, link, decisions, challenges, outcome, reflection):
                        if not member or not task.strip():
                            return "Member and task are required.", _contrib_df()
                        rec = {"member": member, "full_name": full, "date": date_,
                               "workstream": stream, "category": cat, "task": task,
                               "contribution": contrib, "evidence": ev,
                               "evidence_link": link, "decisions": decisions,
                               "challenges": challenges, "outcome": outcome,
                               "reflection": reflection}
                        save_contribution(DB, rec)
                        return f"Saved: {member} — {task}", _contrib_df()

                    tw_save.click(on_save,
                                  inputs=[tw_member, tw_full, tw_date, tw_stream,
                                          tw_cat, tw_task, tw_contrib, tw_evidence,
                                          tw_link, tw_decisions, tw_challenges,
                                          tw_outcome, tw_reflection],
                                  outputs=[tw_status, tw_df])
                    tw_refresh.click(lambda: _contrib_df(), inputs=[], outputs=[tw_df])

                    def on_import(file):
                        if file is None:
                            return "Choose a CSV file first.", _contrib_df()
                        path = file.name if hasattr(file, "name") else str(file)
                        n = 0
                        with open(path, newline="", encoding="utf-8") as fh:
                            for row in csv.DictReader(fh):
                                rec = {k: (row.get(k, "") or "")
                                       for k in CONTRIBUTION_FIELDS}
                                if rec.get("member") and rec.get("task"):
                                    save_contribution(DB, rec)
                                    n += 1
                        return f"Imported {n} record(s).", _contrib_df()

                    tw_import.click(on_import, inputs=[tw_file],
                                    outputs=[tw_status, tw_df])

                # ── Export Center ─────────────────────────────────────────────
                with gr.Tab("Export Center"):
                    gr.Markdown(
                        "All exports are generated from the actual records in `shape.db`. "
                        "Report drafts flag missing evidence — they never invent work.")
                    with gr.Row():
                        exp_contrib = gr.Button("Export contributions CSV")
                        exp_eval    = gr.Button("Export evaluation CSV")
                        exp_prog    = gr.Button("Export progress CSV")
                    exp_file = gr.File(label="Download")
                    gen_btn  = gr.Button("Generate report drafts + team summary",
                                         variant="primary")
                    gen_out  = gr.Textbox(label="Generated drafts", lines=20)
                    gr.Markdown("#### Hardware mock")
                    hw_msg = gr.Textbox(
                        label="Test device message (JSON)",
                        value='{"device_id":"pi-zero-01","event":"lesson_start",'
                              '"lesson_id":"L1","action":"next",'
                              '"timestamp":"2026-11-22T09:00:00"}',
                        lines=2)
                    hw_btn = gr.Button("Send test message")
                    hw_out = gr.Textbox(label="Result", lines=2)

                    def export_csv(kind):
                        if kind == "contributions":
                            rows  = get_contributions(DB)
                            path  = "SHAPE_contributions.csv"
                            fields = CONTRIBUTION_FIELDS
                        else:
                            rows  = get_attempts(DB)
                            path  = ("SHAPE_evaluation.csv" if kind == "evaluation"
                                     else "SHAPE_progress.csv")
                            fields = ["learner_id", "lesson_id", "passed",
                                      "hints_used", "reward", "strategy"]
                        with open(path, "w", newline="", encoding="utf-8") as fh:
                            w = csv.DictWriter(fh, fieldnames=fields)
                            w.writeheader()
                            for r in rows:
                                w.writerow({k: r.get(k, "") for k in fields})
                        return path

                    exp_contrib.click(lambda: export_csv("contributions"),
                                      inputs=[], outputs=[exp_file])
                    exp_eval.click(lambda: export_csv("evaluation"),
                                   inputs=[], outputs=[exp_file])
                    exp_prog.click(lambda: export_csv("progress"),
                                   inputs=[], outputs=[exp_file])

                    def on_generate():
                        rows  = get_contributions(DB)
                        parts = []
                        for member in MEMBER_NAMES:
                            draft = generate_report_draft(member, rows)
                            fname = f"SHAPE_Report_Draft_{member.replace(' ', '_')}.md"
                            with open(fname, "w", encoding="utf-8") as fh:
                                fh.write(draft)
                            parts.append(draft)
                        summary = team_evidence_summary(rows)
                        with open("SHAPE_Team_Evidence_Summary.md", "w",
                                  encoding="utf-8") as fh:
                            fh.write(summary)
                        parts.append(summary)
                        return "\n\n---\n\n".join(parts)

                    gen_btn.click(on_generate, inputs=[], outputs=[gen_out])

                    def on_hw(msg):
                        try:
                            data = json.loads(msg)
                        except Exception as e:
                            return f"Invalid JSON: {e}"
                        return str(handle_device_message(data))

                    hw_btn.click(on_hw, inputs=[hw_msg], outputs=[hw_out])

                # ── ⚡ SHAPE vs SHAPE+ Compare ────────────────────────────────
                with gr.Tab("⚡ SHAPE vs SHAPE+"):
                    gr.Markdown(
                        "### Side-by-side engine comparison\n\n"
                        "Send the **same message** through both engines at once.\n\n"
                        "- **SHAPE Core** — base engine: keyword router, 400-token cap, "
                        "one-sentence role prompts.\n"
                        "- **SHAPE+** — upgraded engine: LLM router, per-role token budgets "
                        "(up to 1000 tokens), deep behaviorally-specified role prompts, "
                        "relevance-ranked memory context, explicit planning step.\n\n"
                        "_Both run against the same lesson and learner state. "
                        "Differences appear most clearly on natural language questions "
                        "and when an LLM key is active._")
                    with gr.Row():
                        cmp_learner = gr.Textbox(label="Learner ID", value="learner-01", scale=1)
                        cmp_lesson  = gr.Dropdown(choices=_lesson_choices(), value="L1",
                                                  label="Lesson context", scale=1)
                    cmp_msg  = gr.Textbox(
                        label="Message — send it through both engines",
                        placeholder="e.g. 'I got a TypeError in my code' "
                                    "or 'explain what a function returns' "
                                    "or 'what should I do next?'",
                        lines=3)
                    cmp_code = gr.Code(
                        label="Optional code (leave blank for a plain question)",
                        language="python", lines=4)
                    cmp_btn  = gr.Button("⚡ Run both engines", variant="primary")

                    with gr.Row():
                        with gr.Column():
                            gr.Markdown("#### 🔵 SHAPE Core (base engine)")
                            cmp_base_agent    = gr.Textbox(label="Agent role")
                            cmp_base_mode     = gr.Textbox(label="Mode")
                            cmp_base_response = gr.Textbox(label="Response", lines=10)
                            cmp_base_log      = gr.Textbox(label="Reasoning log", lines=8)
                        with gr.Column():
                            gr.Markdown("#### 🟣 SHAPE+ (upgraded engine)")
                            cmp_plus_agent    = gr.Textbox(label="Agent role")
                            cmp_plus_mode     = gr.Textbox(label="Mode")
                            cmp_plus_response = gr.Textbox(label="Response", lines=10)
                            cmp_plus_log      = gr.Textbox(label="Reasoning log", lines=8)

                    def on_compare(learner, lid, message, code):
                        code_arg = code if code and code.strip() else None
                        base = orchestrate(learner, message, lesson_id=lid,
                                           code=code_arg, q_table=q_table, db_path=DB)
                        plus = orchestrate_v2(learner, message, lesson_id=lid,
                                              code=code_arg, q_table=dict(q_table),
                                              db_path=DB)
                        return (
                            base["agent"], base["mode"], base["response"],
                            "\n".join(base["log"]),
                            plus["agent"], plus["mode"], plus["response"],
                            "\n".join(plus["log"]),
                        )

                    cmp_btn.click(
                        on_compare,
                        inputs=[cmp_learner, cmp_lesson, cmp_msg, cmp_code],
                        outputs=[cmp_base_agent, cmp_base_mode, cmp_base_response,
                                 cmp_base_log,
                                 cmp_plus_agent, cmp_plus_mode, cmp_plus_response,
                                 cmp_plus_log])

        # ── Pre-fill the probe + bootcamp concept list on load ────────────────
        def _initial_load():
            from .bootcamp import BOOTCAMP_CONCEPTS
            course = COURSES[0]
            return (
                course["probe_example"],
                f"**{course['probe_question']}**",
                gr.update(choices=course["probe_options"], value=None),
                gr.update(choices=BOOTCAMP_CONCEPTS,
                          value=BOOTCAMP_CONCEPTS[0] if BOOTCAMP_CONCEPTS else None),
            )

        demo.load(
            _initial_load, inputs=[],
            outputs=[probe_code, probe_q, probe_radio, bc_concept_dd])

    return demo
