# [Unreleased-main] - 2026-12-16

## Added
- A hydraulic power variable is created for heat and cold demands, used when head loss calculations are included.
- Supported tools section is added to the documentation
- The energy_system_option 'include_flow_direction_variables' is added to reduce the number of binary flow variables. The binary flow variables are still created if heat losses or headlosses are calculated.
- TimeSeriesProfile, DataTableProfile, DateTimeProfile and ProfileReference are parsed from esdl.
- Heat exchanger and heat pump cater supply temperature profile at the secondary side. Heat exchanger is disconnected at any time step when the secondary-side supply temperature exceeds the primary-side supply temperature.

## Changed
- The energy_system_option 'include_flow_direction_variables' is set to False for stage 1 of the grow_workflow, to reduce the number of binary flow variables.
- The multi commodity simulator is updated to allow for two methods, optimising by merit order and by minimising the total marginal costs.
- Update minimum python requirement to 3.11, including other packages (highs, rtc-tools, casadi, pandas and CoolProp)
- Constrain cumulative asset investments to be non-decreasing over time and not exceed total CAPEX.

## Fixed
- xxx


# [0.1.23] - 2026-11-06

## Added
- selfDischargeRate is parsed from HeatStorage assets in ESDL to calculate heat loss coefficient of heat buffer
- Cater for gurobi solver retry, at specified time intervals, when no license session is available
- Added primary_heat and secondary_heat profiles for water-to-water heat pumps and heat exchangers to the output ESDL.
- Parsing and basic model of Combined Heat Power (CHP) has been added, which is based on existing heat producer, electricity producer and gas consumption classes.
- Parsing of a building asset and creating building parameters. Only Heating and Cooling Demand assets currently supported in a building asset. 
- A new temperature_profile variable for carrier is added and used (instead of using price_profile variable).
- Cold demand caters supply temperature profile.

## Changed
- Upgrade to rtc-tools 2.7.3, casadi 3.7.2 and rtctools-highs 0.1.4, replacing rtc-tools-gil-comp/casadi-gil-comp; Python 3.12 is now also supported.
- Remove HiGHS presolve=off workarounds that were needed for a bug in the older HiGHS bundled via casadi-gil-comp.
- Carrier profile in input csv needs to have a suffix in the column name to specify the profile type (e.g. __profile, __temperature).

## Fixed
- Voltage losses are now also excluded when include_electric_cable_power_loss is set to False.
- Prevented duplicate writing of water-to-water heat pump heat_flow profiles to the output ESDL.
- Bug fix: Use PipeDiameterConstraint (if it exists and esdl_version>="v2602") for the pipe diameter in the setup of the pipe pycml object

# [0.1.22] - 2026-09-07

## Added
- xxx

## Changed
- xxx

## Fixed
- Bug: Get return pipe costs for ENABLED & related heat pipes, when the return pipe has no cost information specified 


# [0.1.21] - 2026-09-02

## Added
- Import with an Electricity port is now supported as a subclass of electricity source and caters for electricity price profiles.
- A heat source asset is eligible for use only when its maximum temperature meets or exceeds the network supply temperature

## Changed
- Use pipe DN enums instead of extracting the DN size from the name (EDR pipes and available pipe classes)
- Write result profiles to a fixed (configured) database combined with a dynamic schema name per run when the output profile type is postgres
- Update pyESDL to v26.7.1
- Parsing of input profiles with 15-minute interval now supported.
- Class name of ModelicaComponentTypeMixin has been changed to ComponentTypeMixin to reflect the fact that it is not only used for Modelica components.

## Fixed
- Bug: minimum velocity is set to 0.0 in the staged grow_workflow to allow for zero heat demand.
- Bug: OPTIONAL pipe costs


# [0.1.20.3] - 2026-07-15

## Added
- ESDL profile reading and writing for different types: influxdb and postgres, and inline (in ESDL file).

## Changed
- Write_result_db_profiles has been replaced by esdl_profiles_output_type (determines the ESDL output profile type)
- Names used for keys in "database_connections" specified
- Using pyesdl for database credential management

## Fixed
- xxx 


# [0.1.20.2] - 2026-07-15

## Added
- xxx

## Changed
- xxx

## Fixed
- Bug: MeasureGroup error when pipe is ENABLED 


# [0.1.20.1] - 2026-07-10

## Added
- xxx

## Changed
- Code generalization in asset sizing mixin
- Cater for a pipe price catalogue per pipe via MeasureGroup
- Removing the units in the KPI labels
- Energy production (yearly averaged) KPI is updated so that the name is displayed instead of the id
- Updated tolerance value used in DTK post processing

## Fixed
- Check for allowing a user defined lower pipe DN size via measures/templates
- Bug fix: In __override_pipe_classes_dicts a min_size_idx=0 was not catered for
- Bug fix: In update_pipe_class_costs() looping over items in enumerate(pipe_classes) while deleting items in pipe_classes resulted in items being skipped
- Bug: Only update the aggregation count for an ATES and a GeothermalSource in DTK post processing


# [0.1.20] - 2026-06-15

## Added
- xxx

## Changed
- xxx

## Fixed
- Removing the use of the electricity price profile for heat assets that have an ElectricityPort connecting to an electricity network.
- Account for head_loss setting in post processing 


# [0.1.19] - 2026-06-08

## Added
- Electricity consumption calculation of geothermal assets, using the defined COP. 
- Geothermal electricity asset that can be connected to the electricity grid.
- Addition of heat buffer asset with electric charging (i.e. HeatBufferElec).
- DataSource is assigned to output profiles
- Generic methods to create equality and inequality constraints using big-M formulation.
- First implementation of a temperature profile for a producer. (experimental)
- Workflow of EndScenarioSizing with demand uncertainty is added.
- Ramp constraints for heat producers are added.
- Maximum and minimum temperature of heat sources are parsed from esdl
- Warnings on potential causes of heat demand not being matched are added in the grow workflow

## Changed
- Reduced the number of constraints required for headloss calculation with LINEARIZED_N_LINES_EQUALITY setting.
- The method __state_vector_scaled has been moved to BaseProblemMixin, allowing the same method to be used across different problem classes as _BaseProblemMixin__state_vector_scaled.
- The creation of discrete variables for individual assets has been moved to the pycml classes.
- The code base uses asset id's instead of asset names expect for csv inputs where the asset names are still accepted.
- Updated pyESDL to v26.3
- Updated the GROW workflow to provide feedback on which heat demands are not matched in priority 1.
- Marked low_temperature_ates as a subcomponent of the ates asset type.
- Added electricity cost profile to variable operational cost of assets which convert electricity to heat.
- Heating_and_cooling example is cleaned up
- The number of binary variables for the linearized head loss calculation is reduced by half, by only creating them for the positive quadrant.
- No longer required to add an electricity price profile if an electricity carrier is available.
- Removed the need for "_ret" in the carrier name and id.
- The carrier id is now saved as a string and thus in the string_parameters of each asset. 
- The headloss and hydraulic power variables are now only created if the headloss calculations are turned on, reducing the transcribing time of the problem.
- The method update_heat_network_settings has been created to update the dictionary for heat_network_settings and ensure the correct settings are applied from the start.
- Check if needed and execute rerun (with presolve turned off) for HIGHS staged optimization in the Grow workflow.

## Fixed
- ProfileConstraints: Use already available function to get profile quantity and unit
- Electricity carriers no longer require a price profile.


# [0.1.18.1] - 2026-04-13

## Added
- Electricity consumption calculation of geothermal assets, using the defined COP. 
- Geothermal electricity asset that can be connected to the electricity grid.

## Changed
- xxx

## Fixed
- ProfileConstraints: Use already available function to get profile quantity and unit


# [0.1.18] - 2026-03-12

## Added
- Parsing of ensemble profiles when using input profiles from csv.
- Maximum profile constraint for PV asset is considered in PV sizing
- Cater for input via esdl constraints to specify the upper limit for OPTIONAL assets in DTK
- Initial implementation of adaptable pipe DN lower limit per pipe

## Changed
- Speed-up timeseries check in from InfluxDB
- Delete solution after stage 1 in a staged workflow 

## Fixed
- xxx 


# [0.1.17] - 2026-02-25

## Added
- xxx

## Changed
- xxx

## Fixed
- DBAccesType naming convention
- eboiler KPI


# [0.1.16] - 2026-02-05

## Added
- ATES variable cost calculation utilizing a split ates charging and discharging variable.
- Rollout workflow may optionally include phasing of heat buffers for handling peak day constraints and demands
- Inclusion of maximum allowed yearly pipe placement length constraint for the rollout workflow
- Adding constraint so that all heating demands are placed at the end of the simulation
- Sizing of airco
- Heating and cooling example with input costs
- HeatSourceGas (gas boiler with 2 ports)is supported for DTK and its cost attributes are supported in Mesido
- Cost attributes of GasHeatSourceGas (gas boiler with 3 ports) are supported in Mesido
- HeatSourceElec (e-boiler with 2 ports) is supported for DTK and its cost attributes are supported in Mesido
- Cost attributes of ElecHeatSourceElec (e-boiler with 3 ports) are supported in Mesido

## Changed
- Clean up of old code and removing duplicates.
- Minimize TCO objective in the grow_workflow is now only based on capex and opex that can be influenced.
- Removed the requirement of "_ret" for the return network pipes, for ESDLversion 21.10 and later. The relation between supply and return pipes is now based on the "related" attribute in the esdl.
- Addition of cooling assests (airco and low_temperature_ates) in the grow_workflow for heating and cooling networks
- Inclusion of airco and low_temperature_ates in write_output
- New data structure for specifying database connection inputs
- Costs of available pipe classes are updated based on the asset measures and templates if they are provided.
- The charging and discharging variable for electricity storage is created without a binary variable using the convex hull description.
- Gas Boiler asset is renamed as HeatSourceGas
- Improvement: Loops over timesteps are vectorized.

## Fixed
- Bug: Write updated esdl for 2 port heat pump
- Bug: 2 port heatpump write result profiles to database 
- Bug: setting of self._pipe_heat_loss_nominals was not accounting for negative values when T_ground > carrier temperature
- Bug: heat exchanger state and capacity are updated in optimized esdl file
- Additional slicing of priceprofile is required


# [0.1.15] - 2025-11-19

## Added
- xx

## Changed
- Reduce computational effort stage 2 grow_workflow -> options["heat_loss_disconnected_pipe"] setting

## Fixed
- xx


# [0.1.14] - 2025-11-07

## Added
- Elect test for air_to_water_heat_pump_elec
- Timelimit for testing in pipeline
- Potential error checks if heating demand state is not set to enabled.
- Potential error checks if the heat exchanger capacity is set correctly.
- Generic modifier functions for consistency across assets.
- Discrete charge/discharge variable for an ATES asset.
- Checks if a timelimit is reached in the GROW workflow at each stage.
- Optimized esdl is re-usabled
- Pipe costs are updated based on the asset templates if they are provided 
- AssetStateEnums of IntEnum type to describe the state of an asset i.e disabled/enabled/optional
- A new type of potential error is added if the profile name indicated in esdl is not available in the database.
- Parsing of emission factors for specific sources not related to carriers.
- Capability of ResidualHeatSource and GeothermalHeatSource to also have profile constraints that can be read from InfluxDB
- Writing KPIs back for discounted CAPEX
- Roll out workflow setup.
- Improved error handling for asset cost information to prevent potential failures and ensure more robust processing of asset-related data.

## Changed
- Removed support of python versions 3.9 and older.
- Previously variable operational cost of air-to-water heat pump was based on  the thermal power usage. Now it is based on the electrical power usage
- TCO cost calculation objective now used the technical lifetime to determine the frequency of the re-investment costs.
- TCO cost calculation objective to now exclude heating demand costs in the grow workflow
- Hydraulic power calculation at "sink" assets is set to 0.0 if headloss calculation is turned off
- Updated pyESDL to v25.7
- Allowing 2 additional pipe sizes (instead of 1) in stage 2 compared to the result of stage 1 of the grow_workflow.
- Calculation of capex for TCO optimization KPI is changed to make it the same as in the TCO calc in the code

## Fixed
- Bug: Add 3 port heat pump to elect demand path constraint
- Error exit when priority 1 reaches time limit in grow workflow for all settings and solvers.
- Bug: Replaced one pipe with all pipes in head loss testing in test_end_scenario_sizing.py 
- Bug: Geothermal being placed when not used. General added aggregation_count=0 constraint for heat buffer, ates and goethermal when not being used.
- Bug: Ensure ATES and Geothermal max_size cannot be smaller than the single_doublet_power if placed.
- Bug: Upper limit of available pipe classes when using producer profiles
- Bug: Removed the parsing of is_disconnected pipe between stage 1 and 2 of the grow_workflow. 


# [0.1.13] - 2025-06-25

## Added
- xx

## Changed
- README update mesido install command for dev

## Fixed
- Bug: Producer profiles specified in Watts and asset state=ENABLED


# [0.1.12] - 2025-06-12

## Added
- Maximum profile contraint (specified in Watts) to some heat producers

## Changed
- xx

## Fixed
- xx


# [0.1.11] - 2025-05-21

## Added
- xx

## Changed
- Updated pyESDL to v25.5.1

## Fixed
- xx


# [0.1.10] - 2025-05-20

## Added
- Default database for gas pipe dimensions based on the ASA pipe schedule with thicknesses from the standard class
- Gas and electricity workflow has been added. Still a work in progress
- Internal energy content function added for natural gas and hydrogen
- OPEX added for gas and electricity source
- Commodity annotation for assets, to allow for easier postprocessing
- Added function to make pickle usable (exceptions) in the OMOTES back end
- More of the existing classes added to __init_ for local runs using the grow_workflow
- Generic functions for postprocessing are added.
- Generic function to adapt timeseries from hourly timesteps to user-defined timesteps by averaging.
- Error check for NaN values in profile data (csv & influxDB)
- Specify package (deepdiff used in pandapipes validation test) version number in test environment
- Reset POTENTIAL_ERRORS class instance (Singleton) in grow_workflow due to it being persistent
- Estimate grow worlfow progress status and update OMOTES progress status 

## Changed
- Updated the Financial section of the documentation to explain the annualized discounted costs calculation.
- Write output to json also saves the solver statistics.
- Updates in asset conversion from ESDL to pycml; gas and heat pipe split, generic conversion better specified.
- Adapt profiles for heating and cooling peak day separately & add test case
- For gas: Use energy content (heating value) instead of internal energy 
- Option was added to allow a bypass of the heat exchanger, possible on both sides of the heat exchanger
- Option for electricity cables to be unidirectional
- Upgraded rtctools to v 2.6.1
- Updated Casadi to 3.6.7 with gil fixes (see https://github.com/casadi/casadi/releases/tag/nightly-gil_release)
- Definition of power attribute of water-to-water heat pump is changed from electrical power to secondary heat power
- Enforce water-to-water heat pump upper bound heat capacity to conform to elect_power*cop

## Fixed
- Bugfix: gas boiler mass flow constraint units
- Bugfix: same mip gap settings for all solvers in grow_workflow.
- Bugfix: head loss test case when minimum_velocity = 0.0
- Bugs: state update of heat pump, heat buffer volume & ates charge rates update in ESDL, heat storage asset data output to influxDB  
- Bugfix: get_density + get_internal_energy updated to ensure it checks commodity type for heat instead of the carrier name
- Bug: pipe class bounds when pipe DN none results from stage 1 in the grow_workflow


# [0.1.8.5] - 2025-02-12

## Added
- xx

## Changed
- Updated Casadi to 3.6.7 with gil fixes (see https://github.com/casadi/casadi/releases/tag/nightly-gil_release)
- Upgraded rtctools to version 2.6.1

## Fixed
- Bug: pipe class bounds when pipe DN none results from stage 1 in the grow_workflow


# [0.1.8.4] - 2024-12-11

## Added
- More of the existing classes added to __init_ for local runs using the grow_workflow

## Changed
- xxx

## Fixed
- Bugs: state update of heat pump, heat buffer volume & ates charge rates update in ESDL, heat storage asset data output to influxDB   


# [0.1.8.3] - 2024-12-02

## Added
- Added function to make pickle usable (exceptions) in the OMOTES back end 

## Changed
- xx

## Fixed
- Bugfix: same mip gap settings for all solvers in grow_workflow.
- Bugfix: head loss test case when minimum_velocity = 0.0


# [0.1.8.2] - 2024-11-15

## Added
- xx

## Changed
- xx

## Fixed
- Bugfix: same mip gap settings for all solvers in grow_workflow.
- Bugfix: head loss test case when minimum_velocity = 0.0


# [0.1.8 & 0.1.8.1] - 2024-11-07

## Added
- Added MESIDO error exception class to raise applicable potential errors in a workflow & include required info for feedback in the mapeditor
- Limit the available pipe classes connetced to heat/gas demand/producers
- Add demands and sources to the topology object to have easy access to the connected pipes/cables later on
- Heating and cooling example case added (2 heating demands, 1 cold demand, hot and cold producer, WKO as seasonal storage)
- Gas physics documentation
- Gas & electricity 1st version of physics documentation
- Test case: Head loss validation with pandapipes.
- Example on ESDL file creation using pyESDL for the PoC Tutorial.
- Electrolyzer specific power curve valley location specified optionally specified in ESDL.
- Grow_workflow: Solver class created to allow the use of CPLEX as a solver for EndScenarioSizing classes. 

## Changed
- Cooling demand added to adapt_hourly_year_profile_to_day_averaged_with_hourly_peak_day (peak cooling day not used yet)
- Impact on the way EndScenarioSizing problems in MESIDO are run: The calling of the different optimization problem classes has been split from the solver classes. In EndScenarioSizing classes, the HIGHS solver is the default and the calling functions also cather for other solvers by adding the keyword "solver_class" with the respective solver class.
- Bugfix: No longer required to provide a power at the heating demands when a profile has been added.
- Bugfix: Scaling fix on ATES temperature variable when temperature modelling not used.
- Bugfix: Fix on nominals in electricity cables and gas pipes. Fix on nominals for nodes with logical links.
- Pipeline is only run when pull request is ready for review and synchronized or when opened, as well as when a pull request is merged to main.
- Speedup: Changed the way daily average profiles are created from hourly profiles to speed up the conversion.
 
## Fixed
- Bug fix: Logical links: e_boiler & gas boiler update to use energy values 
- Bug fix: Q max and nominal calculation update when reference energy value    
- Bug fix: e-boiler expected order of inports while setting nominal values
- Bug fix: setting nominals while using logical links when all values are 1.0
- Bug fix: machine error/rounding with updating lower bound values in the grow_workflow after stage 1
- documentation: heat physics tank storage
- bug fix in grow_workflow (heat networks), changed minimum velocity from 0 to default value
- addition to tests checking the minimum velocity setting in a workflow


# [0.1.7] - 2024-08-23
 
## Added
- User feedback regarding demand type to be used in heat networks 
- Functionality to connect assets with logical links 

## Changed
- Increased time limit for stage 1, priority 1
- Replaced Retry loop to connect all assets and apply the correct modifiers of the linked assets
 
## Fixed
- Error exit when stage 1, priority 1 was not successful

