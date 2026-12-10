"""
Optimization of the continuous design drivers (paper, Section III-B).

Each continuous design driver is mapped to a variable in [0, 1] between its bounds
(get_param_bounds), and the cost J = (1 - gamma) * m / m0 + gamma * P / P0 is
minimized with SLSQP (scipy); each evaluation of J solves the design loop
(DesignSolver). sweep_gamma runs one optimization per value of gamma, in parallel.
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

# cost of a design whose design loop has no solution or whose duty cycle is out of
# range: EXCESSIVE_LOSS + EXCESSIVE_WEIGHT
EXCESSIVE_WEIGHT = 100e3
EXCESSIVE_LOSS = 100e3
# range of the duty cycle of the MacroCells
MIN_DUTY_RATIO = 0.01
MAX_DUTY_RATIO = 0.99


def get_params(designer_chain):
    """Continuous design drivers of a chain, as a list of (design drivers, attribute):
    DeltaIN, Btarget, jTarget and Kw of each inductor, DeltaVN of each capacitor,
    fSw and the DeltaVN of the flying capacitors of each MacroCell."""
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
    """Bounds (scipy Bounds) of a design driver param = (design drivers, attribute):
    the global bounds below (paper, Table II), unless bounds, optional
    per-component bounds {(block name, attribute): (lb, ub)}, gives others, e.g.
    {("L_HV", "DeltaIN"): (0.001, 0.1)}.
    """
    if bounds and (param[0].name, param[1]) in bounds:
        lb, ub = bounds[(param[0].name, param[1])]
        return Bounds(lb, ub)
    if "Delta" in param[1]:
        return Bounds(0.001, 0.5)
    if "jTarget" in param[1]:
        return Bounds(1.0, 7.0)  # A/mm2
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
    """Set the design drivers from the normalized vector x_n (each value in [0, 1]
    between the bounds of its driver; bounds: see get_param_bounds)."""
    for p, value in zip(params, x_n):
        bound = get_param_bounds(p, bounds)
        setattr(p[0], p[1], float(bound.lb[0] + value * (bound.ub[0] - bound.lb[0])))


def objective_function(x, designer_chain, params, gamma, details=False, ref=None, bounds=None):
    """Cost J = (1 - gamma) * m / m0 + gamma * P / P0 of the design given by the
    normalized design drivers x (paper, eq. (11)).

    params: design drivers matching x (see get_params); ref = (m0, P0), mass and
    losses normalizing the cost (None: m0 = P0 = 1); bounds: see get_param_bounds.
    Designs whose design loop has no solution, or whose duty cycle leaves
    [MIN_DUTY_RATIO, MAX_DUTY_RATIO], get the penalty EXCESSIVE_LOSS + EXCESSIVE_WEIGHT.
    details: also return the designer chain and the DesignSolution.
    """
    set_vector(params, x, bounds)
    d_solver = DesignSolver()
    ds_sol = d_solver.solve(designer_chain, verbose=False)
    # the duty cycle of each MacroCell must stay in range
    for cell in ds_sol.xCells:
        effective_duty = cell.v2 / cell.v1
        if (
            (effective_duty < MIN_DUTY_RATIO)
            or (effective_duty > MAX_DUTY_RATIO)
            or (ds_sol._x is None)
        ):
            logger.warning("duty cycle out of range or no design: penalty returned")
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
    """Design of an optimization result file: objective_function at the optimum,
    with details (objective value, designer chain and DesignSolution)."""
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
    """Optimize the continuous design drivers of a chain for one value of gamma
    and save the results to ``{basename}_NNN.pkl`` (see save_results).

    The cost is (paper, eq. (11)) J = (1 - gamma) * m / m0 + gamma * P / P0, m being
    the mass of the passive components and P the total losses; it is minimized
    over the drivers normalized to [0, 1] between their bounds, starting from the
    centre of this box. ref = (m0, P0): mass and losses normalizing the cost; if
    None, those of the design given by the current design drivers of the chain.
    bounds: per-component bounds {(block name, attribute): (lb, ub)} replacing the
    global ones of get_param_bounds; they are saved with the results.
    iter_callback(intermediate_result, params): called at each iteration.
    Returns the name of the result file (the scipy result if it failed).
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
    print(f"optimization finished in {(toc - tic).total_seconds():.1f} s")
    if sol.success:
        # design at the optimum (the chain holds the optimized design drivers)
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
            logger.error("could not save the optimization results")
            return sol
    else:
        print(f"optimization failed: {sol.message}")
        return sol


def sweep_gamma(designer_chain, neval=12, nproc=4, base_name="sweep_gamma", gamma_values=None,
                ref=None, bounds=None):
    """One optimization (optim_dc_converter) per value of gamma, nproc in parallel.

    gamma_values: values of gamma; if None, neval values spaced logarithmically
        between 1e-4 and 0.2.
    base_name: the result of the k-th optimization is saved to
        ``{base_name}_{k:02d}_NNN.pkl``.
    ref, bounds: see optim_dc_converter; ref is computed once, from the design
        given by the current design drivers, so that all the optimizations share it.
    """
    if gamma_values is None:
        gamma_values = np.logspace(-4, np.log10(0.2), neval)
    if ref is None:
        ref = DesignSolver().solve(designer_chain, verbose=False).weight_and_losses()

    args_list = [(deepcopy(designer_chain), k, gamma_values[k], base_name, ref, bounds)
                 for k in range(neval)]
    tic = datetime.now()
    print(f"gamma sweep: {neval} optimizations on {nproc} processes")
    process_map(f_sweep, args_list, max_workers=nproc)
    toc = datetime.now()
    print(f"gamma sweep finished in {(toc - tic).total_seconds():.1f} s")


def f_sweep(args):
    """One optimization of the sweep, run in a separate process.
    args = (designer_chain, index k, gamma, base_name, (m0, P0), bounds)."""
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
    """Save optimization results to ``{basename}_NNN.pkl``, NNN being the first
    free number. Returns the name of the file."""
    n_id = len(glob.glob(f"{basename}*.pkl"))
    final_filename = f"{basename}_{n_id:03d}.pkl"
    with open(final_filename, "wb") as file:
        pickle.dump(results, file)
    return final_filename


# eof
