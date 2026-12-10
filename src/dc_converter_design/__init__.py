"""
Package principal pour la conception et l'optimisation de convertisseurs DC-DC.
"""
import logging
from .log_config import setup_logging
from .plecs.run_plecs_model import compare_plecs_and_design_solution
from .serialization import (
    serialize_converter_chain,
    deserialize_converter_chain,
    save_chain_to_json,
    load_chain_from_json,
)
from .components import *
from .design_drivers import *
from .components.capacitor import *
from .optim_dc_design import (
    optim_dc_converter,
    get_objective_value,
    sweep_gamma,
    plot_sweep_gamma_results,
)
from .designers.base import DesignConnections
from .design_utils import make_dc_designer_chain, plot_loss_and_weight
from .design_solution import DesignSolution, BlockSolution
from .design_solver import DesignSolver, solve_design
from .designers.xcell_designer import XCellDesigner, kV_kF_star, fSwFinder
from .designers.capacitor_designers import CDesigner
from .designers.inductor_designers import LDesigner, LStarDesigner
from .designers.source_designers import HvSourceDesigner, LvSourceDesigner
from .designers.base import (
    DesignerSide,
)
setup_logging()

# On crée le logger parent du package et on lui associe un handler silencieux
logging.getLogger(__name__).addHandler(logging.NullHandler())
# Export logging constants
VERBOSE = logging.VERBOSE
INFO = logging.INFO
WARNING = logging.WARNING
DEBUG = logging.DEBUG
logging.getLogger(__name__).setLevel(INFO)


__all__ = ["make_dc_designer_chain", "optim_dc_converter", "solve_design"]
# from .design_solver import *
