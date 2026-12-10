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
    """Inductor sized with the area-product method (paper, Section II-C).

    The area product follows from the peak and RMS currents, eq. (6):
        Aw * Ac = L * I_pk * I_rms / (jT * BT * Kw),
    and is split between winding and core with the ratio Aw / Ac = beta / 2 (beta:
    Steinmetz exponent of the core material), as in the PLECS C-scripts: this is
    the ratio minimizing the area product when the core and winding loss
    densities are equal. The geometry is a pair of interleaved "doughnuts"; the
    winding losses are rho_w * jT^2 per unit volume of copper, the core losses
    K * f^alpha * Bac^beta per unit volume of core, and the ESR follows from the
    winding losses and I_rms.

    Args:
        name: name of the component
        L: inductance (H)
        iLdc: DC current (A)
        iLacLF: amplitude of the low-frequency (sinusoidal) current (A)
        iLacHF: amplitude (half the peak-to-peak value) of the triangular HF ripple (A)
        fHF: frequency of the HF ripple (Hz)
        dd: design drivers: Btarget (T), jTarget (A/mm2), Kw, core and winding materials

    Returns:
        Inductor: value, core and winding losses and masses, area product, ESR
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
