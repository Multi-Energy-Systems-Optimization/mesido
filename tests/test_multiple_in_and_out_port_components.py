from pathlib import Path
from unittest import TestCase

from mesido.esdl.esdl_mixin import DBAccessType
from mesido.esdl.esdl_parser import ESDLFileParser
from mesido.esdl.profile_parser import ProfileReaderFromFile
from mesido.util import run_esdl_mesido_optimization

import numpy as np

from utils_tests import (
    calculate_pipe_port_temperature,
    demand_matching_test,
    energy_conservation_test,
    heat_to_discharge_test,
)


class TestHEX(TestCase):

    def test_heat_exchanger(self):
        """
        Check the modelling of the heat exchanger component which allows two hydraulically
        decoupled networks to exchange heat with each other. It is enforced that heat can only flow
        from the primary side to the secondary side, and heat exchangers are allowed to be disabled
        for timesteps in which they are not used. This is to allow for the temperature constraints
        (T_primary > T_secondary) to become deactivated.

        Checks:
        - Standard checks for demand matching, heat to discharge and energy conservation
        - That the efficiency is correclty implemented for heat from primary to secondary
        - Check that the is_disabled is set correctly.
        - Check if the temperatures provided are physically feasible.

        """
        import models.heat_exchange.src.run_heat_exchanger as run_heat_exchanger
        from models.heat_exchange.src.run_heat_exchanger import (
            HeatProblem,
        )

        base_folder = Path(run_heat_exchanger.__file__).resolve().parent.parent
        # -----------------------------------------------------------------------------------------
        # Do not delete: this is used to manualy check writing out of profile data

        class HeatProblemPost(HeatProblem):
            # def post(self):
            #     super().post()
            #     self._write_updated_esdl(
            #         self._ESDLMixin__energy_system_handler.energy_system,
            #         optimizer_sim=True,
            #     )

            def energy_system_options(self):
                options = super().energy_system_options()
                return options

            def update_heat_network_settings(self):
                settings = super().update_heat_network_settings()
                # settings["minimize_head_losses"] = True  # used for manual tests
                return settings

        # Do not delete kwargs: this is used to manualy check writing out of profile data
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
        # -----------------------------------------------------------------------------------------

        solution = run_esdl_mesido_optimization(
            HeatProblemPost,
            base_folder=base_folder,
            esdl_file_name="heat_exchanger.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
            **kwargs,
        )

        results = solution.extract_results()
        parameters = solution.parameters(0)
        name_to_id_map = solution.esdl_asset_name_to_id_map

        hex_id = name_to_id_map["HeatExchange_39ed"]

        prim_heat = results[f"{hex_id}.Primary_heat"]
        sec_heat = results[f"{hex_id}.Secondary_heat"]
        disabled = results[f"{hex_id}.__disabled"]

        # We check the energy converted betweeen the commodities
        eff = parameters[f"{hex_id}.efficiency"]

        demand_matching_test(solution, results)
        heat_to_discharge_test(solution, results)
        energy_conservation_test(solution, results)

        np.testing.assert_allclose(prim_heat * eff, sec_heat)

        # Note that we are not testing the last element as we exploit the last timestep for
        # checking the disabled boolean and the assert statement doesn't work for a difference of
        # zero
        np.testing.assert_allclose(prim_heat[-1], 0.0, atol=1e-4)
        np.testing.assert_allclose(disabled[-1], 1.0)
        np.testing.assert_allclose(disabled[:-1], 0.0)
        # Check that heat is flowing through the hex
        np.testing.assert_array_less(-prim_heat[:-1], 0.0)

        np.testing.assert_array_less(
            parameters[f"{hex_id}.Secondary.T_supply"],
            parameters[f"{hex_id}.Primary.T_supply"],
        )
        np.testing.assert_array_less(
            parameters[f"{hex_id}.Secondary.T_return"],
            parameters[f"{hex_id}.Primary.T_return"],
        )

    def test_heat_exchanger_bypass(self):
        """
        Check the modelling of the heat exchanger component which allows two hydraulically
        decoupled networks to exchange heat with each other. It is enforced that heat can only flow
        from the primary side to the secondary side, and heat exchangers are allowed to be disabled
        for timesteps in which they are not used. This is to allow for the temperature constraints
        (T_primary > T_secondary) to become deactivated.
        An option to allow for bypassing of the heat exchanger has been added, such that when the
        heat exchanger is disabled, flow through the heat exchanger is allowed, however no heat
        exchange is allowed, in the case the carriers of both the supply and return on one side
        of the heat exchanger are the same.

        Checks:
        - Standard checks for demand matching and energy conservation.
        - Heat to discharge test is not applied as at one heat exchanger (the bypassed one), the
        heat going out on the primary side will not coincide exactly with the temperature due to
        heatlosses in the network before the heat exchanger.
        - Check that the is_disabled is set correctly.
        - Check if the temperatures provided are physically feasible.
        - Checks that heat exchanger is bypassed, e.g. not exchanging heat, but allowing flow when
        both supply and return on one side have the same temperature.
        """
        import models.heat_exchange.src.run_heat_exchanger as run_heat_exchanger
        from models.heat_exchange.src.run_heat_exchanger import (
            HeatProblem,
        )

        base_folder = Path(run_heat_exchanger.__file__).resolve().parent.parent

        class HeatProblemByPass(HeatProblem):

            def energy_system_options(self):
                options = super().energy_system_options()
                options["neglect_pipe_heat_losses"] = False

                return options

            def update_heat_network_settings(self):
                settings = super().update_heat_network_settings()
                settings["heat_exchanger_bypass"] = True
                return settings

        solution = run_esdl_mesido_optimization(
            HeatProblemByPass,
            base_folder=base_folder,
            esdl_file_name="test_hex_bypass.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
        )

        results = solution.extract_results()
        name_to_id_map = solution.esdl_asset_name_to_id_map

        hex_active_id = name_to_id_map["HeatExchange_e410_copy"]
        hex_bypass_id = name_to_id_map["HeatExchange_e410"]

        demand_matching_test(solution, results)
        energy_conservation_test(solution, results)

        np.testing.assert_allclose(results[f"{hex_active_id}.__disabled"][:-1], 0)
        np.testing.assert_allclose(results[f"{hex_bypass_id}.__disabled"][:-1], 1)

        np.testing.assert_array_less(0.001, results[f"{hex_active_id}.Primary.Q"][:-1])
        np.testing.assert_array_less(0.001, results[f"{hex_bypass_id}.Primary.Q"][:-1])

        np.testing.assert_allclose(results[f"{hex_bypass_id}.Heat_flow"][:-1], 0, atol=1e-9)
        np.testing.assert_array_less(1e5, results[f"{hex_active_id}.Heat_flow"][:-1])

    def test_heat_exchanger_bypass_varying_temperature(self):
        """
        Check the modelling of the heat exchanger component which allows two hydraulically
        decoupled networks to exchange heat with each other. It is enforced that heat can only flow
        from the primary side to the secondary side, and heat exchangers are allowed to be disabled
        for timesteps in which they are not used. This is to allow for the temperature constraints
        (T_primary > T_secondary) to become deactivated.
        An option to allow for bypassing of the heat exchanger has been added, such that when the
        heat exchanger is disabled, flow through the heat exchanger is allowed, however no heat
        exchange is allowed, in the case the carriers of both the supply and return on one side
        of the heat exchanger are the same.

        Checks:
        - Standard checks for demand matching and energy conservation.
        - Heat to discharge test is not applied as at one heat exchanger (the bypassed one), the
        heat going out on the primary side will not coincide exactly with the temperature due to
        heatlosses in the network before the heat exchanger.
        - Check that the is_disabled is set correctly.
        - Check if the temperatures provided are physically feasible.
        - Checks that heat exchanger is bypassed, e.g. not exchanging heat, but allowing flow when
        both supply and return on one side have the same temperature.
        - Check that temperatures are selected correctly at the heat exchanger
        """

        import models.heat_exchange.src.run_heat_exchanger as run_heat_exchanger
        from models.heat_exchange.src.run_heat_exchanger import (
            HeatProblem,
        )

        base_folder = Path(run_heat_exchanger.__file__).resolve().parent.parent

        class HeatProblemByPassMultiTemp(HeatProblem):

            def energy_system_options(self):
                options = super().energy_system_options()
                options["neglect_pipe_heat_losses"] = False
                return options

            def update_heat_network_settings(self):
                settings = super().update_heat_network_settings()
                settings["heat_exchanger_bypass"] = True
                return settings

            def temperature_carriers(self):
                return self.esdl_carriers

            def temperature_regimes(self, carrier):
                temperatures = []
                if carrier == "c8a29d9a-a4c0-4331-ab0a-2e4ff52e838d":
                    temperatures = [70.0, 65.0, 60.0]  # producer out

                if carrier == "8cc72543-f319-4d6e-8173-bd6ba500139b":
                    temperatures = [65.0, 60.0]  # first hex out

                return temperatures

            def constraints(self, ensemble_member):
                constraints = super().constraints(ensemble_member)

                carriers = self.temperature_carriers()
                for carrier_id in carriers.keys():
                    temperature_regimes = self.temperature_regimes(carrier_id)
                    if len(temperature_regimes) > 1:
                        carrier_var_name = str(carrier_id) + "_temperature"
                        var_carrier = self.extra_variable(carrier_var_name, ensemble_member)
                        for i in range(var_carrier.shape[0] - 1):
                            constraints.append((var_carrier[i] - var_carrier[i + 1], 0.0, 0.0))

                        for temperature in temperature_regimes:
                            selected_temp_vec = self.state_vector(f"{carrier_id}_{temperature}")
                            for i in range(var_carrier.shape[0] - 1):
                                constraints.append(
                                    (selected_temp_vec[i] - selected_temp_vec[i + 1], 0.0, 0.0)
                                )

                return constraints

            # def solver_options(self):
            #     options = super().solver_options()
            #     options["solver"] = "cplex"
            #     return options

            def times(self, variable=None) -> np.ndarray:
                """
                Shorten the timeseries to speed up the test, when highs is used as a solver.
                """
                return super().times(variable)[:5]

        solution = run_esdl_mesido_optimization(
            HeatProblemByPassMultiTemp,
            base_folder=base_folder,
            esdl_file_name="test_hex_bypass_2.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
        )

        results = solution.extract_results()
        name_to_id_map = solution.esdl_asset_name_to_id_map

        hex_active_id = name_to_id_map["HeatExchange_e410_copy"]
        hex_bypass_id = name_to_id_map["HeatExchange_e410"]

        demand_matching_test(solution, results)
        energy_conservation_test(solution, results)

        carrier_prod_id = "c8a29d9a-a4c0-4331-ab0a-2e4ff52e838d"
        carrier_hex_id = "8cc72543-f319-4d6e-8173-bd6ba500139b"
        temp_prod = results[f"{carrier_prod_id}_temperature"]
        temp_hex = results[f"{carrier_hex_id}_temperature"]

        # check heat exchanger 1 is bypassed
        np.testing.assert_allclose(results[f"{hex_active_id}.__disabled"][:-1], 0)
        np.testing.assert_allclose(results[f"{hex_bypass_id}.__disabled"][:-1], 1)

        np.testing.assert_array_less(0.001, results[f"{hex_active_id}.Primary.Q"][:-1])
        np.testing.assert_array_less(0.001, results[f"{hex_bypass_id}.Primary.Q"][:-1])

        np.testing.assert_allclose(results[f"{hex_bypass_id}.Heat_flow"][:-1], 0, atol=1e-6)
        np.testing.assert_array_less(1e5, results[f"{hex_active_id}.Heat_flow"][:-1])

        # check lowest temperatures are picked (due to minimum heatloss).
        # check temperatures on bypass side are the same.

        np.testing.assert_allclose(temp_prod, 60.0)
        np.testing.assert_allclose(temp_hex, 60.0)
        np.testing.assert_allclose(temp_hex, temp_prod)

    def test_heat_exchanger_with_warm_temperature_profile_bypass_secondary(self):
        """
        This test is to check the basic physics of a network that includes heat demand,
        heat source and heat exchanger. The warm carrier in the secondary side of the heat
        exchanger has a time varying temperature profile and the pipe heat losses are neglected.
        The aim is to verify that the heat exchanger is bypassed at the time instances when the
        secondary side return temperatures are greater than and equal to the secondary side supply
        temperature profile values.

        Checks:
        1. energy conservation in the network
        2. heat to discharge
        3. the temperature at the inlet of the warm-carrier pipe connected to the heat exchanger
           matches the temperature profile specified in the input csv file
        4. the heat exchanger is bypassed at 2 time steps when return_t >= supply_temp_input
        5. the heat demand is not matched when the heat exchanger is bypassed
        """
        import models.heat_exchange.src.run_heat_exchanger as run_heat_exchanger
        from models.heat_exchange.src.run_heat_exchanger import (
            HeatProblem,
        )

        base_folder = Path(run_heat_exchanger.__file__).resolve().parent.parent

        class HeatProblemNoHeatLoss(HeatProblem):

            def energy_system_options(self):
                options = super().energy_system_options()
                options["neglect_pipe_heat_losses"] = True

                return options

            def update_heat_network_settings(self):
                settings = super().update_heat_network_settings()
                settings["heat_exchanger_bypass"] = True
                return settings

        heat_problem = run_esdl_mesido_optimization(
            HeatProblemNoHeatLoss,
            base_folder=base_folder,
            esdl_file_name="heatexchanger_source_demand.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_with_warm_temp_profile.csv",
        )
        results = heat_problem.extract_results()
        parameters = heat_problem.parameters(0)
        name_to_id_map = heat_problem.esdl_asset_name_to_id_map

        pipe_id = name_to_id_map["Pipe_408e"]
        hex_id = name_to_id_map["HeatExchange_39ed"]
        demand_id = name_to_id_map["HeatingDemand_18aa"]

        energy_conservation_test(heat_problem, results)
        heat_to_discharge_test(heat_problem, results)

        # Check the supply temperature profile of the pipe linked to secondary side of
        # heat exchanger at pipe inlet
        supply_temp_input = heat_problem.get_timeseries("heat2.temperature_profile").values
        pipe_temp_calculated = calculate_pipe_port_temperature(pipe_id, "In", results, parameters)
        flow_mask = np.abs(results[f"{pipe_id}.Q"]) > 1e-9
        np.testing.assert_array_almost_equal(
            pipe_temp_calculated[flow_mask],
            supply_temp_input[flow_mask],
        )

        # Check that heat exchanger is bypassed at 2 time steps when secondary return
        # temperature is larger than and equal to the secondary supply temperature
        return_t = parameters[f"{hex_id}.Secondary.T_return"]
        bypass_mask = return_t >= supply_temp_input
        np.testing.assert_equal(sum(bypass_mask), 2)
        np.testing.assert_equal(flow_mask, ~bypass_mask)

        # Check that heat demand is not met only at timesteps when the heat exchanger is bypassed
        target = heat_problem.get_timeseries(f"{demand_id}.target_heat_demand").values
        delivered = results[f"{demand_id}.Heat_demand"]
        np.testing.assert_allclose(delivered[bypass_mask], 0.0)
        np.testing.assert_allclose(target[~bypass_mask], delivered[~bypass_mask])


class TestHP(TestCase):
    def test_heat_pump(self):
        """
        Check the modelling of the heat pump component which has a constant COP with no energy loss.
        In this specific problem we expect the use of the secondary source to be maximised as
        electrical heat from the HP is "free".

        Checks:
        - Standard checks for demand matching, heat to discharge and energy conservation
        - Check that the heat pump is producing according to its COP
        - Check that Secondary source use in minimized
        - Check that the upper bound value for heat producing capacity is the same as specified in
        the esdl


        """
        import models.heatpump.src.run_heat_pump as run_heat_pump
        from models.heatpump.src.run_heat_pump import (
            HeatProblem,
        )

        base_folder = Path(run_heat_pump.__file__).resolve().parent.parent

        # -----------------------------------------------------------------------------------------
        # Do not delete: this is used to manualy check writing out of profile data

        class HeatProblemPost(HeatProblem):
            # def post(self):
            #     super().post()
            #     self._write_updated_esdl(
            #         self._ESDLMixin__energy_system_handler.energy_system,
            #         optimizer_sim=True,
            #     )

            def update_heat_network_settings(self):
                settings = super().update_heat_network_settings()
                # settings["minimize_head_losses"] = True  # used for manual tests
                return settings

            def solver_options(self):
                options = super().solver_options()
                options["solver"] = "highs"
                options["highs"] = {}

                return options

        # Do not delete kwargs: this is used to manualy check writing out of profile data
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
        # -----------------------------------------------------------------------------------------

        solution = run_esdl_mesido_optimization(
            HeatProblemPost,
            base_folder=base_folder,
            esdl_file_name="heat_pump.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
            **kwargs,
        )

        results = solution.extract_results()
        parameters = solution.parameters(0)
        name_to_id_map = solution.esdl_asset_name_to_id_map

        hp_id = name_to_id_map["GenericConversion_3d3f"]
        res_heat_id = name_to_id_map["ResidualHeatSource_aec9"]
        pipe3_id = name_to_id_map["Pipe3"]

        prim_heat = results[f"{hp_id}.Primary_heat"]
        sec_heat = results[f"{hp_id}.Secondary_heat"]
        power_elec = results[f"{hp_id}.Power_elec"]

        # Check that only the minimum velocity is flowing through the secondary source.
        cross_sectional_area = parameters[f"{pipe3_id}.area"]
        np.testing.assert_allclose(
            results[f"{res_heat_id}.Q"] / cross_sectional_area,
            1.0e-3,
            atol=2.5e-5,
        )

        demand_matching_test(solution, results)
        heat_to_discharge_test(solution, results)
        energy_conservation_test(solution, results)

        # We check the energy converted betweeen the commodities
        np.testing.assert_allclose(power_elec * parameters[f"{hp_id}.COP"], sec_heat)
        np.testing.assert_allclose(power_elec + prim_heat, sec_heat)

        # Check that the heat pump upper bound
        for key in solution.esdl_assets.keys():
            if solution.esdl_assets[key].asset_type == "HeatPump":
                np.testing.assert_equal(
                    solution.bounds()[f"{hp_id}.Heat_flow"][1],
                    solution.esdl_assets[key].attributes["power"],
                )

    def test_heat_pump_with_warm_temperature_profile(self):
        """
        This test is to check the basic physics of a network that includes heat demand,
        heat sources and heatpump. The warm carrier in the secondary side of the heat pump
        has a time varying temperature profile and the pipe heat losses are neglected.
        The aim is to verify that the heat pump asset correctly accounts for
        the varying warm carrier temperature in the secondary side.

        Checks:
        1. demand is matched
        2. energy conservation in the network
        3. heat to discharge
        4. the temperature at the inlet of the warm-carrier pipe connected to the heat pump
           matches the temperature profile specified in the input csv file
        """

        import models.heatpump.src.run_heat_pump as run_heat_pump
        from models.heatpump.src.run_heat_pump import (
            HeatProblem,
        )

        base_folder = Path(run_heat_pump.__file__).resolve().parent.parent

        class HeatProblemNoHeatLoss(HeatProblem):

            def energy_system_options(self):
                options = super().energy_system_options()
                options["neglect_pipe_heat_losses"] = True
                return options

        heat_problem = run_esdl_mesido_optimization(
            HeatProblemNoHeatLoss,
            base_folder=base_folder,
            esdl_file_name="heatpump_source_demand.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_with_warm_temp_profile.csv",
        )
        results = heat_problem.extract_results()
        parameters = heat_problem.parameters(0)
        name_to_id_map = heat_problem.esdl_asset_name_to_id_map

        demand_matching_test(heat_problem, results)
        energy_conservation_test(heat_problem, results)
        heat_to_discharge_test(heat_problem, results)

        # Check the supply temperature profile of the pipe linked to secondary side of
        # heat pump at pipe inlet
        pipe_id = name_to_id_map["Pipe_408e"]
        supply_temp_input = heat_problem.get_timeseries("heat2.temperature_profile").values
        pipe_temp_calculated = calculate_pipe_port_temperature(pipe_id, "In", results, parameters)
        np.testing.assert_array_almost_equal(pipe_temp_calculated, supply_temp_input)


class Buffer(TestCase):
    def test_elec_heat_buffer_elec(self):
        """
        This tests checks the functionality of heat_buffer_elec: buffer that
        can be charged only by the electricity energy. Buffer discharges to
        heat network.

        Checks:
        1. utils tests
        2. buffer can be charged by electricity
        3. buffer can be discharged to network
        4. the heat flow balance of buffer
        5. buffer charging_efficiency is considered
        6. buffer stored heat calculation is linked to Heat_loss and Heat_buffer
        7. upper bounds of Heat_elec_charging and Heat_flow_discharging
        """

        import models.heat_electricity_components.src.run_case as example
        from models.heat_electricity_components.src.run_case import HeatBufferProblem

        base_folder = Path(example.__file__).resolve().parent.parent

        epsilon = 1e-8

        heat_problem = run_esdl_mesido_optimization(
            HeatBufferProblem,
            base_folder=base_folder,
            esdl_file_name="sourcesink_with_heater_ebuffer.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import_ebuffer.csv",
        )
        results = heat_problem.extract_results()
        name_to_id_map = heat_problem.esdl_asset_name_to_id_map
        parameters = heat_problem.parameters(0)

        storage_id = name_to_id_map["HeatStorage"]

        demand_matching_test(heat_problem, results)
        heat_to_discharge_test(heat_problem, results)
        energy_conservation_test(heat_problem, results)

        # Check that buffer is charged by electricity
        np.testing.assert_array_less(1000.0, sum(results[f"{storage_id}.Heat_elec_charging"]))

        # Check that buffer discharged heat to the network and is not charged by it.
        np.testing.assert_array_less(results[f"{storage_id}.Heat_flow"], -1000.0)

        # Check the heat flow balance of buffer
        np.testing.assert_allclose(
            results[f"{storage_id}.Heat_buffer"],
            results[f"{storage_id}.Heat_flow"] + results[f"{storage_id}.Heat_elec_charging"],
            atol=epsilon,
        )

        # Check that charging_efficiency is considered at heat buffer electricity consumption
        np.testing.assert_allclose(
            results[f"{storage_id}.Heat_elec_charging"],
            results[f"{storage_id}.Power_elec"] * parameters[f"{storage_id}.charging_efficiency"],
            atol=epsilon,
        )

        # Check that derivative of stored heat is coming from heat loss and heat_buffer
        np.testing.assert_allclose(
            results[f"{storage_id}.Heat_loss"][1:] - results[f"{storage_id}.Heat_buffer"][1:],
            -np.diff(results[f"{storage_id}.Stored_heat"]) / 3600.0,
            atol=epsilon,
        )

        # Check maxChargeRate and maxDischargeRate are parsed and define the upper bounds
        # of Heat_elec_charging and Heat_flow_discharging, respectively
        esdl_asset = heat_problem.esdl_assets[storage_id]
        np.testing.assert_allclose(
            esdl_asset.attributes["maxChargeRate"],
            heat_problem.bounds()[f"{storage_id}.Heat_elec_charging"][1],
        )
        np.testing.assert_allclose(
            esdl_asset.attributes["maxDischargeRate"],
            heat_problem.bounds()[f"{storage_id}.Heat_flow_discharging"][1],
        )


if __name__ == "__main__":
    import time

    start_time = time.time()
    a = TestHEX()
    a.test_heat_exchanger()

    b = TestHP()
    b.test_heat_pump()
