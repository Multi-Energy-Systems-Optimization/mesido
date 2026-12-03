Water to Water Heat Pump
------------------------
A water-to-water heat pump uses electrical energy to transfer heat from a lower-temperature network
to a higher-temperature network. These two networks are hydraulically decoupled.


Water-to-Water Heat Pump Asset Attributes
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
The following table provides an overview of the relevant attributes for this asset, including their configuration in
the front end and their interpretation and use by the optimizer.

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
     - States if the asset is ENABLED or OPTIONAL
     - \-
     - Required
     - ENABLED:
       use the specific asset with all its specified attributes

       OPTIONAL:
       allows the optimizer to determine if the asset is required

       (if not then it will be removed from the network), else if

       the asset is required then it will be sized appropriately

   * - Basic attributes
     - Technical Lifetime
     - Operational lifetime of the asset (default=30, min=1, max 50)
     - Years
     - Optional
     - Once-off costs occur once per lifetime span
   * - Basic attributes
     - Power
     - Size of the heat pump in heat producing capacity (secondary side).

       Must be > 0.0
     - Watts
     - Required
     - If state=OPTIONAL, Power is the upper limit for sizing the asset.

       If state=ENABLED, Power is the fixed size of the asset.

   * - Basic attributes
     - COP
     - Coefficient of performance of the heat pump
     - \-
     - Required
     - The combination of the COP, realized thermal usage and variable operational cost input (EUR/Wh) value is used to calculate
     
       the variable operational cost (EUR) of the asset
   * - Ports
     - Inport and OutPort (2 of each)
     - Both the primary and secondary sides of heat pump have an InPort and OutPort

       Required port naming convention is PrimIn, PrimOut, SecIn, SecOut.

       The primary and secondary side should be connected to hydraulically

       decoupled networks.

       Each port must have a carrier assigned to it.

       Required carrier temperatures are :math:`T_{PrimIn} > T_{PrimOut}`

       & :math:`T_{SecOut} > T_{SecIn}`

       .. image:: ../images_dtk_assets/heat_pump_ports.svg
         :alt: Water-to-water heat pump primary and secondary ports and flow directions
         :width: 240px

     - \-
     - Required
     - Heat is transferred from the primary side to the secondary side of the heat pump

       (2 hydraulically decoupled networks).
   * - Cost Information
     - Investment Costs
     - CAPEX: Once-off cost linked to the size (secondary heat produced) of the asset
     - EUR/MW
     - Required
     - \-
   * - Cost Information
     - Installation Costs
     - CAPEX: Once-off cost
     - EUR
     - Required
     - \-
   * - Cost Information
     - Variable Operational Costs
     - OPEX: Cost linked to electrical power consumption over time of the asset
     - EUR/MWh
     - Required
     - \-
   * - Cost Information
     - Fixed Maintenance Costs
     - OPEX: Cost per year linked to the size (secondary heat produced)  of the asset
     - EUR/MW or EUR/MW/yr or

       EUR/kW or EUR/kW/yr
     - Optional
     - \-
   * - Cost Information
     - Fixed Operational Costs
     - OPEX: Cost per year linked to the size  (secondary heat produced)  of the asset
     - EUR/MW or EUR/MW/yr or

       EUR/kW or EUR/kW/yr
     - Optional
     - \-


Water-to-Water Heat Pump from EDR Assets
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
The Design Toolkit also provides access to predefined configurations of this asset type, with the required input
settings, including benchmark cost values, already assigned. More information on these configurations is available in
the `ESDL Energy Data Repository (EDR) <https://edr.hesi.energy/>`_.

* `HeatPump: W-W heatpump T50-dT10 <https://edr.hesi.energy/cat/Assets/%2Fedr%2FPublic%2FAssets%2FDistrict%20heating%20and%20cooling%20networks%2FW-W%20heatpump%20T50-dT10.edd>`_
* `HeatPump: W-W heatpump T70-dT10 <https://edr.hesi.energy/cat/Assets/%2Fedr%2FPublic%2FAssets%2FDistrict%20heating%20and%20cooling%20networks%2FW-W%20heatpump%20T70-dT10.edd>`_
* `HeatPump: W-W heatpump T90-dT10 <https://edr.hesi.energy/cat/Assets/%2Fedr%2FPublic%2FAssets%2FDistrict%20heating%20and%20cooling%20networks%2FW-W%20heatpump%20T90-dT10.edd>`_
* `HeatPump: W-W heatpump T70-dT30 <https://edr.hesi.energy/cat/Assets/%2Fedr%2FPublic%2FAssets%2FDistrict%20heating%20and%20cooling%20networks%2FW-W%20heatpump%20T70-dT30.edd>`_
* `HeatPump: W-W heatpump T90-dT30 <https://edr.hesi.energy/cat/Assets/%2Fedr%2FPublic%2FAssets%2FDistrict%20heating%20and%20cooling%20networks%2FW-W%20heatpump%20T90-dT30.edd>`_


Constraints
^^^^^^^^^^^
No asset-specific constraints are currently defined for the water-to-water heat pump.


Assumptions
^^^^^^^^^^^
* The primary side of the heat pump must be connected to a hydraulic network with a lower supply temperature than the secondary side. The asset-specific physics still needs to be added to the documentation, but the primary side behaves similarly to a demand asset, as described in the :ref:`heat_physics_demand` section.
* The secondary side of the heat pump must be connected to a hydraulic network with a higher supply temperature than the primary side. The asset-specific physics still needs to be added to the documentation, but the secondary side behaves similarly to a source asset, as described in the :ref:`heat_physics_source` section.
* The heat pump's coefficient of performance (COP) is assumed to be constant over time. Where
  :math:`COP = \frac{\dot{Q}_{Sec}}{P_{consumed}}` and :math:`\dot{Q}_{Prim} + \dot{P}_{consumed} = \dot{Q}_{Sec}`.
* The effect of outdoor air temperature variations on the COP is not currently taken into account.

.. TODO: Add heat pump physics. Currently primary and secondary sides are referring to physics of demand and source.

  Once heat_physics.rst is updated to include heat pump physics, this should be updated to refer to that section instead.