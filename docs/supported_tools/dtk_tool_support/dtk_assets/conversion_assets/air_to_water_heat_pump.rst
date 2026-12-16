Air to Water Heat Pump
----------------------
Air-to-water heat pump is used to transfer heat from a lower temperature air source to a higher temperature water sink (i.e., the heat network) by converting electrical energy into heat.

Air-to-Water Heat Pump Asset Attributes
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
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
     - Size of the heat pump in heat producing capacity.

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
     
       the variable operational cost (EUR) of the asset.
   * - Ports
     - Inport and OutPort (1 of each)
     - Only the secondary sides of heat pump has an InPort and OutPort.

       Required port naming convention is SecIn, SecOut.

       The secondary side should be connected to hydraulically coupled network.

       Each port must have a carrier assigned to it.

       Required carrier temperatures are :math:`T_{SecOut} > T_{SecIn}`
     - \-
     - Required
     - \-
   * - Cost Information
     - Investment Costs
     - CAPEX: Once-off cost linked to the size (heat produced) of the asset
     - EUR/MW or EUR/kW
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
     - OPEX: Cost per year linked to the size (heat produced)  of the asset
     - EUR/MW or EUR/MW/yr or

       EUR/kW or EUR/kW/yr
     - Optional
     - \-
   * - Cost Information
     - Fixed Operational Costs
     - OPEX: Cost per year linked to the size  (heat produced)  of the asset
     - EUR/MW or EUR/MW/yr or

       EUR/kW or EUR/kW/yr
     - Optional
     - \-


Air-to-Water Heat Pump from EDR Assets
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
The Design Toolkit also provides access to predefined configurations of this asset type, with the required input
settings, including benchmark cost values, already assigned. More information on these configurations is available in
the `ESDL Energy Data Repository (EDR) <https://edr.hesi.energy/>`_.

* `HeatPump: A-W heatpump T50 <https://edr.hesi.energy/cat/Assets/%2Fedr%2FPublic%2FAssets%2FDistrict%20heating%20and%20cooling%20networks%2FA-W%20heatpump%20T50.edd>`_
* `HeatPump: A-W heatpump T70 <https://edr.hesi.energy/cat/Assets/%2Fedr%2FPublic%2FAssets%2FDistrict%20heating%20and%20cooling%20networks%2FA-W%20heatpump%20T70.edd>`_

Constraints
^^^^^^^^^^^
No asset-specific constraints are currently defined for the air-to-water heat pump.

Assumptions
^^^^^^^^^^^
* The primary side of the heat pump is currently not modeled.
* The secondary side of the heat pump must be connected to a hydraulic network. Its asset-specific physics still needs to be added to the documentation, but it behaves similarly to a source asset, as described in the :ref:`heat_physics_source` section.
* The heat pump's coefficient of performance (COP) is assumed to be constant over time, where :math:`COP = \frac{\dot{Q}_{Sec}}{\dot{P}_{consumed}}`.
* The effect of outdoor air temperature variations on the COP is not currently taken into account.
