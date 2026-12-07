import base64
from pathlib import Path
from typing import Dict, Optional

import esdl.esdl_handler

from mesido.esdl.common import Asset


class _ESDLInputException(Exception):
    pass


class BaseESDLParser:
    def __init__(self):
        self._global_properties: Dict[str, Dict] = {
            "carriers": dict(),
        }
        self._assets: Dict[str, Asset] = dict()
        self._energy_system_handler: esdl.esdl_handler.EnergySystemHandler = (
            esdl.esdl_handler.EnergySystemHandler()
        )
        self._energy_system: Optional[esdl.EnergySystem] = None
        self._esdl_string: Optional[str] = None
        self._esdl_path: Optional[Path] = None
        self._measures: Dict[str, Asset] = dict()
        self._measure_group_info: Dict[str, list[str]] = dict()

    def _load_esdl_model(self) -> None:
        """
        This function should be implemented by the child. The function doesn't return anything but
        should set the _esdl_model property.
        """
        raise NotImplementedError

    def read_esdl(self) -> None:
        self._load_esdl_model()

        for x in self._energy_system.energySystemInformation.carriers.carrier.items:
            if isinstance(x, esdl.esdl.HeatCommodity):
                temperature = x.supplyTemperature if x.supplyTemperature else x.returnTemperature
                assert temperature > 0.0
                self._global_properties["carriers"][x.id] = dict(
                    name=x.name,
                    id=x.id,
                    temperature=temperature,
                    type="milp",
                )
            elif isinstance(x, esdl.esdl.ElectricityCommodity):
                self._global_properties["carriers"][x.id] = dict(
                    name=x.name,
                    voltage=x.voltage,
                    id=x.id,
                    type="electricity",
                )
            elif isinstance(x, esdl.esdl.GasCommodity):
                self._global_properties["carriers"][x.id] = dict(
                    name=x.name,
                    pressure=x.pressure,
                    id=x.id,
                    type="gas",
                )
            elif isinstance(x, esdl.esdl.CompoundCarrier):
                if isinstance(x.carrier.items[0], esdl.HeatCommodity):
                    source_types = []
                    temperatures_options = []
                    for carrier in x.carrier.items:
                        supply_temperature = carrier.supplyTemperature
                        return_temperature = carrier.returnTemperature

                        if supply_temperature > 0.0:
                            source_types.append("supply")
                            temperatures_options.append(supply_temperature)
                        else:
                            source_types.append("return")
                            temperatures_options.append(return_temperature)

                    if len(set(source_types)) != 1:
                        raise ValueError(
                            f"Carrier '{x.name}' is a {esdl.CompoundCarrier} and includes both "
                            f"warm and cold temperature options across carrier options. Use only "
                            f"warm or only cold {esdl.HeatCommodity} as carrier options in carrier"
                            f"'{x.name}'."
                        )

                    self._global_properties["carriers"][x.id] = dict(
                        name=x.name,
                        id=x.id,
                        carriers=x.carrier,
                        temperature=max(temperatures_options),
                        temperature_options=temperatures_options,
                    )
                else:
                    raise TypeError(
                        f"Carrier '{x.name}' is a {esdl.CompoundCarrier} containing a commodity "
                        f"other than {esdl.HeatCommodity}. Currently, {esdl.CompoundCarrier} is "
                        f"supported only when it contains {esdl.HeatCommodity}."
                    )

        # Component ids are unique, but we require component names to be unique as well.
        component_names = set()

        # Check if the ESDL has asset measures
        try:
            asset_measures = list(self._energy_system.measures.eAllContents())
        except AttributeError:
            asset_measures = None

        # Check if the ESDL has asset templates
        # Currently the use of templates are allowed on a temporary basis, and
        # the templates are stored in the measures variable
        try:
            asset_templates = list(self._energy_system.templates.eAllContents())
        except AttributeError:
            asset_templates = None

        # loop through assets
        for el in self._energy_system.eAllContents():
            # If asset measures exist, collect that in a different dictionary, to be used later in
            # esdl_mixin to update that information
            if (asset_measures is not None and el in asset_measures) or (
                asset_templates is not None and el in asset_templates
            ):
                if isinstance(el, esdl.MeasureGroup):
                    self._measure_group_info[el.id] = {
                        "name": el.name,
                        "containt_measure_ids": [kk.id for kk in el.measure],
                    }

                if isinstance(el, esdl.Measure) or isinstance(el, esdl.AssetTemplate):
                    asset_type = el.__class__.__name__
                    # Note that e.g. el.__dict__['length'] does not work to get the length of a
                    # pipe.
                    # We therefore built this dict ourselves using 'dir' and 'getattr'
                    attributes = {k: getattr(el, k) for k in dir(el)}
                    self._measures[el.id] = Asset(
                        asset_type=asset_type,
                        id=el.id,
                        name=el.name,
                        in_ports=None,
                        out_ports=None,
                        attributes=attributes,
                        global_properties=self._global_properties,
                    )
            else:
                if isinstance(el, esdl.Asset):
                    if hasattr(el, "name") and el.name:
                        el_name = el.name
                        el_id = el.id
                    else:
                        el_name = el_id = el.id

                    if "." in el_id:
                        # Dots indicate hierarchy, so would be very confusing
                        raise ValueError(f"Dots in component id not supported: '{el_id}'")

                    if el_id in component_names:
                        raise Exception(f"Asset ids have to be unique: '{el_id}' already exists")
                    else:
                        component_names.add(el_id)

                    # For some reason `esdl_element.assetType` is `None`, so use the class name
                    asset_type = el.__class__.__name__

                    # Every asset should at least have a port to be connected to another asset
                    # Valid exception: assets that are building measures, which are not connected to
                    # other assets, but are used to modify the properties of other assets.
                    if isinstance(el.eContainer(), esdl.Measure) and isinstance(
                        el.eContainer().eContainer().eContainer(), esdl.Building
                    ):
                        continue
                    assert len(el.port) >= 1

                    in_ports = None
                    out_ports = None
                    for port in el.port:
                        if isinstance(port, esdl.InPort):
                            if in_ports is None:
                                in_ports = [port]
                            else:
                                in_ports.append(port)
                        elif isinstance(port, esdl.OutPort) and port.name != "EmissionPort":
                            # TODO: need to check if we can have a clearer identifier to the
                            # emissionport such that it is not considered as a connecting port.
                            if out_ports is None:
                                out_ports = [port]
                            else:
                                out_ports.append(port)
                        else:
                            _ESDLInputException(
                                f"The port for {el_name} is neither an IN or OUT port"
                            )

                    # Note that e.g. el.__dict__['length'] does not work to get the length of a
                    # pipe.
                    # We therefore built this dict ourselves using 'dir' and 'getattr'
                    attributes = {k: getattr(el, k) for k in dir(el)}
                    self._assets[el.id] = Asset(
                        asset_type,
                        el.id,
                        el_name,
                        in_ports,
                        out_ports,
                        attributes,
                        self._global_properties,
                    )

    def get_assets(self) -> Dict[str, Asset]:
        return self._assets

    def get_carrier_properties(self) -> Dict:
        return self._global_properties["carriers"]

    def get_esh(self) -> esdl.esdl_handler.EnergySystemHandler:
        return self._energy_system_handler

    def get_measures(self) -> Dict[str, Asset]:
        return self._measures

    def get_measure_group_info(self) -> Dict[str, list[str]]:
        return self._measure_group_info


class ESDLStringParser(BaseESDLParser):
    def __init__(self, **kwargs):
        super().__init__()
        try:
            esdl_string = kwargs.get("esdl_string")
        except KeyError:
            raise _ESDLInputException(
                "Expected an ESDL string when parsing the system from a "
                "string, but none provided"
            )
        if isinstance(esdl_string, bytes):
            self._esdl_string = base64.b64decode(esdl_string).decode("utf-8")
        else:
            self._esdl_string = esdl_string

    def _load_esdl_model(self) -> None:
        self._energy_system = self._energy_system_handler.load_from_string(self._esdl_string)


class ESDLFileParser(BaseESDLParser):
    def __init__(self, **kwargs):
        super().__init__()
        try:
            esdl_path = kwargs.get("esdl_path")
        except KeyError:
            raise _ESDLInputException(
                "Expected an ESDL path when parsing the system from a file but none provided"
            )
        self._esdl_path = esdl_path

    def _load_esdl_model(self) -> None:
        self._energy_system = self._energy_system_handler.load_file(str(self._esdl_path))
