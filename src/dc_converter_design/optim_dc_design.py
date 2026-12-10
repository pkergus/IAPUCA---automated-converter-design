"""
try optimisation of weight and/or losses with scipy optimizers
"""

import glob
import logging
import pickle
from copy import deepcopy
from datetime import datetime
from pickle import PicklingError

import numpy as np
from scipy.optimize import Bounds, minimize
from tqdm.contrib.concurrent import process_map

from .design_drivers import CapacitorDDrivers, InductorDDrivers, XcellDDrivers
from .design_solver import DesignSolver

logger = logging.getLogger(__name__)

EXCESSIVE_WEIGHT = 100e3
EXCESSIVE_LOSS = 100e3
# during optimisation we check that vLv/vHv is a duty cycle
MIN_DUTY_RATIO = 0.01
MAX_DUTY_RATIO = 0.99


def get_params(designer_chain):
    """define a params vector by going into each designers
    and getting design drivers parameters

    params is a list of tuple (field:object, attr:str)
    """
    params = []
    for b in designer_chain:
        if isinstance(b.ddrivers, InductorDDrivers):
            params.append((b.ddrivers, "DeltaIN"))
            params.append((b.ddrivers, "Btarget"))
            params.append((b.ddrivers, "jTarget"))
            params.append((b.ddrivers, "Kw"))
        if isinstance(b.ddrivers, CapacitorDDrivers):
            params.append((b.ddrivers, "DeltaVN"))
        if isinstance(b.ddrivers, XcellDDrivers):
            params.append((b.ddrivers, "fSw"))
            params.append((b.ddrivers.cFly, "DeltaVN"))
    return params


def get_param_bounds(param, bounds=None):
    """according parameter name it fixes the bounds

    bounds: optional per-component bounds {(ddrivers name, attribute): (lb, ub)},
    e.g. {("L_HV", "DeltaIN"): (0.005, 0.1)}; parameters not listed keep the
    global bounds below
    """
    if bounds and (param[0].name, param[1]) in bounds:
        lb, ub = bounds[(param[0].name, param[1])]
        return Bounds(lb, ub)
    if "Delta" in param[1]:
        return Bounds(0.001, 0.5)
    if "jTarget" in param[1]:
        # return Bounds(1_000_000.0, 7_000_000.0)
        return Bounds(1.0, 7.0)
    if "Btarget" in param[1]:
        return Bounds(0.01 * param[0].core_props.Bsat, 0.99 * param[0].core_props.Bsat)
    if "Kw" in param[1]:
        return Bounds(0.01, 0.5)
    if "fSw" in param[1]:
        return Bounds(1e3, 100e3)
    if "kDesignV" in param[1]:
        return Bounds(0.1, 1.0)
    raise ValueError(f"{param} not found")


def set_vector(params, x_n, bounds=None):
    """set normalized vector (bounds: per-component bounds, see get_param_bounds)"""
    for p, value in zip(params, x_n):
        bound = get_param_bounds(p, bounds)
        # print(p[1], bound, value)
        setattr(p[0], p[1], float(bound.lb[0] + value * (bound.ub[0] - bound.lb[0])))


def objective_function(x, designer_chain, params, gamma, details=False, ref=None, bounds=None):
    """
    compute gamma * losses / P0 + (1-gamma) * weights / m0 according a normalized vector x
    using a designer_chain; ref = (m0, P0) are the weight and losses of the reference
    (default) design, None means no normalization (m0 = P0 = 1)

    params is a list of tuple: (ref_obj, "attribute_name") to make the link between x values
    and which parameter it has to modify; bounds: per-component bounds (see get_param_bounds)
    """
    # update design drivers link to x
    set_vector(params, x, bounds)
    d_solver = DesignSolver()
    # verbose=false no progress bar
    ds_sol = d_solver.solve(designer_chain, verbose=False)
    # we check duty is in good range
    for cell in ds_sol.xCells:
        effective_duty = cell.v2 / cell.v1
        if (
            (effective_duty < MIN_DUTY_RATIO)
            or (effective_duty > MAX_DUTY_RATIO)
            or (ds_sol._x is None)
        ):
            logger.warn("duty not ok -> return excessive point")
            return EXCESSIVE_LOSS + EXCESSIVE_WEIGHT
    weight, losses = ds_sol.weight_and_losses()
    m0, p0 = (1.0, 1.0) if ref is None else ref
    obj = (1 - gamma) * weight / m0 + gamma * losses / p0
    if details is False:
        return obj
    else:
        # TODO: maybe design solution is sufficient
        return {
            "obj": obj,
            "designer_chain": designer_chain,
            "design_solver_sol": ds_sol,
        }


def get_objective_value(file):
    """evaluate datas from file with objective_function where details is True
    which return infos on filters designed and switching losses
    """
    with open(file, "rb") as f:
        datas = pickle.load(f)
    params = get_params(datas["designer_chain"])
    return objective_function(
        datas["solution"].x, datas["designer_chain"], params, datas["gamma"], details=True,
        ref=datas.get("ref"), bounds=datas.get("bounds"),
    )


counter = 0


def iteration_display(optim_res, params, bounds=None):
    iteration_display.counter += 1
    text = []
    for p, value in zip(params, optim_res.x):
        bound = get_param_bounds(p, bounds)
        # print(p[1], bound, value)
        text.append(f"{p[0].name}->{p[1]}: {float(bound.lb[0] +
                    value * (bound.ub[0] - bound.lb[0])):.3g}")

    logger.verbose(f"iteration {iteration_display.counter}\n {
                   " | ".join(text)}")


def optim_dc_converter(
    designer_chain, gamma=0.5, method="SLSQP", basename="dc_converter_optim", iter_callback=None,
    ref=None, bounds=None,
) -> str:
    """make one optimization and save datas in a pickle file

    the objective is normalized by ref = (m0, P0), weight and losses of the reference
    design; if None, the design given by the current design drivers of designer_chain

    bounds: per-component bounds {(ddrivers name, attribute): (lb, ub)} replacing
    the global ones of get_param_bounds; saved with the results
    """
    tic = datetime.now()
    if ref is None:
        ref = DesignSolver().solve(designer_chain, verbose=False).weight_and_losses()
    ref = (float(ref[0]), float(ref[1]))
    # TODO: maybe make a copy of the initial designer chain ?
    params = get_params(designer_chain)
    if iter_callback is None:
        def _callback(intermediate_result):
            return iteration_display(intermediate_result, params, bounds)
    else:
        def _callback(intermediate_result): return iter_callback(intermediate_result, params)
    x0 = [0.5] * len(params)
    n_var = len(x0)
    iteration_display.counter = 0
    sol = minimize(
        objective_function,
        x0,
        (designer_chain, params, gamma, False, ref, bounds),
        method,
        bounds=[(0, 1)] * n_var,
        options={
            "disp": True,
        },
        callback=_callback,
    )

    toc = datetime.now()
    print(f"finished in {(toc - tic).total_seconds()} seconds")
    if sol.success:
        # we must add one resutl to give results
        # verbose=false no progress bar
        ds_sol = DesignSolver().solve(designer_chain, verbose=False)
        # TODO: add initial ddrivers and final ddrivers values,
        # TODO: and may be initial design_solution
        results = {
            "solution": sol,
            "designer_chain": designer_chain,
            "design_solution": ds_sol,
            "method": method,
            "x0": x0,
            "gamma": gamma,
            "ref": ref,  # (m0, P0) normalizing the objective
            "bounds": bounds,  # per-component bounds (needed to read solution.x back)
            "date": toc,
            "elapsed_s": (toc - tic).total_seconds(),  # computation time of this optimization
        }
        try:
            filename = save_results(basename, results)
            return filename
        except PicklingError:
            logger.error("Do not succeed to save results")
            return sol
    else:
        print("not succeed")
        return sol


def sweep_gamma(designer_chain, neval=12, nproc=4, base_name="sweep_gamma", gamma_values=None,
                ref=None, bounds=None):
    """
    if gamma_values is "None" then gamma is swept
    between 10e-4 and 0.2 with a logarithm scaling in "neval" points.

    the evaluations are split in "nproc" process

    ref = (m0, P0) normalizes the objective (see optim_dc_converter); if None, the
    design given by the current design drivers of designer_chain
    bounds: per-component bounds (see optim_dc_converter)
    """
    if gamma_values is None:
        gamma_values = np.logspace(-4, np.log10(0.2), neval)
    if ref is None:
        ref = DesignSolver().solve(designer_chain, verbose=False).weight_and_losses()

    args_list = [(deepcopy(designer_chain), k, gamma_values[k], base_name, ref, bounds)
                 for k in range(neval)]
    tic = datetime.now()
    print(f"launch sweep {tic} with {
          neval} gamma values on {nproc} parallel process")
    process_map(f_sweep, args_list, max_workers=nproc)
    toc = datetime.now()
    print(f"finished sweep {toc}")
    print(f"elapes time = {(toc - tic).total_seconds()} s.")


def f_sweep(args):
    """
    args[0]: designer_chain
    args[1]: evaluation number
    args[2]: gamma value
    args[3]: base_name of result file
    args[4]: (m0, P0) normalizing the objective
    args[5]: per-component bounds
    """
    optim_dc_converter(
        args[0],
        gamma=args[2],
        method="SLSQP",
        basename=f"{args[3]}_{args[1]:02d}",
        ref=args[4],
        bounds=args[5],
    )


# --- PLOT UTILS ---


def get_optims_data(files):
    """
    retrieve from optim results files : (weights, losses, gammas, design_sols)
    """
    n_files = len(files)
    optim_results = {
        k: np.zeros(n_files)
        for k in [
            "total_losses",
            "fSw",
            "total_weights",
            "gammas",
            "filter_weights",
            "filter_losses",
            "efficiency",
        ]
    }
    design_sols = []

    for kFile, f in enumerate(files):
        with open(f, "rb") as fd:
            datas = pickle.load(fd)
        r = get_objective_value(f)

        optim_results["gammas"][kFile] = datas["gamma"]
        design_sols.append(r["design_solver_sol"])
        weight, losses = r["design_solver_sol"].weight_and_losses()
        optim_results["total_weights"][kFile] = weight
        optim_results["total_losses"][kFile] = losses
        # we assume we have only one xCell
        optim_results["fSw"][kFile] = r["design_solver_sol"].xCells[0].ddrivers.fSw
        # we assume LVSource is the last block
        LvSource = r["design_solver_sol"].blocks[-1].ddrivers
        efficiency = (
            LvSource.v
            * LvSource.i
            / (LvSource.v * LvSource.i + optim_results["total_losses"][kFile])
        )
        optim_results["efficiency"][kFile] = efficiency
        optim_results["filter_losses"][kFile] = r["design_solver_sol"].filter_losses()

    return optim_results, design_sols


def save_results(basename, results):
    """Sauvegarde les résultats d'optimisation dans un fichier.

    Args:
        basename (str): Nom de base pour le fichier de résultats.
        results (dict): Résultats d'optimisation à sauvegarder.
    Return:
        final_filename (str): fichier ou sont enregistrés les résultats
    """
    n_id = len(glob.glob(f"{basename}*.pkl"))
    final_filename = f"{basename}_{n_id:03d}.pkl"
    with open(final_filename, "wb") as file:
        pickle.dump(results, file)
    return final_filename


# eof
