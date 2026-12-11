"""
Optimization of the continuous design drivers (paper, Section III-B).

Each continuous design driver is mapped to a variable in [0, 1] between its bounds
(get_param_bounds), and the cost J = (1 - gamma) * m / m0 + gamma * P / P0 is
minimized with SLSQP (scipy); each evaluation of J solves the design loop
(DesignSolver). sweep_gamma runs one optimization per value of gamma, in parallel.
"""

import logging
from copy import deepcopy
from datetime import datetime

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
    fSw and the DeltaVN of the flying capacitors of each MacroCell, and the
    attributes listed in optim_params by any other block (see Designer)."""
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
        params.extend((b.ddrivers, attr) for attr in b.optim_params)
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
    raise ValueError(f"no default bounds for {param[0].name}.{param[1]}: give them in bounds")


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


def optim_dc_converter(designer_chain, gamma=0.5, method="SLSQP", iter_callback=None,
                       ref=None, bounds=None):
    """Optimize the continuous design drivers of a chain for one value of gamma.

    The cost is (paper, eq. (11)) J = (1 - gamma) * m / m0 + gamma * P / P0, m being
    the mass of the passive components and P the total losses; it is minimized
    over the drivers normalized to [0, 1] between their bounds, starting from the
    centre of this box. ref = (m0, P0): mass and losses normalizing the cost; if
    None, those of the design given by the current design drivers of the chain.
    bounds: per-component bounds {(block name, attribute): (lb, ub)} replacing the
    global ones of get_param_bounds.
    iter_callback(intermediate_result, params): called at each iteration.

    The chain is left with the optimized design drivers. Returns a dict:
        gamma, success (bool), message, nit (iterations), nfev (evaluations of J),
        elapsed_s (computation time), date (end of the optimization),
        objective (J at the optimum), designer_chain, design_solution (design at
        the optimum, a DesignSolution), ref, bounds, solution (scipy result).
    """
    tic = datetime.now()
    if ref is None:
        ref = DesignSolver().solve(designer_chain, verbose=False).weight_and_losses()
    ref = (float(ref[0]), float(ref[1]))
    params = get_params(designer_chain)
    if iter_callback is None:
        def _callback(intermediate_result):
            return iteration_display(intermediate_result, params, bounds)
    else:
        def _callback(intermediate_result):
            return iter_callback(intermediate_result, params)
    x0 = [0.5] * len(params)
    iteration_display.counter = 0
    sol = minimize(
        objective_function,
        x0,
        (designer_chain, params, gamma, False, ref, bounds),
        method,
        bounds=[(0, 1)] * len(params),
        options={"disp": True},
        callback=_callback,
    )
    # design at the optimum (the last evaluation of J may be a finite-difference step)
    set_vector(params, sol.x, bounds)
    ds_sol = DesignSolver().solve(designer_chain, verbose=False)
    toc = datetime.now()
    print(f"optimization finished in {(toc - tic).total_seconds():.1f} s")
    if not sol.success:
        logger.warning(f"gamma={gamma:.3g}: optimization failed: {sol.message}")
    return {
        "gamma": float(gamma),
        "success": bool(sol.success),
        "message": str(sol.message),
        "nit": int(sol.get("nit", 0)),
        "nfev": int(sol.get("nfev", 0)),
        "elapsed_s": (toc - tic).total_seconds(),
        "date": toc,
        "objective": float(sol.fun),
        "designer_chain": designer_chain,
        "design_solution": ds_sol,
        "ref": ref,
        "bounds": bounds,
        "solution": sol,
    }


def sweep_gamma(designer_chain, gamma_values, nproc=4, ref=None, bounds=None):
    """One optimization (optim_dc_converter) per value of gamma, nproc in parallel.

    Each optimization works on its own copy of the chain. ref, bounds: see
    optim_dc_converter; ref is computed once, from the design given by the
    current design drivers, so that all the optimizations share it.
    Returns the list of the results of optim_dc_converter, in the order of
    gamma_values.
    """
    if ref is None:
        ref = DesignSolver().solve(designer_chain, verbose=False).weight_and_losses()
    args_list = [(deepcopy(designer_chain), g, ref, bounds) for g in gamma_values]
    tic = datetime.now()
    print(f"gamma sweep: {len(args_list)} optimizations on {nproc} processes")
    results = process_map(f_sweep, args_list, max_workers=nproc)
    toc = datetime.now()
    print(f"gamma sweep finished in {(toc - tic).total_seconds():.1f} s")
    return results


def f_sweep(args):
    """One optimization of the sweep, run in a separate process.
    args = (designer_chain, gamma, (m0, P0), bounds)."""
    chain, gamma, ref, bounds = args
    return optim_dc_converter(chain, gamma=gamma, method="SLSQP", ref=ref, bounds=bounds)
