import numpy as np
import copy
from .base import Designer, DesignerSide, DesignConnections
from ..design_solution import BlockSolution
from ..types import Ripple
from ..components.inductor import design_inductor
from .xcell_designer import get_idx
from ..design_drivers import InductorDDrivers


class LDesigner(Designer):
    """Series inductor (paper, Section II-C).

    Receives the HF voltage ripple from the MacroCell side and the LF current;
    the inductance follows from the normalized current ripple DeltaIN, eq. (5):
        L = dV / (4 * DeltaIN * |I| * f),
    the voltage ripple received on the HV side being halved (triangular voltage
    across the inductor). The inductor is then sized by design_inductor. It
    transmits the attenuated current ripple towards the source and the LF
    voltage modified by its resistive drop.
    """

    def __init__(self, ddrivers, side: DesignerSide):
        super().__init__(ddrivers, side)
        self.inductor = None

    def design(self, inputs: DesignConnections, bs: BlockSolution) -> DesignConnections:

        if self.side == DesignerSide.HV:
            [v1] = inputs.left  # type: ignore
            [freq, v_pkpk, i2] = inputs.right  # type: ignore
            v_pkpk = float(v_pkpk)
            # TODO: may be define ripple with harmonics contents (3 harmonics)
            v_pkpk /= 2.0  # TODO: check if we do that triangle input ?

        if self.side == DesignerSide.LV:
            [freq, v_pkpk] = inputs.left  # type: ignore
            [v2, i2] = inputs.right  # type: ignore

        vRipple = Ripple(freq=freq, pkpk=float(v_pkpk))

        iRipple = Ripple(freq=vRipple.freq, pkpk=abs(float(i2)) * self.ddrivers.DeltaIN)
        self.logger.debug(f"{self.name} v:{vRipple} et i:{iRipple}")
        L = vRipple.pkpk / (4 * iRipple.pkpk * vRipple.freq)
        if isinstance(self.ddrivers, InductorDDrivers):
            self.inductor = design_inductor(
                self.ddrivers.name,
                L,
                abs(i2),  # iLdc (continuous)
                0,  # iLac (sinus)
                iRipple.pkpk / 2,  # assumed triangle amplitude
                iRipple.freq,
                self.ddrivers,
            )
        else:
            raise ValueError("inductor model {self.ddrivers.model} not recognized")

        bs.components[self.name] = self.inductor
        bs.ripples[self.name] = iRipple

        if self.side == DesignerSide.HV:
            # G
            v2 = v1 - self.inductor.esr * i2
            i1 = i2
            bs.i1 = i1
            bs.i2 = float(i2)
            bs.v1 = v1
            bs.v2 = v2

            return DesignConnections(
                left=np.array([iRipple.freq, iRipple.pkpk, i1]), right=np.array([v2])
            )
        if self.side == DesignerSide.LV:
            # ABCD
            v1 = v2 + self.inductor.esr * i2
            i1 = i2
            bs.i1 = i1
            bs.i2 = float(i2)
            bs.v1 = v1
            bs.v2 = v2
            return DesignConnections(
                left=np.array([v1, i1]), right=np.array([iRipple.freq, iRipple.pkpk])
            )
        raise ValueError(f"side {self.side} is unknown")

    def __repr__(self):
        return f"[{self.name} ΔIN={self.ddrivers.DeltaIN}]"


    def x0(self, designer_chain):
        vhv, vlv, ilv = self._get_op(designer_chain)
        idx, idx_cell = get_idx(self, designer_chain)
        if self.side == DesignerSide.HV:
            i2 = vlv * ilv / vhv
            ihv_ripple = designer_chain[idx_cell].iHvRipple(ilv)
            DeltaVN = designer_chain[idx + 1].ddrivers.DeltaVN
            v_ripple = Ripple(ihv_ripple.freq, DeltaVN * vhv)
            return DesignConnections(
                left=np.array([vhv]), right=np.array([v_ripple.freq, v_ripple.pkpk, i2])
            )
        if self.side == DesignerSide.LV:
            vlv_ripple = designer_chain[idx_cell].vLvRipple(vhv)
            if idx - idx_cell == 1:
                # TODO: not sure....
                v_ripple = vlv_ripple
            else:
                DeltaVN = designer_chain[idx - 1].ddrivers.DeltaVN
                v_ripple = Ripple(vlv_ripple.freq, DeltaVN * vlv)
            return DesignConnections(
                left=np.array([v_ripple.freq, v_ripple.pkpk]), right=np.array([vlv, ilv])
            )


class LStarDesigner(LDesigner):
    """Star inductors of the MacroCell: one inductor per leg (nP), each sized as a
    series inductor carrying I / nP. The ripple of their summed current,
    reduced in amplitude (kVstar) and increased in frequency (kFstar) by the
    interleaving, is passed on to the LV filter."""

    def __init__(self, ddrivers, nP, kFstar, kVstar):
        super().__init__(ddrivers, DesignerSide.LV)
        self.nP = nP
        self.kVstar = kVstar
        self.kFstar = kFstar
        self.inductor = None

    def design(self, inputs: DesignConnections, bs: BlockSolution) -> DesignConnections:

        [freq, v_pkpk] = inputs.left
        [v2, i2] = inputs.right  # we are in LV side
        v_pkpk = float(v_pkpk)
        v_pkpk = v_pkpk if v_pkpk > 0.0 else 0.0
        vRipple = Ripple(freq, v_pkpk)
        outputs = super().design(
            DesignConnections([vRipple.freq, vRipple.pkpk], [v2, i2 / self.nP]), bs
        )

        sumi1Ripple = Ripple(
            freq=vRipple.freq * self.kFstar,
            pkpk=self.ddrivers.DeltaIN * abs(i2) / self.nP * self.kVstar,
        )

        bs.ripples[self.name] = sumi1Ripple
        # we remove initial inductor design
        del bs.components[self.name]
        # we add nP inductor named "name_kP"
        for kP in range(1, self.nP + 1):
            ind = copy.deepcopy(self.inductor)
            ind.name = self.name + f"_{kP}"
            bs.components[ind.name] = ind
        bs.v1 = outputs.left[0]
        outputs.left[1] = outputs.left[1] * self.nP
        bs.i1 = outputs.left[1]
        bs.i2 = i2  # ds.i1[self.name]
        bs.v2 = v2
        # TODO: re-think about v drop due to np inductors
        return DesignConnections(
            left=outputs.left, right=np.array([sumi1Ripple.freq, sumi1Ripple.pkpk])
        )
