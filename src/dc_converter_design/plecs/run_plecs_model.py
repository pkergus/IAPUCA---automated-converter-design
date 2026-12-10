"""
objective of this script:
    1. run the plecs model with its design initialisation.
    2. get all spec values needed to make the design with the python `design_dc_converter` function
    3. run the simulation with the parameters from the design_dc_converter result

    we can see the curves comparison in the scope "OP" and "Main" of PLECS model
"""
import sys
from ..design_drivers import SourceOpPoint, InductorDDrivers, CapacitorDDrivers, XcellDDrivers
from ..design_solution import DesignSolution
from .config import get_plecs_connection, MODEL, PYTHON_DESIGN, C_SCRIPT, out_indices, K_tOP, K_tSim
import matplotlib.pyplot as plt
from .designers_from_plecs import get_designer_chain_from_plecs
from .designers_to_plecs import set_plecs_design_drivers
from .update_passive import set_plecs_components
from ..design_solver import DesignSolver
import logging

logger = logging.getLogger(__name__)

# TODO: DesignSolution should come with design_solver ?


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
            print("architecture du filtre HV du design semble incompatible avec filtre HV Plecs", sys.stderr)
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


def set_operating_point(plecs, model, op_point):
    plecs.set(f"{model}/source1", "vOP", str(op_point["vHv"]))
    plecs.set(f"{model}/source2", "vOP", str(op_point["vLv"]))
    plecs.set(f"{model}/source2", "iOP", str(op_point["iLv"]))


def compare_plecs_and_design_solution(design_result):

    plecs_proxy = get_plecs_connection()
    logger.info("plecs connected")
    # We need to come from python because we have to fix the Qfactors !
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
    # TODO: get compoents values using other solution than grabData
    # python_components = {name: c.value for name, c in design_result.all_components().items()}
    switching_losses = design_result.losses["swCellMx"]
    return {
        "python_losses": switching_losses,
        "plecs_losses": res_simul2["Values"][-1][-1],
        "python_components": python_components,
        "cscript_components": c_script_components,
    }


def makeBothSimulation(plecs_proxy, tOP, tSim):
    """make
    1  retrieve design drivers from plecs
    2  make python design
    3  launch simulation
    4  compute Q factors and update Q factors in plecs
    5  launch PLECS design and simulation
    """
    clearScopes(plecs_proxy, MODEL)
    logger.info("get plecs parameters to make python design")
    # this stage is not necessary, we can make a design from python
    designer_chain = get_designer_chain_from_plecs(plecs_proxy, MODEL)
    logger.info("parameters retrieved for python design")
    design_result = DesignSolver().solve(designer_chain)
    logger.info("python design done")

    # We need to come from python because we have to fix the Qfactors !
    lv_filter_order = is_solution_compatible(design_result)
    set_plecs_components(plecs_proxy, MODEL, design_result, lv_filter_order)
    logger.info('python components fixed in plecs model')
    opts = {"ModelVars": {"tOP": tOP, "tSim": tSim, "simuType": PYTHON_DESIGN}}
    res_simul1 = plecs_proxy.simulate(MODEL, opts)
    logger.info("simulation done")
    HoldTraceScopes(plecs_proxy, MODEL, "from_python")
    logger.info("some scope traces kept")

    set_plecs_design_drivers(design_result, lv_filter_order)
    opts["ModelVars"]["simuType"] = C_SCRIPT
    res_simul2 = plecs_proxy.simulate(MODEL, opts)
    logger.info("all plecs simulation done")
    HoldTraceScopes(plecs_proxy, MODEL, "from_cscripts")
    logger.info("scope traces kept")

    # WARN: works only if we have 4th order filter
    # the grabData block does not work when filter order ~= 4th order
    out_indices = {
        "L1_1": 5,
        "C1": 7,
        "L2": 9,
        "C2": 11,
        "cFly1": 6,
        "LHV": 0,
        "CHV": 2,
    }

    res = res_simul2
    c_script_components = {name: res["Values"][idx][-1] for name, idx in out_indices.items()}
    comps = design_result.all_components()
    # "cFly1" is "cFly1_1" when there are nP > 1 legs (one flying capacitor per leg)
    python_components = {name: next(c for n, c in comps.items()
                                    if n == name or n.startswith(name + "_")).value
                         for name in out_indices}
    switching_losses = design_result.losses["swCellMx"]
    return {
        "python_losses": switching_losses,
        "plecs_losses": res["Values"][-1][-1],
        "python_components": python_components,
        "cscript_components": c_script_components,
    }


def plot_loop_results(loss_errors, python_losses, plecs_losses, igbt):
    plt.rcParams["axes.grid"] = True

    plt.subplot(2, 1, 1)
    plt.plot(plecs_losses, label="PLECS calc")
    plt.plot(python_losses, label="python calc")
    plt.xlabel("iteration")
    plt.ylabel("pertes [W]")
    plt.title(f"comparaison calcul python et simul plecs avec module {
              igbt.partnumber}")
    plt.legend()

    plt.subplot(2, 1, 2)
    plt.plot(loss_errors, label="erreur [%]")
    plt.xlabel("iteration")
    plt.ylabel("erreur [%]")


def compare_plecs_and_python():
    """
    1. compare a fixed conversion system :
        "HVsource, LHV, CHV, xCell, L1, C1, L2, C2, LVSource"
    """
    plecs_proxy = get_plecs_connection()
    logger.info(f"{MODEL} loaded")
    fSw = float(plecs_proxy.get(f"{MODEL}/macroCell")["fSw"])
    # C_script = 1;
    # from_file = 2;
    op_point = dict(vHv=1500, vLv=400, iLv=300)
    logger.info(op_point)
    # change operating point
    set_operating_point(plecs_proxy, MODEL, op_point)
    tOP = K_tOP / fSw
    tSim = K_tSim * tOP
    logger.debug(f"{(1.0 / fSw)=}, {tOP=}")
    results = makeBothSimulation(plecs_proxy, tOP=tOP, tSim=tSim)
    loss_error = ((results["python_losses"] - results["plecs_losses"]) /
                  results["python_losses"] * 100)
    logger.info(f"loss error {loss_error:.1f} %, simulation = {
        results['plecs_losses']:.2f}, python = {results['python_losses']:.2f}", )
    for name in results["python_components"]:
        print(f"err {name:4.3s}: {results['python_components'][name] - results['cscript_components'][name]:9.3g}, python :{
              results['python_components'][name]: 9.3g} - plecs :{results['cscript_components'][name]:9.3g}")


if __name__ == "__main__":
    compare_plecs_and_python()
