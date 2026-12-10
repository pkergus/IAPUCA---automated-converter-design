import json
from pathlib import Path
from typing import List, Annotated, Any
from pydantic import BaseModel, Field, BeforeValidator
from .base import MetaData

module_path = Path(__file__).parent

# --- Capacitor DATABASE Management ----------------------------------------------------
capaDbPath = module_path / Path("datas/capacitor_database.json")


def getCapa(techno: Any):
    """method to get capa from json configuration"""
    if isinstance(techno, dict) and "id" in techno:
        return capaDb.capas[techno["id"] - 1]
    elif isinstance(techno, CapaItem):
        return techno
    else:
        raise ValueError(f"techno: {techno} not recognized")


class CapaItem(BaseModel):
    id: int
    ref: str
    rootC: float = Field(exclude=True)
    rootVnom: float = Field(exclude=True)
    rootIrms: float = Field(exclude=True)
    rootVol: float = Field(exclude=True)
    rootMass: float | str = Field(exclude=True)
    rootESR: float | str = Field(exclude=True)
    rootRth: float | str = Field(exclude=True)
    source: str = Field(exclude=True)


Capa = Annotated[CapaItem, BeforeValidator(getCapa)]


class CapasDbSchema(BaseModel):
    metadata: MetaData
    capas: List[CapaItem]


with open(capaDbPath, "r", encoding="utf-8") as f:
    raw_data = json.load(f)

capaDb = CapasDbSchema(**raw_data)
