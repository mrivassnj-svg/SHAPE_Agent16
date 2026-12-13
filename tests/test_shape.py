"""
test_shape.py
-------------
Unit tests for SHAPE Agent 16 — no API key required.

Covers the live shape/ package:
  - shape.tools   : Python exercise runner (run_code_tool), lesson retrieval
  - shape.policy  : reward function, Q-table, strategy selection
  - shape.store   : DB init, record_attempt, get_attempts, progress_summary,
                    save_contribution, get_contributions, load_policy/save_policy
  - shape.agents  : route_intent, orchestrate (local-fallback path)

Group: ITAI2376_14562
Run with:  python -m pytest tests/ -v
"""

import os
import sys
import tempfile
import pathlib

# Make the project root importable without installing the package
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from shape.tools  import run_code_tool, retrieve_lesson_tool, BANNED_NAMES, ALLOWED_IMPORTS
from shape.policy import reward_for, update_q, select_strategy, new_q_table, STRATEGIES
from shape.store  import (init_db, record_attempt, get_attempts,
                           progress_summary, save_contribution, get_contributions,
                           load_policy, save_policy)
from shape.agents import route_intent, orchestrate


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture()
def db(tmp_path):
    """Fresh isolated shape.db for every test that requests it."""
    p = str(tmp_path / "shape_test.db")
    init_db(p)
    return p


# ─────────────────────────────────────────────────────────────────────────────
# shape.tools — run_code_tool
# ─────────────────────────────────────────────────────────────────────────────

class TestRunCodeTool:
    def test_hello_world_passes(self):
        r = run_code_tool('print("hello")')
        assert r["passed"] is True
        assert "hello" in r["stdout"]

    def test_arithmetic_output(self):
        r = run_code_tool("print(2 + 2)")
        assert r["passed"] is True
        assert "4" in r["stdout"]

    def test_expected_output_match(self):
        r = run_code_tool("print('Houston 2026')", expected_output="Houston 2026")
        assert r["passed"] is True

    def test_expected_output_mismatch(self):
        r = run_code_tool("print('wrong')", expected_output="right")
        assert r["passed"] is False
        assert r["hint"] != ""

    def test_no_expected_output_always_passes_if_runs(self):
        r = run_code_tool("x = 1 + 1")
        assert r["passed"] is True

    def test_banned_import_os(self):
        r = run_code_tool("import os")
        assert r["passed"] is False
        assert "os" in r["error"]

    def test_banned_import_subprocess(self):
        r = run_code_tool("import subprocess")
        assert r["passed"] is False

    def test_banned_name_eval(self):
        r = run_code_tool("eval('1+1')")
        assert r["passed"] is False
        assert "eval" in r["error"]

    def test_banned_name_open(self):
        r = run_code_tool("open('/etc/passwd')")
        assert r["passed"] is False

    def test_syntax_error_rejected(self):
        r = run_code_tool("def foo(:\n    pass")
        assert r["passed"] is False
        assert "SyntaxError" in r["error"]

    def test_runtime_error_reported(self):
        r = run_code_tool("x = 1 / 0")
        assert r["passed"] is False
        assert "ZeroDivisionError" in r["error"]

    def test_empty_input_rejected(self):
        r = run_code_tool("")
        assert r["passed"] is False

    def test_too_long_rejected(self):
        r = run_code_tool("x = 1\n" * 1000)
        assert r["passed"] is False

    def test_math_import_allowed(self):
        r = run_code_tool("import math\nprint(math.floor(3.7))")
        assert r["passed"] is True
        assert "3" in r["stdout"]

    def test_random_import_allowed(self):
        r = run_code_tool("import random\nrandom.seed(0)\nprint('ok')")
        assert r["passed"] is True

    def test_banned_names_set_is_complete(self):
        """BANNED_NAMES must include the critical escapes."""
        for name in ("open", "eval", "exec", "__import__", "os", "sys", "subprocess"):
            assert name in BANNED_NAMES

    def test_allowed_imports_is_allowlist(self):
        assert "math"   in ALLOWED_IMPORTS
        assert "random" in ALLOWED_IMPORTS
        assert "os"     not in ALLOWED_IMPORTS


# ─────────────────────────────────────────────────────────────────────────────
# shape.tools — retrieve_lesson_tool
# ─────────────────────────────────────────────────────────────────────────────

class TestRetrieveLessonTool:
    def test_empty_query_fails(self):
        r = retrieve_lesson_tool("")
        assert r["found"] is False

    def test_whitespace_only_fails(self):
        r = retrieve_lesson_tool("   ")
        assert r["found"] is False

    def test_known_topic_returns_lesson(self):
        r = retrieve_lesson_tool("loops")
        assert r["found"] is True
        assert r["lesson"] is not None

    def test_hcc_resource_matched(self):
        r = retrieve_lesson_tool("neural network")
        assert r["found"] is True
        assert len(r["resources"]) >= 1

    def test_unknown_topic_returns_not_found(self):
        r = retrieve_lesson_tool("quantum entanglement banana")
        assert r["found"] is False

    def test_result_has_required_keys(self):
        r = retrieve_lesson_tool("functions")
        assert "found" in r and "lesson" in r and "resources" in r and "message" in r


# ─────────────────────────────────────────────────────────────────────────────
# shape.policy
# ─────────────────────────────────────────────────────────────────────────────

class TestRewardFor:
    def test_correct_no_hints(self):
        assert reward_for(True, 0) == 10.0

    def test_correct_one_hint(self):
        assert reward_for(True, 1) == 7.0

    def test_correct_many_hints(self):
        assert reward_for(True, 3) == 4.0

    def test_failed(self):
        assert reward_for(False, 0) == -3.0

    def test_concept_check_failed(self):
        assert reward_for(True, 0, concept_check_failed=True) == -1.0


class TestQTable:
    def test_new_q_table_has_all_strategies(self):
        qt = new_q_table()
        for s in STRATEGIES:
            assert s in qt
            assert qt[s] == 0.0

    def test_update_q_moves_toward_reward(self):
        qt = new_q_table()
        _, old = update_q(qt, STRATEGIES[0], 10.0)
        assert qt[STRATEGIES[0]] > old

    def test_update_q_negative_reward(self):
        qt = new_q_table()
        update_q(qt, STRATEGIES[0], -3.0)
        assert qt[STRATEGIES[0]] < 0.0

    def test_update_q_returns_new_and_old(self):
        qt = new_q_table()
        new_q, old_q = update_q(qt, STRATEGIES[0], 10.0)
        assert old_q == 0.0
        assert new_q > 0.0


class TestSelectStrategy:
    def test_returns_valid_strategy(self):
        qt = new_q_table()
        for _ in range(20):
            choice, reason = select_strategy(qt)
            assert choice in STRATEGIES
            assert isinstance(reason, str) and len(reason) > 0

    def test_exploits_highest_q_strategy(self):
        import random
        qt = new_q_table()
        qt[STRATEGIES[2]] = 9.0   # give one strategy a big advantage
        # Force exploit by using a seeded RNG that returns > EPSILON
        rng = random.Random(42)
        # Run 50 times; best strategy should dominate
        choices = [select_strategy(qt, rng=rng)[0] for _ in range(50)]
        assert choices.count(STRATEGIES[2]) > 30


# ─────────────────────────────────────────────────────────────────────────────
# shape.store — DB operations
# ─────────────────────────────────────────────────────────────────────────────

class TestRecordAndGetAttempts:
    def test_record_attempt_persists(self, db):
        record_attempt(db, "learner-01", "L1", "print(1)", True, 0, 10.0, "Worked example")
        rows = get_attempts(db, "learner-01")
        assert len(rows) == 1
        assert rows[0]["passed"] == 1

    def test_multiple_attempts(self, db):
        record_attempt(db, "learner-01", "L1", "print(1)", True,  0, 10.0, "Worked example")
        record_attempt(db, "learner-01", "L1", "print(1)", False, 1, -3.0, "Small hint")
        rows = get_attempts(db, "learner-01")
        assert len(rows) == 2

    def test_get_all_attempts_no_filter(self, db):
        record_attempt(db, "learner-01", "L1", "print(1)", True, 0, 10.0, "Worked example")
        record_attempt(db, "learner-02", "L2", "print(2)", True, 0, 10.0, "Concept explanation")
        rows = get_attempts(db)
        assert len(rows) == 2

    def test_progress_summary_accuracy(self, db):
        record_attempt(db, "learner-01", "L1", "print(1)", True,  0, 10.0, "Worked example")
        record_attempt(db, "learner-01", "L1", "print(1)", False, 1, -3.0, "Small hint")
        s = progress_summary(db, "learner-01")
        assert s["attempts"] == 2
        assert s["correct"]  == 1
        assert s["accuracy"] == 50.0

    def test_progress_summary_empty(self, db):
        s = progress_summary(db, "nobody")
        assert s["attempts"] == 0


class TestContributions:
    def test_save_and_retrieve(self, db):
        rec = {"member": "Michael Rivas", "task": "Built orchestrator",
               "category": "Coding", "date": "2026-11-22",
               "workstream": "SHAPE", "contribution": "wrote agents.py",
               "evidence": "git commit", "evidence_link": "", "outcome": "done",
               "reflection": "learned a lot", "decisions": "", "challenges": ""}
        save_contribution(db, rec)
        rows = get_contributions(db, member="Michael Rivas")
        assert len(rows) == 1
        assert rows[0]["task"] == "Built orchestrator"

    def test_get_all_contributions(self, db):
        for member in ["Michael Rivas", "Cherluk"]:
            save_contribution(db, {"member": member, "task": f"{member} task",
                                   "category": "Design", "date": "2026-11-22"})
        all_rows = get_contributions(db)
        assert len(all_rows) == 2


class TestPolicyPersistence:
    def test_save_and_load_roundtrip(self, db):
        qt = new_q_table()
        qt[STRATEGIES[0]] = 3.5
        save_policy(db, qt)
        loaded = load_policy(db, new_q_table())
        assert abs(loaded[STRATEGIES[0]] - 3.5) < 0.001

    def test_load_uses_defaults_for_missing(self, db):
        defaults = new_q_table()
        loaded = load_policy(db, defaults)
        for s in STRATEGIES:
            assert s in loaded


# ─────────────────────────────────────────────────────────────────────────────
# shape.agents — route_intent and orchestrate (local-fallback, no API key)
# ─────────────────────────────────────────────────────────────────────────────

class TestRouteIntent:
    def test_error_routes_to_debugger(self):
        assert route_intent("I got an error in my code") == "Debugger"

    def test_traceback_routes_to_debugger(self):
        assert route_intent("There is a traceback") == "Debugger"

    def test_next_routes_to_strategist(self):
        assert route_intent("what should I do next?") == "Learning Strategist"

    def test_check_routes_to_evaluator(self):
        assert route_intent("can you check my answer") == "Evaluator"

    def test_default_routes_to_instructor(self):
        assert route_intent("explain loops to me") == "Instructor"

    def test_empty_routes_to_instructor(self):
        assert route_intent("") == "Instructor"


class TestOrchestrate:
    def test_empty_message_handled(self, db):
        result = orchestrate("learner-01", "", lesson_id="L1", db_path=db)
        assert result["agent"] == "Instructor"
        assert result["response"] != ""

    def test_plain_question_returns_response(self, db):
        result = orchestrate("learner-01", "explain variables", lesson_id="L1", db_path=db)
        assert isinstance(result["response"], str)
        assert len(result["response"]) > 0

    def test_code_submission_runs_tool(self, db):
        result = orchestrate("learner-01", "check my code", lesson_id="L1",
                             code="print('Houston 2026')", db_path=db)
        assert len(result["tool_calls"]) == 1
        assert result["tool_calls"][0]["tool"] == "run_code_tool"

    def test_result_has_all_required_keys(self, db):
        result = orchestrate("learner-01", "explain loops", lesson_id="L1", db_path=db)
        for key in ("agent", "decision", "tool_calls", "response", "mode", "log"):
            assert key in result

    def test_mode_is_local_fallback_without_key(self, db):
        result = orchestrate("learner-01", "what is a variable", lesson_id="L1", db_path=db)
        assert result["mode"] == "Local fallback"

    def test_8_step_log_has_entries(self, db):
        result = orchestrate("learner-01", "explain functions", lesson_id="L5", db_path=db)
        assert len(result["log"]) >= 6
