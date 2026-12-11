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

This repository contains the framework and the two case studies of the paper

> P. Kergus, T. Meynard, R. Ruelland, G. Fontes, G. Le Goff, M. Fadel,
> J. Regnier, A. Picot, A. Llor, D. Bonnafous, "An Open-Source Modular Modeling
> Framework for Automated Design of Multilevel DC-DC Converters", submitted.

- an interleaved three-level flying capacitor converter (2000 V to 1500 V,
  900 kW), whose optimized design is validated by circuit simulation in PLECS;
- a two-stage buck-boost converter (900 V to 800 V, 200 kW) assembled from the
  same blocks.

**Contents**
1. [Installation](#1-installation)
2. [Examples: reproducing the results of the paper](#2-examples-reproducing-the-results-of-the-paper)
3. [Code architecture](#3-code-architecture)
4. [How to use the toolbox](#4-how-to-use-the-toolbox)
5. [PLECS blocks and validation](#5-plecs-blocks-and-validation)
6. [Limitations](#6-limitations)
7. [License and citation](#7-license-and-citation)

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
```
With pip, drop `uv run` from the commands below.

---

## 2. Examples: reproducing the results of the paper

The two case studies are scripts in the `examples/` folder:

```
examples/fcml.py         # flying capacitor converter (Section IV-A)
examples/buckboost.py    # two-stage buck-boost (Section IV-B)
```

Run them from the root of the repository, e.g. `uv run python examples/fcml.py`.
Each script:
1. computes the **default design**, obtained by solving the design loop with
   the default design drivers, and prints it;
2. runs the **gamma sweep**: one optimization of the continuous design drivers
   per value of gamma, done in parallel, and saves the results in a table;
3. prints the **tables** (Pareto front with computation times, optimized design
   drivers) and saves and displays the **figures** of the paper.

The FCML script also exports the design obtained for gamma = 0.5 for PLECS,
and plots the PLECS simulation results stored in the `plecs/` folder (see
[Section 5](#5-plecs-blocks-and-validation)).

Computation times on a laptop (four optimizations in parallel): about **4 min**
for the FCML sweep (15 values of gamma) and **10 min** for the buck-boost
sweep (10 values). Computation times are printed at the end of each sweep.
Options: `--design-only` (step 1 only), `--figures-only` (tables and figures
from the table of the last sweep), `--no-show` (figures saved, not displayed).

### Outputs

Everything is written to the `output/` folder, created at the first run:

| File | Content |
|---|---|
| `output/fcml_results.csv`, `output/buckboost_results.csv` | results of the sweep, one row per value of gamma (see below) |
| `output/figures/pareto_front.pdf` | FCML: designs in the loss-mass plane, default design (cross) and design validated in PLECS (red) |
| `output/figures/ddrivers_fsw.pdf` | FCML: optimized switching frequency versus gamma |
| `output/figures/mass_split.pdf`, `losses_split.pdf` | FCML: mass and losses per component |
| `output/figures/plecs_*.pdf` | FCML: PLECS waveforms of each block, and quantities of the star inductors |
| `output/figures/pareto_front_buckboost.pdf` | buck-boost: designs in the loss-mass plane |
| `output/figures/ddrivers_buckboost_fsw_full.pdf` | buck-boost: switching frequencies of both stages versus gamma |
| `output/figures/mass_split_buckboost.pdf`, `losses_split_buckboost.pdf` | buck-boost: mass and losses per component and per stage |
| `output/plecs/plecs_gamma_0.5.md`, `.xlsx` | FCML design for gamma = 0.5: design drivers, component values and PLECS parameters |

Each row of the result tables gives, for one value of gamma:
- `gamma`, the total `mass (kg)` of the passive components and the total `losses (W)`;
- the `iterations` and `evaluations` (designs computed) of the optimizer, its
  computation `time (s)`, its `end time` and whether it converged (`success`);
- the optimized **design drivers**, as `<block>.<driver>` (e.g. `L_HV.DeltaIN`,
  `xCell.fSw`), in the units of the library: ripples as fractions, `Btarget` in
  T, `jTarget` in A/mm², `fSw` in Hz;
- for each **component**, its mass, losses, value (H or F) and ESR (e.g.
  `L_LV_1 mass (kg)`, `C_HV value (F)`); for the buck-boost, the component names
  start with the stage, `A.` or `B.`.

Every design of the table can be computed again from its design drivers: this
is how the figures and the PLECS export are produced.

The optimizer (SLSQP) is a local method started from the centre of the
normalized box: the front may land on slightly different local optima.

---

## 3. Code architecture

```
IAPUCA/
├── src/dc_converter_design/   the framework (library)
├── examples/                  the case studies of the paper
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
voltage drops of the filters. The MacroCell sets its duty cycle and returns the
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
bounds and minimizes the cost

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
| `helpers.py` | output folder, default design drivers, result table (CSV) |
| `tables.py` | tables printed in the terminal |
| `figures.py` | paper figures |
| `plecs_tools.py` | PLECS export and figures of the PLECS results |

---

## 4. How to use the toolbox

A study follows the same steps as the two examples: assemble a chain of design
blocks, choose its components and design drivers, solve the design loop, then
optimize the continuous design drivers and look at the results. The paragraphs
below explain each step and point to the code of the examples, which can be
copied as a starting point. Since the optimizations run in parallel processes,
a script must run its steps under `if __name__ == "__main__":`, as the examples do.

### 4.1 Assembling a chain of design blocks

A converter is a Python list of designers, from the HV source to the LV source.
For a single-stage converter, `make_dc_designer_chain` builds it:

```python
chain = make_dc_designer_chain(vHv=2000, vLv=1500, iLv=600, nHv=2, nLv=2,
                               xcell={"nS": 2, "nP": 2, "fSw": 10e3})
```

- `vHv`, `vLv`, `iLv`: operating point, imposed by the sources; a negative
  `iLv` means that the power flows from the LV to the HV side;
- `xcell`: MacroCell, with `nS` cells in series, `nP` interleaved legs and the
  switching frequency;
- `nHv`, `nLv`: orders of the HV and LV filters. The HV filter alternates shunt
  capacitors and series inductors from the MacroCell towards the HV source
  (order 2: L, C); on the LV side, the `nP` star inductors of the MacroCell come
  first, then the LV filter (order 2: C).

`print(designer)` lists the blocks with their names (`L1`, `C1`, `xCell`, `L2`,
`C2`...). The blocks can be renamed (`designer.ddrivers.name`), which makes the
design drivers, the bounds and the results easier to read: `rename_fcml_blocks`
in `examples/fcml.py` names them `L_HV`, `C_HV`, `L_LV` and `C_LV`.

A chain can also be written by hand, as a list of designers (`HvSourceDesigner`,
`LDesigner`, `CDesigner`, `XCellDesigner`, `LStarDesigner`, `LvSourceDesigner`,
in `dc_converter_design.designers`), each built from its design drivers and its
side of the MacroCell; `make_dc_designer_chain` in `design_utils.py` shows how.

### 4.2 Choosing the components and the design drivers

Each block exposes its design drivers in `designer.ddrivers` (see
`design_drivers.py`):

| Block | Discrete choices | Continuous design drivers |
|---|---|---|
| MacroCell (`XcellDDrivers`) | `nS`, `nP`, `igbt`, `diode` (`Igbt`/`Diode` loaded from `databases/datas/`), `kDesignV` (derating of the device voltage), `cFly.techno` | `fSw` (Hz), `cFly.DeltaVN` (ripple of the flying capacitors) |
| Inductor (`InductorDDrivers`) | `core_props` (`coreDb.get("3C90")`), `winding_props` | `DeltaIN` (pk-pk current ripple / DC current), `Btarget` (T), `jTarget` (A/mm²), `Kw` |
| Capacitor (`CapacitorDDrivers`) | `techno` (root capacitor, from `capacitor_database.json`) | `DeltaVN` (pk-pk voltage ripple / DC voltage) |

The continuous design drivers set the **default design**, i.e. the design
obtained before any optimization. The examples set them with
`apply_default_ddrivers` and `set_ddrivers` (`examples/helpers.py`), and
`examples/buckboost.py` shows how to change the semiconductors. New devices,
magnetic materials and capacitor technologies are added to the files of
`databases/datas/`, with the same structure as the existing entries (the
semiconductor files are converted from PLECS thermal descriptions).

### 4.3 Solving the design loop

```python
sol = solve_design(chain)          # DesignSolution
sol.print_sol()                    # table of the blocks and their components
mass, losses = sol.weight_and_losses()
```

The `DesignSolution` gives the components of each block (`sol.blocks[k].components`,
`sol.all_components()`, `sol.inductors`, `sol.capacitors`), with their value,
mass, losses and ESR, and the ripples and LF quantities of each block. A
solution whose design loop could not be solved has `sol._x` set to `None`.

### 4.4 Optimizing the design drivers

`optim_dc_converter(chain, gamma, ref=(m0, P0), bounds=...)` optimizes the
continuous design drivers of a chain for one value of gamma and returns a
dictionary with the optimized design (`design_solution`), the chain holding the
optimized design drivers, and the statistics of the optimizer (`nit`, `nfev`,
`elapsed_s`, `success`). `sweep_gamma(chain, gamma_values, nproc, ref, bounds)`
runs one optimization per value of gamma in parallel and returns the list of
these dictionaries: `examples/fcml.py` uses it.

- **Normalization**: `ref = (m0, P0)` is usually the mass and losses of the
  default design, as in the paper; gamma then sets the trade-off between both.
- **Bounds**: each continuous design driver varies between bounds. The default
  bounds (`get_param_bounds` in `optim_dc_design.py`) are:

  | Driver | Min | Max |
  |---|---|---|
  | DeltaIN, DeltaVN | 0.1 % | 50 % |
  | Btarget | 0.01 Bsat | 0.99 Bsat |
  | jTarget | 1 A/mm² | 7 A/mm² |
  | Kw | 0.01 | 0.5 |
  | fSw | 1 kHz | 100 kHz |

  `bounds` gives other bounds per component, e.g.
  `{("C_LV", "DeltaVN"): (0.001, 0.05)}` to limit the voltage ripple of the LV
  port to 5 %. Since a larger ripple always lightens a filter element, the
  ripples of the elements next to the sources should be bounded by the
  specifications of the ports (`FCML_BOUNDS` in `examples/fcml.py`).
- **Infeasible designs**: designs whose design loop has no solution, or whose
  duty cycle is out of range, get a large penalty value.

### 4.5 Saving and plotting the results

The examples save each sweep as a CSV table (`result_row` and `write_results`
in `examples/helpers.py`, see [Section 2](#outputs)) and compute the designs
again from it (`set_drivers_from_row`) to produce the tables and figures:

- `print_front_table`, `print_ddrivers_table` (`examples/tables.py`): Pareto
  front with computation times, and design drivers versus gamma;
- `plot_front`, `plot_block_split`, `plot_ddrivers_gamma` (`examples/figures.py`):
  Pareto front, mass and losses per block, design drivers versus gamma. Each
  function saves a PDF figure; `show_figures()` displays them.

### 4.6 Multi-stage converters

`examples/buckboost.py` builds a converter from several chains: each stage is a
chain closed by an LV source imposing the operating point of the intermediate
DC link, and the chains share the design drivers of their common components
(here, the DC-link capacitor). Since no signal crosses the DC link, each chain
is solved on its own; the design drivers of all the chains are optimized
together, with a cost applied to the total mass and losses (`optim_buckboost`),
and the results are saved and plotted as for a single chain.

### 4.7 New design blocks and contributions

A new block (another component model, a transformer...) is a subclass of
`designers.base.Designer` that implements:
- `design(inputs, bsol)`: sizes the components from the values received on
  both ports, stores them in `bsol` and returns the values sent to the
  neighbours;
- `xsize()` and `ysize()`: number of values received and sent on each port;
- `x0(designer_chain)`: initial guess of its inputs, for the solver.

The docstring of `Designer` describes the values exchanged by the filter
blocks; `LDesigner` and `CDesigner` are short examples. The tests
(`uv run pytest`) check that the designs of the paper are still reproduced.

---

## 5. PLECS blocks and validation

The `plecs/` folder contains a PLECS model
(`BuckAvecFiltres_sans_design_isie2.plecs`) and the waveforms of its simulation
for the FCML design obtained with gamma = 0.5, exported from the PLECS scopes
as CSV files. Opening or simulating the model requires
[PLECS](https://www.plexim.com/) (Plexim); the figures of the paper are plotted
from the CSV files and do not need PLECS.

### The design blocks in PLECS

The model is built from PLECS blocks that implement **the same design blocks as
the Python library**, with the same ports and design drivers: each block sizes
its components with C-scripts, from the quantities received from its
neighbours, when the simulation starts. A converter is therefore assembled in
PLECS as in Python, by connecting blocks, and the design is checked by circuit
simulation. These blocks are a convenient way to build and check new
converters and topologies: they can be copied into a new model and connected
differently.

| Block | Role | Main parameters (mask tabs) |
|---|---|---|
| `source1`, `source2` | HV and LV sources | type and connectivity of the source; operating points: voltage offset and amplitude, current amplitude, phases and frequency (DC or AC), duration of each operating point |
| `HV filter (DC only)` | L-C filter on the HV side | design drivers (`deltaI_N`, `deltaV_N`, damping power, quality factors); winding (conductor, `jTarget`, `Kw`, maximum temperature); core (material, `Btarget`, Steinmetz coefficients); capacitor technology |
| `macroCell` | MacroCell with its star inductors and flying capacitors | semiconductors (`refIGBT`, `refDIODE`), `nS`, `nP`, `fSw`, case temperature; design drivers (`kDesignV`, `pkpkVcFlyN`); star inductors (`deltaI_N`, material, `Btarget`, `jTarget`, `Kw`); capacitor technology; control (current loop, current balance, soft start, control sequence) |
| `LV filter` | LV filter of order 1 to 4 (configurable subsystem), made of shunt capacitors (`C across`) and series inductors (`L through`) | design drivers of each element (`deltaV_N1`, `deltaI_N2`, `deltaV_N2`, material, `Btarget2`, `jTarget2`, `Kw2`); capacitor technology |

Each block shows the ripple bounds set by its design drivers together with the
simulated voltage or current, so that each filter stage can be checked at a
glance, and gives access to its sized components: values, masses and losses,
summed in the displays of the model. The inductor blocks also compute, from the
simulated waveforms, the current and flux densities, the core and winding
losses, and the core and winding temperatures, estimated with an exchange
coefficient. Several operating points can be simulated in sequence, each one
lasting the duration given in the source blocks.

The model variable `simuType` selects the components used in the simulation:
those sized by the C-scripts of the PLECS blocks (`simuType = 1`), or the
component values sent from the Python design (`simuType = 2`).

### Validating a design

1. Run `examples/fcml.py` (or set `PLECS_GAMMA` in it): the design is exported
   to `output/plecs/` (design drivers, component values and the parameters of
   each PLECS block, in Markdown and Excel).
2. Enter these parameters in the masks of the PLECS blocks, or send them from
   Python, PLECS being open with its XML-RPC server enabled (port 1080):
   `compare_plecs_and_design_solution(sol)` (in `dc_converter_design`) sets
   the design drivers and component values of a `DesignSolution` in the model,
   and simulates it with the Python components and with the PLECS ones.
3. Export the scopes as CSV files with the same names in `plecs/`, and run
   `uv run python examples/fcml.py --figures-only` to plot them.

---

## 6. Limitations

The component models are deliberately simple and intended for preliminary
design. More accurate models can replace them without changing the framework.
In particular:
- the semiconductor losses are computed from the datasheet loss tables at the
  maximum junction temperature, which overestimates them when the devices run
  cooler;
- the thermal behaviour of the passive components is not constrained: the
  optimizer may drive the current density of the inductors to its upper bound;
- the damping of the filters is not part of the design models;
- nS, nP and the semiconductor are chosen by the user.

---

## 7. License and citation

IAPUCA is distributed under the CeCILL license (see `LICENSE`).

If you use IAPUCA in your work, please cite the paper above:

```bibtex
@unpublished{kergus2027iapuca,
  author = {Kergus, Pauline and Meynard, Thierry and Ruelland, R{\'e}gis and
            Fontes, Guillaume and Le Goff, Gr{\'e}goire and Fadel, Maurice and
            Regnier, J{\'e}r{\'e}mi and Picot, Antoine and Llor, Ana and
            Bonnafous, David},
  title  = {An Open-Source Modular Modeling Framework for Automated Design of
            Multilevel {DC-DC} Converters},
  note   = {Submitted},
  year   = {2026}
}
```

IAPUCA is developed at [LAPLACE](https://www.laplace.univ-tlse.fr/) (Université
de Toulouse, CNRS, INPT, UPS), Toulouse, France.
