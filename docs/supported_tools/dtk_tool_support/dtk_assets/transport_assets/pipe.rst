Pipe
----
A pipe provides the hydraulic connection that transports heat between network assets.

Pipe Asset Attributes
^^^^^^^^^^^^^^^^^^^^^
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
       (if not then it will be removed from the network), else if the asset is
       required then it will be sized appropriately
   * - Basic attributes
     - Technical Lifetime
     - Operational lifetime of the asset (default=30, min=1, max 50)
     - Years
     - Optional
     - \-
   * - Basic attributes
     - Diameter
     - Nominal pipe diameter (DN)
     - mm
     - Required
     - The specified DN size is used to look up S1-Steel pipe properties (inner
       diameter and insulation specifications). These specifications are
       described in the `ESDL Energy Data Repository (EDR) <https://edr.hesi.energy/cat/Assets/%2Fedr%2FPublic%2FAssets%2FLogstor>`_.

       If the pipe state=ENABLED, then the user specified pipe diameter is used.

       If the pipe state=OPTIONAL, then the user-specified diamater sets the maximum size the
       optimizer may select; DN150 is the minimum.
   * - Basic attributes
     - Length
     - Pipe length
     - m
     - Required
     - \-
   * - Ports
     - Inport and OutPort (1 of each)
     - The in port and the out port for the asset should be connected to 1
       hydraulically coupled network.

       Each port must have a carrier assigned to it.
     - \-
     - Required
     - \-
   * - Cost Information
     - Investment Costs
     - CAPEX: Once-off cost linked to the length of the pipe
     - EUR/m
     - Optional
     - If state=ENABLED, the user-specified cost is used. If no
       investment cost is specified, the pipe cost is excluded from the TCO.

       If state=OPTIONAL, the optimizer ignores any user-specified cost and uses the
       corresponding S1-Steel cost from the `ESDL Energy Data Repository (EDR) <https://edr.hesi.energy/cat/Assets/%2Fedr%2FPublic%2FAssets%2FLogstor>`_
       for each candidate diameter.


Pipes from EDR Assets
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
The Design Toolkit also provides access to predefined configurations of this asset type, with the required input
settings, including benchmark cost values, already assigned. More information on these configurations is available in
the `ESDL Energy Data Repository (EDR) <https://edr.hesi.energy/cat/Assets/%2Fedr%2FPublic%2FAssets%2FLogstor>`_.


Constraints
^^^^^^^^^^^

No asset-specific constraints are currently defined for a pipe.

.. TODO: These constraints below will be added in the near future

.. * PipeDiameterConstraint:

.. * The selected pipe diameter must correspond to one of the available
..   Logstor EDR pipe sizes for Steel-S1-DN-XXX pipe family.
.. * For state=ENABLED, the specified DN is treated as fixed.
.. * For state=OPTIONAL, the optimizer may choose a DN between DN150 and
..   the configured maximum DN.

Assumptions
^^^^^^^^^^^
* The supply pipe must be drawn by the user. Creating the return pipe with the pipe duplicator
  automatically establishes the relation between the two pipes; otherwise, configure the relation
  manually.
* If a pipe pair set as related to the each other, pipe sizing is performed over only one of the
  pipe assets, and the other pipe is sized identically.
* Pipe length is lower-bounded at 25 m; shorter input lengths are treated as 25 m.
* Pipe heat losses include heat transfer from the pipe to the ground and between the supply and
  return pipes. Heat transfer between the pipes is modeled when the return pipe is created with the
  pipe duplicator, which marks them as a related pair assumed to be laid next to each other. 
* If the supply and return pipe are not related to each other then each pipe is considered
  independently for sizing and heat loss calculations and both pipes would require cost to be
  specified separately. Note that this does will result in an increase in the computational time
  and this setup should only be considered/used when required for a specific use case.
* The pipe asset follows the heat physics described in the :ref:`heat_physics_pipe` section.