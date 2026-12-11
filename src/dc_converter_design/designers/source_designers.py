import numpy as np
from .base import Designer, DesignerSide, DesignConnections
from ..design_solution import BlockSolution
from .capacitor_designers import CDesigner
from ..types import Ripple
from .xcell_designer import get_idx


class HvSourceDesigner(Designer):
    """HV source: imposes its voltage; it receives the HF current ripple and
    the LF current from the HV filter."""

    def __init__(self, ddrivers, side=DesignerSide.HV):
        super().__init__(ddrivers, side)

    def design(self, inputs: DesignConnections, bs: BlockSolution) -> DesignConnections:
        bs.i1 = 0.0
        bs.v1 = 0.0
        bs.i2 = self.ddrivers.i
        bs.v2 = self.ddrivers.v
        return DesignConnections(left=np.array([0.0]), right=np.array([self.ddrivers.v]))

    def xsize(self):
        """no input"""
        # in left : 0, in right: freq, pkpk, i2
        return (1, 3)

    def ysize(self):
        """ """
        # out left : 0, out right: v1
        return (1, 1)

    def x0(self, designer_chain):
        """ """
        vhv, vlv, ilv = self._get_op(designer_chain)
        idx, idx_cell = get_idx(self, designer_chain)
        i2 = (vlv * ilv) / vhv
        i_hv_ripple = designer_chain[idx_cell].iHvRipple(ilv)
        # the ripple depends on the next block (a capacitor sets a voltage ripple)
        next_designer = designer_chain[idx + 1]
        if isinstance(next_designer, CDesigner):
            ripple = Ripple(i_hv_ripple.freq, next_designer.ddrivers.DeltaVN * vhv)
        elif hasattr(next_designer.ddrivers, "DeltaIN"):
            ripple = Ripple(i_hv_ripple.freq, next_designer.ddrivers.DeltaIN * i2)
        else:
            # another block: the ripple of the MacroCell is a rough guess
            ripple = i_hv_ripple
        return DesignConnections(
            left=np.array([0.0]), right=np.array([ripple.freq, ripple.pkpk, i2])
        )
        # return DesignConnections(left=np.array([0.0]), right=np.array([0.0, 0.0, 0.0]))

    def __repr__(self):
        return f"[{self.name} source, vHv={self.ddrivers.v}, iHv={self.ddrivers.i}]"


class LvSourceDesigner(Designer):
    """LV source: imposes its voltage and current (the operating point); a
    negative current means that the power flows from the LV to the HV side."""

    def __init__(self, ddrivers, side=DesignerSide.LV):
        super().__init__(ddrivers, side)

    def design(self, inputs: DesignConnections, bs: BlockSolution) -> DesignConnections:
        bs.i1 = self.ddrivers.i
        bs.v1 = self.ddrivers.v
        bs.i2 = 0.0
        bs.v2 = 0.0

        return DesignConnections(
            left=np.array([self.ddrivers.v, self.ddrivers.i]), right=np.array([0.0])
        )

    def xsize(self):
        """no input"""
        # in left: [freq, ripple], in right: [0]
        return (2, 1)

    def ysize(self):
        """ """
        # out left : [v2, i2], out right: [0]
        return (2, 1)

    def x0(self, designer_chain):
        """no impact"""
        # HACK: we do not know the ripple which comes from the previous block
        vhv, vlv, ilv = self._get_op(designer_chain)
        idx, idx_cell = get_idx(self, designer_chain)
        v_lv_ripple = designer_chain[idx_cell].vLvRipple(vhv)
        # the ripple depends on the previous block (a capacitor sets a voltage ripple)
        prev_designer = designer_chain[idx - 1]
        if isinstance(prev_designer, CDesigner):
            ripple = Ripple(v_lv_ripple.freq, prev_designer.ddrivers.DeltaVN * vlv)
        elif hasattr(prev_designer.ddrivers, "DeltaIN"):
            ripple = Ripple(v_lv_ripple.freq, prev_designer.ddrivers.DeltaIN * ilv)
        else:
            # another block: the ripple of the MacroCell is a rough guess
            ripple = v_lv_ripple

        # but we can guess the frequency
        return DesignConnections(left=np.array([ripple.freq, ripple.pkpk]), right=np.array([0.0]))
        # return DesignConnections(left=np.array([0.0, 0.0]), right=np.array([0.0]))

    def __repr__(self):
        return f"[{self.name} source, vLv={self.ddrivers.v}, iLv={self.ddrivers.i}]"
