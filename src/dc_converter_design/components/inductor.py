from math import pi, sqrt
from dataclasses import dataclass, field
from ..design_drivers import InductorDDrivers


@dataclass
class Inductor:
    name: str
    value: float  # Henry
    lossesC: float  # Watts
    lossesW: float  # Watts
    weightC: float  # kg
    weightW: float  # kg
    AwAc: float  # m^4
    core_id: int
    winding_id: int
    esr: float  # Ohms

    def __str__(self):
        return (
            f"Inductor '{self.name}'\n"
            f"  Value: {self.value:.3g}H\n"
            f"  Core losses: {self.lossesC:.3g}W\n"
            f"  Winding losses: {self.lossesW:.3g}W\n"
            f"  Core weight: {self.weightC:.3g}kg\n"
            f"  Winding weight: {self.weightW:.3g}kg\n"
            f"  AwAc: {self.AwAc:.3g}m⁴\n"
            f"  Core ID: {self.core_id}\n"
            f"  Winding ID: {self.winding_id}\n"
            f"  ESR: {self.esr:.3g}Ω"
        )

    @property
    def losses(self):
        return self.lossesC + self.lossesW

    @property
    def weight(self):
        return self.weightC + self.weightW


def design_inductor(
    name: str,
    L: float,
    iLdc: float,
    iLacLF: float,
    iLacHF: float,
    fHF: float,
    dd: InductorDDrivers,
) -> Inductor:
    """design an Inductor based on AwAc rules and doughnuts form factor
    Args:
        name (str)    :  inductance name
        L (float)     :  inductance value in Henry
        iLdc          :  dc current value
        iLacLF        :  amplitude of sinusoidal value
        iLacHF        :  amplitude (NOT pkpk) of high frequency
        fHF           :  high frequency [Hz]
        Btarget       :  maximum induction [T]
        jTarget       :  current density [A/mm^2]
        Kw            :  winding factor
        core_props    :  core properties (from coreDb)
        winding_props :  wining properties

    return an namedtuple inductor with the following fields
        "name"       :  name
        "value"      :  inductor value in Henry
        "lossesC"    :  core losses
        "lossesW"    :  winding losses
        "weightC"    :  core weight
        "weightW"    :  winding weight
        "AwAc"       :  Aw X Ac Area product
        "core_id"    :  of the coreDb
        "winding_id" :  of winding materials
        "esr"        :  equivalent serial resistance based on winding losses only
    """
    inputs = locals()
    iLpeak = iLdc + iLacLF + iLacHF
    Btarget = dd.Btarget
    if Btarget > dd.core_props.Bsat:
        raise ValueError(f"Btarget {Btarget} > {
                         dd.core_props.Bsat} for {dd.core_props.ref}")
    # iLdc is continuous, iLacLF is sinus, iLacHF is a assumed to be a triangle
    # for a triangle the rms is amplitude / sqrt(3)
    iLrms = (iLdc**2 + iLacLF**2 / 2 + iLacHF**2 / 3) ** (0.5)
    AwAc = L * iLpeak * iLrms / (dd.jTarget*1e6) / Btarget / dd.Kw
    # TODO: Design recheck Bac
    Bac = iLacHF * Btarget / iLpeak
    # area ratio as in the PLECS C-scripts: Aw/Ac = beta / 2, i.e. the loss-balanced
    # ratio beta/2 * (core loss density / winding loss density) for equal densities
    # (the loss-balanced ratio collapses to 0 for a small AC flux, giving huge cores)
    Aw_Ac = dd.core_props.beta / 2
    # Shape : "interleaved doughnuts"
    Aw = sqrt(AwAc * Aw_Ac)  # Winding area
    Ac = sqrt(AwAc / Aw_Ac)  # Core area

    diamW = sqrt(Aw * 4 / pi)  # Winding diameter
    diamC = sqrt(Ac * 4 / pi)  # Core diameter

    lW = pi * (diamW + diamC)  # Winding length
    lC = pi * (diamW + diamC)  # Core length

    volW = lW * Aw * dd.Kw  # Winding volume (effective)
    volC = lC * Ac  # Core volume

    Sw = lW * pi * diamW  # Winding exchange surface
    Sc = lC * pi * diamC  # Core exchange surface

    weightW = volW * dd.winding_props.rho  # Weight of conductor
    weightC = volC * dd.core_props.rho  # Weight of core

    # Resistance = lW / (Sw * COPPER_CONDDUCTIVITY)
    # lossesW = Resistance * (Sw * jTarget) ** 2
    lossesW = volW * (dd.jTarget*1e6)**2 / dd.winding_props.sigma
    lossesC = volC * dd.core_props.K * fHF**dd.core_props.alpha * Bac**dd.core_props.beta

    # R*Ieff^2 = joules losses  --> R = losses / (Ieff^2)
    esr = lossesW / (iLrms**2)

    return Inductor(
        name=name,
        value=L,
        weightW=weightW,
        weightC=weightC,
        lossesC=lossesC,
        lossesW=lossesW,
        AwAc=AwAc,
        core_id=dd.core_props.id,
        winding_id=1,
        esr=esr,
    )
