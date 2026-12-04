HeatingDemand: Substation (WOS)
-------------------------------
This asset represents a heating demand substation that consumes heat from a hydraulic network according to an assigned profile.

HeatingDemand: Substation (WOS) Asset Attributes
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
The following table provides an overview of the relevant attributes for this asset, including their configuration in the
front end and their interpretation and use by the optimizer.

.. list-table:: Asset Attributes
   :widths: 35 25 60 25 25 70
   :header-rows: 1

   * - ESDL attribute category
     - ESDL attribute
     - Definition
     - Units
     - Required/Optional
     - Optimizer use
   * - Basic attributes
     - Name
     - Asset unique name
     - \-
     - Required
     - \-
   * - Basic attributes
     - State
     - Asset is set to ENABLED, implying that it must be used as specified by the user
     - \-
     - Required
     - ENABLED:
       use the specific asset with all its specified attributes

   * - Basic attributes
     - Technical Lifetime
     - Operational lifetime of the asset (default=30, min=1, max 50)
     - Years
     - Optional
     - Once-off costs occur once per lifetime span
   * - Basic attributes
     - Power
     - Maximum capacity of the heating demand, implying that the peak heating demand of the assigned profile must be equal/smaller than this values.

       Must be > 0.0
     - Watts
     - Required
     - Upper limit of the amount of heat that can be assumed by the heating demand

   * - Ports
     - Inport and OutPort (1 of each)
     - The in port and the out port for the asset should be connected to 1 hydraulically coupled network.

       Each port must have a carrier assigned to it.

       Port naming convention required: In & Out.

       Required carrier temperatures are :math:`T_{In} > T_{Out}`
     - \-
     - Required
     - \-

   * - InPort-Profile (UI label & not an ESL attribute)
     - Profile class
     - The in port should have a yearly heating demand profile assigned
     - \-
     - Required
     - \-

   * - InPort-Profile (UI label & not an ESL attribute)
     - Value
     - This value is used as a multiplier to scale the assigned profile values
     - \-
     - Required
     - \-

   * - InPort-Profile (UI label & not an ESL attribute)
     - Profile type
     - Input
     - \-
     - Required
     - \-

   * - InPort-Profile (UI label & not an ESL attribute)
     - Quantity and unit type
     - Predefined quantity and units: use the defined quantities and units
     - \-
     - Required
     - \-

   * - InPort-Profile (UI label & not an ESL attribute)
     - Quantity and unit
     - Power in MW or kW": defining the units of the assigned profile values
     - \-
     - Required
     - \-

   * - Cost Information
     - Investment Costs
     - CAPEX: Once-off cost linked to the size of the asset
     - EUR/MW or

       EUR/kW
     - Optional
     - \-
   * - Cost Information
     - Installation Costs
     - CAPEX: Once-off cost
     - EUR
     - Optional
     - \-
   * - Cost Information
     - Fixed Maintenance Costs
     - OPEX: Cost per year linked to the size (heat consumption capacity) of the asset
     - EUR/MW or EUR/MW/yr or

       EUR/kW or EUR/kW/yr
     - Optional
     - \-


Substation from EDR Assets
^^^^^^^^^^^^^^^^^^^^^^^^^^
The Design Toolkit also provides access to predefined configurations of this asset type, with the required input
settings, including benchmark cost values, already assigned. More information on these configurations is available in
the `ESDL Energy Data Repository (EDR) <https://edr.hesi.energy/>`_.

* `HeatingDemand: Substation (WOS) <https://edr.hesi.energy/cat/Assets/%2Fedr%2FPublic%2FAssets%2FDistrict%20heating%20and%20cooling%20networks%2FSubstation%20(WOS).edd>`_

Demand Profiles
^^^^^^^^^^^^^^^
* Each heat demand must have a demand profile specified. See the
  `heating demand profile <https://dhcn-design-toolkit-documentation.readthedocs.io/en/latest/2_common_tasks/define_collective_heating_demand_cluster.html#add-the-heating-demand-profile>`_ link for instructions on how to add one.

Assumptions
^^^^^^^^^^^
* The physics described for demand assets in the :ref:`heat_physics_demand` section applies to the heating demand asset.
* This asset is never sized during the optimization.
* No heat demand curtailment is applied, so the network must meet the specified heat demand at every time step for the optimization to succeed.
