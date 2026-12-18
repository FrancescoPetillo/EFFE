"""Solver package: CFR variants, strategy evaluation, push/fold equilibrium, job serialisation."""

import numpy as np
import pytest

from solver import ALGORITHMS, ActionSpace, SolutionClass, SolutionStore, SolveJob, classify, describe_tree, run_job
from solver import pushfold
from solver.action_space import parse_sizes
from solver.evaluator import compare_strategies
from solver.range_manager import RangeManager
from strategy import theory

RIVER = dict(board="Kh 7d 2c 9s 3h", hero_range="AA, KK, AKs, AKo, KQs, QQ, JJ, 76s, 65s, AQs",
             villain_range="KQs, KJs, KTs, QQ, JJ, TT, 99, 77, AKo, A7s", hero_hand="AsKd", pot=20.0, stack=60.0)


def test_theory_formulas():
    assert theory.alpha(100, 50) == pytest.approx(1 / 3)
    assert theory.mdf(100, 100) == pytest.approx(0.5)
    assert theory.caller_required_equity(100, 50) == pytest.approx(0.25)
    assert theory.bluff_ev(100, 50, theory.alpha(100, 50)) == pytest.approx(0.0)
    f = theory.geometric_fraction(4.0, 2)
    assert (1 + 2 * f) ** 2 == pytest.approx(1 + 2 * 4.0)      # two bets of f·pot put the stack in


@pytest.fixture(scope="module")
def solved():
    return run_job(SolveJob(**RIVER))


def test_river_is_approximate_equilibrium(solved):
    assert classify(solved) is SolutionClass.APPROX_EQUILIBRIUM
    assert solved.exploitability_pct < 0.5
    assert sum(a.range_frequency for a in solved.actions) == pytest.approx(1.0)
    assert sum(a.hand_frequency for a in solved.actions) == pytest.approx(1.0)


def test_flop_model_is_labelled_heuristic():
    res = run_job(SolveJob(board="Kh 7d 2c", hero_range="QQ+, AKs", villain_range="JJ-88, AQs", pot=6, stack=40,
                           iterations=120))
    assert classify(res) is SolutionClass.HEURISTIC
    assert any("NON è una soluzione GTO" in line for line in res.provenance.lines())


def test_cfr_and_cfr_plus_agree(solved):
    job = SolveJob(**RIVER)
    job.algorithm, job.iterations = "cfr", 2000
    other = run_job(job)
    assert other.exploitability_pct < 0.5
    assert other.hero_range_ev == pytest.approx(solved.hero_range_ev, abs=0.15)


def test_mccfr_converges_on_small_game():
    job = SolveJob(board="Kh 7d 2c 9s 3h", hero_range="AA, 76s", villain_range="KQs, QQ", pot=10, stack=10,
                   algorithm="mccfr", iterations=30000, actions=ActionSpace((1.0,), (1.0,), (), 0))
    res = run_job(job)
    assert res.exploitability_pct < 3.0
    assert classify(res) is SolutionClass.APPROX_EQUILIBRIUM


def test_unknown_algorithm_rejected():
    job = SolveJob(**RIVER)
    job.algorithm = "magic"
    with pytest.raises(ValueError):
        job.request()
    assert set(ALGORITHMS) == {"cfr+", "cfr", "mccfr"}


def test_strategy_evaluator(solved):
    scores = compare_strategies(solved)
    eq = scores[0]
    assert eq.exploitable < 0.05 * 20
    for s in scores[1:]:
        assert s.ev_worst <= eq.ev_worst + 1e-6          # nothing beats the equilibrium's worst case
        assert s.ev >= s.ev_worst - 1e-9
        assert sum(s.frequencies.values()) == pytest.approx(1.0)


def test_tree_and_action_space():
    info = describe_tree(ActionSpace.preset("standard").spec(20, 60))
    assert info.hero_nodes + info.villain_nodes == info.decision_nodes
    assert info.root_actions[0] == "Check" and info.terminals == len(info.lines)
    assert parse_sizes("33, 75%, 1.25") == (0.33, 0.75, 1.25)
    with pytest.raises(ValueError):
        ActionSpace((9.0,)).validate()
    geo = ActionSpace.geometric(10, 40, 2)
    assert geo.hero_bets[0] == pytest.approx(theory.geometric_fraction(4.0, 2), abs=0.01)


def test_job_roundtrip_and_store(db, solved):
    job = SolveJob(name="Prova", **RIVER)
    again = SolveJob.from_dict(job.to_dict())
    assert again.to_dict() == job.to_dict()
    store = SolutionStore(db)
    sid = store.save(job, solved)
    loaded, summary = store.get(sid)
    assert loaded.board == job.board and summary["class"] == "approx_equilibrium"
    assert store.list()[0]["name"] == "Prova"
    store.delete(sid)
    assert store.get(sid) is None


def test_range_manager():
    rm = RangeManager()
    assert rm.parse("") is None and rm.parse("random") is None
    res = rm.resolve("AA, AKs", [51 - 0, 0, 1], "x")        # one ace on the board removes AA / AKs combos
    assert res.combos < 10
    with pytest.raises(Exception):
        rm.parse("@missing")


@pytest.mark.skipif(not pushfold.available(), reason="preflop equity table missing")
def test_pushfold_equilibrium_matches_known_ranges():
    sol = pushfold.solve(10.0)
    # published heads-up push/fold charts: ~58% jam, ~37% call at 10 BB
    assert 0.54 <= pushfold.coverage(sol.push) <= 0.62
    assert 0.33 <= pushfold.coverage(sol.call) <= 0.41
    assert sol.exploitability_bb < 0.005
    assert sol.frequency("AA", "push") == pytest.approx(1.0) and sol.frequency("AA", "call") == pytest.approx(1.0)
    assert sol.frequency("32o", "call") < 0.01
    assert sol.ev("AA", "push") > sol.ev("72o", "push")
    wide, tight = pushfold.solve(5.0), pushfold.solve(20.0)
    assert pushfold.coverage(wide.push) > pushfold.coverage(sol.push) > pushfold.coverage(tight.push)
    assert np.all((sol.push >= 0) & (sol.push <= 1))
