"""File helpers of the dc_converter_design package."""

from pathlib import Path
import json


def load_json_from_module(file_path):
    """
    Load a JSON file of the package databases.

    Args:
        file_path (str or Path): absolute path, or path relative to the
            databases/datas folder of the package

    Returns:
        dict: content of the JSON file

    Raises:
        FileNotFoundError: the file does not exist
        json.JSONDecodeError: the file is not valid JSON
    """
    if isinstance(file_path, str):
        file_path = Path(file_path)

    # relative path: in the databases/datas folder of the package
    if not file_path.is_absolute():
        module_dir = Path(__file__).parent.parent
        file_path = module_dir / Path("databases") / Path("datas") / file_path

    if not file_path.exists():
        raise FileNotFoundError(f"File {file_path} not found.")

    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)
