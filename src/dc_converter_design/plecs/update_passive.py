# from .config import
from ..design_solution import DesignSolution


def update_hv_filter_components(plecs, model, lhv_designer_res, chv_designer_res):
    # TODO: update plecs with that blocs
    n_chv = chv_designer_res.ddrivers.name
    n_lhv = lhv_designer_res.ddrivers.name
    block_path = f"{model}/HV filter (DC only)/python_design"
    plecs.set(f"{block_path}/LHV", "Value", str(lhv_designer_res.components[n_lhv].value))
    plecs.set(f"{block_path}/CHV", "Value", str(chv_designer_res.components[n_chv].value))
    plecs.set(f"{block_path}/Vdc", "Value", str(chv_designer_res.v1))
    plecs.set(f"{block_path}/VdcApprox", "Value", str(chv_designer_res.v1))
    plecs.set(f"{block_path}/esr_LHV", "Value", str(lhv_designer_res.components[n_lhv].esr))
    plecs.set(f"{block_path}/esr_CHV", "Value", str(chv_designer_res.components[n_chv].esr))
    plecs.set(f"{block_path}/i0_LHV", "Value", str(lhv_designer_res.i1))
    plecs.set(f"{block_path}/v0_CHV", "Value", str(chv_designer_res.v1))


def update_xcell_components(plecs, model, xcell_designer_res, lstar_designer_res):

    # we update some device drivers needed also for simulation
    ddrivers = xcell_designer_res.ddrivers
    plecs.set(f"{model}/macroCell", "fSw", str(ddrivers.fSw))
    plecs.set(f"{model}/macroCell", "nS", str(ddrivers.nS))
    plecs.set(f"{model}/macroCell", "nP", str(ddrivers.nP))
    # TODO: use another way to buil igbt and diode refs
    refIgbt = ddrivers.igbt._init_file.split(".")[0]
    vendor = ddrivers.igbt.vendor
    refIgbt = "file:" + vendor + "/" + refIgbt
    plecs.set(f"{model}/macroCell", "refIGBT", refIgbt)
    refDiode = ddrivers.diode._init_file.split(".")[0]
    vendor = ddrivers.diode.vendor
    refDiode = "file:" + vendor + "/" + refDiode
    plecs.set(f"{model}/macroCell", "refDIODE", refDiode)
    # get first cfly component
    if xcell_designer_res.ddrivers.nS > 1:
        cFly = [v for k, v in xcell_designer_res.components.items() if "cfly" in k.lower()][0]
        plecs.set(f"{model}/macroCell/python_design/cFly", "Value", str(cFly.value))
    # Lstart to update
    L = list(lstar_designer_res.components.values())[0]
    i0_L = lstar_designer_res.i2
    plecs.set(f"{model}/macroCell/L through/python_design/L", "Value", str(L.value))
    plecs.set(f"{model}/macroCell/L through/python_design/esr_L", "Value", str(L.esr))
    plecs.set(f"{model}/macroCell/L through/python_design/i0_L", "Value", str(i0_L))
    plecs.set(f"{model}/macroCell/L through/python_design/vLFlvSide",
              "Value", str(lstar_designer_res.v2))
    plecs.set(f"{model}/macroCell/L through/python_design/iLFlvSide",
              "Value", str(lstar_designer_res.i2))
    # HACK: it's not the good value but sufficient to show the ripples lines specifications(?)
    plecs.set(f"{model}/macroCell/L through/python_design/iOPLVSide",
              "Value", str(lstar_designer_res.i2))
    plecs.set(f"{model}/macroCell/L through/python_design/vOPLVSide",
              "Value", str(lstar_designer_res.v2))


def update_C1_component(plecs, model, block):
    config = plecs.get(f"{model}/LV filter", "Configuration")
    C = list(block.components.values())[0]
    v0_C = block.v2
    plecs.set(f"{model}/LV filter/{config}/C across1/python_design/C", "Value", str(C.value))
    plecs.set(f"{model}/LV filter/{config}/C across1/python_design/esr_C", "Value", str(C.esr))
    plecs.set(f"{model}/LV filter/{config}/C across1/python_design/v0_C", "Value", str(v0_C))
    plecs.set(f"{model}/LV filter/{config}/C across1/python_design/vLFlvSide", "Value", str(block.v2))
    plecs.set(f"{model}/LV filter/{config}/C across1/python_design/iLFlvSide", "Value", str(block.i2))
    plecs.set(f"{model}/LV filter/{config}/C across1/python_design/vOPLVSide", "Value", str(block.v2))
    plecs.set(f"{model}/LV filter/{config}/C across1/python_design/iOPLVSide", "Value", str(block.i2))


def update_C2_component(plecs, model, block):
    config = plecs.get(f"{model}/LV filter", "Configuration")
    C = list(block.components.values())[0]
    v0_C = block.v2
    plecs.set(f"{model}/LV filter/{config}/C across2/python_design/C", "Value", str(C.value))
    plecs.set(f"{model}/LV filter/{config}/C across2/python_design/esr_C", "Value", str(C.esr))
    plecs.set(f"{model}/LV filter/{config}/C across2/python_design/v0_C", "Value", str(v0_C))


def update_L2_component(plecs, model, block):
    config = plecs.get(f"{model}/LV filter", "Configuration")
    L = list(block.components.values())[0]
    i0_L = block.i2
    plecs.set(f"{model}/LV filter/{config}/L through2/python_design/L", "Value", str(L.value))
    plecs.set(f"{model}/LV filter/{config}/L through2/python_design/esr_L", "Value", str(L.esr))
    plecs.set(f"{model}/LV filter/{config}/L through2/python_design/i0_L", "Value", str(i0_L))


def update_lv_filter_components(plecs, model, lv_filter_order, dsol):
    # update lv filter
    match lv_filter_order:
        case 1:
            plecs.set(f"{model}/LV filter", "Configuration", "1st order filter")
        case 2:
            plecs.set(f"{model}/LV filter", "Configuration", "2nd order filter")
            update_C1_component(plecs, model, dsol.blocks[5])
        case 3:
            plecs.set(f"{model}/LV filter", "Configuration", "3rd order filter")
            update_C1_component(plecs, model, dsol.blocks[5])
            update_L2_component(plecs, model, dsol.blocks[6])
        case 4:
            plecs.set(f"{model}/LV filter", "Configuration", "4th order filter")
            update_C1_component(plecs, model, dsol.blocks[5])
            update_L2_component(plecs, model, dsol.blocks[6])
            update_C2_component(plecs, model, dsol.blocks[7])


def set_plecs_components(plecs, model, dsol: DesignSolution, lv_filter_order: int):
    update_hv_filter_components(plecs, model, dsol.blocks[1], dsol.blocks[2])
    update_xcell_components(plecs, model, dsol.blocks[3], dsol.blocks[4])
    update_lv_filter_components(plecs, model, lv_filter_order, dsol)
    # update_lv_source(plecs, dsol.blocks[-1])
