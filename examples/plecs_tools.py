"""PLECS validation of the FCML design.

- export_plecs_point: writes the design of one optimization result for a PLECS
  simulation (design drivers, component values and PLECS block parameters), as
  a Markdown file and an Excel workbook;
- plot_plecs_results: paper figures of the PLECS simulation results (CSV files
  exported from the PLECS scopes, in the plecs/ folder).

PLECS itself is not needed: the export records the parameters that the
dc_converter_design.plecs tools would send to PLECS through its XML-RPC server.
"""

import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from dc_converter_design import get_objective_value
from dc_converter_design.design_drivers import CapacitorDDrivers, InductorDDrivers, XcellDDrivers
from dc_converter_design.optim_dc_design import get_params
from dc_converter_design.plecs import designers_to_plecs as to_plecs
from dc_converter_design.plecs.config import MODEL
from dc_converter_design.plecs.run_plecs_model import is_solution_compatible
from dc_converter_design.plecs.update_passive import set_plecs_components
from figures import BLOCK_COLORS, save_figure


# ============================================================================
# Export of a design for PLECS
# ============================================================================
class _PlecsRecorder:
    """Stands for the PLECS XML-RPC proxy: records the parameters that the
    dc_converter_design.plecs functions would set in the PLECS model."""

    def __init__(self):
        self.params = {}

    def set(self, path, param, value):
        self.params[(path, param)] = value

    def get(self, path, param):
        return self.params[(path, param)]


def export_plecs_point(file, out_dir):
    """Write the design of one optimization result file for a PLECS simulation:
    design drivers, component values and PLECS parameters (block path, parameter,
    value), in ``plecs_gamma_<gamma>.md`` and ``.xlsx`` in out_dir.
    Returns the path of the Excel file."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    with open(file, "rb") as fd:
        gamma = pickle.load(fd)["gamma"]
    r = get_objective_value(file)
    dsol, chain = r["design_solver_sol"], r["designer_chain"]
    mass, losses = dsol.weight_and_losses()

    # PLECS parameters, in the order the PLECS tools set them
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
    units = {"DeltaIN": "pk-pk current ripple / DC current",
             "DeltaVN": "pk-pk voltage ripple / DC voltage",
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
    lines += [f"| {n} | {rd} | {'-' if e is None else f'{e:.6g}'} | {m:.3f} | {p:.2f} |"
              for n, _, _, rd, e, m, p in components]
    lines += ["", f"## PLECS parameters (model `{MODEL}`)", "",
              "| Block | Parameter | Value |", "|---|---|---|"]
    lines += [f"| {b} | {p} | {v} |" for b, p, v in plecs_rows]
    md_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # --- Excel ---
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


# ============================================================================
# Figures of the PLECS simulation results
# ============================================================================
# measured signals (one, or one per leg / phase) are solid; ripple bounds and
# targets are dashed in green, as in the PLECS scopes
_SIG_COLORS = ["k", BLOCK_COLORS[0], BLOCK_COLORS[1], BLOCK_COLORS[2], BLOCK_COLORS[3]]
_BOUND_COLOR = "#008a17"
# smaller text: five figures side by side across the two columns
_SMALL_RC = {"font.size": 7, "axes.labelsize": 7, "xtick.labelsize": 6,
             "ytick.labelsize": 6, "legend.fontsize": 5.5}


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


def plot_plecs_results(csv_dir, out_dir, t_blocks=0.5e-3, t_inductor=2.5e-3,
                       figsize=(1.4, 1.9), usetex=True, titles=True):
    """Figures of the PLECS validation (CSV files exported from the PLECS scopes).

    One figure per block (HV source, HV filter, MacroCell, LV filter, LV source),
    with the voltage on top and the current below, and the ripple bounds set by
    the design drivers dashed in green (MacroCell: leg 1 black, leg 2 blue); then
    one figure per quantity of the LV star inductors L_LV (current, current
    density, flux density, losses, temperatures). Each figure is sized to be
    placed five side by side across the two columns (0.19\\textwidth each).
    t_blocks: time window of the waveforms; t_inductor: time window of the
    averaged L_LV losses and temperatures (s). Returns the list of PDF files.
    """
    csv_dir, out_dir = Path(csv_dir), Path(out_dir)

    def _load(name, t_max):
        df = pd.read_csv(csv_dir / name)
        df = df[df["Time"] <= t_max * (1 + 1e-9)]
        return df["Time"].values * 1e3, df  # time in ms

    files = []

    # --- blocks: voltage (top) and current (bottom) ---
    t, hvs = _load("dataHVsource.csv", t_blocks)
    _, hvf = _load("dataHVfilter.csv", t_blocks)
    _, mc = _load("dataMacroCell.csv", t_blocks)
    _, lvf = _load("dataLVfilter.csv", t_blocks)
    _, lvs = _load("dataLVsource.csv", t_blocks)
    blocks = [
        # (file name, title, (time, voltage signals, voltage bounds),
        #  (time, current signals, current bounds))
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
        # LV filter: PLECS counts the current towards the MacroCell; it is plotted
        # towards the LV source, like the other currents
        ("plecs_lv_filter", "LV filter",
         (lvf["Time"] * 1e3, [(lvf["LV filter:vS:1"], None)],
          [lvf["LV filter:vS:2"], lvf["LV filter:vS:3"]]),
         (lvf["Time"] * 1e3, [(-lvf["LV filter:iS"], None)], [])),
        ("plecs_lv_source", "LV source",
         (lvs["Time"] * 1e3, [(lvs["vS2 sense"], None)], []),
         (lvs["Time"] * 1e3, [(lvs["source2:iS1:1"], None)], [])),
    ]
    vlabel = {"plecs_macrocell": r"$v_{C_{\mathrm{fly}}}$ (V)"}
    ilabel = {"plecs_macrocell": r"$i_{L_{\mathrm{LV}}}$ (A)",
              "plecs_hv_filter": r"$i_{L_{\mathrm{HV}}}$ (A)"}
    for name, title, (tv, vsig, vb), (ti, isig, ib) in blocks:
        def draw(fig, name=name, title=title, tv=tv, vsig=vsig, vb=vb, ti=ti, isig=isig, ib=ib):
            ax_v, ax_i = fig.subplots(2, 1, sharex=True)
            _plot_signals(ax_v, tv, vsig, vb, vlabel.get(name, r"$v$ (V)"))
            _plot_signals(ax_i, ti, isig, ib, ilabel.get(name, r"$i$ (A)"))
            ax_i.set_xlabel(r"$t$ (ms)")
            if titles:
                ax_v.set_title(title, fontsize=7, pad=2)
            fig.align_ylabels([ax_v, ax_i])
        files.append(save_figure(draw, out_dir / f"{name}.pdf", figsize, usetex, _SMALL_RC))

    # --- L_LV quantities, one figure each ---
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
            # bounds or target): every figure has two legend rows, so that the axes
            # stay aligned when the figures are placed side by side
            handles, labels = ax.get_legend_handles_labels()
            order = ([k for k, lbl in enumerate(labels) if lbl not in ("bounds", "target")]
                     + [k for k, lbl in enumerate(labels) if lbl in ("bounds", "target")])
            entries = [(handles[k], labels[k]) for k in order]
            nrow = -(-len(entries) // 2)
            entries = [entries[r * 2 + c] for c in range(2) for r in range(nrow)
                       if r * 2 + c < len(entries)]
            ax.legend(*zip(*entries), loc="upper center", bbox_to_anchor=(0.5, -0.27), ncol=2,
                      frameon=False, handlelength=1.2, columnspacing=0.8, labelspacing=0.2,
                      borderaxespad=0.0)
        files.append(save_figure(draw, out_dir / f"{name}.pdf", figsize, usetex, _SMALL_RC))
    return files
