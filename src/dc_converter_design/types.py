"""
Types shared by the design blocks (kept in a separate module to avoid circular imports).
"""

import numpy as np
import numpy.typing as npt
from dataclasses import dataclass
from enum import Enum, auto


@dataclass
class Ripple:
    """
    HF ripple of a signal.

    Attributes:
        freq: frequency of the ripple (Hz)
        pkpk: peak-to-peak amplitude of the ripple (V or A)
    """
    freq: float
    pkpk: float

    def __post_init__(self):
        # TODO: not sure we need it
        self.freq = self.freq if self.freq > 0.0 else 1e-6
        self.pkpk = self.pkpk if self.pkpk > 0.0 else 1e-6

    def __str__(self):
        return f"Δ = {self.pkpk:.3g} @ {self.freq:.3g} Hz "


@dataclass(frozen=True)
class DesignConnections:
    """
    Values exchanged by a design block with its neighbours, on its two ports.

    Attributes:
        left: values on the HV side (left) of the block
        right: values on the LV side (right) of the block
    """
    left: npt.NDArray
    right: npt.NDArray


class DesignerSide(Enum):
    """
    Position of a design block in the chain.

    Attributes:
        HV: between the HV source and the MacroCell
        LV: between the MacroCell and the LV source
        XCELL: the MacroCell itself
    """
    HV = auto()
    LV = auto()
    XCELL = auto()
