from dataclasses import dataclass
from ..databases.switch_db import Igbt, Diode


# TODO: make a component abstract class ?
@dataclass
class SwCellMx:
    """container for switching losses"""

    name: str
    nS: int
    nP: int
    igbt: Igbt
    diode: Diode
    losses: float = 0.0
    weight: float = 0.0
    conduction_losses: float = 0.0
    switching_losses: float = 0.0

    def __str__(self):
        return f"xCell'{self.name}, nS={self.nS} x nP={self.nP}'\n" f"  igbt: {self.igbt.vMax}V {
            self.igbt.iMax}A {self.igbt.partnumber}\n" f"  diode: {self.diode.vMax}V {
            self.diode.iMax}A {self.diode.partnumber}\n" f"  losses: {self.losses:.3g} W\n"

    @property
    def value(self):
        """other components have value (Capacitor, Inductor)
        at the moment we return partnumbers but maybe ids from database management will be better ?
        """
        # TODO: change it with id from a database management ? (not yet implemented)
        return "igbt: " + self.igbt.partnumber + " diode: " + self.diode.partnumber


# TODO: make a method losses with SwCellMx ?

# def dc_switch_losses(fSw, nS, nP, vHv, vLv, iLv, igbt, diode):
#     cell_losses = namedtuple("cell_losses", ["conduction", "switching"])
#     iSwitch = iLv / nP
#     vSwitch = vHv / nS
#     switching_losses = fSw * (
#         igbt.eOn(iSwitch, vSwitch, igbt.tjMax)
#         + igbt.eOff(iSwitch, vSwitch, igbt.tjMax)
#         + diode.eOff(iSwitch, -vSwitch, diode.tjMax)
#     )
#     # cond_losses
#     duty = vLv / vHv
#     if iLv >= 0:
#         conduction_losses = igbt.vDrop(iSwitch, igbt.tjMax) * iLv * duty + diode.vDrop(
#             iSwitch, diode.tjMax
#         ) * iLv * (1 - duty)
#     else:
#         conduction_losses = (
#             igbt.vDrop(iSwitch, igbt.tjMax) * iLv * (1 - duty)
#             + diode.vDrop(iSwitch, diode.tjMax) * iLv * duty
#         )
#
#     return (
#         nS * nP * (switching_losses + conduction_losses),
#         cell_losses(conduction_losses, switching_losses),
#     )
