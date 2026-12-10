"""Construction of the chain of design blocks of a single-stage DC-DC converter."""

from .design_drivers import DDriversFactory
from .designers.base import DesignerSide
from .designers.capacitor_designers import CDesigner
from .designers.inductor_designers import LDesigner, LStarDesigner
from .designers.source_designers import HvSourceDesigner, LvSourceDesigner
from .designers.xcell_designer import XCellDesigner, kV_kF_star


def make_dc_designer_chain(
    vHv=3300,
    vLv=1500,
    iLv=400,
    nHv=1,
    nLv=1,
    xcell={"nS": 1, "nP": 1, "fSw": 3e3},
):
    """Chain of design blocks of a DC-DC converter, from the HV to the LV source:

        HV source - HV filter - MacroCell - star inductors - LV filter - LV source

    The HV filter of order nHv alternates shunt capacitors and series inductors
    from the MacroCell towards the HV source (order 1: C; order 2: L, C; ...). On
    the LV side, the nP star inductors of the MacroCell form the first element;
    the LV filter of order nLv then alternates shunt capacitors and series
    inductors towards the LV source (order 2: C; order 3: C, L; ...).

    The design drivers take the default values of DDriversFactory; the ripple of
    each additional filter stage is divided by 10. The semiconductors are those
    of DDriversFactory.xcell (they can be changed on the MacroCell design drivers).

    Args:
        vHv (float): voltage of the HV source (V)
        vLv (float): voltage of the LV source (V)
        iLv (float): current of the LV source (A); negative when the power flows
            from the LV to the HV side
        nHv (int): order of the HV filter (>= 1)
        nLv (int): order of the LV filter, star inductors included (>= 1)
        xcell (dict): MacroCell, {"nS": cells in series, "nP": legs in parallel,
            "fSw": switching frequency (Hz)}

    Returns:
        list of designers, to be solved with a DesignSolver
    """
    dd_factory = DDriversFactory()
    xcell_dd = dd_factory.xcell()
    HvSource = dd_factory.hvsource()
    LvSource = dd_factory.lvsource()
    nHv = nHv if nHv >= 1 else 1
    nLv = nLv if nLv >= 1 else 1

    xcell_dd.nP = xcell["nP"]
    xcell_dd.nS = xcell["nS"]
    xcell_dd.fSw = xcell["fSw"]
    HvSource.v = vHv
    LvSource.v = vLv
    LvSource.i = iLv

    converter_chain = [HvSourceDesigner(HvSource)]
    # HV filter, built from the MacroCell towards the source, then reversed
    hvFilter = []
    n = 1
    while n <= nHv:
        if n % 2 == 0:
            ldd = dd_factory.inductor()
            ldd.DeltaIN /= 10 ** ((n - 1) // 2)
            hvFilter.append(LDesigner(ldd, DesignerSide.HV))
        else:
            cdd = dd_factory.capacitor()
            cdd.DeltaVN /= 10 ** ((n - 1) // 2)
            hvFilter.append(CDesigner(cdd, DesignerSide.HV))
        n += 1
    converter_chain.extend(hvFilter[-1::-1])
    # MacroCell and its star inductors
    converter_chain.append(XCellDesigner(xcell_dd))
    kVstar, kFstar, _, _ = kV_kF_star(xcell_dd.nS, xcell_dd.nP, 1)
    converter_chain.append(LStarDesigner(dd_factory.inductor(), xcell_dd.nP, kFstar, kVstar))
    # LV filter (order 1: the star inductors only)
    n = 1
    while n <= nLv:
        if n % 2 == 0:
            cdd = dd_factory.capacitor()
            cdd.DeltaVN /= 10 ** ((n - 1) // 2)
            converter_chain.append(CDesigner(cdd, DesignerSide.LV))
        elif n > 1:
            ldd = dd_factory.inductor()
            ldd.DeltaIN /= 10 ** ((n - 1) // 2)
            converter_chain.append(LDesigner(ldd, DesignerSide.LV))
        n += 1
    converter_chain.append(LvSourceDesigner(LvSource))
    return converter_chain
