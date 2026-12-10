from dataclasses import dataclass, field
from ..databases.capa_db import capaDb
from ..design_drivers import CapacitorDDrivers


@dataclass
class Capacitor:
    weight: float
    losses: float
    esr: float
    value: float
    name: str
    techno_id: str
    kP: float
    kS: float
    _inputs: dict = field(default_factory=dict, repr=False)

    def __str__(self):
        # Format values with appropriate SI units and limited significant figures
        weight_str = f"{self.weight:.3g} kg"
        losses_str = f"{self.losses:.3g} W"
        esr_str = f"{self.esr:.3g} Ω"
        value_str = f"{self.value:.3g} F"

        return (
            f"Capacitor '{self.name}' (techno_id: {self.techno_id})\n"
            f"  Value: {value_str}\n"
            f"  Weight: {weight_str}\n"
            f"  Losses: {losses_str}\n"
            f"  ESR: {esr_str}\n"
            f"  Scaling factors - kP: {self.kP:.3g}, kS: {self.kS:.3g}"
        )


def design_capacitor(
    name: str, C: float, vNom: float, iRMS: float, design_drivers: CapacitorDDrivers
):
    """Capacitor obtained by scaling a root capacitor (paper, Section II-D).

    kS = vNom / Vr root capacitors in series and kP = max(kS * C / Cr, iRMS / Ir)
    in parallel, both real-valued: enough for the capacitance and for the RMS
    current, as in the PLECS C-scripts. The capacitor then has a mass
    kS * kP * mr, an ESR (kS / kP) * esr_r, and losses ESR * iRMS^2.

    Args:
        name: name of the component
        C: required capacitance (F), returned as the value of the component
        vNom: maximum voltage (V)
        iRMS: RMS current (A)
        design_drivers: technology of the root capacitor (design_drivers.techno)
    """
    inputs = locals()
    # print(f"{name=}, {C=} {vNom=} {iRMS=}")
    techno = design_drivers.techno
    # coefficient of series & paralel scaling
    kS = vNom / techno.rootVnom
    kPi = iRMS / techno.rootIrms
    kPc = C / (techno.rootC / kS)
    # number of root capacitors in parallel: enough for both the capacitance and
    # the RMS current, as in the PLECS C-scripts (kP = max(kPi, kPc))
    kP = max(kPi, kPc)
    # losses from the actual RMS current (not the rating of the bank, kP * rootIrms)
    iRMS_actual = iRMS
    # value of the component = required capacitance, as simulated in PLECS (the
    # bank, kP / kS * rootC, is larger when the current sets kP; it only gives the
    # mass, volume, ESR and thermal resistance below)
    C_required = C
    # scaling of parameters
    C = kP / kS * techno.rootC  # capacitance of the bank
    vNom = kS * techno.rootVnom
    iRMS = kP * techno.rootIrms  # current rating of the bank
    vol = kP * kS * techno.rootVol
    mass = kP * kS * techno.rootMass
    esr = kS / kP * techno.rootESR
    rth = 1 / kP / kS * techno.rootRth

    losses = esr * iRMS_actual**2

    return Capacitor(
        weight=mass,
        losses=losses,
        esr=esr,
        value=C_required,
        name=name,
        techno_id=techno.id,
        kP=kP,
        kS=kS,
        _inputs=inputs,
    )
