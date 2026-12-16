Getting Started with Design Toolkit
-----------------------------------

This chapter introduces the basic steps for applying the Design Toolkit, using
a simplified district heating network as an example. It covers setting up and configuring the
network, running an optimization, and accessing its results.


Start Environment
^^^^^^^^^^^^^^^^^

* Open Chrome or Firefox (Edge and Internet Explorer are not supported)
* Go to: https://nwn-design-toolkit.nl
* Click red button: Start editor


.. _image_start_environment_1:
.. figure:: images_example_cases/start_environment_1.png
    :figwidth: 9in
    :align: center

    Design Toolkit start page.

* Sign in with the registered email address and password.

.. _image_start_environment_2:
.. figure:: images_example_cases/start_environment_2.png
    :figwidth: 5in
    :align: center

    Sign in to account.

On first use of the environment, set a password:

* Select "Forgot Password?"
* Enter the email address and wait for a password-reset email.
* If no email arrives within a minute, check the junk folder.


ESDL MapEditor
^^^^^^^^^^^^^^

After logging in to the Design Toolkit, the ESDL MapEditor interface appears as shown below:

.. _esdl_mapeditor:
.. figure:: images_example_cases/esdl_mapeditor.png
    :figwidth: 7in
    :align: center

    Design Toolkit user interface.

.. list-table:: DTK User Interface
   :widths: 2 20
   :header-rows: 1

   * - Number
     - Description
   * - 1
     - Controls visibility of different layers on the map: both the background and different loaded ESDLs
   * - 2
     - Provides a shortcut to access EDR assets
   * - 3
     - Move assets and delete assets
   * - 4
     - Drawing functionality
   * - 5
     - Use ESDL Dual pipe service and Validator
   * - 6
     - Access to EDR assets
   * - 7
     - Asset draw select tool


Build a Simplified Network
^^^^^^^^^^^^^^^^^^^^^^^^^^

Place Heat Demand Areas
^^^^^^^^^^^^^^^^^^^^^^^

* Draw a polygon to visually represent the area associated with the heating demand. The polygon is
  optional and does not aggregate demand automatically, but it enables KPIs to be displayed for
  assets (not only heating demand assets) placed within it.
* Place a heating demand in the polygon.
* Right-click on the area and click "Edit".
* Rename the polygon area to "Upper".
* Refresh the browser.
* Hover over the area to check the name.

Repeat these steps to draw two more polygon areas, name them “Middle” and “Lower,” and place one
heating demand asset in each area.

Left-click each heating demand and change its name in the pop-up window. Name the assets from north
to south: "Demand_1" (north), "Demand_2" (middle), and "Demand_3" (south).



.. _place_demand_areas:
.. figure:: images_example_cases/place_demand_areas.png
    :figwidth: 7in
    :align: center

    Heat demand area placement.

Place a Heat Pump
^^^^^^^^^^^^^^^^^
.. TODO: Add a link or instructions for accessing EDR assets once the DTK production environment has
   been updated so these assets are visible in the MapEditor shortcut bar at the bottom of the window. 

* Select the generic heat pump asset using the asset draw select tool. Note that generic assets have no
  predefined technical or cost input values; values for this example are entered later. Alternatively, 
  a preconfigured heat pump with technical and benchmark cost input values is available in the EDR assets.
* Place the heat pump north of "Demand_1".
* Rename the asset to “HeatPump”.

.. _place_heatpump:
.. figure:: images_example_cases/place_heatpump.png
    :figwidth: 7in
    :align: center

    Heat pump placement.

Place a Geothermal Source
^^^^^^^^^^^^^^^^^^^^^^^^^

* Select the generic geothermal source from asset draw select tool
* Place the geothermal source next to the heat pump.
* Rename the asset to “GeothermalSource”.

.. _place_geothermal_source:
.. figure:: images_example_cases/place_geothermal_source.png
    :figwidth: 7in
    :align: center

    Geothermal source placement.

Draw Pipes
^^^^^^^^^^

Select the EDR assets:

* Select the “Pipe” asset
* Select the pipe "Steel-s1-DN-400" (DN 400 denoates a nominal pipe diameter of 400 mm). Note that this pipe has benchmarks input cost values defined since it is an EDR asset.

  * Note: In the case of pipe sizing optimization (pipe state set to OPTIONAL), the selected pipe size will be the upper limit of the available pipe diameters considered.

Start drawing a pipeline:


* Click on the “OutPort” of the GeothermalSource
* Draw the pipe route by clicking intermediate points along the planned path.
* End by clicking on the “PrimIn” port of the HeatPump
* Click on the “SecOut” port of the HeatPump
* Create the route by intermediate clicks
* End by clicking on the “InPort” of the Demand_3 (the most southern heating demand).


.. _connect_pipes_1:
.. figure:: images_example_cases/connect_pipes_1.png
    :figwidth: 7in
    :align: center

    Pipe connection between Geothermal Source, Heat Pump and Heat Demand.

Steps to connect the remaining heating demands:

1. Right-click the existing pipe at a location of the foreseen pipe joint connection and select "Split and add joint"
2. Use the same method as before to select a DN400 pipe and start drawing the pipe from the "OutPort" of the joint (created in the previous step)
3. Finish drawing the pipe at the "InPort" of Demand_1

.. list-table:: Connect pipe to Heat Demand
   :widths: 33 33 33
   :align: center

   * - .. figure:: images_example_cases/connect_pipes_2.png
          :width: 100%

          Step 1
     - .. figure:: images_example_cases/connect_pipes_3.png
          :width: 100%

          Step 2
     - .. figure:: images_example_cases/connect_pipes_4.png
          :width: 100%

          Step 3

Repeat these steps to connect Demand_2 to the network.


Define Energy Carriers
^^^^^^^^^^^^^^^^^^^^^^

* Select ‘Energy carriers…’ from the Edit menu
* Select ‘HeatCommodity’ as a Carrier type
* Define a name and the supply/return temperatures
* Click on “Add”


.. _define_energy_carriers_1:
.. figure:: images_example_cases/define_energy_carriers_1.png
    :figwidth: 7in
    :align: center

    Define primary side energy carriers.


.. _define_energy_carriers_2:
.. figure:: images_example_cases/define_energy_carriers_2.png
    :figwidth: 3in
    :align: center

    Define secondary side energy carriers.


.. _define_energy_carriers_3:
.. figure:: images_example_cases/define_energy_carriers_3.png
    :figwidth: 3in
    :align: center

    The list of defined energy carriers.


Assigning the Carriers
^^^^^^^^^^^^^^^^^^^^^^

Right-click on the pipe between the Geothermal Source and the HeatPump:

* Set carrier
* Select “Primary” carrier


Right-click on the pipe between the Geothermal Source and the Demands:

* Set carrier
* Select “Secondary” carrier

Assigning a carrier changes the pipe color to indicate the carrier type.


.. _assigning_carriers_1:
.. figure:: images_example_cases/assigning_carriers_1.png
    :figwidth: 7in
    :align: center

    Assign Primary and Secondary pipes to the regarding pipes.


.. _assigning_carriers_2:
.. figure:: images_example_cases/assigning_carriers_2.png
    :figwidth: 7in
    :align: center

    Pipes with assigned carrier.


Configure Heating Demand Attributes
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

* Left-click the heating demand named Demand_1.
* Set the Power attribute to 2 MW to represent the installed capacity of this asset.
* Add the cost information. Note that this is optional for heating demand assets; see :doc:`DTK Assets <../dtk_assets/dtk_assets_index>` for details.
* Refresh the page to see the name change is applied.


.. configure_heating_demand:
.. figure:: images_example_cases/configure_heating_demand.png
    :figwidth: 7in
    :align: center

    Demand_1 configurations.

Set the power capacity of each heating demand as listed in the table below. Use the same cost
information for all three demands.

.. list-table:: Heating Demand Power Attributes
   :widths: 2 2
   :header-rows: 1

   * - Asset Name
     - Power [MW]
   * - Demand_1
     - 2
   * - Demand_2
     - 3
   * - Demand_3
     - 2


Configure Heating Demand Profiles
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

* Right-click on the Demand_1
* From the pop-up window slick on “Set profile of InPort: In”
* Enter the profile values shown in the figure below


.. configure_heating_demand_profile:
.. figure:: images_example_cases/configure_heating_demand_profile.png
    :figwidth: 7in
    :align: center

    Demand_1 profile configurations.

Use the information in the table below to configure the remaining heating demands.

.. list-table:: Heating Demand Profiles
   :widths: 2 2 2 5
   :header-rows: 1

   * - Asset Name
     - Multiplier
     - Unit
     - Profile Name
   * - Demand_1
     - 1.5
     - MW
     - SpaceHeat_and_HotWater_PowerProfile_2000_2010
   * - Demand_2
     - 2
     - MW
     - SpaceHeat_and_HotWater_PowerProfile_2000_2010
   * - Demand_3
     - 1.5
     - MW
     - SpaceHeat_and_HotWater_PowerProfile_2000_2010

Configure the Heat Pump Asset
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

All assets can have two states (excluding the Heat Demand assets) as shown below:

.. |asset_icon_heatpump_enabled| image:: images_example_cases/asset_icon_heatpump_enabled.png
   :width: 24px

.. |asset_icon_heatpump_optional| image:: images_example_cases/asset_icon_heatpump_optional.png
   :width: 24px


.. _possible-asset-states:

.. list-table:: Possible asset states
   :widths: 2 1 20
   :header-rows: 1

   * - State
     - Asset Icon
     - Description
   * - ENABLED (default)
     - |asset_icon_heatpump_enabled|
     - Asset will be placed and not sized
   * - OPTIONAL
     - |asset_icon_heatpump_optional|
     - Asset will be sized by optimization


.. _configure_heat_pump_1:
.. figure:: images_example_cases/configure_heat_pump_1.png
    :figwidth: 7in
    :align: center

    State attribute configuration.

    
Note that "DISABLED" state is not supported by DTK currently.


* Click on the HeatPump asset
* Configure the asset attributes in the pop-up window as shown in the figure:

   * Power : 50 MW
   * COP: 4

* In Basic Attributes, set State to “OPTIONAL”.
* Use the “Change or add costs” button to configure cost attributes.


.. configure_heat_pump_2:
.. figure:: images_example_cases/configure_heat_pump_2.png
    :figwidth: 7in
    :align: center

    Heat Pump configuration.


Configure the Geothermal Source
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

* Click on the GeothermalSource asset
* Configure the asset attributes in the pop-up window (as shown in the figure):

  * Power : 12 MW

* In Basic Attributes, set State to “OPTIONAL”.
* Use the “Change or add costs” button to configure cost attributes.

.. configure_geothermal_source:
.. figure:: images_example_cases/configure_geothermal_source.png
    :figwidth: 7in
    :align: center

    Geothermal Source configuration.


Complete the Network Connections
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Up to this point only the supply network pipes have been drawn, connected and configured (carrier assignment). In the next steps, the return pipes will be added to complete the network connections.

* Rename the layer to “District_supply_only” and save it.
* Use “ESDL Dual Pipe Services" to add the return pipes to the network.

.. complete_network_connections_1:
.. figure:: images_example_cases/complete_network_connections_1.png
    :figwidth: 7in
    :align: center

    Complete network only with supply pipes.

After completing the network creation and setup the final steps involve validating the network and saving the ESDL file locally (for future use or backup purposes).


* Use "ESDL Validator" -> "Optimizer validation schema". After using this service there should be no validation errors which implies that the network configuration is correct and ready for optimization.
* Rename the new layer to “District” and save it.
* One can remove all other layers except “District”.

.. complete_network_connections_2:
.. figure:: images_example_cases/complete_network_connections_2.png
    :figwidth: 7in
    :align: center

    Complete network.


Case Optimization
^^^^^^^^^^^^^^^^^

To run the optimization:

* In the “Services” tab, open “External ESDL Services..” and select “Omotes”.
* Set the optimization name to “District_opt”.
* Select “Draft Design - Optimization” and start the run.

.. optimize_1:
.. figure:: images_example_cases/optimize_1.png
    :figwidth: 7in
    :align: center

    Run the optimization.

.. optimize_2:
.. figure:: images_example_cases/optimize_2.png
    :figwidth: 7in
    :align: center

    Run the optimization.

Load the Results
^^^^^^^^^^^^^^^^

.. load_results:
.. figure:: images_example_cases/load_results.png
    :figwidth: 7in
    :align: center

    Load the results.

.. list-table:: Loading the results from the optimization
   :widths: 1 20
   :header-rows: 1

   * - Number
     - Description
   * - 1
     - Optimization status is "SUCCEEDED". One can remove the “District” layer and load the results in “District_opt”.
   * - 2
     - Area legend shows KPIs related to demand areas (due to the usage of the polygon areas).
   * - 3
     - Access to the KPI Dashboard
   * - 4
     - Actions available for a completed optimization run. 

.. |load_results_icons_1_source| image:: images_example_cases/load_results_icons_1.png
   :width: 24px

.. |load_results_icons_2_source| image:: images_example_cases/load_results_icons_2.png
   :width: 24px

.. |load_results_icons_3_source| image:: images_example_cases/load_results_icons_3.png
   :width: 24px

.. |load_results_icons_4_source| image:: images_example_cases/load_results_icons_4.png
   :width: 24px

.. |load_results_icons_5_source| image:: images_example_cases/load_results_icons_5.png
   :width: 24px

.. |load_results_icons_6_source| image:: images_example_cases/load_results_icons_6.png
   :width: 24px


.. list-table:: Actions available for a completed optimization run
   :header-rows: 1

   * - Icon
     - Description of the action
   * - |load_results_icons_1_source|
     - Load result (ESDL i.e. Stad_opt, and the associated data)
   * - |load_results_icons_2_source|
     - View Omotes run details (i.e. logger output, warning, error…)
   * - |load_results_icons_3_source|
     - Edit Omotes run
   * - |load_results_icons_4_source|
     - Download the resulting time-series profiles for all assets (e.g., power, velocity, and flow rate) in ``.xlsx`` format.
   * - |load_results_icons_5_source|
     - Load the input ESDL (i.e. Stad)
   * - |load_results_icons_6_source|
     - Delete the optimization result from data base


Results – KPI Dashboard
^^^^^^^^^^^^^^^^^^^^^^^

The KPI Dashboard summarizes key performance indicators for the optimization results. For additional
KPI views and more advanced functionality, see the following ESDL Analytics section.

To view the KPI Dashboard:

* In the "View" tab, select "KPI Dashboard".

Dashboard will be opened in a new tab to display:

* "High level cost breakdown [EUR] (yearly averaged)"
* "High level cost breakdown [EUR] (30.0 year period)"
* "Overall cost breakdown [EUR] (yearly averaged)"
* "Overall cost breakdown [EUR] (30.0 year period)"
* "CAPEX breakdown [EUR] (30.0 year period)"
* "OPEX breakdown [EUR] (yearly averaged)"
* "OPEX breakdown [EUR] (30.0 year period)"
* "<Area Name>: Asset cost breakdown [EUR]"

.. kpi_dashboard_1:
.. figure:: images_example_cases/kpi_dashboard_1.png
    :figwidth: 7in
    :align: center

    Load the KPI Dashboard.


Results – ESDL Analytics
^^^^^^^^^^^^^^^^^^^^^^^^

ESDL Analytics provides advanced tools to analyze and visualize the optimization results in detail in addition to KPI results.

To view the ESDL Analytics:

* In the "View" tab, select "ESDL Analytics".

To view a desired profile or a value:

* Step 1: Click on "Delete dataset" to remove preloaded datasets
* Step 2: Click on "Add dataset" to add a new dataset
* Step 3: Select the dataset from the list
* Step 4: Configure the options to view the desired profile or value

.. esdl_analytics_1:
.. figure:: images_example_cases/esdl_analytics_1.png
    :figwidth: 7in
    :align: center

    Load the ESDL Analytics.
