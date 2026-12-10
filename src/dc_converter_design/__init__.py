"""
Modular design and optimization of multilevel DC-DC converters.

A converter is a chain of design blocks (sources, MacroCell, series inductors,
shunt capacitors), each sizing its components from the quantities exchanged
with its neighbours and from its design drivers. The design loop created by
the interconnection is solved by DesignSolver, and the continuous design
drivers are optimized by optim_dc_converter and sweep_gamma.
"""
import logging

from .log_config import setup_logging
from .plecs.run_plecs_model import compare_plecs_and_design_solution
from .components import *
from .design_drivers import *
from .components.capacitor import *
from .optim_dc_design import (
    optim_dc_converter,
    get_objective_value,
    sweep_gamma,
)
from .designers.base import DesignConnections
from .design_utils import make_dc_designer_chain
from .design_solution import DesignSolution, BlockSolution
from .design_solver import DesignSolver, solve_design
from .designers.xcell_designer import XCellDesigner, kV_kF_star
from .designers.capacitor_designers import CDesigner
from .designers.inductor_designers import LDesigner, LStarDesigner
from .designers.source_designers import HvSourceDesigner, LvSourceDesigner
from .designers.base import DesignerSide

setup_logging()

# parent logger of the package, with a silent handler
logging.getLogger(__name__).addHandler(logging.NullHandler())
# logging levels, VERBOSE being added by log_config
VERBOSE = logging.VERBOSE
INFO = logging.INFO
WARNING = logging.WARNING
DEBUG = logging.DEBUG
logging.getLogger(__name__).setLevel(INFO)


__all__ = ["make_dc_designer_chain", "optim_dc_converter", "solve_design"]
