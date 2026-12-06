from pathlib import Path
from unittest import TestCase

from mesido._heat_loss_u_values_pipe import pipe_heat_loss
from mesido.esdl.esdl_parser import ESDLFileParser
from mesido.esdl.profile_parser import ProfileReaderFromFile
from mesido.util import run_esdl_mesido_optimization

import numpy as np

from utils_tests import demand_matching_test, energy_conservation_test, heat_to_discharge_test


class TestVaryingTemperature(TestCase):
    def test_1a_heatsource_usage_based_on_varying_supply_temperature(self):
        """
        This test is to check whether the optimizer selects the expected heat source
        based on the network supply temperature. We set up a simple network with two residual
        heat sources, one cheap and one expensive, where the cheap one has a maximum
        temperature that is below the network supply temperature, and the expensive
        one has a maximum temperature that is above the network supply temperature.
        We expect the optimizer to use only the expensive heat source.

        In addition, the network has multiple supply temperature options, and we
        expect the optimizer to select the lowest feasible supply temperature.

        Checks:
        - Variable operational cost coefficients of heat producers
        - Selection of the lowest feasible supply temperature from available options
        - Maximum supply temperature of heat producers
        - Check that the expensive heat source is used instead of the cheap heat source
        """

        import models.unit_cases.case_1a.src.run_1a as run_1a
        from models.unit_cases.case_1a.src.run_1a import HeatProblemTvarWithTechnoEconomicMixin

        base_folder = Path(run_1a.__file__).resolve().parent.parent

        heat_problem = run_esdl_mesido_optimization(
            HeatProblemTvarWithTechnoEconomicMixin,
            base_folder=base_folder,
            esdl_file_name="1a_with_2producers_and_supply_temperature_options.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
        )

        results = heat_problem.extract_results()
        parameters = heat_problem.parameters(0)
        name_to_id_map = heat_problem.esdl_asset_name_to_id_map

        rh_cheap_id = name_to_id_map["ResidualHeat_cheap"]
        rh_expensive_id = name_to_id_map["ResidualHeat_expensive"]

        # Check variable operational cost coefficients
        np.testing.assert_array_less(
            parameters[f"{rh_cheap_id}.variable_operational_cost_coefficient"],
            parameters[f"{rh_expensive_id}.variable_operational_cost_coefficient"],
        )

        # Check that from the options the lowest supply temperature is selected
        # for the network supply temperature
        carrier_id_number = "c362f53a-3eaf-4d96-8ee6-944e77359fed"
        temperature_regimes = heat_problem.temperature_regimes(carrier_id_number)
        np.testing.assert_equal(
            min(temperature_regimes),
            results[f"{carrier_id_number}_temperature"],
        )

        # Check that the maximum supply temperature of the cheap heat source
        # is below the supply temperature
        np.testing.assert_equal(
            heat_problem.esdl_assets[f"{rh_cheap_id}"].attributes["maxTemperature"],
            parameters[f"{rh_cheap_id}.max_temperature"],
        )
        np.testing.assert_array_less(
            parameters[f"{rh_cheap_id}.max_temperature"],
            results[f"{carrier_id_number}_temperature"],
        )

        # Check that the maximum supply temperature of the expensive heat source
        # is above the supply temperature
        np.testing.assert_equal(
            heat_problem.esdl_assets[f"{rh_expensive_id}"].attributes["maxTemperature"],
            parameters[f"{rh_expensive_id}.max_temperature"],
        )
        np.testing.assert_array_less(
            results[f"{carrier_id_number}_temperature"],
            parameters[f"{rh_expensive_id}.max_temperature"],
        )

        # Check expensive heat source is used instead of cheap heat source
        np.testing.assert_array_less(1e3, results[f"{rh_expensive_id}.Heat_source"])
        np.testing.assert_allclose(0.0, results[f"{rh_cheap_id}.Heat_source"])

    def test_1a_temperature_variation(self):
        """
        This test is to check if the varying network temperature works as expected on a simple
        network. We give it temperature options such that it should select a minimum delta T to be
        able to meet the heat demands. It is known which network temperatures should be selected
        based on the specified input values.

        Checks:
        - Standard checks for demand matching, heat to discharge and energy conservation
        - Check expected supply temperature
        - Check expected return temperature
        - Check on integer variable for selected temperature.
        - Check if the heat losses are correct for the selected temperature
        - Maximum and minimum temperatures of residual heat source are parsed from esdl

        """
        import models.unit_cases.case_1a.src.run_1a as run_1a
        from models.unit_cases.case_1a.src.run_1a import HeatProblemTvar

        base_folder = Path(run_1a.__file__).resolve().parent.parent

        heat_problem = run_esdl_mesido_optimization(
            HeatProblemTvar,
            base_folder=base_folder,
            esdl_file_name="1a.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
        )

        # This optimization problem is to see whether the correct minimum delta temperaute is
        # chose by the optimization, minimum of 21 deg is needed, only the 85/60 option is
        # feasible, note that a maximum velocity is set low to achieve this.
        results = heat_problem.extract_results()
        parameters = heat_problem.parameters(0)

        test = TestCase()
        test.assertTrue(heat_problem.solver_stats["success"], msg="Optimisation did not succeed")
        # Check that the highest supply temperature is selected
        heat_to_discharge_test(heat_problem, results)
        demand_matching_test(heat_problem, results)
        carrier_id = "c362f53a-3eaf-4d96-8ee6-944e77359fed"
        np.testing.assert_allclose(results[f"{carrier_id}_temperature"], 85.0)
        np.testing.assert_allclose(results[f"{carrier_id}_85.0"], 1.0)

        # Check that the lowest return temperature is selected
        carrier_ret_id = "c362f53a-3eaf-4d96-8ee6-944e77359fed_ret"
        np.testing.assert_allclose(results[f"{carrier_ret_id}_temperature"], 60.0)
        np.testing.assert_allclose(results[f"{carrier_ret_id}_60.0"], 1.0)

        demand_matching_test(heat_problem, results)
        energy_conservation_test(heat_problem, results)
        heat_to_discharge_test(heat_problem, results)

        string_parameters = heat_problem.string_parameters(0)

        for pipe in heat_problem.energy_system_components.get("heat_pipe", []):
            heat_loss_opt = results[f"{pipe}__hn_heat_loss"]
            carrier_id = string_parameters[f"{pipe}.carrier_id"]
            temperature = results[f"{carrier_id}_temperature"]
            heat_loss_calc = [
                pipe_heat_loss(
                    heat_problem,
                    heat_problem.energy_system_options(),
                    heat_problem.parameters(0),
                    pipe,
                    None,
                    temp,
                )
                for temp in temperature
            ]
            np.testing.assert_allclose(heat_loss_opt, heat_loss_calc, atol=1.0e-6)

        # Check max, min temperature of residual heat source is parsed from esdl
        for asset_id in [
            *heat_problem.energy_system_components.get("heat_source", []),
        ]:
            esdl_asset = heat_problem.esdl_assets[f"{asset_id}"]
            np.testing.assert_equal(
                esdl_asset.attributes["maxTemperature"], parameters[f"{asset_id}.max_temperature"]
            )
            np.testing.assert_equal(
                esdl_asset.attributes["minTemperature"], parameters[f"{asset_id}.min_temperature"]
            )

    def test_1a_temperature_variation_with_compound_carriers(self):
        """
        Test checks if the varying network temperature works as expected on a simple network.
        We give it temperature options such that it should select a minimum delta T to be
        able to meet the heat demands. It is known which network temperatures should be selected
        based on the specified input values.

        In this test, carrier temperature options are defined via CompoundCarriers in ESDL.
        This verifies that temperature options can be parsed correctly via CompoundCarriers in ESDL.

        Checks:
        - Standard checks for demand matching, heat to discharge and energy conservation
        - Check available optional supply temperatures are parsed from compound carriers
        - Check available optional return temperatures are parsed from compound carriers
        - Check expected supply temperature
        - Check expected return temperature
        - Check on integer variable for selected temperature.
        """
        import models.unit_cases.case_1a.src.run_1a as run_1a
        from models.unit_cases.case_1a.src.run_1a import HeatProblemTvar

        base_folder = Path(run_1a.__file__).resolve().parent.parent

        heat_problem = run_esdl_mesido_optimization(
            HeatProblemTvar,
            base_folder=base_folder,
            esdl_file_name="1a_with_compound_carriers.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
        )

        # This optimization problem is to see whether the correct minimum delta temperature is
        # chosen by the optimization, minimum of 21 deg is needed, only the 86/61 option is
        # feasible, note that a maximum velocity is set low to achieve this.
        results = heat_problem.extract_results()

        test = TestCase()
        test.assertTrue(heat_problem.solver_stats["success"], msg="Optimisation did not succeed")

        # Check that the available supply temperature options are as expected
        carrier_id = "874321da-fdbf-4776-a8d3-2c6db01d3981"
        supply_temperature_regimes = heat_problem.temperature_regimes(carrier_id)
        np.testing.assert_allclose(
            np.sort(np.asarray(supply_temperature_regimes, dtype=float)),
            np.sort(np.asarray([81.0, 86.0], dtype=float)),
        )

        # Check the available return temperature options are as expected
        carrier_ret_id = "300acabd-3dab-4c86-9453-74ec2c6e8a74"
        return_temperature_regimes = heat_problem.temperature_regimes(carrier_ret_id)
        np.testing.assert_allclose(
            np.sort(np.asarray(return_temperature_regimes, dtype=float)),
            np.sort(np.asarray([61.0, 66.0], dtype=float)),
        )

        # Check that the highest supply temperature is selected
        heat_to_discharge_test(heat_problem, results)
        demand_matching_test(heat_problem, results)
        np.testing.assert_allclose(results[f"{carrier_id}_temperature"], 86.0)
        np.testing.assert_allclose(results[f"{carrier_id}_86.0"], 1.0)

        # Check that the lowest return temperature is selected
        np.testing.assert_allclose(results[f"{carrier_ret_id}_temperature"], 61.0)
        np.testing.assert_allclose(results[f"{carrier_ret_id}_61.0"], 1.0)

        demand_matching_test(heat_problem, results)
        energy_conservation_test(heat_problem, results)
        heat_to_discharge_test(heat_problem, results)

    def test_3a_temperature_variation_supply(self):
        """
        Check varying temperature behoviour for network with storage (tank). In this case we
        Minimise the produced heat and thus we expect the lowest temperature to be selected.

        Checks:
        - Standard checks for demand matching, heat to discharge and energy conservation.
        - Check if the expected temperature is selected and if temperature variable is set
        correctly.
        - Check if the heat losses are correct for the selected temperature

        """
        import models.unit_cases.case_3a.src.run_3a as run_3a
        from models.unit_cases.case_3a.src.run_3a import HeatProblemTvarsup

        base_folder = Path(run_3a.__file__).resolve().parent.parent

        heat_problem = run_esdl_mesido_optimization(
            HeatProblemTvarsup,
            base_folder=base_folder,
            esdl_file_name="3a.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
        )

        test = TestCase()
        test.assertTrue(heat_problem.solver_stats["success"], msg="Optimisation did not succeed")

        # optimization with two choices in supply temp 80 and 120 deg
        # lowest temperature should be selected because of lower heat losses and
        # heat production minimization goal
        results = heat_problem.extract_results()

        # Check whehter the heat demand is matched
        for d in heat_problem.energy_system_components.get("heat_demand", []):
            target = heat_problem.get_timeseries(f"{d}.target_heat_demand").values[
                : len(heat_problem.times())
            ]
            np.testing.assert_allclose(target, results[f"{d}.Heat_demand"])

        # Check that the lowest temperature (80.0) is the outputted temperature
        carrier_id_str = "419b5016-12c9-475a-b46e-9e474b60aa8f"
        np.testing.assert_allclose(results[f"{carrier_id_str}_temperature"], 80.0)
        # Verify that also the integer is correctly set
        np.testing.assert_allclose(results[f"{carrier_id_str}_80.0"], 1.0)
        np.testing.assert_allclose(results[f"{carrier_id_str}_120.0"], 0.0)

        demand_matching_test(heat_problem, results)
        energy_conservation_test(heat_problem, results)
        heat_to_discharge_test(heat_problem, results)

        string_parameters = heat_problem.string_parameters(0)

        for pipe in heat_problem.energy_system_components.get("heat_pipe", []):
            heat_loss_opt = results[f"{pipe}__hn_heat_loss"]
            carrier_id = string_parameters[f"{pipe}.carrier_id"]
            if carrier_id == carrier_id_str:
                temperature = results[f"{carrier_id}_temperature"]
                heat_loss_calc = [
                    pipe_heat_loss(
                        heat_problem,
                        heat_problem.energy_system_options(),
                        heat_problem.parameters(0),
                        pipe,
                        None,
                        temp,
                    )
                    for temp in temperature
                ]
                np.testing.assert_allclose(heat_loss_opt, heat_loss_calc, atol=1.0e-6)

    def test_3a_temperature_variation_return(self):
        """
        Check varying temperature behoviour for network with storage (tank). In this case we
        Minimise the flow at the producer, and thus we expect the lowest temperature to be selected
        to maximise the detla T.

        Checks:
        - Standard checks for demand matching, heat to discharge and energy conservation.
        - Check if the expected temperature is selected and if temperature variable is set
        correctly.
        - Check if the heat losses are correct for the selected temperature

        """
        import models.unit_cases.case_3a.src.run_3a as run_3a
        from models.unit_cases.case_3a.src.run_3a import HeatProblemTvarret

        base_folder = Path(run_3a.__file__).resolve().parent.parent

        heat_problem = run_esdl_mesido_optimization(
            HeatProblemTvarret,
            base_folder=base_folder,
            esdl_file_name="3a.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
        )

        test = TestCase()
        test.assertTrue(heat_problem.solver_stats["success"], msg="Optimisation did not succeed")

        # optimization with two choices in return temp 30 and 40 deg
        # lowest temperature should be selected because of larger dT causing lowest flow rates
        # and we apply source Q minimization goal
        results = heat_problem.extract_results()

        # Check that the lowest temperature (30.0) is the outputted temperature
        carrier_ret_id = "419b5016-12c9-475a-b46e-9e474b60aa8f_ret"
        np.testing.assert_allclose(results[f"{carrier_ret_id}_temperature"], 30.0)
        # Verify that also the integer is correctly set
        np.testing.assert_allclose(results[f"{carrier_ret_id}_30.0"], 1.0)
        np.testing.assert_allclose(results[f"{carrier_ret_id}_40.0"], 0.0)

        demand_matching_test(heat_problem, results)
        energy_conservation_test(heat_problem, results)
        heat_to_discharge_test(heat_problem, results)

        string_parameters = heat_problem.string_parameters(0)

        for pipe in heat_problem.energy_system_components.get("heat_pipe", []):
            heat_loss_opt = results[f"{pipe}__hn_heat_loss"]
            carrier_id = string_parameters[f"{pipe}.carrier_id"]
            if carrier_id == carrier_ret_id:
                temperature = results[f"{carrier_id}_temperature"]
                heat_loss_calc = [
                    pipe_heat_loss(
                        heat_problem,
                        heat_problem.energy_system_options(),
                        heat_problem.parameters(0),
                        pipe,
                        None,
                        temp,
                    )
                    for temp in temperature
                ]
                np.testing.assert_allclose(heat_loss_opt, heat_loss_calc, atol=1.0e-6)

    def test_hex_temperature_variation(self):
        """
        This test is to check whether the heat exchanger behaves as expected when optimized under
        varying network temperature. This is of special interest as we want to ensure the
        temperatures stay physically feasible, therefore we create a problem where the lowest
        available supply T is infeasible.

        Checks:
        - Standard checks for demand matching, heat to discharge and energy conservation.
        - Check that the infeasible temperature is not selected.

        """
        import models.heat_exchange.src.run_heat_exchanger as run_heat_exchanger
        from models.heat_exchange.src.run_heat_exchanger import HeatProblemTvar

        base_folder = Path(run_heat_exchanger.__file__).resolve().parent.parent

        heat_problem = run_esdl_mesido_optimization(
            HeatProblemTvar,
            base_folder=base_folder,
            esdl_file_name="heat_exchanger.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
        )

        test = TestCase()
        test.assertTrue(heat_problem.solver_stats["success"], msg="Optimisation did not succeed")

        # optimization with three choices of primary supply temperature of which the lowest is
        # infeasible. Therefore optimization should select second lowest option of 80.
        # lowest feasible temperature should be selected due to heatlosses and the minimization
        # goal of the sources
        results = heat_problem.extract_results()

        # Check that the lowest feasible temperature (80.0) is the outputted temperature and not
        # the 69 which is below the secondary side supply temperature
        carrier_sup_id = "d336e381-ca6f-442e-985e-9f4c2bec1efe"
        np.testing.assert_allclose(results[f"{carrier_sup_id}_temperature"], 80.0)
        # Verify that also the integer is correctly set
        np.testing.assert_allclose(results[f"{carrier_sup_id}_69.0"], 0.0)
        np.testing.assert_allclose(results[f"{carrier_sup_id}_80.0"], 1.0)
        np.testing.assert_allclose(results[f"{carrier_sup_id}_90.0"], 0.0, atol=1e-12)

        demand_matching_test(heat_problem, results)
        energy_conservation_test(heat_problem, results)
        heat_to_discharge_test(heat_problem, results)

        string_parameters = heat_problem.string_parameters(0)

        for pipe in heat_problem.energy_system_components.get("heat_pipe", []):
            heat_loss_opt = results[f"{pipe}__hn_heat_loss"]
            carrier_id = string_parameters[f"{pipe}.carrier_id"]
            if carrier_id == carrier_sup_id:
                temperature = results[f"{carrier_id}_temperature"]
                heat_loss_calc = [
                    pipe_heat_loss(
                        heat_problem,
                        heat_problem.energy_system_options(),
                        heat_problem.parameters(0),
                        pipe,
                        None,
                        temp,
                    )
                    for temp in temperature
                ]
                np.testing.assert_allclose(heat_loss_opt, heat_loss_calc, atol=1.0e-6)

    def test_hex_temperature_variation_disablehex(self):
        """
        This test is to check if the optimizer disables the heat exchanger when only infeasible
        temperature option are provided to it.

        Checks:
        - Standard checks for demand matching, heat to discharge and energy conservation.
        - Infeasible T for heat exchanger is selected.
        - Heat exchanger is disabled.

        """
        import models.heat_exchange.src.run_heat_exchanger as run_heat_exchanger
        from models.heat_exchange.src.run_heat_exchanger import HeatProblemTvarDisableHEX

        base_folder = Path(run_heat_exchanger.__file__).resolve().parent.parent

        heat_problem = run_esdl_mesido_optimization(
            HeatProblemTvarDisableHEX,
            base_folder=base_folder,
            esdl_file_name="heat_exchanger.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
        )
        # FIXME: apparantly there is a conflict in the constraints for the is_disabled_hex
        test = TestCase()
        test.assertTrue(heat_problem.solver_stats["success"], msg="Optimisation did not succeed")

        # optimization with only one option in temperature which is infeasible for the hex.
        # therefore optimization should disable the heat exchanger
        results = heat_problem.extract_results()
        name_to_id_map = heat_problem.esdl_asset_name_to_id_map
        hex_id = name_to_id_map["HeatExchange_39ed"]

        # Check that the problem has an infeasible temperature for the hex
        carrier_sup_id = "d336e381-ca6f-442e-985e-9f4c2bec1efe"
        np.testing.assert_allclose(results[f"{carrier_sup_id}_temperature"], 69.0)
        # Verify that the hex is disabled

        np.testing.assert_allclose(results[f"{hex_id}.__disabled"], 1.0)
        np.testing.assert_allclose(results[f"{hex_id}.Primary_heat"], 0.0)

        demand_matching_test(heat_problem, results)
        energy_conservation_test(heat_problem, results, atol=25, atol_total=25)
        heat_to_discharge_test(heat_problem, results)

    def test_hex_temperature_variation_secondary(self):
        """
        Check to see the functioning of the varying network temperature with a heat exchanger where
        all options are feasible and we expect it to take the most advantageous one, which in this
        case is the lowest one.

        Checks:
        - Standard checks for demand matching, heat to discharge and energy conservation.
        - Check that lowest temperature is selected and set correctly.

        """
        import models.heat_exchange.src.run_heat_exchanger as run_heat_exchanger
        from models.heat_exchange.src.run_heat_exchanger import HeatProblemTvarSecondary

        base_folder = Path(run_heat_exchanger.__file__).resolve().parent.parent

        heat_problem = run_esdl_mesido_optimization(
            HeatProblemTvarSecondary,
            base_folder=base_folder,
            esdl_file_name="heat_exchanger.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
        )

        test = TestCase()
        test.assertTrue(heat_problem.solver_stats["success"], msg="Optimisation did not succeed")

        # optimization with two choices in secondary supply temp 70 and 90 deg
        # lowest temperature should be selected because of heat minimization and lower T has
        # lower heat loss.
        results = heat_problem.extract_results()

        # Check that the lowest temperature (70.0) is the outputted temperature
        carrier_sec_id = "72126c73-87e9-4bf6-99cf-d02a6c07010c"
        np.testing.assert_allclose(results[f"{carrier_sec_id}_temperature"], 70.0)
        # Verify that also the integer is correctly set
        np.testing.assert_allclose(results[f"{carrier_sec_id}_70.0"], 1.0)
        np.testing.assert_allclose(results[f"{carrier_sec_id}_90.0"], 0.0)

        demand_matching_test(heat_problem, results)
        energy_conservation_test(heat_problem, results)
        heat_to_discharge_test(heat_problem, results)

    def test_hex_temperature_variation_secondary_with_compound_carriers(self):
        """
        Check to see the functioning of the varying network temperature with a heat exchanger where
        all options are feasible and we expect it to take the most advantageous one, which in this
        case is the lowest one.

        In this test, carrier temperature options are defined via CompoundCarriers in ESDL.
        This verifies that temperature options can be parsed correctly via CompoundCarriers in ESDL.

        Checks:
        - Standard checks for demand matching, heat to discharge and energy conservation
        - Check available optional secondary output temperatures are parsed from compound carriers
        - Check expected secondary output temperature
        - Check on integer variable for selected temperature.
        """
        import models.heat_exchange.src.run_heat_exchanger as run_heat_exchanger
        from models.heat_exchange.src.run_heat_exchanger import HeatProblemTvarSecondary

        base_folder = Path(run_heat_exchanger.__file__).resolve().parent.parent

        heat_problem = run_esdl_mesido_optimization(
            HeatProblemTvarSecondary,
            base_folder=base_folder,
            esdl_file_name="heat_exchanger_with_compound_carriers.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
        )

        test = TestCase()
        test.assertTrue(heat_problem.solver_stats["success"], msg="Optimisation did not succeed")

        # optimization with two choices in secondary supply temp 71 and 91 deg
        # lowest temperature should be selected because of heat minimization and lower T has
        # lower heat loss.
        results = heat_problem.extract_results()

        demand_matching_test(heat_problem, results)
        energy_conservation_test(heat_problem, results)
        heat_to_discharge_test(heat_problem, results)

        # Check that the available secondary output temperature options are as expected
        carrier_sec_id = "24cf9f44-ec51-45a6-bd46-9096b81155c7"
        sec_id_temperature_regimes = heat_problem.temperature_regimes(carrier_sec_id)
        np.testing.assert_allclose(
            np.sort(np.asarray(sec_id_temperature_regimes, dtype=float)),
            np.sort(np.asarray([91.0, 71.0], dtype=float)),
        )

        # Check that the lowest temperature (71.0) is the outputted temperature
        np.testing.assert_allclose(results[f"{carrier_sec_id}_temperature"], 71.0)
        # Verify that also the integer is correctly set
        np.testing.assert_allclose(results[f"{carrier_sec_id}_71.0"], 1.0)
        np.testing.assert_allclose(results[f"{carrier_sec_id}_91.0"], 0.0)

    def test_heat_pump_varying_temperature(self):
        """
        Check to see if the Heat pump under varying temperature has the expected COP behaviour.


        """
        import models.heatpump.src.run_heat_pump as run_heat_pump
        from models.heatpump.src.run_heat_pump import HeatProblemTvar

        base_folder = Path(run_heat_pump.__file__).resolve().parent.parent

        heat_problem = run_esdl_mesido_optimization(
            HeatProblemTvar,
            base_folder=base_folder,
            esdl_file_name="heat_pump.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="timeseries_import.xml",
        )

        results = heat_problem.extract_results()
        parameters = heat_problem.parameters(0)
        name_to_id_map = heat_problem.esdl_asset_name_to_id_map
        hp_id = name_to_id_map["GenericConversion_3d3f"]

        demand_matching_test(heat_problem, results)
        energy_conservation_test(heat_problem, results)
        heat_to_discharge_test(heat_problem, results, atol=20)

        carrier_sec_id = "72126c73-87e9-4bf6-99cf-d02a6c07010c"
        expected_cop = (
            parameters[f"{hp_id}.efficiency"]
            * (273.15 + results[f"{carrier_sec_id}_temperature"])
            / (results[f"{carrier_sec_id}_temperature"] - 70.0)
        )

        np.testing.assert_allclose(
            expected_cop,
            results[f"{hp_id}.Secondary_heat"] / results[f"{hp_id}.Power_elec"],
        )

    # Note that CBC struggles heavily and tends to crash, therefore excluded from pipeline
    # def test_varying_temperature_with_pipe_sizing(self):
    #     root_folder = str(Path(__file__).resolve().parent.parent)
    #     import sys
    #     sys.path.insert(1, root_folder)
    #
    #     import examples.pipe_diameter_sizing.src.example  # noqa: E402, I100
    #     from examples.pipe_diameter_sizing.src.example import (
    #         PipeDiameterSizingProblemTvar,
    #     )  # noqa: E402, I100
    #
    #     base_folder = (
    #         Path(examples.pipe_diameter_sizing.src.example.__file__).resolve().parent.parent
    #     )
    #
    #     del root_folder
    #     sys.path.pop(1)
    #
    #     # The optimization should select the highest delta-temperature as
    #     # this minimizes the length
    #     # times diameter cost function
    #
    #     # problem = run_optimization_problem(
    #     PipeDiameterSizingProblemTvar, base_folder=base_folder)
    #     # results = problem.extract_results()
    #
    #
    #     # # Check that the highest supply temperature is selected
    #     # np.testing.assert_allclose(
    #     results[f"{761602374459208051248}__supply_temperature"], 90.0)
    #     #
    #     # # Check that the lowest return temperature is selected
    #     # np.testing.assert_allclose(
    #     results[f"{761602374459208051248000}__return_temperature"], 30.0)


if __name__ == "__main__":
    import time

    start_time = time.time()
    a = TestVaryingTemperature()
    a.test_1a_heatsource_usage_based_on_varying_supply_temperature()
    a.test_1a_temperature_variation()
    a.test_3a_temperature_variation_supply()
    a.test_3a_temperature_variation_return()
    a.test_hex_temperature_variation()
    a.test_hex_temperature_variation_disablehex()
    a.test_hex_temperature_variation_secondary()
    a.test_heat_pump_varying_temperature()
    print("Execution time: " + time.strftime("%M:%S", time.gmtime(time.time() - start_time)))
