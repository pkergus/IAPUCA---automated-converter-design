"""Tests of the example of a new design block (examples/new_block.py, README
Section 4.7): the block alone, then inserted in a chain and optimized."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))

import fcml  # noqa: E402
from new_block import CABLE_BOUNDS, CableDDrivers, CableDesigner, fcml_with_cable  # noqa: E402
from dc_converter_design import solve_design  # noqa: E402
from dc_converter_design.design_solution import BlockSolution  # noqa: E402
from dc_converter_design.optim_dc_design import get_param_bounds, get_params  # noqa: E402
from dc_converter_design.types import DesignConnections, DesignerSide  # noqa: E402


def make_cable(side):
    return CableDesigner(CableDDrivers(name="cable", length=5.0, jTarget=2.0), side)


def run_block(block, inputs):
    """Call the design function of a block alone, as the solver does."""
    bs = BlockSolution(0, type(block), block.ddrivers, block.side)
    return block.design(inputs, bs), bs


@pytest.mark.parametrize("side", [DesignerSide.HV, DesignerSide.LV])
def test_port_sizes(side):
    """The inputs and outputs of the block match the sizes it declares."""
    block = make_cable(side)
    chain = fcml_with_cable()
    x0 = block.x0(chain)
    assert (len(x0.left), len(x0.right)) == block.xsize()
    y, _ = run_block(block, x0)
    assert (len(y.left), len(y.right)) == block.ysize()


def test_sizing_lv_side():
    """Sizing of the cable from the current and the current density, and LF
    voltage drop; the HF ripple is passed on unchanged."""
    block = make_cable(DesignerSide.LV)
    y, bs = run_block(block, DesignConnections(left=np.array([40e3, 15.0]),
                                               right=np.array([1500.0, 600.0])))
    cable = bs.components["cable"]
    assert cable.section == pytest.approx(300.0)                       # mm2
    assert cable.resistance == pytest.approx(2 * 1.72e-8 * 5 / 300e-6)
    assert cable.weight == pytest.approx(2 * 8960 * 5 * 300e-6)
    assert cable.losses == pytest.approx(cable.resistance * 600**2)
    np.testing.assert_allclose(y.left, [1500 + cable.resistance * 600, 600])
    np.testing.assert_allclose(y.right, [40e3, 15.0])


def test_sizing_hv_side():
    block = make_cable(DesignerSide.HV)
    y, bs = run_block(block, DesignConnections(left=np.array([2000.0]),
                                               right=np.array([20e3, 300.0, 450.0])))
    r = bs.components["cable"].resistance
    np.testing.assert_allclose(y.left, [20e3, 300.0, 450.0])
    np.testing.assert_allclose(y.right, [2000 - r * 450])


def test_chain_with_cable():
    """In the FCML, the LV filter sees the LV voltage plus the drop in the cable,
    and the cable adds its mass and losses to the totals."""
    chain = fcml_with_cable()
    sol = solve_design(chain)
    cable = sol.all_components()["cable"]
    block = next(b for b in sol.blocks if b.ddrivers.name == "cable")
    assert block.v1 == pytest.approx(fcml.V_LV + cable.resistance * fcml.I_LV)
    assert sol.xCells[0].v2 > block.v1  # plus the ESR drops of the LV filter
    mass, losses = sol.weight_and_losses()
    assert mass == pytest.approx(sum(sol.weights.values()))
    sol_fcml = solve_design(fcml.default_chain())
    assert mass - sol_fcml.weight_and_losses()[0] == pytest.approx(cable.weight, rel=1e-2)


def test_cable_is_optimized():
    """jTarget of the cable is an optimization variable, with the given bounds."""
    params = get_params(fcml_with_cable())
    names = [(dd.name, attr) for dd, attr in params]
    assert ("cable", "jTarget") in names
    b = get_param_bounds(params[names.index(("cable", "jTarget"))], CABLE_BOUNDS)
    assert (b.lb[0], b.ub[0]) == (0.5, 5.0)
