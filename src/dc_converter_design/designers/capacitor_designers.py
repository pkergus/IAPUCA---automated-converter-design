import numpy as np
from .base import Designer, DesignerSide, DesignConnections
from ..design_solution import BlockSolution
from ..types import Ripple
from ..components.capacitor import design_capacitor
from .xcell_designer import get_idx


class CDesigner(Designer):
    """Shunt capacitor (paper, Section II-D).

    Receives the HF current ripple from the MacroCell side and the LF voltage;
    the capacitance follows from the normalized voltage ripple DeltaVN, eq. (8):
        C = dI / (4 * DeltaVN * |V| * f).
    The capacitor is then obtained by scaling a root capacitor (design_capacitor).
    The LF voltage and current are transmitted unchanged.
    """

    def __init__(self, ddrivers, side: DesignerSide):
        super().__init__(ddrivers, side)
        self.capacitor = None

    def design(self, inputs: DesignConnections, bs: BlockSolution) -> DesignConnections:

        if self.side == DesignerSide.HV:
            [v1] = inputs.left
            [freq, i_pkpk, i2] = inputs.right
            self.logger.debug(
                {
                    self.name + "_v1": v1,
                    self.name + "_freq": freq,
                    self.name + "_i_pkpk": i_pkpk,
                    self.name + "_i2": i2,
                }
            )
            v2 = v1

        if self.side == DesignerSide.LV:
            [freq, i_pkpk] = inputs.left
            [v2, i2] = inputs.right
            v1 = v2

        iRipple = Ripple(freq, i_pkpk)
        vRipple = Ripple(freq=iRipple.freq, pkpk=abs(v2) * self.ddrivers.DeltaVN)

        self.logger.debug(f"{self.name} v:{vRipple} et i:{iRipple}")

        C = iRipple.pkpk / (4 * vRipple.pkpk * iRipple.freq)

        self.capacitor = design_capacitor(
            self.ddrivers.name,
            C,
            v2 + vRipple.pkpk / 2,
            iRipple.pkpk / (2 * np.sqrt(2)),
            self.ddrivers,
        )
        bs.components[self.name] = self.capacitor
        bs.ripples[self.name] = vRipple
        epr = np.inf  # equivalent parallel resistor

        i1 = i2 + v2 / epr
        bs.i1 = i1
        bs.i2 = i2
        bs.v1 = v1
        bs.v2 = v2

        if self.side == DesignerSide.HV:
            return DesignConnections(
                left=np.array([vRipple.freq, vRipple.pkpk, i1]), right=np.array([v2])
            )
        elif self.side == DesignerSide.LV:
            return DesignConnections(
                left=np.array([v1, i1]), right=np.array([vRipple.freq, vRipple.pkpk])
            )
        else:
            raise ValueError(f"side: {self.side} is unknown")

    def __repr__(self):
        return f"[{self.name} ΔVN={self.ddrivers.DeltaVN}]"


    def x0(self, designer_chain):
        # HACK: we assume designer chain sorted and 0: vHv source, -1: vLv source
        vhv, vlv, ilv = self._get_op(designer_chain)
        idx, idx_cell = get_idx(self, designer_chain)
        if self.side == DesignerSide.HV:
            i2 = vlv * ilv / vhv
            ihv_ripple = designer_chain[idx_cell].iHvRipple(ilv)
            if idx_cell - idx == 1:
                i_ripple = ihv_ripple
            else:
                DeltaIN = designer_chain[idx + 1].ddrivers.DeltaIN
                i_ripple = Ripple(ihv_ripple.freq, DeltaIN * i2)
            return DesignConnections(
                left=np.array([vhv]), right=np.array([i_ripple.freq, i_ripple.pkpk, i2])
            )
        if self.side == DesignerSide.LV:
            vlv_ripple = designer_chain[idx_cell].vLvRipple(vhv)
            DeltaIN = designer_chain[idx - 1].ddrivers.DeltaIN
            i_ripple = Ripple(vlv_ripple.freq, DeltaIN * ilv)
            return DesignConnections(
                left=np.array([i_ripple.freq, i_ripple.pkpk]), right=np.array([vlv, ilv])
            )
