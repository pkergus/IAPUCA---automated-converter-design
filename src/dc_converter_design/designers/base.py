import numpy as np
from abc import abstractmethod
from ..design_solution import BlockSolution
from ..types import DesignConnections, DesignerSide

import logging


class Designer:

    def __init__(self, ddriver, side: DesignerSide):
        self.ddrivers = ddriver
        self.side = side
        self.logger = logging.getLogger(self.__class__.__name__)

    @property
    def name(self):
        return self.ddrivers.name

    @abstractmethod
    def design(self, inputs: DesignConnections, bsol: BlockSolution) -> DesignConnections:
        """get inputs and blocksolution and return outputs,
        Blocksolution is a reference to store internal calculations of design
        """

    def xsize(self):
        """return size of left input vector and right input vector
        in most case, it should be that (except for Sources and Xcell)
        """
        if self.side == DesignerSide.HV:
            # input left: v1, input right: [freq, pkpk, i2]
            return (1, 3)
        if self.side == DesignerSide.LV:
            # input left: [freq, pkpk], input right: [v2, i2]
            return (2, 2)

    def ysize(self):
        """return size of left input vector and right input vector
        in most case, it should be that (except for Sources and Xcell)
        """
        if self.side == DesignerSide.HV:
            # output left: [freq, pkpk, i1], output right: [v2]
            return (3, 1)
        if self.side == DesignerSide.LV:
            # output left: [freq, pkpk], output right: [v1, i1]
            return (2, 2)

    def x0(self, designer_chain):
        """
        Génère une valeur initiale x0 pour les designers L et C.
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

    def summarize(self, width=10):
        text = str(self.ddrivers)
        return text
