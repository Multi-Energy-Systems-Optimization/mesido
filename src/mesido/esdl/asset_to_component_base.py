import json
import logging
import math
import os
import sys
from enum import IntEnum
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, Type, Union

import CoolProp as cP

import esdl
from esdl import TimeUnitEnum, UnitEnum

from mesido.esdl._exceptions import _RetryLaterException
from mesido.esdl.common import Asset
from mesido.esdl.esdl_additional_vars_mixin import get_asset_contraints
from mesido.network_common import NetworkSettings
from mesido.pipe_class import TRACE_TO_SINGLE_PIPE_COST_FACTOR
from mesido.potential_errors import MesidoAssetIssueType, get_potential_errors
from mesido.pycml import Model as _Model

from pyecore.ecore import EEnumLiteral

logger = logging.getLogger("mesido")

# Define locally to avoid circular import with workflows.utils.error_types
NO_POTENTIAL_ERRORS_CHECK = "no_potential_errors"

MODIFIERS = Dict[str, Union[str, int, float, dict]]

HEAT_STORAGE_M3_WATER_PER_DEGREE_CELSIUS = 4200 * 988
WATTHOUR_TO_JOULE = 3600

MULTI_ENUM_NAME_TO_FACTOR = {
    esdl.MultiplierEnum.ATTO: 1e-18,
    esdl.MultiplierEnum.FEMTO: 1e-15,
    esdl.MultiplierEnum.PICO: 1e-12,
    esdl.MultiplierEnum.NANO: 1e-9,
    esdl.MultiplierEnum.MICRO: 1e-6,
    esdl.MultiplierEnum.MILLI: 1e-3,
    esdl.MultiplierEnum.CENTI: 1e-2,
    esdl.MultiplierEnum.DECI: 1e-1,
    esdl.MultiplierEnum.NONE: 1e0,
    esdl.MultiplierEnum.DEKA: 1e1,
    esdl.MultiplierEnum.HECTO: 1e2,
    esdl.MultiplierEnum.KILO: 1e3,
    esdl.MultiplierEnum.MEGA: 1e6,
    esdl.MultiplierEnum.GIGA: 1e9,
    esdl.MultiplierEnum.TERA: 1e12,
    esdl.MultiplierEnum.TERRA: 1e12,
    esdl.MultiplierEnum.PETA: 1e15,
    esdl.MultiplierEnum.EXA: 1e18,
}


def get_internal_energy(asset_name: str, carrier: esdl.Carrier) -> float:
    # The default of 20°C is also used in the head_loss_class. Thus, when updating ensure it
    # is also updated in the head_loss_class.
    temperature = 20.0

    if isinstance(carrier, esdl.HeatCommodity):
        internal_energy = cP.CoolProp.PropsSI(
            "U",
            "T",
            273.15 + temperature,
            "P",
            1.0 * 1.0e5,  # TODO: default 1 bar pressure should be set for the carrier
            "WATER",
        )
    elif NetworkSettings.NETWORK_TYPE_GAS in carrier.name:
        internal_energy = cP.CoolProp.PropsSI(
            "U",
            "T",
            273.15 + temperature,
            "P",
            carrier.pressure * 1.0e5,
            NetworkSettings.NETWORK_COMPOSITION_GAS,
        )
    elif NetworkSettings.NETWORK_TYPE_HYDROGEN in carrier.name:
        internal_energy = cP.CoolProp.PropsSI(
            "U",
            "T",
            273.15 + temperature,
            "P",
            carrier.pressure * 1.0e5,
            str(NetworkSettings.NETWORK_TYPE_HYDROGEN).upper(),
        )
    else:
        logger.warning(
            f"Neither gas/hydrogen/heat was used in the carrier " f"name of pipe {asset_name}."
        )
        # TODO: resolve heating value (default value below) vs internal energy values (above)
        internal_energy = 46.0e6  # natural gas at about 1 bar [J/kg] heating value
    return internal_energy  # [J/kg]


def get_energy_content(asset_name: str, carrier: esdl.Carrier) -> float:
    # Return the heating value
    # If carrier is None, then we return heating value of Groningen gas
    energy_content_j_kg = 0.0  # [J/kg]
    density_kg_m3 = (
        get_density(asset_name, carrier, temperature_degrees_celsius=20.0, pressure_pa=1.0e5)
        / 1000.0
    )

    # The input attribute `carrier` is `None` for assets whose commodity of interest
    # (e.g., heat_source_gas) does not have an associated carrier.
    # In such cases, we fall back to returning the gas energy content at the specified
    # pressure and temperature.
    cond_gas = False
    try:
        cond_gas = str(NetworkSettings.NETWORK_TYPE_GAS).upper() in str(carrier.name).upper()
    except AttributeError:
        cond_gas = carrier is None

    if cond_gas:
        # Groningen gas: 31,68 MJ/Nm3 LCV
        energy_content_j_kg = 31.68 * 10.0**6 / density_kg_m3  # LCV / lower heating value
    elif str(NetworkSettings.NETWORK_TYPE_HYDROGEN).upper() in str(carrier.name).upper():
        # This value can be lower / higher heating value depending on the case
        # Currently the lower heating value is used below (120.0 MJ/kg)
        energy_content_j_kg = 120.0 * 10.0**6 / density_kg_m3
    else:
        raise logger.error(
            f"Neither gas/hydrogen was used in the carrier at asset named {asset_name}."
        )
    return energy_content_j_kg


def get_density(
    asset_name: str,
    carrier: esdl.Carrier,
    temperature_degrees_celsius: float = 20.0,
    pressure_pa=None,
) -> float:
    # TODO: gas carrier temperature still needs to be resolved.
    # The default for temperature_degrees_celsius=20.0, this should be the same as the value (20°C)
    # used in the head_loss_class for the calculation of the friction factor
    # (linked to _kinematic_viscosity). Thus, when updating the default value of
    # temperature_degrees_celsius ensure it is also updated in the head_loss_class.

    # The input attribute `carrier` is `None` for assets whose commodity of interest
    # (e.g., heat_source_gas) does not have an associated carrier.
    # In such cases, we fall back to returning the gas density at the specified
    # pressure and temperature.
    if carrier is None:
        logger.warning(
            f"Neither gas/hydrogen/heat was specified at asset named {asset_name}. "
            "Gas properties will be used."
        )
        density = cP.CoolProp.PropsSI(
            "D",
            "T",
            273.15 + temperature_degrees_celsius,
            "P",
            pressure_pa,
            NetworkSettings.NETWORK_COMPOSITION_GAS,
        )
        return density * 1.0e3  # to convert from kg/m3 to g/m3

    if pressure_pa is None:
        if isinstance(carrier, esdl.HeatCommodity):
            pressure_pa = 16.0e5  # 16bar is expected to be the upper limit in networks
        else:
            pressure_pa = carrier.pressure * 1.0e5  # convert bar to Pa
    elif pressure_pa < 0.0:
        raise logger.error("The pressure should be > 0.0 to calculate density")

    if isinstance(carrier, esdl.HeatCommodity):
        density = cP.CoolProp.PropsSI(
            "D",
            "T",
            273.15 + temperature_degrees_celsius,
            "P",
            pressure_pa,
            "INCOMP::Water",
        )
        return density  # kg/m3
    elif NetworkSettings.NETWORK_TYPE_GAS in carrier.name:
        # TODO: A bug has been identified here. Ideally, this elif condition should use a
        #  case‑insensitive comparison to detect the commodity name:
        #  str(NetworkSettings.NETWORK_TYPE_GAS).upper() in str(carrier.name).upper().
        #  However, updating the condition causes the unit test
        #  `test_gas_network_pipe_split_head_loss` in `test_head_loss.py` to fail.
        #  The reason is that in the test ESDL, the commodity name is defined as "gas",
        #  whereas NetworkSettings.NETWORK_TYPE_GAS returns "Gas". With a case‑insensitive
        #  comparison, this elif condition no longer matches, causing the code to use the
        #  default density from the else branch (6.2). That value makes the test pass.
        #  This indicates a potential underlying bug in the head‑loss calculation logic.
        density = cP.CoolProp.PropsSI(
            "D",
            "T",
            273.15 + temperature_degrees_celsius,
            "P",
            pressure_pa,
            NetworkSettings.NETWORK_COMPOSITION_GAS,
        )
    elif NetworkSettings.NETWORK_TYPE_HYDROGEN in carrier.name:
        density = cP.CoolProp.PropsSI(
            "D",
            "T",
            273.15 + temperature_degrees_celsius,
            "P",
            pressure_pa,
            str(NetworkSettings.NETWORK_TYPE_HYDROGEN).upper(),
        )
    else:
        logger.warning(
            f"Neither gas/hydrogen/heat was specified in the carrier at asset named {asset_name}. "
            "Gas properties will be used."
        )
        density = 6.2  # natural gas at about 8 bar

    return density * 1.0e3  # to convert from kg/m3 to g/m3


class _AssetToComponentBase:
    # A map of PipeDiameterEnum to edr asset name in _edr_pipes.json
    STEEL_S1_PIPE_EDR_ASSETS = {
        esdl.PipeDiameterEnum.DN20: "Steel-S1-DN-20",
        esdl.PipeDiameterEnum.DN25: "Steel-S1-DN-25",
        esdl.PipeDiameterEnum.DN32: "Steel-S1-DN-32",
        esdl.PipeDiameterEnum.DN40: "Steel-S1-DN-40",
        esdl.PipeDiameterEnum.DN50: "Steel-S1-DN-50",
        esdl.PipeDiameterEnum.DN65: "Steel-S1-DN-65",
        esdl.PipeDiameterEnum.DN80: "Steel-S1-DN-80",
        esdl.PipeDiameterEnum.DN100: "Steel-S1-DN-100",
        esdl.PipeDiameterEnum.DN125: "Steel-S1-DN-125",
        esdl.PipeDiameterEnum.DN150: "Steel-S1-DN-150",
        esdl.PipeDiameterEnum.DN200: "Steel-S1-DN-200",
        esdl.PipeDiameterEnum.DN250: "Steel-S1-DN-250",
        esdl.PipeDiameterEnum.DN300: "Steel-S1-DN-300",
        esdl.PipeDiameterEnum.DN350: "Steel-S1-DN-350",
        esdl.PipeDiameterEnum.DN400: "Steel-S1-DN-400",
        esdl.PipeDiameterEnum.DN450: "Steel-S1-DN-450",
        esdl.PipeDiameterEnum.DN500: "Steel-S1-DN-500",
        esdl.PipeDiameterEnum.DN600: "Steel-S1-DN-600",
        esdl.PipeDiameterEnum.DN700: "Steel-S1-DN-700",
        esdl.PipeDiameterEnum.DN800: "Steel-S1-DN-800",
        esdl.PipeDiameterEnum.DN900: "Steel-S1-DN-900",
        esdl.PipeDiameterEnum.DN1000: "Steel-S1-DN-1000",
        esdl.PipeDiameterEnum.DN1100: "Steel-S1-DN-1100",
        esdl.PipeDiameterEnum.DN1200: "Steel-S1-DN-1200",
    }
    # A map of the esdl assets to the asset types in pycml
    # NOTE: the dictionary below is populated in an alphabetical order
    component_map = {
        "Airco": "airco",
        "ATES": "ates",
        "Battery": "electricity_storage",
        "Bus": "electricity_node",
        "CheckValve": "check_valve",
        "Compressor": "compressor",
        "CoolingDemand": "cold_demand",
        # CHP currently uses the generic heat-and-electricity co-generation model.
        "CHP": "co_generation",
        "ElectricBoiler": "heat_source_elec",
        "ElectricityCable": "electricity_cable",
        "ElectricityDemand": "electricity_demand",
        "ElectricityProducer": "electricity_source",
        "Electrolyzer": "electrolyzer",
        "Export": "export",
        "GasConversion": "gas_substation",
        "GasDemand": "gas_demand",
        "GasHeater": "heat_source_gas",
        "GasProducer": "gas_source",
        "GasStorage": "gas_tank_storage",
        "GenericConversion": "generic_conversion",
        "GenericConsumer": "heat_demand",
        "GenericProducer": "heat_source",
        "GeothermalSource": "heat_source",
        "HeatExchange": "heat_exchanger",
        "HConnection": "hconnection",
        "HeatingDemand": "heat_demand",
        "HeatProducer": "heat_source",
        "HeatPump": "heat_pump",
        "HeatStorage": "heat_buffer",
        "Import": "import",
        "Joint": "node",
        "Losses": "heat_demand",
        "Pipe": "pipe",
        "Pump": "pump",
        "PressureReducingValve": "gas_substation",
        "PVInstallation": "electricity_source",
        "ResidualHeatSource": "heat_source",
        "Sensor": "skip",
        "Transformer": "transformer",
        "Valve": "control_valve",
        "WindPark": "electricity_source",
        "WindTurbine": "electricity_source",
    }

    # Dictionary mapping asset types to cost attribute requirements
    # Values: "required", "optional"
    # Cost attributes not included in the dictionary as treated as "not supported"
    # when checking for potential errors in ASSET_COST_INFORMATION
    ASSET_COST_REQUIREMENTS = {
        "heat_pump": {
            "investmentCosts": "required",
            "installationCosts": "required",
            "variableOperationalCosts": "required",
            "fixedMaintenanceCosts": "optional",
            "fixedOperationalCosts": "optional",
        },
        "electricity_import": {
            "investmentCosts": "optional",
            "installationCosts": "optional",
            "variableOperationalCosts": "optional",
            "fixedMaintenanceCosts": "optional",
            "fixedOperationalCosts": "optional",
        },
        "heat_source": {  # Includes GeothermalSource, ResidualHeatSource, HeatProducer,
            # GasHeater, ElectricBoiler
            "investmentCosts": "required",
            "installationCosts": "required",
            "variableOperationalCosts": "required",
            "fixedMaintenanceCosts": "optional",
            "fixedOperationalCosts": "optional",
        },
        "heat_demand": {
            "investmentCosts": "optional",
            "installationCosts": "optional",
            "fixedMaintenanceCosts": "optional",
        },
        "heat_buffer": {  # Surface Tank Storage
            "investmentCosts": "required",
            "installationCosts": "required",
            "fixedMaintenanceCosts": "optional",
            "fixedOperationalCosts": "optional",
        },
        "ates": {  # HT-ATES (high)
            "investmentCosts": "required",
            "installationCosts": "required",
            "variableOperationalCosts": "required",
            "fixedMaintenanceCosts": "optional",
            "fixedOperationalCosts": "optional",
        },
        "pipe": {
            "investmentCosts": "optional",
        },
        "heat_exchanger": {
            "investmentCosts": "required",
            "installationCosts": "required",
            "fixedMaintenanceCosts": "optional",
            "fixedOperationalCosts": "optional",
        },
        "gas_demand": {
            "variableOperationalCosts": "required",
        },
        "gas_tank_storage": {
            "fixedOperationalCosts": "required",
        },
        "electrolyzer": {
            "investmentCosts": "required",
            "fixedOperationalCosts": "required",
        },
    }

    # NOTE: the dictionary below is populated in an alphabetical order
    COST_VALIDATION_COMPONENT_TO_ASSET_TYPE = {
        "Airco": "heat_pump",
        "ATES": "ates",
        "CoolingDemand": "heat_demand",
        "CHP": "heat_source",
        "Electrolyzer": "electrolyzer",
        "ElectricBoiler": "heat_source",
        "Import": "electricity_import",
        "ElectricityProducer": "electricity_source",
        "GasDemand": "gas_demand",
        "GasHeater": "heat_source",
        "GasStorage": "gas_tank_storage",
        "GenericProducer": "heat_source",
        "GeothermalSource": "heat_source",
        "HeatExchange": "heat_exchanger",
        "HeatingDemand": "heat_demand",
        "HeatPump": "heat_pump",
        "HeatProducer": "heat_source",
        "HeatStorage": "heat_buffer",
        "Pipe": "pipe",
        "ResidualHeatSource": "heat_source",
    }

    COST_ATTRIBUTE_TO_STRING = {
        "investmentCosts": "investment costs",
        "installationCosts": "installation costs",
        "variableOperationalCosts": "variable operational costs",
        "fixedMaintenanceCosts": "fixed maintenance costs",
        "fixedOperationalCosts": "fixed operational costs",
    }

    primary_port_name_convention = "primary"
    secondary_port_name_convention = "secondary"

    __power_keys = ["power", "maxDischargeRate", "maxChargeRate", "capacity"]

    _error_type_check: Optional[str]

    def __init__(self, **kwargs) -> None:
        """
        In this init we initialize some dicts and we load the edr pipes.

        Args:
            **kwargs: Additional keyword arguments, including 'error_type_check'
                     for controlling cost validation behavior.
        """
        self._port_to_q_nominal = {}
        self._port_to_q_max = {}
        self._port_to_i_nominal = {}
        self._port_to_i_max = {}
        self._port_to_esdl_component_type = {}

        # Store error type check setting for cost validation
        self._error_type_check = kwargs.get("error_type_check", None)

        self._edr_pipes = json.load(
            open(os.path.join(Path(__file__).parent, "_edr_pipes.json"), "r")
        )
        # The default gas pipe database is based on the ASA pipe catalogue schedule standard (std).
        self._gas_pipes = json.load(
            open(os.path.join(Path(__file__).parent, "_gas_pipe_database.json"), "r")
        )

    def convert(self, asset: Asset) -> Tuple[Type[_Model], MODIFIERS]:
        """
        Converts an asset to a PyCML Heat component type and its modifiers.

        With more descriptive variable names the return type would be:
            Tuple[pycml_heat_component_type, Dict[component_attribute, new_attribute_value]]
        """

        dispatch_method_name = f"convert_{self.component_map[asset.asset_type]}"
        return getattr(self, dispatch_method_name)(asset)

    def port_asset_type_connections(self, asset: Asset):
        """
        Here we populate a map between ports and asset types that we need before we can convert
        the individual assets. This is because for the parsing of some assets we need to know if
        they are connected to a certain type of asset, like a is disconnectable depending on which
        asset type it is connected.

        Parameters
        ----------
        asset : Asset pipe object with its properties from ESDL

        Returns
        -------
        None
        """
        ports = []
        if asset.in_ports is not None:
            ports.extend(asset.in_ports)
        if asset.out_ports is not None:
            ports.extend(asset.out_ports)

        for port in ports:
            self._port_to_esdl_component_type[port] = asset.asset_type

    def _get_pipe_max_size_input(
        self,
        asset: Asset,
        esdl_version: Optional[str],
    ) -> EEnumLiteral:
        """
        This function gets the upper limit for the pipe DN. Either from the asset attribute input
        DN size or from the PipeDiameterConstraint, depending on what is applicable.
        Args:
            asset: mesido common asset with all attributes
            esdl_version: The version of the ESDL model
        """
        # Backward compatibility:
        # PipeDiameterConstraint vs pipe diameter attribute, as the value to be used for the
        # maximum size of the pipe. We check the esdl version to determine which attribute to use
        # for the maximum size of the pipe.
        # While the front end is being updated to accommodate easy use of PipeDiameterConstraint:
        # - If the esdl version caters for PipeDiameterConstraint:
        #   - check if a constraint exists, then use it.
        #   - if the constraint does not exist then use the diameter specific in the asset attribute
        # - If PipeDiameterConstraint does not

        # "v2602" contains the items needed for the ranged constraint implementation in MESIDO
        if esdl_version is not None and esdl_version >= "v2602":
            pipe_constraint, qty_pipe_constraint = get_asset_contraints(
                self, asset, esdl.PipeDiameterConstraint
            )

            if qty_pipe_constraint > 1:
                logger.error(
                    f"More than 1 pipe diameter constraint has been specified to "
                    f"pipe named {asset.name}, currenlty only the 1st constraint is being used"
                )
                sys.exit(1)
            elif (
                qty_pipe_constraint == 0
                or pipe_constraint[0].maximum == esdl.PipeDiameterEnum.VALUE_SPECIFIED
            ):
                logger.warning(
                    "Expected a pipe diameter contraint (upper size limit) for pipe named "
                    f"{asset.name}, but none has been specified. Therefore, the pipe diameter "
                    "specified in the asset attribute is being used."
                )
                # Do not delete the code below. This will be enforced late, once the front end has
                # been updated for this

                # get_potential_errors().add_potential_issue(
                #     MesidoAssetIssueType.ASSET_UPPER_LIMIT,
                #     asset.id,
                #     f"Pipe named {asset.name}: The upper limit of the pipe size has to be
                # specified via a maximum value in a pipe diameter constraint."
                # )
                # Raise the potential error here if applicable, with feedback to user
                # Else a normal error exit might occur which will not give feedback to the user
                # potential_error_to_error(self._error_type_check)

                return asset.attributes["diameter"]
            else:
                logger.warning(
                    f"For pipe named {asset.name}, the pipe diameter constraint max value is "
                    "used for the pipe's diameter upper limit, instead of the pipe diameter "
                    "specified (if any) in the asset attribute."
                )
                return pipe_constraint[0].maximum
        else:
            return asset.attributes["diameter"]

    def _check_if_valid_pipe_diameter_exists(
        self,
        pipe_dn_size: EEnumLiteral,
        pipe_inner_diameter_attribute: Optional[float],
        material: esdl.esdl.MatterReference,
        asset: Asset,
    ) -> None:
        """Warn on conflicting pipe inputs and reject pipes without a usable diameter."""
        asset_type_and_name = f"Asset type: {asset.asset_type} named: {asset.name}"
        if pipe_dn_size.value > 0:
            if pipe_inner_diameter_attribute:
                logger.warning(
                    f"{asset_type_and_name}' has both 'innerDiameter' and 'diameter' specified. "
                    f"Diameter of {pipe_dn_size.name} will be used."
                )
            if material:
                logger.warning(
                    f"{asset_type_and_name}' has both 'material' and 'diameter' specified. "
                    f"Insulation properties of {pipe_dn_size.name}"
                    f" will be used."
                )
        elif not pipe_inner_diameter_attribute:
            if material:
                logger.error(
                    f"{asset_type_and_name}' has only 'material' specified, but no information "
                    f"on diameter."
                )
            else:
                logger.error(f"{asset_type_and_name}' has no DN size or innerDiameter specified.")
            sys.exit(1)

    def _pipe_get_diameter_and_insulation(
        self,
        asset: Asset,
        esdl_version: Optional[str],
    ) -> Tuple[float, list, list]:
        """
        There are multiple ways to specify pipe properties like inner-diameter and
        pipe/insulation material and thickness.  The user specified nominal diameter (DN size)
        takes precedence over potential user specified innerDiameter and material (while logging
        warnings when either of these two variables are specified in combination with the pipe DN)
        Parameters
        ----------
        asset : Asset pipe object with its properties from ESDL
        esdl_version : The version of the ESDL model

        Returns
        -------
        pipe inner diameter, thickness and conductivity of each insulation layer
        """

        edr_dn_size = None
        inner_diameter_attr = asset.attributes.get("innerDiameter", None)
        material = asset.attributes.get("material", None)
        if asset.attributes["state"] == esdl.AssetStateEnum.OPTIONAL:
            edr_dn_size = self._get_pipe_max_size_input(asset, esdl_version)
        elif asset.attributes["state"] == esdl.AssetStateEnum.ENABLED:
            edr_dn_size = asset.attributes["diameter"]
        else:
            exit(f"{asset.name}: asset state DISABLED is not supported yet")

        self._check_if_valid_pipe_diameter_exists(edr_dn_size, inner_diameter_attr, material, asset)

        # NaN means the default values will be used
        insulation_thicknesses = math.nan
        conductivies_insulation = math.nan

        if edr_dn_size and edr_dn_size.value > 0:
            # Get insulation and diameter properties from EDR asset
            edr_asset = self._edr_pipes[self.STEEL_S1_PIPE_EDR_ASSETS[edr_dn_size]]
            inner_diameter = edr_asset["inner_diameter"]
            insulation_thicknesses = edr_asset["insulation_thicknesses"]
            conductivies_insulation = edr_asset["conductivies_insulation"]
        else:
            assert asset.attributes["innerDiameter"]
            inner_diameter = asset.attributes["innerDiameter"]

            # Insulation properties
            material = asset.attributes["material"]

            if material is not None:
                if isinstance(material, esdl.esdl.MatterReference):
                    material = material.reference

                assert isinstance(material, esdl.esdl.CompoundMatter)
                components = material.component.items
                if components:
                    insulation_thicknesses = [x.layerWidth for x in components]
                    conductivies_insulation = [x.matter.thermalConductivity for x in components]

        return inner_diameter, insulation_thicknesses, conductivies_insulation

    def _gas_pipe_get_diameter_and_roughness(self, asset: Asset) -> Tuple[float, float]:
        """
        There are multiple ways to specify pipe properties like inner-diameter and
        pipe material and thickness.  The user specified nominal diameter (DN size)
        takes precedence over potential user specified innerDiameter (while logging
        warnings when either of these are specified in combination with the pipe DN).
        Similarly, for the wall roughness, the order of preference is; based on the
        DN size from the default database in this repo, the wall_roughness attribute
        from the ESDL asset or the default value.
        Parameters
        ----------
        asset : Asset pipe object with itss properties from ESDL

        Returns
        -------
        pipe inner diameter [m], wall roughness [m]
        """

        full_name = f"{asset.asset_type} '{asset.name}'"
        if asset.attributes["innerDiameter"] and asset.attributes["diameter"].value > 0:
            logger.warning(
                f"{full_name}' has both 'innerDiameter' and 'diameter' specified. "
                f"Diameter of {asset.attributes['diameter'].name} will be used."
            )

        edr_dn_size = None
        if asset.attributes["diameter"].value > 0:
            edr_dn_size = str(asset.attributes["diameter"].name)
        elif not asset.attributes["innerDiameter"]:
            logger.error(
                f"{full_name}' has no DN size or innerDiameter specified, default is set to DN200. "
            )
            edr_dn_size = "DN200"
            # TODO: ideally no default diameter size is set, test cases have to be updated for this
            #  to be removed.

        # NaN means the default values will be used
        wall_roughness = math.nan

        if edr_dn_size:
            # Get insulation and diameter properties from EDR asset with this size.
            edr_asset = self._gas_pipes[edr_dn_size]
            inner_diameter = float(edr_asset["inner_diameter"])
            wall_roughness = float(edr_asset["roughness"])
        else:
            assert asset.attributes["innerDiameter"]
            inner_diameter = asset.attributes["innerDiameter"]
            if asset.attributes["roughness"] > 0.0:
                wall_roughness = float(asset.attributes["roughness"])
            else:
                wall_roughness = 1.0e-4

        return inner_diameter, wall_roughness

    def _cable_get_resistance(self, asset: Asset) -> Tuple:
        """
        Determines the resistance in ohm/m defined by the inverse of the electrical conductivity
        in the cable's material properties. If no material is defined a default resistance of
        1e-6 ohm/m is used.

        Parameters
        ----------
        asset : Asset cable object with its properties from ESDL

        Returns
        -------
        resistance [ohm/m]
        """

        default_res = 1e-6
        material = asset.attributes["material"]
        el_conductivity = None
        if material:
            el_conductivity = material.electricalConductivity
        if not el_conductivity:
            logger.warning(
                f"Cable {asset.name} does not have a material with conductivity assigned,"
                f" using default resistance of {default_res} ohm/m"
            )
        res_ohm_per_m = 1 / el_conductivity if el_conductivity else default_res

        return res_ohm_per_m

    def _is_disconnectable_pipe(self, asset: Asset) -> bool:
        """
        This function checks if the pipe is connected to specific assets (e.g. source) and if so
        returns true. The true here means that we will later make a is_disconnected variable
        allowing for optionally disconnecting a pipe from the optimization meaning it will not have
        any flow, but also avoiding the need to compensate the milp losses for that pipe.

        Parameters
        ----------
        asset : The asset object of a pipe

        Returns
        -------
        A bool that specifies whether we should have a disconnectable variable for this
        pipe.
        """
        # TODO: this functionality combined with heat_loss_disconnected_pipe is not functioning as
        # intended anymore. When heat_loss_disconnected_pipe = True, then a pipe should be able to
        # be disconnected but still include head losses for a pipe (with v=0m/s in the pipe).
        # Currently if heat_loss_disconnected_pipe = True then a pipe cannot be disconnected
        # anymore. This was checked with PoC tutorial example while trying to use this
        # functionality on a pipe connected to a heating demand.
        assert asset.asset_type == "Pipe"
        if len(asset.in_ports) == 1 and len(asset.out_ports) == 1:
            connected_type_in = self._port_to_esdl_component_type.get(
                asset.in_ports[0].connectedTo[0], None
            )
            connected_type_out = self._port_to_esdl_component_type.get(
                asset.out_ports[0].connectedTo[0], None
            )
        else:
            raise RuntimeError("Pipe does not have 1 in port and 1 out port")
        # TODO: add other components which can be disabled and thus of which the pipes are allowed
        #  to be disabled: , "heat_exchanger", "heat_pump", "ates"
        types = {
            k
            for k, v in self.component_map.items()
            if v
            in {
                "heat_source",
                "heat_buffer",
                "ates",
                "heat_exchanger",
                "heat_pump",
                "cold_demand",
            }
        }

        if types.intersection({connected_type_in, connected_type_out}):
            return True
        elif connected_type_in is None or connected_type_out is None:
            raise _RetryLaterException(
                f"Could not determine if {asset.asset_type} '{asset.name}' "
                f"is a source or buffer pipe"
            )
        else:
            return False

    def _set_q_nominal(self, asset: Asset, q_nominal: float) -> None:
        """
        This function populates a dict with the nominal volumetric flow in m3/s for the ports of all
        pipes.

        Parameters
        ----------
        asset :
        q_nominal : float of the nominal flow through that pipe

        Returns
        -------
        None
        """
        try:
            self._port_to_q_nominal[asset.in_ports[0]] = q_nominal
        except TypeError:
            pass
        try:
            self._port_to_q_nominal[asset.out_ports[0]] = q_nominal
        except TypeError:
            pass

    def _set_q_max(self, asset: Asset, q_max: float) -> None:
        """
        This function populates a dict with the max volumetric flow in m3/s for the ports of all
        pipes.

        Parameters
        ----------
        asset : the asset
        q_max : float of the max flow through that pipe

        Returns
        -------
        None
        """
        try:
            self._port_to_q_max[asset.in_ports[0]] = q_max
        except TypeError:
            pass
        try:
            self._port_to_q_max[asset.out_ports[0]] = q_max
        except TypeError:
            pass

    def _set_electricity_current_nominal_and_max(
        self, asset: Asset, i_nominal: float, i_max: float
    ) -> None:
        """
        This function populates a dict with the electricity current nominals [A] for the ports of
        all electricity cables.

        Parameters
        ----------
        asset :
        i_nom : float of the electricity current nominal
        i_max : float of the electricity current max

        Returns
        -------
        None
        """
        try:
            self._port_to_i_nominal[asset.in_ports[0]] = i_nominal
            self._port_to_i_max[asset.in_ports[0]] = i_max
        except TypeError:
            pass
        try:
            self._port_to_i_nominal[asset.out_ports[0]] = i_nominal
            self._port_to_i_max[asset.out_ports[0]] = i_max
        except TypeError:
            pass

    def _get_connected_q_max(self, asset: Asset) -> float:
        if asset.in_ports is not None and asset.asset_type != "Electrolyzer":
            for port in asset.in_ports:
                convert_density_units = 1.0
                energy_reference_j_kg = 1.0
                if not isinstance(port.carrier, esdl.HeatCommodity):
                    convert_density_units = 1.0e3  # convert g/m3 to kg/m3 if needed
                    energy_reference_j_kg = get_energy_content(asset.name, port.carrier)
                else:
                    # heat_value / rho * minimum_dT => [J/m3K] / [kg/m3] * 1.0 [K] => [J/kg]
                    energy_reference_j_kg = HEAT_STORAGE_M3_WATER_PER_DEGREE_CELSIUS / 988.0

                connected_port = port.connectedTo[0]
                q_max = (
                    self._port_to_q_max.get(connected_port, None)
                    if self._port_to_q_max.get(connected_port, False)
                    else max([asset.attributes.get(key, -1) for key in self.__power_keys])
                    / (
                        # note rho -> gas/hydrogen g/m3, heat kg/m3
                        get_density(asset.name, port.carrier)
                        * energy_reference_j_kg
                        / convert_density_units
                    )
                )
                if q_max is not None:
                    self._set_q_max(asset, q_max)
                    return q_max
                else:
                    logger.error(
                        f"Tried to get the maximum flow for {asset.name}, however this was never "
                        f"set"
                    )
        elif asset.out_ports is not None:
            for port in asset.out_ports:
                convert_density_units = 1.0
                energy_reference_j_kg = 1.0
                if not isinstance(port.carrier, esdl.HeatCommodity):
                    convert_density_units = 1.0e3  # convert g/m3 to kg/m3 if needed
                    energy_reference_j_kg = get_energy_content(asset.name, port.carrier)
                else:
                    # heat_value / rho * minimum_dT => [J/m3K] / [kg/m3] * 1.0 [K] => [J/kg]
                    energy_reference_j_kg = HEAT_STORAGE_M3_WATER_PER_DEGREE_CELSIUS / 988.0

                connected_port = port.connectedTo[0]
                q_max = (
                    self._port_to_q_max.get(connected_port, None)
                    if self._port_to_q_max.get(connected_port, False)
                    else max([asset.attributes.get(key, -1) for key in self.__power_keys])
                    / (
                        # note rho -> gas/hydrogen g/m3, heat kg/m3
                        get_density(asset.name, port.carrier)
                        * energy_reference_j_kg
                        / convert_density_units
                    )
                )
                if q_max is not None:
                    self._set_q_max(asset, q_max)
                    return q_max
                else:
                    logger.error(
                        f"Tried to get the maximum flow for {asset.name}, however this was never "
                        f"set"
                    )
        else:
            logger.error(
                f"Tried to get the maximum flow for {asset.name}, however this was never set"
            )

    def _get_connected_i_nominal_and_max(self, asset: Asset) -> Tuple[float, float]:

        if (
            asset.in_ports is not None
            and asset.out_ports is not None
            and len(asset.in_ports) == 1
            and len(asset.out_ports) == 1
            and isinstance(asset.in_ports[0].carrier, esdl.ElectricityCommodity)
            and isinstance(asset.out_ports[0].carrier, esdl.ElectricityCommodity)
        ):  # Transformer
            connected_port = asset.out_ports[0].connectedTo[0]
            i_max_out = (
                self._port_to_i_max.get(connected_port, None)
                if self._port_to_i_max.get(connected_port, False)
                else max(
                    [
                        asset.attributes.get(key, -1) / connected_port.carrier.voltage
                        for key in self.__power_keys
                    ]
                )
            )
            i_nom_out = (
                self._port_to_i_nominal.get(connected_port, None)
                if self._port_to_i_nominal.get(connected_port, False)
                else max(
                    [
                        asset.attributes.get(key, -1) / connected_port.carrier.voltage / 2.0
                        for key in self.__power_keys
                    ]
                )
            )
            connected_port = asset.in_ports[0].connectedTo[0]
            i_max_in = (
                self._port_to_i_max.get(connected_port, None)
                if self._port_to_i_max.get(connected_port, False)
                else max(
                    [
                        asset.attributes.get(key, -1) / connected_port.carrier.voltage
                        for key in self.__power_keys
                    ]
                )
            )
            i_nom_in = (
                self._port_to_i_nominal.get(connected_port, None)
                if self._port_to_i_nominal.get(connected_port, False)
                else max(
                    [
                        asset.attributes.get(key, -1) / connected_port.carrier.voltage / 2.0
                        for key in self.__power_keys
                    ]
                )
            )
            if i_nom_in > 0.0 and i_nom_out > 0.0:
                self._port_to_i_nominal[asset.in_ports[0]] = i_nom_in
                self._port_to_i_max[asset.in_ports[0]] = i_max_in
                self._port_to_i_nominal[asset.out_ports[0]] = i_nom_out
                self._port_to_i_max[asset.out_ports[0]] = i_max_out
                return i_max_in, i_nom_in, i_max_out, i_nom_out
            else:
                raise logger.error(
                    f"Could not determine max and nominal current for {asset.asset_type}"
                    " '{asset.name}'"
                )

        elif asset.in_ports is None:
            connected_port = asset.out_ports[0].connectedTo[0]
            i_max = (
                self._port_to_i_max.get(connected_port, None)
                if self._port_to_i_max.get(connected_port, False)
                else max(
                    [
                        asset.attributes.get(key, -1) / connected_port.carrier.voltage
                        for key in self.__power_keys
                    ]
                )
            )
            i_nom = (
                self._port_to_i_nominal.get(connected_port, None)
                if self._port_to_i_nominal.get(connected_port, False)
                else max(
                    [
                        asset.attributes.get(key, -1) / connected_port.carrier.voltage / 2.0
                        for key in self.__power_keys
                    ]
                )
            )
            if i_max > 0.0:
                self._set_electricity_current_nominal_and_max(asset, i_max, i_nom)
                return i_max, i_nom
            else:
                raise logger.error(
                    f"Could not determine max and nominal current for {asset.asset_type}"
                    " '{asset.name}'"
                )
        elif (
            asset.out_ports is None
            or asset.asset_type == "Electrolyzer"
            or asset.asset_type == "ElectricBoiler"
            or asset.asset_type == "HeatPump"
            or asset.asset_type == "GeothermalSource"
            or asset.asset_type == "HeatStorage"
        ):
            for port in asset.in_ports:
                if isinstance(port.carrier, esdl.ElectricityCommodity):
                    connected_port = port.connectedTo[0]
                    i_max = (
                        self._port_to_i_max.get(connected_port, None)
                        if self._port_to_i_max.get(connected_port, False)
                        else max(
                            [
                                asset.attributes.get(key, -1) / connected_port.carrier.voltage
                                for key in self.__power_keys
                            ]
                        )
                    )
                    i_nom = (
                        self._port_to_i_nominal.get(connected_port, None)
                        if self._port_to_i_nominal.get(connected_port, False)
                        else max(
                            [
                                asset.attributes.get(key, -1) / connected_port.carrier.voltage / 2.0
                                for key in self.__power_keys
                            ]
                        )
                    )
                    if i_max > 0.0:
                        self._set_electricity_current_nominal_and_max(asset, i_max, i_nom)
                        return i_max, i_nom
                    else:
                        raise logger.error(
                            f"Could not determine max and nominal current for {asset.asset_type}"
                            f" '{asset.name}'"
                        )

    @staticmethod
    def _get_carrier_at_port(port) -> Any:
        """
        Return the carrier for a port. If it is a CompoundCarrier, return the
        HeatCommodity with the highest temperature.
        """
        carrier = port.carrier
        if isinstance(carrier, esdl.CompoundCarrier):
            if isinstance(carrier.carrier[0], esdl.HeatCommodity):
                carrier = max(
                    carrier.carrier,
                    key=lambda c: (
                        c.supplyTemperature if c.supplyTemperature else c.returnTemperature
                    ),
                )
            else:
                raise TypeError(
                    f"Port '{port.name}' has a {esdl.CompoundCarrier} containing a commodity "
                    f"other than {esdl.HeatCommodity}. Currently, {esdl.CompoundCarrier} is "
                    f"supported only when it contains {esdl.HeatCommodity}."
                )
        return carrier

    def _get_connected_q_nominal(self, asset: Asset) -> Union[float, Dict]:
        """
        This function returns the nominal volumetric flow in m3/s for an asset by checking the dict
        that has all q_nominal for the ports of all pipes. Since all ports must have at least one
        pipe connected to them, this allows us to find all needed nominals. Assets can either be
        connected to one or two hydraulic systems.

        Parameters
        ----------
        asset : Asset object used to check to which ports the asset is connected

        Returns
        -------
        Either the connected nominal flow [m3/s] if it is only connected to one hydraulic system,
        otherwise a dict with the flow nominals of both the primary and secondary side.
        """

        if (
            asset.in_ports is not None
            and asset.out_ports is not None
            and len(asset.in_ports) == 1
            and len(asset.out_ports) == 1
            and asset.in_ports[0].carrier.id != asset.out_ports[0].carrier.id
            and isinstance(asset.in_ports[0].carrier, esdl.GasCommodity)
            and isinstance(asset.out_ports[0].carrier, esdl.GasCommodity)
        ):  # Cater for gas substation
            connected_port = asset.in_ports[0].connectedTo[0]
            q_nominal_in = (
                self._port_to_q_nominal.get(connected_port, None)
                if self._port_to_q_nominal.get(connected_port, False)
                else 0.0
            )
            connected_port = asset.out_ports[0].connectedTo[0]
            q_nominal_out = (
                self._port_to_q_nominal.get(connected_port, None)
                if self._port_to_q_nominal.get(connected_port, False)
                else 0.0
            )

            if q_nominal_in > 0.0 and q_nominal_out > 0.0:
                self._port_to_q_nominal[asset.in_ports[0]] = q_nominal_in
                self._port_to_q_nominal[asset.out_ports[0]] = q_nominal_out
                return q_nominal_in, q_nominal_out
        elif (
            asset.in_ports is not None
            and asset.out_ports is not None
            and len(asset.in_ports) == 1
            and len(asset.out_ports) == 1
        ):
            for port in [*asset.in_ports, *asset.out_ports]:
                carrier = self._get_carrier_at_port(port)
                if isinstance(carrier, esdl.GasCommodity) or isinstance(
                    carrier, esdl.HeatCommodity
                ):
                    convert_density_units = 1.0
                    energy_reference_j_kg = 1.0
                    if not isinstance(carrier, esdl.HeatCommodity):
                        convert_density_units = 1.0e3  # convert g/m3 to kg/m3 if needed
                        energy_reference_j_kg = get_energy_content(asset.name, carrier)
                    else:
                        # heat_value / rho * minimum_dT => [J/m3K] / [kg/m3] * 1.0 [K] => [J/kg]
                        energy_reference_j_kg = HEAT_STORAGE_M3_WATER_PER_DEGREE_CELSIUS / 988.0

                    connected_port = port.connectedTo[0]
                    q_nominal = (
                        self._port_to_q_nominal.get(connected_port, None)
                        if self._port_to_q_nominal.get(connected_port, False)
                        else max([asset.attributes.get(key, -1) for key in self.__power_keys])
                        / (
                            # note rho -> gas/hydrogen g/m3, heat kg/m3
                            get_density(asset.name, carrier)
                            * energy_reference_j_kg
                            / convert_density_units
                        )
                    )
                    if q_nominal is not None:
                        self._set_q_nominal(asset, q_nominal)
                        return q_nominal
        elif asset.in_ports is not None and asset.out_ports is None and len(asset.in_ports) == 1:
            for port in asset.in_ports:
                carrier = self._get_carrier_at_port(port)
                if isinstance(carrier, esdl.GasCommodity) or isinstance(
                    carrier, esdl.HeatCommodity
                ):
                    convert_density_units = 1.0
                    energy_reference_j_kg = 1.0
                    if not isinstance(carrier, esdl.HeatCommodity):
                        convert_density_units = 1.0e3  # convert g/m3 to kg/m3 if needed
                        energy_reference_j_kg = get_energy_content(asset.name, carrier)
                    else:
                        # heat_value / rho * minimum_dT => [J/m3K] / [kg/m3] * 1.0 [K] => [J/kg]
                        energy_reference_j_kg = HEAT_STORAGE_M3_WATER_PER_DEGREE_CELSIUS / 988.0

                    connected_port = port.connectedTo[0]
                    q_nominal = (
                        self._port_to_q_nominal.get(connected_port, None)
                        if self._port_to_q_nominal.get(connected_port, False)
                        else max([asset.attributes.get(key, -1) for key in self.__power_keys])
                        / (
                            # note rho -> gas/hydrogen g/m3, heat kg/m3
                            get_density(asset.name, carrier)
                            * energy_reference_j_kg
                            / convert_density_units
                        )
                    )
                    if q_nominal is not None:
                        self._set_q_nominal(asset, q_nominal)
                        return q_nominal
        elif asset.out_ports is not None and asset.in_ports is None and len(asset.out_ports) == 1:
            for port in asset.out_ports:
                carrier = self._get_carrier_at_port(port)
                if isinstance(carrier, esdl.GasCommodity) or isinstance(
                    carrier, esdl.HeatCommodity
                ):
                    convert_density_units = 1.0
                    energy_reference_j_kg = 1.0
                    if not isinstance(carrier, esdl.HeatCommodity):
                        convert_density_units = 1.0e3  # convert g/m3 to kg/m3 if needed
                        energy_reference_j_kg = get_energy_content(asset.name, carrier)
                    else:
                        # heat_value / rho * minimum_dT => [J/m3K] / [kg/m3] * 1.0 [K] => [J/kg]
                        energy_reference_j_kg = HEAT_STORAGE_M3_WATER_PER_DEGREE_CELSIUS / 988.0

                    connected_port = port.connectedTo[0]
                    q_nominal = (
                        self._port_to_q_nominal.get(connected_port, None)
                        if self._port_to_q_nominal.get(connected_port, False)
                        else max([asset.attributes.get(key, -1) for key in self.__power_keys])
                        / (
                            # note rho -> gas/hydrogen g/m3, heat kg/m3
                            get_density(asset.name, carrier)
                            * energy_reference_j_kg
                            / convert_density_units
                        )
                    )
                    if q_nominal is not None:
                        self._set_q_nominal(asset, q_nominal)
                        return q_nominal
        elif (
            len(asset.in_ports) == 2 and len(asset.out_ports) == 1
        ):  # for gas_heat_source_gas or elec_heat_source_elec
            q_nominals = {}
            try:
                for port in asset.in_ports:
                    carrier = self._get_carrier_at_port(port)
                    connected_port = port.connectedTo[0]
                    if isinstance(carrier, esdl.GasCommodity) or isinstance(
                        carrier, esdl.HeatCommodity
                    ):
                        nominal_string = "Q_nominal"
                        convert_density_units = 1.0
                        energy_reference_j_kg = 1.0
                        if isinstance(carrier, esdl.GasCommodity):
                            nominal_string += "_gas"
                            convert_density_units = 1.0e3  # convert g/m3 to kg/m3 if needed
                            energy_reference_j_kg = get_energy_content(asset.name, carrier)
                        elif isinstance(carrier, esdl.HeatCommodity):
                            # heat_value / rho * minimum_dT => [J/m3K] / [kg/m3] * 1.0 [K] => [J/kg]
                            energy_reference_j_kg = HEAT_STORAGE_M3_WATER_PER_DEGREE_CELSIUS / 988.0

                        if isinstance(connected_port.energyasset, esdl.Joint):
                            q_nominal = (
                                self._port_to_q_nominal.get(connected_port, None)
                                if self._port_to_q_nominal.get(connected_port, False)
                                else max(
                                    [asset.attributes.get(key, -1) for key in self.__power_keys]
                                )
                                / (
                                    # note rho -> gas/hydrogen g/m3, heat kg/m3
                                    get_density(asset.name, carrier)
                                    * energy_reference_j_kg
                                    / convert_density_units
                                )
                            )
                            if q_nominal is not None:
                                q_nominals[nominal_string] = q_nominal
                                self._port_to_q_nominal[port] = q_nominals[nominal_string]
                        else:
                            q_nominals[nominal_string] = self._port_to_q_nominal[connected_port]
                            self._port_to_q_nominal[port] = q_nominals[nominal_string]
                if q_nominals is None:
                    logger.error(
                        f"{asset.name} should have at least gas or heat specified on "
                        f"one of the in ports"
                    )
                    exit(1)
            except KeyError:
                if isinstance(asset.out_ports[0].carrier, esdl.GasCommodity):
                    connected_port = asset.out_ports[0].connectedTo[0]
                    q_nominals["Q_nominal"] = (
                        self._port_to_q_nominal.get(connected_port, None)
                        if self._port_to_q_max.get(connected_port, False)
                        else max([asset.attributes.get(key, -1) for key in self.__power_keys])
                        / (
                            # note rho -> gas/hydrogen g/m3, heat kg/m3
                            get_density(asset.name, port.carrier)
                            * get_energy_content(asset.name, port.carrier)
                            / 1.0e3
                        )
                    )
                else:
                    logger.error(f"{asset.name} should have a heat carrier on out port")

            if q_nominals["Q_nominal"] is not None:
                self._port_to_q_nominal[asset.out_ports[0]] = q_nominals["Q_nominal"]
                return q_nominals
        elif len(asset.in_ports) >= 2 and len(asset.out_ports) == 2:
            q_nominals = {}
            for port in asset.in_ports:
                carrier = self._get_carrier_at_port(port)
                if isinstance(carrier, esdl.HeatCommodity):
                    out_port = None
                    for p2 in asset.out_ports:
                        if p2.name.lower().replace("out", "in") == port.name.lower():
                            out_port = p2
                    if not out_port:
                        logger.error(
                            f"Asset {asset.name} (id: {asset.id}) contains an inport "
                            f"with an HeatCommodity carrier, however there does not "
                            f"exist an outport with the same name where 'In' is replaced "
                            f"by 'Out'."
                        )
                        exit(1)
                    try:
                        connected_port = port.connectedTo[0]
                        q_nominal = self._port_to_q_nominal[connected_port]
                    except KeyError:
                        connected_port = out_port.connectedTo[0]
                        q_nominal = (
                            self._port_to_q_nominal.get(connected_port, None)
                            if self._port_to_q_max.get(connected_port, False)
                            else max([asset.attributes.get(key, -1) for key in self.__power_keys])
                            / (
                                # note rho -> gas/hydrogen g/m3, heat kg/m3
                                get_density(asset.name, carrier)
                                * (HEAT_STORAGE_M3_WATER_PER_DEGREE_CELSIUS / 988.0)
                            )
                        )
                    if q_nominal is not None:
                        self._port_to_q_nominal[port] = q_nominal
                        self._port_to_q_nominal[out_port] = q_nominal
                        if "sec" in port.name.lower():
                            q_nominals["Secondary"] = {"Q_nominal": q_nominal}
                        else:
                            q_nominals["Primary"] = {"Q_nominal": q_nominal}

            return q_nominals

    def _get_heat_pipe_cost_figure_modifiers(self, asset: Asset) -> Dict:
        """
        Resolve the cost figure modifiers for a single heat pipe.

        Note:
        Related pipes: Only 1 pipe should have cost information. If both have cost information,
        an error is raised only if the costs are different for the two related pipes (backwards
        esdl file compatibility). The related pipe's cost information is used if a pipe has no
        cost information.
        Unrelated pipes: Only the pipe's specified cost information is used.

        Parameters
        ----------
        asset : Asset. The heat pipe asset to resolve cost figures for.

        Returns
        -------
        Dict
            Cost figure (for supported costs only) modifiers dict for the pipe,
            sourced from either the pipe itself or its related pipe.
        """

        assert asset.asset_type == "Pipe" and isinstance(
            asset.in_ports[0].carrier, esdl.esdl.HeatCommodity
        ), f"{asset.name} must be a heat pipe (Pipe with HeatCommodity carrier)"

        related_pipe = asset.attributes.get("related", False)
        related_pipe_cost_modifiers = {}
        if related_pipe:
            related_asset = self.esdl_assets[related_pipe[0].id]
            related_cost_info = related_asset.attributes["costInformation"]
            if related_cost_info is not None:
                related_pipe_cost_modifiers["investment_cost_coefficient"] = (
                    self.get_investment_costs(related_asset, per_unit=UnitEnum.METRE)
                ) * TRACE_TO_SINGLE_PIPE_COST_FACTOR
                related_pipe_cost_modifiers["installation_cost"] = self.get_installation_costs(
                    related_asset
                )

        pipe_cost_modifiers = {}
        cost_info = asset.attributes["costInformation"]
        if cost_info is not None:
            pipe_cost_modifiers["investment_cost_coefficient"] = (
                self.get_investment_costs(asset, per_unit=UnitEnum.METRE)
            ) * TRACE_TO_SINGLE_PIPE_COST_FACTOR
            pipe_cost_modifiers["installation_cost"] = self.get_installation_costs(asset)

        if related_pipe_cost_modifiers and pipe_cost_modifiers:
            if related_pipe_cost_modifiers != pipe_cost_modifiers:
                logger.error(
                    f"{asset.name}: Both the pipe and its related pipe have cost information "
                    f"defined. Cost information must only be specified on the supply pipe."
                )
                sys.exit(1)
            else:
                # This is being allowed to cater for older esdl files
                logger.warning(
                    f"{asset.name}: Both the pipe and its related pipe have the cost information "
                    f"defined. Only the supply pipe should have a cost defined."
                )
                return pipe_cost_modifiers
        elif related_pipe_cost_modifiers:
            return related_pipe_cost_modifiers
        else:
            return pipe_cost_modifiers

    def _get_cost_figure_modifiers(self, asset: Asset) -> Dict:
        """
        This function takes in an asset and creates a dict with the relevant cost information of
        that asset which is used in the optimization. At this moment we have a four element cost
        structure with:
        InvestmentCost: Scales with asset size
        InstallationCost: Scales with the _aggregation count integer (cost for placement),
                            independent of the size of the individual aggregation counts
        FixedOperationalCost: Yearly operational cost that scales with asset size.
        VariableOperationalCost: Yearly operational cost that scales with asset use.

        Parameters
        ----------
        asset : Asset object to retrieve cost information from.

        Returns
        -------
        Dict with the mentioned cost elements
        """
        modifiers = {}

        is_asset_heat_pipe = (
            True
            if asset.asset_type == "Pipe"
            and isinstance(asset.in_ports[0].carrier, esdl.esdl.HeatCommodity)
            else False
        )

        if asset.attributes["costInformation"] is None and not is_asset_heat_pipe:
            RuntimeWarning(f"{asset.name} has no cost information specified")
            return modifiers

        if asset.asset_type == "HeatStorage":
            modifiers["variable_operational_cost_coefficient"] = self.get_variable_opex_costs(asset)
            modifiers["fixed_operational_cost_coefficient"] = self.get_fixed_opex_costs(asset)
            modifiers["investment_cost_coefficient"] = self.get_investment_costs(
                asset, per_unit=UnitEnum.JOULE
            )
            modifiers["installation_cost"] = self.get_installation_costs(asset)
        elif asset.asset_type == "Pipe":
            if is_asset_heat_pipe:
                modifiers = self._get_heat_pipe_cost_figure_modifiers(asset)
            else:
                modifiers["investment_cost_coefficient"] = self.get_investment_costs(
                    asset, per_unit=UnitEnum.METRE
                )
                modifiers["installation_cost"] = self.get_installation_costs(asset)
        elif asset.asset_type == "HeatingDemand":
            modifiers["investment_cost_coefficient"] = self.get_investment_costs(
                asset, per_unit=UnitEnum.WATT
            )
            modifiers["installation_cost"] = self.get_installation_costs(asset)
            modifiers["fixed_operational_cost_coefficient"] = self.get_fixed_opex_costs(asset)
        elif asset.asset_type == "GasDemand":
            modifiers["variable_operational_cost_coefficient"] = self.get_variable_opex_costs(asset)
        elif asset.asset_type == "GasProducer":
            modifiers["variable_operational_cost_coefficient"] = self.get_variable_opex_costs(asset)
        elif asset.asset_type == "Electrolyzer":
            modifiers["variable_operational_cost_coefficient"] = self.get_variable_opex_costs(asset)
            modifiers["fixed_operational_cost_coefficient"] = self.get_fixed_opex_costs(asset)
            modifiers["investment_cost_coefficient"] = self.get_investment_costs(asset)
        elif asset.asset_type == "GasStorage":
            modifiers["variable_operational_cost_coefficient"] = self.get_variable_opex_costs(asset)
            modifiers["fixed_operational_cost_coefficient"] = self.get_fixed_opex_costs(asset)
        else:
            modifiers["variable_operational_cost_coefficient"] = self.get_variable_opex_costs(asset)
            modifiers["fixed_operational_cost_coefficient"] = self.get_fixed_opex_costs(asset)
            modifiers["investment_cost_coefficient"] = self.get_investment_costs(
                asset, per_unit=UnitEnum.WATT
            )
            modifiers["installation_cost"] = self.get_installation_costs(asset)

        return modifiers

    def _get_supply_return_temperatures(self, asset: Asset) -> Tuple[float, float]:
        """
        This function returns the supply and return temperature for an asset that is connected to
        one hydraulic system.

        Parameters
        ----------
        asset : The asset object to retrieve port and carrier information from

        Returns
        -------
        Tuple with the supply and return temperature.
        """
        heat_in_ports = [
            port
            for port in asset.in_ports
            if isinstance(self._get_carrier_at_port(port), esdl.HeatCommodity)
        ]
        heat_out_ports = [
            port
            for port in asset.out_ports
            if isinstance(self._get_carrier_at_port(port), esdl.HeatCommodity)
        ]
        assert len(heat_in_ports) == 1 and len(heat_out_ports) == 1

        in_carrier = asset.global_properties["carriers"][heat_in_ports[0].carrier.id]
        out_carrier = asset.global_properties["carriers"][heat_out_ports[0].carrier.id]

        if in_carrier["id"] == out_carrier["id"]:
            # these are the pipes, nodes, valves, pumps
            modifiers = {
                "temperature": in_carrier["temperature"],
                "carrier_id": in_carrier["id"],
            }
        else:
            # These are the sources, storages and consumers
            supply_temperature = (
                in_carrier["temperature"]
                if in_carrier["temperature"] > out_carrier["temperature"]
                else out_carrier["temperature"]
            )
            return_temperature = (
                in_carrier["temperature"]
                if in_carrier["temperature"] < out_carrier["temperature"]
                else out_carrier["temperature"]
            )
            temperature_supply_id = (
                in_carrier["id"]
                if in_carrier["temperature"] > out_carrier["temperature"]
                else out_carrier["id"]
            )
            temperature_return_id = (
                in_carrier["id"]
                if in_carrier["temperature"] < out_carrier["temperature"]
                else out_carrier["id"]
            )

            modifiers = {
                "T_supply": supply_temperature,
                "T_return": return_temperature,
                "T_supply_id": temperature_supply_id,
                "T_return_id": temperature_return_id,
            }
        return modifiers

    def _supply_return_temperature_modifiers(self, asset: Asset) -> MODIFIERS:
        """
        This function returns a dict containing all relevant temperatures associated with the asset
        needed for the optimization. These are the temperatures of the carrier at the inport and
        outport.

        Parameters
        ----------
        asset : Asset object to retrieve carrier temperatures from.

        Returns
        -------
        dict with all the temperatures.
        """
        heat_in_ports = [
            port
            for port in asset.in_ports
            if isinstance(self._get_carrier_at_port(port), esdl.HeatCommodity)
        ]
        heat_out_ports = [
            port
            for port in asset.out_ports
            if isinstance(self._get_carrier_at_port(port), esdl.HeatCommodity)
        ]

        if len(heat_in_ports) == 1 and len(heat_out_ports) == 1:
            modifiers = self._get_supply_return_temperatures(asset)
            return modifiers
        elif len(heat_in_ports) == 2 and len(heat_out_ports) == 2:
            prim_return_temperature = None
            sec_return_temperature = None
            for port in asset.in_ports:
                if isinstance(self._get_carrier_at_port(port), esdl.HeatCommodity):
                    carrier = asset.global_properties["carriers"][port.carrier.id]
                    carrier_id = carrier["id"]
                    if self.secondary_port_name_convention in port.name.lower():
                        sec_return_temperature_id = carrier_id
                        sec_return_temperature = carrier["temperature"]
                    else:
                        prim_supply_temperature = carrier["temperature"]
                        prim_supply_temperature_id = carrier_id
            for port in asset.out_ports:
                if isinstance(self._get_carrier_at_port(port), esdl.HeatCommodity):
                    carrier = asset.global_properties["carriers"][port.carrier.id]
                    carrier_id = carrier["id"]
                    if self.primary_port_name_convention in port.name.lower():
                        prim_return_temperature_id = carrier_id
                        prim_return_temperature = carrier["temperature"]
                    else:
                        sec_supply_temperature_id = carrier_id
                        sec_supply_temperature = carrier["temperature"]
            if not prim_return_temperature or not sec_return_temperature:
                raise RuntimeError(
                    f"{asset.name} ports are not specified correctly there should be dedicated "
                    f"primary and secondary ports ('prim' and 'sec') for the hydraulically "
                    f"decoupled networks"
                )
            assert sec_supply_temperature >= sec_return_temperature
            assert sec_return_temperature > 0.0
            assert prim_supply_temperature >= prim_return_temperature
            assert prim_return_temperature > 0.0

            if (
                sec_supply_temperature == sec_return_temperature
                or prim_return_temperature == prim_supply_temperature
            ):
                asset_id = asset.id
                get_potential_errors().add_potential_issue(
                    MesidoAssetIssueType.HEAT_EXCHANGER_TEMPERATURES,
                    asset_id,
                    f"Asset named {asset.name}: The temperature on the primary side "
                    f"supply side is {prim_supply_temperature} and on the return side is "
                    f"{prim_return_temperature} and on the secondary side the supply temperature "
                    f"is {sec_supply_temperature} and return temperature is "
                    f"{sec_return_temperature}. This would result in a bypass of the "
                    f"heatexchanger.",
                )

            temperatures = {
                "Primary": {
                    "T_supply": prim_supply_temperature,
                    "T_return": prim_return_temperature,
                    "T_supply_id": prim_supply_temperature_id,
                    "T_return_id": prim_return_temperature_id,
                },
                "Secondary": {
                    "T_supply": sec_supply_temperature,
                    "T_return": sec_return_temperature,
                    "T_supply_id": sec_supply_temperature_id,
                    "T_return_id": sec_return_temperature_id,
                },
            }
            return temperatures
        else:
            # unknown model type
            return {}

    @staticmethod
    def get_state(asset: Asset) -> float:
        """
        This function returns a float value, which represents the state (Enabled/disabled/optional)
        of an asset, so that it can be stored in the parameters.

        Parameters
        ----------
        asset : The asset object for retrieving the state

        Returns
        -------
        float value representing the asset's state
        """

        if asset.attributes["state"].name == "DISABLED":
            value = AssetStateEnum.DISABLED
        elif asset.attributes["state"].name == "OPTIONAL":
            value = AssetStateEnum.OPTIONAL
        else:
            value = AssetStateEnum.ENABLED
        return value

    def _log_and_add_potential_issue(
        self, message: str, asset_id, cost_error_type: str = None, report_issue: bool = True
    ) -> None:
        """
        Helper function to log warnings and potential issues.

        Always logs warnings. When report_issue is True, also adds the issue to the potential
        errors dictionary. Whether the issue is converted to an exception depends on the error
        type and the error_type_check configuration (e.g., HEAT_NETWORK_ERRORS), as defined in
        workflows/utils/error_types.py::potential_error_to_error().
        """
        logger.warning(message)
        if report_issue:
            error_type_mapping = {
                "incorrect": MesidoAssetIssueType.ASSET_COST_ATTRIBUTE_INCORRECT,
                "missing": MesidoAssetIssueType.ASSET_COST_ATTRIBUTE_MISSING,
            }
            error_type = error_type_mapping.get(cost_error_type)
            get_potential_errors().add_potential_issue(error_type, asset_id, message)

    def _check_cost_attribute_requirement(self, component_type: str, cost_attribute: str) -> str:
        """
        Check if a cost attribute is required, optional for a component type.
        If the cost attribute is neither of those, consider it as "not supported".
        Similarly, If an asset type is not defined in ASSET_COST_REQUIREMENTS
        it is considered as not supported asset type.

        Args:
            component_type: The component type (e.g., "heat_pump", "pipe")
            cost_attribute: The cost attribute to check (e.g., "investmentCosts")

        Returns:
            str: "required", "optional", "not supported",
            or "unknown or not supported asset type"
        """
        asset_type = self.COST_VALIDATION_COMPONENT_TO_ASSET_TYPE.get(component_type)
        if not asset_type or asset_type not in self.ASSET_COST_REQUIREMENTS:
            return "unknown or not supported asset type"

        return self.ASSET_COST_REQUIREMENTS[asset_type].get(cost_attribute, "not supported")

    def _validate_cost_attribute(self, asset: Asset, cost_attribute: str, cost_info) -> bool:
        """
        Validate a cost attribute for an asset.

        Behavior:
        - With NO_POTENTIAL_ERRORS_CHECK: Returns cost_info is not None (bypasses validation,
          logs warnings for unknown asset types)
        - Without NO_POTENTIAL_ERRORS_CHECK:
          - Assets in ASSET_COST_REQUIREMENTS: Enforces required/optional rules
          - Assets NOT in ASSET_COST_REQUIREMENTS: Blocked (returns False, logs warning)

        Args:
            asset: The asset object
            cost_attribute: The name of the cost attribute (e.g., "investmentCosts")
            cost_info: The cost information object from ESDL (None if not present)

        Returns:
            bool: True if the cost attribute should be processed, False to skip it.
        """
        cost_check_message = self._check_cost_attribute_requirement(
            asset.asset_type, cost_attribute
        )
        cost_attribute_name = self.COST_ATTRIBUTE_TO_STRING.get(cost_attribute, cost_attribute)

        # NO_POTENTIAL_ERRORS_CHECK mode: Bypass validation, process any cost_info that exists.
        # Returns False for None cost_info to skip processing (contributes 0.0 naturally).
        # Logs warning (without reporting issue) for unknown asset types with cost data.
        if self._error_type_check == NO_POTENTIAL_ERRORS_CHECK:
            if (
                cost_check_message == "unknown or not supported asset type"
                and cost_info is not None
            ):
                message = (
                    f"The {cost_attribute_name} for asset {asset.name} "
                    f"of type {asset.asset_type} is {cost_check_message}."
                )
                self._log_and_add_potential_issue(message, asset.id, report_issue=False)
            return cost_info is not None

        # Validation mode: Block unknown asset types
        if cost_check_message == "unknown or not supported asset type":
            message = (
                f"The {cost_attribute_name} for asset {asset.name} "
                f"of type {asset.asset_type} is {cost_check_message}."
            )
            self._log_and_add_potential_issue(message, asset.id, report_issue=False)
            return False

        # Validation mode: Enforce required/optional rules for known assets
        if cost_info is None:
            if cost_check_message == "required":
                message = (
                    f"No {cost_attribute_name} information specified for {asset.name} "
                    f"of type {asset.asset_type}."
                )
                self._log_and_add_potential_issue(message, asset.id, cost_error_type="missing")
            return False

        if cost_check_message == "not supported":
            message = (
                f"The {cost_attribute_name} for asset {asset.name} "
                f"of type {asset.asset_type} is {cost_check_message}."
            )
            self._log_and_add_potential_issue(message, asset.id, report_issue=False)
            return False

        return True

    def get_variable_opex_costs(self, asset: Asset) -> float:
        """
        Returns the variable opex costs coefficient of an asset in Euros per Wh.
        If a variable operational cost is required for the asset but not provided,
        or if the cost information is inconsistent, a potential MesidoAssetIssueType
        is added to the gathered_potential_issues dictionary.

        Parameters
        ----------
        asset : Asset object to get the cost information from

        Returns
        -------
        float for the variable operational cost coefficient.

        """

        cost_fields = [
            "variableOperationalAndMaintenanceCosts",
            "variableOperationalCosts",
            "variableMaintenanceCosts",
        ]

        gas_assets = {"GasDemand", "GasStorage", "GasProducer", "Electrolyzer"}
        gas_boiler = {"GasHeater"}

        cost_attributes = asset.attributes["costInformation"]
        cost_infos = {field: getattr(cost_attributes, field) for field in cost_fields}

        if all(cost_info is None for cost_info in cost_infos.values()):
            message = f"No variable OPEX cost information specified for asset {asset.name}"
            self._log_and_add_potential_issue(message, asset.id, report_issue=False)
        value = 0.0

        for cost_attribute, cost_info in cost_infos.items():
            if not self._validate_cost_attribute(asset, cost_attribute, cost_info):
                continue
            cost_value, unit, per_unit, per_time = self.get_cost_value_and_unit(cost_info)
            if unit != UnitEnum.EURO:
                message = f"Expected cost information {cost_info} to provide a cost in euros."
                self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
                continue
            if per_time != TimeUnitEnum.NONE:
                message = (
                    f"Specified variable OPEX for asset {asset.name} of type {asset.asset_type} "
                    f"includes a component per time '{per_time}', but variable OPEX should be "
                    f"specified as EUR/Wh (energy-based), with perTimeUnit set to 'NONE' instead "
                    f"of '{per_time}'."
                )
                self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
                continue
            if (
                per_unit != UnitEnum.WATTHOUR
                and asset.asset_type not in gas_assets
                and asset.asset_type not in gas_boiler
            ):
                message = (
                    f"Expected the specified OPEX for asset {asset.name} of type {asset.asset_type}"
                    f" to be per Wh, but they are provided in {per_unit} instead."
                )
                self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
                continue
            if asset.asset_type in gas_assets and per_unit != UnitEnum.GRAM:
                message = (
                    f"Expected the specified OPEX for asset {asset.name} of type {asset.asset_type}"
                    f" to be per EURO/g, but they are provided in {unit}/{per_unit} instead."
                )
                self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
                continue
            if asset.asset_type in gas_boiler and per_unit != UnitEnum.CUBIC_METRE:
                message = (
                    f"Expected the specified OPEX for asset {asset.name} of type {asset.asset_type}"
                    f" to be per EURO/m3, but they are provided in {unit}/{per_unit} instead."
                )
                self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
                continue
            if cost_value < 0.0:
                message = (
                    f"Specified OPEX for asset {asset.name} of type {asset.asset_type} "
                    f"is {cost_value}, but should be non-negative."
                )
                self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
                continue

            value += cost_value

        return value

    def get_fixed_opex_costs(self, asset: Asset) -> float:
        """
        Returns the fixed opex cost coefficient of an asset in Euros per W.
        If a fixed opex cost is required for the asset but not provided,
        or if the cost information is inconsistent, a potential MesidoAssetIssueType
        is added to the gathered_potential_issues dictionary.

        Parameters
        ----------
        asset : Asset object to retrieve cost information from

        Returns
        -------
        fixed operational cost coefficient.
        """
        cost_fields = [
            "fixedOperationalAndMaintenanceCosts",
            "fixedOperationalCosts",
            "fixedMaintenanceCosts",
        ]

        cost_attributes = asset.attributes["costInformation"]
        cost_infos = {field: getattr(cost_attributes, field) for field in cost_fields}

        if all(cost_info is None for cost_info in cost_infos.values()):
            message = f"No fixed OPEX cost information specified for asset {asset.name}"
            self._log_and_add_potential_issue(message, asset.id, report_issue=False)

        value = 0.0
        for cost_attribute, cost_info in cost_infos.items():
            if not self._validate_cost_attribute(asset, cost_attribute, cost_info):
                continue
            cost_value, unit, per_unit, per_time = self.get_cost_value_and_unit(cost_info)
            if cost_value is not None and cost_value > 0.0:
                if unit != UnitEnum.EURO:
                    message = f"Expected cost information {cost_info} to be provided in euros."
                    self._log_and_add_potential_issue(
                        message, asset.id, cost_error_type="incorrect"
                    )
                    continue
                if per_time != TimeUnitEnum.NONE and per_time != TimeUnitEnum.YEAR:
                    message = (
                        f"Specified fixed OPEX for asset {asset.name} of type {asset.asset_type} "
                        f"includes a component per time '{per_time}', but should be None or YEAR."
                    )
                    self._log_and_add_potential_issue(
                        message, asset.id, cost_error_type="incorrect"
                    )
                    continue
                if per_unit == UnitEnum.CUBIC_METRE and asset.asset_type != "GasStorage":
                    # index is 0 because buffers only have one in out port
                    supply_temp = asset.global_properties["carriers"][asset.in_ports[0].carrier.id][
                        "temperature"
                    ]
                    return_temp = asset.global_properties["carriers"][
                        asset.out_ports[0].carrier.id
                    ]["temperature"]
                    delta_temp = supply_temp - return_temp
                    m3_to_joule_factor = delta_temp * HEAT_STORAGE_M3_WATER_PER_DEGREE_CELSIUS
                    cost_value = cost_value / m3_to_joule_factor
                elif per_unit == UnitEnum.NONE:
                    if asset.asset_type == "HeatStorage":
                        size = asset.attributes["capacity"]
                        if size == 0.0:
                            # index is 0 because buffers only have one in out port
                            supply_temp = asset.global_properties["carriers"][
                                asset.in_ports[0].carrier.id
                            ]["temperature"]
                            return_temp = asset.global_properties["carriers"][
                                asset.out_ports[0].carrier.id
                            ]["temperature"]
                            delta_temp = supply_temp - return_temp
                            m3_to_joule_factor = (
                                delta_temp * HEAT_STORAGE_M3_WATER_PER_DEGREE_CELSIUS
                            )
                            size = asset.attributes["volume"] * m3_to_joule_factor
                            if size == 0.0:
                                RuntimeWarning(f"{asset.name} has not capacity or volume set")
                                return 0.0
                    elif asset.asset_type == "ATES":
                        size = asset.attributes["maxChargeRate"]
                        if size == 0.0:
                            size = asset.attributes["capacity"] / (
                                365 * 24 * 3600 / 2
                            )  # only half a year it can load
                            if size == 0.0:
                                RuntimeWarning(
                                    f"{asset.name} has not capacity or maximum charge rate set"
                                )
                                return 0.0
                    else:
                        try:
                            size = asset.attributes["power"]
                            if size == 0.0:
                                continue
                        except KeyError:
                            return 0.0
                    cost_value = cost_value / size
                elif per_unit != UnitEnum.WATT and asset.asset_type != "GasStorage":
                    message = (
                        f"Expected the specified OPEX for asset {asset.name} to be per W or m3,"
                        f" but they are provided in {per_unit} instead."
                    )
                    self._log_and_add_potential_issue(
                        message, asset.id, cost_error_type="incorrect"
                    )
                    continue
                # still to decide if the cost is per kg or per m3
                elif per_unit != UnitEnum.GRAM and asset.asset_type == "GasStorage":
                    message = (
                        f"Expected the specified OPEX for asset {asset.name} to be per GRAM, "
                        f"but they are provided in {per_unit} instead."
                    )
                    self._log_and_add_potential_issue(
                        message, asset.id, cost_error_type="incorrect"
                    )
                    continue

                value += cost_value
        return value

    @staticmethod
    def get_units_multipliers(qua: esdl.QuantityAndUnitType) -> Tuple[float, Any, Any, Any]:
        """
        This function returns the units and the related multipliers.

        Parameters
        ----------
        qua : QuantityAndUnitType provides the information on the units and multipliers

        Returns
        -------
        The value with the unit decomposed.
        """
        value = 1
        unit = qua.unit
        per_time_uni = qua.perTimeUnit
        per_unit = qua.perUnit
        multiplier = qua.multiplier
        per_multiplier = qua.perMultiplier

        value *= MULTI_ENUM_NAME_TO_FACTOR[multiplier]
        value /= MULTI_ENUM_NAME_TO_FACTOR[per_multiplier]

        return value, unit, per_unit, per_time_uni

    @staticmethod
    def get_cost_value_and_unit(cost_info: esdl.SingleValue) -> Tuple[float, Any, Any, Any]:
        """
        This function returns the cost coefficient with unit information thereof.

        Parameters
        ----------
        cost_info : The single value object with the float and unit info.

        Returns
        -------
        The value with the unit decomposed.
        """

        cost_value = cost_info.value
        unit_info = cost_info.profileQuantityAndUnit
        unit = unit_info.unit
        per_time_uni = unit_info.perTimeUnit
        per_unit = unit_info.perUnit
        multiplier = unit_info.multiplier
        per_multiplier = unit_info.perMultiplier

        cost_value *= MULTI_ENUM_NAME_TO_FACTOR[multiplier]
        cost_value /= MULTI_ENUM_NAME_TO_FACTOR[per_multiplier]

        return cost_value, unit, per_unit, per_time_uni

    def get_installation_costs(self, asset: Asset) -> float:
        """
        Return the installation cost coefficient in EUR for a single aggregation
        count.

        If an installation cost is required for the asset but not provided,
        or if the cost information is inconsistent, a potential MesidoAssetIssueType
        is added to the gathered_potential_issues dictionary.


        Parameters
        ----------
        asset : The asset object for retrieving the cost information from.

        Returns
        -------
        A float with the installation cost coefficient in EUR.

        """

        cost_attribute = "installationCosts"

        cost_info = asset.attributes["costInformation"].installationCosts
        combined_cost_string = "Combined investment and installation costs"
        if asset.attributes["costInformation"].investmentCosts is not None:
            cost_type_note = asset.attributes["costInformation"].investmentCosts.name
            if cost_type_note is not None and cost_type_note.strip():
                if cost_type_note == combined_cost_string:
                    logger.warning(f"{combined_cost_string} for asset {asset.name}")
                    return 0.0
        if not self._validate_cost_attribute(asset, cost_attribute, cost_info):
            return 0.0

        cost_value, unit, per_unit, per_time = self.get_cost_value_and_unit(cost_info)

        # Validation checks
        validations = [
            (
                unit != UnitEnum.EURO,
                f"Expected cost information for {cost_info} in euros.",
            ),
            (
                per_time != TimeUnitEnum.NONE,
                (
                    f"Specified installation costs of asset {asset.name} include a "
                    f"component per time, but should be None."
                ),
            ),
            (
                per_unit != UnitEnum.NONE,
                (
                    f"Specified installation costs of asset {asset.name} include a "
                    f"component per unit {per_unit}, but should be None."
                ),
            ),
            (
                cost_value < 0.0,
                (
                    f"Specified installation cost of asset {asset.name} should be "
                    f"non-negative, but has value {cost_value}."
                ),
            ),
        ]

        for condition, message in validations:
            if condition:
                self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")

        return cost_value

    def get_investment_costs(self, asset: Asset, per_unit: UnitEnum = UnitEnum.WATT) -> float:
        """
        Returns the investment cost coefficient of an asset in Euros per size unit (mostly W).

        If an investment cost is required for the asset but not provided,
        or if the cost information is inconsistent, a potential MesidoAssetIssueType
        is added to the gathered_potential_issues dictionary.

        Parameters
        ----------
        asset : The asset object to retrieve the cost information from.
        per_unit : The per unit needed in the optimization, as this may differ for some assets
        like the buffer where it scales with volume instead of power.

        Returns
        -------
        float for the investment cost coefficient.
        """

        cost_attribute = "investmentCosts"
        cost_info = asset.attributes["costInformation"].investmentCosts

        if not self._validate_cost_attribute(asset, cost_attribute, cost_info):
            return 0.0
        (
            cost_value,
            unit_provided,
            per_unit_provided,
            per_time_provided,
        ) = self.get_cost_value_and_unit(cost_info)
        if unit_provided != UnitEnum.EURO:
            message = f"Expected cost information {cost_info} to be provided in euros."
            self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
            return 0.0
        if not per_time_provided == TimeUnitEnum.NONE:
            message = (
                f"Specified investment costs for asset {asset.name}"
                f" include a component per time, which we "
                f"cannot handle."
            )
            self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
            return 0.0
        if per_unit == UnitEnum.WATT:
            if not per_unit_provided == UnitEnum.WATT:
                message = (
                    f"Expected the specified investment costs "
                    f"of asset {asset.name} to be per W, but they "
                    f"are provided in {per_unit_provided} "
                    f"instead."
                )
                self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
            return cost_value
        elif per_unit == UnitEnum.WATTHOUR:
            if not per_unit_provided == UnitEnum.WATTHOUR:
                message = (
                    f"Expected the specified investment costs "
                    f"of asset {asset.name} to be per Wh, but they "
                    f"are provided in {per_unit_provided} "
                    f"instead."
                )
                self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
                return 0.0
            return cost_value
        elif per_unit == UnitEnum.METRE:
            if not per_unit_provided == UnitEnum.METRE:
                message = (
                    f"Expected the specified investment costs "
                    f"of asset {asset.name} to be per meter, but they "
                    f"are provided in {per_unit_provided} "
                    f"instead."
                )
                self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
                return 0.0
            return cost_value
        elif per_unit == UnitEnum.JOULE:
            if per_unit_provided == UnitEnum.WATTHOUR:
                return cost_value / WATTHOUR_TO_JOULE
            elif per_unit_provided == UnitEnum.CUBIC_METRE:
                # index is 0 because buffers only have one in out port
                supply_temp = asset.global_properties["carriers"][asset.in_ports[0].carrier.id][
                    "temperature"
                ]
                return_temp = asset.global_properties["carriers"][asset.out_ports[0].carrier.id][
                    "temperature"
                ]
                delta_temp = supply_temp - return_temp
                m3_to_joule_factor = delta_temp * HEAT_STORAGE_M3_WATER_PER_DEGREE_CELSIUS
                return cost_value / m3_to_joule_factor
            else:
                message = (
                    f"Expected the specified investment costs "
                    f"of asset {asset.name} to be per Wh or m3, but "
                    f"they are provided in {per_unit_provided} "
                    f"instead."
                )
                self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
                return 0.0
        else:
            message = f"Cannot provide investment costs for asset {asset.name} per {per_unit}"
            self._log_and_add_potential_issue(message, asset.id, cost_error_type="incorrect")
            return 0.0


class AssetStateEnum(IntEnum):
    """
    An Enum class to set the Asset states (DISABLED, ENABLED, OPTIONAL) to IntEnums.
    """

    DISABLED = 0
    ENABLED = 1
    OPTIONAL = 2
