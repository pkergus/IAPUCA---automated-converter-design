import logging
import xmlrpc.client
from pathlib import Path
PLECS_URL = "http://localhost:1080"
# PLECS model of the paper, in the plecs/ folder at the root of the repository
PATH_MODEL = Path(__file__).resolve().parents[3] / "plecs"
MODEL = "BuckAvecFiltres_sans_design_isie2"
PYTHON_DESIGN = 2
C_SCRIPT = 1
K_tOP = 5
K_tSim = 3

logger = logging.getLogger(__name__)


def get_plecs_connection():
    """ connect to plecs and load model """
    proxy = xmlrpc.client.ServerProxy(PLECS_URL)
    plecs_proxy = proxy.plecs
    try:
        plecs_proxy = proxy.plecs
        plecs_proxy.load(str(PATH_MODEL / MODEL))
    except ConnectionRefusedError:
        raise ConnectionRefusedError(
            "\n\nAvez vous lancer plecs en activant l'option xmlrpc server sur le port 1080 ?\n"
        )
    return plecs_proxy


# the model is fixed and the simulation results also
# then there are in this config file.
out_indices = {n: k for k, n in enumerate([
    'LHV', 'esrLHV', 'CHV', 'esrCHV',
    'LLV1',
    'esrLLV1',
    'cFly',
    'CLV1',
    'esrCLV1'
    'LV2',
    'esrLV2'])
}
