"""Tables of the optimization results, printed in the terminal and in LaTeX.

- print_front_rows / print_pareto_table: mass, losses and computation time of
  each point of the Pareto front, then the total and average computation times;
- print_ddrivers_rows: evolution of the optimized design drivers with gamma, in
  the terminal and as a LaTeX table (booktabs).
"""

import pickle
from datetime import timedelta

import numpy as np

from dc_converter_design.optim_dc_design import get_optims_data
from helpers import gamma_label


def print_pareto_table(files):
    """Print the Pareto table of single-chain optimization results ``files``."""
    optim_results, _ = get_optims_data(files)
    rows = []
    for k, f in enumerate(files):
        with open(f, "rb") as fd:
            data = pickle.load(fd)
        sol = data["solution"]  # scipy OptimizeResult
        rows.append((optim_results["gammas"][k], optim_results["total_losses"][k],
                     optim_results["total_weights"][k], data.get("elapsed_s"), data["date"],
                     int(sol.get("nit", 0)), int(sol.get("nfev", 0))))
    print_front_rows(rows)


def print_front_rows(rows):
    """Print the Pareto table from rows (gamma, losses, mass, elapsed_s, date, nit,
    nfev), then the total and average computation times."""
    rows = sorted(rows, key=lambda r: r[0])
    print("\n" + "=" * 80)
    print("Pareto front")
    print("=" * 80)
    print(f"{'gamma':>10s} {'losses (W)':>12s} {'mass (kg)':>12s} {'time (s)':>10s} "
          f"{'iterations':>11s} {'evaluations':>12s}")
    for g, p, m, t, _, nit, nfev in rows:
        t_txt = f"{t:10.1f}" if t is not None else f"{'n/a':>10s}"
        print(f"{g:10.3g} {p:12.4g} {m:12.4g} {t_txt} {nit:11d} {nfev:12d}")

    times = [r[3] for r in rows]
    if not all(t is not None for t in times):
        print("Computation times not available.")
        return
    n_opt = len(rows)
    total_t = sum(times)
    total_nit = sum(r[5] for r in rows)
    total_nfev = sum(r[6] for r in rows)
    # wall-clock time: from the start of the first optimization to the end of the last
    starts = [r[4] - timedelta(seconds=r[3]) for r in rows]
    wall = (max(r[4] for r in rows) - min(starts)).total_seconds()
    print("-" * 80)
    print(f"Time to obtain the front (wall clock, {n_opt} optimizations in parallel): "
          f"{wall:.1f} s ({wall / 60:.1f} min)")
    print(f"Sum of the optimization times (one processor): {total_t:.1f} s "
          f"({total_t / 60:.1f} min)")
    print(f"Average time per optimization: {total_t / n_opt:.1f} s "
          f"({total_nit / n_opt:.1f} iterations, {total_nfev / n_opt:.0f} evaluations)")
    if total_nit:
        print(f"Average time per iteration: {total_t / total_nit:.2f} s")
    if total_nfev:
        print(f"Average time per evaluation (one design): {1e3 * total_t / total_nfev:.0f} ms")


# display of each design-driver attribute: (scale factor, unit, LaTeX symbol, format)
DDRIVER_FMT = {
    "fSw": (1e-3, "kHz", r"$f_{\mathrm{sw}}$", "{:.1f}"),
    "jTarget": (1.0, "A/mm2", r"$j_{T,%s}$", "{:.2f}"),
    "DeltaIN": (100.0, "%", r"$\Delta I_{%s}$", "{:.2f}"),
    "DeltaVN": (100.0, "%", r"$\Delta V_{%s}$", "{:.2f}"),
    "Btarget": (1.0, "T", r"$B_{%s}$", "{:.3f}"),
    "Kw": (1.0, "-", r"$K_{w,%s}$", "{:.2f}"),
}


def _tex_name(name):
    """LaTeX name of a block: "L_HV" -> "L_{\\mathrm{HV}}", "cFly" -> "C_{\\mathrm{fly}}",
    "cFly_A" -> "C_{\\mathrm{fly,A}}", "xCell_A" -> "\\mathrm{stage~A}", "L1" -> "L_1"."""
    base, _, sub = name.partition("_")
    if base.lower() == "cfly":
        return r"C_{\mathrm{fly" + (f",{sub}" if sub else "") + "}}"
    if base.lower() == "xcell" and sub:
        return rf"\mathrm{{stage~{sub}}}"
    if sub:
        return rf"{base}_{{\mathrm{{{sub}}}}}"
    return f"{name[:-1]}_{name[-1]}" if len(name) > 1 and name[-1].isdigit() else name


def _tex_sym(key):
    """LaTeX symbol of a design driver key (block name, attribute)."""
    name, attr = key
    if attr == "fSw" and "_" in name:  # one switching frequency per stage
        return rf"$f_{{\mathrm{{sw}},{name.partition('_')[2]}}}$"
    sym = DDRIVER_FMT.get(attr, (1.0, "", rf"$\mathrm{{{attr}}}_{{%s}}$", ""))[2]
    return sym % _tex_name(name) if "%s" in sym else sym


def _tex_unit(attr):
    unit = DDRIVER_FMT.get(attr, (1.0, "", "", ""))[1]
    return {"A/mm2": r"A/mm$^2$", "%": r"\%", "-": ""}.get(unit, unit)


def print_ddrivers_rows(rows, rtol=1e-3, caption="Optimized design drivers along the Pareto front",
                        label="tab:ddrivers_gamma"):
    """Print how the optimized design drivers evolve with gamma, in the terminal
    and as a LaTeX table. rows: (gamma, {(block name, attribute): value}, losses,
    mass). Drivers that vary along the front are columns; drivers that keep the
    same value for every gamma (usually at a bound) are listed once below."""
    rows = sorted(rows, key=lambda r: r[0])
    keys = list(rows[0][1])
    table = {k: np.array([r[1][k] for r in rows]) for k in keys}
    varying = [k for k in keys if not np.allclose(table[k], table[k][0], rtol=rtol)]
    constant = [k for k in keys if k not in varying]

    def _fmt(key, value):
        scale, _, _, fmt = DDRIVER_FMT.get(key[1], (1.0, "", "", "{:.4g}"))
        return fmt.format(value * scale)

    def _unit(key):
        return DDRIVER_FMT.get(key[1], (1.0, "", "", ""))[1]

    # --- terminal table ---
    print("\n" + "=" * 80)
    print("Optimized design drivers versus gamma")
    print("=" * 80)
    heads = (["gamma"] + [f"{n}.{a} ({_unit((n, a))})" for n, a in varying]
             + ["losses (kW)", "mass (kg)"])
    widths = [max(9, len(h)) for h in heads]
    print("  ".join(h.rjust(w) for h, w in zip(heads, widths)))
    for g, values, p, m in rows:
        cells = ([gamma_label(g)] + [_fmt(k, values[k]) for k in varying]
                 + [f"{p / 1e3:.1f}", f"{m:.1f}"])
        print("  ".join(c.rjust(w) for c, w in zip(cells, widths)))
    if constant:
        print("Constant for every gamma: " + ", ".join(
            f"{n}.{a} = {_fmt((n, a), table[(n, a)][0])} {_unit((n, a))}" for n, a in constant))

    # --- same table in LaTeX (losses and mass are shown by the Pareto front figure) ---
    # drivers of the same kind with the same values (e.g. jTarget of two inductors)
    # are merged into one column; fSw comes first
    merged_sym = {"jTarget": r"$j_T$", "DeltaIN": r"$\Delta I_N$", "DeltaVN": r"$\Delta V_N$",
                  "Btarget": r"$B$", "Kw": r"$K_w$", "fSw": r"$f_{\mathrm{sw}}$"}
    columns = []  # [header symbol, attribute, keys]
    for k in varying:
        for col in columns:
            if col[1] == k[1] and np.allclose(table[k], table[col[2][0]], rtol=1e-2):
                col[2].append(k)
                break
        else:
            columns.append([None, k[1], [k]])
    for col in columns:
        col[0] = merged_sym.get(col[1], _tex_sym(col[2][0])) if len(col[2]) > 1 else _tex_sym(col[2][0])
    columns.sort(key=lambda c: c[1] != "fSw")

    def _tex_head(sym, attr):
        unit = _tex_unit(attr)
        return f"{sym} ({unit})" if unit else sym

    # footnote: constant drivers grouped by kind and value
    const_groups = {}
    for k in constant:
        value = f"{table[k][0] * DDRIVER_FMT.get(k[1], (1.0,))[0]:.3g}"
        const_groups.setdefault((k[1], value), []).append(k)
    notes = []
    for (attr, val), ks in const_groups.items():
        unit = _tex_unit(attr)
        notes.append(" = ".join(_tex_sym(k) for k in ks) + f" = {val}" + (f"\\,{unit}" if unit else ""))

    def _and(items):
        return ", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else items[0]

    merged_notes = [f"{c[0]} is identical for " + _and([f"${_tex_name(k[0])}$" for k in c[2]])
                    for c in columns if len(c[2]) > 1]

    print("\n% --- LaTeX (requires \\usepackage{booktabs}) ---")
    print(r"\begin{table}[h]")
    print(r"\centering")
    print(r"\caption{" + caption + "}")
    print(r"\label{" + label + "}")
    print(r"\setlength{\tabcolsep}{4pt}")
    print(r"\begin{tabular}{@{}l" + "c" * len(columns) + "@{}}")
    print(r"\toprule")
    print(" & ".join([r"$\gamma$"] + [_tex_head(c[0], c[1]) for c in columns]) + r" \\")
    print(r"\midrule")
    for g, values, _, _ in rows:
        print(" & ".join([gamma_label(g)] + [_fmt(c[2][0], values[c[2][0]]) for c in columns]) + r" \\")
    print(r"\bottomrule")
    print(r"\end{tabular}")
    if notes or merged_notes:
        print(r"\vspace{2pt}")
        text = []
        if merged_notes:
            text.append("; ".join(merged_notes) + ".")
        if notes:
            text.append(r"For all $\gamma$, the other drivers remain constant: " + ", ".join(notes) + ".")
        print(r"\footnotesize{" + " ".join(text) + "}")
    print(r"\end{table}")
