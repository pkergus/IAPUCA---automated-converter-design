from .config import MODEL, get_plecs_connection
from math import pi
from ..design_solution import DesignSolution
from ..design_drivers import XcellDDrivers, InductorDDrivers, CapacitorDDrivers, SourceOpPoint


def computeQc(c_designer_result):
    c_name = c_designer_result.ddrivers.name
    Q_c = 1 / (
        2.0
        * pi
        * c_designer_result.ripples[c_name].freq
        * c_designer_result.components[c_name].value
        * c_designer_result.components[c_name].esr
    )
    return Q_c


def computeQl(l_designer_result):
    # on prend la premiere inductance (il y en a nP)
    n = l_designer_result.ddrivers.name
    comp_name = [k for k in l_designer_result.components if n in k][0]
    Ql = (
        2.0
        * pi
        * l_designer_result.ripples[n].freq
        * l_designer_result.components[comp_name].value
        / l_designer_result.components[comp_name].esr
    )
    return Ql


def update_hv_filter_designer(plecs, l_designer_result, c_designer_result):
    plecs.set(f"{MODEL}/HV filter (DC only)", "deltaV_N", str(c_designer_result.ddrivers.DeltaVN))
    plecs.set(f"{MODEL}/HV filter (DC only)", "deltaI_N", str(l_designer_result.ddrivers.DeltaIN))
    Q_c = computeQc(c_designer_result)
    plecs.set(f"{MODEL}/HV filter (DC only)", "Q_C", str(Q_c))
    Q_l = computeQl(l_designer_result)
    plecs.set(f"{MODEL}/HV filter (DC only)", "Q_L", str(Q_l))
    # inductor sizing drivers (otherwise the C-script keeps the values of the model file)
    update_inductor_sizing(plecs, f"{MODEL}/HV filter (DC only)", l_designer_result.ddrivers)


def update_inductor_sizing(plecs, block, ddrivers, suffix=""):
    """Set the sizing drivers of an inductor in a PLECS block: Btarget [T],
    jTarget [A/m2] (A/mm2 in Python), Kw and magnetic material."""
    plecs.set(block, f"Btarget{suffix}", str(ddrivers.Btarget))
    plecs.set(block, f"jTarget{suffix}", str(ddrivers.jTarget * 1e6))
    plecs.set(block, f"Kw{suffix}", str(ddrivers.Kw))
    plecs.set(block, "matMag", ddrivers.core_props.ref)


def update_xcell_designer(plecs, xcell_designer_result, lstar_designer_result):
    ddrivers = xcell_designer_result.ddrivers
    plecs.set(f"{MODEL}/macroCell", "fSw", str(ddrivers.fSw))
    plecs.set(f"{MODEL}/macroCell", "nS", str(ddrivers.nS))
    plecs.set(f"{MODEL}/macroCell", "nP", str(ddrivers.nP))
    plecs.set(f"{MODEL}/macroCell", "pkpkVcFlyN", str(ddrivers.cFly.DeltaVN))
    plecs.set(f"{MODEL}/macroCell", "kDesignV", str(ddrivers.kDesignV))
    # TODO: add kDesignI, kDesignT

    # TODO: use another way to buil igbt and diode refs
    refIgbt = ddrivers.igbt._init_file.split(".")[0]
    vendor = ddrivers.igbt.vendor
    refIgbt = "file:" + vendor + "/" + refIgbt
    plecs.set(f"{MODEL}/macroCell", "refIGBT", refIgbt)
    refDiode = ddrivers.diode._init_file.split(".")[0]
    vendor = ddrivers.diode.vendor
    refDiode = "file:" + vendor + "/" + refDiode
    plecs.set(f"{MODEL}/macroCell", "refDIODE", refDiode)

    # Lstar dd
    lddrivers = lstar_designer_result.ddrivers
    Ql = computeQl(lstar_designer_result)
    plecs.set(f"{MODEL}/macroCell", "Q_L", str(Ql))
    plecs.set(f"{MODEL}/macroCell", "deltaI_N", str(lddrivers.DeltaIN))
    update_inductor_sizing(plecs, f"{MODEL}/macroCell", lddrivers)


def update_C1_designer(plecs, c_designer_result):
    plecs.set(f"{MODEL}/LV filter", "deltaV_N1", str(c_designer_result.ddrivers.DeltaVN))
    Q_c = computeQc(c_designer_result)
    plecs.set(f"{MODEL}/LV filter", "Q_C1", str(Q_c))


def update_L2_designer(plecs, l_designer_result):
    plecs.set(f"{MODEL}/LV filter", "deltaI_N2", str(l_designer_result.ddrivers.DeltaIN))
    Q_l = computeQl(l_designer_result)
    plecs.set(f"{MODEL}/LV filter", "Q_L2", str(Q_l))
    update_inductor_sizing(plecs, f"{MODEL}/LV filter", l_designer_result.ddrivers, suffix="2")


def update_C2_designer(plecs, c_designer_result):
    plecs.set(f"{MODEL}/LV filter", "deltaV_N2", str(c_designer_result.ddrivers.DeltaVN))
    Q_c = computeQc(c_designer_result)
    plecs.set(f"{MODEL}/LV filter", "Q_C2", str(Q_c))


def update_lv_filter_designers(plecs, lv_filter_order, dsol):
    # update lv filter
    match lv_filter_order:
        case 1:
            plecs.set(f"{MODEL}/LV filter", "Configuration", "1st order filter")
        case 2:
            plecs.set(f"{MODEL}/LV filter", "Configuration", "2nd order filter")
            update_C1_designer(plecs, dsol.blocks[5])
        case 3:
            plecs.set(f"{MODEL}/LV filter", "Configuration", "3rd order filter")
            update_C1_designer(plecs, dsol.blocks[5])
            update_L2_designer(plecs, dsol.blocks[6])
        case 4:
            plecs.set(f"{MODEL}/LV filter", "Configuration", "4th order filter")
            update_C1_designer(plecs, dsol.blocks[5])
            update_L2_designer(plecs, dsol.blocks[6])
            update_C2_designer(plecs, dsol.blocks[7])


def update_hv_source(plecs, hv_source_designer):
    plecs.set(f"{MODEL}/source1", "vOP", str(hv_source_designer.ddrivers.v))


def update_lv_source(plecs, lv_source_designer):
    plecs.set(f"{MODEL}/source2", "vOP", str(lv_source_designer.ddrivers.v))
    plecs.set(f"{MODEL}/source2", "iOP", str(lv_source_designer.ddrivers.i))


def set_plecs_design_drivers(dsol: DesignSolution, lv_filter_order):
    plecs = get_plecs_connection()
    update_hv_source(plecs, dsol.blocks[0])
    update_hv_filter_designer(plecs, dsol.blocks[1], dsol.blocks[2])
    update_xcell_designer(plecs, dsol.blocks[3], dsol.blocks[4])
    update_lv_filter_designers(plecs, lv_filter_order, dsol)
    update_lv_source(plecs, dsol.blocks[-1])


# eof
