"""Tables of the optimization results, printed in the terminal, from the result
table of a gamma sweep (see helpers.result_row):

- print_front_table: mass, losses and computation statistics of each point of
  the Pareto front, then the total and average computation times;
- print_ddrivers_table: evolution of the optimized design drivers with gamma.
"""

from datetime import datetime, timedelta

import numpy as np

from helpers import driver_columns, gamma_label


def print_front_table(table):
    """Print the Pareto front: one line per gamma, then the computation times."""
    print("\n" + "=" * 80)
    print("Pareto front")
    print("=" * 80)
    print(f"{'gamma':>10s} {'losses (W)':>12s} {'mass (kg)':>12s} {'time (s)':>10s} "
          f"{'iterations':>11s} {'evaluations':>12s}")
    for _, r in table.iterrows():
        print(f"{r['gamma']:10.3g} {r['losses (W)']:12.4g} {r['mass (kg)']:12.4g} "
              f"{r['time (s)']:10.1f} {int(r['iterations']):11d} {int(r['evaluations']):12d}")
    if not table["success"].all():
        print("Failed optimizations: gamma = "
              + ", ".join(f"{g:.3g}" for g in table.loc[~table["success"], "gamma"]))

    n_opt = len(table)
    total_t = table["time (s)"].sum()
    total_nit = table["iterations"].sum()
    total_nfev = table["evaluations"].sum()
    # wall-clock time: from the start of the first optimization to the end of the last
    ends = [datetime.fromisoformat(d) for d in table["end time"]]
    starts = [e - timedelta(seconds=t) for e, t in zip(ends, table["time (s)"])]
    wall = (max(ends) - min(starts)).total_seconds()
    print("-" * 80)
    print(f"Time to obtain the front (wall clock, {n_opt} optimizations in parallel): "
          f"{wall:.0f} s ({wall / 60:.1f} min)")
    print(f"Sum of the optimization times (one processor): {total_t:.1f} s "
          f"({total_t / 60:.1f} min)")
    print(f"Average time per optimization: {total_t / n_opt:.1f} s "
          f"({total_nit / n_opt:.1f} iterations, {total_nfev / n_opt:.0f} evaluations)")
    if total_nit:
        print(f"Average time per iteration: {total_t / total_nit:.2f} s")
    if total_nfev:
        print(f"Average time per evaluation (one design): {1e3 * total_t / total_nfev:.0f} ms")


# display of each design-driver attribute: (scale factor, unit, format)
DDRIVER_FMT = {
    "fSw": (1e-3, "kHz", "{:.1f}"),
    "jTarget": (1.0, "A/mm2", "{:.2f}"),
    "DeltaIN": (100.0, "%", "{:.2f}"),
    "DeltaVN": (100.0, "%", "{:.2f}"),
    "Btarget": (1.0, "T", "{:.3f}"),
    "Kw": (1.0, "-", "{:.2f}"),
}


def print_ddrivers_table(table, rtol=1e-3):
    """Print how the optimized design drivers evolve with gamma. Drivers that vary
    along the front are columns; drivers that keep the same value for every gamma
    (usually at a bound) are listed once below."""
    columns = driver_columns(table)
    varying = [c for c in columns
               if not np.allclose(table[c], table[c].iloc[0], rtol=rtol)]
    constant = [c for c in columns if c not in varying]

    def _fmt(col, value):
        scale, _, fmt = DDRIVER_FMT.get(col.rsplit(".", 1)[1], (1.0, "", "{:.4g}"))
        return fmt.format(value * scale)

    def _unit(col):
        return DDRIVER_FMT.get(col.rsplit(".", 1)[1], (1.0, "", ""))[1]

    print("\n" + "=" * 80)
    print("Optimized design drivers versus gamma")
    print("=" * 80)
    heads = ["gamma"] + [f"{c} ({_unit(c)})" for c in varying] + ["losses (kW)", "mass (kg)"]
    widths = [max(9, len(h)) for h in heads]
    print("  ".join(h.rjust(w) for h, w in zip(heads, widths)))
    for _, r in table.iterrows():
        cells = ([gamma_label(r["gamma"])] + [_fmt(c, r[c]) for c in varying]
                 + [f"{r['losses (W)'] / 1e3:.1f}", f"{r['mass (kg)']:.1f}"])
        print("  ".join(c.rjust(w) for c, w in zip(cells, widths)))
    if constant:
        print("Constant for every gamma: " + ", ".join(
            f"{c} = {_fmt(c, table[c].iloc[0])} {_unit(c)}" for c in constant))
