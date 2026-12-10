"""
Module contenant les types communs utilisés dans la conception des convertisseurs DC-DC.
Ce module centralise les classes de base pour éviter les problèmes d'import circulaire.
"""

import numpy as np
import numpy.typing as npt
from dataclasses import dataclass
from enum import Enum, auto


@dataclass
class Ripple:
    """
    Représente une ondulation (ripple) dans un signal.

    Attributes:
        freq: Fréquence de l'ondulation en Hz
        pkpk: Valeur crête-à-crête de l'ondulation en unités appropriées (V, A, etc.)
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
    Représente les connexions d'entrée/sortie d'un bloc de conception.

    Cette classe est utilisée pour passer les valeurs d'entrée et de sortie
    entre les différents blocs de la chaîne de conception.

    Attributes:
        left: Tableau numpy contenant les valeurs du côté gauche (entrée)
        right: Tableau numpy contenant les valeurs du côté droit (sortie)
    """
    left: npt.NDArray
    right: npt.NDArray


class DesignerSide(Enum):
    """
    Enumération des côtés possibles pour un designer dans la chaîne de conception.
    
    Attributes:
        HV: Côté haute tension (hauteur de la chaîne)
        LV: Côté basse tension (bas de la chaîne)
        XCELL: Cellule de commutation (milieu de la chaîne)
    """
    HV = auto()
    LV = auto()
    XCELL = auto()
