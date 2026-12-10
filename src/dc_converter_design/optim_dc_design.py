"""
try optimisation of weight and/or losses with scipy optimizers
"""

from .plecs.run_plecs_model import compare_plecs_and_design_solution
from .design_solver import DesignSolver
from .design_drivers import InductorDDrivers, CapacitorDDrivers, XcellDDrivers
from pathlib import Path
from datetime import datetime
import glob
import pickle
from pickle import PicklingError
from scipy.optimize import minimize, Bounds
import numpy as np
import matplotlib as mpl
import matplotlib.pyplot as plt

# import matplotlib.colors as mcolors
import matplotlib.widgets as mwdg
from matplotlib.colors import CSS4_COLORS, to_rgba
from matplotlib.collections import LineCollection
from matplotlib.colors import LogNorm
from multiprocessing import Pool
from copy import deepcopy
import pandas as pd
import logging
from tqdm.contrib.concurrent import process_map

pd.options.display.float_format = "{:.3g}".format

logger = logging.getLogger(__name__)

# from functools import lru_cache

MODULE_PATH = Path(__file__).parent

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


def get_vector(params):
    """non normalized vector"""
    return np.array([float(getattr(p[0], p[1])) for p in params])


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


def get_passive_weight_and_losses(files):
    n_files = len(files)
    # get first file to have structure info
    r = get_objective_value(files[0])
    n_caps = len(r["design_solver_sol"].capacitors)
    n_inds = len(r["design_solver_sol"].inductors)
    capas = {}
    inds = {}
    inds["names"] = []
    capas["names"] = []

    capas["weight"] = np.zeros((n_caps, n_files))
    capas["losses"] = np.zeros((n_caps, n_files))
    inds["weight"] = np.zeros((n_inds, n_files))
    inds["losses"] = np.zeros((n_inds, n_files))

    for kFile, file in enumerate(files):
        r = get_objective_value(file)
        for kCap, capa in enumerate(r["design_solver_sol"].capacitors):
            capas["names"].append(capa.name)
            capas["weight"][kCap, kFile] = capa.weight
            capas["losses"][kCap, kFile] = capa.losses
        for kInd, ind in enumerate(r["design_solver_sol"].inductors):
            inds["names"].append(ind.name)
            inds["weight"][kInd, kFile] = ind.weight
            inds["losses"][kInd, kFile] = ind.losses
    return capas, inds


def get_design_drivers(files):

    n_files = len(files)
    # get the first result to have the structure information
    r = get_objective_value(files[0])
    # designers
    # get inductordesigners
    dd_inductor_names = [b.ddrivers.name for b in r["design_solver_sol"].ind_designers()]
    # get capacitordesigners
    dd_capacitor_names = [b.ddrivers.name for b in r["design_solver_sol"].cap_designers()]

    all_ddrivers = {}
    all_ddrivers["DeltaIN"] = {n: np.zeros(n_files) for n in dd_inductor_names}
    all_ddrivers["jTarget"] = {n: np.zeros(n_files) for n in dd_inductor_names}
    all_ddrivers["Btarget"] = {n: np.zeros(n_files) for n in dd_inductor_names}
    all_ddrivers["Kw"] = {n: np.zeros(n_files) for n in dd_inductor_names}
    all_ddrivers["DeltaVN"] = {n: np.zeros(n_files) for n in dd_capacitor_names}

    for kFile, file in enumerate(files):
        r = get_objective_value(file)
        for block in r["design_solver_sol"].blocks:
            name = block.ddrivers.name

            if isinstance(block.ddrivers, InductorDDrivers):
                all_ddrivers["DeltaIN"][name][kFile] = block.ddrivers.DeltaIN
                all_ddrivers["jTarget"][name][kFile] = block.ddrivers.jTarget
                all_ddrivers["Btarget"][name][kFile] = block.ddrivers.Btarget
                all_ddrivers["Kw"][name][kFile] = block.ddrivers.Kw
            if isinstance(block.ddrivers, CapacitorDDrivers):
                all_ddrivers["DeltaVN"][name][kFile] = block.ddrivers.DeltaVN
    return all_ddrivers


def plot_gamma_curve(files):

    gs_kw = dict(width_ratios=[1, 0.1], height_ratios=[1, 1])
    fig2, axs = plt.subplot_mosaic([["curve", "curve"], ["table", "click"]], gridspec_kw=gs_kw)
    optim_results, design_sols = get_optims_data(files)
    weights = optim_results["total_weights"]
    losses = optim_results["total_losses"]
    good_idx = [0]
    fig2.bouton = mwdg.Button(axs["click"], "plecs")

    def on_clicked(event):
        compare_plecs_and_design_solution(design_sols[good_idx[0]])

    fig2.bouton.on_clicked(on_clicked)

    points = np.array([weights, losses]).T.reshape(-1, 1, 2)
    segments = np.concatenate([points[:-1], points[1:]], axis=1)
    norm = LogNorm(optim_results["gammas"].min(), optim_results["gammas"].max())
    lc = LineCollection(segments, cmap="viridis", norm=norm)
    lc.set_array(optim_results["gammas"])
    lc.set_linewidth(2)

    line = axs["curve"].add_collection(lc)
    axs["curve"].scatter(
        weights, losses, c=optim_results["gammas"], cmap="viridis", norm=norm, picker=True
    )
    txtbox = axs["curve"].text(0, 0, "")
    one_point = axs["curve"].scatter(0, 0, c="r")
    # 3 colonnes
    head_colors = [to_rgba(CSS4_COLORS["darkkhaki"]) for k in [0, 1, 2]]

    def on_pick(event):
        # idx = np.argmin(abs(event.xdata - weights))
        idx = event.ind[0]
        txt = "\n".join(
            [
                f"{n}:{k:.3g}"
                for n, k in zip(["weight", "losses"], design_sols[idx].weight_and_losses())
            ]
        )
        txtbox.set_text(f" {txt} ")
        one_point.set_offsets((weights[idx], losses[idx]))
        txtbox.set_x(weights[idx])
        txtbox.set_y(losses[idx])
        print(f"idx: {idx}")
        good_idx[0] = idx
        axs["table"].clear()
        axs["table"].axis("off")
        all_values = {n: c.value for n, c in design_sols[idx].all_components().items()}
        df = pd.DataFrame.from_dict(
            {
                "weights": design_sols[idx].weights,
                "losses": design_sols[idx].losses,
                "values": all_values,
            }
        )
        df_format = df.map(lambda x: f"{x:.3g}" if isinstance(x, float) else f"{
            x.split(":")[1].strip()[:10]}")
        axs["table"].table(cellText=df_format, loc="center", colColours=head_colors)
        axs["table"].set_position([0.25, 0.1, 0.5, 0.35])
        # one_point
        plt.draw()
        # fig2.tight_layout()

    fig2.canvas.mpl_connect("pick_event", on_pick)
    axs["curve"].set_xlim(
        [min(optim_results["total_weights"]), max(optim_results["total_weights"])]
    )
    axs["curve"].set_ylim([min(optim_results["total_losses"]), max(optim_results["total_losses"])])
    fig2.colorbar(line, ax=axs["curve"], label="$\\gamma$")
    xlim = axs["curve"].get_xlim()
    ylim = axs["curve"].get_ylim()
    # np.mean(optim_results['total_weights']),
    # np.mean(optim_results['total_losses']),
    axs["curve"].text(
        0.9 * xlim[1],
        0.9 * ylim[1],
        r"obj = $(1-\gamma) . weight + \gamma. losses$",
        bbox={"facecolor": "white", "alpha": 0.5, "pad": 10},
        horizontalalignment="right",
        verticalalignment="top",
    )
    # plt.plot(optim_weight, optim_losses)
    axs["curve"].set_xlabel("weight [kg]")
    axs["curve"].set_ylabel("losses [W]")


def plot_design_drivers(files):
    all_ddrivers = get_design_drivers(files)
    n_subplots = len(all_ddrivers)
    n_row = int(np.ceil(np.sqrt(n_subplots)))
    n_col = int(np.ceil(n_subplots / n_row))
    fig, axs = plt.subplots(n_row, n_col, figsize=(8, 6))
    axs_f = axs.flatten()
    for k, n in enumerate(all_ddrivers):
        for component, values in all_ddrivers[n].items():
            axs_f[k].plot(values, label=component)
        axs_f[k].set_title(n)
        axs_f[k].legend()
        axs_f[k].grid()


def plot_optim_results(files):
    optim_results, design_sols = get_optims_data(files)
    fig, axs = plt.subplot_mosaic(
        """
    014
    223
    """,
        sharex=True,
        figsize=(16.0, 9.0),
    )
    axs["0"].plot(
        optim_results["gammas"], optim_results["total_losses"], label="optimized", marker="o"
    )
    # axs["0"].plot(gammas, init_losses, label="initial")
    axs["0"].set_title("sum of losses")
    axs["0"].set_ylabel("losses [W]")
    axs["1"].plot(
        optim_results["gammas"],
        optim_results["total_losses"],
        label="sum of filter and switch losses",
    )
    axs["1"].plot(
        optim_results["gammas"], optim_results["filter_losses"], label="sum of filter losses"
    )
    axs["1"].set_ylabel("losses [W]")
    axs["1"].set_title("optimized losses")

    axs["2"].plot(optim_results["gammas"], optim_results["total_weights"], label="optimized")
    # axs["2"].plot(gammas, init_weight, label="initial")
    axs["2"].set_title("sum of filter weight")
    axs["2"].set_ylabel("weight [kg]")

    axs["3"].plot(optim_results["gammas"], optim_results["fSw"], label="optimized")
    # axs["3"].plot(gammas, init_swf, label="initial")
    axs["3"].set_title("switching frequency [Hz]")
    axs["4"].plot(optim_results["gammas"], optim_results["efficiency"], label="eff optimized")

    plt.show()
    plt.pause(0.1)
    dirname = Path(files[0]).parent
    fig.suptitle(f"{dirname}")


def plot_passive_comp(files):
    fig, axs = plt.subplot_mosaic(
        """
    AB
    CD
    """,
        sharex=True,
        figsize=(16.0, 9.0),
    )
    # x0 = range(len(files))
    optim_results, _ = get_optims_data(files)
    ax_x = optim_results["gammas"]
    capas, inds = get_passive_weight_and_losses(files)
    axs["A"].stackplot(ax_x, capas["weight"], labels=capas["names"])
    axs["A"].set_ylabel("weight [kg]")

    axs["B"].stackplot(ax_x, inds["weight"], labels=inds["names"])
    axs["B"].set_ylabel("weight [kg]")

    axs["C"].stackplot(ax_x, capas["losses"], labels=capas["names"])
    axs["C"].set_ylabel("losses [W]")

    axs["D"].stackplot(ax_x, inds["losses"], labels=inds["names"])
    axs["D"].set_ylabel("losses [W]")

    for ax in axs.values():
        ax.legend()
        ax.set_xlabel(r"$\gamma$ values")

    fig.tight_layout()


def plot_sweep_gamma_results(files_startswith="sweep_gamma*", files=None):
    """to plot results of optimizations

    files: result files to plot; if None, every file starting with files_startswith
    (all sweeps found in the folder: they must share the same block names)
    """
    cmap = mpl.colormaps["viridis"]
    if files is None:
        files = sorted(glob.glob(f"{files_startswith}*"))
    n_files = len(files)
    print(files)
    # gamma curve
    plt.ion()
    plot_optim_results(files)
    plt.pause(0.1)

    plot_passive_comp(files)
    plt.show()
    plt.pause(0.1)

    # ddrivers
    plot_design_drivers(files)
    plt.pause(0.1)
    plt.ioff()
    plot_gamma_curve(files)
    plt.show()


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
