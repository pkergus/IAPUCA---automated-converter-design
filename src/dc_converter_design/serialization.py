"""
Serialization utilities for converter_chain to/from JSON.
Uses registry pattern to handle designer types and Pydantic ddrivers.
"""

import importlib
import json
from pathlib import Path
from typing import Any

from .designers.base import Designer
from .designers.capacitor_designers import CDesigner
from .designers.inductor_designers import LDesigner, LStarDesigner
from .designers.xcell_designer import XCellDesigner
from .designers.source_designers import HvSourceDesigner, LvSourceDesigner


def serialize_designer(designer: Designer) -> dict[str, Any]:
    """Serialize a single designer to a dictionary.

    Args:
        designer: Instance of a Designer subclass (HvSourceDesigner, LvSourceDesigner,
                 LDesigner, LStarDesigner, CDesigner, XCellDesigner)

    Returns:
        dict with type, side, ddrivers (as dict), and any extra fields
    """
    result: dict[str, Any] = {
        "type": type(designer).__name__,
        "side": designer.side.name,
        "ddrivers": designer.ddrivers.model_dump(),
    }

    # Add type info to ddrivers for easier deserialization
    ddrivers_type = type(designer.ddrivers).__name__
    result["ddrivers"]["__type__"] = ddrivers_type

    # Add extra fields for LStarDesigner
    if type(designer).__name__ == "LStarDesigner":
        result["__nP__"] = designer.nP
        result["__kFstar__"] = designer.kFstar
        result["__kVstar__"] = designer.kVstar

    return result


def deserialize_designer(data: dict[str, Any]) -> Designer:
    """Deserialize a dictionary to a designer instance.

    Args:
        data: Dict from serialize_designer() containing type, side, ddrivers

    Returns:
        Instance of the appropriate Designer subclass
    """
    designer_type = data["type"]
    designer_side_str = data["side"]

    # Extract ddrivers data early
    ddrivers_data = data["ddrivers"]

    # Reconstruct side enum
    from .designers.base import DesignerSide

    designer_side = DesignerSide[designer_side_str]

    # Import the appropriate ddrivers class
    from .design_drivers import InductorDDrivers, CapacitorDDrivers, XcellDDrivers, SourceOpPoint

    # Determine ddrivers type from the data
    ddrivers_type = ddrivers_data.get("__type__", None)
    if ddrivers_type is None:
        raise ValueError(f"__type__ {ddrivers_type} not recognized in config")
    else:
        # Use explicit type if available
        type_map = {
            "InductorDDrivers": InductorDDrivers,
            "CapacitorDDrivers": CapacitorDDrivers,
            "XcellDDrivers": XcellDDrivers,
            "SourceOpPoint": SourceOpPoint,
        }
        ddrivers_class = type_map[ddrivers_type]

    ddrivers = ddrivers_class(**ddrivers_data)

    # TODO: try to use dict of class ?
    match designer_type:
        case "LStarDesigner":
            # LStarDesigner has special constructor
            extra_nP = data["__nP__"]
            extra_kFstar = data["__kFstar__"]
            extra_kVstar = data["__kVstar__"]
            designer = LStarDesigner(
                ddrivers, extra_nP, extra_kFstar, extra_kVstar)
        case "XCellDesigner":
            designer = XCellDesigner(ddrivers)
        case "CDesigner":
            designer = CDesigner(ddrivers, designer_side)
        case "LDesigner":
            designer = LDesigner(ddrivers, designer_side)
        case "LvSourceDesigner":
            designer = LvSourceDesigner(ddrivers, designer_side)
        case "HvSourceDesigner":
            designer = HvSourceDesigner(ddrivers, designer_side)
        case _:
            raise ValueError(f"{designer_type} not listed")

    return designer


def serialize_converter_chain(converter_chain: list[Designer]) -> dict[str, list[dict[str, Any]]]:
    """Serialize a converter chain to a dictionary.

    Args:
        converter_chain: List of Designer instances

    Returns:
        Dict with 'converter_chain' key containing list of serialized designers
    """
    return {
        "converter_chain": [serialize_designer(d) for d in converter_chain],
    }


def deserialize_converter_chain(data: dict[str, list[dict[str, Any]]]) -> list[Designer]:
    """Deserialize a dictionary to a converter chain.

    Args:
        data: Dict from serialize_converter_chain() containing list of serialized designers

    Returns:
        List of Designer instances
    """
    return [deserialize_designer(d) for d in data["converter_chain"]]


def save_chain_to_json(converter_chain: list[Designer], filepath: str | Path) -> None:
    """Serialize converter chain and save to JSON file.

    Args:
        converter_chain: List of Designer instances
        filepath: Path to save JSON file
    """
    data = serialize_converter_chain(converter_chain)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def load_chain_from_json(filepath: str | Path) -> list[Designer]:
    """Load converter chain from JSON file.

    Args:
        filepath: Path to JSON file

    Returns:
        List of Designer instances
    """
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    return deserialize_converter_chain(data)
