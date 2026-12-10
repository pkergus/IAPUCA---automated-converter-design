"""
Script principal démontrant l'utilisation du design et de l'optimisation
pour un convertisseur DC-DC.
"""

import dc_converter_design
from dc_converter_design import plot_loss_and_weight
from dc_converter_design import (
    get_objective_value,
    optim_dc_converter,
    sweep_gamma,
    plot_sweep_gamma_results,
    make_dc_designer_chain,
    solve_design,
    coreDb,
    COPPER_WINDING,
)

from dc_converter_design.optim_dc_design import get_optims_data, get_params, get_param_bounds
from dc_converter_design.design_drivers import InductorDDrivers, CapacitorDDrivers, XcellDDrivers

import glob
import pickle
from datetime import timedelta
from pathlib import Path
import numpy as np
import matplotlib as mpl
import matplotlib.pyplot as plt
import argparse
import logging
logging.basicConfig(level=logging.INFO)
# get root logger
logger = logging.getLogger()
opt_logger = logging.getLogger(dc_converter_design.optim_dc_design.__name__)


# Paper-style settings: IEEE single column (3.5 in wide), Times font, 8 pt text.
PAPER_RC = {
    "font.family": "serif",
    "font.serif": ["Times New Roman", "Times", "STIXGeneral"],
    "mathtext.fontset": "stix",  # Times-like math when LaTeX is not used
    "font.size": 8,
    "axes.labelsize": 8,
    "xtick.labelsize": 7,
    "ytick.labelsize": 7,
    "legend.fontsize": 7,
    "axes.linewidth": 0.6,
    "xtick.direction": "in",
    "ytick.direction": "in",
    "xtick.top": True,
    "ytick.right": True,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "pdf.fonttype": 42,  # embed TrueType fonts (required by IEEE PDF eXpress)
    "ps.fonttype": 42,
    "savefig.dpi": 600,
}


def print_optim_variables(designer_chain, param_bounds=None):
    """Print the number and the list of optimization variables of the chain
    (param_bounds: per-component bounds, see FCML_BOUNDS)."""
    params = get_params(designer_chain)
    print(f"Nombre de variables d'optimisation : {len(params)}")
    for k, (ddrivers, attr) in enumerate(params, start=1):
        bounds = get_param_bounds((ddrivers, attr), param_bounds)
        print(f"  {k:2d}. {ddrivers.name:>6s}.{attr:<8s} "
              f"bornes [{bounds.lb[0]:.3g}, {bounds.ub[0]:.3g}]")
    return len(params)


def latest_sweep_files(base_name="sweep_gamma", max_gap_s=600):
    """Files of the most recent sweep only.

    Each new sweep adds files (``sweep_gamma_05_000.pkl``, then ``_001``, ``_002``...)
    instead of overwriting. For each gamma index the newest file is kept; then,
    since a shorter sweep leaves the higher indices of an older (longer) sweep on
    disk, only the files written together with the newest one are kept: going
    back in time, the sweep stops at the first gap longer than ``max_gap_s``.
    """
    latest = {}
    for f in glob.glob(f"{base_name}_*_*.pkl"):
        gamma_idx = Path(f).stem.rsplit("_", 2)[-2]
        if gamma_idx not in latest or Path(f).stat().st_mtime > Path(latest[gamma_idx]).stat().st_mtime:
            latest[gamma_idx] = f
    if not latest:
        return []
    by_time = sorted(latest.values(), key=lambda f: Path(f).stat().st_mtime, reverse=True)
    sweep = [by_time[0]]
    for f in by_time[1:]:
        if Path(sweep[-1]).stat().st_mtime - Path(f).stat().st_mtime > max_gap_s:
            break  # older sweep
        sweep.append(f)
    return sorted(sweep)


def print_pareto_table(files):
    """Print gamma / losses / mass / computation time of each Pareto point,
    and the total time needed to obtain the Pareto front."""
    optim_results, _ = get_optims_data(files)
    rows = []
    for k, f in enumerate(files):
        with open(f, "rb") as fd:
            datas = pickle.load(fd)
        elapsed = datas.get("elapsed_s")  # absent in files saved before this was added
        sol = datas["solution"]  # scipy OptimizeResult
        rows.append((optim_results["gammas"][k], optim_results["total_losses"][k],
                     optim_results["total_weights"][k], elapsed, datas["date"],
                     int(sol.get("nit", 0)), int(sol.get("nfev", 0))))
    print_front_rows(rows)


def print_front_rows(rows):
    """Print the Pareto table from rows (gamma, losses, mass, elapsed_s, date, nit, nfev),
    then the total and average computation times."""
    rows = sorted(rows, key=lambda r: r[0])
    print("\n" + "=" * 80)
    print("Résultats du front de Pareto")
    print("=" * 80)
    print(f"{'gamma':>10s} {'pertes (W)':>12s} {'masse (kg)':>12s} {'temps (s)':>10s} "
          f"{'itérations':>11s} {'évaluations':>12s}")
    for g, p, m, t, _, nit, nfev in rows:
        t_txt = f"{t:10.1f}" if t is not None else f"{'n/a':>10s}"
        print(f"{g:10.3g} {p:12.4g} {m:12.4g} {t_txt} {nit:11d} {nfev:12d}")

    times = [r[3] for r in rows]
    if all(t is not None for t in times):
        n_opt = len(rows)
        total_t = sum(times)
        total_nit = sum(r[5] for r in rows)
        total_nfev = sum(r[6] for r in rows)
        # wall-clock time: from the start of the first optimization to the end of the last
        starts = [r[4] - timedelta(seconds=r[3]) for r in rows]
        wall = (max(r[4] for r in rows) - min(starts)).total_seconds()
        print("-" * 80)
        print(f"Temps total pour obtenir le front (horloge, {n_opt} optimisations "
              f"en parallèle) : {wall:.1f} s ({wall / 60:.1f} min)")
        print(f"Somme des temps individuels (équivalent 1 processeur) : "
              f"{total_t:.1f} s ({total_t / 60:.1f} min)")
        print(f"Temps moyen par optimisation : {total_t / n_opt:.1f} s "
              f"({total_nit / n_opt:.1f} itérations, {total_nfev / n_opt:.0f} évaluations en moyenne)")
        if total_nit:
            print(f"Temps moyen par itération    : {total_t / total_nit:.2f} s")
        if total_nfev:
            print(f"Temps moyen par évaluation   : {1e3 * total_t / total_nfev:.0f} ms "
                  "(une résolution du design)")
    else:
        print("Temps non disponibles : relancer le balayage pour les enregistrer.")


# Design drivers of the step-1 design (algebraic loop resolution without
# optimization). The factory defaults (DeltaI = 10 %, B = 0.5 Bsat, J = 5 A/mm2,
# DeltaV = 10 %) give absurd inductors (~1e5 kg): with a small current ripple
# the AC flux is small, the core losses are negligible and the loss-balanced
# Aw/Ac split of the inductor model makes the core huge. The values below lie
# inside the optimization bounds, close to the region where the optimized
# designs end up (large ripple, B close to Bsat, low J).
STEP1_DDRIVERS = {
    "inductor": {"DeltaIN": 0.3, "Btarget_N": 0.9, "jTarget": 2.0, "Kw": 0.5},  # Btarget = Btarget_N * Bsat
    "capacitor": {"DeltaVN": 0.1},  # filter capacitors: 10 % voltage ripple
    "cFly": {"DeltaVN": 0.1},        # flying capacitors: 10 % of the cell voltage
}


def apply_step1_ddrivers(designer_chain, ddrivers=STEP1_DDRIVERS):
    """Set the step-1 design drivers on every inductor, capacitor and flying
    capacitor of the chain (the switching cell keeps its nS, nP and fSw)."""
    for d in designer_chain:
        dd = d.ddrivers
        if isinstance(dd, InductorDDrivers):
            dd.DeltaIN = ddrivers["inductor"]["DeltaIN"]
            dd.Btarget = ddrivers["inductor"]["Btarget_N"] * dd.core_props.Bsat
            dd.jTarget = ddrivers["inductor"]["jTarget"]
            dd.Kw = ddrivers["inductor"]["Kw"]
        elif isinstance(dd, CapacitorDDrivers):
            dd.DeltaVN = ddrivers["capacitor"]["DeltaVN"]
        elif isinstance(dd, XcellDDrivers):
            dd.cFly.DeltaVN = ddrivers["cFly"]["DeltaVN"]
    return designer_chain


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


# Per-component bounds of the optimization: the filter elements next to the
# sources set the ripples they endure (L_HV: current of the HV source, C_HV:
# voltage at the HV side of the MacroCell, C_LV: voltage of the LV port).
# L_LV and the MacroCell drivers keep the global bounds of get_param_bounds.
FCML_BOUNDS = {
    ("L_HV", "DeltaIN"): (0.001, 0.10),  # pk-pk current ripple <= 10 %
    ("C_HV", "DeltaVN"): (0.001, 0.05),  # pk-pk voltage ripple <= 5 %
    ("C_LV", "DeltaVN"): (0.001, 0.05),  # pk-pk voltage ripple <= 5 %
}

# Step-1 ripples of the FCML filter, replacing those of STEP1_DDRIVERS (which
# exceed the limits above): a small ripple on C_HV keeps L_HV light, since L_HV
# is sized by the C_HV voltage ripple; L_LV takes a large ripple (interleaved).
FCML_STEP1_RIPPLES = {
    ("L_HV", "DeltaIN"): 0.10,
    ("C_HV", "DeltaVN"): 0.01,
    ("L_LV", "DeltaIN"): 0.40,
    ("C_LV", "DeltaVN"): 0.01,
}


def set_ddrivers(designer_chain, values):
    """Set design drivers by block name: values = {(ddrivers name, attribute): value}."""
    by_name = {d.ddrivers.name: d.ddrivers for d in designer_chain}
    for (name, attr), value in values.items():
        setattr(by_name[name], attr, value)
    return designer_chain


def clip_to_bounds(designer_chain, param_bounds=None):
    """Bring the design drivers of the chain inside their optimization bounds
    (the step-1 design must meet the same ripple limits as the optimized ones)."""
    for dd, attr in get_params(designer_chain):
        b = get_param_bounds((dd, attr), param_bounds)
        value = float(getattr(dd, attr))
        clipped = float(np.clip(value, b.lb[0], b.ub[0]))
        if clipped != value:
            print(f"  {dd.name}.{attr} : {value:.3g} -> {clipped:.3g} (bornes)")
            setattr(dd, attr, clipped)
    return designer_chain


# gamma of the Pareto point sent for PLECS validation (drawn in red)
PLECS_GAMMA = 0.5


class _PlecsRecorder:
    """Stands for the PLECS XML-RPC proxy: records the parameters that the
    plecs/designers_to_plecs.py and plecs/update_passive.py functions would set."""

    def __init__(self):
        self.params = {}

    def set(self, path, param, value):
        self.params[(path, param)] = value

    def get(self, path, param):
        return self.params[(path, param)]


def export_plecs_point(file, out_dir="PLECS_ISIE"):
    """Write the design of one optimization result file for a PLECS simulation:
    design drivers, component values, and the PLECS parameters (block path,
    parameter, value) of the model BuckAvecFiltres_sans_design, as set by
    plecs.run_plecs_model.compare_plecs_and_design_solution.
    Returns the path of the Markdown file written in out_dir."""
    from dc_converter_design import get_objective_value
    from dc_converter_design.plecs.config import MODEL
    from dc_converter_design.plecs import designers_to_plecs as to_plecs
    from dc_converter_design.plecs.update_passive import set_plecs_components
    from dc_converter_design.plecs.run_plecs_model import is_solution_compatible

    with open(file, "rb") as fd:
        gamma = pickle.load(fd)["gamma"]
    r = get_objective_value(file)
    dsol, chain = r["design_solver_sol"], r["designer_chain"]
    mass, losses = dsol.weight_and_losses()

    # PLECS parameters, in the order compare_plecs_and_design_solution sets them
    rec = _PlecsRecorder()
    lv_filter_order = is_solution_compatible(dsol)
    to_plecs.update_hv_source(rec, dsol.blocks[0])
    to_plecs.update_hv_filter_designer(rec, dsol.blocks[1], dsol.blocks[2])
    to_plecs.update_xcell_designer(rec, dsol.blocks[3], dsol.blocks[4])
    to_plecs.update_lv_filter_designers(rec, lv_filter_order, dsol)
    to_plecs.update_lv_source(rec, dsol.blocks[-1])
    set_plecs_components(rec, MODEL, dsol, lv_filter_order)

    def _num(v):
        return float(v) if isinstance(v, (int, float, np.floating)) else None

    xcell = next(b.ddrivers for b in dsol.blocks if isinstance(b.ddrivers, XcellDDrivers))
    v_lv, i_lv = dsol.blocks[-1].ddrivers.v, dsol.blocks[-1].ddrivers.i
    summary = [
        ("Pareto point", f"gamma = {gamma:.3g}"),
        ("Result file", Path(file).name),
        ("Operating point", f"{dsol.blocks[0].ddrivers.v:g} V -> {v_lv:g} V, {i_lv:g} A"),
        ("MacroCell", f"nS = {xcell.nS}, nP = {xcell.nP}, kDesignV = {xcell.kDesignV}"),
        ("IGBT", xcell.igbt._init_file),
        ("Diode", xcell.diode._init_file),
        ("Total mass (kg)", round(mass, 1)),
        ("Total losses (W)", round(losses)),
        ("Losses / power (%)", round(100 * losses / (v_lv * i_lv), 2)),
        ("PLECS model", MODEL),
        ("Names in PLECS", "LV filter 'C across1' (deltaV_N1, Q_C1) is C_LV; "
                           "the star inductor L_LV is 'macroCell/L through'."),
    ]
    units = {"DeltaIN": "pk-pk current ripple / DC current", "DeltaVN": "pk-pk voltage ripple / DC voltage",
             "Btarget": "T", "jTarget": "A/mm2", "Kw": "winding fill factor", "fSw": "Hz"}
    drivers = [(dd.name, attr, float(getattr(dd, attr)), units.get(attr, ""))
               for dd, attr in get_params(chain)]
    for b in dsol.blocks:
        dd = b.ddrivers
        if isinstance(dd, InductorDDrivers):
            drivers.append((dd.name, "core", dd.core_props.ref, "material"))
        elif isinstance(dd, CapacitorDDrivers):
            drivers.append((dd.name, "technology", dd.techno.ref, "capacitor reference"))
    components = []  # (name, value SI, unit, readable value, esr, mass, losses)
    for b in dsol.blocks:
        for n, c in b.components.items():
            v = _num(getattr(c, "value", None))
            kind = type(c).__name__
            unit, readable = ("H", f"{v * 1e6:.4g} µH") if kind == "Inductor" else \
                             ("F", f"{v * 1e6:.4g} µF") if v is not None else ("", "-")
            components.append((n, v, unit, readable, _num(getattr(c, "esr", None)),
                               float(c.weight), float(c.losses)))
    plecs_rows = []
    for (path, param), value in rec.params.items():
        try:
            value = float(value)
        except ValueError:
            pass
        plecs_rows.append((path.removeprefix(MODEL + "/"), param, value))

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    md_file = out_dir / f"plecs_gamma_{gamma:.3g}.md"
    xlsx_file = out_dir / f"plecs_gamma_{gamma:.3g}.xlsx"

    # --- Markdown ---
    lines = [f"# PLECS validation point: gamma = {gamma:.3g}", ""]
    lines += [f"- {k}: {v}" for k, v in summary[1:]]
    lines += ["", "## Design drivers", "", "| Block | Driver | Value | Unit |", "|---|---|---|---|"]
    lines += [f"| {n} | {a} | {v:.6g} | {u} |" if isinstance(v, float) else f"| {n} | {a} | {v} | {u} |"
              for n, a, v, u in drivers]
    lines += ["", "## Components", "",
              "| Component | Value | ESR (Ohm) | Mass (kg) | Losses (W) |", "|---|---|---|---|---|"]
    lines += [f"| {n} | {r} | {'-' if e is None else f'{e:.6g}'} | {m:.3f} | {p:.2f} |"
              for n, _, _, r, e, m, p in components]
    lines += ["", f"## PLECS parameters (model `{MODEL}`)", "",
              "| Block | Parameter | Value |", "|---|---|---|"]
    lines += [f"| {b} | {p} | {v} |" for b, p, v in plecs_rows]
    md_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # --- Excel ---
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment

    font, bold = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True)
    head_fill = PatternFill("solid", fgColor="D9D9D9")

    def _sheet(ws, headers, rows, widths, formats=None):
        ws.append(headers)
        for cell in ws[1]:
            cell.font, cell.fill = bold, head_fill
        for row in rows:
            ws.append(list(row))
        for row in ws.iter_rows(min_row=2):
            for k, cell in enumerate(row):
                cell.font = font
                cell.alignment = Alignment(vertical="top", wrap_text=isinstance(cell.value, str))
                if formats and formats.get(k) and isinstance(cell.value, float):
                    cell.number_format = formats[k]
        for k, w in enumerate(widths):
            ws.column_dimensions[chr(65 + k)].width = w
        ws.freeze_panes = "A2"

    wb = Workbook()
    _sheet(wb.active, ["Item", "Value"], summary, [22, 70])
    wb.active.title = "Summary"
    _sheet(wb.create_sheet("Design drivers"), ["Block", "Driver", "Value", "Unit"],
           drivers, [10, 12, 40, 36], {2: "0.000###"})
    _sheet(wb.create_sheet("Components"),
           ["Component", "Value (SI)", "Unit", "Value", "ESR (Ohm)", "Mass (kg)", "Losses (W)"],
           components, [12, 14, 6, 14, 14, 11, 12],
           {1: "0.000E+00", 4: "0.000E+00", 5: "0.000", 6: "0.00"})
    _sheet(wb.create_sheet("PLECS parameters"), ["Block (in PLECS model)", "Parameter", "Value"],
           plecs_rows, [58, 16, 26], {2: "General"})
    wb.save(xlsx_file)
    print(f"PLECS point (gamma = {gamma:.3g}) written to {md_file} and {xlsx_file}")
    return xlsx_file


def _gamma_label(g):
    """Short label for a gamma value: 2 significant digits, plain decimal."""
    return f"{g:.2g}" if g >= 1e-4 else f"{g:.1e}"


# display of each design-driver attribute: (scale factor, unit, LaTeX symbol, format)
_DDRIVER_FMT = {
    "fSw": (1e-3, "kHz", r"$f_{\mathrm{sw}}$", "{:.1f}"),
    "jTarget": (1.0, "A/mm2", r"$j_{T,%s}$", "{:.2f}"),
    "DeltaIN": (100.0, "%", r"$\Delta I_{%s}$", "{:.2f}"),
    "DeltaVN": (100.0, "%", r"$\Delta V_{%s}$", "{:.2f}"),
    "Btarget": (1.0, "T", r"$B_{%s}$", "{:.3f}"),
    "Kw": (1.0, "-", r"$K_{w,%s}$", "{:.2f}"),
}


def print_ddrivers_table(files, rtol=1e-3):
    """Print how the optimized design drivers evolve with gamma.

    Drivers that vary along the front are printed as columns (terminal table,
    then the same table in LaTeX); drivers that keep the same value for every
    gamma (usually stuck at a bound) are listed once below the table.
    """
    rows = ddrivers_rows(files)
    print_ddrivers_rows(rows, rtol=rtol)
    return rows


def ddrivers_rows(files):
    """Rows (gamma, {(ddrivers name, attribute): value}, losses, mass) of a sweep."""
    rows = []
    for f in files:
        with open(f, "rb") as fd:
            datas = pickle.load(fd)
        params = get_params(datas["designer_chain"])
        mass, losses = datas["design_solution"].weight_and_losses()
        values = {(dd.name, attr): float(getattr(dd, attr)) for dd, attr in params}
        rows.append((datas["gamma"], values, losses, mass))
    return rows


def print_ddrivers_rows(rows, rtol=1e-3, caption="Optimized design drivers along the Pareto front",
                        label="tab:ddrivers_gamma"):
    """Print the design-driver table (terminal + LaTeX) from rows
    (gamma, {(driver name, attribute): value}, losses, mass)."""
    rows = sorted(rows, key=lambda r: r[0])
    keys = list(rows[0][1])
    table = {k: np.array([r[1][k] for r in rows]) for k in keys}
    varying = [k for k in keys if not np.allclose(table[k], table[k][0], rtol=rtol)]
    constant = [k for k in keys if k not in varying]

    def _fmt(key, value):
        scale, _, _, fmt = _DDRIVER_FMT.get(key[1], (1.0, "", "", "{:.4g}"))
        return fmt.format(value * scale)

    def _unit(key):
        return _DDRIVER_FMT.get(key[1], (1.0, "", "", ""))[1]

    # --- terminal table ---
    print("\n" + "=" * 80)
    print("Évolution des design drivers optimisés en fonction de gamma")
    print("=" * 80)
    heads = ["gamma"] + [f"{n}.{a} ({_unit((n, a))})" for n, a in varying] + ["pertes (kW)", "masse (kg)"]
    widths = [max(9, len(h)) for h in heads]
    print("  ".join(h.rjust(w) for h, w in zip(heads, widths)))
    for g, values, p, m in rows:
        cells = [_gamma_label(g)] + [_fmt(k, values[k]) for k in varying] + [f"{p / 1e3:.1f}", f"{m:.1f}"]
        print("  ".join(c.rjust(w) for c, w in zip(cells, widths)))
    if constant:
        print("Constants pour tous les gamma : " + ", ".join(
            f"{n}.{a} = {_fmt((n, a), table[(n, a)][0])} {_unit((n, a))}" for n, a in constant))

    # --- same table in LaTeX (booktabs) ---
    # losses and mass are left out: they are shown by the Pareto front figure.
    def _tex_name(name):
        # "L1" -> "L_1", "cFly" -> "C_{\mathrm{fly}}"
        # multi-stage names: "L_A" -> "L_{\mathrm{A}}", "cFly_A" -> "C_{\mathrm{fly,A}}",
        # "C_link,A" -> "C_{\mathrm{link,A}}", "xCell_A" -> "\mathrm{stage~A}"
        base, _, sub = name.partition("_")
        if base.lower() == "cfly":
            return r"C_{\mathrm{fly" + (f",{sub}" if sub else "") + "}}"
        if base.lower() == "xcell" and sub:
            return rf"\mathrm{{stage~{sub}}}"
        if sub:
            return rf"{base}_{{\mathrm{{{sub}}}}}"
        return f"{name[:-1]}_{name[-1]}" if len(name) > 1 and name[-1].isdigit() else name

    def _tex_sym(key):
        name, attr = key
        if attr == "fSw" and "_" in name:  # one switching frequency per stage
            return rf"$f_{{\mathrm{{sw}},{name.partition('_')[2]}}}$"
        sym = _DDRIVER_FMT.get(attr, (1.0, "", rf"$\mathrm{{{attr}}}_{{%s}}$", ""))[2]
        return sym % _tex_name(name) if "%s" in sym else sym

    def _tex_unit(attr):
        unit = _DDRIVER_FMT.get(attr, (1.0, "", "", ""))[1]
        return {"A/mm2": r"A/mm$^2$", "%": r"\%", "-": ""}.get(unit, unit)

    # columns: drivers of the same kind with the same values (e.g. jTarget of
    # L1 and L2) are merged into one column; fSw comes first.
    merged_sym = {"jTarget": r"$j_T$", "DeltaIN": r"$\Delta I_N$", "DeltaVN": r"$\Delta V_N$",
                  "Btarget": r"$B$", "Kw": r"$K_w$", "fSw": r"$f_{\mathrm{sw}}$"}
    columns = []  # (header symbol, attr, keys)
    for k in varying:
        for col in columns:
            if col[1] == k[1] and np.allclose(table[k], table[col[2][0]], rtol=1e-2):
                col[2].append(k)
                break
        else:
            columns.append([None, k[1], [k]])
    for col in columns:
        col[0] = merged_sym.get(col[1], _tex_sym(col[2][0])) if len(col[2]) > 1 else _tex_sym(col[2][0])
    columns.sort(key=lambda c: c[1] != "fSw")  # fSw first, then chain order

    def _tex_head(sym, attr):
        unit = _tex_unit(attr)
        return f"{sym} ({unit})" if unit else sym

    # footnote: constant drivers grouped by kind and value
    const_groups = {}
    for k in constant:
        const_groups.setdefault((k[1], f"{table[k][0] * _DDRIVER_FMT.get(k[1], (1.0,))[0]:.3g}"), []).append(k)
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
        print(" & ".join([_gamma_label(g)] + [_fmt(c[2][0], values[c[2][0]]) for c in columns]) + r" \\")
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


def plot_pareto_front(files, out_dir="Figures_ISIE", basename="pareto_front", usetex=True,
                      figsize=(3.5, 2.4), highlight_gamma=None, reference=None,
                      reference_label="Default design drivers",
                      front_label="Optimized design drivers"):
    """Plot the weight/losses Pareto front of a gamma sweep and save it as PDF.

    files: optimization result files (``sweep_gamma_*.pkl``).
    usetex: render the text with LaTeX (Times via ``newtx``). If LaTeX
        fails, the figure is redone with the Times New Roman system font.
    highlight_gamma: gamma value of the point to draw in red (e.g. the point
        validated with PLECS); the other points are black. Each point is
        labelled with its gamma value.
    reference: (mass, losses) of a non-optimized design (step 1), drawn as a
        black cross; a legend is then added.
    Returns the path of the saved PDF.
    """
    optim_results, _ = get_optims_data(files)
    return plot_front(optim_results["gammas"], optim_results["total_weights"],
                      optim_results["total_losses"], out_dir=out_dir, basename=basename,
                      usetex=usetex, figsize=figsize, highlight_gamma=highlight_gamma,
                      reference=reference, reference_label=reference_label,
                      front_label=front_label)


def sweep_specs(files):
    """Operating point and cell of the sweep: (vHv, vLv, iLv, nS, nP)."""
    with open(files[0], "rb") as fd:
        chain = pickle.load(fd)["designer_chain"]
    xcell = next(d.ddrivers for d in chain if isinstance(d.ddrivers, XcellDDrivers))
    return (chain[0].ddrivers.v, chain[-1].ddrivers.v, chain[-1].ddrivers.i, xcell.nS, xcell.nP)


def chain_specs(designer_chain):
    """Same as sweep_specs for a designer chain."""
    xcell = next(d.ddrivers for d in designer_chain if isinstance(d.ddrivers, XcellDDrivers))
    return (designer_chain[0].ddrivers.v, designer_chain[-1].ddrivers.v,
            designer_chain[-1].ddrivers.i, xcell.nS, xcell.nP)


def plot_front(gammas, weights, losses, out_dir="Figures_ISIE", basename="pareto_front",
               usetex=True, figsize=(3.5, 2.4), highlight_gamma=None, reference=None,
               reference_label="Default design drivers", front_label="Optimized design drivers"):
    """Paper-style Pareto front from arrays (same arguments as plot_pareto_front)."""
    gammas, weights, losses = (np.asarray(a, dtype=float) for a in (gammas, weights, losses))
    order = np.argsort(gammas)
    weights = weights[order]
    losses = losses[order]
    gammas = gammas[order]
    if highlight_gamma is None:
        is_hl = np.zeros(len(gammas), dtype=bool)
    else:
        is_hl = np.isclose(gammas, highlight_gamma, rtol=0.02)
        if not is_hl.any():
            logger.warning(f"gamma={highlight_gamma} not found in the sweep; nothing highlighted.")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_file = out_dir / f"{basename}.pdf"

    def _draw_and_save(use_latex):
        rc = dict(PAPER_RC)
        save_kw = {}
        if use_latex:
            # The PDF is compiled by pdflatex itself (pgf backend): fonts are
            # identical to the paper's, and math symbols such as the minus sign
            # are embedded correctly.
            rc["pgf.texsystem"] = "pdflatex"
            rc["pgf.rcfonts"] = False
            rc["pgf.preamble"] = r"\usepackage[T1]{fontenc}\usepackage{newtxtext,newtxmath}"
            rc["axes.unicode_minus"] = False  # LaTeX handles the minus sign itself
            save_kw["backend"] = "pgf"
        with mpl.rc_context(rc):
            fig, ax = plt.subplots(figsize=figsize, layout="constrained")
            ax.plot(weights, losses, color="0.6", linewidth=0.8, zorder=1)
            ax.plot(weights[~is_hl], losses[~is_hl], linestyle="none", marker="o",
                    markersize=3.5, color="k", zorder=2, label=front_label)
            if reference is not None:
                ax.plot(*reference, linestyle="none", marker="x", markersize=5,
                        markeredgewidth=1.0, color="k", zorder=3, label=reference_label)
            ax.plot(weights[is_hl], losses[is_hl], linestyle="none", marker="o",
                    markersize=4.5, color="#d62728", markeredgecolor="k",
                    markeredgewidth=0.4, zorder=3)
            # gamma value next to each point (up-right of the point)
            for w, p, g, hl in zip(weights, losses, gammas, is_hl):
                ax.annotate(_gamma_label(g), (w, p), xytext=(3, 2), textcoords="offset points",
                            fontsize=6, ha="left", va="bottom",
                            color="#d62728" if hl else "k")
            ax.set_xlabel("Weight (kg)")
            ax.set_ylabel("Losses (W)")
            ax.grid(True, which="major", linestyle=":", linewidth=0.5, color="0.7")
            ax.margins(x=0.08, y=0.08)  # room for the labels
            if reference is not None:
                # the front runs from top-left to bottom-right: upper right is free
                ax.legend(loc="upper right", frameon=True, framealpha=1.0, edgecolor="0.6",
                          fancybox=False, handlelength=1.2, borderpad=0.3)
            fig.savefig(pdf_file, bbox_inches="tight", pad_inches=0.02, **save_kw)
        return fig

    try:
        fig = _draw_and_save(usetex)
    except Exception as err:  # LaTeX missing or a LaTeX package missing
        if not usetex:
            raise
        logger.warning(f"LaTeX rendering failed ({err}); using Times New Roman instead.")
        plt.close("all")
        fig = _draw_and_save(False)
    print(f"Pareto front saved to {pdf_file}")
    return fig, pdf_file


# categorical colors of the blocks, assigned in chain order (never cycled)
BLOCK_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2",
                "#ec4647"]


def block_split(design_sol):
    """Mass (kg) and losses (W) of each block of one DesignSolution:
    {block name: (mass, losses)}; the sources (no component) are skipped."""
    split = {}
    for b in design_sol.blocks:
        if not b.components:
            continue
        m, p = split.get(b.ddrivers.name, (0.0, 0.0))
        for c in b.components.values():
            m += float(c.weight)
            p += float(c.losses)
        split[b.ddrivers.name] = (m, p)
    return split


def _block_label(name):
    """Legend label of a block: MacroCell for the switching cell, L_x / C_x otherwise."""
    if name.startswith("xCell"):
        return "MacroCell " + name[len("xCell"):].lstrip("_")
    kind, rest = name[0], name[1:].lstrip("_")
    return f"${kind}_{{\\mathrm{{{rest}}}}}$" if rest else f"${kind}$"


def plot_block_split(gammas, design_sols, out_dir="Figures_ISIE", suffix="", usetex=True,
                     figsize=(1.7, 2.0), reference_sol=None, reference_label="Default",
                     min_share=0.005, block_order=None, stage_labels=None):
    """Stacked bar charts of the losses and of the mass of each block versus gamma.

    gammas: gamma of each Pareto point; design_sols: the DesignSolution of each
    point, or the list of its stage DesignSolutions (multi-stage converter).
    The stages are stacked one above the other (first stage at the bottom) and
    separated by a thick black line; a block shared by two stages (C_link =
    C_A + C_B) has its part in each stage, in the same color.
    reference_sol: default design (step 1), drawn as a first, separate bar.
    Blocks below ``min_share`` of the total at every point are grouped, per
    stage, as "Others" (0 keeps every block).
    block_order: block names from bottom to top of each stage (default: chain order).
    stage_labels: stage names written next to the last bar (e.g. ["A", "B"]).
    figsize: the default is half a column (0.48\\columnwidth, two figures side by
    side); a width below 2.5 in uses smaller tick labels and a 2-column legend,
    and labels every other gamma when there are more than 12 bars.
    Saves ``losses_split{suffix}.pdf`` and ``mass_split{suffix}.pdf`` in out_dir
    and returns their paths.
    """
    small = figsize[0] < 2.5
    def _stages(sol):
        return list(sol) if isinstance(sol, (list, tuple)) else [sol]

    order = np.argsort(np.asarray(gammas, dtype=float))
    gammas = [float(gammas[k]) for k in order]
    points = [[block_split(s) for s in _stages(design_sols[k])] for k in order]
    xlabels = [_gamma_label(g) for g in gammas]
    # axis labels: every other gamma on a half-column figure (first and last kept if odd)
    ticklabels = ([lbl if k % 2 == 0 else "" for k, lbl in enumerate(xlabels)]
                  if small and len(xlabels) > 12 else list(xlabels))
    if reference_sol is not None:
        points = [[block_split(s) for s in _stages(reference_sol)]] + points
        xlabels = [reference_label] + xlabels
        ticklabels = [reference_label] + ticklabels
    n_stages = max(len(p) for p in points)
    names = list(dict.fromkeys(n for p in points for st in p for n in st))  # chain order
    if block_order is not None:
        names = [n for n in block_order if n in names] + [n for n in names if n not in block_order]
    stage_names = [[n for n in names if any(st < len(p) and n in p[st] for p in points)]
                   for st in range(n_stages)]
    # x positions: a gap separates the default design from the Pareto points
    x = np.arange(len(points), dtype=float)
    if reference_sol is not None:
        x[1:] += 0.6
    width = 0.7

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for idx, (quantity, scale, ylabel) in enumerate((("losses", 1e-3, "Losses (kW)"),
                                                     ("mass", 1.0, "Weight (kg)"))):
        values = {(st, n): np.array([p[st].get(n, (0.0, 0.0))[1 - idx] if st < len(p) else 0.0
                                     for p in points]) * scale
                  for st in range(n_stages) for n in stage_names[st]}
        total = sum(values.values())
        threshold = min_share * np.where(total > 0, total, 1)
        # (label, values, block name or None for "Others"), stage by stage
        series, stage_tops, top = [], [], np.zeros(len(points))
        for st in range(n_stages):
            kept = [n for n in stage_names[st] if np.any(values[(st, n)] > threshold)]
            others = [n for n in stage_names[st] if n not in kept]
            series += [(_block_label(n), values[(st, n)], n) for n in kept]
            if others:
                series.append(("Others", sum(values[(st, n)] for n in others), None))
            top = top + sum(values[(st, n)] for n in stage_names[st])
            stage_tops.append(top)
        colored = list(dict.fromkeys(n for _, _, n in series if n is not None))
        if len(colored) > len(BLOCK_COLORS):
            raise ValueError(f"{len(colored)} blocks for {len(BLOCK_COLORS)} colors: "
                             "raise min_share")
        color_of = dict(zip(colored, BLOCK_COLORS))

        print(f"\nRépartition par bloc : {quantity} ({ylabel.split('(')[1][:-1]})")
        cols = list(values)
        heads = [n if n_stages == 1 else f"{n}({st + 1})" for st, n in cols]
        print(f"{'':>9s} " + " ".join(f"{h:>10.10s}" for h in heads))
        for k, lbl in enumerate(xlabels):
            print(f"{lbl:>9s} " + " ".join(f"{values[c][k]:10.4g}" for c in cols))

        pdf_file = out_dir / f"{quantity}_split{suffix}.pdf"

        def _draw_and_save(use_latex):
            rc = dict(PAPER_RC)
            save_kw = {}
            if use_latex:  # same rendering as plot_front
                rc["pgf.texsystem"] = "pdflatex"
                rc["pgf.rcfonts"] = False
                rc["pgf.preamble"] = r"\usepackage[T1]{fontenc}\usepackage{newtxtext,newtxmath}"
                rc["axes.unicode_minus"] = False
                save_kw["backend"] = "pgf"
            with mpl.rc_context(rc):
                fig, ax = plt.subplots(figsize=figsize, layout="constrained")
                bottom = np.zeros(len(points))
                seen = set()
                for label, v, n in series:
                    ax.bar(x, v, width=width, bottom=bottom,
                           color=color_of.get(n, "0.6"), edgecolor="none", linewidth=0,
                           label=None if label in seen else label, zorder=2)
                    seen.add(label)
                    bottom = bottom + v
                # thick black line between consecutive stages
                for st_top in stage_tops[:-1]:
                    ax.hlines(st_top, x - width / 2, x + width / 2, colors="k", linewidth=1.2,
                              zorder=3)
                y_max = 1.06 * float(np.max(bottom))  # headroom above the tallest bar
                ax.set_ylim(0, y_max)
                if n_stages > 1 and stage_labels:
                    # stage names next to the last bar, at mid-height of each stage,
                    # at least 8 % of the axis height apart
                    lows = [np.zeros(len(points))] + stage_tops[:-1]
                    y_prev = -np.inf
                    for lbl, lo, hi in zip(stage_labels, lows, stage_tops):
                        y_lbl = max((lo[-1] + hi[-1]) / 2, y_prev + 0.08 * y_max)
                        y_prev = y_lbl
                        ax.annotate(lbl, (x[-1] + width / 2, y_lbl),
                                    xytext=(2, 0), textcoords="offset points",
                                    ha="left", va="center", fontsize=6 if small else 7)
                ax.set_xticks(x, ticklabels, rotation=90, fontsize=6 if small else None)
                ax.set_xlabel(r"$\gamma$")
                ax.set_ylabel(ylabel)
                ax.set_xlim(x[0] - 0.6, x[-1] + (0.9 if stage_labels else 0.6))
                ax.tick_params(axis="x", which="both", top=False, length=0)
                ax.grid(True, axis="y", linestyle=":", linewidth=0.5, color="0.7", zorder=0)
                ax.set_axisbelow(True)
                handles, labels = ax.get_legend_handles_labels()
                # "Others" and the stage boundary at the end of the legend
                entries = ([(h, l) for h, l in zip(handles, labels) if l != "Others"]
                           + [(h, l) for h, l in zip(handles, labels) if l == "Others"])
                if n_stages > 1:
                    entries.append((mpl.lines.Line2D([], [], color="k", linewidth=1.2),
                                    "Stage boundary"))
                ncol = 2 if small else (3 if n_stages > 1 else 4)
                # matplotlib fills the legend column by column: reorder so that it
                # reads row by row
                nrow = -(-len(entries) // ncol)
                entries = [entries[r * ncol + c] for c in range(ncol) for r in range(nrow)
                           if r * ncol + c < len(entries)]
                ax.legend(*zip(*entries), loc="lower center", bbox_to_anchor=(0.5, 1.0),
                          ncol=ncol, frameon=False, handlelength=0.8 if small else 1.0,
                          handleheight=0.8, columnspacing=0.8 if small else 1.0,
                          borderaxespad=0.2, fontsize=6 if small else None)
                fig.savefig(pdf_file, bbox_inches="tight", pad_inches=0.02, **save_kw)
            return fig

        try:
            _draw_and_save(usetex)
        except Exception as err:  # LaTeX missing or a LaTeX package missing
            if not usetex:
                raise
            logger.warning(f"LaTeX rendering failed ({err}); using Times New Roman instead.")
            plt.close("all")
            _draw_and_save(False)
        print(f"Block split saved to {pdf_file}")
        files.append(pdf_file)
    return files


def plot_ddrivers_gamma(rows, panels, out_dir="Figures_ISIE", basename="ddrivers_gamma",
                        usetex=True, figsize=(3.5, 2.4), separate=None,
                        panel_figsize=(1.7, 1.4)):
    """Optimized design drivers versus gamma, one panel per quantity (shared gamma axis).

    rows: (gamma, {(ddrivers name, attribute): value}, losses, mass), see ddrivers_rows.
    panels: one entry per panel, (ylabel, scale, [(key, legend label or None), ...]);
        e.g. [("$f_{sw}$ (kHz)", 1e-3, [(("xCell", "fSw"), None)]), ...]. A legend is
        drawn in the panels holding several curves.
    separate: None saves all panels stacked in ``{basename}.pdf`` (figsize); a list
        of suffixes, one per panel, saves each panel alone in ``{basename}_{suffix}.pdf``
        at panel_figsize, sized for half a column (0.48\\columnwidth, side by side).
    Returns the path of the saved PDF, or the list of paths if separate is given.
    """
    rows = sorted(rows, key=lambda r: r[0])
    gammas = np.array([r[0] for r in rows])
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # readable gamma ticks within the swept range
    ticks = [t for t in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0)
             if gammas.min() * 0.99 <= t <= gammas.max() * 1.01]
    if separate is not None:
        if len(separate) != len(panels):
            raise ValueError("separate needs one file suffix per panel")
        return [plot_ddrivers_gamma(rows, [panel], out_dir, f"{basename}_{suffix}", usetex,
                                    panel_figsize)
                for panel, suffix in zip(panels, separate)]
    pdf_file = out_dir / f"{basename}.pdf"
    small = figsize[0] < 2.5  # half-column figure: fewer gamma ticks, smaller legend

    def _draw_and_save(use_latex):
        rc = dict(PAPER_RC)
        save_kw = {}
        if use_latex:  # same rendering as plot_front
            rc["pgf.texsystem"] = "pdflatex"
            rc["pgf.rcfonts"] = False
            rc["pgf.preamble"] = r"\usepackage[T1]{fontenc}\usepackage{newtxtext,newtxmath}"
            rc["axes.unicode_minus"] = False
            save_kw["backend"] = "pgf"
        with mpl.rc_context(rc):
            fig, axs = plt.subplots(len(panels), 1, figsize=figsize, sharex=True,
                                    layout="constrained")
            axs = np.atleast_1d(axs)
            for ax, (ylabel, scale, curves) in zip(axs, panels):
                for k, (key, label) in enumerate(curves):
                    y = np.array([r[1][key] for r in rows]) * scale
                    color = "k" if len(curves) == 1 else BLOCK_COLORS[k]
                    ax.plot(gammas, y, color=color, linewidth=0.8, marker="o",
                            markersize=3, label=label)
                ax.set_ylabel(ylabel)
                ax.grid(True, which="major", linestyle=":", linewidth=0.5, color="0.7")
                ax.margins(y=0.12)
                if len(curves) > 1:
                    ax.legend(loc="best", frameon=False, handlelength=1.2 if small else 1.5,
                              fontsize=6 if small else None, borderaxespad=0.2)
            axs[-1].set_xscale("log")
            shown = [t for t in ticks if not small or t in (0.02, 0.05, 0.1, 0.2, 0.5)] or ticks
            axs[-1].set_xticks(shown, [f"{t:g}" for t in shown])
            axs[-1].xaxis.set_minor_formatter(mpl.ticker.NullFormatter())
            axs[-1].set_xlabel(r"$\gamma$")
            fig.align_ylabels(axs)
            fig.savefig(pdf_file, bbox_inches="tight", pad_inches=0.02, **save_kw)
        return fig

    try:
        _draw_and_save(usetex)
    except Exception as err:  # LaTeX missing or a LaTeX package missing
        if not usetex:
            raise
        logger.warning(f"LaTeX rendering failed ({err}); using Times New Roman instead.")
        plt.close("all")
        _draw_and_save(False)
    print(f"Design drivers versus gamma saved to {pdf_file}")
    return pdf_file


# ============================================================================
# PLECS validation waveforms (CSV files exported from the PLECS scopes)
# ============================================================================
# colors: measured signals (one, or one per leg / phase), and ripple bounds and
# targets drawn dashed in green, as in the PLECS scopes
_SIG_COLORS = ["k", BLOCK_COLORS[0], BLOCK_COLORS[1], BLOCK_COLORS[2], BLOCK_COLORS[3]]
_BOUND_COLOR = "#008a17"


def _save_small_figure(draw, pdf_file, figsize, usetex=True):
    """Draw with draw(fig) in the paper style and save as PDF (LaTeX/pgf, falling
    back to Times New Roman if LaTeX fails)."""
    def _render(use_latex):
        rc = dict(PAPER_RC)
        rc.update({"font.size": 7, "axes.labelsize": 7, "xtick.labelsize": 6,
                   "ytick.labelsize": 6, "legend.fontsize": 5.5})
        save_kw = {}
        if use_latex:
            rc["pgf.texsystem"] = "pdflatex"
            rc["pgf.rcfonts"] = False
            rc["pgf.preamble"] = r"\usepackage[T1]{fontenc}\usepackage{newtxtext,newtxmath}"
            rc["axes.unicode_minus"] = False
            save_kw["backend"] = "pgf"
        with mpl.rc_context(rc):
            fig = plt.figure(figsize=figsize, layout="constrained")
            draw(fig)
            fig.savefig(pdf_file, bbox_inches="tight", pad_inches=0.02, **save_kw)
            plt.close(fig)

    try:
        _render(usetex)
    except Exception as err:  # LaTeX missing or a LaTeX package missing
        if not usetex:
            raise
        logger.warning(f"LaTeX rendering failed ({err}); using Times New Roman instead.")
        plt.close("all")
        _render(False)
    print(f"PLECS figure saved to {pdf_file}")
    return pdf_file


def _plot_signals(ax, t, signals, bounds=(), ylabel="", bound_label=None):
    """signals: [(values, label)], drawn solid; bounds: [values], drawn dashed green
    (the first one labelled bound_label)."""
    for k, b in enumerate(bounds):
        ax.plot(t, b, color=_BOUND_COLOR, linestyle="--", linewidth=0.7, zorder=1,
                label=bound_label if k == 0 else None)
    for k, (y, label) in enumerate(signals):
        ax.plot(t, y, color=_SIG_COLORS[k], linewidth=0.6, label=label, zorder=2)
    ax.set_ylabel(ylabel)
    ax.grid(True, linestyle=":", linewidth=0.4, color="0.75")
    ax.margins(x=0)
    ax.ticklabel_format(axis="y", useOffset=False)
    # constant signal (ideal source): readable range around its value
    values = np.concatenate([np.asarray(y, dtype=float) for y, _ in signals])
    if np.ptp(values) <= 1e-6 * max(abs(values.mean()), 1.0):
        ax.set_ylim(values.mean() * 0.95, values.mean() * 1.05)


def plot_plecs_results(csv_dir="PLECS_ISIE", out_dir="Figures_ISIE", t_blocks=0.5e-3,
                       t_inductor=2.5e-3, figsize=(1.4, 1.9), usetex=True, titles=True):
    """Waveforms of the PLECS validation (CSV files exported from the PLECS scopes).

    One figure per block (HV source, HV filter, MacroCell, LV filter, LV source),
    with the voltage on top and the current below, and the ripple bounds set by
    the design drivers dashed in green (MacroCell: leg 1 black, leg 2 blue); then
    one figure per quantity of the LV star inductors L_LV (current, current
    density, flux density, losses, temperatures), with their targets dashed in
    green and a legend below. Each figure is sized to be placed five side by side
    across the two columns (figure*, 0.19\\textwidth).
    t_blocks: time window of the waveforms (blocks and L_LV current, current and
    flux densities); t_inductor: time window of the averaged L_LV losses and
    temperatures (s). Returns the list of saved PDF files.
    """
    import pandas as pd

    csv_dir, out_dir = Path(csv_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    def _load(name, t_max):
        df = pd.read_csv(csv_dir / name)
        df = df[df["Time"] <= t_max * (1 + 1e-9)]
        return df["Time"].values * 1e3, df  # time in ms

    files = []

    # --- blocks: voltage (top) and current (bottom) ---------------------------
    t, hvs = _load("dataHVsource.csv", t_blocks)
    _, hvf = _load("dataHVfilter.csv", t_blocks)
    _, mc = _load("dataMacroCell.csv", t_blocks)
    _, lvf = _load("dataLVfilter.csv", t_blocks)
    _, lvs = _load("dataLVsource.csv", t_blocks)
    blocks = [
        # (file name, title, (time, voltage signals, voltage bounds), (time, current signals, current bounds))
        ("plecs_hv_source", "HV source",
         (t, [(hvs["source1:vS2:1"], None)], []),
         (t, [(hvs["source1:iS2:1"], None)], [])),
        ("plecs_hv_filter", "HV filter",
         (hvf["Time"] * 1e3, [(hvf["HV filter (DC only):vS:1"], None)],
          [hvf["HV filter (DC only):vS:2"], hvf["HV filter (DC only):vS:3"]]),
         (hvf["Time"] * 1e3, [(hvf["HV filter (DC only):iS:1"], None)],
          [hvf["HV filter (DC only):iS:2"], hvf["HV filter (DC only):iS:3"]])),
        # MacroCell: flying-capacitor voltages and phase currents of the two legs
        ("plecs_macrocell", "MacroCell",
         (mc["Time"] * 1e3, [(mc["macroCell:vS:3"], "leg 1"), (mc["macroCell:vS:4"], "leg 2")], []),
         (mc["Time"] * 1e3, [(mc["macroCell:iS:1"], "leg 1"), (mc["macroCell:iS:2"], "leg 2")],
          [mc["macroCell:iS:3"], mc["macroCell:iS:4"]])),
        # LV filter: the PLECS current is counted towards the MacroCell, plotted
        # here towards the LV source like the other currents
        ("plecs_lv_filter", "LV filter",
         (lvf["Time"] * 1e3, [(lvf["LV filter:vS:1"], None)],
          [lvf["LV filter:vS:2"], lvf["LV filter:vS:3"]]),
         (lvf["Time"] * 1e3, [(-lvf["LV filter:iS"], None)], [])),
        ("plecs_lv_source", "LV source",
         (lvs["Time"] * 1e3, [(lvs["vS2 sense"], None)], []),
         (lvs["Time"] * 1e3, [(lvs["source2:iS1:1"], None)], [])),
    ]
    vlabel = {"plecs_macrocell": r"$v_{C_{\mathrm{fly}}}$ (V)"}
    ilabel = {"plecs_macrocell": r"$i_{L_{\mathrm{LV}}}$ (A)", "plecs_hv_filter": r"$i_{L_{\mathrm{HV}}}$ (A)"}
    for name, title, (tv, vsig, vb), (ti, isig, ib) in blocks:
        def draw(fig, name=name, title=title, tv=tv, vsig=vsig, vb=vb, ti=ti, isig=isig, ib=ib):
            ax_v, ax_i = fig.subplots(2, 1, sharex=True)
            _plot_signals(ax_v, tv, vsig, vb, vlabel.get(name, r"$v$ (V)"))
            _plot_signals(ax_i, ti, isig, ib, ilabel.get(name, r"$i$ (A)"))
            ax_i.set_xlabel(r"$t$ (ms)")
            if titles:
                ax_v.set_title(title, fontsize=7, pad=2)
            fig.align_ylabels([ax_v, ax_i])
        files.append(_save_small_figure(draw, out_dir / f"{name}.pdf", figsize, usetex))

    # --- L_LV quantities, one figure each --------------------------------------
    tw, llw = _load("dataLLV1.csv", t_blocks)     # waveforms
    ta, lla = _load("dataLLV1.csv", t_inductor)   # averaged losses and temperatures
    i_bounds = [mc["macroCell:iS:3"].iloc[0], mc["macroCell:iS:4"].iloc[0]]  # ripple bounds
    temp_cols = {"Winding (   no     thermal coupling)": "winding",
                 "Inductor (perfect thermal coupling)": "inductor",
                 "Core        (   no     thermal coupling)": "core",
                 "Ambiant temperature": "ambient"}
    quantities = [
        # (file name, title, time, signals, bounds, bound label, y label)
        ("plecs_LLV_current", "Current", tw,
         [(llw["Nominal current"], "phase 1"), (llw["I1:Source current:2"], "phase 2")],
         [np.full_like(tw, b) for b in i_bounds], "bounds", r"$i$ (A)"),
        ("plecs_LLV_current_density", "Current density", tw,
         [(llw["Abs(j(t)):Output:1"] / 1e6, "phase 1"), (llw["Abs(j(t)):Output:2"] / 1e6, "phase 2")]
         + ([(llw["jRMSavg:Output"] / 1e6, "RMS")] if llw["jRMSavg:Output"].abs().max() > 0 else []),
         [llw["Target"] / 1e6], "target", r"$|j|$ (A/mm$^2$)"),
        ("plecs_LLV_flux_density", "Flux density", tw,
         [(llw["Abs(B(t)):Output:1"], "phase 1"), (llw["Abs(B(t)):Output:2"], "phase 2")],
         [llw["Target.1"]], "target", r"$|B|$ (T)"),
        ("plecs_LLV_losses", "Losses", ta,
         [(lla["total losses  (1 inductor):Output"], "total"),
          (lla["LF Joule losses 1 inductor"], "LF Joule"),
          (lla["HF Joule losses 1 inductor"], "HF Joule"),
          (lla["Core losses"], "core")],
         [], None, r"$P$ (W)"),
        ("plecs_LLV_temperatures", "Temperatures", ta,
         [(lla[c], lbl) for c, lbl in temp_cols.items()],
         [], None, r"$T$ ($^\circ$C)"),
    ]
    for name, title, t, sig, bnd, blabel, ylabel in quantities:
        def draw(fig, title=title, t=t, sig=sig, bnd=bnd, blabel=blabel, ylabel=ylabel):
            ax = fig.subplots()
            _plot_signals(ax, t, sig, bnd, ylabel, bound_label=blabel)
            ax.set_xlabel(r"$t$ (ms)")
            if titles:
                ax.set_title(title, fontsize=7, pad=2)
            # legend below the axes, two columns read row by row (signals, then the
            # bounds or target): every figure of the row has two legend rows, so that
            # the axes stay aligned when placed side by side
            handles, labels = ax.get_legend_handles_labels()
            order = [k for k, lbl in enumerate(labels) if lbl not in ("bounds", "target")] + \
                    [k for k, lbl in enumerate(labels) if lbl in ("bounds", "target")]
            entries = [(handles[k], labels[k]) for k in order]
            nrow = -(-len(entries) // 2)
            entries = [entries[r * 2 + c] for c in range(2) for r in range(nrow)
                       if r * 2 + c < len(entries)]
            ax.legend(*zip(*entries), loc="upper center", bbox_to_anchor=(0.5, -0.27), ncol=2,
                      frameon=False, handlelength=1.2, columnspacing=0.8, labelspacing=0.2,
                      borderaxespad=0.0)
        files.append(_save_small_figure(draw, out_dir / f"{name}.pdf", figsize, usetex))
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="exemple de design de convertisseur dc/dc",
    )
    parser.add_argument("-d", "--design_only", action="store_true", help="lance juste le design")
    args = parser.parse_args()
    # ============================================================================
    # 1. Conception du convertisseur DC-DC
    # ============================================================================

    designer_chain = make_dc_designer_chain(vHv=2000, vLv=1500, iLv=600, xcell={
                                             "nS": 2, "nP": 2, "fSw": 10e3}, nHv=2, nLv=2)
    rename_fcml_blocks(designer_chain)  # L1, C1, L2, C2 -> L_HV, C_HV, L_LV, C_LV
    # realistic design drivers for step 1 (see STEP1_DDRIVERS); steps 2 and 3
    # start from the middle of the bounds, so they are not affected
    apply_step1_ddrivers(designer_chain)
    # ... with the filter ripples of FCML_STEP1_RIPPLES, within the limits of FCML_BOUNDS
    set_ddrivers(designer_chain, FCML_STEP1_RIPPLES)
    clip_to_bounds(designer_chain, FCML_BOUNDS)  # prints any driver moved into its bounds
    # Résolution de la conception
    ds_sol = solve_design(designer_chain)

    # Affichage des résultats
    print("=" * 80)
    print("1. Conception du convertisseur DC-DC")
    print("=" * 80)
    print(f"Solution: {ds_sol}")
    ds_sol.print_sol()

    # Mass and losses of the default design: they normalize the cost function of
    # steps 2 and 3, obj = (1 - gamma) * mass / mass0 + gamma * losses / losses0
    mass0, losses0 = ds_sol.weight_and_losses()
    print("-" * 80)
    print("Normalisation de la fonction coût (étapes 2 et 3) :")
    print("  obj = (1 - gamma) * masse / masse0 + gamma * pertes / pertes0")
    print(f"  masse  (composants passifs, semi-conducteurs = 0 kg) : {mass0:.3g} kg")
    print(f"  pertes (passifs + semi-conducteurs)                  : {losses0:.4g} W")
    print("-" * 80)
    if args.design_only is False:
        # affichage de camemberts de répartition des pertes et des poids des éléments de filtrage
        plt.ion()
        plot_loss_and_weight(ds_sol)

        # ============================================================================
        # 2. Optimisation du convertisseur DC-DC
        # ============================================================================

        user_answer = input("voulez vous lançer une optimisation ? [y/n]")
        if user_answer.lower().startswith("y"):

            print("\n" + "=" * 80)
            print("2. Optimisation du convertisseur DC-DC")
            print("=" * 80)
            print_optim_variables(designer_chain, FCML_BOUNDS)
            # to remove progress bar
            logger.setLevel(logging.WARNING)
            opt_logger.setLevel(logging.VERBOSE)
            # Exécution d'une optimisation
            # Note: Cette partie peut prendre du temps selon la méthode d'optimisation
            # Pour un exemple rapide, on utilise une méthode simple comme 'SLSQP'
            filename = optim_dc_converter(
                designer_chain,  # chaine de conversion à optimiser
                basename="example_optim",  # nom du fichier resultat
                method="SLSQP",
                gamma=1e-3,  # coefficient de repartition entre poids et pertes
                ref=(mass0, losses0),  # normalisation par la conception par défaut
                bounds=FCML_BOUNDS,  # limites d'ondulation par composant
            )

            # disp_optim_result(filename)
            print(f"\nOptimisation terminée. Les résultats sont enregistrés dans {
                  filename}.")
            datas = get_objective_value(filename)
            datas["design_solver_sol"].print_sol()

        # 3. Balayage de gamma sur plusieurs optimisations
        user_answer = input("voulez vous lançer un balayage de gamma ? [y/n]")
        sweep_done = user_answer.lower().startswith("y")
        if sweep_done:
            logger.setLevel(logging.INFO)
            opt_logger.setLevel(logging.INFO)
            print("\n" + "=" * 80)
            # same default as sweep_gamma: log-spaced between 1e-4 and 0.2
            n_gamma = 15
            gamma_values = np.logspace(np.log10(0.03),np.log10(0.8), n_gamma)
            print(f"3. Balayage de gamma ({n_gamma} optimisations)")
            print("=" * 80)
            print_optim_variables(designer_chain, FCML_BOUNDS)
            print(f"Valeurs de gamma balayées ({n_gamma}) :")
            print("  " + ", ".join(f"{g:.3g}" for g in gamma_values))
            # designer_chain may hold the drivers optimized in step 2: normalize by
            # the default design of step 1
            sweep_gamma(designer_chain, n_gamma, 4, gamma_values=gamma_values,
                        ref=(mass0, losses0), bounds=FCML_BOUNDS)
            print(f"resultats stockés dans {latest_sweep_files()}")

        # 4. Pareto front for the ISIE 2027 paper (uses the most recent sweep files).
        # Done BEFORE plot_sweep_gamma_results(), whose final plt.show() blocks the
        # script until all figure windows are closed.
        files = latest_sweep_files()
        if files:
            print_pareto_table(files)
            rows_dd = print_ddrivers_table(files)
            # drivers that follow gamma, as a figure (more compact than the table)
            # (j_T of L_LV stays at its upper bound for gamma <= 0.63: only f_sw is
            # plotted, full column width)
            plot_ddrivers_gamma(rows_dd, [
                (r"$f_{\mathrm{sw}}$ (kHz)", 1e-3, [(("xCell", "fSw"), None)]),
            ], out_dir="Figures_ISIE", basename="ddrivers_fsw", figsize=(3.5, 1.9))
            # black cross: step-1 design, only meaningful if the sweep was run with
            # the same specifications (operating point, nS, nP) as step 1
            reference = (mass0, losses0)
            if sweep_specs(files) != chain_specs(designer_chain):
                logger.warning(
                    f"step-1 design not drawn: sweep specs (vHv, vLv, iLv, nS, nP) = "
                    f"{sweep_specs(files)} differ from step 1 {chain_specs(designer_chain)}; "
                    "rerun the gamma sweep")
                reference = None
            # red point: design validated with PLECS
            plot_pareto_front(files, out_dir="Figures_ISIE", highlight_gamma=PLECS_GAMMA,
                              reference=reference)
            # design of the red point, for the PLECS simulation
            gammas_files = {f: pickle.load(open(f, "rb"))["gamma"] for f in files}
            plecs_file = min(files, key=lambda f: abs(gammas_files[f] - PLECS_GAMMA))
            if np.isclose(gammas_files[plecs_file], PLECS_GAMMA, rtol=0.02):
                export_plecs_point(plecs_file, out_dir="PLECS_ISIE")
            # losses and mass of each block along the front (stacked bars)
            optim_results, design_sols = get_optims_data(files)
            plot_block_split(optim_results["gammas"], design_sols, out_dir="Figures_ISIE",
                             reference_sol=ds_sol if reference is not None else None)

        # 5. PLECS validation waveforms (CSV files exported from the PLECS scopes)
        if glob.glob("PLECS_ISIE/data*.csv"):
            plot_plecs_results("PLECS_ISIE", out_dir="Figures_ISIE")

        if sweep_done:
            # detailed sweep figures (blocks until the windows are closed)

            # latest sweep only: older sweeps in the folder may use other block names
            plot_sweep_gamma_results(files=latest_sweep_files())
        plt.show(block=True)  # keep the windows open until they are closed
