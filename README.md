# IAPUCA: modular design of multilevel DC-DC converters

IAPUCA is an open-source Python framework for the automated design of
non-isolated multilevel DC-DC converters. A converter is described as a chain
of two-port **design blocks**: terminal sources, a series-parallel commutation
cell called the **MacroCell**, series inductors and shunt capacitors. Each block
sizes its components from the quantities exchanged with its neighbours and from
a few normalized **design drivers**, such as the allowed current or voltage
ripple. The design loop created by the interconnection is solved generically,
and the continuous design drivers are optimized to trade off losses against
passive mass.

This repository contains the framework and the two case studies of the paper:

> P. Kergus, T. Meynard, R. Ruelland, G. Fontes, G. Le Goff, M. Fadel,
> J. Regnier, A. Picot, A. Llor, D. Bonnafous, "An Open-Source Modular Modeling
> Framework for Automated Design of Multilevel DC-DC Converters", IEEE
> International Symposium on Industrial Electronics (ISIE), 2027.

- an interleaved three-level flying capacitor converter (2000 V to 1500 V,
  900 kW), whose optimized design is validated by circuit simulation in PLECS;
- a two-stage buck-boost converter (900 V to 800 V, 200 kW) assembled from the
  same blocks.

**Contents**
1. [Installation](#1-installation)
2. [Reproducing the results of the paper](#2-reproducing-the-results-of-the-paper)
3. [Code architecture](#3-code-architecture)
4. [Designing your own converter](#4-designing-your-own-converter)
5. [PLECS validation](#5-plecs-validation)
6. [Tests](#6-tests)
7. [Limitations](#7-limitations)
8. [License and citation](#8-license-and-citation)

---

## 1. Installation

IAPUCA requires **Python 3.12 or later**. It runs on Windows, Linux and macOS.

### With uv (recommended)

[uv](https://docs.astral.sh/uv/) installs the right Python version and the exact
package versions used for the paper (`uv.lock`).

1. Install uv, following the [instructions for your system](https://docs.astral.sh/uv/getting-started/installation/).
   On Windows, in PowerShell:
   ```
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```
   On Linux and macOS:
   ```
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```
2. Download the code, either with git:
   ```
   git clone https://github.com/pkergus/IAPUCA---automated-converter-design.git
   cd IAPUCA---automated-converter-design
   ```
   or as a ZIP archive from the GitHub page (*Code* > *Download ZIP*), then open
   a terminal in the extracted folder.
3. Create the environment and install the dependencies:
   ```
   uv sync
   ```
   This creates a `.venv` folder in the repository. Every command below is then
   run with `uv run`, which uses this environment.

### With pip

```
python -m venv .venv
.venv\Scripts\activate           # Windows
source .venv/bin/activate        # Linux and macOS
pip install -e .
pip install pytest               # only to run the tests
```
With pip, drop `uv run` from the commands below.

### Optional: LaTeX for the figures

The figures are rendered with LaTeX (pdflatex and the `newtx` fonts) when a
LaTeX distribution is installed (MiKTeX, TeX Live), so that their fonts match
the paper. Without LaTeX, they are rendered with the Times New Roman font, with
a warning: the results are the same.

---

## 2. Reproducing the results of the paper

The two case studies are scripts in the `examples/` folder. From the root of
the repository:

```
uv run python examples/fcml.py         # flying capacitor converter (Section IV-A)
uv run python examples/buckboost.py    # two-stage buck-boost (Section IV-B)
```

Each script:
1. computes the **default design**, obtained by solving the design loop with
   the default design drivers, and prints it;
2. runs the **gamma sweep**: one optimization of the continuous design drivers
   per value of gamma, four in parallel;
3. prints the **tables** (Pareto front with computation times, optimized design
   drivers, also as a LaTeX table) and saves the **figures** of the paper.

The FCML script also exports the design obtained for gamma = 0.5 for PLECS,
and plots the PLECS simulation results stored in the `plecs/` folder (see
[Section 5](#5-plecs-validation)).

Options:

| Option | Effect |
|---|---|
| `--design-only` | step 1 only (a few seconds) |
| `--figures-only` | steps 1 and 3, from the results of the last sweep |

Computation times on a laptop (four optimizations in parallel): about **4 min**
for the FCML sweep (15 values of gamma) and **10 min** for the buck-boost
sweep (10 values). They are printed at the end of each sweep.

### Outputs

Everything is written to the `output/` folder, created at the first run:

| File | Content |
|---|---|
| `output/fcml/`, `output/buckboost/` | optimization results, one file per value of gamma (`gamma_XX_000.pkl`) |
| `output/figures/pareto_front.pdf` | FCML: designs in the loss-mass plane, default design (cross) and design validated in PLECS (red) |
| `output/figures/ddrivers_fsw.pdf` | FCML: optimized switching frequency versus gamma |
| `output/figures/mass_split.pdf`, `losses_split.pdf` | FCML: mass and losses per component |
| `output/figures/plecs_*.pdf` | FCML: PLECS waveforms of each block, and quantities of the star inductors |
| `output/figures/pareto_front_buckboost.pdf` | buck-boost: designs in the loss-mass plane |
| `output/figures/ddrivers_buckboost_fsw_full.pdf` | buck-boost: switching frequencies of both stages versus gamma |
| `output/figures/mass_split_buckboost.pdf`, `losses_split_buckboost.pdf` | buck-boost: mass and losses per component and per stage |
| `output/plecs/plecs_gamma_0.5.md`, `.xlsx` | FCML design for gamma = 0.5: design drivers, component values and PLECS parameters |

The optimizer (SLSQP) is a local method started from the centre of the
normalized box: with other package versions, a few points of a front may land
on slightly different local optima (a few tenths of a percent).

---

## 3. Code architecture

```
IAPUCA/
├── src/dc_converter_design/   the framework (library)
├── examples/                  the case studies of the paper and their outputs
├── plecs/                     PLECS model and simulation results of the FCML
├── tests/                     regression tests against the results of the paper
└── output/                    generated by the examples (not versioned)
```

### The library (`src/dc_converter_design`)

| Module | Role |
|---|---|
| `designers/` | the **design blocks**: `HvSourceDesigner`, `LvSourceDesigner`, `XCellDesigner` (MacroCell), `LDesigner` (series inductor), `LStarDesigner` (star inductors of the MacroCell), `CDesigner` (shunt capacitor). `base.Designer` defines the interface of a block |
| `components/` | the **component models**: inductor (area-product method), capacitor (scaled root capacitor), semiconductor losses |
| `design_drivers.py` | the **design drivers** of each block (pydantic models) and their default values |
| `databases/` | semiconductor loss tables (from PLECS thermal descriptions), magnetic materials and capacitor technologies, in `databases/datas/` |
| `design_utils.py` | `make_dc_designer_chain`: chain of blocks of a single-stage converter |
| `design_solver.py` | `DesignSolver`, `solve_design`: **resolution of the design loop** |
| `design_solution.py` | `DesignSolution`: results of a design (components, masses, losses, ripples) |
| `optim_dc_design.py` | **optimization** of the continuous design drivers: `optim_dc_converter` (one value of gamma), `sweep_gamma` |
| `plecs/` | link with PLECS through its XML-RPC server |

### Design blocks and information flows

A converter is a chain of blocks, from the HV source to the LV source:

```
  HV source ── HV filter ── MacroCell ── star inductors ── LV filter ── LV source
    (V)       (L, C, ...)  (nS x nP)        (nP x L)       (C, L, ...)    (V, I)

  LF voltages and currents:  sources ──────────> MacroCell
  HF ripples (f, pk-pk):     MacroCell ────────> sources
```

Each block is a two-port with an HV-side (left) and an LV-side (right) port.
The **LF flow** carries the operating point: the HV source imposes its voltage,
the LV source its voltage and current, and they reach the MacroCell after the
voltage drops of the filters; the MacroCell sets its duty cycle and returns the
HV current. The **HF flow** carries the ripples generated by the MacroCell
towards the sources: each filter block sizes its component from the ripple it
receives and passes on the attenuated ripple.

Each block sizes its components from these quantities and from its **design
drivers**:

| Block | Design drivers (* = optimized) | Sized |
|---|---|---|
| MacroCell | nS, nP, semiconductor, fSw*, kDesignV, flying capacitors: DeltaVN* | semiconductor losses, flying capacitors |
| Inductor | DeltaIN* (normalized current ripple), Btarget*, jTarget*, Kw*, core and conductor materials | L, mass, losses, ESR |
| Capacitor | DeltaVN* (normalized voltage ripple), root capacitor | C, mass, losses, ESR |

### Resolution and optimization

`DesignSolver` opens all the connections between blocks: the inputs of every
block become unknowns, and a root-finding algorithm (Powell hybrid method,
`scipy.optimize.root`) finds the inputs that match the outputs of the
neighbouring blocks. The result is a `DesignSolution`.

`optim_dc_converter` maps each continuous design driver to [0, 1] between its
bounds (`get_param_bounds`, which accepts per-component bounds) and minimizes
the cost

    J = (1 - gamma) * m / m0 + gamma * P / P0

with SLSQP, m being the mass of the passive components, P the total losses,
and (m0, P0) those of a reference design. Each evaluation of J solves the
design loop. `sweep_gamma` runs one optimization per value of gamma, in
parallel, and gives a set of designs approximating the loss-mass trade-off.

### The examples (`examples/`)

| File | Role |
|---|---|
| `fcml.py` | FCML: specifications, bounds, default design, sweep, paper outputs |
| `buckboost.py` | buck-boost: two chains coupled at the DC link, joint optimization |
| `helpers.py` | output folders, default design drivers, reading of the results |
| `tables.py` | printed and LaTeX tables |
| `figures.py` | paper figures |
| `plecs_tools.py` | PLECS export and figures of the PLECS results |

---

## 4. Designing your own converter

### A single-stage converter

The example below designs a 600 V to 300 V, 200 A converter with two
interleaved two-level legs, then optimizes it. Save it in a file at the root
of the repository and run it with `uv run python my_converter.py`.

```python
from dc_converter_design import (
    get_objective_value, make_dc_designer_chain, optim_dc_converter, solve_design,
)
from dc_converter_design.databases.core_db import coreDb
from dc_converter_design.databases.switch_db import Diode, Igbt

if __name__ == "__main__":  # required on Windows: the optimizations use subprocesses
    # 1. Chain of design blocks: 600 V -> 300 V, 200 A, MacroCell with nS = 1 cell
    #    and nP = 2 interleaved legs, HV filter of order 2 (L, C), LV filter of
    #    order 2 (star inductors, C)
    chain = make_dc_designer_chain(vHv=600, vLv=300, iLv=200, nHv=2, nLv=2,
                                   xcell={"nS": 1, "nP": 2, "fSw": 20e3})
    for designer in chain:
        print(designer)

    # 2. Discrete choices (semiconductor, materials) and design drivers
    xcell = chain[3].ddrivers  # the MacroCell
    xcell.igbt = Igbt("1700V 0800A 5SND_0800M170100_IGBT.json")
    xcell.diode = Diode("1700V 0800A 5SND_0800M170100_Diode.json")
    for designer in chain:
        dd = designer.ddrivers
        if hasattr(dd, "core_props"):    # inductors
            dd.core_props = coreDb.get("3C90")
            dd.Btarget = 0.9 * dd.core_props.Bsat
            dd.jTarget = 2.0             # A/mm2
            dd.DeltaIN = 0.3             # 30 % peak-to-peak current ripple
        elif hasattr(dd, "DeltaVN"):     # capacitors
            dd.DeltaVN = 0.02            # 2 % peak-to-peak voltage ripple

    # 3. Design: solve the design loop
    sol = solve_design(chain)
    sol.print_sol()
    mass, losses = sol.weight_and_losses()
    print(f"mass {mass:.1f} kg, losses {losses:.0f} W")

    # 4. Optimize the continuous design drivers for one value of gamma,
    #    the cost being normalized by the design of step 3
    file = optim_dc_converter(chain, gamma=0.3, basename="output/my_converter",
                              ref=(mass, losses))
    best = get_objective_value(file)["design_solver_sol"]
    print("optimized: mass {:.1f} kg, losses {:.0f} W".format(*best.weight_and_losses()))
```

To go further:
- **Filters**: `nHv` and `nLv` set the order of the HV and LV filters; the
  blocks are numbered from the HV source (`print(designer)` lists them).
- **Design drivers**: each block exposes its drivers in `designer.ddrivers`
  (see `design_drivers.py`). The capacitor technology is `ddrivers.techno`,
  chosen among `databases/datas/capacitor_database.json`; the magnetic
  materials are in `core_database.json`.
- **Bounds**: `optim_dc_converter` and `sweep_gamma` accept per-component
  bounds, e.g. `bounds={("C2", "DeltaVN"): (0.001, 0.05)}` to limit the voltage
  ripple of the LV port to 5 %. The bounds that apply otherwise are those of
  `get_param_bounds`.
- **Pareto front**: `sweep_gamma` runs the optimizations for several values of
  gamma in parallel; `examples/fcml.py` shows a complete study, with default
  design drivers, bounds, tables and figures, and is a good starting point.
- **Semiconductors**: the loss tables are JSON files in `databases/datas/`,
  converted from PLECS thermal descriptions; a new device is added by placing
  its IGBT and diode files there, with the same structure.

### A multi-stage converter

`examples/buckboost.py` shows how to build a converter from several chains: each
stage is a chain closed by an LV source imposing the operating point of the
intermediate DC link, the chains share the design drivers of the common
components, and the design drivers of all the chains are optimized together
with a cost applied to the total mass and losses.

### A new design block

A new block (another component model, a transformer...) is a subclass of
`designers.base.Designer` that implements:
- `design(inputs, bsol)`: sizes the components from the values received on
  both ports, stores them in `bsol` and returns the values sent to the
  neighbours;
- `xsize()` and `ysize()`: number of values received and sent on each port;
- `x0(designer_chain)`: initial guess of its inputs, for the solver.

The docstring of `Designer` describes the values exchanged by the filter
blocks; `LDesigner` and `CDesigner` are short examples.

---

## 5. PLECS validation

The `plecs/` folder contains the PLECS model used to validate the FCML design
(`BuckAvecFiltres_sans_design_isie2.plecs`), and the waveforms of its
simulation for gamma = 0.5, exported from the PLECS scopes as CSV files. The
model contains the same design blocks as the library, implemented as C-scripts
in PLECS blocks, so that the converter is assembled in PLECS as in Python.
Opening or simulating it requires [PLECS](https://www.plexim.com/) (Plexim);
the figures of the paper are plotted from the CSV files and do not need PLECS.

To validate another design:
1. run `examples/fcml.py` (or set `PLECS_GAMMA` in it): the design is exported
   to `output/plecs/` (design drivers, component values and the parameters of
   each PLECS block, in Markdown and Excel);
2. enter these parameters in the PLECS model, or send them directly from Python,
   PLECS being open with its XML-RPC server enabled (port 1080):
   ```python
   from dc_converter_design import compare_plecs_and_design_solution, get_objective_value
   sol = get_objective_value("output/fcml/gamma_12_000.pkl")["design_solver_sol"]
   compare_plecs_and_design_solution(sol)
   ```
3. export the scopes as CSV files with the same names in `plecs/`, and run
   `uv run python examples/fcml.py --figures-only` to plot them.

---

## 6. Tests

```
uv run pytest                  # all the tests (about 1 min)
uv run pytest -m "not slow"    # without the optimization test
```

The tests rebuild the default designs and every design of the two Pareto
fronts of the paper from their design drivers, and check that the masses,
losses and component values are reproduced (`tests/reference.json`); one test
runs an optimization and checks that it reaches the same optimum.

---

## 7. Limitations

The component models are deliberately simple and intended for preliminary
design; more accurate models can replace them without changing the framework.
In particular:
- the semiconductor losses are computed from the datasheet loss tables at the
  maximum junction temperature, which overestimates them when the devices run
  cooler;
- the thermal behaviour of the passive components is not constrained: the
  optimizer may drive the current density of the inductors to its upper bound;
- the damping of the filters is not part of the design models;
- nS, nP and the semiconductor are chosen by the user.

---

## 8. License and citation

IAPUCA is distributed under the CeCILL license (see `LICENSE`).

If you use IAPUCA in your work, please cite the paper above:

```bibtex
@inproceedings{kergus2027iapuca,
  author    = {Kergus, Pauline and Meynard, Thierry and Ruelland, R{\'e}gis and
               Fontes, Guillaume and Le Goff, Gr{\'e}goire and Fadel, Maurice and
               Regnier, J{\'e}r{\'e}mi and Picot, Antoine and Llor, Ana and
               Bonnafous, David},
  title     = {An Open-Source Modular Modeling Framework for Automated Design of
               Multilevel {DC-DC} Converters},
  booktitle = {IEEE International Symposium on Industrial Electronics (ISIE)},
  year      = {2027}
}
```

IAPUCA is developed at [LAPLACE](https://www.laplace.univ-tlse.fr/) (Université
de Toulouse, CNRS, INPT, UPS), Toulouse, France.
