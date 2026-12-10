from pathlib import Path
from typing import Annotated
from pydantic import PlainSerializer, BeforeValidator
import xarray as xr
import numpy as np
import json
from ..utils.file_utils import load_json_from_module


def all_switches(sw_type):
    all_swtype_files = []
    directory = Path(__file__).parent / "datas"
    for file in directory.glob('*.json'):
        with open(file, "r") as f:
            datas = json.load(f)
            value = datas.get('metadata', {}).get('class', '')
            if sw_type in value.lower():
                all_swtype_files.append(file)


def all_igbts():
    """ return a list of igbt files"""
    return all_switches('igbt')


def all_diodes():
    """ return a list of igbt files"""
    return all_switches('diode')


class Switch:
    def __init__(self, json_file):
        data = self.load_json_data(json_file)
        self._init_file = json_file
        self._data = data
        self._datasets = self.create_xarray_datasets(data)

    def __str__(self):
        return f"{self.type}:{self.vendor}/{self.partnumber} {self.vMax}V - {self.iMax}A"

    @property
    def type(self):
        return self._data["metadata"]["class"]

    @property
    def partnumber(self):
        return self._data["metadata"]["partnumber"]

    @property
    def vendor(self):
        return self._data["metadata"]["vendor"]

    @property
    def tjMax(self):
        return min(
            [
                self._datasets[curve].temperature.max().values
                for curve in ["turn_on_loss", "turn_off_loss", "conduction_loss"]
            ]
        )

    @property
    def vMax(self):
        return float(
            min(
                [
                    abs(self._datasets[curve].voltage).max().values
                    for curve in ["turn_on_loss", "turn_off_loss"]
                ]
            )
        )

    @property
    def iMax(self):
        return float(
            min(
                [
                    abs(self._datasets[curve].current).max().values
                    for curve in ["turn_on_loss", "turn_off_loss"]
                ]
            )
        )

    @property
    def rThDc(self):
        return float(self._datasets["thermal_model"].r_values.sum())

    def __repr__(self):
        return f'Switch("{self._init_file}")'

    def eOn(self, i, v, tj):
        return (
            self._datasets["turn_on_loss"]
            .interp(
                current=i,
                voltage=v,
                temperature=tj,
                kwargs={"fill_value": "extrapolate"},
            )
            .energy.values
        )

    def eOff(self, i, v, tj):
        return (
            self._datasets["turn_off_loss"]
            .interp(
                current=i,
                voltage=v,
                temperature=tj,
                kwargs={"fill_value": "extrapolate"},
            )
            .energy.values
        )

    def vDrop(self, i, tj):
        return (
            self._datasets["conduction_loss"]
            .interp(current=i, temperature=tj, kwargs={"fill_value": "extrapolate"})
            .voltage_drop.values
        )

    @staticmethod
    def load_json_data(json_file) -> dict:
        """Load JSON data from file."""
        return load_json_from_module(json_file)

    @staticmethod
    def create_xarray_datasets(data: dict):
        """Create xarray datasets from the JSON data."""
        datasets = {}

        # Create dataset for turn-on loss
        if "turn_on_loss" in data:
            ton_data = data["turn_on_loss"]
            datasets["turn_on_loss"] = xr.Dataset(
                {
                    "energy": (
                        ["temperature", "voltage", "current"],
                        np.array(ton_data["energy"]),
                    ),
                },
                coords={
                    "temperature": ton_data["temperature"],
                    "voltage": ton_data["voltage"],
                    "current": ton_data["current"],
                },
                attrs=ton_data["attrs"],
            )

        # Create dataset for turn-off loss
        if "turn_off_loss" in data:
            toff_data = data["turn_off_loss"]
            datasets["turn_off_loss"] = xr.Dataset(
                {
                    "energy": (
                        ["temperature", "voltage", "current"],
                        np.array(toff_data["energy"]),
                    ),
                },
                coords={
                    "temperature": toff_data["temperature"],
                    "voltage": toff_data["voltage"],
                    "current": toff_data["current"],
                },
                attrs=toff_data["attrs"],
            )

        # Create dataset for conduction loss
        if "conduction_loss" in data:
            cond_data = data["conduction_loss"]
            datasets["conduction_loss"] = xr.Dataset(
                {
                    "voltage_drop": (
                        ["temperature", "current"],
                        np.array(cond_data["voltage_drop"]),
                    ),
                },
                coords={
                    "temperature": cond_data["temperature"],
                    "current": cond_data["current"],
                },
                attrs=cond_data["attrs"],
            )

        # Create dataset for thermal model
        if "thermal_model" in data:
            thermal_data = data["thermal_model"]
            datasets["thermal_model"] = xr.Dataset(
                {
                    "r_values": (["element"], thermal_data["r_values"]),
                    "tau_values": (["element"], thermal_data["tau_values"]),
                },
                coords={"element": range(len(thermal_data["r_values"]))},
                attrs=thermal_data["attrs"],
            )

        return datasets


class Igbt(Switch):
    def __init__(self, json_file):
        super().__init__(json_file)
        if self.type.lower() != "igbt":
            raise ValueError(f"this file {json_file} is of class {
                             self.type} and we wait for igbt")

    def __repr__(self):
        return f'Igbt("{self._init_file}")'


def get_init_file(switch):
    return switch._init_file


def retrieve_Igbt(v):
    if isinstance(v, str):
        return Igbt(v)
    else:
        return v


def retrieve_Diode(v):
    if isinstance(v, str):
        return Diode(v)
    else:
        return v


IgbtModel = Annotated[
    Igbt,
    PlainSerializer(get_init_file, return_type=str),
    BeforeValidator(retrieve_Igbt),
]


class Diode(Switch):
    def __init__(self, json_file):
        super().__init__(json_file)
        if self.type.lower() != "diode":
            raise ValueError(f"this file {json_file} is of class {
                             self.type} and we wait for diode")

    def __repr__(self):
        return f'Diode("{self._init_file}")'


DiodeModel = Annotated[
    Diode,
    PlainSerializer(get_init_file, return_type=str),
    BeforeValidator(retrieve_Diode),
]
