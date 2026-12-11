"""
Example of a new design block: a DC cable (README, Section 4.7).

The block models the cable between the converter and one of its sources, with a
go and a return conductor of length `length`. It is sized by its current
density jTarget:

    section S = |I| / jTarget,   resistance R = 2 * rho * length / S,
    mass = 2 * density * length * S,   losses = R * I^2.

A higher current density lightens the cable and increases its losses, so that
jTarget is a continuous design driver, optimized with those of the other blocks.
The cable passes on the HF ripple unchanged and adds the LF voltage drop R * I.

This script:
1. inserts a cable between the LV filter and the LV source of the FCML of the
   paper (examples/fcml.py), and solves the design loop;
2. optimizes the design drivers of the FCML and the current density of the
   cable together, for one value of gamma (about one minute).

Run it from the root of the repository:
    uv run python examples/new_block.py
The block is tested in tests/test_new_block.py.
"""

from dataclasses import dataclass

import numpy as np
from pydantic import BaseModel

from dc_converter_design import optim_dc_converter, solve_design
from dc_converter_design.design_solution import BlockSolution
from dc_converter_design.designers import XCellDesigner
from dc_converter_design.designers.base import Designer
from dc_converter_design.optim_dc_design import get_param_bounds, get_params
from dc_converter_design.types import DesignConnections, DesignerSide

import fcml
from helpers import print_optim_variables


# ============================================================================
# 1. The design drivers of the block
# ============================================================================
class CableDDrivers(BaseModel):
    """Design drivers of a cable. name identifies the block (results, bounds)."""
    name: str
    length: float           # length of the cable (m), go and return conductors
    jTarget: float          # current density (A/mm2): continuous design driver
    rho: float = 1.72e-8    # resistivity of the conductor (Ohm.m), copper at 20 degC
    density: float = 8960.0  # density of the conductor (kg/m3), copper

    def __str__(self):
        # first line: name; next lines: shown by DesignSolution.print_sol
        return f"{self.name}\nl={self.length:.3g} m\nJ={self.jTarget:.3g}"


# ============================================================================
# 2. The component sized by the block
# ============================================================================
@dataclass
class Cable:
    """Sized cable. weight (kg) and losses (W) are the two attributes read by
    DesignSolution.weight_and_losses: every component must have them."""
    name: str
    weight: float
    losses: float
    resistance: float  # Ohm, go and return
    section: float     # mm2


# ============================================================================
# 3. The design block
# ============================================================================
class CableDesigner(Designer):
    """Cable between a source and the filter on the same side of the MacroCell.

    It keeps the port sizes of a filter element (Designer.xsize, ysize):
        HV side:  receives [v1] (left) and [freq, pkpk, i2] (right),
                  sends [freq, pkpk, i1] (left) and [v2] (right)
        LV side:  receives [freq, pkpk] (left) and [v2, i2] (right),
                  sends [v1, i1] (left) and [freq, pkpk] (right)
    """

    # continuous design drivers optimized by optim_dc_converter (get_params)
    optim_params = ("jTarget",)

    def design(self, inputs: DesignConnections, bs: BlockSolution) -> DesignConnections:
        dd = self.ddrivers
        if self.side == DesignerSide.HV:
            [v1] = inputs.left
            [freq, pkpk, i] = inputs.right
        else:
            [freq, pkpk] = inputs.left
            [v2, i] = inputs.right

        # sizing from the LF current and the design drivers
        section = max(abs(i), 1e-6) / dd.jTarget  # mm2 (the current may vanish
        resistance = 2 * dd.rho * dd.length / (section * 1e-6)  # while solving)
        cable = Cable(
            name=dd.name,
            weight=2 * dd.density * dd.length * section * 1e-6,
            losses=resistance * i**2,
            resistance=resistance,
            section=section,
        )

        # LF voltage drop in the direction of the current (HV to LV side for i > 0)
        if self.side == DesignerSide.HV:
            v2 = v1 - resistance * i
        else:
            v1 = v2 + resistance * i

        # results of the block, read by DesignSolution
        bs.components[dd.name] = cable
        bs.v1, bs.i1, bs.v2, bs.i2 = v1, i, v2, i

        # outputs: LF quantities towards the MacroCell, HF ripple towards the source
        if self.side == DesignerSide.HV:
            return DesignConnections(left=np.array([freq, pkpk, i]), right=np.array([v2]))
        return DesignConnections(left=np.array([v1, i]), right=np.array([freq, pkpk]))

    def x0(self, designer_chain):
        """Initial guess of the inputs: operating point of the sources and ripple
        generated by the MacroCell (the solver needs a rough value only)."""
        vhv, vlv, ilv = self._get_op(designer_chain)
        cell = next(d for d in designer_chain if isinstance(d, XCellDesigner))
        if self.side == DesignerSide.HV:
            ripple = cell.iHvRipple(ilv)
            return DesignConnections(left=np.array([vhv]),
                                     right=np.array([ripple.freq, ripple.pkpk, vlv * ilv / vhv]))
        ripple = cell.vLvRipple(vhv)
        return DesignConnections(left=np.array([ripple.freq, ripple.pkpk]),
                                 right=np.array([vlv, ilv]))

    def __repr__(self):
        return f"[{self.name} l={self.ddrivers.length} m, J={self.ddrivers.jTarget:.3g} A/mm2]"


# ============================================================================
# Use of the block
# ============================================================================
CABLE_BOUNDS = {("cable", "jTarget"): (0.5, 5.0)}  # A/mm2
GAMMA = 0.8  # trade-off between mass and losses of the optimized design


def fcml_with_cable(length=5.0, jTarget=3.0):
    """FCML of the paper with a cable between its LV filter and the LV source."""
    chain = fcml.default_chain()
    cable = CableDesigner(CableDDrivers(name="cable", length=length, jTarget=jTarget),
                          DesignerSide.LV)
    chain.insert(len(chain) - 1, cable)  # just before the LV source
    return chain


def summary(label, sol):
    mass, losses = sol.weight_and_losses()
    cable = sol.all_components().get("cable")
    text = f"{label:<28s} {mass:8.2f} kg {losses / 1e3:8.2f} kW"
    if cable is not None:
        text += (f"   cable: {cable.section:6.1f} mm2, {cable.weight:6.2f} kg, "
                 f"{cable.losses:6.1f} W")
    print(text)


def main():
    # default designs, without and with the cable
    sol_fcml = solve_design(fcml.default_chain())
    chain = fcml_with_cable()
    print(chain)
    sol = solve_design(chain)
    sol.print_sol()
    print(f"LV voltage of the MacroCell: {sol.xCells[0].v2:.2f} V "
          f"(LV source: {fcml.V_LV:.0f} V)")
    summary("default FCML", sol_fcml)
    summary("default FCML with cable", sol)

    # joint optimization of the design drivers, the cable included
    bounds = {**fcml.FCML_BOUNDS, **CABLE_BOUNDS}
    print_optim_variables(get_params(chain), lambda p: get_param_bounds(p, bounds))
    result = optim_dc_converter(chain, gamma=GAMMA, ref=sol.weight_and_losses(),
                                bounds=bounds)
    summary(f"optimized, gamma = {GAMMA}", result["design_solution"])
    print(f"current density of the cable: {chain[-2].ddrivers.jTarget:.2f} A/mm2")


if __name__ == "__main__":
    main()
