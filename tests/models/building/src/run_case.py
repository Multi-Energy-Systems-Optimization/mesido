import logging

import esdl
from mesido.demand_profile_alternative import DemandProfileAlternative  # still to be used below
from mesido.esdl.esdl_mixin import ESDLMixin
from mesido.esdl.esdl_parser import ESDLFileParser
from mesido.techno_economic_mixin import TechnoEconomicMixin
from mesido.workflows.goals.demand_options_goals import demand_alternatives_goals
from mesido.workflows.io.write_output import ScenarioOutput

import numpy as np

from rtctools.optimization.collocated_integrated_optimization_problem import (
    CollocatedIntegratedOptimizationProblem,
)
from rtctools.optimization.goal_programming_mixin import Goal
from rtctools.optimization.linearized_order_goal_programming_mixin import (
    LinearizedOrderGoalProgrammingMixin,
)
from rtctools.optimization.single_pass_goal_programming_mixin import (
    CachingQPSol,
    SinglePassGoalProgrammingMixin,
)
from rtctools.optimization.timeseries import Timeseries
from rtctools.util import run_optimization_problem


class TargetDemandGoal(Goal):
    priority = 1

    order = 2

    def __init__(self, state: str, target: Timeseries):
        self.state = state
        self.target_min = target
        self.target_max = target
        max_target_value = max(target.values)
        self.function_range = (-max_target_value, max(2.0 * max_target_value, 1.0e6))
        self.function_nominal = max(np.median(target.values), 1.0e6)

    def function(self, optimization_problem, ensemble_member):
        return optimization_problem.state(self.state)


class MinimizeProduction(Goal):
    priority = 2

    order = 1

    def __init__(self, source):
        # self.target_max = 0.0
        # self.function_range = (0.0, 15.0e6)
        self.source = source
        self.function_nominal = 5.0e6

    def function(self, optimization_problem, ensemble_member):
        return optimization_problem.state(f"{self.source}.Heat_source")


class SourcePipeBuilding(
    ScenarioOutput,
    TechnoEconomicMixin,
    LinearizedOrderGoalProgrammingMixin,
    SinglePassGoalProgrammingMixin,
    ESDLMixin,
    CollocatedIntegratedOptimizationProblem,
):

    def solver_options(self):
        options = super().solver_options()
        # Reusing the constraint matrix between priorities to speed up the optimization
        if not hasattr(self, "_building_qpsol"):
            self._building_qpsol = CachingQPSol()
        options["casadi_solver"] = self._building_qpsol
        return options

    def update_heat_network_settings(self):
            settings = super().update_heat_network_settings()
            settings["minimum_velocity"] = 1e-5
            return settings

    def path_goals(self):
        g = super().path_goals().copy()

        # TODO: code under development and to be updated once building parameters
        # The path goals will still be updated once heat and cold demand
        # Currently heat demand matching occurs inheat_physics_mixin via
        # __heat_matching_demand_insulation_constraints

        # Do not delete the code below. Used for manual testing purposes.
        # for demand in self.energy_system_components.get("heat_demand", []):
        #     target = self.get_timeseries(f"{demand}.target_heat_demand")
        #     state = f"{demand}.Heat_demand"
        #     g.append(TargetDemandGoal(state, target))
        for demand in self.energy_system_components.get("cold_demand", []):
            target = self.get_timeseries(f"{demand}.target_cold_demand")
            state = f"{demand}.Cold_demand"
            g.append(TargetDemandGoal(state, target))

        g.extend(demand_alternatives_goals(self))

        for s in self.energy_system_components["heat_source"]:
            g.append(MinimizeProduction(s))

        return g

    def energy_system_options(self):
        options = super().energy_system_options()
        options["include_demand_insulation_options"] = True
        options["neglect_pipe_heat_losses"] = True
        return options

    def demand_alternative_attributes(self, demand_id=None):
        attributes = {
            "alternative_id": [],
            "Tmin_deg": [],
            "profile_id": [],
            "insulation_cost_euro": [],
        }

        # Every measure of the building that contains a demand, and has a HeatingDemand asset, is
        # an alternative for that demand. The profile of the measure's HeatingDemand asset is the
        # alternative demand profile (profile_id) and the measure id names the alternative.
        for dmnd in self.energy_system_components.get("heat_demand", []):
            if demand_id is not None and dmnd != demand_id:
                continue
            # Demands outside a building have no alternatives
            containing_building = self.esdl_assets[dmnd].attributes.get("containingBuilding")
            if containing_building is None:
                continue
            building_id = containing_building.id
            containd_measures = self.building_parameters.get(building_id, {}).get(
                "contained_measure", {}
            )
            for msr_id in containd_measures:
                measure_assets = containd_measures[msr_id].get("measure_assets", {})
                for measure_asset_id in measure_assets:
                    if isinstance(measure_assets[measure_asset_id], esdl.HeatingDemand):
                        attributes["alternative_id"].append(msr_id)
                        # TODO: Tmin and cost are not yet taken from the ESDL
                        attributes["Tmin_deg"].append(0)
                        attributes["profile_id"].append(measure_asset_id)
                        attributes["insulation_cost_euro"].append(0)

        return attributes

    def demand_profile_alternatives(self, demand_id):
        attributes = self.demand_alternative_attributes(demand_id)
        available_demand_insulation_classes = []
        for ii in range(len(attributes["alternative_id"])):
            available_demand_insulation_classes.append(
                DemandProfileAlternative(
                    attributes["alternative_id"][ii],
                    demand_id,
                    attributes["Tmin_deg"][ii],
                    investment_cost_euro=attributes["insulation_cost_euro"][ii],
                    profile_id=attributes["profile_id"][ii],
                )
            )
            # Not working for cold demand yet
            # available_demand_insulation_classes.append(
            #     DemandProfileAlternative(
            #         self.demand_alternative_attributes()["alternative_id"][ii],
            #         name_to_id["CoolingDemand_1"],
            #         self.demand_alternative_attributes()["Tmin_deg"][ii],
            #         self.demand_alternative_attributes()["profile_id"][ii],
            #         self.demand_alternative_attributes()["insulation_cost_euro"][ii],
            #     )
            # )

        return available_demand_insulation_classes
   

if __name__ == "__main__":
    import time

    start_time = time.time()
    # This is a rough case and still to be used
    solution = run_optimization_problem(
        SourcePipeBuilding,
        # log_level=logging.DEBUG,
        esdl_file_name="source buildingsink with multiple demand profiles.esdl",
        esdl_parser=ESDLFileParser,
        # Do not delete: to be used in the next step of development -> specify measure asset
        # profile via csv file
        # profile_reader=ProfileReaderFromFile,
        # input_timeseries_file="timeseries_import.csv",
    )

    results = solution.extract_results()

    print("Execution time: " + time.strftime("%M:%S", time.gmtime(time.time() - start_time)))
