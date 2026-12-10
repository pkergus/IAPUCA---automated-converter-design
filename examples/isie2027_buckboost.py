"""
Non-inverting two-stage buck-boost built from two single-stage designer chains.

    V_IN ─ C_in ─ xCell_A ─ L_A ─┬─ L_B ─ xCell_B ─ C_out ─ V_OUT
                                C_link
                                 │
    stage A (buck)  : V_IN  -> V_LINK, power flowing HV -> LV
    stage B (boost) : V_LINK -> V_OUT, written as an HV/LV chain (HV = output)
                      with a negative LV current (power flowing LV -> HV)

Each stage is one ``make_dc_designer_chain`` chain, solved by the existing
DesignSolver; the stages are coupled by the DC-link operating point
(V_LINK, P / V_LINK). Both stages are optimized together: the design drivers
of the two chains form one vector and the cost is
    (1 - gamma) * (mass_A + mass_B) + gamma * (losses_A + losses_B).

Modelling assumptions (single-stage model reused as is):
  * currents follow from the power balance without losses (i1 = v2 * i2 / v1);
  * one DC-link capacitor C_link shared by both stages: both chains use the
    SAME design driver (one ripple target DeltaV_link), each stage sizes the
    part of C_link absorbing its own ripple current,
        C_link = C_A + C_B = (dI_A / (4 f_A) + dI_B / (4 f_B)) / (DeltaV_link * V_link),
    i.e. the capacitor needed when both ripples add up (worst case). The
    capacitor model is linear in C, so mass and losses of C_link are exactly
    the sums of both parts.
The cost is normalized by the mass m0 and losses P0 of the default design:
    (1 - gamma) * mass / m0 + gamma * losses / P0.
"""

import argparse
import logging
import pickle
import warnings
from copy import deepcopy
from datetime import datetime

import numpy as np
import matplotlib.pyplot as plt
from scipy.optimize import minimize, Bounds
from tqdm.contrib.concurrent import process_map

import dc_converter_design
from dc_converter_design import make_dc_designer_chain, DesignSolver
from dc_converter_design.designers import (
    HvSourceDesigner,
    LvSourceDesigner,
    XCellDesigner,
    LDesigner,
    CDesigner,
)
from dc_converter_design.types import DesignerSide
from dc_converter_design.databases.switch_db import Igbt, Diode
from dc_converter_design.optim_dc_design import (
    get_params,
    get_param_bounds,
    save_results,
    EXCESSIVE_LOSS,
    EXCESSIVE_WEIGHT,
    MIN_DUTY_RATIO,
    MAX_DUTY_RATIO,
)

# paper-style tables and figure shared with the single-stage study
from isie2027 import (
    latest_sweep_files,
    print_front_rows,
    print_ddrivers_rows,
    plot_front,
    plot_block_split,
    plot_ddrivers_gamma,
    _gamma_label,
    apply_step1_ddrivers,
    STEP1_DDRIVERS,
)

# two-level cells (nS = 1) at V_HV = kDesignV x vRatingSC: the flying-capacitor
# sizing divides by a zero voltage margin, but no flying capacitor is built
warnings.filterwarnings("ignore", message="divide by zero", category=RuntimeWarning)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ============================================================================
# Specifications
# ============================================================================
# Two-level legs (nS = nP = 1): each switch blocks the full V_IN or V_OUT and
# carries the full DC-link current P / V_LINK = 400 A, i.e. about 900 V / 400 A
# per switch for a 1700 V / 800 A module.
V_IN = 900.0       # input voltage (V)
V_OUT = 800.0      # output voltage (V)
P = 200e3          # transferred power (W)
I_OUT = P / V_OUT  # output current (A)
V_LINK = 500.0     # DC-link voltage (V), must be below min(V_IN, V_OUT)
# default design: default design drivers of the single-stage study
# (STEP1_DDRIVERS of isie2027.py, fSw = 10 kHz) except the inductor current
# ripple, raised from 30 % to 50 % (upper bound): the 400 A DC-link inductors
# weigh 2395 kg at 30 %, 768 kg at 50 %, for the same losses (9.9 kW)
BB_DDRIVERS = deepcopy(STEP1_DDRIVERS)
BB_DDRIVERS["inductor"]["DeltaIN"] = 0.5
BB_DDRIVERS["inductor"]["jTarget"] = 2.0   # A/mm², default current density for the buck-boost
# capacitor ripple within the 5 % limit of BB_BOUNDS, as the FCML default (1 %)
BB_DDRIVERS["capacitor"]["DeltaVN"] = 0.01
XCELL_A = {"nS": 1, "nP": 1, "fSw": 10e3}  # buck MacroCell   (V_IN   -> V_LINK)
XCELL_B = {"nS": 1, "nP": 1, "fSw": 10e3}  # boost MacroCell  (V_LINK -> V_OUT)
IGBT_FILE = "1700V 0800A 5SND_0800M170100_IGBT.json"
DIODE_FILE = "1700V 0800A 5SND_0800M170100_Diode.json"
# voltage per switch allowed = K_DESIGN_V x 900 V (highest voltage of the loss
# tables of the 1700 V modules); the library default 0.8 would stop at 720 V
K_DESIGN_V = 1.0

BASE_NAME = "buckboost_gamma"  # result files: buckboost_gamma_XX_NNN.pkl
# blocks in power-flow order (stage B is built from its output side)
BLOCK_ORDER = ["C_in", "xCell_A", "L_A", "C_link", "L_B", "xCell_B", "C_out"]

# Per-component bounds of the optimization, as for the FCML (FCML_BOUNDS of
# isie2027.py): the shunt capacitors set the voltage ripple of the input and
# output ports and of the DC link. L_A, L_B and the MacroCell drivers keep the
# global bounds of get_param_bounds. Same limit as the FCML capacitors.
# panels of the design-driver figure (see plot_ddrivers_gamma): one curve per stage
BB_DDRIVER_PANELS = [
    (r"$f_{\mathrm{sw}}$ (kHz)", 1e-3, [(("xCell_A", "fSw"), "Stage A"),
                                        (("xCell_B", "fSw"), "Stage B")]),
    (r"$j_T$ (A/mm$^2$)", 1.0, [(("L_A", "jTarget"), r"$L_{\mathrm{A}}$"),
                                (("L_B", "jTarget"), r"$L_{\mathrm{B}}$")]),
]

BB_BOUNDS = {
    ("C_in", "DeltaVN"): (0.001, 0.05),    # pk-pk voltage ripple <= 5 %
    ("C_link", "DeltaVN"): (0.001, 0.05),
    ("C_out", "DeltaVN"): (0.001, 0.05),
}


# ============================================================================
# Converter construction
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
        elif d.side == DesignerSide.HV:  # filter between the outer source and the xCell
            hv_k += 1
            kind = "C" if isinstance(d, CDesigner) else "L"
            dd.name = f"{kind}_{hv_label}" + (f"{hv_k}" if hv_k > 2 else "")
        else:  # LV side: LStar inductor, then the DC-link filter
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
    """Return [chain_A, chain_B] of the two-stage buck-boost of the paper figure:
    capacitor on each outer port (nHv=1), L + C on the DC-link side (nLv=2),
    the DC-link capacitor design driver being shared by both chains."""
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


def param_bounds(param):
    """Bounds of one design driver: those of the single-stage study, except the
    per-component bounds of BB_BOUNDS."""
    return get_param_bounds(param, BB_BOUNDS)


def set_vector(params, x_n):
    """Set the design drivers from a normalized vector (0..1 between the bounds)."""
    for p, value in zip(params, x_n):
        b = param_bounds(p)
        setattr(p[0], p[1], float(b.lb[0] + value * (b.ub[0] - b.lb[0])))


def solve_stages(chains):
    """Solve each stage; return the list of DesignSolutions."""
    return [DesignSolver().solve(ch, verbose=False) for ch in chains]


def totals(sols):
    """Total mass (kg) and losses (W) of all stages."""
    wl = np.array([s.weight_and_losses() for s in sols])
    return float(wl[:, 0].sum()), float(wl[:, 1].sum())


def get_all_params(chains):
    """Design drivers of all stages, each counted once (C_link is shared);
    the flying-capacitor driver is dropped for two-level cells (nS = 1)."""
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


def link_capacitor_summary(sols):
    """Total value / mass / losses of the shared DC-link capacitor."""
    parts = [c for s in sols for c in s.capacitors if c.name == "C_link"]
    return (sum(c.value for c in parts), sum(c.weight for c in parts),
            sum(c.losses for c in parts))


def print_stages(sols, title):
    print("=" * 80)
    print(title)
    print("=" * 80)
    for s, name in zip(sols, ("A (buck)", "B (boost)")):
        print(f"\n--- Stage {name} ---")
        s.print_sol()
    mass, losses = totals(sols)
    c_val, c_mass, c_loss = link_capacitor_summary(sols)
    print("-" * 80)
    print(f"C_link (partagé, = C_A + C_B) : {c_val * 1e6:.4g} µF, {c_mass:.3g} kg, {c_loss:.3g} W")
    print(f"Total : masse = {mass:.4g} kg, pertes = {losses:.4g} W "
          f"({100 * losses / P:.2f} % de {P / 1e3:.0f} kW)")
    print("-" * 80)


# ============================================================================
# Joint optimization of both stages
# ============================================================================
# cost returned for an infeasible design: must be far above any real design
# (the single-stage value EXCESSIVE_LOSS + EXCESSIVE_WEIGHT = 2e5 is below the
# cost of the starting point here, which made failed designs look attractive)
PENALTY = 1e12


def joint_objective(x, chains, params, gamma, ref):
    """(1 - gamma) * mass / m0 + gamma * losses / P0 (totals of both stages) for a
    normalized vector x; ref = (m0, P0), mass and losses of the default design."""
    set_vector(params, x)
    try:
        sols = solve_stages(chains)
    except ValueError:  # design solver did not converge
        return PENALTY
    for s in sols:
        for cell in s.xCells:
            duty = cell.v2 / cell.v1
            if not (MIN_DUTY_RATIO <= duty <= MAX_DUTY_RATIO) or s._x is None:
                return PENALTY
    mass, losses = totals(sols)
    return (1 - gamma) * mass / ref[0] + gamma * losses / ref[1]


def optim_buckboost(chains, gamma, basename=BASE_NAME, max_restarts=10, ref=None):
    """SLSQP optimization of both stages; results saved to a pickle file.

    ref = (m0, P0) normalizes the cost; if None, the design given by the current
    design drivers of the chains (the default design).
    The cost is also divided by its value at the current point and SLSQP is
    restarted from its result with an updated scale until the relative
    improvement is below 1e-6 (SLSQP otherwise tends to stop early).
    """
    tic = datetime.now()
    if ref is None:
        ref = totals(solve_stages(chains))
    params = get_all_params(chains)
    x0 = [0.5] * len(params)
    x = np.array(x0)
    nit = nfev = 0
    for _ in range(max_restarts):
        f_ref = joint_objective(x, chains, params, gamma, ref)
        sol = minimize(lambda y: joint_objective(y, chains, params, gamma, ref) / f_ref, x, method="SLSQP",
                       bounds=[(0, 1)] * len(params), options={"ftol": 1e-9})
        nit += sol.nit
        nfev += sol.nfev + 1
        improvement = 1.0 - sol.fun
        if improvement > 0:
            x = sol.x
        if improvement < 1e-6:
            break
    sol.x, sol.fun, sol.nit, sol.nfev = x, joint_objective(x, chains, params, gamma, ref), nit, nfev
    set_vector(params, x)  # chains hold the optimized design drivers
    toc = datetime.now()
    results = {
        "solution": sol,
        "chains": chains,
        "design_solutions": solve_stages(chains),
        "gamma": gamma,
        "ref": ref,  # (m0, P0) normalizing the cost
        "bounds": BB_BOUNDS,  # per-component bounds used by this optimization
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


def sweep_gamma_buckboost(chains, gamma_values, nproc=4, base_name=BASE_NAME):
    # deepcopy of the whole list keeps C_link shared between the two chains
    ref = totals(solve_stages(chains))  # default design: (m0, P0)
    args = [(deepcopy(chains), k, g, base_name, ref) for k, g in enumerate(gamma_values)]
    tic = datetime.now()
    process_map(_sweep_worker, args, max_workers=nproc)
    print(f"Balayage terminé en {(datetime.now() - tic).total_seconds():.1f} s")


# ============================================================================
# Results
# ============================================================================
def load_results(files):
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
                           [ch[[isinstance(b, XCellDesigner) for b in ch].index(True)].ddrivers.fSw
                            for ch in d["chains"]]))
        sols_rows.append((d["gamma"], d["design_solutions"]))
    return rows_front, rows_dd, stage_rows, sols_rows


def print_stage_split(stage_rows):
    print("\n" + "=" * 80)
    print("Répartition par étage")
    print("=" * 80)
    print(f"{'gamma':>9s} | {'A: masse':>9s} {'pertes':>8s} {'fSw':>7s} | "
          f"{'B: masse':>9s} {'pertes':>8s} {'fSw':>7s}")
    print(f"{'':>9s} | {'(kg)':>9s} {'(kW)':>8s} {'(kHz)':>7s} | {'(kg)':>9s} {'(kW)':>8s} {'(kHz)':>7s}")
    for g, wl, fsw in sorted(stage_rows, key=lambda r: r[0]):
        (ma, pa), (mb, pb) = wl
        print(f"{_gamma_label(g):>9s} | {ma:9.1f} {pa / 1e3:8.2f} {fsw[0] / 1e3:7.1f} | "
              f"{mb:9.1f} {pb / 1e3:8.2f} {fsw[1] / 1e3:7.1f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="two-stage buck-boost design and optimization")
    parser.add_argument("-d", "--design_only", action="store_true", help="design only (no sweep)")
    args = parser.parse_args()
    logging.getLogger(dc_converter_design.optim_dc_design.__name__).setLevel(logging.WARNING)

    # 1. Design with the default design drivers (same as the single-stage study)
    chains = make_buckboost_chains()
    for ch in chains:
        apply_step1_ddrivers(ch, BB_DDRIVERS)  # C_link is shared: set twice to the same value
    print(f"Buck-boost {V_IN:.0f} V -> {V_LINK:.0f} V (DC link) -> {V_OUT:.0f} V, "
          f"{P / 1e3:.0f} kW, {IGBT_FILE.rsplit('_', 1)[0]}")
    sols0 = solve_stages(chains)
    print_stages(sols0, "1. Conception du buck-boost (design drivers par défaut)")
    mass0, losses0 = totals(sols0)  # normalize the cost and drawn as a black cross

    params = get_all_params(chains)
    print(f"Nombre de variables d'optimisation : {len(params)} (2 étages, C_link partagé)")
    for k, (dd, attr) in enumerate(params, start=1):
        b = param_bounds((dd, attr))
        print(f"  {k:2d}. {dd.name:>10s}.{attr:<8s} bornes [{b.lb[0]:.3g}, {b.ub[0]:.3g}]")

    if not args.design_only:
        # 2. Gamma sweep, both stages optimized together
        if input("voulez vous lançer un balayage de gamma ? [y/n]").lower().startswith("y"):
            n_gamma = 10
            # 0.01 ... 0.8, log-spaced
            gamma_values = np.logspace(np.log10(0.02), np.log10(0.8), n_gamma)
            print("Valeurs de gamma balayées : " + ", ".join(f"{g:.3g}" for g in gamma_values))
            sweep_gamma_buckboost(chains, gamma_values, nproc=4)

        # 3. Pareto front, tables and paper figure
        files = latest_sweep_files(BASE_NAME)
        if files:
            rows_front, rows_dd, stage_rows, sols_rows = load_results(files)
            print_front_rows(rows_front)
            print_stage_split(stage_rows)
            print_ddrivers_rows(rows_dd, caption="Optimized design drivers of the buck-boost "
                                "along the Pareto front", label="tab:ddrivers_buckboost")
            # drivers that follow gamma, as a figure
            plot_ddrivers_gamma(rows_dd, BB_DDRIVER_PANELS, out_dir="Figures_ISIE",
                                basename="ddrivers_buckboost", separate=["fsw", "jt"])
            # switching frequencies alone, full column width (as for the FCML)
            plot_ddrivers_gamma(rows_dd, BB_DDRIVER_PANELS[:1], out_dir="Figures_ISIE",
                                basename="ddrivers_buckboost_fsw_full", figsize=(3.5, 1.9))
            plot_front([r[0] for r in rows_front], [r[2] for r in rows_front],
                       [r[1] for r in rows_front], out_dir="Figures_ISIE",
                       basename="pareto_front_buckboost", reference=(mass0, losses0))
            # losses and mass of each block along the front (stacked bars)
            plot_block_split([g for g, _ in sols_rows], [s for _, s in sols_rows],
                             out_dir="Figures_ISIE", suffix="_buckboost", reference_sol=sols0,
                             block_order=BLOCK_ORDER, stage_labels=["A", "B"])
            plt.show(block=True)
