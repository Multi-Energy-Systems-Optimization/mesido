from mesido.esdl.esdl_mixin import ESDLMixin
from mesido.esdl.esdl_parser import ESDLFileParser
from mesido.esdl.profile_parser import ProfileReaderFromFile
from mesido.head_loss_class import HeadLossOption
from mesido.physics_mixin import PhysicsMixin
from mesido.qth_not_maintained.qth_mixin import QTHMixin
from mesido.techno_economic_mixin import TechnoEconomicMixin
from mesido.workflows.goals.minimize_tco_goal import MinimizeTCO

import numpy as np

from rtctools.optimization.collocated_integrated_optimization_problem import (
    CollocatedIntegratedOptimizationProblem,
)
from rtctools.optimization.goal_programming_mixin import Goal, GoalProgrammingMixin
from rtctools.optimization.homotopy_mixin import HomotopyMixin
from rtctools.optimization.linearized_order_goal_programming_mixin import (
    LinearizedOrderGoalProgrammingMixin,
)
from rtctools.util import run_optimization_problem


class TargetDemandGoal(Goal):
    priority = 1

    order = 2

    def __init__(self, state, target):
        self.state = state

        self.target_min = target
        self.target_max = target
        self.function_range = (0.0, 2.0 * max(target.values))
        self.function_nominal = np.median(target.values)

    def function(self, optimization_problem, ensemble_member):
        return optimization_problem.state(self.state)


class _GoalsAndOptions:
    def path_goals(self):
        goals = super().path_goals().copy()

        for demand in self.energy_system_components["heat_demand"]:
            target = self.get_timeseries(f"{demand}.target_heat_demand")
            state = f"{demand}.Heat_demand"

            goals.append(TargetDemandGoal(state, target))

        return goals


class HeatProblem(
    _GoalsAndOptions,
    PhysicsMixin,
    LinearizedOrderGoalProgrammingMixin,
    GoalProgrammingMixin,
    ESDLMixin,
    CollocatedIntegratedOptimizationProblem,
):
    def solver_options(self):
        options = super().solver_options()
        options["solver"] = "highs"
        return options

    def update_heat_network_settings(self):
        settings = super().update_heat_network_settings()
        settings["head_loss_option"] = HeadLossOption.LINEARIZED_ONE_LINE_EQUALITY
        return settings


class HeatProblemWithTechnoEconomicMixin(HeatProblem, TechnoEconomicMixin):
    def goals(self):
        goals = super().goals().copy()
        goals.append(MinimizeTCO(priority=2))
        return goals

    def energy_system_options(self):
        options = super().energy_system_options()
        options["neglect_pipe_heat_losses"] = True
        return options


class HeatProblemTvar(HeatProblem):
    def update_heat_network_settings(self):
        settings = super().update_heat_network_settings()
        # We set a low maximum velocity to force the optimization to select a dT of more then 20 deg
        # this is to avoid specifying a new demand profile
        settings["maximum_velocity"] = 0.25
        return settings

    def temperature_carriers(self):
        return self.esdl_carriers  # geeft terug de carriers met multiple temperature options

    def temperature_regimes(self, carrier):
        temperatures = super().temperature_regimes(carrier)
        if carrier == "c362f53a-3eaf-4d96-8ee6-944e77359fed":
            # supply
            temperatures = [80.0, 85.0]

        if carrier == "c362f53a-3eaf-4d96-8ee6-944e77359fed_ret":
            # return
            temperatures = [60.0, 65.0]

        return temperatures

    def constraints(self, ensemble_member):
        constraints = super().constraints(ensemble_member)
        # These constraints are added to allow for a quicker solve
        for carrier_id in self.temperature_carriers().keys():
            temperature_regimes = self.temperature_regimes(carrier_id)
            if len(temperature_regimes) > 0:
                for temperature in temperature_regimes:
                    selected_temp_vec = self.state_vector(f"{carrier_id}_{temperature}")
                    for i in range(1, len(self.times())):
                        constraints.append(
                            (selected_temp_vec[i] - selected_temp_vec[i - 1], 0.0, 0.0)
                        )

        return constraints


class HeatProblemTvarWithTechnoEconomicMixin(HeatProblemTvar, TechnoEconomicMixin):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def goals(self):
        goals = super().goals().copy()
        goals.append(MinimizeTCO(priority=2))
        return goals

    def temperature_regimes(self, carrier):
        temperatures = super().temperature_regimes(carrier)
        if carrier == "c362f53a-3eaf-4d96-8ee6-944e77359fed":
            temperatures = [71.0, 74.0, 86.0]
        return temperatures


class QTHProblem(
    _GoalsAndOptions,
    QTHMixin,
    HomotopyMixin,
    GoalProgrammingMixin,
    ESDLMixin,
    CollocatedIntegratedOptimizationProblem,
):
    pass


if __name__ == "__main__":
    sol = run_optimization_problem(
        HeatProblem,
        esdl_file_name="1a.esdl",
        esdl_parser=ESDLFileParser,
        profile_reader=ProfileReaderFromFile,
        input_timeseries_file="timeseries_import.xml",
    )
    results = sol.extract_results()
    a = 1
