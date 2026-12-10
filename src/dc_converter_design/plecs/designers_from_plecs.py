from ..designers.base import Designer, DesignerSide
from ..design_drivers import XcellDDrivers, InductorDDrivers, CapacitorDDrivers, SourceOpPoint
from ..databases import coreDb, capaDb, COPPER_WINDING
from ..designers import (
    XCellDesigner,
    kV_kF_star,
    LDesigner,
    LStarDesigner,
    HvSourceDesigner,
    LvSourceDesigner,
    CDesigner,
)
from ..databases.switch_db import Igbt, Diode
from .config import MODEL


def get_core_by_ref(ref):
    for c in coreDb.cores:
        if c.ref.lower() == ref.strip().lower():
            return c
    raise ValueError(f"{ref} not found in coreDb")


def get_cap_by_ref(ref):
    for c in capaDb.capas:
        if c.ref.lower() == ref.strip().lower():
            return c
    raise ValueError(f"{ref} not found in capaDb")


# retrieve designer chain


def get_designer_chain_from_plecs(plecs, model: str) -> list[Designer]:
    """get the designer chain to make the design with dc_converter_desing module"""
    # Récupération des données depuis plecs
    vOPHV = float(plecs.get(f"{model}/source1", "vOP"))
    iOPLV = float(plecs.get(f"{model}/source2", "iOP"))
    vOPLV = float(plecs.get(f"{model}/source2", "vOP"))

    # Sources
    # i à adapter si nécessaire
    HvSource = SourceOpPoint(name="HV", v=vOPHV, i=0.0)
    LvSource = SourceOpPoint(name="LV", v=vOPLV, i=iOPLV)

    # Inducteurs
    inductor_L1 = InductorDDrivers(
        name="L1",
        DeltaIN=float(plecs.get(f"{model}/macroCell", "deltaI_N")),
        Btarget=float(plecs.get(f"{model}/macroCell", "Btarget")),
        jTarget=float(plecs.get(f"{model}/macroCell", "jTarget"))/1e6,
        Kw=float(plecs.get(f"{model}/macroCell", "Kw")),
        core_props=get_core_by_ref(plecs.get(f"{model}/macroCell", "matMag")),
        winding_props=COPPER_WINDING,
    )

    inductor_L2 = InductorDDrivers(
        name="L2",
        DeltaIN=float(plecs.get(f"{model}/LV filter", "deltaI_N2")),
        Btarget=float(plecs.get(f"{model}/LV filter", "Btarget2")),
        jTarget=float(plecs.get(f"{model}/LV filter", "jTarget2"))/1e6,
        Kw=float(plecs.get(f"{model}/LV filter", "Kw2")),
        core_props=get_core_by_ref(plecs.get(f"{model}/LV filter", "matMag")),
        winding_props=COPPER_WINDING,
    )

    inductor_LHV = InductorDDrivers(
        name="LHV",
        DeltaIN=float(plecs.get(f"{model}/HV filter (DC only)", "deltaI_N")),
        Btarget=float(plecs.get(f"{model}/HV filter (DC only)", "Btarget")),
        jTarget=float(plecs.get(f"{model}/HV filter (DC only)", "jTarget"))/1e6,
        Kw=float(plecs.get(f"{model}/HV filter (DC only)", "Kw")),
        core_props=get_core_by_ref(plecs.get(f"{model}/HV filter (DC only)", "matMag")),
        winding_props=COPPER_WINDING,
    )

    # Capacités
    capacitor_C1 = CapacitorDDrivers(
        name="C1",
        DeltaVN=float(plecs.get(f"{model}/LV filter", "deltaV_N1")),
        techno=get_cap_by_ref(plecs.get(f"{model}/LV filter", "refRootCap")),
    )

    capacitor_C2 = CapacitorDDrivers(
        name="C2",
        DeltaVN=float(plecs.get(f"{model}/LV filter", "deltaV_N2")),
        techno=get_cap_by_ref(plecs.get(f"{model}/LV filter", "refRootCap")),
    )

    capacitor_CHV = CapacitorDDrivers(
        name="CHV",
        DeltaVN=float(plecs.get(f"{model}/HV filter (DC only)", "deltaV_N")),
        techno=get_cap_by_ref(plecs.get(f"{model}/HV filter (DC only)", "refRootCap")),
    )

    # Cellule X
    fSw = float(plecs.get(f"{model}/macroCell", "fSw"))
    nS = int(plecs.get(f"{model}/macroCell", "nS"))
    nP = int(plecs.get(f"{model}/macroCell", "nP"))
    # display(f"{nS=}, {nP=}, {fSw=:.3f}")
    kVstar, kFstar, _, _ = kV_kF_star(nS, nP, 1)
    diode = Diode(plecs.get(f"{model}/macroCell", "refDIODE").split("/")[1] + ".json")
    igbt = Igbt(plecs.get(f"{model}/macroCell", "refIGBT").split("/")[1] + ".json")

    kDesignV = float(plecs.get(f"{model}/macroCell", "kDesignV"))
    deltaV_cFly = float(plecs.get(f"{model}/macroCell", "pkpkVcFlyN"))
    cFly_techno = get_cap_by_ref(plecs.get(f"{model}/macroCell", "refRootCap"))
    cFly_ddrivers = CapacitorDDrivers(name="cFly", DeltaVN=deltaV_cFly, techno=cFly_techno)
    xcell = XcellDDrivers(
        name="xCell",
        nS=nS,
        nP=nP,
        fSw=fSw,
        kDesignV=kDesignV,
        cFly=cFly_ddrivers,
        igbt=igbt,
        diode=diode,
    )

    designer_chain = [
        HvSourceDesigner(HvSource),
        LDesigner(inductor_LHV, DesignerSide.HV),
        CDesigner(capacitor_CHV, DesignerSide.HV),
        XCellDesigner(xcell),
    ]

    match plecs.get(f"{MODEL}/LV filter", "Configuration"):
        case "1st order filter":
            designer_chain.append(LStarDesigner(inductor_L1, nP, kFstar, kVstar))
        case "2nd order filter":
            designer_chain.append(LStarDesigner(inductor_L1, nP, kFstar, kVstar))
            designer_chain.append(CDesigner(capacitor_C1, DesignerSide.LV))

        case "3rd order filter":
            designer_chain.append(LStarDesigner(inductor_L1, nP, kFstar, kVstar))
            designer_chain.append(CDesigner(capacitor_C1, DesignerSide.LV))
            designer_chain.append(LDesigner(inductor_L2, DesignerSide.LV))
        case "4th order filter":
            designer_chain.append(LStarDesigner(inductor_L1, nP, kFstar, kVstar))
            designer_chain.append(CDesigner(capacitor_C1, DesignerSide.LV))
            designer_chain.append(LDesigner(inductor_L2, DesignerSide.LV))
            designer_chain.append(CDesigner(capacitor_C2, DesignerSide.LV))

    designer_chain.append(LvSourceDesigner(LvSource))
    return designer_chain
