"""
test_shape_package.py
---------------------
Unit tests for the canonical shape/ package (shape/policy.py,
shape/tools.py, shape/agents.py, shape/store.py).

No Groq/OpenAI API key required — all LLM calls fall back to local
templates automatically when no key is present.

Group: ITAI2376_14562
Run with:  python -m pytest tests/ -v
"""

import os
import random
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture()
def tmp_db(tmp_path):
    """Isolated shape.db for every test — never touches the real shape.db."""
    from shape.store import init_db
    db = str(tmp_path / "test_shape_pkg.db")
    init_db(db)
    return db


@pytest.fixture()
def fresh_q():
    from shape.policy import new_q_table
    return new_q_table()


# ─────────────────────────────────────────────────────────────────────────────
# shape/policy.py
# ─────────────────────────────────────────────────────────────────────────────

class TestRewardFor:
    def test_correct_no_hints(self):
        from shape.policy import reward_for
        assert reward_for(True, 0) == 10.0

    def test_correct_one_hint(self):
        from shape.policy import reward_for
        assert reward_for(True, 1) == 7.0

    def test_correct_two_or_more_hints(self):
        from shape.policy import reward_for
        assert reward_for(True, 2) == 4.0
        assert reward_for(True, 5) == 4.0

    def test_failed_attempt(self):
        from shape.policy import reward_for
        assert reward_for(False, 0) == -3.0

    def test_concept_check_failed(self):
        from shape.policy import reward_for
        assert reward_for(False, 0, concept_check_failed=True) == -1.0


class TestUpdateQ:
    def test_q_moves_toward_reward(self, fresh_q):
        from shape.policy import update_q, STRATEGIES
        s = STRATEGIES[0]
        new_q, old_q = update_q(fresh_q, s, 10.0)
        assert new_q > old_q
        assert abs(new_q - 2.0) < 0.001   # 0 + 0.2*(10-0) = 2.0

    def test_q_decreases_on_negative_reward(self, fresh_q):
        from shape.policy import update_q, STRATEGIES
        # First push Q up, then hit it with a negative reward
        s = STRATEGIES[0]
        update_q(fresh_q, s, 10.0)   # Q = 2.0
        new_q, old_q = update_q(fresh_q, s, -3.0)
        assert new_q < old_q

    def test_q_converges(self, fresh_q):
        from shape.policy import update_q, STRATEGIES
        s = STRATEGIES[0]
        for _ in range(100):
            update_q(fresh_q, s, 10.0)
        # After many updates with reward=10, Q should be close to 10
        assert fresh_q[s] > 9.0


class TestSelectStrategy:
    def test_returns_valid_strategy(self, fresh_q):
        from shape.policy import select_strategy, STRATEGIES
        rng = random.Random(0)
        for _ in range(20):
            choice, reason = select_strategy(fresh_q, rng=rng)
            assert choice in STRATEGIES
            assert isinstance(reason, str)

    def test_exploit_picks_highest_q(self, fresh_q):
        from shape.policy import update_q, select_strategy, STRATEGIES
        # Give "Small hint" a large Q-value
        for _ in range(20):
            update_q(fresh_q, "Small hint", 10.0)
        # Force exploit path (random > epsilon)
        rng = random.Random(99)
        choice, reason = select_strategy(fresh_q, rng=rng)
        assert choice == "Small hint"
        assert "Exploitation" in reason

    def test_new_q_table_all_zero(self, fresh_q):
        from shape.policy import STRATEGIES
        for s in STRATEGIES:
            assert fresh_q[s] == 0.0


# ─────────────────────────────────────────────────────────────────────────────
# shape/tools.py
# ─────────────────────────────────────────────────────────────────────────────

class TestRunCodeTool:
    def test_correct_l1_exercise(self):
        from shape.tools import run_code_tool
        code = "city = 'Houston'\nyear = 2026\nprint(city, year)"
        r = run_code_tool(code, "Houston 2026")
        assert r["passed"] is True
        assert r["stdout"].strip() == "Houston 2026"

    def test_correct_l5_exercise(self):
        from shape.tools import run_code_tool
        code = "def greet(name):\n    return 'Hello, ' + name\nprint(greet('SHAPE'))"
        r = run_code_tool(code, "Hello, SHAPE")
        assert r["passed"] is True

    def test_wrong_output_fails(self):
        from shape.tools import run_code_tool
        r = run_code_tool("print('wrong')", "Houston 2026")
        assert r["passed"] is False
        assert r["hint"] != ""

    def test_import_os_blocked(self):
        from shape.tools import run_code_tool
        r = run_code_tool("import os\nos.listdir('/')", None)
        assert r["passed"] is False
        assert "not allowed" in r["error"].lower()

    def test_import_subprocess_blocked(self):
        from shape.tools import run_code_tool
        r = run_code_tool("import subprocess", None)
        assert r["passed"] is False

    def test_eval_blocked(self):
        from shape.tools import run_code_tool
        r = run_code_tool("eval('1+1')", None)
        assert r["passed"] is False
        assert "eval" in r["error"]

    def test_zero_division_caught(self):
        from shape.tools import run_code_tool
        r = run_code_tool("print(1/0)", None)
        assert r["passed"] is False
        assert "ZeroDivision" in r["error"]

    def test_syntax_error_caught(self):
        from shape.tools import run_code_tool
        r = run_code_tool("def foo(:\n    pass", None)
        assert r["passed"] is False
        assert "Syntax" in r["error"]

    def test_empty_code_rejected(self):
        from shape.tools import run_code_tool
        r = run_code_tool("", None)
        assert r["passed"] is False

    def test_no_expected_output_passes_on_clean_run(self):
        from shape.tools import run_code_tool
        r = run_code_tool("x = 1 + 1", None)
        assert r["passed"] is True


class TestRetrieveLessonTool:
    def test_matches_loops_lesson(self):
        from shape.tools import retrieve_lesson_tool
        r = retrieve_lesson_tool("for loop")
        assert r["found"] is True
        assert r["lesson"] is not None
        assert "Loop" in r["lesson"]["title"]

    def test_matches_functions_lesson(self):
        from shape.tools import retrieve_lesson_tool
        r = retrieve_lesson_tool("functions")
        assert r["found"] is True
        assert "Function" in r["lesson"]["title"]

    def test_matches_hcc_rl_resource(self):
        from shape.tools import retrieve_lesson_tool
        r = retrieve_lesson_tool("reinforcement")
        assert r["found"] is True
        assert len(r["resources"]) >= 1

    def test_no_match_returns_found_false(self):
        from shape.tools import retrieve_lesson_tool
        r = retrieve_lesson_tool("quantum entanglement")
        assert r["found"] is False
        assert r["lesson"] is None

    def test_empty_query_rejected(self):
        from shape.tools import retrieve_lesson_tool
        r = retrieve_lesson_tool("")
        assert r["found"] is False


# ─────────────────────────────────────────────────────────────────────────────
# shape/agents.py — route_intent and orchestrate
# ─────────────────────────────────────────────────────────────────────────────

class TestRouteIntent:
    def test_error_routes_to_debugger(self):
        from shape.agents import route_intent
        assert route_intent("I have a TypeError on line 3") == "Debugger"

    def test_explain_routes_to_instructor(self):
        from shape.agents import route_intent
        assert route_intent("Can you explain what a function is?") == "Instructor"

    def test_check_routes_to_evaluator(self):
        from shape.agents import route_intent
        assert route_intent("Did I get the right answer?") == "Evaluator"

    def test_next_routes_to_strategist(self):
        from shape.agents import route_intent
        assert route_intent("What should I study next?") == "Learning Strategist"

    def test_empty_routes_to_instructor(self):
        from shape.agents import route_intent
        assert route_intent("") == "Instructor"


class TestOrchestrate:
    def test_empty_message_returns_prompt(self, tmp_db):
        from shape.agents import orchestrate
        r = orchestrate("L001", "", db_path=tmp_db)
        assert r["agent"] == "Instructor"
        assert "Please" in r["response"] or "type" in r["response"].lower()

    def test_code_submission_calls_run_code_tool(self, tmp_db):
        from shape.agents import orchestrate
        from shape.policy import new_q_table
        q = new_q_table()
        code = "city = 'Houston'\nyear = 2026\nprint(city, year)"
        r = orchestrate("L001", "Here is my code", lesson_id="L1",
                        code=code, q_table=q, db_path=tmp_db)
        tool_names = [tc["tool"] for tc in r["tool_calls"]]
        assert "run_code_tool" in tool_names
        assert r["tool_result"]["passed"] is True

    def test_error_code_routes_to_debugger(self, tmp_db):
        from shape.agents import orchestrate
        from shape.policy import new_q_table
        q = new_q_table()
        r = orchestrate("L001", "I got an error", lesson_id="L1",
                        code="print(1/0)", q_table=q, db_path=tmp_db)
        assert r["agent"] == "Debugger"
        assert r["tool_result"]["passed"] is False

    def test_q_table_updated_after_code_submission(self, tmp_db):
        from shape.agents import orchestrate
        from shape.policy import new_q_table, STRATEGIES
        q = new_q_table()
        rng = random.Random(42)
        code = "city = 'Houston'\nyear = 2026\nprint(city, year)"
        orchestrate("L001", "submit", lesson_id="L1",
                    code=code, q_table=q, rng=rng, db_path=tmp_db)
        # At least one strategy should have a non-zero Q after a reward
        assert any(q[s] != 0.0 for s in STRATEGIES)

    def test_response_is_string(self, tmp_db):
        from shape.agents import orchestrate
        r = orchestrate("L001", "What is a variable?", db_path=tmp_db)
        assert isinstance(r["response"], str)
        assert len(r["response"]) > 0

    def test_log_has_eight_steps(self, tmp_db):
        from shape.agents import orchestrate
        r = orchestrate("L001", "What is a variable?", db_path=tmp_db)
        assert len(r["log"]) >= 8

    def test_mode_label_present(self, tmp_db):
        from shape.agents import orchestrate
        r = orchestrate("L001", "explain loops", db_path=tmp_db)
        assert r["mode"] in ("LLM", "Local fallback")
