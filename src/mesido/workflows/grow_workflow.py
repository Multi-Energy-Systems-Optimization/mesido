import gc
import locale
import logging
import os
import sys
import time
from cmath import nan
from typing import Dict

from mesido.esdl.esdl_additional_vars_mixin import ESDLAdditionalVarsMixin
from mesido.esdl.esdl_mixin import DBAccessType, ESDLMixin
from mesido.head_loss_class import HeadLossOption
from mesido.potential_errors import reset_potential_errors
from mesido.techno_economic_mixin import TechnoEconomicMixin
from mesido.workflows.goals.minimize_tco_goal import MinimizeTCO
from mesido.workflows.io.write_output import ScenarioOutput
from mesido.workflows.utils.adapt_profiles import (
    adapt_hourly_year_profile_to_day_averaged_with_hourly_peak_day,
)
from mesido.workflows.utils.error_types import NetworkErrors, potential_error_to_error
from mesido.workflows.utils.helpers import main_decorator, run_optimization_problem_solver

import numpy as np

from rtctools._internal.alias_tools import AliasDict
from rtctools.optimization.collocated_integrated_optimization_problem import (
    CollocatedIntegratedOptimizationProblem,
)
from rtctools.optimization.goal_programming_mixin_base import Goal
from rtctools.optimization.linearized_order_goal_programming_mixin import (
    LinearizedOrderGoalProgrammingMixin,
)
from rtctools.optimization.single_pass_goal_programming_mixin import (
    CachingQPSol,
    SinglePassGoalProgrammingMixin,
)

DB_HOST = "172.17.0.2"
DB_PORT = 8086
DB_NAME = "Warmtenetten"
DB_USER = "admin"
DB_PASSWORD = "admin"

logger = logging.getLogger("mesido")
logger.setLevel(logging.INFO)

locale.setlocale(locale.LC_ALL, "")

ns = {"fews": "http://www.wldelft.nl/fews", "pi": "http://www.wldelft.nl/fews/PI"}

WATT_TO_MEGA_WATT = 1.0e6
WATT_TO_KILO_WATT = 1.0e3


class TargetHeatGoal(Goal):
    priority = 1

    order = 2

    def __init__(self, state, target):
        self.state = state

        self.target_min = target
        self.target_max = target
        try:
            self.function_range = (-1.0e6, max(2.0 * max(target.values), 1.0e6))
            self.function_nominal = max(np.median(target.values), 1.0e6)
        except Exception:
            self.function_range = (-1.0e6, max(2.0 * target, 1.0e6))
            self.function_nominal = max(target, 1.0e6)

    def function(self, optimization_problem, ensemble_member):
        return optimization_problem.state(self.state)


def _mip_gap_settings(mip_gap_name: str, problem) -> Dict[str, float]:
    """Creating the same MIP gap settings for all solvers."""

    options = {}
    if hasattr(problem, "_EndScenarioSizing__priority"):
        if problem._EndScenarioSizing__priority == 1:
            options[mip_gap_name] = 1e-5
        else:
            if hasattr(problem, "_stage"):
                if problem._stage == 1:
                    options[mip_gap_name] = 0.005
                else:
                    options[mip_gap_name] = 0.01
            else:
                options[mip_gap_name] = 0.02

    return options


def estimate_and_update_progress_status(self, priority):
    """Estimate the progress of the optimization workflow. Currently the tasks completed in this
    workflow is used to estimate the progress (ratio between 0 and 1). The task completed ratio is
    the number of tasks completed divided by the total number of tasks. The total number of tasks
    is estimated based on the stage number and the priority of the task. The progress is then
    passed to the workflow progress status function (OMOTES back end)."""
    # TODO: the estimates below needs to be improved in the future instead of using task numbers

    if self._workflow_progress_status is None:
        logger.error("The workflow progress status function is not set. Cannot estimate progress.")
        exit(1)

    if self._total_stages == 1:
        denominator = 2.0
        if priority == 1:  # match heat demand
            numerator = 1.0
        elif priority == 2:  # minimize TCO
            numerator = 2.0
        else:
            sys.exit(
                f"The function does not cater for stage number:{self._stage} & priority:{priority}"
            )
    elif self._total_stages == 2:
        denominator = 4.0 + 2.0 * self.heat_network_settings["minimize_head_losses"]
        if priority == 1 and self._stage == 1:  # match heat demand
            numerator = 1.0
        elif priority == 2 and self._stage == 1:  # minimize TCO
            numerator = 2.0
        elif priority == 1 and self._stage == 2:  # match heat demand
            numerator = 3.0
        elif priority == 2 and self._stage == 2:  # minimize TCO
            numerator = 4.0
        elif priority == (2**31 - 2) and self._stage == 2:  # head loss optimization
            numerator = 5.0
        elif priority == (2**31 - 1) and self._stage == 2:  # hydraulic power optimization
            numerator = 6.0
        else:
            sys.exit(
                f"The function does not cater for stage number:{self._stage} & priority:{priority}"
            )
    else:
        sys.exit(
            f"The stage number: {self._stage} is higher then the total stages"
            f" expected: {self._total_stages}. Assuming the stage numbering starts at 1."
        )

    # This kwarg only exists when the code is used in OMOTES backend
    task_quantity_perc_completed = numerator / denominator
    self._workflow_progress_status(
        task_quantity_perc_completed,
        f"Optimization task {numerator} out of {denominator} has completed",
    )  # In the future this ratio might differ from the step being completed


solver_messages = {
    "Time_limit": {
        "highs": "Time limit reached",
        "cplex": "time limit exceeded",
        "gurobi": "TIME_LIMIT",
    }
}


def is_stage_rerun_required(solution) -> bool:
    """
    Staged optimization: Check if stage 2 has failed while using the HIGHS solver. If the failure
    is due to Infeasibility in priority 2 then return True to flag that a rerun is required of the
    specific stage.
    Note: It is assumed that priority 2 in stage 2 is MinimizeTCO
    """

    solver_success, _ = solution.solver_success(solution.solver_stats, False)
    priorities_output = solution._priorities_output

    if not solver_success and solution._stage == 2:
        if solution._EndScenarioSizing__priority == 2:
            is_priority_infeasible = (
                len(priorities_output[-1]) >= 5
                and priorities_output[-1][4]["return_status"] == "Infeasible"
            )
            if is_priority_infeasible:
                logger.warning(
                    "Stage 2, priority 2 is infeasible. A rerun requirement has been set."
                )
                return True
        else:
            # Ensure that the last completed priority is 2
            logger.error(
                "Staged optimization: Expected stage 2, priority 2 in _priorities_output but "
                f"priority number: {solution._EndScenarioSizing__priority} was found instead."
            )
            sys.exit(1)

        return False
    else:
        return False


def check_solver_succes_grow_problem(solution):
    solver_success, _ = solution.solver_success(solution.solver_stats, False)
    if not solver_success:
        if (
            solution.solver_stats["return_status"]
            == solver_messages["Time_limit"][solution.solver_options()["solver"]]
            and solution.objective_value > 1e-6
        ):
            logger.error(
                f"Optimization maximum allowed time limit reached for stage: "
                f"{solution._stage}, priority: {solution._EndScenarioSizing__priority}"
            )
            exit(1)
        else:
            logger.error(
                f"Unsuccessful: unexpected error for stage: {solution._stage}, "
                f"priority: {solution._EndScenarioSizing__priority}."
            )
            exit(1)


class SolverHIGHS:
    def solver_options(self):
        options = super().solver_options()
        options["casadi_solver"] = self._qpsol
        options["solver"] = "highs"
        highs_options = options["highs"] = {}
        highs_options.update(_mip_gap_settings("mip_rel_gap", self))

        options["gurobi"] = None
        options["cplex"] = None

        return options


class SolverHIGHSNoPresolve(SolverHIGHS):
    def solver_options(self):
        options = super().solver_options()
        if self._EndScenarioSizing__priority == 2:
            options["highs"]["presolve"] = "off"
            logger.warning(
                f"HIGHS solver: presolve is switched off for priority: 2 of "
                f"stage: {self._stage}."
            )

        return options


class SolverGurobi:
    def solver_options(self):
        options = super().solver_options()
        options["casadi_solver"] = self._qpsol
        options["solver"] = "gurobi"
        gurobi_options = options["gurobi"] = {}
        gurobi_options.update(_mip_gap_settings("MIPgap", self))
        gurobi_options["threads"] = 4
        gurobi_options["LPWarmStart"] = 2

        options["highs"] = None

        return options


class SolverCPLEX:
    def solver_options(self):
        options = super().solver_options()
        options["casadi_solver"] = self._qpsol
        options["solver"] = "cplex"
        cplex_options = options["cplex"] = {}
        cplex_options.update(_mip_gap_settings("CPX_PARAM_EPGAP", self))
        cplex_options["CPXPARAM_Threads"] = 10

        options["highs"] = None

        return options


class EndScenarioSizing(
    SolverHIGHS,
    ScenarioOutput,
    ESDLAdditionalVarsMixin,
    TechnoEconomicMixin,
    LinearizedOrderGoalProgrammingMixin,
    SinglePassGoalProgrammingMixin,
    ESDLMixin,
    CollocatedIntegratedOptimizationProblem,
):
    """
    This class is the base class to run all the other EndScenarioSizing classes from.

    HIGHS is now the standard solver and gurobi only to be used when called specifically.

    Goal priorities are:
    1. Demand matching (e.g. minimize (heat demand - heat consumed))
    2. minimize TCO = Capex + Opex*lifetime
    """

    def __init__(
        self, error_type_check: str = NetworkErrors.HEAT_NETWORK_ERRORS, *args, **kwargs
    ) -> None:
        reset_potential_errors()  # This needed to clear the Singleton which is persistent

        # Set error type check before calling super().__init__ so it's available during init
        self._error_type_check = error_type_check

        super().__init__(*args, **kwargs)

        self._override_hn_options = {}

        self._number_of_years = 30.0

        self.__indx_max_peak = None
        self.__day_steps = kwargs.get("_day_steps", 5)

        # self._override_pipe_classes = {}

        # variables for solver settings
        self._qpsol = None

        self._hot_start = False

        # Store (time taken, success, objective values, solver stats) per priority
        self._priorities_output = []
        self.__priority = None
        self.__priority_timer = None

        self.__heat_demand_bounds = dict()
        self.__heat_demand_nominal = dict()

        self._save_json = False

        self._workflow_progress_status = kwargs.get("update_progress_function", None)

    def update_heat_network_settings(self):
        settings = super().update_heat_network_settings()
        # default setting to cater for ~ 10kW heat, DN800 pipe at dT = 40 degrees Celcuis
        settings["minimum_velocity"] = 1.0e-4

        settings["maximum_velocity"] = 3.0
        settings["head_loss_option"] = HeadLossOption.NO_HEADLOSS
        return settings

    def parameters(self, ensemble_member):
        parameters = super().parameters(ensemble_member)
        parameters["peak_day_index"] = self.__indx_max_peak
        parameters["time_step_days"] = self.__day_steps
        parameters["number_of_years"] = self._number_of_years
        for b in self.energy_system_components.get("heat_buffer", []):
            parameters[f"{b}.init_Heat"] = nan
        return parameters

    def pre(self):
        self._qpsol = CachingQPSol()

        super().pre()

    def read(self):
        """
        Reads the yearly profile with hourly time steps and adapt to a daily averaged profile
        except for the day with the peak demand.
        """
        super().read()

        potential_error_to_error(self._error_type_check)

        (
            self.__indx_max_peak,
            self.__heat_demand_nominal,
            self.__cold_demand_nominal,
        ) = adapt_hourly_year_profile_to_day_averaged_with_hourly_peak_day(self, self.__day_steps)

        logger.info("HeatProblem read")

    def bounds(self):
        bounds = super().bounds()
        bounds.update(self.__heat_demand_bounds)
        return bounds

    def variable_nominal(self, variable):
        if variable in self.__heat_demand_nominal:
            return self.__heat_demand_nominal[variable]
        elif variable in self.__cold_demand_nominal:
            return self.__cold_demand_nominal[variable]
        else:
            return super().variable_nominal(variable)

    def energy_system_options(self):
        # TODO: make empty placeholder in HeatProblem we don't know yet how to put the global
        #  constraints in the ESDL e.g. min max pressure
        options = super().energy_system_options()
        options["maximum_temperature_der"] = np.inf
        options["heat_loss_disconnected_pipe"] = True

        return options

    def path_goals(self):
        goals = super().path_goals().copy()
        bounds = self.bounds()

        demand_type = ["heat_demand", "cold_demand"]
        for dtype in demand_type:
            for demand in self.energy_system_components.get(dtype, []):
                target = self.get_timeseries(f"{demand}.target_{dtype}")
                if bounds[f"{demand}.HeatIn.Heat"][1] < max(target.values):
                    logger.warning(
                        f"{demand} has a flow limit, {bounds[f'{demand}.HeatIn.Heat'][1]}, "
                        f"lower than what is required for the maximum demand {max(target.values)}"
                    )
                # TODO:
                # update this caclulation to bounds[f"{demand}.HeatIn.Heat"][1]/ dT * Tsup & move
                # to potential_errors variable
                state = f"{demand}.{dtype[0].upper() + dtype[1:]}"

                goals.append(TargetHeatGoal(state, target))

        return goals

    def goals(self):
        goals = super().goals().copy()
        # We do a minization of TCO consisting of CAPEX and OPEX over 25 years
        # CAPEX is based upon the boolean placement variables and the optimized maximum sizes
        # Note that CAPEX for geothermal and ATES is also dependent on the amount of doublets
        # In practice this means that the CAPEX is mainly driven by the peak day problem
        # The OPEX is based on the Source strategy which is computed on the __daily_avg variables
        # The OPEX thus is based on an avg strategy and discrepancies due to fluctuations intra-day
        # are possible.
        # The idea behind the two timelines is that the optimizer can make the OPEX vs CAPEX
        # trade-offs

        goals.append(
            MinimizeTCO(
                priority=2,
                number_of_years=self._number_of_years,
                minimum_tco=getattr(self, "_minimum_tco", None),
            )
        )

        return goals

    def constraints(self, ensemble_member):
        constraints = super().constraints(ensemble_member)

        minimum_tco = getattr(self, "_minimum_tco", None)
        if minimum_tco is not None:
            tco_goal = next(
                goal
                for goal in self.goals()
                if isinstance(goal, MinimizeTCO) and goal.priority == 2
            )
            constraints.append(
                (
                    (tco_goal.function(self, ensemble_member) - tco_goal.minimum_tco) /
                    tco_goal.function_nominal,
                    0.0,
                    np.inf,
                )
            )

        for a in self.energy_system_components.get("ates", []):
            if a not in self.energy_system_components.get("low_temperature_ates", []):
                stored_heat = self.state_vector(f"{a}.Stored_heat")
                constraints.append(((stored_heat[-1] - stored_heat[0]), 0.0, np.inf))
                ates_temperature = self.state_vector(f"{a}.Temperature_ates")
                constraints.append(((ates_temperature[-1] - ates_temperature[0]), 0.0, np.inf))

        for b in self.energy_system_components.get("heat_buffer", {}):
            vars = self.state_vector(f"{b}.Heat_buffer")
            symbol_stored_heat = self.state_vector(f"{b}.Stored_heat")
            constraints.append(
                (
                    symbol_stored_heat[self.__indx_max_peak]
                    - symbol_stored_heat[self.__indx_max_peak + 24],
                    -np.inf,
                    0.0,
                )
            )

            ind_peak = int(self.__indx_max_peak)
            constraints.append((vars[:ind_peak], 0.0, 0.0))
            constraints.append(
                (
                    vars[ind_peak + 24 :],
                    0.0,
                    0.0,
                )
            )

        # TODO: confirm if volume or heat balance is required over year. This will
        # determine if cyclic contraint below is for stored_heat or stored_volume
        # Add stored_heat cyclic constraint, this will also ensure that the total heat
        # change in the wko is 0 over the timeline
        # Note:
        #   - WKO in cooling mode: Hot well is being charged with heat and the cold well is
        # being discharged
        #   - WKO in heating mode: Cold well is being charged and the hot well is being
        #     discharged.
        # for a in self.energy_system_components.get("low_temperature_ates", []):
        #     stored_heat = self.state_vector(f"{a}.Stored_heat")
        #     constraints.append(((stored_heat[-1] - stored_heat[0]), 0.0, 0.0))
        # This code below might be needed
        # Add stored_heat cyclic constraint, this will also ensure that the volume
        # into the lower temp & out of the higher temp is the same as the volume
        # out of the lower temp & into the higher temp over the timeline.
        # Note:
        #   - Volume increase: Hot well is being charged and the cold well is being
        #     discharged. -> WKO in cooling mode
        #   - Volume decrease: Cold well is being charged and the hot well is being
        #     discharged. -> WKO in heating mode

        for ates_id in self.energy_system_components.get("low_temperature_ates", []):
            stored_volume = self.state_vector(f"{ates_id}.Stored_volume")
            volume_usage = 0.0
            volume_usage = stored_volume[0] - stored_volume[-1]
            constraints.append((volume_usage, 0.0, 0.0))

        return constraints

    def history(self, ensemble_member):
        return AliasDict(self.alias_relation)

    def solver_options(self):
        options = super().solver_options()
        if options["solver"] == "highs":
            highs_options = options["highs"]
            if self.__priority == 1:
                highs_options["time_limit"] = 600
            else:
                highs_options["time_limit"] = 100000
        return options

    def solver_success(self, solver_stats, log_solver_failure_as_error):
        success, log_level = super().solver_success(solver_stats, log_solver_failure_as_error)

        # Allow time-outs for CPLEX and CBC
        if (
            solver_stats["return_status"] == "time limit exceeded"
            or solver_stats["return_status"] == "stopped - on maxnodes, maxsols, maxtime"
        ):
            if self.objective_value > 1e10:
                # Quick check on the objective value. If no solution was
                # found, this is typically something like 1E50.
                return success, log_level

            return True, logging.INFO
        elif solver_stats["return_status"] == "integer optimal with unscaled infeasibilities":
            return True, logging.INFO
        else:
            return success, log_level

    def priority_started(self, priority):
        goals_print = set()
        for goal in [*self.path_goals(), *self.goals()]:
            if goal.priority == priority:
                goals_print.update([str(type(goal))])
        logger.info(f"{goals_print}")
        self.__priority = priority
        self.__priority_timer = time.time()

        super().priority_started(priority)

    def priority_completed(self, priority):
        super().priority_completed(priority)

        self._hot_start = True

        time_taken = time.time() - self.__priority_timer
        self._priorities_output.append(
            (
                priority,
                time_taken,
                True,
                self.objective_value,
                self.solver_stats,
            )
        )

        if priority == 1 and self.objective_value > 1e-6 and not self.csv_ensemble_mode:
            results = self.extract_results()
            self.__heat_demand_match_check(results)
            raise RuntimeError("The heating demand is not matched")

        if self._workflow_progress_status is not None:
            estimate_and_update_progress_status(self, priority)

    def post(self):
        # In case the solver fails, we do not get in priority_completed(). We
        # append this last priority's statistics here in post().
        # TODO: check if we still need this small part of code below
        solver_success, _ = self.solver_success(self.solver_stats, False)
        if not solver_success:
            time_taken = time.time() - self.__priority_timer
            self._priorities_output.append(
                (
                    self.__priority,
                    time_taken,
                    False,
                    self.objective_value,
                    self.solver_stats,
                )
            )

        super().post()
        # bounds = self.bounds()
        # Optimized ESDL
        # Assume there are either no stages (write updated ESDL) or a maximum of 2 stages
        # (only write final results when the stage number is the final stage)
        # TODO: once database testing has been added, check that the results have only been written
        # once.
        try:
            if self._stage == 0:
                logger.error(
                    f"The stage number is: {self._stage} and it is excpected that the"
                    " stage numbering starts at 1 instead."
                )
                sys.exit(1)
            if self._total_stages == self._stage:  # When staging does exists
                if solver_success:
                    self._write_updated_esdl(self._ESDLMixin__energy_system_handler.energy_system)
                else:
                    logger.warning("Optimization was not successful: Updated esdl is not created.")
            elif self._total_stages < self._stage:
                logger.error(
                    f"The stage number: {self._stage} is higher then the total stages"
                    f" expected: {self._total_stages}. Assuming the stage numbering starts at 1."
                )
                sys.exit(1)

        except AttributeError:
            # Staging does not exist
            self._write_updated_esdl(self._ESDLMixin__energy_system_handler.energy_system)
        except Exception:
            logger.error("Unkown error occured when evaluating self._stage for _write_updated_esdl")
            sys.exit(1)

        for e_m in range(self.ensemble_size):
            results = self.extract_results(e_m)
            parameters = self.parameters(e_m)

            self.__heat_demand_match_check(results, e_m)

            if os.path.exists(self.output_folder) and self._save_json:
                bounds = self.bounds()
                aliases = self.alias_relation._canonical_variables_map
                solver_stats = self.solver_stats
                self._write_json_output(results, parameters, bounds, aliases, solver_stats, e_m)

    def __heat_demand_match_check(self, results: AliasDict, e_m: int = 0) -> None:
        """
        Checks if the heat demand is not matched and provides potential causes in the
        logger.

        Args:
            results: Alias dictionary of the results after the optimization
            e_m: Ensemble member index
        """
        parameters = self.parameters(e_m)
        bounds = self.bounds()
        id_to_name_map = self.esdl_asset_id_to_name_map

        tolerance = 1.0e-4  # 0.01%
        all_mismatch_indexes = set()
        demand_not_matched = False
        for d in self.energy_system_components.get("heat_demand", []):
            realized_demand = results[f"{d}.Heat_demand"]
            target = self.get_timeseries(f"{d}.target_heat_demand", ensemble_member=e_m).values
            parameters[f"{d}.target_heat_demand"] = target.tolist()
            timesteps = np.diff(
                self.get_timeseries(f"{d}.target_heat_demand", ensemble_member=e_m).times
            )
            demand_gap = (target - realized_demand)[1:]
            shortage_mask = demand_gap > 1e-3
            mismatch_indexes = np.where(shortage_mask)[0] + 1
            all_mismatch_indexes.update(mismatch_indexes.tolist())

            delta_energy = np.sum(demand_gap[shortage_mask] * timesteps[shortage_mask] / 1.0e9)
            if delta_energy >= 1.0:
                demand_not_matched = True
                logger.warning(
                    f"For demand {id_to_name_map[d]} the target is not matched by"
                    f" {delta_energy} GJ"
                )

        # Lists potential producers and pipes that might be the cause of the heat demand not
        # being matched.
        mismatch_indexes = np.array(sorted(all_mismatch_indexes), dtype=int)
        if demand_not_matched and len(mismatch_indexes) > 0:
            maxed_producers = set()
            for producer in self.energy_system_components.get("heat_source", []):
                max_size_key = f"{producer}__max_size"

                max_size = float(results[max_size_key][0])
                upper_bound = self._get_max_value(bounds[max_size_key][1])
                near_upper_bound = np.isclose(max_size, upper_bound, rtol=tolerance, atol=1.0e-9)
                if not near_upper_bound:
                    continue

                heat_produced = np.asarray(results[f"{producer}.Heat_source"])
                produced_on_mismatch = heat_produced[mismatch_indexes]
                maxed_now = produced_on_mismatch >= (1.0 - tolerance) * max_size
                if np.any(maxed_now):
                    maxed_producers.add(id_to_name_map.get(producer, producer))

            logger.warning(
                f"At some of timestep indexes {mismatch_indexes.tolist()} where the demand is not "
                f"matched, the heat production by the following heat producers is maximised: "
                f"{sorted(maxed_producers) if maxed_producers else 'none'}"
            )

            coeff_limit = 0.75
            velocity_check = coeff_limit * self.heat_network_settings["maximum_velocity"]
            high_velocity_pipes = set()
            for pipe in self.energy_system_components.get("heat_pipe", []):
                diameter = float(results[f"{pipe}__hn_diameter"][0])

                diameter_upper_bound = self._get_max_value(bounds[f"{pipe}__hn_diameter"][1])
                near_upper_bound = np.isclose(
                    diameter,
                    diameter_upper_bound,
                    rtol=tolerance,
                    atol=1.0e-9,
                )
                if not near_upper_bound:
                    continue

                area = 0.25 * np.pi * diameter**2
                velocity = np.abs(np.asarray(results[f"{pipe}.Q"]) / area)
                if np.any(velocity[mismatch_indexes] > velocity_check):
                    high_velocity_pipes.add(id_to_name_map.get(pipe, pipe))

            logger.warning(
                f"At some of indexes {mismatch_indexes.tolist()} where the demand is not matched "
                f"there are pipes with velocities above {velocity_check:.2f} m/s: "
                f"{sorted(high_velocity_pipes) if high_velocity_pipes else 'none'}"
            )


class EndScenarioSizingHIGHS(EndScenarioSizing):
    """
    HIGHS is now the standard solver and gurobi only to be used when called specifically.
    Currently, the classes in HIGHS are maintained such that the same 'old' function calling can be
    used for the code running in NWN.
    """

    pass


class EndScenarioSizingDiscounted(EndScenarioSizing):
    """
    The Discounted Annualized Cost is used as the objective function.
    Changing the objective function is done by setting the 'discounted_annualized_cost' option
    to True

    Goal priorities are:
    1. Match heat demand with target
    2. Minimize annualized TCO = discounted annualized CAPEX (function of technical lifetime
    of each asset) + annual OPEX.
    """

    def energy_system_options(self):
        options = super().energy_system_options()

        options["discounted_annualized_cost"] = True

        return options


class EndScenarioSizingHeadLoss(EndScenarioSizing):
    """
    EndScenarioSizing optimisation including the linearised inequality DarcyWeisbach Head loss
    relations

    The minimize_head_losses setting can be set to False as the pumping costs can be included in
    the TCO, it does require a price profile to be added to the electricity carrier, else it should
    be set to True.
    """

    def update_heat_network_settings(self):
        settings = super().update_heat_network_settings()

        settings["head_loss_option"] = HeadLossOption.LINEARIZED_N_LINES_WEAK_INEQUALITY
        settings["minimize_head_losses"] = True
        return settings


class EndScenarioSizingHeadLossDiscounted(EndScenarioSizingHeadLoss, EndScenarioSizingDiscounted):
    pass


class SettingsStaged:
    """
    Additional settings to be used when a staged approach should be implemented.
    Staged approach currently entails 2 stages:
    1. optimisation without heat losses and thus a much smaller MIPgap (in solver options) is used
    to ensure the bounds set for the second stage are not limiting the optimal solution
    2. optimisation including heat losses with updated boolean bounds (smaller range) of asset
    sizes and flow directions.
    """

    _stage = 0  # current stage that is being used
    _total_stages = 0  # total number of stages to be used

    def __init__(
        self,
        stage=None,
        total_stages=None,
        boolean_bounds: list = None,
        priorities_output: list = None,
        minimum_tco: float = None,
        *args,
        **kwargs,
    ):

        self._stage = stage
        self._total_stages = total_stages
        self.__boolean_bounds = boolean_bounds
        self._minimum_tco = minimum_tco

        # Initialization order is intentional:
        # - Stage attributes must be set before parent initialization so stage-dependent
        #   setup during __init__ (for example network settings such as minimum_velocity)
        #   uses the correct staged values.
        # - priorities_output must be restored only after parent initialization because
        #   parent classes initialize _priorities_output and would otherwise overwrite
        #   the carried stage-1 priorities.
        super().__init__(*args, **kwargs)

        if self._stage == 2 and priorities_output:
            self._priorities_output = priorities_output

    def update_heat_network_settings(self):
        settings = super().update_heat_network_settings()
        if self._stage == 1:
            settings["minimum_velocity"] = 0.0
            settings["head_loss_option"] = HeadLossOption.NO_HEADLOSS
            settings["minimize_head_losses"] = False

        if self._stage == 2:
            settings["minimum_velocity"] = 0.0

        return settings

    def energy_system_options(self):
        options = super().energy_system_options()
        if self._stage == 1:
            options["neglect_pipe_heat_losses"] = True
        elif self._stage == 2:
            # If at least 1 heat_source has a producer profile assigned, set the
            # heat_loss_disconnected_pipe option to False
            if hasattr(self, "_ComponentTypeMixin__hn_component_types"):
                for asset in self.energy_system_components.get("heat_source", []):
                    if f"{asset}.maximum_heat_source" in self.io.get_timeseries_names():
                        options["heat_loss_disconnected_pipe"] = False
                        break

        return options

    def bounds(self):
        bounds = super().bounds()
        if self._stage == 2:
            bounds.update(self.__boolean_bounds)

        return bounds


class EndScenarioSizingStaged(SettingsStaged, EndScenarioSizing):
    pass


class EndScenarioSizingDiscountedStaged(SettingsStaged, EndScenarioSizingDiscounted):
    pass


class EndScenarioSizingHeadLossStaged(SettingsStaged, EndScenarioSizingHeadLoss):
    pass


class EndScenarioSizingHeadLossDiscountedStaged(
    SettingsStaged, EndScenarioSizingHeadLossDiscounted
):
    pass


def _stage_one_minimum_tco(solution):
    """Convert the stage-1 scaled objective and MIP gap to cost units."""
    tco_goal = next(
        goal for goal in solution.goals() if isinstance(goal, MinimizeTCO) and goal.priority == 2
    )
    priority_result = next(
        result for result in solution._priorities_output if result[0] == 2 and result[2]
    )
    mip_gap = priority_result[4].get("mip_gap")
    if not isinstance(mip_gap, (int, float)) or not np.isfinite(mip_gap) or mip_gap < 0:
        options = solution.solver_options()
        solver = options["solver"]
        gap_option = {
            "highs": "mip_rel_gap",
            "gurobi": "MIPgap",
            "cplex": "CPX_PARAM_EPGAP",
        }.get(solver)
        solver_settings = options.get(solver) or {}
        mip_gap = solver_settings.get(gap_option)
        if not isinstance(mip_gap, (int, float)) or not np.isfinite(mip_gap) or mip_gap < 0:
            raise ValueError(
                f"Stage 1 TCO has no valid reported or configured MIP gap for solver {solver!r}"
            )
        logger.warning(
            "Stage 1 TCO solver did not report a valid MIP gap; using configured %s=%s. "
            "The configured tolerance may not reflect the achieved gap.",
            gap_option,
            mip_gap,
        )
    return priority_result[3] * tco_goal.function_nominal * (1.0 - mip_gap)


def run_end_scenario_sizing_no_heat_losses(
    end_scenario_problem_class,
    solver_class=SolverHIGHS,
    **kwargs,
):
    """
    This function is used to run end_scenario_sizing problem without milp losses. This is a
    simplification from the fully staged approach allowing users to more quickly iterate over
    results.

    Parameters
    ----------
    end_scenario_problem_class : The end scenario problem class.
    solver_class: The solver and its settings to be used to solve the problem.
    staged_pipe_optimization : Boolean to toggle between the staged or non-staged approach

    Returns
    -------
    The solved optimization problem.

    """
    import time

    assert issubclass(
        end_scenario_problem_class, SettingsStaged
    ), "A staged problem class is required as input for the sizing without heat_losses"

    start_time = time.time()
    solution = run_optimization_problem_solver(
        end_scenario_problem_class,
        solver_class=solver_class,
        stage=1,
        total_stages=1,
        **kwargs,
    )
    check_solver_succes_grow_problem(solution)

    print("Execution time: " + time.strftime("%M:%S", time.gmtime(time.time() - start_time)))

    return solution


def run_end_scenario_sizing(
    end_scenario_problem_class,
    solver_class=None,
    staged_pipe_optimization=True,
    **kwargs,
):
    """
    This function is used to run end_scenario_sizing problem. There are a few variations of the
    same basic class. The main functionality this function adds is the staged approach, where
    we first solve without heat_losses, to then solve the same problem with milp losses but
    constraining the problem to only allow for the earlier found pipe classes and one size up.

    This staged approach is done to speed up the problem, as the problem without milp losses is
    much faster as it avoids inequality big_m constraints for the milp to discharge on pipes. The
    one size up possibility is to avoid infeasibilities in compensating for the milp losses.
    Stage 2 also enforces a TCO lower bound equal to the stage-1 TCO multiplied by
    one minus the achieved stage-1 MIP gap, or the configured solver tolerance if unavailable.

    Parameters
    ----------
    end_scenario_problem_class : The end scenario problem class.
    solver_class: The solver and its settings to be used to solve the problem.
    staged_pipe_optimization : Boolean to toggle between the staged or non-staged approach

    Returns
    -------
    The solved optimization problem.

    """
    import time

    boolean_bounds = {}
    priorities_output = []
    stage_2_kwargs = {}

    start_time = time.time()
    is_staged_optim_and_settings = staged_pipe_optimization and issubclass(
        end_scenario_problem_class, SettingsStaged
    )
    if is_staged_optim_and_settings:
        solution = run_optimization_problem_solver(
            end_scenario_problem_class,
            solver_class=solver_class,
            stage=1,
            total_stages=2,
            **kwargs,
        )
        # Error checking
        check_solver_succes_grow_problem(solution)
        stage_2_kwargs["minimum_tco"] = _stage_one_minimum_tco(solution)

        results = solution.extract_results()
        parameters = solution.parameters(0)
        bounds = solution.bounds()

        # We give bounds for stage 2 by allowing two DN sizes larger and one smaller than what was
        # found in the stage 1 optimization.
        # Assumptions:
        # - The fist pipe class in the list of pipe_classes is pipe DN none
        pc_map = solution.get_pipe_class_map()  # if disconnectable and not connected to source
        for pipe_classes in pc_map.values():
            v_prev = 0.0
            v_prev_2 = 0.0
            previous_var_name = None
            first_pipe_class = True
            for var_name in pipe_classes.values():
                v = round(abs(results[var_name][0]))
                if first_pipe_class and v == 1.0:
                    boolean_bounds[var_name] = (0.0, v)
                elif v == 1.0:
                    boolean_bounds[var_name] = (0.0, v)
                elif v_prev == 1.0 or v_prev_2 == 1.0:  # This allows two DNs larger
                    boolean_bounds[var_name] = (0.0, 1.0)
                else:
                    boolean_bounds[var_name] = (v, v)
                # This allows for 1 DN size smaller than the one found in stage 1.
                if v == 1.0 and previous_var_name is not None:
                    boolean_bounds[previous_var_name] = (0.0, 1.0)

                v_prev_2 = v_prev
                v_prev = v
                previous_var_name = var_name

                first_pipe_class = False

        producer_input_timeseries = False
        for asset in [
            *solution.energy_system_components.get("heat_source", []),
            *solution.energy_system_components.get("heat_buffer", []),
        ]:
            if f"{asset}.maximum_heat_source" in solution.io.get_timeseries_names():
                producer_input_timeseries = True
            var_name = f"{asset}_aggregation_count"
            round_lb = round(results[var_name][0])
            ub = solution.bounds()[var_name][1]
            if round_lb >= 1 and (round_lb <= ub):
                boolean_bounds[var_name] = (round_lb, ub)
            elif round_lb > ub:
                logger.error(
                    f"{var_name}: The lower bound value {round_lb} > the upper bound {ub} value"
                )
                exit(1)

        t = solution.times()
        from rtctools.optimization.timeseries import Timeseries

        min_flow_dir_vel = 2.5e-2  # m/s, minimum flow direction velocity to consider flow
        # direction as fixed, based on 4km of heat losses in pipes.
        for p in solution.energy_system_components.get("heat_pipe", []):
            if p not in solution.cold_pipes and parameters[f"{p}.area"] > 0.0:
                velocity = results[f"{p}.Q"] / parameters[f"{p}.area"]
                if f"{p}.__flow_direct_var" in results:
                    lb = []
                    ub = []
                    bounds_pipe = bounds[f"{p}.__flow_direct_var"]
                    for i in range(len(t)):
                        r = results[f"{p}.__flow_direct_var"][i]
                        lb.append(r if abs(velocity[i]) > min_flow_dir_vel else bounds_pipe[0])
                        ub.append(r if abs(velocity[i]) > min_flow_dir_vel else bounds_pipe[1])

                    boolean_bounds[f"{p}.__flow_direct_var"] = (
                        Timeseries(t, lb),
                        Timeseries(t, ub),
                    )
                else:
                    lb = []
                    ub = []
                    q_lower, q_upper = bounds[f"{p}.Q"]
                    for i in range(len(t)):
                        if q_upper <= 0.0:
                            direction_bounds = (0.0, 0.0)
                        elif q_lower > 0.0:
                            direction_bounds = (1.0, 1.0)
                        elif abs(velocity[i]) > min_flow_dir_vel:
                            direction_bounds = (1.0, 1.0) if velocity[i] > 0.0 else (0.0, 0.0)
                        else:
                            direction_bounds = (0.0, 1.0)
                        lb.append(direction_bounds[0])
                        ub.append(direction_bounds[1])

                    boolean_bounds[f"{p}.__flow_direct_var"] = (
                        Timeseries(t, lb),
                        Timeseries(t, ub),
                    )
                if not producer_input_timeseries:
                    try:
                        r = results[f"{p}.__is_disconnected"]
                        r_low = np.zeros(len(r))
                        boolean_bounds[f"{p}.__is_disconnected"] = (
                            Timeseries(t, r_low),
                            Timeseries(t, r),
                        )
                    except KeyError:
                        pass

        priorities_output = solution._priorities_output

        del solution
        gc.collect()

    solution = run_optimization_problem_solver(
        end_scenario_problem_class,
        solver_class=solver_class,
        stage=2,
        total_stages=2,
        boolean_bounds=boolean_bounds,
        priorities_output=priorities_output,
        **stage_2_kwargs,
        **kwargs,
    )

    # Staged optimization:
    # Check if a rerun of stage 2 is required due to HIGHS presolve potentially causing an
    # infeasibility in priority 2 of stage 2
    if is_staged_optim_and_settings and solution.solver_options()["solver"] == "highs":
        if is_stage_rerun_required(solution):
            logger.warning(
                "\n\nA rerun of stage 2 has started. The solution of the failed stage 2 will be "
                "deleted, but the information in priorities_output will not be deleted.\n\n"
            )
            del solution
            gc.collect()

            solution = run_optimization_problem_solver(
                end_scenario_problem_class,
                solver_class=SolverHIGHSNoPresolve,
                stage=2,
                total_stages=2,
                boolean_bounds=boolean_bounds,
                priorities_output=priorities_output,
                **stage_2_kwargs,
                **kwargs,
            )

    check_solver_succes_grow_problem(solution)

    print("Execution time: " + time.strftime("%M:%S", time.gmtime(time.time() - start_time)))

    return solution


@main_decorator
def main(runinfo_path, log_level):
    logger.info("Run Scenario Sizing")

    kwargs = {
        "esdl_output_profiles_type": None,
        "database_connections": [
            {
                "access_type": DBAccessType.WRITE,
                "host": "localhost",
                "port": 8086,
                "username": None,
                "password": None,
                "ssl": False,
                "verify_ssl": False,
            },
        ],
    }
    # Temp comment for now
    # omotes-poc-test.hesi.energy
    # port 8086
    # user write-user
    # password nwn_write_test

    _ = run_optimization_problem_solver(
        EndScenarioSizing,
        solver_class=SolverHIGHS,
        esdl_run_info_path=runinfo_path,
        log_level=log_level,
        **kwargs,
    )


if __name__ == "__main__":
    main()
