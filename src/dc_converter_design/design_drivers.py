"""
Design drivers of the blocks: the parameters set by the user or optimized.
"""

from pydantic import BaseModel, ConfigDict
from .databases.core_db import Core, Winding, coreDb, COPPER_WINDING
from .databases.capa_db import Capa, capaDb
from .databases.switch_db import IgbtModel, DiodeModel


import itertools


class InductorDDrivers(BaseModel):
    name: str
    DeltaIN: float
    Btarget: float
    jTarget: float
    Kw: float
    core_props: Core
    winding_props: Winding
    # FIXME: should be ENUM to fix limitations ?
    model: str

    def __str__(self):
        return f"{self.name}\nΔI={self.DeltaIN:.3g}\nB={self.Btarget:.3g}\nJ={self.jTarget:.3g}\nKw={self.Kw:.3g}"

    def __eq__(self, other):
        if not isinstance(other, InductorDDrivers):
            return NotImplemented
        # we compare all attributes
        return vars(self) == vars(other)

    def __hash__(self):
        # we make hashable the object which can be used
        return hash(tuple(vars(self).values()))


class CapacitorDDrivers(BaseModel):
    name: str
    DeltaVN: float
    techno: Capa

    def __str__(self):
        return f"{self.name}\nΔV={self.DeltaVN}\n{self.techno.ref}"


class XcellDDrivers(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    name: str
    nS: int
    nP: int
    fSw: float
    kDesignV: float
    cFly: CapacitorDDrivers
    igbt: IgbtModel
    diode: DiodeModel

    def __str__(self):
        return f"{self.name}\nnS={self.nS}\nnP={self.nP}\nfSw={self.fSw:.3g}"

    @property
    def vRatingSC(self) -> float:
        return min(self.igbt.vMax, self.diode.vMax)


class SourceOpPoint(BaseModel):
    name: str
    v: float
    i: float

    def __str__(self):
        return f"{self.name}\nv:{self.v}\ni:{self.i}"


class DDriversFactory:
    """class which generate new name for each designdriver type"""

    def __init__(self):

        self.ind_counter = itertools.count(1)
        self.capa_counter = itertools.count(1)
        self.default_DeltaVN = 0.1
        self.default_DeltaIN = 0.1
        self.default_bTargetN = 0.5
        self.default_jTarget = 5.0
        self.default_Kw = 0.5
        self.default_model = "doughnut"  # or cvx
        self.default_core_props = coreDb.cores[0]
        self.default_croot = capaDb.capas[0]

    def capacitor(self):
        return CapacitorDDrivers(
            name="C" + str(next(self.capa_counter)),
            DeltaVN=self.default_DeltaVN,
            techno=self.default_croot,
        )

    def inductor(self):
        return InductorDDrivers(
            name="L" + str(next(self.ind_counter)),
            DeltaIN=self.default_DeltaIN,
            Btarget=self.default_bTargetN * self.default_core_props.Bsat,
            jTarget=self.default_jTarget,
            Kw=self.default_Kw,
            core_props=self.default_core_props,
            winding_props=COPPER_WINDING,
            model=self.default_model,
        )

    def xcell(self):
        return XcellDDrivers(
            name="xCell",
            nS=2,
            nP=2,
            fSw=3e3,
            kDesignV=0.8,
            igbt=IgbtModel("1700V 0800A 5SND_0800M170100_IGBT.json"),
            diode=DiodeModel("1700V 0800A 5SND_0800M170100_Diode.json"),
            cFly=CapacitorDDrivers(name="cFly", DeltaVN=0.1, techno=self.default_croot),
        )

    def hvsource(self):
        return SourceOpPoint(name="HV", v=1500, i=0.0)

    def lvsource(self):
        return SourceOpPoint(name="LV", v=400, i=300)


DD_TYPE_MAP = {
    "InductorDDrivers": InductorDDrivers,
    "CapacitorDDrivers": CapacitorDDrivers,
    "XcellDDrivers": XcellDDrivers,
    "SourceOpPoint": SourceOpPoint,
}
