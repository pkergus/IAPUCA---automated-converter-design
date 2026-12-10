"""Design validation in PLECS, through the XML-RPC server of PLECS.

compare_plecs_and_design_solution sends a design computed in Python to the PLECS
model of the repository (plecs/ folder), simulates it twice (with the component
values of the Python design, then with the components sized by the C-scripts of
the PLECS blocks) and returns the switching losses and component values of both.
PLECS must be running, with its XML-RPC server enabled on port 1080.
"""
import logging
import sys

from ..design_drivers import CapacitorDDrivers, InductorDDrivers, SourceOpPoint, XcellDDrivers
from ..design_solution import DesignSolution
from .config import C_SCRIPT, K_tOP, K_tSim, MODEL, PYTHON_DESIGN, get_plecs_connection, out_indices
from .designers_to_plecs import set_plecs_design_drivers
from .update_passive import set_plecs_components

logger = logging.getLogger(__name__)


def is_solution_compatible(ds: DesignSolution):
    """check if the designer chain can be compared to plecs model available
    and return lv filter order
    """

    # we assume the blocks are well ordered. (designsolver should be able to do it with matrix connection ?)
    blockTypes = [
        SourceOpPoint,
        InductorDDrivers,
        CapacitorDDrivers,
        XcellDDrivers,
    ]
    for k_block, blockType in enumerate(blockTypes):
        if not isinstance(ds.blocks[k_block].ddrivers, blockType):
            print("the HV filter of the design does not match the HV filter of the PLECS model",
                  file=sys.stderr)
            raise ValueError(f"HV Filter problem, we are waiting for {
                             blockType} and we have {type(ds.blocks[k_block].ddrivers)}")
    n_blocks = len(ds.blocks)

    lv_filter_order = 0
    for k_lv_block in range(k_block + 1, n_blocks):
        design_drivers = ds.blocks[k_lv_block].ddrivers
        if isinstance(design_drivers, (CapacitorDDrivers, InductorDDrivers)):
            lv_filter_order += 1
        elif not (isinstance(design_drivers, SourceOpPoint)):
            raise ValueError()
    return lv_filter_order


def clearScopes(plecs, model):
    plecs.scope(f"{model}/OP", "ClearTraces")
    plecs.scope(f"{model}/Main", "ClearTraces")
    plecs.scope(f"{model}/LV filter/4th order filter/vCLV1", "ClearTraces")
    plecs.scope(f"{model}/LV filter/4th order filter/iLLV2", "ClearTraces")
    plecs.scope(f"{model}/Main", "ClearTraces")
    plecs.scope(f"{model}/HVf1", "ClearTraces")
    plecs.scope(f"{model}/LVf", "ClearTraces")


def HoldTraceScopes(plecs, model, str):
    plecs.scope(f"{model}/OP", "HoldTrace", str)
    plecs.scope(f"{model}/LV filter/4th order filter/vCLV1", "HoldTrace", str)
    plecs.scope(f"{model}/LV filter/4th order filter/iLLV2", "HoldTrace", str)
    plecs.scope(f"{model}/Main", "HoldTrace", str)
    plecs.scope(f"{model}/HVf1", "HoldTrace", str)
    plecs.scope(f"{model}/LVf", "HoldTrace", str)


def compare_plecs_and_design_solution(design_result):

    plecs_proxy = get_plecs_connection()
    logger.info("plecs connected")
    # the quality factors of the PLECS blocks are computed from the Python design
    clearScopes(plecs_proxy, MODEL)
    lv_filter_order = is_solution_compatible(design_result)
    logger.info("solution is compatible with plecs model")
    set_plecs_design_drivers(design_result, lv_filter_order)
    logger.info("we set design drivers")
    set_plecs_components(plecs_proxy, MODEL, design_result, lv_filter_order)
    logger.info("components values set for simulation from python")
    # we assume that there's only one xCell
    if len(design_result.xCells) > 1:
        raise ValueError("there's more than one xCell ?")
    fSw = design_result.xCells[0].ddrivers.fSw
    tOP = float(K_tOP / fSw)
    tSim = float(K_tSim * tOP)
    opts = {"ModelVars": {"tOP": tOP, "tSim": tSim, "simuType": PYTHON_DESIGN}}
    logger.info("simulation from python design launched")
    res_simul1 = plecs_proxy.simulate(MODEL, opts)
    python_components = {name: res_simul1["Values"][idx][-1] for name, idx in out_indices.items()}
    logger.info("simulation from python design done")
    HoldTraceScopes(plecs_proxy, MODEL, "from_python")
    logger.info("some scope traces kept")
    set_plecs_design_drivers(design_result, lv_filter_order)
    opts["ModelVars"]["simuType"] = C_SCRIPT
    logger.info("simulation with c-script launched")
    res_simul2 = plecs_proxy.simulate(MODEL, opts)
    logger.info("simulation with c-script done")
    HoldTraceScopes(plecs_proxy, MODEL, "from_cscripts")
    logger.info("scope traces kept")
    c_script_components = {name: res_simul2["Values"][idx][-1] for name, idx in out_indices.items()}
    # TODO: get the component values otherwise than with the grabData block
    # python_components = {name: c.value for name, c in design_result.all_components().items()}
    switching_losses = design_result.losses["swCellMx"]
    return {
        "python_losses": switching_losses,
        "plecs_losses": res_simul2["Values"][-1][-1],
        "python_components": python_components,
        "cscript_components": c_script_components,
    }
