from pathlib import Path
from unittest import TestCase

from mesido.esdl.esdl_parser import ESDLFileParser
from mesido.esdl.profile_parser import ProfileReaderFromFile
from mesido.util import run_esdl_mesido_optimization

import numpy as np


class TestAssetIsRealized(TestCase):
    def test_asset_is_realized(self):
        r"""
        This is a test to check the behaviour of the cumulative investments made and the
        asset is realized variable. We want the asset only to become available once sufficient
        investments are made.

        In this specific test we optimize to match the heat demand. However, the sources are not
        available from the start as the cumulative invesments made at timestep 0 is 0. Furthermore,
        there is a cap on the investments that can be done per timestep. We expect the optimizer
        to find a solution that releases the sources as soon as possible in order to match demand
        and the demand not to be matched until that point in time.

        Checks:
        - That the investment cap per time step is satisfied
        - Cumulative investments do not decrease or exceed total CAPEX
        - Check that the total investments actually are sufficient once the asset is realized
        - Check that the asset is not used before the asset_is_realized == 1
        - Check that __flow_direct_var is not created for the heat pipes, but the
        is_disconnected variable is created.
        """
        import models.test_case_small_network_with_ates.src.run_ates as run_ates
        from models.test_case_small_network_with_ates.src.run_ates import (
            HeatProblemPlacingOverTime,
        )

        base_folder = Path(run_ates.__file__).resolve().parent.parent

        # This is an optimization done over 25 timesteps with a cap on how quickly the cost
        # for the 2 producers can be realized
        solution = run_esdl_mesido_optimization(
            HeatProblemPlacingOverTime,
            base_folder=base_folder,
            esdl_file_name="test_case_small_network_with_ates.esdl",
            esdl_parser=ESDLFileParser,
            profile_reader=ProfileReaderFromFile,
            input_timeseries_file="Warmte_test.csv",
        )

        results = solution.extract_results()
        name_to_id_map = solution.esdl_asset_name_to_id_map

        prod_1_id = name_to_id_map["HeatProducer_1"]
        prod_2_id = name_to_id_map["HeatProducer_2"]
        pipe_1_id = name_to_id_map["Pipe1"]

        for pipe in solution.energy_system_components["heat_pipe"]:
            self.assertNotIn(f"{pipe}.__flow_direct_var", results)
        inactive = results[f"{prod_1_id}__asset_is_realized"] < 0.5
        np.testing.assert_allclose(results[f"{pipe_1_id}.__is_disconnected"][inactive], 1.0)
        connected = results[f"{pipe_1_id}.__is_disconnected"] < 0.5
        minimum_flow = (
            solution.heat_network_settings["minimum_velocity"]
            * solution.parameters(0)[f"{pipe_1_id}.area"]
        )
        self.assertTrue(np.all(results[f"{pipe_1_id}.Q"][connected] >= minimum_flow - 1e-8))

        tol_cost = 1.0e-3
        tol_heat = 1.0e-6
        for producer_id in (prod_1_id, prod_2_id):
            # First we test whether the investments made are below cap
            cap = 2.5e5 + tol_cost  # some small tolerance, CBC...
            np.testing.assert_allclose(
                True, np.diff(results[f"{producer_id}__cumulative_investments_made_in_eur"]) <= cap
            )

            # Ensure that the cumulative investments are not decreasing unexpectedly
            np.testing.assert_array_less(
                -tol_cost, np.diff(results[f"{producer_id}__cumulative_investments_made_in_eur"])
            )

            # Investment must cover CAPEX when realized and never exceed total CAPEX.
            realized_indices = np.where(np.round(results[f"{producer_id}__asset_is_realized"]) == 1)
            cumulative_investment = results[f"{producer_id}__cumulative_investments_made_in_eur"]
            total_capex = (
                results[f"{producer_id}__investment_cost"]
                + results[f"{producer_id}__installation_cost"]
            )
            # Investment must cover total CAPEX at every timestep when the producer is realized.
            np.testing.assert_allclose(
                True,
                cumulative_investment[realized_indices] >= total_capex - tol_cost,
            )
            # Cumulative investment must stay at or below total CAPEX, including before realization.
            np.testing.assert_allclose(True, cumulative_investment <= total_capex + tol_cost)

            # Here we test that the asset is not used until it is actually realized
            not_realized_indices = np.where(
                np.round(results[f"{producer_id}__asset_is_realized"]) == 0
            )
            np.testing.assert_allclose(
                results[f"{producer_id}.Heat_source"][not_realized_indices], 0.0, atol=tol_heat
            )

            # Here we test that the asset is actually used once it is realized
            np.testing.assert_array_less(
                1, sum(results[f"{producer_id}.Heat_source"][realized_indices] > tol_heat)
            )


if __name__ == "__main__":
    import time

    start_time = time.time()
    a = TestAssetIsRealized()
    a.test_asset_is_realized()
    print("Execution time: " + time.strftime("%M:%S", time.gmtime(time.time() - start_time)))
