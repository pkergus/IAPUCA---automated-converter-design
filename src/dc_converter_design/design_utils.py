from .design_drivers import DDriversFactory
from .designers.base import DesignerSide
from .design_solution import DesignSolution
from .designers.xcell_designer import fSwFinder, XCellDesigner, kV_kF_star
from .designers.source_designers import HvSourceDesigner, LvSourceDesigner
from .designers.inductor_designers import LDesigner, LStarDesigner
from .designers.capacitor_designers import CDesigner


import matplotlib.pyplot as plt


def make_dc_designer_chain(
    vHv=3300,
    vLv=1500,
    iLv=400,
    nHv=1,
    nLv=1,
    xcell={"nS": 1, "nP": 1, "fSw": 3e3},
):
    """
    define a chain of designers to design a dc/dc converter

    ΔV and ΔI are reduce to an order of magnitude when the filter order is increased

    igbt and diode have defaults values (to change it you must change the designer outside this function)

    Args:
        vHv (float): high voltage source value
        vLv (float): low voltage source value
        iLv (float): low current source value
        nHv (int, optional): high voltage filter order
        nLv (int, optional): low voltage filter order
        xcell (dict, optional) or str or None: if None use fSwFinder like if xcell='minimal'
            if xcell is a, dict keys are : xcell={'nS': , 'nP': , 'fSw'}
            if xcell is a string it could be:
                * 'minimal' (minimize the number of components)
                * 'balanced' (balance switching and conduction losses)

    Returns:
        list of designers needed to design the converter with a DesignSolver
    """
    dd_factory = DDriversFactory()
    xcell_dd = dd_factory.xcell()
    HvSource = dd_factory.hvsource()
    LvSource = dd_factory.lvsource()
    nHv = nHv if nHv >= 1 else 1
    nLv = nLv if nLv >= 1 else 1

    if isinstance(xcell, str):
        if xcell.lower() == "minimal":
            # Use fSwFinder to get nS, nP, fSw
            result = fSwFinder(
                vHv,
                iLv,
                vLv,
                xcell_dd.igbt,
                xcell_dd.diode,
                tCase=80,
                fSwMin=1e3,
                kDesignI=0.8,
                kDesignV=xcell_dd.kDesignV,
                kDesignT=0.8,
            )
            xcell_dd.nP = result["nP"]
            xcell_dd.nS = result["nS"]
            xcell_dd.fSw = result["fSw_tjMax"]
        elif xcell.lower() == "balanced":
            result = fSwFinder(
                vHv,
                iLv,
                vLv,
                xcell_dd.igbt,
                xcell_dd.diode,
                tCase=80,
                fSwMin=1e3,
                kDesignI=0.8,
                kDesignV=xcell_dd.kDesignV,
                kDesignT=0.8,
            )
            xcell_dd.nP = result["nP"]
            xcell_dd.nS = result["nS"]
            xcell_dd.fSw = result["fSw_balanced"]
        else:
            raise ValueError(f"strategy to find fSw: {xcell}, not recognized")
    elif xcell is None:
        # When xcell=None, use fSwFinder with minimal strategy
        result = fSwFinder(
            vHv,
            iLv,
            vLv,
            xcell_dd.igbt,
            xcell_dd.diode,
            tCase=80,
            fSwMin=1e3,
            kDesignI=0.8,
            kDesignV=xcell_dd.kDesignV,
            kDesignT=0.8,
        )
        xcell_dd.nP = result["nP"]
        xcell_dd.nS = result["nS"]
        xcell_dd.fSw = result["fSw_tjMax"]
    else:
        xcell_dd.nP = xcell["nP"]
        xcell_dd.nS = xcell["nS"]
        xcell_dd.fSw = xcell["fSw"]

    kVstar, kFstar, vLLVN, rVLLV = kV_kF_star(xcell_dd.nS, xcell_dd.nP, 1)
    HvSource.v = vHv
    LvSource.v = vLv
    LvSource.i = iLv
    # make the chain of designers
    converter_chain = []
    converter_chain.append(HvSourceDesigner(HvSource))
    # make Hv filter according filter order : nHv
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
    converter_chain.append(XCellDesigner(xcell_dd))
    kVstar, kFstar, _, _ = kV_kF_star(xcell_dd.nS, xcell_dd.nP, 1)
    converter_chain.append(LStarDesigner(dd_factory.inductor(), xcell_dd.nP, kFstar, kVstar))
    # make Lv filter according filter order : nLv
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


def plot_loss_and_weight(ds_sol: DesignSolution):
    """plot pie charts for losses and weight of filters"""
    labels = []
    weights = []
    losses = []
    for b in ds_sol.blocks:
        for comp in b.components.values():
            labels.append(comp.name)
            weights.append(comp.weight)
            losses.append(comp.losses)

    fig, axs = plt.subplots(1, 2)
    axs[0].pie(weights, labels=labels, autopct="%1.1f%%", explode=[0.1] * len(weights))
    axs[0].set_title("poids")
    axs[1].pie(losses, labels=labels, autopct="%1.1f%%", explode=[0.1] * len(losses))
    axs[1].set_title("pertes")

    fig.suptitle("répartitions des poids et des pertes dans les filtres")
