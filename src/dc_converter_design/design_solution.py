"""
Results of a design: one BlockSolution per design block, gathered in a
DesignSolution for the whole converter.
"""

import numpy as np
from typing import Union, Type, Any

from dataclasses import dataclass, field
from .design_drivers import InductorDDrivers, CapacitorDDrivers, XcellDDrivers, SourceOpPoint
from .components import Capacitor, Inductor, SwCellMx
from .types import Ripple, DesignerSide


@dataclass
class BlockSolution:
    """
    Design results of one block of the converter (source, MacroCell, inductor
    or capacitor).

    Attributes:
        id: position of the block in the chain
        cls: class of the designer of the block
        ddrivers: design drivers of the block (InductorDDrivers, CapacitorDDrivers,
            XcellDDrivers or SourceOpPoint)
        side: side of the block with respect to the MacroCell
        components: components sized by the block, {name: component}
        ripples: HF ripples computed by the block, {name: Ripple}
        v1, i1: LF voltage and current on the HV side (left) of the block
        v2, i2: LF voltage and current on the LV side (right) of the block
    """

    id: int
    cls: Type[Any]
    ddrivers: Union[InductorDDrivers, CapacitorDDrivers, XcellDDrivers, SourceOpPoint]
    side: DesignerSide
    components: dict[str, Union[Inductor, Capacitor]] = field(default_factory=dict, repr=True)
    ripples: dict[str, Ripple] = field(default_factory=dict, repr=True)
    v2: float = 0.0
    i2: float = 0.0
    v1: float = 0.0
    i1: float = 0.0


class DesignSolution:
    """
    Design of a whole converter, as returned by DesignSolver.solve.

    Attributes:
        blocks: list of BlockSolution, in the order of the chain
        _x: inputs of all blocks at the solution of the design loop (flattened
            vector found by DesignSolver), None if the loop has no solution
    """

    def __init__(self, converter_chain):
        """
        Args:
            converter_chain: list of designers forming the converter
        """
        self.blocks = [
            BlockSolution(id, b.__class__, b.ddrivers, b.side)
            for id, b in enumerate(converter_chain)
        ]
        self._x: np.array([])

    def weight_and_losses(self):
        """
        Total mass (kg) and total losses (W) of all the components.

        The semiconductors have no mass in the models: the mass is that of the
        passive components, the losses include the semiconductors.
        """
        weight = 0
        losses = 0
        for b in self.blocks:
            for name, comp in b.components.items():
                weight += comp.weight
                losses += comp.losses
        return (weight, losses)

    @property
    def weights(self):
        """Mass of each component, {component name: mass in kg}."""
        return {k: float(v.weight) for b in self.blocks for k, v in b.components.items()}

    def get_weights(self, componentClass):
        """Mass of the components of one class (Inductor, Capacitor...),
        {component name: mass in kg}."""
        return {
            k: float(v.weight)
            for b in self.blocks
            for k, v in b.components.items()
            if isinstance(v, componentClass)
        }

    @property
    def losses(self):
        """Losses of each component, {component name: losses in W}."""
        return {k: float(v.losses) for b in self.blocks for k, v in b.components.items()}

    def get_losses(self, componentClass):
        """Losses of the components of one class (Inductor, Capacitor...),
        {component name: losses in W}."""
        return {
            k: float(v.losses)
            for b in self.blocks
            for k, v in b.components.items()
            if isinstance(v, componentClass)
        }

    @property
    def xCells(self):
        """Blocks of the MacroCells (list of BlockSolution)."""
        return [b for b in self.blocks if isinstance(b.ddrivers, XcellDDrivers)]

    @property
    def capacitors(self):
        """All the capacitors (list of Capacitor)."""
        return self.get_components(Capacitor)

    @property
    def inductors(self):
        """All the inductors (list of Inductor)."""
        return self.get_components(Inductor)

    def all_components(self):
        """All the components, {component name: component}."""
        all_comps = {}
        for b in self.blocks:
            all_comps.update(b.components)
        return all_comps

    def get_components(self, componentClass):
        """Components of one class (Inductor, Capacitor, SwCellMx...), as a list."""
        return [
            v for b in self.blocks for v in b.components.values() if isinstance(v, componentClass)
        ]

    def filter_losses(self):
        """Losses of the passive components (all components except the
        semiconductors of the MacroCells), in W."""
        return sum(
            [
                float(v.losses)
                for b in self.blocks
                for v in b.components.values()
                if not (isinstance(v, SwCellMx))
            ]
        )

    def ind_designers(self):
        """Blocks of the inductors (list of BlockSolution)."""
        return [b for b in self.blocks if isinstance(b.ddrivers, InductorDDrivers)]

    def cap_designers(self):
        """Blocks of the capacitors (list of BlockSolution)."""
        return [b for b in self.blocks if isinstance(b.ddrivers, CapacitorDDrivers)]

    def make_chain(self):
        """Rebuild the list of designers from the blocks of the solution."""
        designers = []
        for block in self.blocks:
            # the star inductors need the parameters of their MacroCell
            if block.cls.__name__ == "LStarDesigner":
                xcell_block = None
                for b in self.blocks:
                    if b.cls.__name__ == "XCellDesigner":
                        xcell_block = b
                        break

                if xcell_block:
                    from .designers.xcell_designer import kV_kF_star
                    kVstar, kFstar, _, _ = kV_kF_star(
                        xcell_block.ddrivers.nS,
                        xcell_block.ddrivers.nP,
                        1
                    )

                    designer = block.cls(
                        block.ddrivers,
                        xcell_block.ddrivers.nP,
                        kFstar,
                        kVstar
                    )
                else:
                    designer = block.cls(block.ddrivers, 1, 1.0, 1.0)
            else:
                designer = block.cls(block.ddrivers, block.side)

            designers.append(designer)
        return designers

    def print_sol(self):
        """Print the solution as a table in the terminal (rich library)."""
        from .utils.solution_printer import print_solution
        print_solution(self)
