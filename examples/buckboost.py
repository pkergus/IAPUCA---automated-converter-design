"""Non-inverting two-stage buck-boost of the ISIE 2027 paper (Section IV.B).

The converter is built from two chains of design blocks, coupled at the DC link:

    V_IN - C_in - MacroCell A - L_A -+- L_B - MacroCell B - C_out - V_OUT
                                   C_link

    stage A (buck):  V_IN -> V_LINK, power flowing from the HV to the LV side
    stage B (boost): V_LINK -> V_OUT, written as an HV/LV chain (HV = output)
                     with a negative LV current (power flowing from LV to HV)

900 V -> 800 V, 200 kW, DC link at 500 V, two-level MacroCells (nS = nP = 1).
Each chain is closed by an LV source imposing the DC-link operating point
(V_LINK, +/- P / V_LINK) and is solved by the design solver of the library.
The stages are coupled by this operating point and by the DC-link capacitor:
both chains share its design driver, and each one sizes the part absorbing its
own ripple current, so that C_link = C_A + C_B (worst case). The design
drivers of both stages are optimized together, with the cost
    (1 - gamma) * (mass_A + mass_B) / m0 + gamma * (losses_A + losses_B) / P0,
m0 and P0 being the mass and losses of the default design.

Usage, from the root of the repository:

    uv run python examples/buckboost.py                  # default design, sweep, figures
    uv run python examples/buckboost.py --design-only    # default design only
    uv run python examples/buckboost.py --figures-only   # figures from the last sweep

Everything is written to the output/ folder.
"""

import argparse
import logging
import pickle
import warnings
from copy import deepcopy
from datetime import datetime

import numpy as np
from scipy.optimize import minimize
from tqdm.contrib.concurrent import process_map

from dc_converter_design import DesignSolver, make_dc_designer_chain
from dc_converter_design.databases.switch_db import Diode, Igbt
from dc_converter_design.designers import (
    CDesigner,
    HvSourceDesigner,
    LDesigner,
    LvSourceDesigner,
    XCellDesigner,
)
from dc_converter_design.optim_dc_design import (
    MAX_DUTY_RATIO,
    MIN_DUTY_RATIO,
    get_param_bounds,
    get_params,
    save_results,
)
from dc_converter_design.types import DesignerSide
from figures import plot_block_split, plot_ddrivers_gamma, plot_front
from helpers import (
    DEFAULT_DDRIVERS,
    FIGURES_DIR,
    apply_default_ddrivers,
    clear_results,
    gamma_label,
    print_optim_variables,
    result_files,
    results_dir,
)
from tables import print_ddrivers_rows, print_front_rows

# two-level cells (nS = 1) with the full input voltage on each switch: the
# flying-capacitor sizing divides by a zero voltage margin, but no flying
# capacitor is built
warnings.filterwarnings("ignore", message="divide by zero", category=RuntimeWarning)

logger = logging.getLogger(__name__)
CASE = "buckboost"  # results in output/buckboost/

# ============================================================================
# Specifications (Table IV of the paper)
# ============================================================================
V_IN = 900.0       # input voltage (V)
V_OUT = 800.0      # output voltage (V)
P = 200e3          # transferred power (W)
V_LINK = 500.0     # DC-link voltage (V), must be below min(V_IN, V_OUT)
XCELL_A = {"nS": 1, "nP": 1, "fSw": 10e3}  # buck MacroCell  (V_IN -> V_LINK)
XCELL_B = {"nS": 1, "nP": 1, "fSw": 10e3}  # boost MacroCell (V_LINK -> V_OUT)
# two-level legs: each switch blocks V_IN or V_OUT and carries P / V_LINK = 400 A
IGBT_FILE = "1700V 0800A 5SND_0800M170100_IGBT.json"
DIODE_FILE = "1700V 0800A 5SND_0800M170100_Diode.json"
# voltage allowed per switch = K_DESIGN_V x 900 V, the highest voltage of the
# loss tables of the 1700 V modules (the library default, 0.8, would stop at 720 V)
K_DESIGN_V = 1.0

# Default design drivers: those of helpers.DEFAULT_DDRIVERS, except a 50 % ripple
# for the 400 A DC-link inductors and a 1 % ripple for the capacitors, within the
# 5 % limit of BB_BOUNDS
BB_DDRIVERS = deepcopy(DEFAULT_DDRIVERS)
BB_DDRIVERS["inductor"]["DeltaIN"] = 0.5
BB_DDRIVERS["inductor"]["jTarget"] = 2.0  # A/mm2
BB_DDRIVERS["capacitor"]["DeltaVN"] = 0.01

# Per-component bounds of the optimization, as for the FCML: the shunt
# capacitors set the voltage ripple of the input and output ports and of the
# DC link. L_A, L_B and the MacroCell drivers keep the global bounds.
BB_BOUNDS = {
    ("C_in", "DeltaVN"): (0.001, 0.05),    # pk-pk voltage ripple <= 5 %
    ("C_link", "DeltaVN"): (0.001, 0.05),
    ("C_out", "DeltaVN"): (0.001, 0.05),
}

GAMMA_VALUES = np.logspace(np.log10(0.02), np.log10(0.8), 10)  # gamma sweep
N_PROC = 4  # optimizations run in parallel

# blocks in power-flow order, for the mass and loss figures (stage B is built
# from its output side)
BLOCK_ORDER = ["C_in", "xCell_A", "L_A", "C_link", "L_B", "xCell_B", "C_out"]


# ============================================================================
# Converter
# ============================================================================
def _rename_stage(chain, stage, hv_label):
    """Give the blocks of one stage unique names (both chains come from the same
    factory and would otherwise share names such as "xCell", "L2", "C1")."""
    hv_k = lv_k = 0
    for d in chain:
        dd = d.ddrivers
        if isinstance(d, HvSourceDesigner):
            dd.name = hv_label.upper()
        elif isinstance(d, LvSourceDesigner):
            dd.name = f"LINK_{stage}"
        elif isinstance(d, XCellDesigner):
            dd.name = f"xCell_{stage}"
            dd.cFly.name = f"cFly_{stage}"
        elif d.side == DesignerSide.HV:  # filter between the outer source and the MacroCell
            hv_k += 1
            kind = "C" if isinstance(d, CDesigner) else "L"
            dd.name = f"{kind}_{hv_label}" + (f"{hv_k}" if hv_k > 2 else "")
        else:  # LV side: star inductor, then the DC-link filter
            lv_k += 1
            if isinstance(d, LDesigner) and lv_k == 1:
                dd.name = f"L_{stage}"
            else:
                kind = "C" if isinstance(d, CDesigner) else "L"
                dd.name = f"{kind}_link,{stage}" + (f"{lv_k}" if lv_k > 2 else "")
    return chain


def _xcell(chain):
    return next(d for d in chain if isinstance(d, XCellDesigner))


def _link_capacitor(chain):
    return next(d for d in chain if isinstance(d, CDesigner) and d.side == DesignerSide.LV)


def make_buckboost_chains(v_in=V_IN, v_out=V_OUT, p=P, v_link=V_LINK,
                          xcell_a=XCELL_A, xcell_b=XCELL_B,
                          igbt_file=IGBT_FILE, diode_file=DIODE_FILE):
    """Return [chain_A, chain_B]: one capacitor on each outer port (nHv = 1),
    L + C on the DC-link side (nLv = 2), the DC-link capacitor design driver
    being shared by both chains."""
    if not v_link < min(v_in, v_out):
        raise ValueError(f"V_LINK={v_link} V must be below min(V_IN, V_OUT)={min(v_in, v_out)} V")
    i_link = p / v_link
    chain_a = make_dc_designer_chain(vHv=v_in, vLv=v_link, iLv=i_link,
                                     xcell=dict(xcell_a), nHv=1, nLv=2)
    chain_b = make_dc_designer_chain(vHv=v_out, vLv=v_link, iLv=-i_link,
                                     xcell=dict(xcell_b), nHv=1, nLv=2)
    chains = [_rename_stage(chain_a, "A", "in"), _rename_stage(chain_b, "B", "out")]

    igbt, diode = Igbt(igbt_file), Diode(diode_file)
    for ch, v_hv in zip(chains, (v_in, v_out)):
        xdd = _xcell(ch).ddrivers
        xdd.igbt, xdd.diode = igbt, diode
        xdd.kDesignV = K_DESIGN_V
        v_sw_max = xdd.kDesignV * xdd.vRatingSC
        if v_hv / xdd.nS > v_sw_max:
            raise ValueError(f"{xdd.name}: {v_hv / xdd.nS:.0f} V per switch > {v_sw_max:.0f} V "
                             f"(kDesignV x {xdd.vRatingSC:.0f} V): increase nS")

    # one DC-link capacitor: chain B uses the design driver of chain A
    shared = _link_capacitor(chains[0]).ddrivers
    shared.name = "C_link"
    _link_capacitor(chains[1]).ddrivers = shared
    return chains


def default_chains():
    """[chain_A, chain_B] with the default design drivers."""
    chains = make_buckboost_chains()
    for ch in chains:
        apply_default_ddrivers(ch, BB_DDRIVERS)  # C_link is shared: set twice to the same value
    return chains


def solve_stages(chains):
    """Solve each stage; return the list of DesignSolutions."""
    return [DesignSolver().solve(ch, verbose=False) for ch in chains]


def totals(sols):
    """Total mass (kg) and losses (W) of all stages."""
    wl = np.array([s.weight_and_losses() for s in sols])
    return float(wl[:, 0].sum()), float(wl[:, 1].sum())


def link_capacitor_summary(sols):
    """Total value, mass and losses of the shared DC-link capacitor."""
    parts = [c for s in sols for c in s.capacitors if c.name == "C_link"]
    return (sum(c.value for c in parts), sum(c.weight for c in parts),
            sum(c.losses for c in parts))


def print_stages(sols):
    for s, name in zip(sols, ("A (buck)", "B (boost)")):
        print(f"\n--- Stage {name} ---")
        s.print_sol()
    mass, losses = totals(sols)
    c_val, c_mass, c_loss = link_capacitor_summary(sols)
    print("-" * 80)
    print(f"C_link (shared, = C_A + C_B): {c_val * 1e6:.4g} µF, {c_mass:.3g} kg, {c_loss:.3g} W")
    print(f"Total: mass {mass:.4g} kg, losses {losses:.4g} W "
          f"({100 * losses / P:.2f} % of {P / 1e3:.0f} kW)")


# ============================================================================
# Joint optimization of both stages
# ============================================================================
PENALTY = 1e12  # cost of an infeasible design, far above any real design


def param_bounds(param):
    """Bounds of one design driver: the global bounds, except the
    per-component bounds of BB_BOUNDS."""
    return get_param_bounds(param, BB_BOUNDS)


def get_all_params(chains):
    """Design drivers of both stages, each counted once (C_link is shared); the
    flying-capacitor driver is dropped for two-level cells (nS = 1)."""
    params, seen = [], set()
    for ch in chains:
        no_cfly = {id(d.ddrivers.cFly) for d in ch
                   if isinstance(d, XCellDesigner) and d.ddrivers.nS == 1}
        for dd, attr in get_params(ch):
            if id(dd) in no_cfly or (id(dd), attr) in seen:
                continue
            seen.add((id(dd), attr))
            params.append((dd, attr))
    return params


def set_vector(params, x_n):
    """Set the design drivers from a normalized vector (0..1 between the bounds)."""
    for p, value in zip(params, x_n):
        b = param_bounds(p)
        setattr(p[0], p[1], float(b.lb[0] + value * (b.ub[0] - b.lb[0])))


def joint_objective(x, chains, params, gamma, ref):
    """(1 - gamma) * mass / m0 + gamma * losses / P0 (totals of both stages) for a
    normalized vector x; ref = (m0, P0), mass and losses of the default design."""
    set_vector(params, x)
    try:
        sols = solve_stages(chains)
    except ValueError:  # the design loop has no solution
        return PENALTY
    for s in sols:
        for cell in s.xCells:
            duty = cell.v2 / cell.v1
            if not (MIN_DUTY_RATIO <= duty <= MAX_DUTY_RATIO) or s._x is None:
                return PENALTY
    mass, losses = totals(sols)
    return (1 - gamma) * mass / ref[0] + gamma * losses / ref[1]


def optim_buckboost(chains, gamma, basename, ref, max_restarts=10):
    """SLSQP optimization of both stages; the results are saved to a pickle file.

    ref = (m0, P0) normalizes the cost. The cost is also divided by its value at
    the current point, and SLSQP is restarted from its result with an updated
    scale until the relative improvement is below 1e-6 (SLSQP otherwise tends to
    stop early). Returns the name of the result file.
    """
    tic = datetime.now()
    params = get_all_params(chains)
    x = np.full(len(params), 0.5)  # centre of the normalized box
    nit = nfev = 0
    for _ in range(max_restarts):
        f_ref = joint_objective(x, chains, params, gamma, ref)
        sol = minimize(lambda y: joint_objective(y, chains, params, gamma, ref) / f_ref, x,
                       method="SLSQP", bounds=[(0, 1)] * len(params), options={"ftol": 1e-9})
        nit += sol.nit
        nfev += sol.nfev + 1
        improvement = 1.0 - sol.fun
        if improvement > 0:
            x = sol.x
        if improvement < 1e-6:
            break
    sol.x, sol.fun, sol.nit, sol.nfev = x, joint_objective(x, chains, params, gamma, ref), nit, nfev
    set_vector(params, x)  # the chains hold the optimized design drivers
    toc = datetime.now()
    results = {
        "solution": sol,
        "chains": chains,
        "design_solutions": solve_stages(chains),
        "gamma": gamma,
        "ref": ref,             # (m0, P0) normalizing the cost
        "bounds": BB_BOUNDS,    # per-component bounds of this optimization
        "v_link": chains[0][-1].ddrivers.v,
        "date": toc,
        "elapsed_s": (toc - tic).total_seconds(),
    }
    if not sol.success:
        logger.warning(f"gamma={gamma:.3g}: {sol.message}")
    return save_results(basename, results)


def _sweep_worker(args):
    chains, k, gamma, base_name, ref = args
    return optim_buckboost(chains, gamma, basename=f"{base_name}_{k:02d}", ref=ref)


def sweep_gamma_buckboost(chains, gamma_values, ref, base_name, nproc=N_PROC):
    """One joint optimization per value of gamma, nproc in parallel."""
    # a deep copy of the whole list keeps C_link shared between the two chains
    args = [(deepcopy(chains), k, g, base_name, ref) for k, g in enumerate(gamma_values)]
    tic = datetime.now()
    process_map(_sweep_worker, args, max_workers=nproc)
    print(f"Sweep done in {(datetime.now() - tic).total_seconds():.1f} s")


# ============================================================================
# Results
# ============================================================================
def load_results(files):
    """Read the sweep results: rows for the Pareto table, the design-driver
    table, the split between stages, and the design solutions of each point."""
    rows_front, rows_dd, stage_rows, sols_rows = [], [], [], []
    for f in files:
        with open(f, "rb") as fd:
            d = pickle.load(fd)
        mass, losses = totals(d["design_solutions"])
        sol = d["solution"]
        rows_front.append((d["gamma"], losses, mass, d["elapsed_s"], d["date"],
                           int(sol.get("nit", 0)), int(sol.get("nfev", 0))))
        values = {(dd.name, a): float(getattr(dd, a)) for dd, a in get_all_params(d["chains"])}
        rows_dd.append((d["gamma"], values, losses, mass))
        stage_rows.append((d["gamma"], [s.weight_and_losses() for s in d["design_solutions"]],
                           [_xcell(ch).ddrivers.fSw for ch in d["chains"]]))
        sols_rows.append((d["gamma"], d["design_solutions"]))
    return rows_front, rows_dd, stage_rows, sols_rows


def print_stage_split(stage_rows):
    print("\n" + "=" * 80)
    print("Split between the stages")
    print("=" * 80)
    print(f"{'gamma':>9s} | {'A: mass':>9s} {'losses':>8s} {'fSw':>7s} | "
          f"{'B: mass':>9s} {'losses':>8s} {'fSw':>7s}")
    print(f"{'':>9s} | {'(kg)':>9s} {'(kW)':>8s} {'(kHz)':>7s} | {'(kg)':>9s} {'(kW)':>8s} {'(kHz)':>7s}")
    for g, wl, fsw in sorted(stage_rows, key=lambda r: r[0]):
        (ma, pa), (mb, pb) = wl
        print(f"{gamma_label(g):>9s} | {ma:9.1f} {pa / 1e3:8.2f} {fsw[0] / 1e3:7.1f} | "
              f"{mb:9.1f} {pb / 1e3:8.2f} {fsw[1] / 1e3:7.1f}")


def paper_outputs(files, sols_default):
    """Tables and figures of Section IV.B, from the sweep results."""
    rows_front, rows_dd, stage_rows, sols_rows = load_results(files)
    print_front_rows(rows_front)
    print_stage_split(stage_rows)
    print_ddrivers_rows(rows_dd, caption="Optimized design drivers of the buck-boost "
                        "along the Pareto front", label="tab:ddrivers_buckboost")
    # switching frequencies of both stages versus gamma, full column width
    plot_ddrivers_gamma(rows_dd, [(r"$f_{\mathrm{sw}}$ (kHz)", 1e-3,
                                   [(("xCell_A", "fSw"), "Stage A"),
                                    (("xCell_B", "fSw"), "Stage B")])],
                        FIGURES_DIR / "ddrivers_buckboost_fsw_full.pdf", figsize=(3.5, 1.9))
    plot_front([r[0] for r in rows_front], [r[2] for r in rows_front], [r[1] for r in rows_front],
               FIGURES_DIR / "pareto_front_buckboost.pdf", reference=totals(sols_default))
    plot_block_split([g for g, _ in sols_rows], [s for _, s in sols_rows], FIGURES_DIR,
                     suffix="_buckboost", reference_sol=sols_default,
                     block_order=BLOCK_ORDER, stage_labels=["A", "B"])


def main():
    parser = argparse.ArgumentParser(description="two-stage buck-boost of the ISIE 2027 paper")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--design-only", action="store_true",
                       help="compute the default design only")
    group.add_argument("--figures-only", action="store_true",
                       help="tables and figures from the results of the last sweep")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    # 1. Default design
    print("=" * 80)
    print(f"1. Default design: buck-boost {V_IN:.0f} V -> {V_LINK:.0f} V (DC link) -> "
          f"{V_OUT:.0f} V, {P / 1e3:.0f} kW")
    print("=" * 80)
    chains = default_chains()
    sols_default = solve_stages(chains)
    print_stages(sols_default)
    ref = totals(sols_default)  # normalizes the cost, drawn as a black cross
    print_optim_variables(get_all_params(chains), param_bounds)
    if args.design_only:
        return

    # 2. Gamma sweep, both stages optimized together
    if not args.figures_only:
        print("\n" + "=" * 80)
        print(f"2. Gamma sweep: {len(GAMMA_VALUES)} optimizations, {N_PROC} in parallel")
        print("=" * 80)
        print("gamma = " + ", ".join(f"{g:.3g}" for g in GAMMA_VALUES))
        clear_results(CASE)
        sweep_gamma_buckboost(chains, GAMMA_VALUES, ref, base_name=str(results_dir(CASE) / "gamma"))

    # 3. Tables and figures
    files = result_files(CASE)
    if not files:
        print("No optimization results: run the script without --figures-only first.")
        return
    paper_outputs(files, sols_default)


if __name__ == "__main__":
    main()
