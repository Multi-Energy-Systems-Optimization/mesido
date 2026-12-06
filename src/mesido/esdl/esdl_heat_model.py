import ast
import inspect
import logging
import math
import sys
from typing import Any, Dict, Tuple, Type, Union

import esdl

from mesido.esdl.asset_to_component_base import (
    MODIFIERS,
    WATTHOUR_TO_JOULE,
    _AssetToComponentBase,
    get_density,
    get_energy_content,
)
from mesido.esdl.common import Asset
from mesido.esdl.esdl_additional_vars_mixin import get_asset_contraints
from mesido.esdl.esdl_model_base import _ESDLModelBase
from mesido.potential_errors import MesidoAssetIssueType, get_potential_errors
from mesido.pycml.component_library.milp import (
    ATES,
    AirWaterHeatPump,
    AirWaterHeatPumpElec,
    Airco,
    CheckValve,
    CoGeneration,
    ColdDemand,
    Compressor,
    ControlValve,
    ElecHeatSourceElec,
    ElectricityCable,
    ElectricityDemand,
    ElectricityImport,
    ElectricityNode,
    ElectricitySource,
    ElectricityStorage,
    Electrolyzer,
    GasDemand,
    GasHeatSourceGas,
    GasNode,
    GasPipe,
    GasSource,
    GasSubstation,
    GasTankStorage,
    GeothermalSource,
    GeothermalSourceElec,
    HeatBuffer,
    HeatBufferElec,
    HeatDemand,
    HeatExchanger,
    HeatPipe,
    HeatPump,
    HeatPumpElec,
    HeatSource,
    HeatSourceElec,
    HeatSourceGas,
    LowTemperatureATES,
    Node,
    Pump,
    SolarPV,
    Transformer,
    WindPark,
)

# Importing workflow utilities at module import time can create circular
# imports when workflows import ESDL mixins. Import locally where needed.

from scipy.optimize import fsolve

logger = logging.getLogger("mesido")


class _ESDLInputException(Exception):
    pass


def docs_esdl_modifiers(class__):
    modifiers_dict = {}
    input_dict = {}

    def extract_asset_info(bod):
        if isinstance(bod.value, ast.Subscript):
            if isinstance(bod.value.value, ast.Attribute):
                if (
                    bod.value.value.attr == "attributes"
                    and bod.value.value.value.id == "asset"
                    and isinstance(bod.targets[0], ast.Name)
                ):
                    input_dict[node.name][
                        bod.targets[0].id
                    ] = f"{bod.targets[0].id}:  asset.attributes[{bod.value.slice.value}]"

    ast_of_init: ast.Module = ast.parse(inspect.getsource(class__))
    for node in ast.walk(ast_of_init):
        if isinstance(node, ast.FunctionDef) and "convert_" in node.name:
            modifiers_dict[node.name] = []
            input_dict[node.name] = {}
            for bod in node.body:
                if isinstance(bod, ast.Assign):
                    if isinstance(bod.targets[0], ast.Name) and bod.targets[0].id == "modifiers":
                        for key in bod.value.keywords:
                            if isinstance(key.arg, str):
                                modifiers_dict[node.name].append(key.arg)
                            elif (
                                key.arg is None
                                and isinstance(key.value, ast.Call)
                                and isinstance(key.value.func, ast.Attribute)
                            ):
                                modifiers_dict[node.name].append(key.value.func.attr)
                    else:
                        extract_asset_info(bod)

            func = getattr(class__, node.name)
            if len(modifiers_dict[node.name]) > 0:
                line_with_hook = next(
                    (
                        line
                        for line in func.__doc__.splitlines()
                        if "{" "automatically_add_modifiers_here}" in line
                    ),
                    None,
                )
                if line_with_hook is None:
                    indent = ""
                else:
                    format_modifiers_dict = [f"* {mod}" for mod in modifiers_dict[node.name]]
                    indent, _ = line_with_hook.split("{automatically_add_modifiers_here}")
                    func.__doc__ = func.__doc__.replace(
                        "{automatically_add_modifiers_here}",
                        f"\n{indent}".join(format_modifiers_dict),
                    )

            # TODO: the input dictionary is still needed in the documentation
    return class__


@docs_esdl_modifiers
class AssetToHeatComponent(_AssetToComponentBase):
    """
    This class is used for the converting logic from the esdl assets with their properties to pycml
    objects and set their respective properties.

    """

    def __init__(
        self,
        *args,
        v_nominal=1.0,
        v_max=5.0,
        rho=988.0,
        cp=4200.0,
        min_fraction_tank_volume=0.05,
        v_max_gas=15.0,
        energy_system_options=None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)

        self.v_nominal = v_nominal
        self.v_max = v_max
        self.rho = rho
        self.cp = cp
        self.v_max_gas = v_max_gas
        self.min_fraction_tank_volume = min_fraction_tank_volume
        self.energy_system_options = dict() if not energy_system_options else energy_system_options
        if "primary_port_name_convention" in kwargs.keys():
            self.primary_port_name_convention = kwargs["primary_port_name_convention"]
        if "secondary_port_name_convention" in kwargs.keys():
            self.secondary_port_name_convention = kwargs["secondary_port_name_convention"]
        self.energy_system_esdl_version = kwargs.get("energy_system_esdl_version", None)
        self.use_esdl_ranged_constraint = kwargs.get("use_esdl_ranged_constraint", False)
        self.include_head_loss_variables = self.energy_system_options.get("include_head_losses")
        self.esdl_assets = kwargs.get("esdl_assets", {})
        # losses linked to the flow in the heat network are included
        flow_based_losses_included = (
            self.include_head_loss_variables
            or not self.energy_system_options.get("neglect_pipe_heat_losses", False)
        )
        # flow direction variables in the heatnetwork are required if any losses have to be modeled.
        self.flow_dir_var_required = flow_based_losses_included or self.energy_system_options.get(
            "include_flow_direction_variables", False
        )

    @property
    def _rho_cp_modifiers(self) -> Dict:
        """
        For giving the density, rho, in kg/m3 and specic milp, cp, in J/(K*kg)

        Returns:
            rho and cp
        """
        return dict(rho=self.rho, cp=self.cp)

    def get_asset_attribute_value(
        self,
        asset: Asset,
        attribute_name: str,
        default_value: float,
        min_value: float,
        max_value: float,
    ) -> float:
        """
        Get the value of the specified attribute for the given asset.

        Args:
            asset: The asset to retrieve the attribute value for.
            attribute_name: The name of the attribute to retrieve.
            default_value: The default value to use if the attribute is not present.
            min_value: The minimum value for the attribute.
            max_value: The maximum value for the attribute.
        Returns:
            The value of the specified attribute for the given asset.
        Raises:
            ValueError: If the attribute value is not within the specified range.
        """
        if attribute_name == "discountRate":
            attribute_value = (
                asset.attributes["costInformation"].discountRate.value
                if asset.attributes["costInformation"]
                and asset.attributes["costInformation"].discountRate is not None
                and asset.attributes["costInformation"].discountRate.value is not None
                else default_value
            )
        else:
            attribute_value = (
                asset.attributes[attribute_name]
                if asset.attributes[attribute_name] and asset.attributes[attribute_name] != 0
                else default_value
            )
        self.validate_attribute_input(
            # NOTE: this validation happens after assigning default values
            # discountRate and technicalLife need to be included in input files of tests
            # before this input validation can be relocated earlier in this function
            asset.name,
            attribute_name,
            attribute_value,
            min_value,
            max_value,
        )
        return attribute_value

    @staticmethod
    def validate_attribute_input(
        asset_name: str,
        attribute_name: str,
        input_value: float,
        min_value: float,
        max_value: float,
    ) -> None:
        """
        Validates if the input value is within the specified range.
        Args:
            asset_name (str): The name of the asset.
            attribute_name (str): The name of the attribute.
            input_value (float): The value to be validated.
            min_value (float): The minimum value of the range.
            max_value (float): The maximum value of the range.
        Raises:
            ValueError: If the input value is not within the specified range.
        """
        if input_value < min_value or input_value > max_value:
            warning_msg = (
                f"Input value {input_value} of attribute {attribute_name} "
                f"is not within range ({min_value}, {max_value}) for asset {asset_name}."
            )
            logger.warning(warning_msg)

    def _get_emission_modifiers(self, asset: Asset) -> float:
        """
        The emission information of assets that is specific to the assets's operation and not the
        carriers is uses, is provided through the inputoutputrelation behaviour of ports.

        Args:
            asset: mesido common asset with all attributes

        Returns:
            value: the equivalent CO2 emissions in g/Wh
        """
        value = 0.0
        behaviour = asset.attributes["behaviour"]
        if behaviour:
            for b in behaviour:
                port_relation = b.mainPortRelation[0]
                qua = port_relation.quantityAndUnit
                if qua.physicalQuantity == esdl.PhysicalQuantityEnum.EMISSION:
                    value = port_relation.ratio
                    multiplier, unit, per_unit, per_time_unit = self.get_units_multipliers(qua)
                    value *= multiplier
                    if per_unit == esdl.UnitEnum.JOULE:
                        per_unit_watthour = 1 * WATTHOUR_TO_JOULE
                    else:
                        assert per_unit == esdl.UnitEnum.WATTHOUR
                        per_unit_watthour = 1
                    value *= per_unit_watthour
                    assert unit == esdl.UnitEnum.GRAM
                    assert per_time_unit == esdl.TimeUnitEnum.NONE

        return value  # g/Wh

    @staticmethod
    def _get_containing_building_id(asset: Asset) -> str:
        containing_building = asset.attributes.get("containingBuilding")
        if containing_building is None:
            # The return below must be an empty string (instead of None etc.) else this will create
            # a variable in parameters instead of the string_parameters
            return ""
        return containing_building.id

    def _generic_modifiers(self, asset: Asset) -> Dict:
        """
        Args:
            asset: mesido common asset with all attributes

        Returns: dictionary of the generic modifiers: technical_life, discount_rate and state.
        """
        # TODO: max ramp coefficient later to be updated from esdl.
        modifiers = dict(
            max_ramp_coeff=1.0,
            technical_life=self.get_asset_attribute_value(
                asset,
                "technicalLifetime",
                default_value=30.0,
                min_value=1.0,
                max_value=50.0,
            ),
            discount_rate=self.get_asset_attribute_value(
                asset, "discountRate", default_value=0.0, min_value=0.0, max_value=100.0
            ),
            state=self.get_state(asset),
            emission_coeff=self._get_emission_modifiers(asset),
            include_head_loss_variables=self.include_head_loss_variables,
            containing_building_id=self._get_containing_building_id(asset),
        )
        return modifiers

    @staticmethod
    def _generic_heat_modifiers(
        include_head_loss_variables=False,
        min_heat=None,
        max_heat=None,
        q_nominal=None,
        min_temp=None,
        max_temp=None,
    ) -> Dict:
        """
        Args:
            min_heat: minimum heat flow value
            max_heat: maximum heat flow value
            q_nominal: flow nominal
            min_temp: minimum temperature
            max_temp: maximum temperature
            include_head_loss_variables: False if headloss and hydraulic_power variables are not
            included in the problem.

        Returns: dictionary of the generic heat modifiers: Q_nominal, Heat_flow, the hydraulic
        power of HeatIn and HeatOut, min_temperature and max_temperature
        """

        modifiers = dict()
        if min_heat is not None and max_heat is not None:
            modifiers.update(
                Heat_flow=dict(min=min_heat, max=max_heat, nominal=max_heat / 2.0),
            )
        if q_nominal is not None:
            modifiers.update(Q_nominal=q_nominal)
        if include_head_loss_variables:
            modifiers.update(
                HeatIn=dict(Hydraulic_power=dict(nominal=q_nominal * 16.0e5)),
                HeatOut=dict(Hydraulic_power=dict(nominal=q_nominal * 16.0e5)),
            )

        if min_temp is not None:
            modifiers.update(
                min_temperature=min_temp,
            )

        if max_temp is not None:
            modifiers.update(
                max_temperature=max_temp,
            )

        return modifiers

    def _validate_attribute_value_not_zero(
        self,
        asset: Asset,
        max_size_attribute: str,
        max_value_attribute: float,
        constraint_attribute: bool = False,
    ) -> None:
        """
        This function checks if the asset attribute type value > 0, else raise error if aplicable

        Args:
            asset: mesido common asset with all attributes
            max_size_attribute: type of attribute e.g. powrr, volume etc.
            max_value_attribute: value that of the attribute,
            constraint_attribute: Does the atrribute value originate from a constraint
        """

        msg = None
        if not constraint_attribute:  # value comes from asset attribute directly
            msg = f"Asset named {asset.name}: The attribute {max_size_attribute} must be > 0."
        else:  # value comes from asset constraint attribute
            msg = (
                f"Asset named {asset.name}: The maximum value in the range "
                f"constraint for attribute {max_size_attribute} must be > 0."
            )
        if not max_value_attribute > 0.0:
            get_potential_errors().add_potential_issue(
                MesidoAssetIssueType.ASSET_UPPER_LIMIT,
                asset.id,
                msg,
            )
            # Raise the potential error here if applicable, with feedback to user
            # Else a normal error exit might occer which will not give feedback to the
            # user
            # Import occurs here to prevent circular reference
            from mesido.workflows.utils.error_types import potential_error_to_error

            potential_error_to_error(self._error_type_check)

    def _get_asset_max_size_input(self, asset: Asset, max_size_attribute: str) -> float:
        """
        This function gets the max size value that is used as an upper limit for an asset's size

        Args:
            asset: mesido common asset with all attributes
            max_size_attribute: type of attribute (power or volume etc.) used as max size

        Returns: value that should be used as the max size value for an asset
        """

        asset_range_constraints, qty_asset_range_constraints = get_asset_contraints(
            self, asset, esdl.RangedConstraint
        )

        if (
            self.energy_system_esdl_version is not None
            and self.energy_system_esdl_version >= "v2602"
            and self.use_esdl_ranged_constraint
            # "v2602" contains the items needed for the ranged constraint implementation in MESIDO
        ):
            if asset.attributes["state"] == esdl.AssetStateEnum.OPTIONAL:
                if qty_asset_range_constraints > 1:
                    logger.error(
                        f"Asset named {asset.name}: The code currently does not cater for more than"
                        " 1 RangedConstraint"
                    )
                    sys.exit(1)
                elif qty_asset_range_constraints == 0:
                    logger.warning(
                        "Expected a range contraint (upper size limit) for asset named "
                        f"{asset.name}, but none has been specified."
                    )
                    get_potential_errors().add_potential_issue(
                        MesidoAssetIssueType.ASSET_UPPER_LIMIT,
                        asset.id,
                        f"Asset named {asset.name}: The upper limit of the asset size has to be "
                        "specified via a maximum value in a range constraint.",
                    )
                    # Raise the potential error here if applicable, with feedback to user
                    # Else a normal error exit might occer which will not give feedback to the user
                    # Import occurs here to prevent circular reference
                    from mesido.workflows.utils.error_types import potential_error_to_error

                    potential_error_to_error(self._error_type_check)
                else:
                    logger.warning(
                        f"For asset named {asset.name}, the range constraint value is used for the "
                        f"asset's upper limit for the attribute {max_size_attribute}."
                    )
                    max_value_range = asset_range_constraints[0].range.maxValue

                    self._validate_attribute_value_not_zero(
                        asset, max_size_attribute, max_value_range, True
                    )

                    return max_value_range

            elif asset.attributes["state"] == esdl.AssetStateEnum.ENABLED:
                if qty_asset_range_constraints > 0:
                    logger.warning(
                        f"The constraint that has been assigned to asset name {asset.name} is not "
                        "being used because the asset state has been specified as ENABLED."
                    )

                max_value_attribute = asset.attributes[max_size_attribute]

                self._validate_attribute_value_not_zero(
                    asset, max_size_attribute, max_value_attribute
                )

                return max_value_attribute

            else:
                exit(f"{asset.name}: asset state DISABLED is not supported yet")
        else:  # Catering for backwards compatibility
            return asset.attributes[max_size_attribute]

    def _get_min_voltage(self, asset: Asset) -> float:
        """
        Args:
            asset: mesido common asset with all attributes

        Returns:
            value: minimum voltage of electric carrier in V
        """
        min_voltage = None
        for port in asset.in_ports:
            if isinstance(port.carrier, esdl.ElectricityCommodity):
                min_voltage = port.carrier.voltage
        if min_voltage is None:
            raise RuntimeError(f"{asset.name} has no inport with electricity commodity")
        return min_voltage

    def convert_heat_buffer(
        self, asset: Asset
    ) -> Tuple[Union[Type[HeatBufferElec], Type[HeatBuffer]], MODIFIERS]:
        """
        This function converts the buffer object in esdl to a set of modifiers that can be used in
        a pycml object. Most important:

            - Setting the dimensions of the buffer needed for heat loss computation. Currently,
              assume cylinder with height equal to radius.
            - setting a minimum fill level and minimum asscociated milp
            - Setting a maximum stored energy based on the size.
            - Setting a cap on the thermal power.
            - Setting the state (enabled, disabled, optional)
            - Setting the relevant temperatures.
            - Setting the relevant cost figures.

        Required ESDL fields:
            - volume/capacity
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with temperature specified

        Optional ESDL fields:
            - max(Dis)ChargeRate
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost


        Parameters:
            asset : The asset object with its properties.

        Returns:
            Buffer class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type == "HeatStorage"

        temperature_modifiers = self._supply_return_temperature_modifiers(asset)

        supply_temperature = temperature_modifiers["T_supply"]
        return_temperature = temperature_modifiers["T_return"]

        # Assume that:
        # - the capacity is the relative milp that can be stored in the buffer;
        # - the tanks are always at least `min_fraction_tank_volume` full;
        # - same height as radius to compute dimensions.
        if asset.attributes["capacity"] and asset.attributes["volume"]:
            logger.warning(
                f"{asset.asset_type} '{asset.name}' has both capacity and volume specified. "
                f"Volume with value of {asset.attributes['volume']} m3 will be used."
            )

        asset_capacity_joule = 0.0
        asset_volume_m3 = self._get_asset_max_size_input(asset, "volume")

        if asset_volume_m3:
            asset_capacity_joule = (
                asset_volume_m3 * self.rho * self.cp * (supply_temperature - return_temperature)
            )
        elif asset.attributes["capacity"]:
            asset_capacity_joule = self._get_asset_max_size_input(asset, "capacity")
        else:
            logger.error(
                f"{asset.asset_type} '{asset.name}' has both not capacity and volume specified. "
                f"Please specify one of the two"
            )

        assert asset_capacity_joule > 0.0
        min_fraction_tank_volume = self.min_fraction_tank_volume
        if self.get_state(asset) == 0 or self.get_state(asset) == 2:
            min_fraction_tank_volume = 0.0
        # We assume that the height equals the radius of the buffer.
        r = (
            asset_capacity_joule
            * (1 + min_fraction_tank_volume)
            / (self.rho * self.cp * (supply_temperature - return_temperature) * math.pi)
        ) ** (1.0 / 3.0)

        min_heat = asset_capacity_joule * min_fraction_tank_volume
        max_heat = asset_capacity_joule * (1 + min_fraction_tank_volume)
        assert max_heat > 0.0
        # default is set to 10MW

        hfr_charge_max = (
            asset.attributes.get("maxChargeRate")
            if asset.attributes.get("maxChargeRate")
            else 10.0e6
        )
        hfr_discharge_max = (
            asset.attributes.get("maxDischargeRate")
            if asset.attributes.get("maxDischargeRate")
            else 10.0e6
        )

        self_discharge_rate = (
            asset.attributes.get("selfDischargeRate")
            if asset.attributes.get("selfDischargeRate")
            else 0.01 * asset_capacity_joule / 3600.0 / 24.0
        )  # [J/s]

        # heat_loss_coeff represents the fraction of stored heat that is lost per second
        # default is set to 0.01 / 24.0 / 3600.0 (i.e. 1% loss per day)
        heat_loss_coeff = self_discharge_rate / asset_capacity_joule  # [1/s]

        q_nominal = self._get_connected_q_nominal(asset)
        if isinstance(q_nominal, dict):
            q_nominal = q_nominal["Q_nominal"]

        # discrete charging variables needs to be created if there are no flow direction
        # variables available
        include_disc_charge_var = (
            self.energy_system_options.get("heat_storage_charging_variables", False)
            or not self.flow_dir_var_required
        )

        modifiers = dict(
            height=r,
            radius=r,
            heat_loss_coeff=heat_loss_coeff,
            min_fraction_tank_volume=min_fraction_tank_volume,
            Stored_heat=dict(min=min_heat, max=max_heat),
            Heat_buffer=dict(min=-hfr_discharge_max, max=hfr_charge_max),
            init_Heat=min_heat,
            include_discrete_charge_var=include_disc_charge_var,
            **self._generic_modifiers(asset),
            **self._generic_heat_modifiers(
                self.include_head_loss_variables, -hfr_discharge_max, hfr_charge_max, q_nominal
            ),
            **self._supply_return_temperature_modifiers(asset),
            **self._rho_cp_modifiers,
            **self._get_cost_figure_modifiers(asset),
        )
        if len(asset.in_ports) == 2 and len(asset.out_ports) == 1:

            min_voltage = self._get_min_voltage(asset)
            i_max, i_nom = self._get_connected_i_nominal_and_max(asset)
            max_elec_power = hfr_charge_max
            charging_efficiency = asset.attributes.get("chargeEfficiency", 1.0)
            if charging_efficiency <= 0.0:
                logger.error(
                    f"'chargeEfficiency' attribute is not defined in esdl for {asset.name}."
                    f" 1.0 is taken as default."
                )
                charging_efficiency = 1.0

            modifiers.update(
                dict(
                    elec_power_nominal=max_elec_power / 2.0,
                    ElectricityIn=dict(
                        Power=dict(min=0.0, max=max_elec_power, nominal=max_elec_power / 2.0),
                        I=dict(min=0.0, max=i_max, nominal=i_nom),
                        V=dict(min=min_voltage, nominal=min_voltage),
                    ),
                    charging_efficiency=charging_efficiency,
                )
            )
            return HeatBufferElec, modifiers
        return HeatBuffer, modifiers

    def convert_heat_demand(self, asset: Asset) -> Tuple[Type[HeatDemand], MODIFIERS]:
        """
        This function converts the demand object in esdl to a set of modifiers that can be used in
        a pycml object. Most important:

            - Setting a cap on the thermal power.
            - Setting the state (enabled, disabled, optional)
            - Setting the relevant temperatures.
            - Setting the relevant cost figures.

        Required ESDL fields:
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with temperature specified

        Optional ESDL fields:
            - power
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            Demand class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"GenericConsumer", "HeatingDemand", "Losses"}

        max_demand = asset.attributes["power"] if asset.attributes["power"] else math.inf

        q_nominal = self._get_connected_q_nominal(asset)

        state = asset.attributes["state"]

        if state == esdl.AssetStateEnum.OPTIONAL:
            get_potential_errors().add_potential_issue(
                MesidoAssetIssueType.HEAT_DEMAND_STATE,
                asset.id,
                f"Asset named {asset.name} : The asset should be enabled since there is "
                f"no sizing optimization on HeatingDemands",
            )

        modifiers = dict(
            Heat_demand=dict(max=max_demand, nominal=max_demand / 2.0),
            **self._generic_modifiers(asset),
            **self._generic_heat_modifiers(
                self.include_head_loss_variables, 0.0, max_demand, q_nominal
            ),
            **self._supply_return_temperature_modifiers(asset),
            **self._rho_cp_modifiers,
            **self._get_cost_figure_modifiers(asset),
        )

        return HeatDemand, modifiers

    def convert_airco(self, asset: Asset) -> Tuple[Type[Airco], MODIFIERS]:
        """
        This function converts the airco object in esdl to a set of modifiers that can be used in
        a pycml object. Most important:

            - Setting a cap on the thermal power.
            - Setting the state (enabled, disabled, optional)
            - Setting the relevant temperatures.
            - Setting the relevant cost figures.

        Parameters:
            asset : The asset object with its properties.

        Returns:
            Demand class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"Airco"}

        get_potential_errors().add_potential_issue(
            MesidoAssetIssueType.COLD_ASSET_TYPE_NOT_SUPPORTED,
            asset.id,
            f"Asset named {asset.name}: This is a cooling asset and it should be replaced with a"
            " supported asset",
        )

        max_ = asset.attributes["power"] if asset.attributes["power"] else math.inf

        q_nominal = self._get_connected_q_nominal(asset)

        modifiers = dict(
            Heat_airco=dict(max=max_, nominal=max_ / 2.0),
            **self._generic_modifiers(asset),
            **self._generic_heat_modifiers(self.include_head_loss_variables, 0.0, max_, q_nominal),
            **self._supply_return_temperature_modifiers(asset),
            **self._rho_cp_modifiers,
            **self._get_cost_figure_modifiers(asset),
        )

        return Airco, modifiers

    def convert_cold_demand(self, asset: Asset) -> Tuple[Type[ColdDemand], MODIFIERS]:
        """
        This function converts the demand object in esdl to a set of modifiers that can be used in
        a pycml object. Most important:
            - Setting a cap on the thermal power.
            - Setting the state (enabled, disabled, optional)
            - Setting the relevant temperatures.
            - Setting the relevant cost figures.

        Parameters:
            asset : The asset object with its properties.
        Returns:
            Demand class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"CoolingDemand"}

        get_potential_errors().add_potential_issue(
            MesidoAssetIssueType.COLD_ASSET_TYPE_NOT_SUPPORTED,
            asset.id,
            f"Asset named {asset.name}: This is a cooling asset and it should be replaced with a"
            " supported asset",
        )

        max_demand = asset.attributes["power"] if asset.attributes["power"] else math.inf

        q_nominal = self._get_connected_q_nominal(asset)

        modifiers = dict(
            Cold_demand=dict(min=0.0, max=max_demand, nominal=max_demand / 2.0),
            **self._generic_modifiers(asset),
            **self._generic_heat_modifiers(
                self.include_head_loss_variables, 0.0, max_demand, q_nominal
            ),
            **self._supply_return_temperature_modifiers(asset),
            **self._rho_cp_modifiers,
            **self._get_cost_figure_modifiers(asset),
        )

        return ColdDemand, modifiers

    def convert_node(self, asset: Asset) -> Tuple[Type[Node], MODIFIERS]:
        """
        This function converts the node object in esdl to a set of modifiers that can be used in
        a pycml object. Most important:

        - Setting the amount of connections

        Required ESDL fields:
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with (note only one inport and one outport):
                - xsi:type
                - id
                - name
                - connectedTo (allowed to have multiple connections)
                - carrier with temperature specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            Node class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in ["Joint", "HConnection"]

        sum_in = 0
        sum_out = 0

        node_carrier = None
        for x in asset.attributes["port"].items:
            if node_carrier is None:
                node_carrier = x.carrier.name
            else:
                if node_carrier != x.carrier.name:
                    raise _ESDLInputException(
                        f"{asset.name} has multiple carriers mixing which is not allowed. "
                        f"Only one carrier (carrier couple) allowed in hydraulicly "
                        f"coupled system"
                    )
            if isinstance(x, esdl.esdl.InPort):
                sum_in += len(x.connectedTo)
            if isinstance(x, esdl.esdl.OutPort):
                sum_out += len(x.connectedTo)

        modifiers = dict(
            n=sum_in + sum_out,
            state=self.get_state(asset),
            include_head_loss_variables=self.include_head_loss_variables,
        )

        if isinstance(asset.in_ports[0].carrier, esdl.esdl.GasCommodity) or isinstance(
            asset.out_ports[0].carrier, esdl.esdl.GasCommodity
        ):
            return GasNode, modifiers

        return Node, modifiers

    def convert_hconnection(self, asset: Asset) -> Tuple[Type[Node], MODIFIERS]:
        """
        This function converts the HConnection object in esdl to a heat connector node.

        Required ESDL fields:
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with temperature specified

        Parameters:
            asset : The asset object with its properties.

        Returns:
            Node class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type == "HConnection"
        return self.convert_node(asset)

    def convert_pipe(self, asset: Asset) -> Tuple[Union[Type[HeatPipe], Type[GasPipe]], MODIFIERS]:
        """
        This function converts the pipe object in esdl to a set of modifiers that can be used in
        a pycml object. Most important, it checks whether it should be converted to a gas or heat
        pipe based on the connected commodity.
        :param asset: The asset object with its properties.
        :return:
        """

        assert asset.asset_type == "Pipe"

        carrier = asset.in_ports[0].carrier
        if isinstance(carrier, esdl.esdl.CompoundCarrier):
            carrier = carrier.carrier[0]

        if isinstance(carrier, esdl.esdl.GasCommodity):
            return self.convert_gas_pipe(asset)
        elif isinstance(carrier, esdl.esdl.HeatCommodity):
            return self.convert_heat_pipe(asset)
        else:
            logger.error(
                f"{asset.name} is of type {asset.asset_type} but is connected with a commodity of "
                f"type {str(type(carrier))}, while only the commodities Heat and "
                f"Gas are allowed"
            )

    def convert_gas_pipe(self, asset: Asset) -> Tuple[Type[GasPipe], MODIFIERS]:
        """
        This function converts the pipe object in esdl to a set of modifiers that can be used in
        a pycml object. Most important:

            - Setting the dimensions of the pipe needed for head loss computation.
            - setting if a pipe is disconnecteable for the optimization.
            - Setting the state (enabled, disabled, optional)
            - Setting the relevant pressure.
            - Setting the relevant cost figures.

        Required ESDL fields:
            - Diameter/inner_diameter [m]
            - length [m]
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with (note only one inport and one outport):
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with temperature specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            Pipe class with modifiers:
                {automatically_add_modifiers_here}
        """

        length = asset.attributes["length"]
        if length < 25.0:
            length = 25.0
            logger.warning(
                f"{asset.name} was shorter then the minimum length, thus is set to "
                f"{length} meter"
            )

        id_mapping = asset.in_ports[0].carrier.id
        diameter, wall_roughness = self._gas_pipe_get_diameter_and_roughness(asset)
        q_nominal = math.pi * diameter**2 / 4.0 * self.v_max_gas / 2.0
        self._set_q_nominal(asset, q_nominal)
        q_max = math.pi * diameter**2 / 4.0 * self.v_max_gas
        self._set_q_max(asset, q_max)
        pressure = asset.in_ports[0].carrier.pressure * 1.0e5
        density = get_density(asset.name, asset.in_ports[0].carrier)
        bounds_nominals = dict(
            Q=dict(min=-q_max, max=q_max, nominal=q_nominal),
            mass_flow=dict(min=-q_max * density, max=q_max * density, nominal=q_nominal * density),
            Hydraulic_power=dict(nominal=q_nominal * pressure),
        )
        modifiers = dict(
            id_mapping_carrier=id_mapping,
            length=length,
            density=density,
            diameter=diameter,
            pressure=pressure,
            # disconnectable=self._is_disconnectable_pipe(asset),
            # TODO: disconnectable option for gaspipes needs to be added.
            GasIn=bounds_nominals,
            GasOut=bounds_nominals,
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
        )

        return GasPipe, modifiers

    def convert_heat_pipe(self, asset: Asset) -> Tuple[Type[HeatPipe], MODIFIERS]:
        """
        This function converts the pipe object in esdl to a set of modifiers that can be used in
        a pycml object. Most important:

            - Setting the dimensions of the pipe needed for milp loss computation. Currently,
            assume cylinder with height equal to radius.
            - setting if a pipe is disconnecteable for the optimization.
            - Setting the isolative properties of the pipe.
            - Setting a cap on the thermal power.
            - Setting the state (enabled, disabled, optional)
            - Setting the relevant temperatures.
            - Setting the relevant cost figures.

        Required ESDL fields:
            - Diameter/inner_diameter [m]
            - length [m]
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with (note only one inport and one outport):
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with temperature specified

        Optional ESDL fields:
            - Material (for insulation)
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            Pipe class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type == "Pipe"

        length = asset.attributes["length"]
        if length < 25.0:
            length = 25.0
            logger.warning(
                f"{asset.name} was shorter then the minimum length, thus is set to "
                f"{length} meter"
            )

        (
            diameter,
            insulation_thicknesses,
            conductivies_insulation,
        ) = self._pipe_get_diameter_and_insulation(asset, self.energy_system_esdl_version)

        temperature_modifiers = self._supply_return_temperature_modifiers(asset)

        temperature = temperature_modifiers["temperature"]

        # Compute the maximum milp flow based on an assumed maximum velocity
        area = math.pi * diameter**2 / 4.0
        q_max = area * self.v_max
        q_nominal = area * self.v_nominal

        self._set_q_nominal(asset, q_nominal)

        # TODO: This might be an underestimation. We need to add the total
        #  milp losses in the system to get a proper upper bound. Maybe move
        #  calculation of Heat bounds to the HeatMixin?
        hfr_max = 2.0 * (
            self.rho * self.cp * q_max * temperature
        )  # TODO: are there any physical implications of using this bound

        assert hfr_max > 0.0

        modifiers = dict(
            length=length,
            diameter=diameter,
            include_flow_direction_variable=self.flow_dir_var_required,
            disconnectable=(
                self._is_disconnectable_pipe(asset)
                if not self.energy_system_options.get("all_pipes_disconnectable", False)
                else True
            ),
            insulation_thickness=insulation_thicknesses,
            conductivity_insulation=conductivies_insulation,
            **self._generic_modifiers(asset),
            **self._generic_heat_modifiers(
                self.include_head_loss_variables, -hfr_max, hfr_max, q_nominal
            ),
            **self._supply_return_temperature_modifiers(asset),
            **self._rho_cp_modifiers,
            **self._get_cost_figure_modifiers(asset),
        )
        modifiers.setdefault("HeatIn", {}).update(
            Heat=dict(min=-hfr_max, max=hfr_max),
            Q=dict(min=-q_max, max=q_max),
        )
        modifiers.setdefault("HeatOut", {}).update(
            Heat=dict(min=-hfr_max, max=hfr_max),
            Q=dict(min=-q_max, max=q_max),
        )

        if "T_ground" in asset.attributes.keys():
            modifiers["T_ground"] = asset.attributes["T_ground"]

        return HeatPipe, modifiers

    def convert_pump(self, asset: Asset) -> Tuple[Type[Pump], MODIFIERS]:
        """
        This function converts the pump object in esdl to a set of modifiers that can be used in
        a pycml object. Most important:

            - Setting the state (enabled, disabled, optional)
            - Setting the relevant temperatures.
            - Setting the relevant cost figures.

        Required ESDL fields:
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with (note only one inport and one outport):
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with temperature specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            Pump class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type == "Pump"

        q_nominal = self._get_connected_q_nominal(asset)

        modifiers = dict(
            **self._generic_modifiers(asset),
            **self._generic_heat_modifiers(self.include_head_loss_variables, q_nominal=q_nominal),
            **self._supply_return_temperature_modifiers(asset),
            **self._rho_cp_modifiers,
        )

        return Pump, modifiers

    def convert_generic_conversion(
        self, asset: Asset
    ) -> Tuple[Union[Type[Transformer], Type[HeatExchanger]], MODIFIERS]:
        """
        This function determines the type to which the generic conversion should be changed, based
        on the connected commodities and calls the required conversion function.

        Parameters:
            asset: The asset object with its properties.

        Returns:
            Transformer class or HeatExchanger class
        """

        assert asset.asset_type in {
            "GenericConversion",
        }

        if isinstance(asset.in_ports[0].carrier, esdl.ElectricityCommodity) and isinstance(
            asset.out_ports[0].carrier, esdl.ElectricityCommodity
        ):
            return self.convert_transformer(asset)
        elif isinstance(asset.in_ports[0].carrier, esdl.HeatCommodity) and isinstance(
            asset.out_ports[0].carrier, esdl.HeatCommodity
        ):
            return self.convert_heat_exchanger(asset)
        else:
            logger.error(
                f"{asset.name} is of type {asset.asset_type} which is currently only "
                f"supported as a heat exchanger or an electric transformer, thus either "
                f"heat commodities or electricity commodities need to be connected to the "
                f"ports. Currently the connected commodities are of type, "
                f"{str(type(asset.in_ports[0].carrier))} and "
                f"{str(type(asset.out_ports[0].carrier))}"
            )

    def convert_heat_exchanger(self, asset: Asset) -> Tuple[Type[HeatExchanger], MODIFIERS]:
        """
        This function converts the Heat Exchanger object in esdl to a set of modifiers that can be
        used in a pycml object. Most important:

            - Setting the thermal power transfer efficiency.
            - Setting a caps on the thermal power on both the primary and secondary side.
            - Setting the state (enabled, disabled, optional)
            - Setting the relevant temperatures (also checked for making sense physically).
            - Setting the relevant cost figures.

        Required ESDL fields:
            - heatTransferCoefficient/power
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - 2 InPorts and 2 OutPorts with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with temperature specified

        Optional ESDL fields:
            - efficiency
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            HeatExchanger class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {
            "GenericConversion",
            "HeatExchange",
        }

        params_t = self._supply_return_temperature_modifiers(asset)
        params_q = self._get_connected_q_nominal(asset)
        params = {}

        if params_t["Primary"]["T_supply"] < params_t["Secondary"]["T_supply"]:
            get_potential_errors().add_potential_issue(
                MesidoAssetIssueType.HEAT_EXCHANGER_TEMPERATURES,
                asset.id,
                f"Asset named {asset.name}: The supply temperature on the primary side "
                f"of the heat exchanger ({params_t['Primary']['T_supply']}°C) should be larger "
                f"than the supply temperature on the secondary side "
                f"({params_t['Secondary']['T_supply']}°C), as the heat exchanger can only "
                f"transfer heat from primary to secondary.",
            )
        if params_t["Primary"]["T_return"] < params_t["Secondary"]["T_return"]:
            get_potential_errors().add_potential_issue(
                MesidoAssetIssueType.HEAT_EXCHANGER_TEMPERATURES,
                asset.id,
                f"Asset named {asset.name}: The return temperature on the primary side "
                f"of the heat exchanger ({params_t['Primary']['T_return']}°C) should be larger "
                f"than the return temperature on the secondary side "
                f"({params_t['Secondary']['T_return']}°C), as the heat exchanger can only "
                f"transfer heat from primary to secondary.",
            )

        asset_power = None
        asset_capacity = None
        if asset.asset_type == "GenericConversion":
            asset_power = self._get_asset_max_size_input(asset, "power")
            max_power = asset_power if asset_power else math.inf
        else:
            # DTK requires capacity as the maximum power reference and not based on
            # heatTransferCoefficient. Power could also be based on heatTransferCoefficient if we
            # use an option to select it.
            asset_capacity = self._get_asset_max_size_input(asset, "capacity")
            max_power = asset_capacity if asset_capacity else math.inf

            if max_power == math.inf:
                get_potential_errors().add_potential_issue(
                    MesidoAssetIssueType.HEAT_EXCHANGER_POWER,
                    asset.id,
                    f"Asset name {asset.name}: The capacity of the heat exchanger is "
                    f"not defined. For this workflow the capacity is required and not the "
                    f"heatTransferCoefficient.",
                )
                max_power = (
                    asset.attributes["heatTransferCoefficient"]
                    * (params_t["Primary"]["T_supply"] - params_t["Secondary"]["T_return"])
                    / 2.0
                )

        # This default delta temperature is used when on the primary or secondary side the
        # temperature difference is 0.0. It is set to 10.0 to ensure that maximum/nominal
        # flowrates and heat transport are set at realistic values.
        default_dt = 10.0
        dt_prim = params_t["Primary"]["T_supply"] - params_t["Primary"]["T_return"]
        dt_prim = dt_prim if dt_prim > 0.0 else default_dt
        params_t["Primary"]["dT"] = dt_prim
        max_heat_transport = params_t["Primary"]["T_supply"] * max_power / dt_prim

        q_nominal_prim = params_q["Primary"][
            "Q_nominal"
        ]  # max_power / (2 * self.cp * self.rho * (dt_prim))
        prim_heat = self._generic_heat_modifiers(
            self.include_head_loss_variables, q_nominal=q_nominal_prim
        )
        prim_heat.setdefault("HeatIn", {}).update(
            Heat=dict(min=-max_heat_transport, max=max_heat_transport, nominal=max_power / 2.0),
        )
        prim_heat.setdefault("HeatOut", {}).update(
            Heat=dict(min=-max_heat_transport, max=max_heat_transport, nominal=max_power / 2.0),
        )

        dt_sec = params_t["Secondary"]["T_supply"] - params_t["Secondary"]["T_return"]
        dt_sec = dt_sec if dt_sec > 0.0 else default_dt
        params_t["Secondary"]["dT"] = dt_sec

        q_nominal_sec = params_q["Secondary"][
            "Q_nominal"
        ]  # max_power / (2 * self.cp * self.rho * (dt_sec))
        sec_heat = self._generic_heat_modifiers(
            self.include_head_loss_variables, q_nominal=q_nominal_sec
        )
        sec_heat.setdefault("HeatIn", {}).update(
            Heat=dict(min=-max_heat_transport, max=max_heat_transport, nominal=max_power / 2.0),
        )
        sec_heat.setdefault("HeatOut", {}).update(
            Heat=dict(min=-max_heat_transport, max=max_heat_transport, nominal=max_power / 2.0),
        )
        params["Primary"] = {**params_t["Primary"], **params_q["Primary"], **prim_heat}
        params["Secondary"] = {
            **params_t["Secondary"],
            **params_q["Secondary"],
            **sec_heat,
        }

        if not asset.attributes["efficiency"]:
            efficiency = 1.0
        else:
            efficiency = asset.attributes["efficiency"]

        modifiers = dict(
            efficiency=efficiency,
            nominal=max_power / 2.0,
            Primary_heat=dict(min=0.0, max=max_power, nominal=max_power / 2.0),
            Secondary_heat=dict(min=0.0, max=max_power, nominal=max_power / 2.0),
            Heat_flow=dict(min=0.0, max=max_power, nominal=max_power / 2.0),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
            **params,
        )
        return HeatExchanger, modifiers

    def convert_heat_pump(self, asset: Asset) -> Tuple[
        Union[
            Type[AirWaterHeatPump], Type[AirWaterHeatPumpElec], Type[HeatPump], Type[HeatPumpElec]
        ],
        MODIFIERS,
    ]:
        """
        This function converts the HeatPump object in esdl to a set of modifiers that can be used in
        a pycml object. Most important:

            - Setting the COP of the heatpump
            - Setting the cap on the electrical power.
            - Setting a caps on the thermal power on both the primary and secondary side.
            - Setting the state (enabled, disabled, optional)
            - Setting the relevant temperatures.
            - Setting the relevant cost figures.

        Required ESDL fields:
            - power
            - COP
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - 2 InPorts and 2 OutPorts with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with temperature specified

        Optional ESDL fields:
            - efficiency
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            HeatPump class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {
            "HeatPump",
        }

        # In this case we only have the secondary side ports, here we assume a air-water HP
        if len(asset.in_ports) == 1 and len(asset.out_ports) == 1:
            # TODO: the power filled in at the heatpmp should always be the electric power, thus,
            # the max heat supply should be power*cop
            _, modifiers = self.convert_heat_source(asset)
            modifiers.update(elec_power_nominal=modifiers["Heat_source"]["max"])
            return AirWaterHeatPump, modifiers
        # In this case we only have the secondary side ports, here we assume a air-water HP elec
        if len(asset.in_ports) == 2 and len(asset.out_ports) == 1:
            return self.convert_air_water_heat_pump_elec(asset)

        if not asset.attributes["COP"]:
            raise _ESDLInputException(
                f"{asset.name} has no COP specified, this is required for the model"
            )
        else:
            cop = asset.attributes["COP"]

        power_secondary = self._get_asset_max_size_input(asset, "power")
        if not power_secondary:
            raise _ESDLInputException(f"{asset.name} has no power specified")
        else:
            power_electrical = power_secondary / cop

        params_t = self._supply_return_temperature_modifiers(asset)
        params_q = self._get_connected_q_nominal(asset)
        prim_heat = self._generic_heat_modifiers(
            self.include_head_loss_variables, q_nominal=params_q["Primary"]["Q_nominal"]
        )
        sec_heat = self._generic_heat_modifiers(
            self.include_head_loss_variables, q_nominal=params_q["Secondary"]["Q_nominal"]
        )

        params = {}
        params["Primary"] = {**params_t["Primary"], **params_q["Primary"], **prim_heat}
        params["Secondary"] = {**params_t["Secondary"], **params_q["Secondary"], **sec_heat}

        max_power_heat = power_secondary

        modifiers = dict(
            COP=cop,
            efficiency=asset.attributes["efficiency"] if asset.attributes["efficiency"] else 0.5,
            Power_elec=dict(min=0.0, max=power_electrical, nominal=power_electrical / 2.0),
            Primary_heat=dict(min=0.0, max=max_power_heat, nominal=max_power_heat / 2.0),
            Secondary_heat=dict(min=0.0, max=max_power_heat, nominal=max_power_heat / 2.0),
            Heat_flow=dict(min=0.0, max=max_power_heat, nominal=max_power_heat / 2.0),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
            **params,
        )
        if len(asset.in_ports) == 2:
            return HeatPump, modifiers
        elif len(asset.in_ports) == 3:
            return HeatPumpElec, modifiers

    def convert_heat_source(self, asset: Asset) -> Tuple[Type[HeatSource], MODIFIERS]:
        """
        This function converts the Source object in esdl to a set of modifiers that can be used in
        a pycml object. Most important:

            - Setting the CO2 emission coefficient in case this is specified as an KPI
            - Setting a caps on the thermal power.
            - In case of a GeothermalSource object we read the _aggregation count to model the
              number of doublets, we then assume that the power specified was also for one doublet
              and thus increase the thermal power caps.
            - Setting the state (enabled, disabled, optional)
            - Setting the relevant temperatures.
            - Setting the relevant cost figures.

        Required ESDL fields:
            - power
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with temperature specified

        Optional ESDL fields:
            - aggregationCount
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            Source class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {
            "GasHeater",
            "GenericProducer",
            "HeatProducer",
            "GeothermalSource",
            "ResidualHeatSource",
            "HeatPump",
            "ElectricBoiler",
        }

        aggregation_count = 0
        if asset.asset_type == "GeothermalSource":
            max_supply = asset.attributes["power"]
            aggregation_count = self._get_asset_max_size_input(asset, "aggregationCount")

            if not aggregation_count:
                logger.error(
                    f"{asset.asset_type} '{asset.name}' has no aggregation count specified."
                )
            assert int(aggregation_count) == aggregation_count and aggregation_count > 0

        else:
            max_supply = self._get_asset_max_size_input(asset, "power")

        if not max_supply:
            logger.error(f"{asset.asset_type} '{asset.name}' has no max power specified.")
        assert max_supply > 0.0

        min_temperature = asset.attributes.get("minTemperature", None)
        if min_temperature is not None:
            if min_temperature < 0.0:
                logger.error(f"'{asset.name}' must have a non-negative minimum temperature value.")
            assert min_temperature >= 0.0

        max_temperature = asset.attributes.get("maxTemperature", None)
        if max_temperature is not None:
            if max_temperature < 0.0:
                logger.error(f"'{asset.name}' must have a non-negative maximum temperature value.")
            assert max_temperature >= 0.0

        # get price per unit of energy,
        # assume cost of 1. if nothing is given (effectively milp loss minimization)
        # TODO: Use an attribute or use and KPI for CO2 coefficient of a source
        q_nominal = self._get_connected_q_nominal(asset)
        if isinstance(q_nominal, dict):
            q_nominal = q_nominal["Q_nominal"]

        modifiers = dict(
            Heat_source=dict(min=0.0, max=max_supply, nominal=max_supply / 2.0),
            **self._generic_modifiers(asset),
            **self._generic_heat_modifiers(
                self.include_head_loss_variables,
                0.0,
                max_supply,
                q_nominal,
                min_temperature,
                max_temperature,
            ),
            **self._supply_return_temperature_modifiers(asset),
            **self._rho_cp_modifiers,
            **self._get_cost_figure_modifiers(asset),
        )

        if asset.asset_type == "GeothermalSource":
            modifiers["nr_of_doublets"] = aggregation_count
            modifiers["Heat_source"] = dict(
                min=0.0,
                max=max_supply * aggregation_count,
                nominal=max_supply / 2.0,
            )
            modifiers["Heat_flow"] = dict(
                min=0.0,
                max=max_supply * aggregation_count,
                nominal=max_supply / 2.0,
            )
            try:
                modifiers["single_doublet_power"] = asset.attributes["single_doublet_power"]
            except KeyError:
                modifiers["single_doublet_power"] = max_supply
            # Note that the ESDL target flow rate is in kg/s, but we want m3/s
            try:
                modifiers["target_flow_rate"] = asset.attributes["flowRate"] / self.rho
            except KeyError:
                logger.warning(
                    f"{asset.asset_type} '{asset.name}' has no desired flow rate specified. "
                    f"'{asset.name}' will not be actuated in a constant manner"
                )
            modifiers["elec_power_nominal"] = max_supply
            modifiers["cop"] = asset.attributes["COP"] if asset.attributes["COP"] else 0.0
            if len(asset.in_ports) == 2:
                min_voltage = self._get_min_voltage(asset)
                i_max, i_nom = self._get_connected_i_nominal_and_max(asset)
                modifiers.update(
                    min_voltage=min_voltage,
                    ElectricityIn=dict(
                        Power=dict(min=0.0, max=max_supply, nominal=max_supply / 2.0),
                        I=dict(min=0.0, max=i_max, nominal=i_nom),
                        V=dict(min=min_voltage, nominal=min_voltage),
                    ),
                )
                return GeothermalSourceElec, modifiers
            else:
                return GeothermalSource, modifiers
        elif asset.asset_type == "HeatPump":
            modifiers["cop"] = asset.attributes["COP"]
            return AirWaterHeatPump, modifiers
        elif asset.asset_type == "GasHeater":
            efficiency = asset.attributes["efficiency"] if asset.attributes["efficiency"] else 1.0
            modifiers["efficiency"] = efficiency
            return HeatSourceGas, modifiers
        elif asset.asset_type == "ElectricBoiler":
            efficiency = asset.attributes["efficiency"] if asset.attributes["efficiency"] else 1.0
            modifiers["efficiency"] = efficiency
            return HeatSourceElec, modifiers
        else:
            return HeatSource, modifiers

    def convert_ates(self, asset: Asset) -> Tuple[Type[ATES], MODIFIERS]:
        """
        This function converts the ATES object in esdl to a set of modifiers that can be used in
        a pycml object. Most important:

            - Setting the milp loss coefficient based upon the efficiency. Here we assume that this
              efficiency is realized in 100 days.
            - Setting a caps on the thermal power.
            - Similar as for the geothermal source we use the aggregation count to model the amount
              of doublets.
            - Setting caps on the maximum stored energy where we assume that at maximum you can
              charge for 180 days at full power.
            - Setting the state (enabled, disabled, optional)
            - Setting the relevant temperatures.
            - Setting the relevant cost figures.

        Required ESDL fields:
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with temperature specified

        Optional ESDL fields:
            - max(Dis)ChargeRate
            - aquiferMidTemperature
            - aggregationCount
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            ATES class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {
            "ATES",
        }

        hfr_charge_max = asset.attributes.get("maxChargeRate", math.inf)
        hfr_discharge_max = asset.attributes.get("maxDischargeRate", math.inf)

        single_doublet_power = hfr_discharge_max

        # We assume the efficiency is realized over a period of 100 days
        efficiency = asset.attributes["dischargeEfficiency"]
        if not efficiency:
            efficiency = 0.7

        # TODO: temporary value for standard dT on which capacity is based, Q in m3/s
        temperatures = self._supply_return_temperature_modifiers(asset)
        dt = temperatures["T_supply"] - temperatures["T_return"]
        rho = self.rho
        cp = self.cp
        q_max_ates = hfr_discharge_max / (cp * rho * dt)

        aggregation_count = self._get_asset_max_size_input(asset, "aggregationCount")
        if not aggregation_count:
            logger.error(f"{asset.asset_type} '{asset.name}' has no aggregation count specified.")
        assert int(aggregation_count) == aggregation_count and aggregation_count > 0

        q_nominal = min(self._get_connected_q_nominal(asset), q_max_ates * aggregation_count)

        # discrete charging variables needs to be created if there are no flow direction
        # variables available
        include_disc_charge_var = (
            self.energy_system_options.get("heat_storage_charging_variables", False)
            or not self.flow_dir_var_required
        )
        modifiers = dict(
            Q=dict(
                min=-q_max_ates * aggregation_count,
                max=q_max_ates * aggregation_count,
                nominal=q_nominal,
            ),
            Heat_ates=dict(
                min=-hfr_charge_max * aggregation_count,
                max=hfr_discharge_max * aggregation_count,
                nominal=hfr_discharge_max / 2.0,
            ),
            single_doublet_power=single_doublet_power,
            heat_loss_coeff=(1.0 - efficiency ** (1.0 / 100.0)) / (3600.0 * 24.0),
            nr_of_doublets=aggregation_count,
            Stored_heat=dict(
                min=0.0,
                max=hfr_charge_max * aggregation_count * 180.0 * 24 * 3600.0,
                nominal=hfr_charge_max * aggregation_count * 30.0 * 24 * 3600.0,
            ),
            include_discrete_charge_var=include_disc_charge_var,
            **self._generic_modifiers(asset),
            **self._generic_heat_modifiers(
                self.include_head_loss_variables,
                -hfr_discharge_max * aggregation_count,
                hfr_charge_max * aggregation_count,
                q_nominal,
            ),
            **self._supply_return_temperature_modifiers(asset),
            **self._rho_cp_modifiers,
            **self._get_cost_figure_modifiers(asset),
        )

        # if no maxStorageTemperature is specified we assume a "regular" HT ATES model
        low_temp_ates_max_storage_temp_deg = 30.0
        if (
            asset.attributes["maxStorageTemperature"]
            and asset.attributes["maxStorageTemperature"] <= low_temp_ates_max_storage_temp_deg
        ):
            max_store_temp = asset.attributes["maxStorageTemperature"]
            get_potential_errors().add_potential_issue(
                MesidoAssetIssueType.COLD_ASSET_TYPE_NOT_SUPPORTED,
                asset.id,
                f"Asset named {asset.name}: For this ATES the maxStorageTemperature has been set to"
                f" {max_store_temp} degrees Celcius, please increase the value such that"
                f" maxStorageTemperature > {low_temp_ates_max_storage_temp_deg} degrees Celcius",
            )

            logger.warning(
                "ATES in use: WKO (koude-warmteopslag, cold and heat storage) since the"
                " maximum temperature has been specified to be <= 30 degrees Celcius"
            )

            return LowTemperatureATES, modifiers
        else:
            modifiers.update(
                dict(
                    T_amb=asset.attributes["aquiferMidTemperature"],
                    Temperature_ates=dict(
                        min=temperatures["T_return"],  # or potentially 0
                        max=temperatures["T_supply"],
                        nominal=temperatures["T_return"],
                    ),
                )
            )
            logger.warning(
                "ATES in use: High Temperature ATES since the maximum temperature has"
                " been specified to be > 30 degrees Celcius or not specified at all"
            )
            return ATES, modifiers

    def convert_control_valve(self, asset: Asset) -> Tuple[Type[ControlValve], MODIFIERS]:
        """
        This function converts the ControlValve object in esdl to a set of modifiers that can be
        used in a pycml object. Most important:

            - Setting the state (enabled, disabled, optional)
            - Setting the relevant temperatures.
            - Setting the relevant cost figures.

        Required ESDL fields:
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with temperature specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            ControlValve class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type == "Valve"

        q_nominal = self._get_connected_q_nominal(asset)

        modifiers = dict(
            **self._generic_modifiers(asset),
            **self._generic_heat_modifiers(self.include_head_loss_variables, q_nominal=q_nominal),
            **self._supply_return_temperature_modifiers(asset),
            **self._rho_cp_modifiers,
        )

        return ControlValve, modifiers

    def convert_check_valve(self, asset: Asset) -> Tuple[Type[CheckValve], MODIFIERS]:
        """
        This function converts the CheckValve object in esdl to a set of modifiers that can be
        used in a pycml object. Most important:

            - Setting the state (enabled, disabled, optional)
            - Setting the relevant temperatures.
            - Setting the relevant cost figures.

        Required ESDL fields:
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with temperature specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            CheckValve class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type == "CheckValve"

        q_nominal = self._get_connected_q_nominal(asset)

        modifiers = dict(
            **self._generic_modifiers(asset),
            **self._generic_heat_modifiers(self.include_head_loss_variables, q_nominal=q_nominal),
            **self._supply_return_temperature_modifiers(asset),
            **self._rho_cp_modifiers,
        )

        return CheckValve, modifiers

    def convert_electricity_demand(self, asset: Asset) -> Tuple[Type[ElectricityDemand], MODIFIERS]:
        """
        This function converts the ElectricityDemand object in esdl to a set of modifiers that can
        be used in a pycml object. Most important:

            - Setting the electrical power caps

        Required ESDL fields:
            - power
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with voltage specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            ElectricityDemand class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"ElectricityDemand", "Export"}

        max_demand = asset.attributes.get("power", math.inf)
        min_voltage = asset.in_ports[0].carrier.voltage
        i_max, i_nom = self._get_connected_i_nominal_and_max(asset)

        id_mapping = asset.in_ports[0].carrier.id

        modifiers = dict(
            min_voltage=min_voltage,
            id_mapping_carrier=id_mapping,
            elec_power_nominal=max_demand / 2.0,
            Electricity_demand=dict(max=max_demand, nominal=max_demand / 2.0),
            ElectricityIn=dict(
                Power=dict(min=0.0, max=max_demand, nominal=max_demand / 2.0),
                I=dict(min=0.0, max=i_max, nominal=i_nom),
                V=dict(min=min_voltage, nominal=min_voltage),
            ),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
        )

        return ElectricityDemand, modifiers

    def convert_import(self, asset: Asset) -> Tuple[Any, MODIFIERS]:
        """
        The definition of an Import asset, is an asset that imports energy, thus adds energy to
        the network, thereby it acts as a producer."
        """
        assert asset.asset_type in {"Import"}

        if isinstance(asset.out_ports[0].carrier, esdl.esdl.GasCommodity):
            return self.convert_gas_source(asset)
        elif isinstance(asset.out_ports[0].carrier, esdl.esdl.ElectricityCommodity):
            _, modifiers = self.convert_electricity_source(asset)
            return ElectricityImport, modifiers
        else:
            raise RuntimeError(
                f"Commodity of type {type(asset.out_ports[0].carrier)} for asset Import "
                f"{asset.name} cannot be converted"
            )

    def convert_export(self, asset: Asset) -> Tuple[Any, MODIFIERS]:
        """
        The definition of an Export asset, is an asset that exports energy from the network, thus
        extracts energy to the network, thereby it acts as a consumer."
        """
        assert asset.asset_type in {"Export"}

        if isinstance(asset.in_ports[0].carrier, esdl.esdl.GasCommodity):
            return self.convert_gas_demand(asset)
        elif isinstance(asset.in_ports[0].carrier, esdl.esdl.ElectricityCommodity):
            return self.convert_electricity_demand(asset)
        else:
            raise RuntimeError(
                f"Commodity of type {type(asset.in_ports[0].carrier)} for asset Export "
                f"{asset.name} cannot be converted"
            )

    def convert_electricity_source(self, asset: Asset) -> Tuple[Type[ElectricitySource], MODIFIERS]:
        """
        This function converts the ElectricitySource object in esdl to a set of modifiers that can
        be used in a pycml object. Most important:

            - Setting the electrical power caps

        Required ESDL fields:
            - power
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with voltage specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            ElectricitySource class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {
            "ElectricityProducer",
            "WindPark",
            "WindTurbine",
            "PVInstallation",
            "Import",
        }

        max_supply = asset.attributes.get(
            "power", math.inf
        )  # I think it would break with math.inf as input
        i_max, i_nom = self._get_connected_i_nominal_and_max(asset)
        v_min = asset.out_ports[0].carrier.voltage

        modifiers = dict(
            power_nominal=max_supply / 2.0,
            Electricity_source=dict(min=0.0, max=max_supply, nominal=max_supply / 2.0),
            ElectricityOut=dict(
                V=dict(min=v_min, nominal=v_min),
                I=dict(min=0.0, max=i_max, nominal=i_nom),
                Power=dict(min=0.0, max=max_supply, nominal=max_supply / 2.0),
            ),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
        )

        if asset.asset_type in ["ElectricityProducer", "Import"]:
            return ElectricitySource, modifiers
        if asset.asset_type in ["WindPark", "WindTurbine"]:
            return WindPark, modifiers
        if asset.asset_type == "PVInstallation":
            return SolarPV, modifiers

    def convert_electricity_storage(
        self, asset: Asset
    ) -> Tuple[Type[ElectricityStorage], MODIFIERS]:
        """
        This function converts the ElectricityStorage object in esdl to a set of modifiers that can
        be used in a pycml object. Most important:

        - Setting the electrical power caps

        Parameters:
            asset : The asset object with its properties.

        Returns:
            ElectricityStorage class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"Battery"}

        max_capacity = asset.attributes.get("capacity")
        i_max, i_nom = self._get_connected_i_nominal_and_max(asset)
        v_min = asset.in_ports[0].carrier.voltage
        max_charge = asset.attributes.get("maxChargeRate", max_capacity / 3600)
        max_discharge = asset.attributes.get("maxDischargeRate", max_capacity / 3600)
        discharge_efficiency = asset.attributes.get("dischargeEfficiency", 1)
        charge_efficiency = asset.attributes.get("chargeEfficiency", 1)

        modifiers = dict(
            charge_efficiency=charge_efficiency,
            discharge_efficiency=discharge_efficiency,
            min_voltage=v_min,
            max_capacity=max_capacity,
            Stored_electricity=dict(min=0.0, max=max_capacity),
            include_discrete_charge_var=self.energy_system_options.get(
                "electricity_storage_discrete_charge_variables", False
            ),
            ElectricityIn=dict(
                V=dict(min=v_min, nominal=v_min),
                I=dict(min=-i_max, max=i_max, nominal=i_nom),
                Power=dict(min=-max_discharge, max=max_charge, nominal=max_charge / 2.0),
            ),
            Effective_power_charging=dict(
                min=-max_discharge, max=max_charge, nominal=max_charge / 2.0
            ),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
        )

        return ElectricityStorage, modifiers

    def convert_electricity_node(self, asset: Asset) -> Tuple[Type[ElectricityNode], MODIFIERS]:
        """
        This function converts the ElectricityNode object in esdl to a set of modifiers that can be
        used in a pycml object. Most important:

            - Setting the number of connections

        Required ESDL fields:
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo (allowed to have multiple connections)
                - carrier with voltage specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            ElectricityNode class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"Bus"}

        sum_in = 0
        sum_out = 0

        node_carrier = None
        for x in asset.attributes["port"].items:
            if node_carrier is None:
                node_carrier = x.carrier.name
                nominal_voltage = x.carrier.voltage
            else:
                if node_carrier != x.carrier.name:
                    raise _ESDLInputException(
                        f"{asset.name} has multiple carriers mixing which is not allowed. "
                    )
            if isinstance(x, esdl.esdl.InPort):
                sum_in += len(x.connectedTo)
            if isinstance(x, esdl.esdl.OutPort):
                sum_out += len(x.connectedTo)

        modifiers = dict(
            voltage_nominal=nominal_voltage,
            n=sum_in + sum_out,
            state=self.get_state(asset),
        )

        return ElectricityNode, modifiers

    def convert_electricity_cable(self, asset: Asset) -> Tuple[Type[ElectricityCable], MODIFIERS]:
        """
        This function converts the ElectricityCable object in esdl to a set of modifiers that can be
        used in a pycml object. Most important:

            - Setting the length of the cable used for power loss computation.
            - setting the min and max current.

        Required ESDL fields:
            - length
            - capacity
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with voltage specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            ElectricityCable class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"ElectricityCable"}

        max_power = asset.attributes["capacity"]
        min_voltage = asset.in_ports[0].carrier.voltage
        max_current = max_power / min_voltage
        self._set_electricity_current_nominal_and_max(asset, max_current / 2.0, max_current)

        bi_direct = True if asset.attributes["assetType"] != "unidirectional" else False

        length = asset.attributes["length"]
        if length == 0.0:
            length = 10.0
            logger.warning(f"{asset.name} had a length of 0.0m, thus is set to " f"{length} meter")
        res_ohm_per_m = self._cable_get_resistance(asset)
        res_ohm = res_ohm_per_m * length

        min_current = -max_current if bi_direct else 0.0
        min_power = -max_power if bi_direct else 0.0

        modifiers = dict(
            max_current=max_current,
            min_voltage=min_voltage,
            nominal_current=max_current / 2.0,
            nominal_voltage=min_voltage,
            length=length,
            r=res_ohm,
            ElectricityOut=dict(
                V=dict(min=min_voltage, nominal=min_voltage),
                I=dict(min=min_current, max=max_current, nominal=max_current / 2.0),
                Power=dict(min=min_power, max=max_power, nominal=max_power / 2.0),
            ),
            ElectricityIn=dict(
                V=dict(min=min_voltage, nominal=min_voltage),
                I=dict(min=min_current, max=max_current, nominal=max_current / 2.0),
                Power=dict(min=min_power, max=max_power, nominal=max_power / 2.0),
            ),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
        )
        return ElectricityCable, modifiers

    def convert_transformer(self, asset: Asset) -> Tuple[Type[Transformer], MODIFIERS]:
        """
        This function converts the Transformer object in esdl to a set of modifiers that can be
        used in a pycml object. Most important:

            - Setting the length of the cable used for power loss computation.
            - setting the min and max current.

        Parameters:
            asset : The asset object with its properties.

        Returns:
            ElectricityCable class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"Transformer", "GenericConversion"}
        self._get_connected_i_nominal_and_max(asset)
        i_max_in, i_nom_in, i_max_out, i_nom_out = self._get_connected_i_nominal_and_max(asset)
        min_voltage_in = asset.in_ports[0].carrier.voltage
        min_voltage_out = asset.out_ports[0].carrier.voltage
        max_power = min_voltage_in * i_max_in

        modifiers = dict(
            power_nominal=max_power / 2.0,
            min_voltage=min_voltage_in,
            ElectricityIn=dict(
                V=dict(min=min_voltage_in, nominal=min_voltage_in),
                I=dict(min=0.0, max=i_max_in, nominal=i_nom_in),
                Power=dict(min=0.0, max=max_power, nominal=max_power / 2.0),
            ),
            ElectricityOut=dict(
                V=dict(nominal=min_voltage_out),
                I=dict(min=0.0, max=i_max_out, nominal=i_nom_out),
                Power=dict(min=0.0, max=max_power, nominal=max_power / 2.0),
            ),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
        )
        return Transformer, modifiers

    def convert_gas_demand(self, asset: Asset) -> Tuple[Type[GasDemand], MODIFIERS]:
        """
        This function converts the GasDemand object in esdl to a set of modifiers that can be
        used in a pycml object. Most important:

            - Setting a cap on the mass flow produced.
            - Setting the state (enabled, disabled, optional)
            - Setting the relevant cost figures.


        Required ESDL fields:
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with pressure specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            GasDemand class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"GasDemand", "Export"}

        id_mapping = asset.in_ports[0].carrier.id
        # DO not remove due usage in future
        # hydrogen_specfic_energy = 20.0 / 1.0e6
        specific_energy = get_energy_content(asset.name, asset.in_ports[0].carrier)  # J/kg
        # TODO: the value being used is the internal energy and not the HHV (higher
        #  heating value) for hydrogen, therefore it does not represent the energy per weight.
        #  This still needs to be updated
        density = get_density(asset.name, asset.in_ports[0].carrier)
        pressure = asset.in_ports[0].carrier.pressure * 1.0e5
        q_nominal = self._get_connected_q_nominal(asset)
        q_max = self._get_connected_q_max(asset)
        # [g/s] = [J/s] * [J/kg]^-1 *1000
        max_mass_flow_g_per_s = min(
            asset.attributes["power"] / specific_energy * 1000.0, q_max * density
        )
        mass_flow_nominal_g_per_s = min(q_nominal * density, max_mass_flow_g_per_s / 2)

        modifiers = dict(
            Q_nominal_gas=q_nominal,
            id_mapping_carrier=id_mapping,
            # Gas_demand_mass_flow=dict(min=0., max=asset.attributes["power"]
            # *hydrogen_specfic_energy),
            density=density,
            GasIn=dict(
                Q=dict(min=0.0, nominal=q_nominal),
                mass_flow=dict(nominal=mass_flow_nominal_g_per_s, max=max_mass_flow_g_per_s),
                Hydraulic_power=dict(min=0.0, max=0.0, nominal=q_nominal * pressure),
            ),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
        )

        return GasDemand, modifiers

    def convert_gas_source(self, asset: Asset) -> Tuple[Type[GasSource], MODIFIERS]:
        """
        This function converts the GasDemand object in esdl to a set of modifiers that can be
        used in a pycml object. Most important:

            - Setting a cap on the mass flow produced.
            - Setting the state (enabled, disabled, optional)
            - Setting the relevant cost figures.

        Required ESDL fields:
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with pressure specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            GasDemand class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"GasProducer", "Import"}

        q_nominal = self._get_connected_q_nominal(asset)
        density_value = get_density(asset.name, asset.out_ports[0].carrier)
        pressure = asset.out_ports[0].carrier.pressure * 1.0e5
        # J/kg #TODO: is not the HHV for hydrogen, so is off
        specific_energy = get_energy_content(asset.name, asset.out_ports[0].carrier)
        # [g/s] = [J/s] * [J/kg]^-1 *1000
        max_mass_flow_g_per_s = asset.attributes["power"] / specific_energy * 1000.0

        bounds_nominals_mass_flow_g_per_s = dict(
            min=0.0,
            max=min(self._get_connected_q_max(asset) * density_value, max_mass_flow_g_per_s),
            nominal=q_nominal * density_value,
        )

        modifiers = dict(
            Q_nominal=q_nominal,
            density=density_value,
            Gas_source_mass_flow=bounds_nominals_mass_flow_g_per_s,
            GasOut=dict(
                Q=dict(nominal=q_nominal),
                mass_flow=bounds_nominals_mass_flow_g_per_s,
                Hydraulic_power=dict(nominal=q_nominal * pressure),
            ),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
        )

        return GasSource, modifiers

    def convert_electrolyzer(self, asset: Asset) -> Tuple[Type[Electrolyzer], MODIFIERS]:
        """
        This function converts the Electrolyzer object in esdl to a set of modifiers that can be
        used in a pycml object.

        Required ESDL fields:
            - power
            - minLoad
            - maxLoad
            - effMinLoad
            - effMaxLoad
            - efficiency
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with voltage/pressure specified

        Optional ESDL fields:
            - technicalLifetime
            - powerFactor
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            Electrolyzer class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"Electrolyzer"}

        i_max, i_nom = self._get_connected_i_nominal_and_max(asset)
        v_min = asset.in_ports[0].carrier.voltage
        max_power = asset.attributes.get("power", math.inf)
        min_load = float(asset.attributes["minLoad"])
        max_load = float(asset.attributes["maxLoad"])
        if not max_power == max_load:
            max_power = max_load
            logger.warning(
                f"The maximum load and the power of the electrolyzer did not match for "
                f"{asset.name}. The maximum load of {max_load}W is now used as maximum "
                f"power."
            )
        eff_min_load = asset.attributes["effMinLoad"]  # Wh/g
        eff_max_load = asset.attributes["effMaxLoad"]  # Wh/g
        eff_max = asset.attributes["efficiency"]  # Wh/g

        power_factor = (
            asset.attributes["powerFactor"] if asset.attributes["powerFactor"] != 0.0 else 2.5
        )

        def equations(x):
            a, b, c = x
            eq1 = a / min_load + b * min_load + c - eff_min_load
            eq2 = a / max_load + b * max_load + c - eff_max_load
            eq3 = a / (min_load * power_factor) + b * (min_load * power_factor) + c - eff_max
            return [eq1, eq2, eq3]

        # Here we approximate the efficiency curve of the electrolyzer with the function:
        # 1/eff = a/P_e + b*P_e + c. We find the coefficients with a simple solve function.
        # At the moment we abbuse the efficiency attribute of esdl to quantify the maximum
        # operational efficiency.
        a, b, c = fsolve(equations, (0, 0, 0))

        q_nominal = self._get_connected_q_nominal(asset)
        density = get_density(asset.name, asset.out_ports[0].carrier)
        # [g/s] = [W] * [kWh/kg]^-1 * 1/3600 = [g/h] * 1/3600
        mass_flow_max_g_per_s = max_power / eff_max_load / 3600
        mass_flow_nominal_g_per_s = min(density * q_nominal, mass_flow_max_g_per_s / 2)

        modifiers = dict(
            min_voltage=v_min,
            a_eff_coefficient=a,
            b_eff_coefficient=b,
            c_eff_coefficient=c,
            minimum_load=min_load,
            nominal_power_consumed=max_power / 2.0,
            nominal_gass_mass_out=mass_flow_nominal_g_per_s,
            Q_nominal=q_nominal,
            density=density,
            efficiency=eff_max,
            include_asset_is_switched_on=self.energy_system_options["include_asset_is_switched_on"],
            electrolyzer_efficiency_option=self.energy_system_options["electrolyzer_efficiency"],
            GasOut=dict(
                Q=dict(
                    min=0.0,
                    max=self._get_connected_q_max(asset),
                    nominal=q_nominal,
                ),
                mass_flow=dict(nominal=mass_flow_nominal_g_per_s, max=mass_flow_max_g_per_s),
            ),
            ElectricityIn=dict(
                Power=dict(min=0.0, max=max_power, nominal=max_power / 2.0),
                I=dict(min=0.0, max=i_max, nominal=i_nom),
                V=dict(min=v_min, nominal=v_min),
            ),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
        )

        return Electrolyzer, modifiers

    def convert_gas_tank_storage(self, asset: Asset) -> Tuple[Type[GasTankStorage], MODIFIERS]:
        """
        This function converts the GasTankStorage object in esdl to a set of modifiers that can be
        used in a pycml object.

        Required ESDL fields:
            - workingVolume
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with pressure specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            GasTankStorage class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"GasStorage"}

        # DO not remove due usage in future
        # hydrogen_specific_energy = 20.0 / 1.0e6  # kg/Wh
        q_nominal = self._get_connected_q_nominal(asset)
        density = get_density(asset.name, asset.in_ports[0].carrier)
        pressure = asset.in_ports[0].carrier.pressure * 1.0e5

        modifiers = dict(
            Q_nominal=q_nominal,
            density=density,
            volume=asset.attributes["workingVolume"],
            discharge_var=self.energy_system_options.get("gas_storage_discharge_variables", False),
            # Gas_tank_flow=dict(min=-hydrogen_specific_energy*asset.attributes["maxDischargeRate"],
            # max=hydrogen_specific_energy*asset.attributes["maxChargeRate"]),
            # TODO: Fix -> Gas network is currenlty non-limiting, mass flow is decoupled from the
            # volumetric flow
            # Gas_tank_flow=dict(
            #     min=-self._get_connected_q_max(asset), max=self._get_connected_q_max(asset),
            #     nominal=self._get_connected_q_nominal(asset),
            # )
            GasIn=dict(
                Q=dict(nominal=q_nominal),
                mass_flow=dict(nominal=q_nominal * density),
                Hydraulic_power=dict(nominal=q_nominal * pressure),
            ),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
        )

        return GasTankStorage, modifiers

    def convert_gas_substation(self, asset: Asset) -> Tuple[Type[GasSubstation], MODIFIERS]:
        """
        This function converts the PressureReducingValve object in esdl to a set of modifiers that
        can be used in a pycml object.

        Required ESDL fields:
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with pressure specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            GasSubstation class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"GasConversion", "PressureReducingValve"}

        q_nom_in, q_nom_out = self._get_connected_q_nominal(asset)
        density_in = get_density(asset.name, asset.in_ports[0].carrier)
        density_out = get_density(asset.name, asset.out_ports[0].carrier)
        pressure_in = asset.in_ports[0].carrier.pressure * 1.0e5
        pressure_out = asset.out_ports[0].carrier.pressure * 1.0e5

        assert density_in >= density_out

        modifiers = dict(
            Q_nominal_in=q_nom_in,
            Q_nominal_out=q_nom_out,
            density_in=density_in,
            density_out=density_out,
            GasIn=dict(
                Q=dict(nominal=q_nom_in),
                mass_flow=dict(nominal=q_nom_in * density_in),
                Hydraulic_power=dict(nominal=q_nom_in * pressure_in),
            ),
            GasOut=dict(
                Q=dict(nominal=q_nom_out),
                mass_flow=dict(nominal=q_nom_out * density_out),
                Hydraulic_power=dict(nominal=q_nom_out * pressure_out),
            ),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
        )

        return GasSubstation, modifiers

    def convert_compressor(self, asset: Asset) -> Tuple[Type[Compressor], MODIFIERS]:
        """
        This function converts the Compressor object in esdl to a set of modifiers that can be
        used in a pycml object.

        Required ESDL fields:
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with pressure specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            Compressor class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"Compressor"}

        q_nom_in, q_nom_out = self._get_connected_q_nominal(asset)
        density_in = get_density(asset.name, asset.in_ports[0].carrier)
        density_out = get_density(asset.name, asset.out_ports[0].carrier)
        pressure_in = asset.in_ports[0].carrier.pressure * 1.0e5
        pressure_out = asset.out_ports[0].carrier.pressure * 1.0e5

        assert density_out >= density_in

        modifiers = dict(
            Q_nominal_in=q_nom_in,
            Q_nominal_out=q_nom_out,
            density_in=density_in,
            density_out=density_out,
            GasIn=dict(
                Q=dict(nominal=q_nom_in),
                mass_flow=dict(nominal=q_nom_in * density_in),
                Hydraulic_power=dict(nominal=q_nom_in * pressure_in),
            ),
            GasOut=dict(
                Q=dict(nominal=q_nom_out),
                mass_flow=dict(nominal=q_nom_out * density_out),
                Hydraulic_power=dict(nominal=q_nom_out * pressure_out),
            ),
            **self._generic_modifiers(asset),
            **self._get_cost_figure_modifiers(asset),
        )

        return Compressor, modifiers

    def convert_heat_source_gas(
        self, asset: Asset
    ) -> Tuple[Union[Type[HeatSourceGas], Type[GasHeatSourceGas]], MODIFIERS]:
        """
        This function converts the GasHeater object in esdl to a set of modifiers that can be
        used in a pycml object.

        Required ESDL fields:
            - efficiency
            - power
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with pressure/temperature specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            GasBoiler class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"GasHeater"}

        max_supply = None
        is_one_in_port = True if len(asset.in_ports) == 1 else False
        if is_one_in_port:
            max_supply = self._get_asset_max_size_input(asset, "power")
        else:
            # TODO: range constraint to be added instead of using this value for OPTIONAL asset
            # The implementation of range constraints has not been tested for assets with more
            # than one port, this should still be done. We need to be sure to check the proper
            # quantity is used.
            max_supply = asset.attributes["power"]

        if not max_supply:
            logger.error(f"{asset.asset_type} '{asset.name}' has no max power specified. ")
        assert max_supply > 0.0

        _, modifiers = self.convert_heat_source(asset)

        density_gas_no_carrier = get_density(
            asset.name, None, temperature_degrees_celsius=20.0, pressure_pa=8.0 * 1.01325 * 1.0e5
        )

        density_normal_no_carrier = get_density(
            asset.name, None, temperature_degrees_celsius=0.0, pressure_pa=1.01325 * 1.0e5
        )

        energy_content_no_carrier = get_energy_content(asset.name, None)

        # Todo: usually _get_connected_q_nominal() function in asset_to_component_base.py is
        #  used to define q_nominal_gas variable. _get_connected_q_nominal() function requires
        #  a carrier with GasCommodity as an input. However, hear_source_gas asset has no
        #  carrier with gas commodity. Hence, q_nominal_gas_no_carrier is defined from the
        #  maximum power that GasHeater asset can produce. Later we can consider to move
        #  q_nominal_gas definition into _get_connected_q_nominal() function.
        q_nominal_gas_no_carrier = (max_supply / modifiers["efficiency"]) / (
            density_gas_no_carrier * energy_content_no_carrier / 1000.0
        )
        modifiers.update(
            dict(
                density=density_gas_no_carrier,
                density_normal=density_normal_no_carrier,
                energy_content=energy_content_no_carrier,
                Q_nominal_gas=q_nominal_gas_no_carrier,
            )
        )
        if is_one_in_port:
            return HeatSourceGas, modifiers

        id_mapping = asset.in_ports[0].carrier.id

        for port in asset.in_ports:
            if isinstance(port.carrier, esdl.GasCommodity):
                density = get_density(asset.name, port.carrier)
                density_normal = get_density(
                    asset.name,
                    port.carrier,
                    temperature_degrees_celsius=0.0,
                    pressure_pa=1.01325 * 1.0e5,
                )
                energy_content = get_energy_content(asset.name, port.carrier)

        # TODO: CO2 coefficient

        q_nominals = self._get_connected_q_nominal(asset)

        modifiers.update(
            dict(
                id_mapping_carrier=id_mapping,
                density=density,
                density_normal=density_normal,
                energy_content=energy_content,
                GasIn=dict(Q=dict(min=0.0, nominal=q_nominals["Q_nominal_gas"])),
                Q_nominal_gas=q_nominals["Q_nominal_gas"],
            )
        )

        return GasHeatSourceGas, modifiers

    def convert_co_generation(self, asset: Asset) -> Tuple[Type[CoGeneration], MODIFIERS]:
        """
        Convert a co generation asset of which CHP is a subclass with heat, electricity and
        optional gas ports.
        """
        assert asset.asset_type in {"CHP"}

        heat_in_port = None
        heat_out_port = None
        elec_out_port = None
        gas_in_port = None

        for port in asset.in_ports:
            if isinstance(port.carrier, esdl.HeatCommodity):
                heat_in_port = port
            elif isinstance(port.carrier, esdl.GasCommodity):
                gas_in_port = port

        for port in asset.out_ports:
            if isinstance(port.carrier, esdl.HeatCommodity):
                heat_out_port = port
            elif isinstance(port.carrier, esdl.ElectricityCommodity):
                elec_out_port = port

        if heat_in_port is None or heat_out_port is None or elec_out_port is None:
            raise _ESDLInputException(
                f"{asset.name} must have one heat in-port, one heat out-port and one electricity "
                "out-port"
            )

        max_heat_watt = self._get_asset_max_size_input(asset, "power")
        if not max_heat_watt:
            logger.error(f"{asset.asset_type} '{asset.name}' has no max power specified.")
        assert max_heat_watt > 0.0

        efficiency = asset.attributes.get("efficiency", 1.0)
        heat_to_elec_ratio = asset.attributes.get("HERatio", 1.0)
        if not 0.0 < efficiency <= 1.0:
            raise _ESDLInputException(
                f"{asset.name} must have an efficiency greater than 0 and at most 1"
            )
        if heat_to_elec_ratio <= 0.0:
            raise _ESDLInputException(f"{asset.name} must have a positive HERatio")

        temperature_modifiers = self._supply_return_temperature_modifiers(asset)
        supply_temperature = temperature_modifiers["T_supply"]
        return_temperature = temperature_modifiers["T_return"]

        delta_t = supply_temperature - return_temperature
        if delta_t <= 0.0:
            raise _ESDLInputException(
                f"{asset.name} supply temperature must be greater than its return temperature"
            )

        heat_connected_port = heat_out_port.connectedTo[0]
        heat_q_nominal_m3_s = self._port_to_q_nominal.get(heat_connected_port, None)
        if not heat_q_nominal_m3_s:
            heat_q_nominal_m3_s = max_heat_watt / (self.rho * self.cp * delta_t)

        electric_max_w = max_heat_watt / heat_to_elec_ratio
        electric_connected_port = elec_out_port.connectedTo[0]
        min_voltage_v = elec_out_port.carrier.voltage
        i_max = self._port_to_i_max.get(electric_connected_port, electric_max_w / min_voltage_v)
        i_nom = self._port_to_i_nominal.get(
            electric_connected_port, electric_max_w / min_voltage_v / 2.0
        )

        modifiers = dict(
            efficiency=efficiency,
            HERatio=heat_to_elec_ratio,
            power_nominal=electric_max_w / 2.0,
            Heat_source=dict(min=0.0, max=max_heat_watt, nominal=max_heat_watt / 2.0),
            Electricity_source=dict(min=0.0, max=electric_max_w, nominal=electric_max_w / 2.0),
            ElectricityOut=dict(
                Power=dict(min=0.0, max=electric_max_w, nominal=electric_max_w / 2.0),
                I=dict(min=0.0, max=i_max, nominal=i_nom),
                V=dict(min=min_voltage_v, nominal=min_voltage_v),
            ),
            **self._generic_modifiers(asset),
            **self._generic_heat_modifiers(
                self.include_head_loss_variables, 0.0, max_heat_watt, heat_q_nominal_m3_s
            ),
            **self._get_cost_figure_modifiers(asset),
            **temperature_modifiers,
        )

        if gas_in_port is not None:
            gas_carrier = gas_in_port.carrier
            gas_density_g_m3 = get_density(asset.name, gas_carrier)
            gas_energy_content_j_kg = get_energy_content(asset.name, gas_carrier)
            pressure_pa = gas_carrier.pressure * 1.0e5

            gas_mass_flow_max_g_s = (
                (max_heat_watt + electric_max_w) / efficiency / gas_energy_content_j_kg * 1000.0
            )
            gas_q_nominal_m3_s = self._port_to_q_nominal.get(gas_in_port.connectedTo[0], None)
            if not gas_q_nominal_m3_s:
                gas_q_nominal_m3_s = gas_mass_flow_max_g_s / gas_density_g_m3

            modifiers.update(
                dict(
                    id_mapping_carrier=gas_carrier.id,
                    density=gas_density_g_m3,
                    energy_content=gas_energy_content_j_kg,
                    Q_nominal_gas=gas_q_nominal_m3_s,
                    GasIn=dict(
                        Q=dict(min=0.0, nominal=gas_q_nominal_m3_s),
                        mass_flow=dict(
                            nominal=gas_mass_flow_max_g_s / 2.0,
                            max=gas_mass_flow_max_g_s,
                        ),
                        Hydraulic_power=dict(nominal=gas_q_nominal_m3_s * pressure_pa),
                    ),
                )
            )
        else:
            modifiers["include_gas_in_port"] = False
            raise _ESDLInputException(
                "Co generation unit without a Gas InPort is not yet " "supported."
            )

        return CoGeneration, modifiers

    def convert_heat_source_elec(
        self, asset: Asset
    ) -> Tuple[Union[Type[HeatSourceElec], Type[ElecHeatSourceElec]], MODIFIERS]:
        """
        This function converts the ElectricBoiler object in esdl to a set of modifiers that can be
        used in a pycml object.

        Required ESDL fields:
            - power
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with voltage/temperature specified

        Optional ESDL fields:
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            GasBoiler class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"ElectricBoiler"}

        max_supply = None
        is_one_in_port = True if len(asset.in_ports) == 1 else False
        if is_one_in_port:
            max_supply = self._get_asset_max_size_input(asset, "power")
        else:  # TODO: range constraint to be added instead of using this value for OPTIONAL asset
            max_supply = asset.attributes["power"]

        if not max_supply:
            logger.error(f"{asset.asset_type} '{asset.name}' has no max power specified. ")
        assert max_supply > 0.0

        _, modifiers = self.convert_heat_source(asset)
        modifiers["elec_power_nominal"] = max_supply
        if is_one_in_port:
            return HeatSourceElec, modifiers

        id_mapping = asset.in_ports[0].carrier.id

        # TODO: CO2 coefficient

        q_nominal = self._get_connected_q_nominal(asset)
        min_voltage = self._get_min_voltage(asset)
        i_max, i_nom = self._get_connected_i_nominal_and_max(asset)

        modifiers.update(
            dict(
                id_mapping_carrier=id_mapping,
                ElectricityIn=dict(
                    Power=dict(min=0.0, max=max_supply, nominal=max_supply / 2.0),
                    I=dict(min=0.0, max=i_max, nominal=i_nom),
                    V=dict(min=min_voltage, nominal=min_voltage),
                ),
                min_voltage=min_voltage,
                **self._generic_heat_modifiers(
                    self.include_head_loss_variables, 0.0, max_supply, q_nominal["Q_nominal"]
                ),
            )
        )

        return ElecHeatSourceElec, modifiers

    def convert_air_water_heat_pump_elec(
        self, asset: Asset
    ) -> Tuple[AirWaterHeatPumpElec, MODIFIERS]:
        """
        This function converts the ElectricBoiler object in esdl to a set of modifiers that can be
        used in a pycml object.

        Required ESDL fields:
            - power
            - id (this id must be unique)
            - name (this name must be unique)
            - xsi:type
            - State
            - InPort and OutPort with:
                - xsi:type
                - id
                - name
                - connectedTo
                - carrier with voltage/temperature specified

        Optional ESDL fields:
            - COP
            - technicalLifetime
            - CostInformation: discountRate
            - CostInformation: marginalCost
            - CostInformation: installationCost
            - CostInformation: investmentCost
            - CostInformation: fixedOperationalCost
            - CostInformation: variableOperationalCost

        Parameters:
            asset : The asset object with its properties.

        Returns:
            AirWaterHeatPumpElec class with modifiers:
                {automatically_add_modifiers_here}
        """
        assert asset.asset_type in {"HeatPump"}

        get_potential_errors().add_potential_issue(
            MesidoAssetIssueType.ELECT_ASSET_TYPE_NOT_SUPPORTED,
            asset.id,
            f"Asset named {asset.name}: This is an asset that includes electricity and it should be"
            " replaced with a supported asset",
        )

        max_supply = asset.attributes["power"]

        if not max_supply:
            logger.error(f"{asset.asset_type} '{asset.name}' has no max power specified. ")
        assert max_supply > 0.0

        id_mapping = asset.in_ports[0].carrier.id

        # TODO: CO2 coefficient

        q_nominal = self._get_connected_q_nominal(asset)
        min_voltage = self._get_min_voltage(asset)
        i_max, i_nom = self._get_connected_i_nominal_and_max(asset)
        cop = asset.attributes["COP"] if asset.attributes["COP"] else 1.0

        modifiers = dict(
            Heat_source=dict(min=0.0, max=max_supply, nominal=max_supply / 2.0),
            id_mapping_carrier=id_mapping,
            ElectricityIn=dict(
                Power=dict(min=0.0, max=max_supply, nominal=max_supply / 2.0),
                I=dict(min=0.0, max=i_max, nominal=i_nom),
                V=dict(min=min_voltage, nominal=min_voltage),
            ),
            min_voltage=min_voltage,
            elec_power_nominal=max_supply,
            cop=cop,
            **self._generic_modifiers(asset),
            **self._generic_heat_modifiers(
                self.include_head_loss_variables, 0.0, max_supply, q_nominal["Q_nominal"]
            ),
            **self._supply_return_temperature_modifiers(asset),
            **self._rho_cp_modifiers,
            **self._get_cost_figure_modifiers(asset),
        )

        return AirWaterHeatPumpElec, modifiers


class ESDLHeatModel(_ESDLModelBase):
    """
    This class is used to convert the esdl Assets to PyCML assets this class only exists to specify
    the specific objects used in the conversion step. Note there is no __init__ in the base class.
    This probably could be standardized in that case this class would become obsolete.
    """

    def __init__(
        self,
        assets: Dict[str, Asset],
        name_to_id_map: Dict[str, str],
        converter_class=AssetToHeatComponent,
        esdl_version=str,
        esdl_ranged_constraint_usage=bool,
        **kwargs,
    ):
        super().__init__(None)

        converter = converter_class(
            **{
                **kwargs,
                **{
                    "primary_port_name_convention": self.primary_port_name_convention,
                    "secondary_port_name_convention": self.secondary_port_name_convention,
                    "energy_system_esdl_version": esdl_version,
                    "esdl_ranged_constraint_usage": esdl_ranged_constraint_usage,
                    "esdl_assets": assets,
                },
            }
        )

        self._esdl_convert(converter, assets, name_to_id_map, "MILP")
