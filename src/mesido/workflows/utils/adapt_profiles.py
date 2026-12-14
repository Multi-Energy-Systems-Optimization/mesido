from __future__ import annotations

import datetime
import logging
import operator
import sys

import numpy as np

from rtctools.data.storage import DataStore

logger = logging.getLogger("mesido")
logger.setLevel(logging.INFO)


def set_data_with_averages(
    datastore: DataStore,
    variable_name: str,
    ensemble_member: int,
    new_date_times: np.array,
    new_date_timestamps: list,
    problem: object,
):
    try:
        data = problem.get_timeseries(variable=variable_name, ensemble_member=ensemble_member)
    except KeyError:
        datastore.set_timeseries(
            variable=variable_name,
            datetimes=new_date_times,
            values=np.asarray([0.0] * len(new_date_times)),
            ensemble_member=ensemble_member,
            check_duplicates=True,
        )
        return

    data_timestamps = list(data.times)

    new_data = [data_timestamps[0]]
    i_start = data_timestamps.index(new_date_timestamps[0])
    for t in range(0, len(new_date_timestamps) - 1):
        try:
            i_end = data_timestamps.index(new_date_timestamps[t + 1])
        except ValueError:
            i_end = len(data_timestamps)
        new_data.append(np.mean(data.values[i_start:i_end]))
        i_start = i_end

    # At this point new_data[0] = 0.0. This value is not utilized. The heat demand value
    # new_data[1] at new_date_times[1] is active from new_date_times[0] up to new_date_times[1]. To
    # ensure a no 0.0 heat demand values end up in the optimization, new_data[0] is forced to have
    # an artificial value below
    new_data[0] = new_data[1]

    datastore.set_timeseries(
        variable=variable_name,
        datetimes=new_date_times,
        values=np.asarray(new_data),
        ensemble_member=ensemble_member,
        check_duplicates=True,
    )


def adapt_hourly_year_profile_to_day_averaged_with_hourly_peak_day(problem, problem_day_steps: int):
    """
    Adapt yearly profile with hourly time steps to a common profile (daily averaged profile except
    for the day with the peak demand).

    Return the following:
        - problem_indx_max_peak: index of the maximum of the peak values
        - heat_demand_nominal: max demand value found for a specific heating demand
        - cold_demand_nominal: max cold demand value found for a specific cold demand
    """
    
    # TODO: Implement profile adaptation for demand alternative options.
    if problem.energy_system_options()["include_demand_alternative_options"]:
        raise NotImplementedError(
            "Profile adaptation does not support demand alternative options."
        )

    # Extract heat and cold demand assets
    heat_demands = problem.energy_system_components.get("heat_demand", [])
    cold_demands = problem.energy_system_components.get("cold_demand", [])
    new_datastore = DataStore(problem)
    new_datastore.reference_datetime = problem.io.datetimes[0]

    for ensemble_member in range(problem.ensemble_size):
        parameters = problem.parameters(ensemble_member)

        total_heat_demand = None
        heat_demand_nominal = dict()
        # Assemble all demands together to get the peaks.
        for demand in heat_demands:
            try:
                demand_values = problem.get_timeseries(
                    f"{demand}.target_heat_demand", ensemble_member
                ).values
            except KeyError:
                continue
            if total_heat_demand is None:
                total_heat_demand = demand_values
            else:
                total_heat_demand += demand_values
            heat_demand_nominal[f"{demand}.Heat_demand"] = max(demand_values)
            heat_demand_nominal[f"{demand}.Heat_flow"] = max(demand_values)

        total_cold_demand = None
        cold_demand_nominal = dict()
        for demand in cold_demands:
            try:
                cold_demand_values = problem.get_timeseries(
                    f"{demand}.target_cold_demand", ensemble_member
                ).values
            except KeyError:
                continue
            if total_cold_demand is None:
                total_cold_demand = cold_demand_values
            else:
                total_cold_demand += cold_demand_values
            cold_demand_nominal[f"{demand}.Cold_demand"] = max(cold_demand_values)
            cold_demand_nominal[f"{demand}.Heat_flow"] = max(cold_demand_values)

        new_date_times = list()
        nr_of_days = len(total_heat_demand) // 24
        day_steps = problem_day_steps

        peak_days = []
        if total_heat_demand is not None:
            idx_max_hot = int(np.argmax(total_heat_demand))
            max_day_hot = idx_max_hot // 24

            problem_indx_max_peak = max_day_hot // day_steps
            if max_day_hot % day_steps > 0:
                problem_indx_max_peak += 1.0

            peak_days.append(max_day_hot)
        else:
            max_day_hot = None

        if total_cold_demand is not None:
            idx_max_cold = int(np.argmax(total_cold_demand))
            max_day_cold = idx_max_cold // 24

            problem_indx_max_peak_cold = max_day_cold // day_steps
            if max_day_cold % day_steps > 0:
                problem_indx_max_peak_cold += 1.0

            peak_days.append(max_day_cold)
        else:
            max_day_cold = None

        # TODO: the approach of picking one peak day was introduced for a network with a tree
        #  layout and all big sources situated at the root of the tree. It is not guaranteed
        #  that an optimal solution is reached in different network topologies.

        peak_days = sorted(peak_days)
        peak_check_days = np.array(peak_days) // day_steps * day_steps

        current_peak_idx = 0
        for day in range(0, nr_of_days, day_steps):
            if day in peak_check_days:
                peak_day = peak_days[current_peak_idx]
                if peak_day > day:
                    new_date_times.append(problem.io.datetimes[day * 24])
                new_date_times.extend(problem.io.datetimes[peak_day * 24 : peak_day * 24 + 24])
                if (day + day_steps - 1) > peak_day:
                    new_date_times.append(problem.io.datetimes[peak_day * 24 + 24])
                current_peak_idx += 1
            else:
                new_date_times.append(problem.io.datetimes[day * 24])

        new_date_times.append(problem.io.datetimes[-1] + datetime.timedelta(hours=1))

        new_date_times = np.asarray(new_date_times)
        parameters["times"] = [x.timestamp() for x in new_date_times]

        select_profiles_for_update(problem, new_datastore, new_date_times, ensemble_member)

    problem.io = new_datastore

    logger.info("Profile data has been adapted to a common format")

    return problem_indx_max_peak, heat_demand_nominal, cold_demand_nominal


def adapt_profile_to_averaged_timestep(problem: dict, problem_step_size_hours: float):
    """
    Adapt profile with uniform time steps (1 h or 15 min) to a common profile with average
    over a given stepsize (``problem_step_size_hours``) in hours.

    Each output interval covers ``problem_step_size_hours * org_steps_per_hour`` input slots, where
    ``org_steps_per_hour`` is 1 for hourly input and 4 for 15-minute input.  Profile values are
    averaged over those input slots by ``set_data_with_averages``.

    Parameters
    ----------
    problem : optimisation problem instance
    problem_step_size_hours : desired output step size expressed in hours
    """

    new_datastore = DataStore(problem)
    new_datastore.reference_datetime = problem.io.datetimes[0]

    org_timeseries = problem.io.datetimes
    org_dt = list(map(operator.sub, org_timeseries[1:], org_timeseries[0:-1]))

    timestep_spacing_seconds = org_dt[0].seconds
    assert float(problem_step_size_hours).is_integer() or problem_step_size_hours == 0.25, (
        f"Unsupported problem_step_size_hours: {problem_step_size_hours}. "
        "Supported values are integer hours or 1/4 hour (15 minutes)."
    )
    assert all(
        dt.seconds == timestep_spacing_seconds for dt in org_dt
    ), "Non-uniform input timestep spacing detected; all steps must be equal."
    assert timestep_spacing_seconds in (
        3600,
        900,
    ), (
        f"Unsupported input timestep spacing: {timestep_spacing_seconds} s. "
        f"Supported: 3600 s (1 h) or 900 s (15 min)."
    )
    if timestep_spacing_seconds == 3600:
        assert problem_step_size_hours >= 1, (
            f"Unsupported problem_step_size_hours: {problem_step_size_hours}. "
            "For hourly input, the output step size must be at least 1 hour."
        )

    org_steps_per_hour = 3600 // timestep_spacing_seconds  # 1 for 1-h input, 4 for 15-min input
    step_size_in_input_steps = int(problem_step_size_hours * org_steps_per_hour)

    for ensemble_member in range(problem.ensemble_size):
        parameters = problem.parameters(ensemble_member)

        new_date_times = list()

        for i in range(0, len(org_timeseries), step_size_in_input_steps):
            new_date_times.append(problem.io.datetimes[i])

        new_date_times.append(
            problem.io.datetimes[-1] + datetime.timedelta(seconds=timestep_spacing_seconds)
        )

        new_date_times = np.asarray(new_date_times)
        parameters["times"] = [x.timestamp() for x in new_date_times]

        select_profiles_for_update(problem, new_datastore, new_date_times, ensemble_member)

    problem.io = new_datastore

    logger.info("Profile data has been adapted to a common format")


def adapt_profile_to_copy_for_number_of_years(problem, number_of_years: int):
    """
    Adapt yearly profile to a multi-year profile.
    Copying the profile for the given number of years, where the timeline is updated with the
    sequential years.

    """

    new_datastore = DataStore(problem)
    new_datastore.reference_datetime = problem.io.datetimes[0]

    org_timeseries = problem.io.datetimes

    # If a problem has already been modified, the last timestamp should be exactly 1 year after
    # the first timestamp.

    skip_last_day = False
    if org_timeseries[-1] == org_timeseries[0] + datetime.timedelta(days=365):
        skip_last_day = True
    elif org_timeseries[0] + datetime.timedelta(days=365) - org_timeseries[
        -1
    ] <= datetime.timedelta(hours=1):
        skip_last_day = False
    else:
        sys.exit("The profile should be a year profile.")

    for ensemble_member in range(problem.ensemble_size):
        parameters = problem.parameters(ensemble_member)

        new_date_times = list()
        if skip_last_day is False:
            new_date_times = org_timeseries.copy()
        else:
            new_date_times = org_timeseries[:-1].copy()

        for year in range(1, number_of_years):
            if year == number_of_years - 1 or skip_last_day is False:
                new_date_times.extend(
                    [i + year * datetime.timedelta(days=365) for i in org_timeseries]
                )
            else:
                new_date_times.extend(
                    [i + year * datetime.timedelta(days=365) for i in org_timeseries[:-1]]
                )

        new_date_times = np.asarray(new_date_times)
        parameters["times"] = [x.timestamp() for x in new_date_times]

        for var_name in problem.io.get_timeseries_names():
            old_data = problem.io.get_timeseries(var_name)[1]
            if skip_last_day:
                new_data = np.append(np.tile(old_data[:-1], number_of_years), old_data[-1])
            else:
                new_data = np.tile(old_data, number_of_years)
            new_datastore.set_timeseries(
                variable=var_name,
                datetimes=new_date_times,
                values=np.asarray(new_data),
                ensemble_member=ensemble_member,
                check_duplicates=True,
            )

    problem.io = new_datastore

    logger.info("Profile data has been adapted to a common format")


def adapt_profile_for_initial_hour_timestep_size(problem):
    """
    A small, (1 hour) timestep is inserted as first time step. This is used in the
    rollout workflow to allow a yearly change in the storage of the ATES system.
    The first time step is used to accommodate the (yearly) initial storage level of the ATES.

    """

    new_datastore = DataStore(problem)
    new_datastore.reference_datetime = problem.io.datetimes[0]

    org_timeseries = problem.io.datetimes

    for ensemble_member in range(problem.ensemble_size):
        parameters = problem.parameters(ensemble_member)

        timestep_one_hour = org_timeseries[0] + datetime.timedelta(hours=1)
        new_date_times = list()
        new_date_times = org_timeseries.copy()
        new_date_times.insert(1, timestep_one_hour)

        parameters["times"] = [x.timestamp() for x in new_date_times]

        for var_name in problem.io.get_timeseries_names():
            old_data = problem.io.get_timeseries(var_name)[1]
            new_data = np.insert(old_data, 1, old_data[0])  # insert the first
            # value at the second position, so that the first value is repeated
            # at the second position.
            new_datastore.set_timeseries(
                variable=var_name,
                datetimes=new_date_times,
                values=np.asarray(new_data),
                ensemble_member=ensemble_member,
                check_duplicates=True,
            )

    problem.io = new_datastore

    logger.info("Profile data has been adapted to a common format")


def select_profiles_for_update(
    problem, new_datastore: DataStore, new_date_times: np.array, ensemble_member: int
):
    """
    Selects all the profiles that are relevant for the problem and runs the method to set the new
    updated timeseries.

    Args:
        problem: optimization problem class
        new_datastore: the new datastore object that should be filled
        new_date_times: the new date time entries that are required
        ensemble_member:

    Returns:

    """

    timeseries_names = problem.io.get_timeseries_names()
    new_date_timestamps = [
        (new_dt - problem.io.datetimes[0]).total_seconds() for new_dt in new_date_times
    ]
    for var_name in timeseries_names:
        set_data_with_averages(
            datastore=new_datastore,
            variable_name=var_name,
            ensemble_member=ensemble_member,
            new_date_times=new_date_times,
            new_date_timestamps=new_date_timestamps,
            problem=problem,
        )
