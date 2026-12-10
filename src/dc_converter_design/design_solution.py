"""
Module contenant les classes pour stocker les résultats de conception d'un convertisseur DC-DC.
Ce module définit les structures de données utilisées pour représenter les solutions de conception
des différents blocs (sources, cellules de commutation, filtres) ainsi que la solution globale.
"""

import numpy as np
from typing import Union, Type, Any

from dataclasses import dataclass, field
from .design_drivers import InductorDDrivers, CapacitorDDrivers, XcellDDrivers, SourceOpPoint
from .components import Capacitor, Inductor, SwCellMx
from .types import Ripple, DesignerSide


@dataclass
class BlockSolution:
    """
    Stocke les résultats de conception pour un bloc individuel du convertisseur.

    Un bloc peut être une source, une cellule de commutation, un filtre (inductance/condensateur),
    ou tout autre composant du convertisseur DC-DC.

    Attributes:
        id: Identifiant unique du bloc dans la chaîne de conception
        ddrivers: Objet contenant les paramètres de conception (design drivers)
                 peut être InductorDDrivers, CapacitorDDrivers, XcellDDrivers ou SourceOpPoint
        components: Dictionnaire des composants physiques conçus pour ce bloc
        ripples: Dictionnaire des ondulations mesurées/calculées pour ce bloc
        v2: Tension de sortie (côté droit du bloc)
        i2: Courant de sortie (côté droit du bloc)
        v1: Tension d'entrée (côté gauche du bloc)
        i1: Courant d'entrée (côté gauche du bloc)
    """

    id: int
    cls: Type[Any]
    ddrivers: Union[InductorDDrivers, CapacitorDDrivers, XcellDDrivers, SourceOpPoint]
    side: DesignerSide
    components: dict[str, Union[Inductor, Capacitor]] = field(default_factory=dict, repr=True)
    ripples: dict[str, Ripple] = field(default_factory=dict, repr=True)
    v2: float = 0.0
    i2: float = 0.0
    v1: float = 0.0
    i1: float = 0.0


class DesignSolution:
    """
    Stocke les résultats complets de la conception d'un convertisseur DC-DC.

    Cette classe représente la solution complète après résolution du système de conception.
    Elle contient les résultats pour chaque bloc de la chaîne de conception ainsi que des
    méthodes pour analyser les performances globales (poids, pertes, etc.).

    Attributes:
        blocks: Liste des solutions pour chaque bloc de la chaîne de conception
        _x: Tableau numpy contenant les variables d'état du système (valeurs internes)
             Ce vecteur est le résultat de la résolution du système par DesignSolver.
    """

    def __init__(self, converter_chain):
        """
        Initialise une solution de conception à partir d'une chaîne de designers.

        Args:
            converter_chain: Liste des objets designer constituant la chaîne de conception
        """
        self.blocks = [
            BlockSolution(id, b.__class__, b.ddrivers, b.side)
            for id, b in enumerate(converter_chain)
        ]
        self._x: np.array([])

    def weight_and_losses(self):
        """
        Calcule le poids total et les pertes totales de tous les composants.

        Returns:
            tuple: (poids_total, pertes_totales) en unités appropriées (kg, W)
        """
        weight = 0
        losses = 0
        for b in self.blocks:
            for name, comp in b.components.items():
                weight += comp.weight
                losses += comp.losses
        return (weight, losses)

    @property
    def weights(self):
        """
        Retourne un dictionnaire des poids de tous les composants.

        Returns:
            dict: {nom_composant: poids} en kg
        """
        return {k: float(v.weight) for b in self.blocks for k, v in b.components.items()}

    def get_weights(self, componentClass):
        """
        Filtre les poids par type de composant.

        Args:
            componentClass: Classe de composant à filtrer (Inductor, Capacitor, etc.)

        Returns:
            dict: {nom_composant: poids} pour les composants du type spécifié
        """
        return {
            k: float(v.weight)
            for b in self.blocks
            for k, v in b.components.items()
            if isinstance(v, componentClass)
        }

    @property
    def losses(self):
        """
        Retourne un dictionnaire des pertes de tous les composants.

        Returns:
            dict: {nom_composant: pertes} en W
        """
        return {k: float(v.losses) for b in self.blocks for k, v in b.components.items()}

    def get_losses(self, componentClass):
        """
        Filtre les pertes par type de composant.

        Args:
            componentClass: Classe de composant à filtrer (Inductor, Capacitor, etc.)

        Returns:
            dict: {nom_composant: pertes} pour les composants du type spécifié
        """
        return {
            k: float(v.losses)
            for b in self.blocks
            for k, v in b.components.items()
            if isinstance(v, componentClass)
        }

    @property
    def xCells(self):
        """
        Retourne la liste des blocs correspondant à des cellules de commutation (Xcell).

        Returns:
            list: Liste des BlockSolution pour les cellules de commutation
        """
        return [b for b in self.blocks if isinstance(b.ddrivers, XcellDDrivers)]

    @property
    def capacitors(self):
        """
        Retourne la liste de tous les condensateurs conçus.

        Returns:
            list: Liste des objets Capacitor
        """
        return self.get_components(Capacitor)

    @property
    def inductors(self):
        """
        Retourne la liste de toutes les inductances conçues.

        Returns:
            list: Liste des objets Inductor
        """
        return self.get_components(Inductor)

    def all_components(self):
        """
        Retourne un dictionnaire de tous les composants conçus dans la chaîne.

        Returns:
            dict: {nom_composant: objet_composant} pour tous les composants
        """
        all_comps = {}
        for b in self.blocks:
            all_comps.update(b.components)
        return all_comps

    def get_components(self, componentClass):
        """
        Méthode générique pour récupérer des composants par type.

        Args:
            componentClass: Classe de composant à récupérer

        Returns:
            list: Liste des objets du type spécifié
        """
        return [
            v for b in self.blocks for v in b.components.values() if isinstance(v, componentClass)
        ]

    def filter_losses(self):
        """
        Calcule la somme des pertes de tous les composants sauf les cellules de commutation (SwCellMx).

        Returns:
            float: Pertes totales en W (excluant les pertes de commutation)
        """
        return sum(
            [
                float(v.losses)
                for b in self.blocks
                for v in b.components.values()
                if not (isinstance(v, SwCellMx))
            ]
        )

    def ind_designers(self):
        """
        Retourne la liste des blocs correspondant à des concepteurs d'inductances.

        Returns:
            list: Liste des BlockSolution pour les inductances
        """
        return [b for b in self.blocks if isinstance(b.ddrivers, InductorDDrivers)]

    def cap_designers(self):
        """
        Retourne la liste des blocs correspondant à des concepteurs de condensateurs.

        Returns:
            list: Liste des BlockSolution pour les condensateurs
        """
        return [b for b in self.blocks if isinstance(b.ddrivers, CapacitorDDrivers)]

    def make_chain(self):
        """
        Recrée la liste des designers à partir des informations stockées dans blocks.

        Returns:
            list: Liste des objets designer instanciés
        """
        designers = []
        for block in self.blocks:
            # Pour LStarDesigner, il faut recréer les attributs spécifiques
            if block.cls.__name__ == "LStarDesigner":
                # Trouver le XCellDesigner correspondant
                xcell_block = None
                for b in self.blocks:
                    if b.cls.__name__ == "XCellDesigner":
                        xcell_block = b
                        break

                if xcell_block:
                    # Calculer kVstar et kFstar à partir du XCellDesigner
                    from .designers.xcell_designer import kV_kF_star
                    kVstar, kFstar, _, _ = kV_kF_star(
                        xcell_block.ddrivers.nS,
                        xcell_block.ddrivers.nP,
                        1
                    )

                    designer = block.cls(
                        block.ddrivers,
                        xcell_block.ddrivers.nP,
                        kFstar,
                        kVstar
                    )
                else:
                    designer = block.cls(block.ddrivers, 1, 1.0, 1.0)
            else:
                designer = block.cls(block.ddrivers, block.side)

            designers.append(designer)
        return designers

    def print_sol(self):
        """print solution with rich library for better display in terminal"""
        from .utils.solution_printer import print_solution
        print_solution(self)
