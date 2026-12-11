"""Interleaved flying capacitor converter (FCML) of the ISIE 2027 paper.

The converter is the chain of design blocks

    V_HV - L_HV - C_HV - MacroCell - L_LV - C_LV - (V_LV, I_LV)

2000 V -> 1500 V, 600 A (900 kW), MacroCell with nS = 2 cells in series and
nP = 2 interleaved legs. The script runs the steps of Section IV.A:

1. default design: the design loop is solved with the default design drivers;
2. gamma sweep: the continuous design drivers are optimized for 15 values of
   gamma (15 optimizations, 4 in parallel, a few minutes);
3. tables and figures of the paper (Pareto front, design drivers versus gamma,
   mass and losses per block);
4. PLECS validation: export of the design obtained for gamma = 0.5, and figures
   of the PLECS simulation results stored in the plecs/ folder.

The results of the sweep are saved in output/fcml_results.csv, one row per value
of gamma; the figures are saved in output/figures/ and displayed at the end.

Usage, from the root of the repository:

    uv run python examples/fcml.py                  # all the steps
    uv run python examples/fcml.py --design-only    # step 1 only
    uv run python examples/fcml.py --figures-only   # steps 3 and 4, from the last sweep
    uv run python examples/fcml.py --no-show        # do not display the figures
"""

import argparse
import logging

import numpy as np

from dc_converter_design import make_dc_designer_chain, solve_design, sweep_gamma
from dc_converter_design.design_drivers import (
    CapacitorDDrivers,
    InductorDDrivers,
    XcellDDrivers,
)
from dc_converter_design.optim_dc_design import get_param_bounds, get_params
from figures import plot_block_split, plot_ddrivers_gamma, plot_front, show_figures
from helpers import (
    FIGURES_DIR,
    OUTPUT_DIR,
    PLECS_DIR,
    apply_default_ddrivers,
    clip_to_bounds,
    print_optim_variables,
    read_results,
    result_row,
    results_csv,
    set_ddrivers,
    set_drivers_from_row,
    write_results,
)
from plecs_tools import export_plecs_point, plot_plecs_results
from tables import print_ddrivers_table, print_front_table

CASE = "fcml"  # results in output/fcml_results.csv

# ============================================================================
# Specifications (Table III of the paper)
# ============================================================================
V_HV = 2000.0  # HV source voltage (V)
V_LV = 1500.0  # LV voltage (V)
I_LV = 600.0   # LV current (A)
XCELL = {"nS": 2, "nP": 2, "fSw": 10e3}  # MacroCell; fSw is the default switching frequency
N_HV = 2       # order of the HV filter: L_HV and C_HV
N_LV = 2       # order of the LV filter: star inductors L_LV and C_LV

# Per-component bounds of the optimization (Table II of the paper). The filter
# elements next to the sources set the ripples these sources endure: L_HV the
# current of the HV source, C_HV the voltage at the HV side of the MacroCell,
# C_LV the voltage of the LV port. The other drivers keep the global bounds of
# get_param_bounds.
FCML_BOUNDS = {
    ("L_HV", "DeltaIN"): (0.001, 0.10),  # pk-pk current ripple <= 10 %
    ("C_HV", "DeltaVN"): (0.001, 0.05),  # pk-pk voltage ripple <= 5 %
    ("C_LV", "DeltaVN"): (0.001, 0.05),  # pk-pk voltage ripple <= 5 %
}

# Ripples of the default design, replacing those of DEFAULT_DDRIVERS (which
# exceed the bounds above): a small ripple on C_HV keeps L_HV light, since L_HV
# is sized by the C_HV voltage ripple; the interleaved L_LV take a large ripple.
FCML_DEFAULT_RIPPLES = {
    ("L_HV", "DeltaIN"): 0.10,
    ("C_HV", "DeltaVN"): 0.01,
    ("L_LV", "DeltaIN"): 0.40,
    ("C_LV", "DeltaVN"): 0.01,
}

GAMMA_VALUES = np.logspace(np.log10(0.03), np.log10(0.8), 15)  # gamma sweep
N_PROC = 4          # optimizations run in parallel
PLECS_GAMMA = 0.5   # gamma of the design validated in PLECS (red point of the front)


# ============================================================================
# Converter
# ============================================================================
def rename_fcml_blocks(designer_chain):
    """Name the filter blocks after their side of the MacroCell: L1, C1 (HV side)
    and L2, C2 (LV side) become L_HV, C_HV, L_LV and C_LV."""
    idx_cell = next(k for k, d in enumerate(designer_chain)
                    if isinstance(d.ddrivers, XcellDDrivers))
    for k, d in enumerate(designer_chain):
        dd = d.ddrivers
        if isinstance(dd, (InductorDDrivers, CapacitorDDrivers)):
            dd.name = f"{dd.name[0]}_{'HV' if k < idx_cell else 'LV'}"
    names = [d.ddrivers.name for d in designer_chain]
    if len(set(names)) != len(names):
        raise ValueError(f"duplicated block names {names}: filter order > 2 on one side")
    return designer_chain


def default_chain():
    """Chain of design blocks of the FCML, with the default design drivers."""
    chain = make_dc_designer_chain(vHv=V_HV, vLv=V_LV, iLv=I_LV, xcell=dict(XCELL),
                                   nHv=N_HV, nLv=N_LV)
    rename_fcml_blocks(chain)  # L1, C1, L2, C2 -> L_HV, C_HV, L_LV, C_LV
    apply_default_ddrivers(chain)
    set_ddrivers(chain, FCML_DEFAULT_RIPPLES)
    clip_to_bounds(chain, FCML_BOUNDS)  # prints any driver moved within its bounds
    return chain


# ============================================================================
# Paper outputs
# ============================================================================
def designs_of(table):
    """Designs of the result table, computed again from their design drivers:
    list of (designer chain, DesignSolution), in the order of the table."""
    designs = []
    for _, row in table.iterrows():
        chain = default_chain()
        set_drivers_from_row(get_params(chain), row)
        designs.append((chain, solve_design(chain)))
    return designs


def paper_outputs(table, ds_default):
    """Tables and figures of Section IV.A, and PLECS export, from the result table."""
    print_front_table(table)
    print_ddrivers_table(table)
    designs = designs_of(table)
    gammas = table["gamma"].to_numpy()

    # switching frequency versus gamma, full column width
    plot_ddrivers_gamma(table, [(r"$f_{\mathrm{sw}}$ (kHz)", 1e-3, [("xCell.fSw", None)])],
                        FIGURES_DIR / "ddrivers_fsw.pdf", figsize=(3.5, 1.9))
    # Pareto front, with the default design (cross) and the design validated in PLECS (red)
    plot_front(gammas, table["mass (kg)"], table["losses (W)"], FIGURES_DIR / "pareto_front.pdf",
               highlight_gamma=PLECS_GAMMA, reference=ds_default.weight_and_losses())
    # mass and losses per block
    plot_block_split(gammas, [sol for _, sol in designs], FIGURES_DIR, reference_sol=ds_default)

    # PLECS: export of the validated design, figures of the PLECS simulation results
    k = int(np.argmin(np.abs(gammas - PLECS_GAMMA)))
    if np.isclose(gammas[k], PLECS_GAMMA, rtol=0.02):
        chain, sol = designs[k]
        export_plecs_point(gammas[k], sol, chain, OUTPUT_DIR / "plecs")
    if list(PLECS_DIR.glob("data*.csv")):
        plot_plecs_results(PLECS_DIR, FIGURES_DIR)


def main():
    parser = argparse.ArgumentParser(description="FCML of the ISIE 2027 paper")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--design-only", action="store_true",
                       help="compute the default design only")
    group.add_argument("--figures-only", action="store_true",
                       help="tables and figures from the results of the last sweep")
    parser.add_argument("--no-show", action="store_true",
                        help="save the figures without displaying them")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    # 1. Default design
    print("=" * 80)
    print("1. Default design")
    print("=" * 80)
    chain = default_chain()
    ds_default = solve_design(chain)
    ds_default.print_sol()
    mass0, losses0 = ds_default.weight_and_losses()
    print(f"Default design: mass {mass0:.4g} kg (passive components), losses {losses0:.4g} W")
    print("Cost of the optimization: (1 - gamma) * mass / mass0 + gamma * losses / losses0")
    print_optim_variables(get_params(chain), lambda p: get_param_bounds(p, FCML_BOUNDS))
    if args.design_only:
        return

    # 2. Gamma sweep, saved as a table with one row per gamma
    if not args.figures_only:
        print("\n" + "=" * 80)
        print(f"2. Gamma sweep: {len(GAMMA_VALUES)} optimizations, {N_PROC} in parallel")
        print("=" * 80)
        print("gamma = " + ", ".join(f"{g:.3g}" for g in GAMMA_VALUES))
        results = sweep_gamma(chain, GAMMA_VALUES, N_PROC, ref=(mass0, losses0),
                              bounds=FCML_BOUNDS)
        write_results([result_row(r, r["design_solution"], get_params(r["designer_chain"]))
                       for r in results], results_csv(CASE))

    # 3. and 4. Tables, figures and PLECS
    table = read_results(results_csv(CASE))
    if table is None:
        print("No optimization results: run the script without --figures-only first.")
        return
    paper_outputs(table, ds_default)
    if not args.no_show:
        show_figures()


if __name__ == "__main__":
    main()
