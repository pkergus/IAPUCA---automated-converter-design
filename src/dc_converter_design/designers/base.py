import numpy as np
from abc import abstractmethod
from ..design_solution import BlockSolution
from ..types import DesignConnections, DesignerSide

import logging


class Designer:
    """Base class of the design blocks (paper, Section II and eq. (9)).

    A design block is a two-port: an HV-side port (left) and an LV-side port
    (right). The design solver calls design(inputs, bsol) with the values
    received on both ports; the block sizes its components from them and from
    its design drivers (self.ddrivers), stores its results in bsol (components,
    ripples, LF voltages and currents) and returns the values it sends to its
    neighbours. Two flows run through the chain: LF voltages and currents from
    the sources to the MacroCell, HF ripples (frequency and peak-to-peak
    amplitude) from the MacroCell to the sources.

    A new block defines design(), xsize() and ysize() (the number of values
    received and sent on each port) and x0(), an initial guess of its inputs.
    The defaults below are those of a filter element (inductor or capacitor):

        HV side:  receives [v1] (left) and [freq, pkpk, i2] (right),
                  sends [freq, pkpk, i1] (left) and [v2] (right)
        LV side:  receives [freq, pkpk] (left) and [v2, i2] (right),
                  sends [v1, i1] (left) and [freq, pkpk] (right)
    """

    # continuous design drivers of the block to optimize: names of attributes of
    # self.ddrivers, read by optim_dc_design.get_params. The blocks of the library
    # (inductors, capacitors, MacroCell) are handled there; a new block lists its
    # own drivers here, e.g. optim_params = ("jTarget",).
    optim_params: tuple[str, ...] = ()

    def __init__(self, ddriver, side: DesignerSide):
        self.ddrivers = ddriver
        self.side = side
        self.logger = logging.getLogger(self.__class__.__name__)

    @property
    def name(self):
        return self.ddrivers.name

    @abstractmethod
    def design(self, inputs: DesignConnections, bsol: BlockSolution) -> DesignConnections:
        """Size the components of the block from the inputs received on its two
        ports; store the results in bsol and return the outputs of both ports."""

    def xsize(self):
        """Number of values received on the left and right ports (filter element)."""
        if self.side == DesignerSide.HV:
            # input left: v1, input right: [freq, pkpk, i2]
            return (1, 3)
        if self.side == DesignerSide.LV:
            # input left: [freq, pkpk], input right: [v2, i2]
            return (2, 2)

    def ysize(self):
        """Number of values sent on the left and right ports (filter element)."""
        if self.side == DesignerSide.HV:
            # output left: [freq, pkpk, i1], output right: [v2]
            return (3, 1)
        if self.side == DesignerSide.LV:
            # output left: [freq, pkpk], output right: [v1, i1]
            return (2, 2)

    def x0(self, designer_chain):
        """
        Initial guess of the inputs of the block, for the design solver.
        """
        if self.side == DesignerSide.HV:
            # [v1] = inputs.left  # type: ignore
            # [freq, pkpk, i2] = inputs.right  # type: ignore
            return DesignConnections(left=np.array([1.0]), right=np.array([1.0, 1.0, 1.0]))
        elif self.side == DesignerSide.LV:
            # [freq, pkpk] = inputs.left  # type: ignore
            # [v2, i2] = inputs.right  # type: ignore
            return DesignConnections(left=np.array([1.0, 1.0]), right=np.array([1.0, 1.0]))
        else:
            return DesignConnections(left=np.array([1.0]), right=np.array([1.0, 1.0]))

    def _get_op(self, designer_chain):

        vhv = designer_chain[0].ddrivers.v
        vlv = designer_chain[-1].ddrivers.v
        ilv = designer_chain[-1].ddrivers.i

        return (vhv, vlv, ilv)

    def __repr__(self):
        return f"Designer[{self.name}]"

