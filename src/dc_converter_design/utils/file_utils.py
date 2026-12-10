"""Utilitaires pour la gestion des fichiers dans le module dc_converter_design."""

from pathlib import Path
import json


def load_json_from_module(file_path):
    """
    Charge un fichier JSON depuis le module dc_converter_design.

    Args:
        file_path (str or Path): Chemin relatif ou absolu vers le fichier JSON.

    Returns:
        dict: Données JSON chargées.

    Raises:
        FileNotFoundError: Si le fichier n'existe pas.
        json.JSONDecodeError: Si le fichier n'est pas un JSON valide.
    """
    # Convertir en Path si nécessaire
    if isinstance(file_path, str):
        file_path = Path(file_path)

    # Si le chemin est relatif, le résoudre par rapport au module
    if not file_path.is_absolute():
        module_dir = Path(__file__).parent.parent
        file_path = module_dir / Path("databases") / Path("datas") / file_path

    # Vérifier que le fichier existe
    if not file_path.exists():
        raise FileNotFoundError(f"Le fichier {file_path} n'existe pas.")

    # Charger le JSON
    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)
