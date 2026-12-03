import datetime
import json
import logging
import numbers
import os
import sys
import traceback
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Dict, Union

import esdl
from esdl.profiles.datatableprofilemanager import DataTableProfileManager
from esdl.profiles.profile_utils import (
    append_values_to_date_time_profile,
    close_db_connections,
    create_data_table_profile,
    create_date_time_profile,
    create_time_series_profile,
    save_data_table_profiles_to_database,
)

import mesido.esdl.esdl_parser
from mesido.constants import GRAVITATIONAL_CONSTANT
from mesido.esdl.edr_pipe_class import EDRPipeClass
from mesido.esdl.esdl_mixin import DBAccessType, ESDLOutputProfilesType
from mesido.financial_mixin import calculate_annuity_factor
from mesido.network_common import NetworkSettings
from mesido.pipe_class import TRACE_TO_SINGLE_PIPE_COST_FACTOR
from mesido.post_processing.post_processing_utils import pipe_pressure, pipe_velocity
from mesido.workflows.utils.helpers import _sort_numbered

import numpy as np

import pandas as pd

from rtctools._internal.alias_tools import AliasDict
from rtctools.optimization.timeseries import Timeseries

logger = logging.getLogger("mesido")

OUTPUT_TIMESERIESPROFILE_TIME_STEP_SECONDS = 3600


class ScenarioOutput:
    __optimized_energy_system_handler = None

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.model_folder = kwargs.get("model_folder")
        self.output_folder = kwargs.get("output_folder")
        self.esdl_file_name = kwargs.get("esdl_file_name", "ESDL_file.esdl")
        # Settings for DataTableProfile when writing out result profile data to it
        # Default settings
        self.username = None
        self.password = None
        self.esdl_output_profiles_type = kwargs.get("esdl_output_profiles_type", None)
        self.write_esdl_profiles_to_db = self.esdl_output_profiles_type in [
            ESDLOutputProfilesType.POSTGRESQL,
            ESDLOutputProfilesType.INFLUXDB,
        ]

        base_error_string = "Missing database setting for writing result profile data:"
        try:
            if self.esdl_output_profiles_type is not None and not isinstance(
                self.esdl_output_profiles_type, ESDLOutputProfilesType
            ):
                logger.error(
                    "Current setting of esdl_output_profiles_type is: "
                    f"{self.esdl_output_profiles_type} and it should be None "
                    "or a value of ESDLOutputProfilesType"
                )
                sys.exit(1)

            if self.esdl_output_profiles_type:
                database_connection_write = self._database_credentials.get(DBAccessType.WRITE, [])

                if len(database_connection_write) == 0:
                    logger.error("The connections settings for writing to a database is empty")
                    sys.exit(1)
                elif len(database_connection_write) > 1:
                    logger.error(
                        "Multiple connections have been specified for writing to a database;"
                        " currently only one connection is supported"
                    )
                    sys.exit(1)
                else:
                    database_connection_input = database_connection_write[0]
                try:
                    self.host = database_connection_input["host"]
                    if len(self.host) == 0:
                        logger.error(
                            "Current setting of host is an empty string and it should"
                            " be the name of the host"
                        )
                        sys.exit(1)
                except KeyError:
                    logger.error(f"{base_error_string} host")
                    sys.exit(1)
                try:
                    self.port = database_connection_input["port"]
                    if not isinstance(self.port, int):
                        logger.error(
                            "Current setting of port is: "
                            f"{self.port} and it should be set to int value (port number)"
                        )
                        sys.exit(1)
                except KeyError:
                    logger.error(f"{base_error_string} port")
                    sys.exit(1)
                try:
                    self.username = database_connection_input["username"]
                except KeyError:
                    logger.error(f"{base_error_string} username")
                    sys.exit(1)
                try:
                    self.password = database_connection_input["password"]
                except KeyError:
                    logger.error(f"{base_error_string} password")
                    sys.exit(1)
                try:
                    self.ssl = database_connection_input["ssl"]
                    if self.ssl not in [True, False]:
                        logger.error(
                            "Current setting of ssl is: "
                            f"{self.ssl} and it should be set to True or False"
                        )
                        sys.exit(1)
                except KeyError:
                    logger.error(f"{base_error_string} ssl")
                    sys.exit(1)
                try:
                    self.verify_ssl = database_connection_input["verify_ssl"]
                    if self.verify_ssl not in [True, False]:
                        logger.error(
                            "Current setting of verify_ssl is: "
                            f"{self.verify_ssl} and it should be set to True or False"
                        )
                        sys.exit(1)
                except KeyError:
                    logger.error(f"{base_error_string} verify_ssl")
                    sys.exit(1)

                if self.esdl_output_profiles_type == ESDLOutputProfilesType.POSTGRESQL:
                    try:
                        pg_timeseries_database = database_connection_input["database"]
                        if (
                            pg_timeseries_database is None
                            or len(pg_timeseries_database.strip()) == 0
                        ):
                            logger.error(
                                "Current setting of database name is not set or an empty string."
                                " It should be the name of the target database when writing"
                                " to PostgreSQL."
                            )
                            sys.exit(1)
                        self.pg_timeseries_database = pg_timeseries_database.strip()
                    except KeyError:
                        logger.error(f"{base_error_string} database")
                        sys.exit(1)
        except KeyError:
            # Not writing out to a influxdb, so no settings are requried
            pass

    def get_optimized_esh(self):
        return self.__optimized_energy_system_handler

    def _resample_profile_data_to_fixed_timestep(self, profile_data):
        """
        Resample the profile data to a fixed timestep defined by
        OUTPUT_TIMESERIESPROFILE_TIME_STEP_SECONDS using a staircase (zero-order hold) method.

        Parameters
        ----------
        profile_data : list of tuples
            Each tuple contains a datetime and a corresponding value.

        Returns
        -------
        list
            Resampled values at the fixed timestep.
        """
        if not profile_data:
            return []

        sorted_profile_data = sorted(profile_data, key=lambda row: row[0])
        step = datetime.timedelta(seconds=OUTPUT_TIMESERIESPROFILE_TIME_STEP_SECONDS)

        start_datetime = sorted_profile_data[0][0]
        end_datetime = sorted_profile_data[-1][0]
        duration_seconds = (end_datetime - start_datetime).total_seconds()
        n_steps = int(np.ceil(duration_seconds / OUTPUT_TIMESERIESPROFILE_TIME_STEP_SECONDS)) + 1

        values = []
        row_index = 0
        latest_value = sorted_profile_data[0][1]

        for step_index in range(n_steps):
            target_datetime = start_datetime + step_index * step
            while (
                row_index + 1 < len(sorted_profile_data)
                and sorted_profile_data[row_index + 1][0] <= target_datetime
            ):
                row_index += 1
                latest_value = sorted_profile_data[row_index][1]

            values.append(latest_value)

        return values

    def _write_html_output(self, template_name="mpc_buffer_sizing_output"):
        from jinja2 import Environment, FileSystemLoader

        assert self.ensemble_size == 1

        results = self.extract_results()
        parameters = self.parameters(0)

        # Format the priority results
        priority_results = [
            dict(
                number=number,
                success=success,
                pretty_time=f"{int(seconds // 60):02d}:{seconds % 60:06.3f}",
                objective_value=objective_value,
                return_status=stats["return_status"],
                secondary_return_status=stats.get("secondary_return_status", ""),
            )
            for (
                number,
                seconds,
                success,
                objective_value,
                stats,
            ) in self._priorities_output
        ]

        # Format the buffer results
        results_buffers_placed = {}
        results_buffers_size = {}
        results_sources_placed = {}
        results_sources_size = {}
        results_max_charging_rate = {}
        results_max_discharging_rate = {}

        for buffer in _sort_numbered(self.energy_system_components.get("heat_buffer", [])):
            if buffer in self._minimize_size_buffers:
                max_size_var = self._max_buffer_heat_map[buffer]
                results_buffers_size[buffer] = float(results[max_size_var][0]) / (
                    parameters[f"{buffer}.cp"]
                    * parameters[f"{buffer}.rho"]
                    * (parameters[f"{buffer}.T_supply"] - parameters[f"{buffer}.T_return"])
                )
            else:
                results_buffers_size[buffer] = "-"

            if buffer in self._optional_buffers:
                buffer_placement_var = self._buffer_placement_map[buffer]
                results_buffers_placed[buffer] = np.round(results[buffer_placement_var][0]) == 1.0
            else:
                results_buffers_placed[buffer] = "-"

            (_, hot_orient), _ = self.energy_system_topology.buffers[buffer]
            q = hot_orient * results[f"{buffer}.HeatIn.Q"]
            inds_charging = q > 0
            inds_discharging = q < 0

            results_max_charging_rate[buffer] = max(q[inds_charging]) if any(inds_charging) else 0.0
            results_max_discharging_rate[buffer] = (
                max(-1 * q[inds_discharging]) if any(inds_discharging) else 0.0
            )

        buffer_results = [
            dict(
                name=buffer,
                tune_size=buffer in self._minimize_size_buffers,
                tune_placement=buffer in self._optional_buffers,
                maximum_size=self._override_buffer_size[buffer],
                result_placed=results_buffers_placed[buffer],
                result_size=results_buffers_size[buffer],
                max_charging_rate=results_max_charging_rate[buffer],
                max_discharging_rate=results_max_discharging_rate[buffer],
            )
            for buffer in self.energy_system_components.get("heat_buffer", [])
        ]

        for source in _sort_numbered(self.energy_system_components["heat_source"]):
            if source in self._minimize_size_sources:
                max_size_var = self._max_source_heat_map[source]
                results_sources_size[source] = float(results[max_size_var][0]) / 10.0**3
            else:
                results_sources_size[source] = "-"

            if source in self._optional_sources:
                source_placement_var = self._source_placement_map[source]
                results_sources_placed[source] = np.round(results[source_placement_var][0]) == 1.0
            else:
                results_sources_placed[source] = "-"

        source_results = [
            dict(
                name=source,
                tune_size=source in self._minimize_size_sources,
                tune_placement=source in self._optional_sources,
                maximum_size=self._override_max_power[source],
                result_placed=results_sources_placed[source],
                result_size=results_sources_size[source],
            )
            for source in self.energy_system_components["heat_source"]
        ]

        # Format the pipe results
        # Note that we do not distinguish between routing and sizing
        # internally, but for the sake of the output we do.
        pipe_results = []

        for p in _sort_numbered(self.hot_pipes):
            pipe_classes = self.pipe_classes(p)
            tune_routing = len([pc for pc in pipe_classes if pc.inner_diameter == 0.0]) == 1
            inner_diameter = parameters[f"{p}.diameter"]
            asset = next(a for a in self.esdl_assets.values() if a.name == p)
            esdl_diameter = asset.attributes["innerDiameter"]

            if len(pipe_classes) <= 1:
                tune_size = False
                min_dn_size = "-"
                max_dn_size = "-"
                result_placed = "-"
                result_dn_size = "-"
            elif len(pipe_classes) == 2 and tune_routing:
                tune_size = False
                min_dn_size = "-"
                max_dn_size = "-"
                result_placed = "Yes" if inner_diameter > 0 else "No"
                result_dn_size = "-"
            else:
                sorted_pipe_classes = sorted(
                    [pc for pc in pipe_classes if pc.inner_diameter > 0],
                    key=lambda pc: pc.inner_diameter,
                )

                tune_size = True
                min_dn_size = sorted_pipe_classes[0].name
                max_dn_size = sorted_pipe_classes[-1].name
                result_placed = "Yes" if inner_diameter > 0 else "No"
                result_pipe_class = self.get_optimized_pipe_class(p)
                result_dn_size = (
                    result_pipe_class.name if result_pipe_class is not None else inner_diameter
                )

            pipe_results.append(
                dict(
                    name=p,
                    tune_size=tune_size,
                    tune_routing=tune_routing,
                    esdl_diameter=esdl_diameter,
                    min_dn_size=min_dn_size,
                    max_dn_size=max_dn_size,
                    result_placed=result_placed,
                    result_dn_size=result_dn_size,
                )
            )

        input_csv_tables = {
            os.path.basename(x): pd.read_csv(x).to_dict("records")
            for x in self._csv_input_parameter_files
        }

        # Actually write out the html file based on the template
        templates_dir = Path(__file__).parent / "templates"

        env = Environment(loader=FileSystemLoader(templates_dir))
        template = env.get_template(template_name + ".html")

        os.makedirs(self._html_output_dir, exist_ok=True)

        filename = self._html_output_dir / (template_name + ".html")

        with open(filename, "w", encoding="utf-8") as fh:
            fh.write(
                template.render(
                    buffer_results=buffer_results,
                    source_results=source_results,
                    pipe_results=pipe_results,
                    priority_results=priority_results,
                    input_csv_tables=input_csv_tables,
                )
            )

    def _add_kpis_to_energy_system(self, energy_system, optimizer_sim: bool = False):

        results = self.extract_results()
        parameters = self.parameters(0)
        diff_times = np.diff(self.times())

        # ------------------------------------------------------------------------------------------
        # KPIs
        # General cost breakdowns
        # ------------------------------------------------------------------------------------------
        kpis_top_level = esdl.KPIs(id=str(uuid.uuid4()))
        heat_source_energy_wh = {}
        asset_opex_breakdown = {}  # yearly cost
        tot_variable_opex_cost_euro = 0.0  # yearly cost
        tot_fixed_opex_cost_euro = 0.0  # yearly cost

        # cost over the total time horizon (number of year) being optimized:
        #   - parameters["number_of_years"]
        #   - these kpis are not created for the newtwork simualtor->optimizer_sim
        asset_timehorizon_opex_breakdown = {}
        tot_timehorizon_variable_opex_cost_euro = 0.0
        tot_timehorizon_fixed_opex_cost_euro = 0.0
        asset_timehorizon_capex_breakdown = {}
        tot_timehorizon_install_cost_euro = 0.0
        tot_timehorizon_invest_cost_euro = 0.0

        discounted_annualized_cost = self.energy_system_options()["discounted_annualized_cost"]

        # Specify the correct time horizon:
        # TCO Optimized=number of year: since it is taken into account in TCO minimization
        # EAC Optimized=1: since it is taken into account in EAC minimization
        # Simulator=1: since 30 years of optimization is not applicable for the network simulator
        if not optimizer_sim:  # optimization mode
            if not discounted_annualized_cost:  # TCO optimized
                optim_time_horizon = parameters["number_of_years"]
            else:  # EAC optimized
                optim_time_horizon = 1.0
        elif optimizer_sim:  # network simulator mode
            optim_time_horizon = 1.0
        else:
            logger.error("Variable optimizer_sim has not been set")

        for _key, asset in self.esdl_assets.items():
            asset_id = asset.id
            asset_placement_var = self._asset_aggregation_count_var_map[asset_id]
            placed = np.round(results[asset_placement_var][0]) >= 1.0

            cost_type_prefix = ""
            if not discounted_annualized_cost:
                if np.isnan(parameters[f"{asset_id}.technical_life"]) or np.isclose(
                    parameters[f"{asset_id}.technical_life"], 0.0
                ):
                    capex_factor = 1.0
                else:
                    capex_factor = optim_time_horizon / parameters[f"{asset.id}.technical_life"]
                    if capex_factor < 1.0:
                        capex_factor = 1.0
            else:
                cost_type_prefix = "EAC - "
                asset_life_years = parameters[f"{asset_id}.technical_life"]
                discount_rate = parameters[f"{asset_id}.discount_rate"] / 100.0
                capex_factor = calculate_annuity_factor(discount_rate, asset_life_years)

            if placed:
                try:
                    asset_timehorizon_capex_breakdown[asset.asset_type] += (
                        results[f"{asset_id}__installation_cost"][0]
                        + results[f"{asset_id}__investment_cost"][0]
                    ) * capex_factor
                    tot_timehorizon_install_cost_euro += (
                        results[f"{asset_id}__installation_cost"][0]
                    ) * capex_factor
                    tot_timehorizon_invest_cost_euro += (
                        results[f"{asset_id}__investment_cost"][0]
                    ) * capex_factor

                    if (
                        results[f"{asset_id}__variable_operational_cost"][0] > 0.0
                        or results[f"{asset_id}__fixed_operational_cost"][0] > 0.0
                    ):
                        asset_opex_breakdown[asset.asset_type] += (
                            results[f"{asset_id}__variable_operational_cost"][0]
                            + results[f"{asset_id}__fixed_operational_cost"][0]
                        )
                        asset_timehorizon_opex_breakdown[asset.asset_type] += (
                            results[f"{asset_id}__variable_operational_cost"][0]
                            + results[f"{asset_id}__fixed_operational_cost"][0]
                        ) * optim_time_horizon

                        tot_variable_opex_cost_euro += results[
                            f"{asset_id}__variable_operational_cost"
                        ][0]
                        tot_fixed_opex_cost_euro += results[f"{asset_id}__fixed_operational_cost"][
                            0
                        ]
                        tot_timehorizon_variable_opex_cost_euro += (
                            results[f"{asset_id}__variable_operational_cost"][0]
                            * optim_time_horizon
                        )
                        tot_timehorizon_fixed_opex_cost_euro += (
                            results[f"{asset_id}__fixed_operational_cost"][0] * optim_time_horizon
                        )

                except KeyError:
                    try:
                        asset_timehorizon_capex_breakdown[asset.asset_type] = (
                            results[f"{asset_id}__installation_cost"][0]
                            + results[f"{asset_id}__investment_cost"][0]
                        ) * capex_factor
                        tot_timehorizon_install_cost_euro += (
                            results[f"{asset_id}__installation_cost"][0]
                        ) * capex_factor
                        tot_timehorizon_invest_cost_euro += (
                            results[f"{asset_id}__investment_cost"][0]
                        ) * capex_factor

                        if (
                            results[f"{asset_id}__variable_operational_cost"][0] > 0.0
                            or results[f"{asset_id}__fixed_operational_cost"][0] > 0.0
                        ):
                            asset_opex_breakdown[asset.asset_type] = (
                                results[f"{asset_id}__variable_operational_cost"][0]
                                + results[f"{asset_id}__fixed_operational_cost"][0]
                            )
                            asset_timehorizon_opex_breakdown[asset.asset_type] = (
                                asset_opex_breakdown[asset.asset_type] * optim_time_horizon
                            )

                            tot_variable_opex_cost_euro += results[
                                f"{asset_id}__variable_operational_cost"
                            ][0]
                            tot_fixed_opex_cost_euro += results[
                                f"{asset_id}__fixed_operational_cost"
                            ][0]
                            tot_timehorizon_variable_opex_cost_euro += (
                                results[f"{asset_id}__variable_operational_cost"][0]
                                * optim_time_horizon
                            )
                            tot_timehorizon_fixed_opex_cost_euro += (
                                results[f"{asset_id}__fixed_operational_cost"][0]
                                * optim_time_horizon
                            )

                    except KeyError:
                        # Do not add any costs. Items like joint
                        pass

                # TODO: show discharge energy (current display) and charge energy
                # (new display to be added for ATES etc)
                if (
                    asset.asset_type == "HeatProducer"
                    or asset.asset_type == "GenericProducer"
                    or asset.asset_type == "ResidualHeatSource"
                    or asset.asset_type == "GeothermalSource"
                    or asset.asset_type == "GasHeater"
                    or asset.asset_type == "ElectricBoiler"
                ):
                    heat_source_energy_wh[asset_id] = np.sum(
                        results[f"{asset_id}.Heat_source"][1:] * diff_times / 3600
                    )
                # TODO: ATES, HEAT pump show Secondary_heat and Primary_heat and tank storage
                # elif ATES:
                #  summed_charge = np.sum(np.clip(heat_ates, 0.0, np.inf))
                #  summed_discharge = np.abs(np.sum(np.clip(heat_ates, -np.inf, 0.0)))
                # elif Heat pump
                # elif asset.asset_type == "HeatStorage":  # Heat discharged
                #     heat_source_energy_wh[asset_id] = np.sum(
                #         np.clip(results[f"{asset_id}.Heat_buffer"][1:], -np.inf, 0.0)
                #         * diff_times
                #         / 3600
                #     )
        if not discounted_annualized_cost:
            kpis_top_level.kpi.append(
                esdl.DistributionKPI(
                    name="High level cost breakdown (yearly averaged)",
                    distribution=esdl.StringLabelDistribution(
                        stringItem=[
                            esdl.StringItem(
                                label="CAPEX",
                                value=(
                                    tot_timehorizon_install_cost_euro
                                    + tot_timehorizon_invest_cost_euro
                                )
                                / optim_time_horizon,
                            ),
                            esdl.StringItem(
                                label="OPEX",
                                value=tot_variable_opex_cost_euro + tot_fixed_opex_cost_euro,
                            ),
                        ]
                    ),
                    quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                        physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                        unit=esdl.UnitEnum.EURO,
                    ),
                )
            )

        if not optimizer_sim:
            kpis_top_level.kpi.append(
                esdl.DistributionKPI(
                    name=f"{cost_type_prefix}High level cost breakdown"
                    f" ({optim_time_horizon} year period)",
                    distribution=esdl.StringLabelDistribution(
                        stringItem=[
                            esdl.StringItem(
                                label="CAPEX",
                                value=tot_timehorizon_install_cost_euro
                                + tot_timehorizon_invest_cost_euro,
                            ),
                            esdl.StringItem(
                                label="OPEX",
                                value=(
                                    tot_timehorizon_variable_opex_cost_euro
                                    + tot_timehorizon_fixed_opex_cost_euro
                                ),
                            ),
                        ]
                    ),
                    quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                        physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                        unit=esdl.UnitEnum.EURO,
                    ),
                )
            )

        if not discounted_annualized_cost:
            kpis_top_level.kpi.append(
                esdl.DistributionKPI(
                    name="Overall cost breakdown (yearly averaged)",
                    distribution=esdl.StringLabelDistribution(
                        stringItem=[
                            esdl.StringItem(
                                label="Installation",
                                value=(tot_timehorizon_install_cost_euro / optim_time_horizon),
                            ),
                            esdl.StringItem(
                                label="Investment",
                                value=(tot_timehorizon_invest_cost_euro / optim_time_horizon),
                            ),
                            esdl.StringItem(
                                label="Variable OPEX", value=tot_variable_opex_cost_euro
                            ),
                            esdl.StringItem(label="Fixed OPEX", value=tot_fixed_opex_cost_euro),
                        ]
                    ),
                    quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                        physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                        unit=esdl.UnitEnum.EURO,
                    ),
                )
            )

        if not optimizer_sim:
            kpis_top_level.kpi.append(
                esdl.DistributionKPI(
                    name=f"{cost_type_prefix}Overall cost breakdown "
                    f"({optim_time_horizon} year period)",
                    distribution=esdl.StringLabelDistribution(
                        stringItem=[
                            esdl.StringItem(
                                label="Installation",
                                value=tot_timehorizon_install_cost_euro,
                            ),
                            esdl.StringItem(
                                label="Investment",
                                value=tot_timehorizon_invest_cost_euro,
                            ),
                            esdl.StringItem(
                                label="Variable OPEX",
                                value=tot_timehorizon_variable_opex_cost_euro,
                            ),
                            esdl.StringItem(
                                label="Fixed OPEX",
                                value=tot_timehorizon_fixed_opex_cost_euro,
                            ),
                        ]
                    ),
                    quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                        physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                        unit=esdl.UnitEnum.EURO,
                    ),
                )
            )

            kpis_top_level.kpi.append(
                esdl.DistributionKPI(
                    name=f"{cost_type_prefix}CAPEX breakdown ({optim_time_horizon} year period)",
                    distribution=esdl.StringLabelDistribution(
                        stringItem=[
                            esdl.StringItem(label=key, value=value)
                            for key, value in asset_timehorizon_capex_breakdown.items()
                        ]
                    ),
                    quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                        physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                        unit=esdl.UnitEnum.EURO,
                    ),
                )
            )

        if not discounted_annualized_cost:
            kpis_top_level.kpi.append(
                esdl.DistributionKPI(
                    name="OPEX breakdown (yearly averaged)",
                    distribution=esdl.StringLabelDistribution(
                        stringItem=[
                            esdl.StringItem(label=key, value=value)
                            for key, value in asset_opex_breakdown.items()
                        ]
                    ),
                    quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                        physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                        unit=esdl.UnitEnum.EURO,
                    ),
                )
            )

        if not optimizer_sim:
            kpis_top_level.kpi.append(
                esdl.DistributionKPI(
                    name=f"{cost_type_prefix}OPEX breakdown ({optim_time_horizon} year period)",
                    distribution=esdl.StringLabelDistribution(
                        stringItem=[
                            esdl.StringItem(label=key, value=value)
                            for key, value in asset_timehorizon_opex_breakdown.items()
                        ]
                    ),
                    quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                        physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                        unit=esdl.UnitEnum.EURO,
                    ),
                )
            )
        # TODO: discuss with esdl team to get a better way of assign id and name.
        #  Currently we assign label=self.esdl_asset_id_to_name_map[key], this does
        #  not cater for when duplicated name are used, but this update was needed
        #  for usability (id name in label is not useable in the front end)
        kpis_top_level.kpi.append(
            esdl.DistributionKPI(
                name="Energy production (yearly averaged)",
                distribution=esdl.StringLabelDistribution(
                    stringItem=[
                        esdl.StringItem(label=self.esdl_asset_id_to_name_map[key], value=value)
                        for key, value in heat_source_energy_wh.items()
                    ]
                ),
                quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                    physicalQuantity=esdl.PhysicalQuantityEnum.ENERGY,
                    unit=esdl.UnitEnum.WATTHOUR,
                ),
            )
        )
        energy_system.instance[0].area.KPIs = kpis_top_level
        # ------------------------------------------------------------------------------------------
        # Cost breakdowns per polygon areas (can consist of several assets of differents types)
        # Notes:
        # - OPEX KPIs are taken into account for energy sources only.
        # - We assume that all energy produced outside of the the subarea comes in via a milp
        #   exchanger that is part of the subarea.
        # TODO: Investigate if no cost in the ESDL then this breaks ESDL visibility
        total_energy_produced_locally_wh = {}
        total_energy_consumed_locally_wh = {}
        estimated_energy_from_local_source_perc = {}
        estimated_energy_from_regional_source_perc = {}

        for subarea in energy_system.instance[0].area.area:
            area_investment_cost = 0.0
            area_installation_cost = 0.0
            area_variable_opex_cost = 0.0
            area_fixed_opex_cost = 0.0

            kpis = esdl.KPIs(id=str(uuid.uuid4()))
            # Here we make a breakdown of the produced energy in the subarea. Where we assume that
            # all energy produced outside of the the subarea comes in via a milp exchanger that is
            # part of the subarea.
            energy_breakdown = {}
            for asset in subarea.asset:
                asset_id = asset.id
                asset_type = self.esdl_assets[asset_id].asset_type

                asset_placement_var = self._asset_aggregation_count_var_map[asset_id]
                placed = np.round(results[asset_placement_var][0]) >= 1.0

                if placed:
                    if asset_type == "Joint":
                        continue
                    try:
                        energy_breakdown[asset_type] += np.sum(results[f"{asset_id}.Heat_source"])
                    except KeyError:
                        try:
                            energy_breakdown[asset_type] = np.sum(
                                results[f"{asset_id}.Heat_source"]
                            )
                        except KeyError:
                            try:
                                energy_breakdown[asset_type] += np.sum(
                                    results[f"{asset_id}.Secondary_heat"]
                                )
                            except KeyError:
                                try:
                                    energy_breakdown[asset_type] = np.sum(
                                        results[f"{asset_id}.Secondary_heat"]
                                    )
                                except KeyError:
                                    pass

                    # Create KPIs by using applicable costs for the specific asset
                    area_investment_cost += results[self._asset_investment_cost_map[asset_id]][0]
                    area_installation_cost += results[self._asset_installation_cost_map[asset_id]][
                        0
                    ]
                    area_variable_opex_cost += results[
                        self._asset_variable_operational_cost_map[asset_id]
                    ][0]
                    area_fixed_opex_cost += results[
                        self._asset_fixed_operational_cost_map[asset_id]
                    ][0]

                    if discounted_annualized_cost:
                        area_investment_cost *= capex_factor
                        area_installation_cost *= capex_factor

                    # Calculate the total energy [Wh] consumed/produced in an are.
                    # Note: milp losses of buffers, ATES' and pipes are included in the area energy
                    # consumption
                    if asset_id in self.energy_system_components.get("heat_source", []):
                        try:
                            total_energy_produced_locally_wh[subarea.name] += np.sum(
                                results[f"{asset_id}.Heat_source"][1:] * diff_times / 3600.0
                            )
                        except KeyError:
                            total_energy_produced_locally_wh[subarea.name] = np.sum(
                                results[f"{asset_id}.Heat_source"][1:] * diff_times / 3600.0
                            )
                    if asset_id in self.energy_system_components.get("heat_demand", []):
                        flow_variable = results[f"{asset_id}.Heat_demand"][1:]
                    elif asset_id in self.energy_system_components.get("heat_buffer", []):
                        flow_variable = results[f"{asset_id}.Heat_buffer"][1:]
                    elif asset_id in [
                        *self.energy_system_components.get("ates", []),
                    ]:
                        flow_variable = results[f"{asset_id}.Heat_ates"][1:]
                    elif asset_id in self.energy_system_components.get("heat_pipe", []):
                        flow_variable = (
                            np.ones(len(self.times())) * results[f"{asset_id}__hn_heat_loss"]
                        )
                    else:
                        flow_variable = np.array([])

                    if flow_variable.any():
                        try:
                            total_energy_consumed_locally_wh[subarea.name] += np.sum(
                                flow_variable * diff_times / 3600.0
                            )
                        except KeyError:
                            total_energy_consumed_locally_wh[subarea.name] = np.sum(
                                flow_variable * diff_times / 3600.0
                            )
                    # end Calculate the total energy consumed/produced in an area
                # end if placed loop
            # end asset loop

            # Calculate the estimated energy source [%] for an area
            try:
                if not np.isnan(total_energy_produced_locally_wh[subarea.name]):
                    total_energy_produced_locally_wh_area = total_energy_produced_locally_wh[
                        subarea.name
                    ]
                else:
                    total_energy_produced_locally_wh_area = 0.0
            except KeyError:
                total_energy_produced_locally_wh_area = 0.0

            try:
                if not np.isnan(total_energy_consumed_locally_wh[subarea.name]) and np.isclose(
                    total_energy_consumed_locally_wh[subarea.name], 0.0
                ):
                    estimated_energy_from_local_source_perc[subarea.name] = min(
                        total_energy_produced_locally_wh_area
                        / total_energy_consumed_locally_wh[subarea.name]
                        * 100.0,
                        100.0,
                    )
                    estimated_energy_from_regional_source_perc[subarea.name] = min(
                        (100.0 - estimated_energy_from_local_source_perc[subarea.name]),
                        100.0,
                    )
                else:
                    estimated_energy_from_local_source_perc[subarea.name] = 0.0
                    estimated_energy_from_regional_source_perc[subarea.name] = 0.0
                    logger.warning(
                        f"KPI estimated energy from local & regional source have been set to 0.0"
                        f" in area {subarea.name}. Reason: area local energy"
                        f" consumption value is: {total_energy_consumed_locally_wh[subarea.name]}"
                    )
            except KeyError:
                # Nothing to do, go on to next section of code
                pass

            # Here we add KPIs to the polygon area which allows to visualize them by hovering over
            # it with the mouse
            # Only update kpis if one of the costs > 0, else esdl file will be corrupted
            # TODO: discuss strange behaviour with Edwin - temporarily use of "True" in line below
            if area_investment_cost > 0.0 or area_installation_cost > 0.0 or True:
                kpis.kpi.append(
                    esdl.DoubleKPI(
                        value=area_investment_cost / 1.0e6,
                        name="Investment",
                        quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                            physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                            unit=esdl.UnitEnum.EURO,
                            multiplier=esdl.MultiplierEnum.MEGA,
                        ),
                    )
                )
                kpis.kpi.append(
                    esdl.DoubleKPI(
                        value=area_installation_cost / 1.0e6,
                        name="Installation",
                        quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                            physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                            unit=esdl.UnitEnum.EURO,
                            multiplier=esdl.MultiplierEnum.MEGA,
                        ),
                    )
                )
            # Only update kpis if one of the costs > 0, else esdl file will be corrupted
            # TODO: discuss strange behaviour with Edwin - temporarily use of "True" in line below
            if area_variable_opex_cost > 0.0 or area_fixed_opex_cost > 0.0 or True:
                kpis.kpi.append(
                    esdl.DoubleKPI(
                        value=area_variable_opex_cost / 1.0e6,
                        name="Variable OPEX (year 1)",
                        quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                            physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                            unit=esdl.UnitEnum.EURO,
                            multiplier=esdl.MultiplierEnum.MEGA,
                        ),
                    )
                )
                kpis.kpi.append(
                    esdl.DoubleKPI(
                        value=area_fixed_opex_cost / 1.0e6,
                        name="Fixed OPEX (year 1)",
                        quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                            physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                            unit=esdl.UnitEnum.EURO,
                            multiplier=esdl.MultiplierEnum.MEGA,
                        ),
                    )
                )

            try:
                if total_energy_consumed_locally_wh[subarea.name] >= 0.0:
                    kpis.kpi.append(
                        esdl.DoubleKPI(
                            value=round(estimated_energy_from_local_source_perc[subarea.name], 1),
                            name="Estimated energy from local source(s)",
                            quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                                unit=esdl.UnitEnum.PERCENT,
                                multiplier=esdl.MultiplierEnum.NONE,
                            ),
                        )
                    )
                    kpis.kpi.append(
                        esdl.DoubleKPI(
                            value=round(
                                estimated_energy_from_regional_source_perc[subarea.name],
                                1,
                            ),
                            name="Estimated energy from regional source(s)",
                            quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                                unit=esdl.UnitEnum.PERCENT,
                                multiplier=esdl.MultiplierEnum.NONE,
                            ),
                        )
                    )
                    kpis.kpi.append(
                        esdl.DoubleKPI(
                            value=round(total_energy_consumed_locally_wh[subarea.name] / 1.0e9, 1),
                            name="Total energy consumed",
                            quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                                physicalQuantity=esdl.PhysicalQuantityEnum.ENERGY,
                                unit=esdl.UnitEnum.WATTHOUR,
                                multiplier=esdl.MultiplierEnum.GIGA,
                            ),
                        )
                    )
            except KeyError:
                # Do nothing because this area does not have any energy consumption
                pass

            # Create plots in the dashboard
            # Top level KPIs: Cost breakdown in a polygon area (for all assest grouped together)
            kpi_name = f"{cost_type_prefix}{subarea.name}: Asset cost breakdown"
            if (area_installation_cost > 0.0 or area_investment_cost > 0.0) and (
                area_variable_opex_cost > 0.0 or area_fixed_opex_cost > 0.0
            ):
                polygon_area_string_item = [
                    esdl.StringItem(label="Installation", value=area_installation_cost),
                    esdl.StringItem(label="Investment", value=area_investment_cost),
                    esdl.StringItem(label="Variable OPEX", value=area_variable_opex_cost),
                    esdl.StringItem(label="Fixed OPEX", value=area_fixed_opex_cost),
                ]
            elif area_installation_cost > 0.0 or area_investment_cost > 0.0:
                polygon_area_string_item = [
                    esdl.StringItem(label="Installation", value=area_installation_cost),
                    esdl.StringItem(label="Investment", value=area_investment_cost),
                ]
            elif area_variable_opex_cost > 0.0 or area_fixed_opex_cost > 0.0:
                polygon_area_string_item = [
                    esdl.StringItem(label="Variable OPEX", value=area_variable_opex_cost),
                    esdl.StringItem(label="Fixed OPEX", value=area_fixed_opex_cost),
                ]
            if (
                area_installation_cost > 0.0
                or area_investment_cost > 0.0
                or area_variable_opex_cost > 0.0
                or area_fixed_opex_cost > 0.0
            ):
                kpis_top_level.kpi.append(
                    esdl.DistributionKPI(
                        name=kpi_name,
                        distribution=esdl.StringLabelDistribution(
                            stringItem=polygon_area_string_item
                        ),
                        quantityAndUnit=esdl.esdl.QuantityAndUnitType(
                            physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                            unit=esdl.UnitEnum.EURO,
                        ),
                    )
                )

            # Here we add a distribution KPI to the subarea to which gives a piechart
            # !!!!!!!!!!!!!!! This will only work if the source is in the area?
            # TODO: Still to be resolved since piecharts are still a work in progress in mapeditor
            # kpis.kpi.append(
            #     esdl.DistributionKPI(
            #         name="Energy breakdown ?",
            #         distribution=esdl.StringLabelDistribution(
            #             stringItem=[
            #                 esdl.StringItem(label=key, value=value) for key,
            #                 value in energy_breakdown.items()
            #             ]
            #         )
            #     )
            # )
            subarea.KPIs = kpis
        # ebd sub-area loop

        # end KPIs

    def _id_to_asset(self, energy_system, id):
        return next((x for x in energy_system.eAllContents() if hasattr(x, "id") and x.id == id))

    def _remove_result_profiles(
        self,
        energy_system,
    ):

        for asset_name in [
            *self.energy_system_components.get("heat_source", []),
            *self.energy_system_components.get("heat_demand", []),
            *self.energy_system_components.get("heat_pipe", []),
            *self.energy_system_components.get("heat_buffer", []),
            *self.energy_system_components.get("ates", []),
            *self.energy_system_components.get("heat_exchanger", []),
            *self.energy_system_components.get("heat_pump", []),
        ]:
            asset = self._id_to_asset(energy_system, asset_name)
            for iport in range(len(asset.port)):
                if isinstance(asset.port[iport], esdl.OutPort) or isinstance(
                    asset.port[iport], esdl.InPort
                ):
                    profiles_to_remove = []
                    for iprofile in range(len(asset.port[iport].profile)):
                        if (
                            asset.port[iport].profile[iprofile].profileType
                            == esdl.ProfileTypeEnum.OUTPUT
                        ):
                            # Get OUTPUT the type objects to the list to be removed
                            profiles_to_remove.append(asset.port[iport].profile[iprofile])
                    # Remove the objects from the EOrderedSet
                    for object_to_remove in profiles_to_remove:
                        asset.port[iport].profile.remove(object_to_remove)

    def _write_updated_esdl(
        self,
        energy_system,
        optimizer_sim: bool = False,
        add_kpis: bool = True,
        remove_output_profiles: bool = True,
    ):
        from esdl.esdl_handler import EnergySystemHandler

        logger.info("Updated esdl is being created.")

        results = self.extract_results()
        parameters = self.parameters(0)

        _ = energy_system.id  # input energy system id. Kept here as not sure if still needed
        energy_system.id = str(uuid.uuid4())  # output energy system id
        output_energy_system_id = energy_system.id
        # Currently the simulation_id is created here, but in the future this will probably move
        # to account for 1 simulation/optimization/run potentialy generating more than 1 output
        # energy system (ESDL)
        simulation_id = str(uuid.uuid4())  # simulation (optimization/simulator etc) id

        if optimizer_sim:  # network simulator
            energy_system.name = energy_system.name + "_Simulation"
        else:  # network optimization
            energy_system.name = energy_system.name + "_GrowOptimized"

        if remove_output_profiles:
            self._remove_result_profiles(energy_system)

        if add_kpis:
            self._add_kpis_to_energy_system(energy_system, optimizer_sim)

        # ------------------------------------------------------------------------------------------
        # Placement
        heat_pipes = set(self.energy_system_components.get("heat_pipe", []))
        for _, attributes in self.esdl_assets.items():
            asset_id = attributes.id
            asset_name = attributes.name
            if asset_id in [
                *self.energy_system_components.get("heat_source", []),
                *self.energy_system_components.get("ates", []),
                *self.energy_system_components.get("heat_buffer", []),
                *self.energy_system_components.get("heat_pump", []),
                *self.energy_system_components.get("airco", []),
                *self.energy_system_components.get("heat_exchanger", []),
            ]:
                asset = self._id_to_asset(energy_system, asset_id)
                asset_placement_var = self._asset_aggregation_count_var_map[asset_id]
                placed = np.round(results[asset_placement_var][0]) >= 1.0
                max_size = results[self._asset_max_size_map[asset_id]][0]

                if asset_id in [
                    *self.energy_system_components.get("ates", []),
                    *self.energy_system_components.get("geothermal", []),
                ]:
                    asset.aggregationCount = int(results[f"{asset_id}_aggregation_count"].item())
                elif asset_id in self.energy_system_components.get("heat_buffer", []):
                    asset.capacity = max_size
                    asset.volume = max_size / (
                        parameters[f"{asset_id}.cp"]
                        * parameters[f"{asset_id}.rho"]
                        * parameters[f"{asset_id}.dT"]
                    )
                elif asset_id in self.energy_system_components.get("heat_exchanger", []):
                    asset.capacity = max_size
                elif asset_id in [
                    *self.energy_system_components.get("heat_pump", []),
                    *self.energy_system_components.get("airco", []),
                ]:
                    # Note: The heat capacity and not the electrical capacity
                    # TODO: in the future we need to cater for varying COP as well
                    asset.power = results[f"{asset_id}__max_size"][0]
                else:
                    asset.power = max_size
                if not placed:
                    asset.delete(recursive=True)
                else:
                    asset.state = esdl.AssetStateEnum.ENABLED
            elif asset_id not in heat_pipes:  # because heat pipes are updated below
                logger.warning(f"ESDL update: asset {asset_id} has not been updated")

        # Pipes:
        edr_pipe_properties_to_copy = [
            "innerDiameter",
            "outerDiameter",
            "diameter",
            "material",
        ]

        esh_edr = EnergySystemHandler()

        for pipe in self.energy_system_components.get("heat_pipe", []):

            pipe_classes = self.pipe_classes(pipe)
            # When a pipe has not been optimized, enforce pipe to be shown in the simulator
            # ESDL.
            if not pipe_classes:
                if not optimizer_sim:
                    continue
                else:
                    asset.state = esdl.AssetStateEnum.ENABLED

            if not optimizer_sim:
                pipe_class = self.get_optimized_pipe_class(pipe)

            if parameters[f"{pipe}.diameter"] != 0.0 or any(np.abs(results[f"{pipe}.Q"]) > 1.0e-6):
                # if not isinstance(pipe_class, EDRPipeClass):
                #     assert pipe_class.name == f"{pipe}_orig"
                #     continue
                # print(results[f"{pipe}.Q"])
                # print(pipe + " has pipeclass: " + pipe_class.name )
                # print(pipe + f" has diameter: " + pipe_class.name)

                if not optimizer_sim:
                    assert isinstance(pipe_class, EDRPipeClass)
                    asset_edr = esh_edr.load_from_string(pipe_class.xml_string)

                asset = self._id_to_asset(energy_system, pipe)
                asset.state = esdl.AssetStateEnum.ENABLED

                try:
                    pipe_inv_cost = pipe_class.investment_costs / TRACE_TO_SINGLE_PIPE_COST_FACTOR
                    if not self.has_related_pipe(pipe):
                        # Cater for a unrelated pipe that has changed from OPTIONAL to being placed,
                        # which did not have any input cost information in the input esdl file
                        if asset.costInformation is None:
                            asset.costInformation = esdl.CostInformation(id=str(uuid.uuid4()))
                        if asset.costInformation.investmentCosts is None:
                            investment_costs = esdl.SingleValue(
                                id=str(uuid.uuid4()),
                                value=pipe_inv_cost,
                            )
                            investment_costs.quantityAndUnit = esdl.QuantityAndUnitType(
                                physicalQuantity=esdl.PhysicalQuantityEnum.COST,
                                unit=esdl.UnitEnum.EURO,
                                perUnit=esdl.UnitEnum.METRE,
                            )
                            asset.costInformation.investmentCosts = investment_costs
                        else:
                            asset.costInformation.investmentCosts.value = pipe_inv_cost
                    else:
                        asset.costInformation.investmentCosts.value = pipe_inv_cost
                except AttributeError:
                    pass
                    # do nothing, in the case that no costs have been specified for the return
                    # pipe in the mapeditor
                except UnboundLocalError:
                    pass

                if not optimizer_sim:
                    for prop in edr_pipe_properties_to_copy:
                        setattr(asset, prop, getattr(asset_edr, prop))
            else:
                asset = self._id_to_asset(energy_system, pipe)
                asset.delete(recursive=True)

        # ------------------------------------------------------------------------------------------
        # Important: This code below must be placed after the "Placement" code. Reason: it relies
        # on unplaced assets being deleted.
        # ------------------------------------------------------------------------------------------
        # Write asset result profile data to database. The database is setup as follows:
        #   - The each time step is represented by a row of data, with columns; datetime, field
        #     values
        #   - The database contains columns based on the carrier connected for visualisation
        #   purposes
        #   - Assets with more than 1 carrier are looped over the time steps as many times as there
        #   are different carriers connected, to ensure the correct data is written to each carrier.
        #   - Database name: input esdl id
        #   - Measurment: carrier id
        #   - Fields: profile value for the specific variable
        #   - Tags used as filters: simulationRun, assetClass, assetName, assetId, capability

        if self.esdl_output_profiles_type:
            logger.info(f"Writing asset results to profile type '{self.esdl_output_profiles_type}'")
            results = self.extract_results()

            capabilities = [
                esdl.Transport,
                esdl.Conversion,
                esdl.Consumer,
                esdl.Producer,
                esdl.Storage,
            ]

            for asset_id in [
                *self.energy_system_components.get("heat_source", []),
                *self.energy_system_components.get("heat_demand", []),
                *self.energy_system_components.get("heat_pipe", []),
                *self.energy_system_components.get("heat_buffer", []),
                *self.energy_system_components.get("ates", []),
                *self.energy_system_components.get("heat_exchanger", []),
                *self.energy_system_components.get("heat_pump", []),
                *self.energy_system_components.get("airco", []),
            ]:
                try:
                    # If the asset has been placed
                    asset = self._id_to_asset(energy_system, asset_id)
                    asset_class = asset.__class__.__name__
                    asset_name = asset.name
                    capability = [c for c in capabilities if c in asset.__class__.__mro__][
                        0
                    ].__name__

                    # Generate three empty variables,
                    # For transport and consumer assets, 'port' is filled with the inport
                    # For producer assets, 'port' is filled with outport as this is linked to the
                    # same carrier as the inport of consumers (thus all info in one carrier)
                    # For conversion assets, the primary side is acting like a consumer, the
                    # secondary side as a producer, thus a similar port structure is assumed, but
                    # now port_prim and port_sec variable are set, such that data can be saved for
                    # both carriers.
                    port, port_prim, port_sec = 3 * [None]
                    if isinstance(asset, esdl.Transport) or isinstance(asset, esdl.Consumer):
                        port = [port for port in asset.port if isinstance(port, esdl.InPort)][0]
                    elif (
                        isinstance(asset, esdl.Producer)
                        or isinstance(asset, esdl.Airco)
                        or isinstance(asset, esdl.ElectricBoiler)
                        or isinstance(asset, esdl.GasHeater)
                    ):
                        port = [port for port in asset.port if isinstance(port, esdl.OutPort)][0]
                    elif isinstance(asset, esdl.Conversion):
                        primary_inports = [
                            port
                            for port in asset.port
                            if isinstance(port, esdl.InPort) and "Prim" in port.name
                        ]
                        secondary_outports = [
                            port
                            for port in asset.port
                            if isinstance(port, esdl.OutPort) and "Sec" in port.name
                        ]
                        if len(primary_inports) == 1 and len(secondary_outports) == 1:
                            port_prim = primary_inports[0]
                            port_sec = secondary_outports[0]
                        elif len(primary_inports) == 0 and len(secondary_outports) == 1:
                            port_sec = secondary_outports[0]
                        else:
                            logger.error(
                                f"Write to influxdb does not cater for asset: {asset_name}, "
                                f"with {len(primary_inports)} primary inport(s) and"
                                f" {len(secondary_outports)} secondary outport(s)."
                            )
                            traceback.print_exc()
                            sys.exit(1)
                    else:
                        NotImplementedError(
                            f"influxdb not included for assets of type {type(asset)}"
                        )

                    # Note: when adding new variables to variables_one_hydraulic_system or"
                    # variables_two_hydraulic_system also add quantity and units to the ESDL for
                    # the new variables in the code lower down
                    # These variables exist for all the assets. Variables that only exist for
                    # specific
                    # assets are only added later, like Pump_power
                    commodity = self.energy_system_components_commodity.get(asset_id)

                    variables_one_hydraulic_system = [f"{commodity}In.Q"]
                    variables_two_hydraulic_system = [
                        f"Primary.{commodity}In.Q",
                        f"Secondary.{commodity}In.Q",
                    ]
                    if commodity == NetworkSettings.NETWORK_TYPE_HEAT:
                        variables_one_hydraulic_system.append("Heat_flow")
                        variables_two_hydraulic_system.append("Heat_flow")
                        variables_two_hydraulic_system.append("Primary_heat")
                        variables_two_hydraulic_system.append("Secondary_heat")
                    elif commodity == NetworkSettings.NETWORK_TYPE_GAS:
                        variables_one_hydraulic_system.append(f"{commodity}In.mass_flow")
                        variables_two_hydraulic_system.append(f"{commodity}In.mass_flow")

                    post_processed = {}

                    # Update/overwrite each asset variable list due to:
                    # - the addition of head loss minimization: head variable and pump power
                    # - only a specific variable required for a specific asset: pump power
                    # - addition of post processed variables: pipe velocity
                    if self.heat_network_settings["minimize_head_losses"]:
                        variables_one_hydraulic_system.append(f"{commodity}In.H")
                        variables_two_hydraulic_system.append(f"Primary.{commodity}In.H")
                        variables_two_hydraulic_system.append(f"Secondary.{commodity}In.H")
                        if asset_id in [
                            *self.energy_system_components.get("heat_source", []),
                            *self.energy_system_components.get("heat_buffer", []),
                            *self.energy_system_components.get("ates", []),
                            *self.energy_system_components.get("heat_exchanger", []),
                            *self.energy_system_components.get("heat_pump", []),
                            *self.energy_system_components.get("airco", []),
                        ]:
                            variables_one_hydraulic_system.append("Pump_power")
                            variables_two_hydraulic_system.append("Pump_power")
                        elif asset_id in [*self.energy_system_components.get("pump", [])]:
                            variables_one_hydraulic_system = ["Pump_power"]
                            variables_two_hydraulic_system = ["Pump_power"]
                    if asset_id in [
                        *self.energy_system_components.get("heat_pipe", []),
                        *self.energy_system_components.get("gas_pipe", []),
                    ]:
                        variables_one_hydraulic_system.append("PostProc.Velocity")
                        variables_two_hydraulic_system.append("PostProc.Velocity")
                        # Velocity at the pipe outlet [m/s]
                        post_processed["PostProc.Velocity"] = pipe_velocity(
                            asset_id, commodity, results, parameters
                        )
                        if self.heat_network_settings["minimize_head_losses"]:
                            variables_one_hydraulic_system.append("PostProc.Pressure")
                            # TODO: seems unnecessary, pipes always only have 1 hydraulic system
                            variables_two_hydraulic_system.append("PostProc.Pressure")
                            post_processed["PostProc.Pressure"] = pipe_pressure(
                                asset_id, commodity, results, parameters
                            )  # Pa

                    # Depending on the port set, different carriers are assigned
                    if port:
                        carrier_id_dict = {"single_carrier_id": port.carrier.id}
                    elif port_prim and port_sec:
                        carrier_id_dict = {
                            "primary_carrier_id": port_prim.carrier.id,
                            "secondary_carrier_id": port_sec.carrier.id,
                        }
                    elif not port_prim and port_sec:
                        carrier_id_dict = {
                            "secondary_carrier_id": port_sec.carrier.id,
                        }
                    else:
                        NotImplementedError(
                            "Unsuported types for the different port carrier combinations"
                        )

                    # Looping over the carrier_ids relevant for the asset
                    # If primary or secondary port are set, variables_to_hydraulic_system will be
                    # used, variable names linking to the secondary port are popped from the list
                    # when the primary port is selected and vice versa
                    variables_two_hydraulic_system_org = variables_two_hydraulic_system.copy()
                    for asset_side, carrier_id in carrier_id_dict.items():
                        variables_two_hydraulic_system = variables_two_hydraulic_system_org.copy()
                        var_pops = []
                        if asset_side == "primary_carrier_id":
                            var_pops = [
                                v for v in variables_two_hydraulic_system if "Secondary" in v
                            ]
                            if asset_id in self.energy_system_components.get("heat_pump", []):
                                var_pops.append("Heat_flow")
                        elif asset_side == "secondary_carrier_id":
                            var_pops = [v for v in variables_two_hydraulic_system if "Primary" in v]
                        for v in var_pops:
                            variables_two_hydraulic_system.remove(v)

                        # Get index of outport which will be used to assign the profile data to
                        index_outport = -1
                        for ip in range(len(asset.port)):
                            if isinstance(asset.port[ip], esdl.OutPort):
                                if index_outport == -1:
                                    index_outport = ip
                                else:
                                    logger.warning(
                                        f"Asset {asset_name} has more than 1 OutPort, and the "
                                        "profile data has been assigned to the 1st OutPort"
                                    )
                                    break

                        if index_outport == -1:
                            logger.error(
                                f"Variable {index_outport} has not been assigned to the asset "
                                f"OutPort"
                            )
                            sys.exit(1)

                        asset_esdl_output_profiles = {}
                        asset_esdl_output_profiles_data_dict = {}
                        for ii in range(len(self.times())):
                            try:
                                # For all components dealing with one hydraulic system
                                if isinstance(
                                    results[f"{asset_id}." + variables_one_hydraulic_system[0]][ii],
                                    numbers.Number,
                                ):
                                    variables_names = variables_one_hydraulic_system
                            except KeyError:
                                # For all components dealing with two hydraulic system
                                if isinstance(
                                    results[f"{asset_id}." + variables_two_hydraulic_system[0]][ii],
                                    numbers.Number,
                                ):
                                    variables_names = variables_two_hydraulic_system
                            except Exception:
                                logger.error(
                                    f"During the influxDB profile writing for asset: "
                                    f"{asset_name},"
                                    f" the following error occured:"
                                )
                                traceback.print_exc()
                                sys.exit(1)

                            for variable_name in variables_names:
                                if not self.io.datetimes[ii].tzinfo:
                                    data_row = [
                                        self.io.datetimes[ii].replace(tzinfo=datetime.timezone.utc)
                                    ]
                                else:
                                    data_row = [self.io.datetimes[ii]]

                                if ii == 0:
                                    asset_esdl_output_profiles_data_dict[variable_name] = []
                                    # Set profile database attributes for the esdl asset
                                    if not self.io.datetimes[0].tzinfo:
                                        start_date_time = self.io.datetimes[0].replace(
                                            tzinfo=datetime.timezone.utc
                                        )
                                        logger.warning(
                                            f"No timezone specified for the output profile: "
                                            f"default UTC has been used for asset {asset_name} "
                                            f"variable {variable_name}"
                                        )
                                    else:
                                        start_date_time = self.io.datetimes[0]
                                    if not self.io.datetimes[-1].tzinfo:
                                        end_date_time = self.io.datetimes[-1].replace(
                                            tzinfo=datetime.timezone.utc
                                        )
                                    else:
                                        end_date_time = self.io.datetimes[-1]

                                    # Assign quantity and units variable
                                    if variable_name in [
                                        "Heat_flow",
                                        "Pump_power",
                                        "Primary_heat",
                                        "Secondary_heat",
                                    ]:
                                        quantity_and_unit = esdl.esdl.QuantityAndUnitType(
                                            physicalQuantity=esdl.PhysicalQuantityEnum.POWER,
                                            unit=esdl.UnitEnum.WATT,
                                            multiplier=esdl.MultiplierEnum.NONE,
                                        )

                                    elif variable_name in [
                                        f"{commodity}In.H",
                                        f"Primary.{commodity}In.H",
                                        f"Secondary.{commodity}In.H",
                                    ]:
                                        quantity_and_unit = esdl.esdl.QuantityAndUnitType(
                                            physicalQuantity=esdl.PhysicalQuantityEnum.PRESSURE,
                                            unit=esdl.UnitEnum.PASCAL,
                                            multiplier=esdl.MultiplierEnum.NONE,
                                        )

                                    elif variable_name in [
                                        f"{commodity}In.Q",
                                        f"Primary.{commodity}In.Q",
                                        f"Secondary.{commodity}In.Q",
                                    ]:
                                        quantity_and_unit = esdl.esdl.QuantityAndUnitType(
                                            physicalQuantity=esdl.PhysicalQuantityEnum.FLOW,
                                            unit=esdl.UnitEnum.CUBIC_METRE,
                                            perTimeUnit=esdl.TimeUnitEnum.SECOND,
                                            multiplier=esdl.MultiplierEnum.NONE,
                                        )

                                    elif variable_name in ["PostProc.Velocity"]:
                                        quantity_and_unit = esdl.esdl.QuantityAndUnitType(
                                            physicalQuantity=esdl.PhysicalQuantityEnum.SPEED,
                                            unit=esdl.UnitEnum.METRE,
                                            perTimeUnit=esdl.TimeUnitEnum.SECOND,
                                            multiplier=esdl.MultiplierEnum.NONE,
                                        )

                                    else:
                                        logger.warning(
                                            f"No profile units will be written to the ESDL for: "
                                            f"{asset_id}. + {variable_name}"
                                        )

                                    # Write the source of profiles (Optimizer)
                                    data_source = esdl.DataSource(
                                        id=str(uuid.uuid4()),
                                        name="Optimizer",
                                        description="This was created in the optimizer",
                                        type=esdl.DataSourceTypeEnum.MODEL,
                                    )
                                    if self.write_esdl_profiles_to_db:
                                        if (
                                            self.esdl_output_profiles_type
                                            == ESDLOutputProfilesType.POSTGRESQL
                                        ):
                                            db_type = esdl.DatabaseTypeEnum.POSTGRESQL
                                            database_name = self.pg_timeseries_database
                                            schema = output_energy_system_id
                                        else:
                                            db_type = esdl.DatabaseTypeEnum.INFLUXDB
                                            database_name = output_energy_system_id
                                            schema = None

                                        esdl_profile = create_data_table_profile(
                                            es=energy_system,
                                            database_name=database_name,
                                            table_name=carrier_id,
                                            column_name=variable_name,
                                            start_date=start_date_time,
                                            end_date=end_date_time,
                                            db_host=self.host,
                                            db_port=self.port,
                                            filter='"assetId"=' + f"'{str(asset_id)}'",
                                            schema=schema,
                                            db_type=db_type,
                                            profile_type=esdl.ProfileTypeEnum.OUTPUT,
                                            quantity_and_unit_type=quantity_and_unit,
                                            data_source=data_source,
                                        )
                                        asset_esdl_output_profiles[variable_name] = (
                                            DataTableProfileManager(esdl_profile)
                                        )
                                    elif (
                                        self.esdl_output_profiles_type
                                        == ESDLOutputProfilesType.TIME_SERIES_PROFILE
                                    ):
                                        esdl_profile = create_time_series_profile(
                                            es=energy_system,
                                            name=variable_name,
                                            start_date=start_date_time,
                                            timestep_in_seconds=(
                                                OUTPUT_TIMESERIESPROFILE_TIME_STEP_SECONDS
                                            ),
                                            values=[],  # fill later
                                            profile_type=esdl.ProfileTypeEnum.OUTPUT,
                                            quantity_and_unit_type=quantity_and_unit,
                                            data_source=data_source,
                                        )
                                        asset_esdl_output_profiles[variable_name] = esdl_profile
                                    else:  # ESDLOutputProfilesType.DATE_TIME_PROFILE
                                        esdl_profile = create_date_time_profile(
                                            es=energy_system,
                                            name=variable_name,
                                            datetime_and_values=[],  # fill later
                                            profile_type=esdl.ProfileTypeEnum.OUTPUT,
                                            quantity_and_unit_type=quantity_and_unit,
                                            data_source=data_source,
                                        )
                                        asset_esdl_output_profiles[variable_name] = esdl_profile
                                    # Write result OUTPUT profiles on the optimized esdl
                                    asset.port[index_outport].profile.append(esdl_profile)

                                # Add variable values in new column
                                conversion_factor = 0.0
                                if variable_name in [
                                    f"{commodity}In.H",
                                    f"Primary.{commodity}In.H",
                                    f"Secondary.{commodity}In.H",
                                ]:
                                    conversion_factor = GRAVITATIONAL_CONSTANT * 988.0
                                else:
                                    conversion_factor = 1.0
                                if variable_name not in [
                                    "PostProc.Velocity",
                                    "PostProc.Pressure",
                                ]:
                                    data_row.append(
                                        results[f"{asset_id}." + variable_name][ii]
                                        * conversion_factor
                                    )

                                # The variable evaluation below seems unnecessary, but it would be
                                # used we expand the list of post process type variables
                                elif variable_name in [
                                    "PostProc.Velocity",
                                    "PostProc.Pressure",
                                ]:
                                    data_row.append(post_processed[variable_name][ii])

                                if self.write_esdl_profiles_to_db:
                                    asset_esdl_output_profiles[
                                        variable_name
                                    ].profile_data_list.append(data_row)

                                asset_esdl_output_profiles_data_dict[variable_name].append(data_row)

                        optim_simulation_tag = {
                            "simulationRun": simulation_id,
                            "simulation_type": type(self).__name__,
                            "assetId": asset_id,
                            "assetName": asset.name,
                            "assetClass": asset_class,
                            "capability": capability,
                        }
                        for (
                            variable_name,
                            profile_data,
                        ) in asset_esdl_output_profiles_data_dict.items():
                            if self.write_esdl_profiles_to_db:
                                asset_esdl_output_profiles[variable_name].profile_data_list = (
                                    profile_data
                                )
                            elif (
                                self.esdl_output_profiles_type
                                == ESDLOutputProfilesType.TIME_SERIES_PROFILE
                            ):
                                asset_esdl_output_profiles[variable_name].values.extend(
                                    self._resample_profile_data_to_fixed_timestep(profile_data)
                                )
                            else:  # ESDLOutputProfilesType.DATE_TIME_PROFILE
                                append_values_to_date_time_profile(
                                    asset_esdl_output_profiles[variable_name],
                                    profile_data,
                                )
                        if self.write_esdl_profiles_to_db:
                            save_data_table_profiles_to_database(
                                list(asset_esdl_output_profiles.values()),
                                optim_simulation_tag,
                            )

                    # -- Test tags -- # do not delete - to be used in test case
                    # prof_loaded_from_influxdb = InfluxDBProfileManager(influxdb_conn_settings)
                    # dicts = [{"tag": "output_esdl_id", "value": energy_system.id}]
                    # prof_loaded_from_influxdb.load_influxdb(
                    #     # '"' + "ResidualHeatSource_72d7" + '"' ,
                    #     asset_name,
                    #     variables_one_hydraulic_system,
                    #     # ["HeatIn.Q"],
                    #     # ["HeatIn.H"],
                    #     # ["Heat_flow"],
                    #     profiles.start_datetime,
                    #     profiles.end_datetime,
                    #     dicts,
                    # )
                    # test = 0.0

                    # ------------------------------------------------------------------------------
                    # Do not delete the code below: is used in the development of profile viewer in
                    # mapeditor
                    # Write database to excel file and read in to recreate the database
                    # database name: input esdl id
                    # tags when saving to database: optim_simulation_tag = {"output_esdl_id":
                    # output_esdl_id}

                    # print("Save ESDL profile data to excel")
                    # excel_prof_saved = ExcelProfileManager(
                    #     source_profile=prof_loaded_from_influxdb
                    # )
                    # file_path_setting = (
                    #     f"C:\\Projects_gitlab\\NWN_dev\\rtc-tools-milp-network\\{asset_name}.xlsx"
                    # )
                    # excel_prof_saved.save_excel(
                    #     file_path=file_path_setting,
                    #     sheet_name=input_energy_system_id
                    # )
                    # print("Read data from Excel")
                    # excel_prof_read = ExcelProfileManager()
                    # excel_prof_read.load_excel(file_path_setting)
                    # print("Create database")
                    # influxdb_profile_manager_create_new = InfluxDBProfileManager(
                    #     influxdb_conn_settings, excel_prof_read
                    # )
                    # optim_simulation_tag = {"output_esdl_id": energy_system.id}
                    # _ = influxdb_profile_manager_create_new.save_influxdb(
                    #     measurement=asset_name,
                    #     field_names=influxdb_profile_manager_create_new.profile_header[1:],
                    #     tags=optim_simulation_tag,
                    # )
                    # ------------------------------------------------------------------------------
                except StopIteration:
                    # If the asset has been deleted, thus also not placed
                    pass
                except Exception:  # TODO fix other places in the where try/except end with pass
                    logger.error(
                        f"During the influxDB profile writing for asset: {asset_name}, the "
                        "following error occured:"
                    )
                    traceback.print_exc()
                    sys.exit(1)

            # TODO: create test case
            # Code that can be used to remove a specific measurment from the database
            # try:
            #     influxdb_profile_manager.influxdb_client.drop_measurement(energy_system.id)
            # except:
            #     pass
            # Code that can be used to check if a specific measurement exists in the database
            # influxdb_profile_manager.influxdb_client.get_list_measurements()

            # Do not delete: Test code still to be used in test case
            # try:
            #     esdl_infl_prof = profs[0]
            #     np.any(isinstance(esdl_infl_prof, esdl.InfluxDBProfile))
            # except:
            #     np.any(isinstance(profs, esdl.InfluxDBProfile))
            # print("Reading InfluxDB profile from test...")
            # prof3 = InfluxDBProfileManager(conn_settings)
            # # prof3.load_influxdb("test", ["Heat_flow"])
            # prof3.load_influxdb('"' + energy_system.id + '"', profiles.profile_header[1:4])
            # # can access values via
            # # prof3.profile_data_list[0-row][0/1-date/value],
            # # .strftime("%Y-%m-%dT%H:%M:%SZ")
            # # prof3.profile_data_list[3][0].strftime("%Y-%m-%dT%H:%M:%SZ")
            # ts_prof = prof3.get_esdl_timeseries_profile("Heat_flow")
            # # np.testing.assert_array_equal(ts_prof.values[0], 45)
            # # np.testing.assert_array_equal(ts_prof.values[1], 900)
            # # np.testing.assert_array_equal(ts_prof.values[2], 5.6)
            # # np.testing.assert_array_equal(ts_prof.values[3], 1.2)
            # # np.testing.assert_array_equal(len(ts_prof.values), 4)
            # # -- Test tags --
            # prof3 = InfluxDBProfileManager(influxdb_conn_settings)
            # dicts = [{"tag": "output_esdl_id", "value": energy_system.id}]
            # prof3.load_influxdb(
            #     '"' + "ResidualHeatSource_72d7" + '"' , ["HeatIn.Q"],
            #     profiles.start_datetime,
            #     profiles.end_datetime,
            #     dicts,
            # )
            # test = 0.0

        # close ESDL output profile database connections
        close_db_connections()

        # ------------------------------------------------------------------------------------------
        # Save esdl file
        # Edwin_marker_esdl_string - line 1224
        if self.esdl_parser_class == mesido.esdl.esdl_parser.ESDLFileParser:
            extension = "_Simulation.esdl" if optimizer_sim else "_GrowOptimized.esdl"
            file_path = Path(self.model_folder) / (Path(self.esdl_file_name).stem + extension)
            self.save_energy_system_to_file(energy_system, file_path=file_path)
        self.optimized_esdl_string = self.convert_energy_system_to_string(
            energy_system=energy_system
        )

        # self.__optimized_energy_system_handler = esh
        # self.optimized_esdl_string = esh.to_string()
        #
        # if self.esdl_string is None:
        #     if optimizer_sim:
        #         filename = run_info.esdl_file.with_name(
        #             f"{run_info.esdl_file.stem}_Simulation.esdl"
        #         )
        #     else:
        #         filename = run_info.esdl_file.with_name(
        #             f"{run_info.esdl_file.stem}_GrowOptimized.esdl"
        #         )
        #     esh.save(str(filename))

    def _write_json_output(
        self,
        results: Union[AliasDict, Dict],
        parameters: Union[AliasDict, Dict],
        bounds: Union[AliasDict, Dict],
        aliases: OrderedDict,
        solver_stats: Dict,
        ensemble_member: int,
    ):
        """
        The results, parameters, bounds are saved as json files which can be used for further
        processing. Aliases are also saved as this allows us to only save the necessary variables.
        :param results: dictionary or Alias dictionary with the results of the optimization problem
        :param parameters: dictionary or Alias dictionary with the parameters of the optimization
        problem
        :param bounds: dictionary or Alias dictionary with the bounds of the optimization problem
        :param aliases: Alias dictionary describing all the aliases for the variables used
        :param solver_stats: solver statistics provided by the solver
        :return:
        """

        workdir = os.path.join(self.output_folder, f"{ensemble_member}")
        if not os.path.exists(workdir):
            os.mkdir(workdir)

        parameters_dict = dict()
        parameter_path = os.path.join(workdir, "parameters.json")
        for key, value in parameters.items():
            new_value = value  # [x for x in value]
            parameters_dict[key] = new_value
        with open(parameter_path, "w") as file:
            json.dump(parameters_dict, fp=file)

        bounds_dict = dict()
        bounds_path = os.path.join(workdir, "bounds.json")
        for key, value in bounds.items():
            if "Stored_heat" not in key:
                new_value = value  # [x for x in value]
                if isinstance(value[0], Timeseries) or isinstance(value[1], Timeseries):
                    new_value = (value[0].values.tolist(), value[1].values.tolist())
                bounds_dict[key] = new_value
        with open(bounds_path, "w") as file:
            json.dump(bounds_dict, fp=file)

        results_dict = dict()
        for key, values in results.items():
            new_value = values.tolist()
            if len(new_value) == 1:
                new_value = new_value[0]
            results_dict[key] = new_value

        results_path = os.path.join(workdir, "results.json")
        with open(results_path, "w") as file:
            json.dump(results_dict, fp=file)

        # save aliases
        alias_dict = {}
        for key, values in aliases.items():
            new_value = values
            alias_dict[key] = new_value

        aliases_path = os.path.join(workdir, "aliases.json")
        with open(aliases_path, "w") as file:
            json.dump(alias_dict, fp=file)

        # save solver_stats
        solver_stats_dict = solver_stats
        solver_stats_path = os.path.join(workdir, "solver_stats.json")
        with open(solver_stats_path, "w") as file:
            json.dump(solver_stats_dict, fp=file)
