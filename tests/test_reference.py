"""Regression tests: the designs of the paper must be reproduced.

tests/reference.json was captured with the original working code (before the
code was restructured for publication). Each design is rebuilt here from its
design-driver values and solved again: masses, losses and component values must
match. The optimization test checks that SLSQP reaches the same optimum.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))

import isie2027 as fcml  # noqa: E402
import isie2027_buckboost as bb  # noqa: E402
from dc_converter_design import get_objective_value, make_dc_designer_chain, solve_design  # noqa: E402
from dc_converter_design.optim_dc_design import get_params, optim_dc_converter  # noqa: E402

REF = json.loads((ROOT / "tests" / "reference.json").read_text(encoding="utf-8"))
RTOL = 1e-9  # same models, same drivers: identical results expected


def components(sols):
    """{component: [value, mass, losses]} of one DesignSolution or a list of them
    (same layout as in reference.json)."""
    out = {}
    for k, s in enumerate(sols if isinstance(sols, (list, tuple)) else [sols]):
        for b in s.blocks:
            for n, c in b.components.items():
                v = getattr(c, "value", None)
                key = n if n not in out else f"{n}@{k}"
                out[key] = [float(v) if isinstance(v, (int, float, np.floating)) else None,
                            float(c.weight), float(c.losses)]
    return out


def assert_same_components(got, ref):
    assert sorted(got) == sorted(ref)
    for name, (v_ref, m_ref, p_ref) in ref.items():
        v, m, p = got[name]
        if v_ref is not None:
            assert v == pytest.approx(v_ref, rel=RTOL), f"{name} value"
        assert m == pytest.approx(m_ref, rel=RTOL, abs=1e-12), f"{name} mass"
        assert p == pytest.approx(p_ref, rel=RTOL, abs=1e-12), f"{name} losses"


def fcml_default_chain():
    dc = make_dc_designer_chain(vHv=2000, vLv=1500, iLv=600,
                                xcell={"nS": 2, "nP": 2, "fSw": 10e3}, nHv=2, nLv=2)
    fcml.rename_fcml_blocks(dc)
    fcml.apply_step1_ddrivers(dc)
    fcml.set_ddrivers(dc, fcml.FCML_STEP1_RIPPLES)
    fcml.clip_to_bounds(dc, fcml.FCML_BOUNDS)
    return dc


def buckboost_default_chains():
    chains = bb.make_buckboost_chains()
    for ch in chains:
        bb.apply_step1_ddrivers(ch, bb.BB_DDRIVERS)
    return chains


def set_drivers(params, values):
    """Set the design drivers listed as (ddrivers, attribute) from {"name.attr": value}."""
    assert sorted(f"{dd.name}.{a}" for dd, a in params) == sorted(values)
    for dd, a in params:
        setattr(dd, a, values[f"{dd.name}.{a}"])


def test_fcml_default_design():
    sol = solve_design(fcml_default_chain())
    m, p = sol.weight_and_losses()
    ref = REF["fcml"]["default"]
    assert m == pytest.approx(ref["mass"], rel=RTOL)
    assert p == pytest.approx(ref["losses"], rel=RTOL)
    assert_same_components(components(sol), ref["components"])


def test_buckboost_default_design():
    sols = bb.solve_stages(buckboost_default_chains())
    m, p = bb.totals(sols)
    ref = REF["buckboost"]["default"]
    assert m == pytest.approx(ref["mass"], rel=RTOL)
    assert p == pytest.approx(ref["losses"], rel=RTOL)
    assert_same_components(components(sols), ref["components"])


@pytest.mark.parametrize("point", REF["fcml"]["front"], ids=lambda p: f"gamma={p['gamma']:.3g}")
def test_fcml_front_designs(point):
    dc = fcml_default_chain()
    set_drivers(get_params(dc), point["drivers"])
    sol = solve_design(dc)
    m, p = sol.weight_and_losses()
    assert m == pytest.approx(point["mass"], rel=RTOL)
    assert p == pytest.approx(point["losses"], rel=RTOL)
    assert_same_components(components(sol), point["components"])


@pytest.mark.parametrize("point", REF["buckboost"]["front"], ids=lambda p: f"gamma={p['gamma']:.3g}")
def test_buckboost_front_designs(point):
    chains = buckboost_default_chains()
    set_drivers(bb.get_all_params(chains), point["drivers"])
    sols = bb.solve_stages(chains)
    m, p = bb.totals(sols)
    assert m == pytest.approx(point["mass"], rel=RTOL)
    assert p == pytest.approx(point["losses"], rel=RTOL)
    assert_same_components(components(sols), point["components"])


@pytest.mark.slow
def test_fcml_optimization(tmp_path, monkeypatch):
    """One SLSQP optimization at gamma = 0.5 (about 40 s)."""
    monkeypatch.chdir(tmp_path)  # the result file is written in the current folder
    ref = REF["fcml"]["optim_gamma_0.5"]
    m0, p0 = REF["fcml"]["default"]["mass"], REF["fcml"]["default"]["losses"]
    f = optim_dc_converter(fcml_default_chain(), basename="optim", method="SLSQP", gamma=0.5,
                           ref=(m0, p0), bounds=fcml.FCML_BOUNDS,
                           iter_callback=lambda r, p: None)
    r = get_objective_value(f)
    m, p = r["design_solver_sol"].weight_and_losses()
    assert m == pytest.approx(ref["mass"], rel=1e-6)
    assert p == pytest.approx(ref["losses"], rel=1e-6)
