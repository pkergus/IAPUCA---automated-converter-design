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

import buckboost as bb  # noqa: E402
import fcml  # noqa: E402
from dc_converter_design import solve_design  # noqa: E402
from helpers import read_results, result_row, set_drivers_from_row, write_results  # noqa: E402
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


fcml_default_chain = fcml.default_chain
buckboost_default_chains = bb.default_chains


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


def test_result_table_roundtrip(tmp_path):
    """A design written to the result table (CSV) and computed again from the
    design drivers of its row is identical (FCML and buck-boost)."""
    from datetime import datetime
    info = {"gamma": 0.5, "nit": 1, "nfev": 1, "elapsed_s": 1.0, "date": datetime.now(),
            "success": True}
    # FCML: one of the reference designs
    point = REF["fcml"]["front"][5]
    chain = fcml_default_chain()
    set_drivers(get_params(chain), point["drivers"])
    sol = solve_design(chain)
    write_results([result_row(info, sol, get_params(chain))], tmp_path / "fcml.csv")
    row = read_results(tmp_path / "fcml.csv").iloc[0]
    chain2 = fcml_default_chain()
    set_drivers_from_row(get_params(chain2), row)
    m, p = solve_design(chain2).weight_and_losses()
    assert m == pytest.approx(point["mass"], rel=RTOL)
    assert p == pytest.approx(point["losses"], rel=RTOL)
    assert row["mass (kg)"] == pytest.approx(point["mass"], rel=RTOL)
    assert row["L_HV value (H)"] == pytest.approx(point["components"]["L_HV"][0], rel=RTOL)
    # buck-boost: two stages
    point = REF["buckboost"]["front"][3]
    chains = buckboost_default_chains()
    set_drivers(bb.get_all_params(chains), point["drivers"])
    sols = bb.solve_stages(chains)
    write_results([result_row(info, sols, bb.get_all_params(chains), stage_labels=["A", "B"])],
                  tmp_path / "bb.csv")
    row = read_results(tmp_path / "bb.csv").iloc[0]
    chains2 = buckboost_default_chains()
    set_drivers_from_row(bb.get_all_params(chains2), row)
    m, p = bb.totals(bb.solve_stages(chains2))
    assert m == pytest.approx(point["mass"], rel=RTOL)
    assert p == pytest.approx(point["losses"], rel=RTOL)
    assert "A.swCellMx losses (W)" in row and "B.swCellMx losses (W)" in row


@pytest.mark.slow
def test_fcml_optimization():
    """One SLSQP optimization at gamma = 0.5 (about 40 s)."""
    ref = REF["fcml"]["optim_gamma_0.5"]
    m0, p0 = REF["fcml"]["default"]["mass"], REF["fcml"]["default"]["losses"]
    r = optim_dc_converter(fcml_default_chain(), method="SLSQP", gamma=0.5,
                           ref=(m0, p0), bounds=fcml.FCML_BOUNDS,
                           iter_callback=lambda r, p: None)
    assert r["success"]
    m, p = r["design_solution"].weight_and_losses()
    assert m == pytest.approx(ref["mass"], rel=1e-6)
    assert p == pytest.approx(ref["losses"], rel=1e-6)
