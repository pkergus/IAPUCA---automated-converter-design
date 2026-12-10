import numpy as np
from .base import Designer, DesignerSide, DesignConnections
from ..design_solution import BlockSolution
from ..types import Ripple
from ..components.switches import SwCellMx
from ..components.capacitor import design_capacitor


def designCfly(vHv, iLv, xCell_dd):
    # Design of Flying Capacitors
    # sizing depends on the current magnitude only (iLv < 0 when power flows LV -> HV)
    iLv = abs(iLv)
    vMaxSC = xCell_dd.kDesignV * xCell_dd.vRatingSC
    if xCell_dd.nS <= 2:
        maxPkPkVcFlyRippleForVcellMax = 2 * (vMaxSC - vHv / xCell_dd.nS)
    else:
        maxPkPkVcFlyRippleForVcellMax = vMaxSC - vHv / xCell_dd.nS

    # dutyCfly = min( specs.vLVop ./ specs.vHVop, 1 / specs.nS )
    dutyCfly = 1 / xCell_dd.nS
    # caps required to respect vMaxSC at  operating point
    cFlyReqSC = iLv / xCell_dd.nP * (dutyCfly / xCell_dd.fSw) / (maxPkPkVcFlyRippleForVcellMax)
    # caps required to limlit pkpkRipple to pkpkVcFlyN * max(vHVdesign) at  operating point
    cFlyReqRip = (
        iLv / xCell_dd.nP * (dutyCfly / xCell_dd.fSw) / (xCell_dd.cFly.DeltaVN * vHv / xCell_dd.nS)
    )
    # final choice cFly matching both requirements
    cFly_value = np.maximum(cFlyReqSC, cFlyReqRip)
    # one flying capacitor per series level in each of the nP legs, as in the PLECS
    # C-script: RMS current of each one = iLv / nP * sqrt(2 / nS) (shifted control:
    # the leg current flows through it at most 2 Tsw / nS)
    iRMS = iLv / xCell_dd.nP * np.sqrt(2 / xCell_dd.nS)
    cFlys = {}
    for kScell in range(1, xCell_dd.nS):
        vPk = kScell * vHv / xCell_dd.nS
        for kP in range(1, xCell_dd.nP + 1):
            cname = f"cFly{kScell}" + (f"_{kP}" if xCell_dd.nP > 1 else "")
            cFlys[cname] = design_capacitor(cname, cFly_value, vPk, iRMS, xCell_dd.cFly)

    return cFlys


def get_idx(designer, designer_chain):
    idx = None
    for k, d in enumerate(designer_chain):
        if d == designer:
            idx = k
        if isinstance(d, XCellDesigner):
            idx_cell = k
    return idx, idx_cell


class XCellDesigner(Designer):
    def __init__(self, ddrivers, side=DesignerSide.XCELL):
        super().__init__(ddrivers, side=side)
        self.cFlys = []

    @property
    def igbt(self):
        return self.ddrivers.igbt

    @property
    def diode(self):
        return self.ddrivers.diode

    def design(self, inputs: DesignConnections, bs: BlockSolution) -> DesignConnections:

        [v1] = inputs.left
        [v2, i2] = inputs.right
        # vHv: float, vLv: float, iLv: float

        i1 = v2 * i2 / v1

        bs.i1 = i1
        bs.i2 = i2
        bs.v1 = v1
        bs.v2 = v2

        iRipple = self.iHvRipple(i2)

        _, _, vLLVN, rVLLV = kV_kF_star(self.ddrivers.nS, self.ddrivers.nP, 1)

        # TODO: DESIGN check vLLVN * vHv ! check with plecs
        vRipple = self.vLvRipple(v1)

        self.cFlys = designCfly(v1, i2, self.ddrivers)
        bs.components.update(self.cFlys)
        bs.ripples["i_" + self.name] = iRipple
        bs.ripples["v_" + self.name] = vRipple

        return DesignConnections(
            left=np.array([iRipple.freq, iRipple.pkpk, i1]),
            right=np.array([vRipple.freq, vRipple.pkpk]),
        )

    def x0(self, designer_chain):
        vhv, vlv, ilv = self._get_op(designer_chain)
        return DesignConnections(left=np.array([vhv]), right=np.array([vlv, ilv]))
        # return DesignConnections(left=np.array([1.0]), right=np.array([1.0, 1.0]))

    def xsize(self):
        # input left: [v1], input right: [v2, i2]
        return (1, 2)

    def ysize(self):
        # output left: [freq, i1pkpk, i1], output right: [freq, v2pkpk]
        return (3, 2)

    def __repr__(self):
        return f"[xCell nP={self.ddrivers.nP}, nS={self.ddrivers.nS}, fSw={self.ddrivers.fSw / 1000}kHz]"

    def summarize(self):
        if self.cFlys:
            first = next(iter(self.cFlys.values()))  # cFly1, or cFly1_1 with nP legs
            return super().summarize() + f"\ncFly={first.value:.3g}F"
        else:
            return super().summarize()

    def iHvRipple(self, i2):
        return Ripple(freq=self.ddrivers.nP * self.ddrivers.fSw, pkpk=abs(i2) / self.ddrivers.nP)

    def vLvRipple(self, v1):
        _, _, vLLVN, rVLLV = kV_kF_star(self.ddrivers.nS, self.ddrivers.nP, 1)
        return Ripple(freq=rVLLV * self.ddrivers.fSw, pkpk=vLLVN * abs(v1))

    def losses(self, vHv, vLv, iLv):
        # cell_losses = namedtuple("cell_losses", ["conduction", "switching"])
        # FIX: should be in SwCellMx
        iSwitch = abs(iLv / self.ddrivers.nP)
        vSwitch = vHv / self.ddrivers.nS
        switching_losses = self.ddrivers.fSw * (
            self.ddrivers.igbt.eOn(iSwitch, vSwitch, self.igbt.tjMax)
            + self.ddrivers.igbt.eOff(iSwitch, vSwitch, self.igbt.tjMax)
            + self.ddrivers.diode.eOff(iSwitch, -vSwitch, self.diode.tjMax)
        )
        # cond_losses
        duty = vLv / vHv
        if iLv >= 0:
            conduction_losses = self.igbt.vDrop(
                iSwitch, self.igbt.tjMax
            ) * iSwitch * duty + self.diode.vDrop(iSwitch, self.diode.tjMax) * iSwitch * (1 - duty)
        else:
            conduction_losses = (
                self.igbt.vDrop(iSwitch, self.igbt.tjMax) * iSwitch * (1 - duty)
                + self.diode.vDrop(iSwitch, self.diode.tjMax) * iSwitch * duty
            )

        losses = self.ddrivers.nS * self.ddrivers.nP * (switching_losses + conduction_losses)
        return SwCellMx(
            self.name,
            self.ddrivers.nS,
            self.ddrivers.nP,
            self.ddrivers.igbt,
            self.ddrivers.diode,
            losses=losses,
            weight=0.0,
            conduction_losses=conduction_losses,
            switching_losses=switching_losses,
        )


def kV_kF_star(nS: int, nP: int, seqControl: int):
    """
    returns:
        kVstar(float) :
        kFstar(float) :
        vLLvN(float) :
        rang_hmax_vLLv (float):
    """
    nS = int(nS)
    nP = int(nP)
    nCell = nS * nP
    iS = np.cumsum(np.ones((nS, nP)), axis=0)
    iP = np.cumsum(np.ones((nS, nP)), axis=1)
    cellPhases = np.zeros((nS, nP))
    match seqControl:
        case 1:
            cellPhases = np.mod((iP - 1) * nS + (iS - 1) * nP, nCell)
        case 2:
            cellPhases = np.mod((iS - 1) + (iP - 1) * nS, nCell)
        case 3:
            cellPhases = np.mod((iP - 1) + (iS - 1) * nP, nCell)
        case _:
            raise ValueError("other controlSeq not implemented")

    # harmonics can appear betwen fSw and nCell*fSw, depending control seq
    harmonics = np.arange(1, nCell + 1)
    # matrix of complex phase for each leg of the macrocell
    M = np.exp(1j * 2 * np.pi * harmonics[:, np.newaxis, np.newaxis] / nCell * cellPhases)
    vLLv = (
        1
        / (harmonics * nS)
        # sum on nSeries and get max among nP
        * np.max(np.abs(np.sum(M, axis=1)), axis=-1)
    )
    rang_hmax_vLLv = int(np.argmax(vLLv / harmonics))
    vLLvN = vLLv[rang_hmax_vLLv]

    vCLv = 1 / harmonics / nS / nP * np.abs(np.sum(M, axis=(1, 2)))  # sum on nS and nR
    rang_hmax_vCLv = int(np.argmax(vCLv / harmonics**2))
    vCLvN = vCLv[rang_hmax_vCLv]
    # ??
    kVstar = (vCLvN / (rang_hmax_vCLv + 1)) * nCell / vLLvN
    # ??
    kFstar = (rang_hmax_vCLv + 1) / (rang_hmax_vLLv + 1)
    return kVstar, kFstar, vLLvN, (rang_hmax_vLLv + 1)


def fSwFinder(
    vHv, iLv, vLv, igbt, diode, tCase=80, fSwMin=1e3, kDesignI=0.8, kDesignV=0.8, kDesignT=0.8
):
    """
    compute minimal values of nS, nP and fSw to do not exceed tCase and for fSw > fSwMin
    or to balance conduction and switching losses

    return: dict('nS', 'nP', 'fSw_tjMax', 'fSw_balance')
    """
    # WARN: manage only DC case
    # WARN: for fSw balance strategy could we authorized nP to grow ?
    vMax = max(igbt.vMax, diode.vMax)
    nS_min = int(np.ceil(vHv / (vMax * kDesignV)))
    nP = 0
    fsw_tjMax = 0.0
    duty = vLv / vHv
    vSwitch = vHv / nS_min
    vHvt = vSwitch
    vHvd = -vSwitch

    while fsw_tjMax < fSwMin:
        # for k in range(2):
        nP += 1
        iSwitch = iLv / nP
        if iLv > 0:
            iLvOut = iSwitch
            # igbt top and diode bot
            igbt_cond = igbt.vDrop(iLvOut, igbt.tjMax) * iLvOut * duty
            diode_cond = diode.vDrop(iLvOut, diode.tjMax) * iLvOut * (1 - duty)

            igbt_eon = igbt.eOn(iLvOut, vHvt, igbt.tjMax)
            igbt_eoff = igbt.eOff(iLvOut, vHvt, igbt.tjMax)
            diode_eoff = diode.eOff(iLvOut, vHvd, diode.tjMax)
        else:
            iLvIn = -iSwitch
            # igbt bot and diode top
            igbt_cond = igbt.vDrop(iLvIn, igbt.tjMax) * iLvIn * (1 - duty)
            diode_cond = diode.vDrop(iLvIn, diode.tjMax) * iLvIn * duty

            igbt_eon = igbt.eOn(iLvIn, vHvt, igbt.tjMax)
            igbt_eoff = igbt.eOff(iLvIn, vHvt, igbt.tjMax)
            diode_eoff = diode.eOff(iLvIn, vHvd, diode.tjMax)

        igbt_esw = igbt_eon + igbt_eoff
        diode_esw = diode_eoff

        # WARN: check it's min of max !
        tjMax = kDesignT * min(igbt.tjMax, diode.tjMax)
        if tjMax < tCase:
            raise ValueError(f"tCase {tCase:.0f}°C upper than kDesignT x tjMax: {tjMax:.0f}°C")
        igbt_max_losses = (tjMax - tCase) / igbt.rThDc
        diode_max_losses = (tjMax - tCase) / diode.rThDc

        fsw_arr = np.zeros(2)
        fsw_arr[0] = (igbt_max_losses - igbt_cond) / igbt_esw
        fsw_arr[1] = (diode_max_losses - diode_cond) / diode_esw
        fsw_bal = (igbt_cond + diode_cond) / (igbt_esw + diode_esw)
        fsw_tjMax = np.min(fsw_arr)
        fsw_bal = np.min([fsw_tjMax, fsw_bal])
    return {"nS": nS_min, "nP": nP, "fSw_tjMax": float(fsw_tjMax), "fSw_balanced": float(fsw_bal)}
