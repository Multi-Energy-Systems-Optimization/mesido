import esdl

from mesido.esdl.esdl_additional_vars_mixin import ESDLAdditionalVarsMixin
from mesido.demand_profile_alternative import DemandProfileAlternative
from mesido.esdl.esdl_mixin import ESDLMixin
from mesido.esdl.esdl_parser import ESDLFileParser
from mesido.esdl.profile_parser import ProfileReaderFromFile
from mesido.techno_economic_mixin import TechnoEconomicMixin
from mesido.workflows.goals.demand_options_goals import demand_alternatives_goals

import casadi as ca
import numpy as np

from rtctools.optimization.collocated_integrated_optimization_problem import (
    CollocatedIntegratedOptimizationProblem,
)
from rtctools.optimization.goal_programming_mixin import Goal, GoalProgrammingMixin
from rtctools.optimization.linearized_order_goal_programming_mixin import (
    LinearizedOrderGoalProgrammingMixin,
)
from rtctools.util import run_optimization_problem


class TargetHeatGoal(Goal):
    priority = 1
    order = 1

    target_min = 0.0
    target_max = 0.0

    def __init__(self, state, profiles, profile_bools):
        self.state = state
        self.profiles = profiles
        self.profile_bools = profile_bools

        max_profile = max(
            np.max(np.abs(profile.values))
            for profile in profiles
        )
        self.function_range = (-max_profile, max_profile)
        self.function_nominal = max(max_profile, 1.0)

    def function(self, optimization_problem, ensemble_member):
        y = optimization_problem.state(self.state)

        selected_target = 0.0
           
        for profile, selector_name in zip(self.profiles, self.profile_bools):
            is_insulation_active_var = optimization_problem.state(selector_name)
            selected_target += ca.times(
                ca.DM(profile.values),
                is_insulation_active_var,
            )

        # y - x_t*b_t
        return y - selected_target 


class MinimizeSourcesHeatGoal(Goal):
    priority = 2

    order = 1

    def __init__(self, source):
        self.target_max = 0.0
        self.function_range = (0.0, 10e6)
        self.source = source
        self.function_nominal = 1.0e6

    def function(self, optimization_problem, ensemble_member):
        return optimization_problem.state(f"{self.source}.Heat_source")


class MinimizeSourcesFlowGoal(Goal):
    priority = 3

    order = 1

    def __init__(self, source):
        self.source = source

    def function(self, optimization_problem, ensemble_member):
        return optimization_problem.state(f"{self.source}.Q")


# test 1. selecting the lowest heating demands passed on minimising the source milp production
class HeatProblem(
    ESDLAdditionalVarsMixin,
    TechnoEconomicMixin,
    LinearizedOrderGoalProgrammingMixin,
    GoalProgrammingMixin,
    ESDLMixin,
    CollocatedIntegratedOptimizationProblem,
):
    def path_goals(self):
        goals = super().path_goals().copy()

        for s in self.energy_system_components["heat_source"]:
            goals.append(MinimizeSourcesHeatGoal(s))

        goals.extend(demand_alternatives_goals(self))

        return goals

    def energy_system_options(self):
        options = super().energy_system_options()
        options["heat_loss_disconnected_pipe"] = True
        options["include_demand_alternative_options"] = True

        return options

    def times(self, variable=None) -> np.ndarray:
        return super().times(variable)[:5]

    def base_demand_load(self, demand_id):
        base_target_profile = self.get_timeseries(f"{demand_id}.target_heat_demand")
        return base_target_profile.values

    def demand_alternative_attributes(self):
        attributes = {
            "alternative_id": ["A", "B", "C"],
            "scaling_factor": [0.6, 0.9, 2.0],  # factor of 2 is specifically chosen for testing
            "Tmin_deg": [50, 60, 70],
            "insulation_cost_euro": [5.0e6, 2.0e6, 1.0e6],
        }
        return attributes

    def demand_profile_alternatives(self, demand_id):
        attributes = self.demand_alternative_attributes()
        available_demand_insulation_classes = []
        for ii in range(len(attributes["alternative_id"])):
            available_demand_insulation_classes.append(
                DemandProfileAlternative(
                    attributes["alternative_id"][ii],
                    demand_id,
                    # TODO: Tmin and cost are not yet taken from the ESDL
                    attributes["Tmin_deg"][ii],
                    attributes["scaling_factor"][ii],
                    attributes["insulation_cost_euro"][ii],
                )
            )
        return available_demand_insulation_classes

    def solver_options(self):
        options = super().solver_options()
        options["solver"] = "highs"
        return options

    @property
    def esdl_assets(self):
        assets = super().esdl_assets

        asset = next(a for a in assets.values() if a.name == "Pipe5")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe5_ret")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe6")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe6_ret")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe7")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe7_ret")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe8")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe8_ret")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe21")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe21_ret")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe22")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe22_ret")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL

        return assets

    def pipe_classes(self, p):
        return self._override_pipe_classes.get(p, [])


# test 1b. ensure that the milp problem works when specifying only 1 insulation level for 1 demand
class HeatProblemB(
    TechnoEconomicMixin,
    LinearizedOrderGoalProgrammingMixin,
    GoalProgrammingMixin,
    ESDLMixin,
    CollocatedIntegratedOptimizationProblem,
):
    def path_goals(self):
        goals = super().path_goals().copy()

        for s in self.energy_system_components["heat_source"]:
            goals.append(MinimizeSourcesHeatGoal(s))

        goals.extend(demand_alternatives_goals(self))

        return goals

    def energy_system_options(self):
        options = super().energy_system_options()
        options["heat_loss_disconnected_pipe"] = True
        options["include_demand_alternative_options"] = True

        return options

    def times(self, variable=None) -> np.ndarray:
        return super().times(variable)[:5]

    def demand_alternative_attributes(self):
        attributes = {
            "alternative_id": ["A", "B", "C"],
            "scaling_factor": [0.6, 0.9, 1.0],
            "Tmin_deg": [50, 60, 70],
            "insulation_cost_euro": [5.0e6, 2.0e6, 1.0e6],
        }
        return attributes

    def demand_profile_alternatives(self, demand_id):
        name_to_id = self.esdl_asset_name_to_id_map
        available_demand_insulation_classes = []
        for ii in range(len(self.demand_alternative_attributes()["alternative_id"])):
            available_demand_insulation_classes.append(
                DemandProfileAlternative(
                    self.demand_alternative_attributes()["alternative_id"][ii],
                    name_to_id["HeatingDemand_e6b3"],
                    self.demand_alternative_attributes()["Tmin_deg"][ii],
                    self.demand_alternative_attributes()["scaling_factor"][ii],
                    self.demand_alternative_attributes()["insulation_cost_euro"][ii],
                )
            )
        # Only make insulation level C available for HeatingDemand_f15e
        available_demand_insulation_classes.append(
            DemandProfileAlternative(
                self.demand_alternative_attributes()["alternative_id"][2],
                name_to_id["HeatingDemand_f15e"],
                self.demand_alternative_attributes()["Tmin_deg"][2],
                self.demand_alternative_attributes()["scaling_factor"][2],
                self.demand_alternative_attributes()["insulation_cost_euro"][2],
            )
        )

        return available_demand_insulation_classes

    def solver_options(self):
        options = super().solver_options()
        options["highs"] = {}
        return options

    @property
    def esdl_assets(self):
        assets = super().esdl_assets

        asset = next(a for a in assets.values() if a.name == "Pipe6")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe6_ret")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe5")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe5_ret")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe21")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe21_ret")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe22")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe22_ret")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe8")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL
        asset = next(a for a in assets.values() if a.name == "Pipe8_ret")
        asset.attributes["state"] = esdl.AssetStateEnum.OPTIONAL

        return assets

    def pipe_classes(self, p):
        return self._override_pipe_classes.get(p, [])


# TODO: add test code below in future work:
# # test 2. Insulating specific demands to either ensure Tmin is low enough add specific LT
# sources and thus ensuring enough production capacity or to reduce milp demand enough such that
# total demand is below total production capacity, but not cost effective, thus trying to insulate
# as minimal as possible.
# class HeatProblemSources(
#     HeatMixin,
#     LinearizedOrderGoalProgrammingMixin,
#     GoalProgrammingMixin,
#     ESDLMixin,
#     CollocatedIntegratedOptimizationProblem,
# ):
#     def path_goals(self):
#         goals = super().path_goals().copy()

#         for s in self.energy_system_components["heat_source"]:
#             goals.append(MinimizeSourcesFlowGoal(s))

#         return goals

#     def temperature_carriers(self):
#         return self.esdl_carriers

#     def temperature_regimes(self, carrier):
#         # TODO: these temperatures still need to be decided upon based on the tests
#         temperatures = []
#         if carrier == 1:
#             # primsupply
#             temperatures = [90.0, 80.0]
#         elif carrier == 2:
#             # primreturn
#             temperatures = [60.0, 65.0]
#         elif carrier == 3:
#             # secsupply
#             temperatures = [70.0, 60.0]
#         elif carrier == 4:
#             # secreturn
#             temperatures = [50.0, 40.0]

#         return temperatures


if __name__ == "__main__":
    import time

    start_time = time.time()
    heat_problem = run_optimization_problem(
        HeatProblem,
        # HeatProblemB,
        esdl_file_name="Insulation.esdl",
        esdl_parser=ESDLFileParser,
        profile_reader=ProfileReaderFromFile,
        input_timeseries_file="timeseries_import.xml",
    )
    results = heat_problem.extract_results()
    print("Execution time: " + time.strftime("%M:%S", time.gmtime(time.time() - start_time)))
