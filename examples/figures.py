"""Paper figures of the optimization results (PDF, IEEE style).

- plot_front: Pareto front in the loss-mass plane;
- plot_block_split: stacked bar charts of the mass and losses per block;
- plot_ddrivers_gamma: optimized design drivers versus gamma.

Each figure is saved as PDF, rendered with LaTeX (pgf backend, Times font of the
paper) when a LaTeX installation is available, otherwise with the Times New
Roman font; the figures stay open and are displayed by show_figures().
"""

import logging
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np

from helpers import block_split, gamma_label

logger = logging.getLogger(__name__)

# IEEE single column (3.5 in wide), Times font, 8 pt text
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
    "figure.dpi": 150,  # size of the figures on screen (the PDF files are vector graphics)
}

# settings of the LaTeX rendering (pgf backend), used when saving the PDF files
PGF_RC = {
    "pgf.texsystem": "pdflatex",
    "pgf.rcfonts": False,
    "pgf.preamble": r"\usepackage[T1]{fontenc}\usepackage{newtxtext,newtxmath}",
    "axes.unicode_minus": False,  # LaTeX handles the minus sign itself
}

# categorical colors of the blocks, assigned in chain order
BLOCK_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2",
                "#ec4647"]


def save_figure(draw, pdf_file, figsize, usetex=True, rc=None):
    """Create a figure, draw it with draw(fig), save it as PDF and keep it open
    (show_figures displays it). Returns the figure.

    With usetex, the PDF is compiled by pdflatex (pgf backend): the fonts are
    those of the paper. If LaTeX fails (not installed, missing package), the PDF
    is saved with the Times New Roman system font.
    rc: matplotlib settings added to PAPER_RC.
    """
    pdf_file = Path(pdf_file)
    pdf_file.parent.mkdir(parents=True, exist_ok=True)
    with mpl.rc_context(dict(PAPER_RC, **(rc or {}))):
        fig = plt.figure(figsize=figsize, layout="constrained")
        draw(fig)
        saved = False
        if usetex:
            try:
                with mpl.rc_context(PGF_RC):
                    fig.savefig(pdf_file, backend="pgf", bbox_inches="tight", pad_inches=0.02)
                saved = True
            except Exception as err:  # LaTeX missing or a LaTeX package missing
                logger.warning(f"LaTeX rendering failed ({err}); using Times New Roman instead.")
        if not saved:
            fig.savefig(pdf_file, bbox_inches="tight", pad_inches=0.02)
    print(f"Figure saved to {pdf_file}")
    return fig


def show_figures():
    """Display all the open figures (blocks until their windows are closed)."""
    plt.show()


# ============================================================================
# Pareto front
# ============================================================================
def plot_front(gammas, weights, losses, pdf_file, usetex=True, figsize=(3.5, 2.4),
               highlight_gamma=None, reference=None, reference_label="Default design drivers",
               front_label="Optimized design drivers"):
    """Pareto front in the loss-mass plane, each point labelled with its gamma.

    highlight_gamma: gamma of the point drawn in red (e.g. the design validated
        in PLECS); the other points are black.
    reference: (mass, losses) of the default design, drawn as a black cross.
    """
    gammas, weights, losses = (np.asarray(a, dtype=float) for a in (gammas, weights, losses))
    order = np.argsort(gammas)
    gammas, weights, losses = gammas[order], weights[order], losses[order]
    if highlight_gamma is None:
        is_hl = np.zeros(len(gammas), dtype=bool)
    else:
        is_hl = np.isclose(gammas, highlight_gamma, rtol=0.02)
        if not is_hl.any():
            logger.warning(f"gamma={highlight_gamma} not found in the results; nothing highlighted.")

    def draw(fig):
        ax = fig.subplots()
        ax.plot(weights, losses, color="0.6", linewidth=0.8, zorder=1)
        ax.plot(weights[~is_hl], losses[~is_hl], linestyle="none", marker="o",
                markersize=3.5, color="k", zorder=2, label=front_label)
        if reference is not None:
            ax.plot(*reference, linestyle="none", marker="x", markersize=5,
                    markeredgewidth=1.0, color="k", zorder=3, label=reference_label)
        ax.plot(weights[is_hl], losses[is_hl], linestyle="none", marker="o",
                markersize=4.5, color="#d62728", markeredgecolor="k",
                markeredgewidth=0.4, zorder=3)
        for w, p, g, hl in zip(weights, losses, gammas, is_hl):  # gamma up-right of each point
            ax.annotate(gamma_label(g), (w, p), xytext=(3, 2), textcoords="offset points",
                        fontsize=6, ha="left", va="bottom", color="#d62728" if hl else "k")
        ax.set_xlabel("Weight (kg)")
        ax.set_ylabel("Losses (W)")
        ax.grid(True, which="major", linestyle=":", linewidth=0.5, color="0.7")
        ax.margins(x=0.08, y=0.08)  # room for the labels
        if reference is not None:
            # the front runs from top-left to bottom-right: the upper right corner is free
            ax.legend(loc="upper right", frameon=True, framealpha=1.0, edgecolor="0.6",
                      fancybox=False, handlelength=1.2, borderpad=0.3)

    return save_figure(draw, pdf_file, figsize, usetex)


# ============================================================================
# Mass and losses per block
# ============================================================================
def _block_label(name):
    """Legend label of a block: MacroCell for the switching cell, L_x / C_x otherwise."""
    if name.startswith("xCell"):
        return "MacroCell " + name[len("xCell"):].lstrip("_")
    kind, rest = name[0], name[1:].lstrip("_")
    return f"${kind}_{{\\mathrm{{{rest}}}}}$" if rest else f"${kind}$"


def plot_block_split(gammas, design_sols, out_dir, suffix="", usetex=True, figsize=(1.7, 2.0),
                     reference_sol=None, reference_label="Default", min_share=0.005,
                     block_order=None, stage_labels=None):
    """Stacked bar charts of the mass and of the losses of each block versus gamma.

    gammas: gamma of each Pareto point; design_sols: the DesignSolution of each
        point, or the list of its stage DesignSolutions (multi-stage converter).
        The stages are stacked one above the other (first stage at the bottom) and
        separated by a thick black line; a block shared by two stages (C_link =
        C_A + C_B) has its part in each stage, in the same color.
    reference_sol: default design, drawn as a first, separate bar.
    min_share: blocks below this share of the total at every point are grouped,
        per stage, as "Others" (0 keeps every block).
    block_order: block names from bottom to top of each stage (default: chain order).
    stage_labels: stage names written next to the last bar (e.g. ["A", "B"]).
    figsize: the default is half a column (two figures side by side, each
        0.48\\columnwidth): smaller tick labels, two-column legend, and every
        other gamma labelled when there are more than 12 bars.
    Saves ``losses_split{suffix}.pdf`` and ``mass_split{suffix}.pdf`` in out_dir.
    """
    small = figsize[0] < 2.5

    def _stages(sol):
        return list(sol) if isinstance(sol, (list, tuple)) else [sol]

    order = np.argsort(np.asarray(gammas, dtype=float))
    gammas = [float(gammas[k]) for k in order]
    points = [[block_split(s) for s in _stages(design_sols[k])] for k in order]
    xlabels = [gamma_label(g) for g in gammas]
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
                             "increase min_share")
        color_of = dict(zip(colored, BLOCK_COLORS))

        # the same values in the terminal
        print(f"\nMass and losses per block: {quantity} ({ylabel.split('(')[1][:-1]})")
        cols = list(values)
        heads = [n if n_stages == 1 else f"{n}({st + 1})" for st, n in cols]
        print(f"{'':>9s} " + " ".join(f"{h:>10.10s}" for h in heads))
        for k, lbl in enumerate(xlabels):
            print(f"{lbl:>9s} " + " ".join(f"{values[c][k]:10.4g}" for c in cols))

        def draw(fig, series=series, stage_tops=stage_tops, color_of=color_of, ylabel=ylabel):
            ax = fig.subplots()
            bottom = np.zeros(len(points))
            seen = set()
            for label, v, n in series:
                ax.bar(x, v, width=width, bottom=bottom, color=color_of.get(n, "0.6"),
                       edgecolor="none", linewidth=0,
                       label=None if label in seen else label, zorder=2)
                seen.add(label)
                bottom = bottom + v
            for st_top in stage_tops[:-1]:  # thick black line between consecutive stages
                ax.hlines(st_top, x - width / 2, x + width / 2, colors="k", linewidth=1.2, zorder=3)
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
                    ax.annotate(lbl, (x[-1] + width / 2, y_lbl), xytext=(2, 0),
                                textcoords="offset points", ha="left", va="center",
                                fontsize=6 if small else 7)
            ax.set_xticks(x, ticklabels, rotation=90, fontsize=6 if small else None)
            ax.set_xlabel(r"$\gamma$")
            ax.set_ylabel(ylabel)
            ax.set_xlim(x[0] - 0.6, x[-1] + (0.9 if stage_labels else 0.6))
            ax.tick_params(axis="x", which="both", top=False, length=0)
            ax.grid(True, axis="y", linestyle=":", linewidth=0.5, color="0.7", zorder=0)
            ax.set_axisbelow(True)
            # legend above the axes: "Others" and the stage boundary last
            handles, labels = ax.get_legend_handles_labels()
            entries = ([(h, l) for h, l in zip(handles, labels) if l != "Others"]
                       + [(h, l) for h, l in zip(handles, labels) if l == "Others"])
            if n_stages > 1:
                entries.append((mpl.lines.Line2D([], [], color="k", linewidth=1.2),
                                "Stage boundary"))
            ncol = 2 if small else (3 if n_stages > 1 else 4)
            # matplotlib fills the legend column by column: reorder to read row by row
            nrow = -(-len(entries) // ncol)
            entries = [entries[r * ncol + c] for c in range(ncol) for r in range(nrow)
                       if r * ncol + c < len(entries)]
            ax.legend(*zip(*entries), loc="lower center", bbox_to_anchor=(0.5, 1.0),
                      ncol=ncol, frameon=False, handlelength=0.8 if small else 1.0,
                      handleheight=0.8, columnspacing=0.8 if small else 1.0,
                      borderaxespad=0.2, fontsize=6 if small else None)

        files.append(save_figure(draw, Path(out_dir) / f"{quantity}_split{suffix}.pdf",
                                 figsize, usetex))
    return files


# ============================================================================
# Design drivers versus gamma
# ============================================================================
def plot_ddrivers_gamma(table, panels, pdf_file, usetex=True, figsize=(3.5, 2.4)):
    """Optimized design drivers versus gamma, one panel per quantity (shared,
    logarithmic gamma axis).

    table: result table of the sweep (see helpers.result_row).
    panels: one entry per panel, (y label, scale, [(column, legend label or None), ...]),
        e.g. [("$f_{sw}$ (kHz)", 1e-3, [("xCell.fSw", None)])]. A legend is drawn in
        the panels holding several curves.
    """
    table = table.sort_values("gamma")
    gammas = table["gamma"].to_numpy()
    small = figsize[0] < 2.5  # half-column figure: fewer gamma ticks, smaller legend
    ticks = [t for t in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0)
             if gammas.min() * 0.99 <= t <= gammas.max() * 1.01]

    def draw(fig):
        axs = np.atleast_1d(fig.subplots(len(panels), 1, sharex=True))
        for ax, (ylabel, scale, curves) in zip(axs, panels):
            for k, (column, label) in enumerate(curves):
                color = "k" if len(curves) == 1 else BLOCK_COLORS[k]
                ax.plot(gammas, table[column].to_numpy() * scale, color=color, linewidth=0.8,
                        marker="o", markersize=3, label=label)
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

    return save_figure(draw, pdf_file, figsize, usetex)
