import json
from pathlib import Path
from typing import List, Annotated, Any
from pydantic import BaseModel, Field, BeforeValidator
from .base import MetaData

module_path = Path(__file__).parent

coreDbPath = module_path / Path("datas/core_database.json")


def getCore(core_props: Any):
    """method to get capa from json configuration"""
    if isinstance(core_props, dict) and "id" in core_props:
        return coreDb.cores[core_props["id"] - 1]
    elif isinstance(core_props, CoreItem):
        return core_props
    else:
        raise ValueError(f"core_props: {core_props} not recognized")


class CoreItem(BaseModel, frozen=True):
    id: int
    url: str = Field(exclude=True)
    ref: str
    muR: float = Field(exclude=True)
    Bsat: float = Field(exclude=True)
    K: float = Field(exclude=True)
    alpha: float = Field(exclude=True)
    beta: float = Field(exclude=True)
    rho: float = Field(exclude=True)
    tetaMagMax: float = Field(exclude=True)
    k_mag: float = Field(exclude=True)
    mu_a: float = Field(exclude=True)
    mu_i: float = Field(exclude=True)
    Hsat: float = Field(exclude=True)
    Bp_25: float = Field(exclude=True)
    Bp_100: float = Field(exclude=True)
    cfs_Pcore: tuple[float, ...] = Field(exclude=True)

    def __str__(self):
        return f"{self.ref} Bsat={self.Bsat} µr={self.muR} id={self.id}"


Core = Annotated[CoreItem, BeforeValidator(getCore)]


class CoreDbSchema(BaseModel):
    metadata: MetaData
    cores: List[CoreItem]

    def get(self, ref: str) -> CoreItem:
        for c in self.cores:
            if ref.lower() in c.ref.lower():
                return c
        raise ValueError(f"{ref} not known in coreDb")


with open(coreDbPath, "r", encoding="utf-8") as f:
    raw_data = json.load(f)

coreDb = CoreDbSchema(**raw_data)


class Winding(BaseModel, frozen=True):
    id: int
    mat: str
    rho: float
    sigma: float
    th_cu: float
    tetaMax: float


# COPPER_WINDING = Winding(material="copper", rho=8900, sigma=59.6e6)
COPPER_WINDING = Winding(id=1, mat="Copper", sigma=59.6e6, rho=8935, th_cu=0.00393, tetaMax=100)
