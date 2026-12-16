DTK Workflows
=============

This page describes the Design Toolkit optimization workflows supported by MESIDO:

* :ref:`draft_design_quickscan_validation-section`
* :ref:`draft_design_optimization-section`
* :ref:`draft_design_optimization_eac-section`
* :ref:`draft_design_quickscan_validation_gurobi-section`
* :ref:`draft_design_optimization_gurobi-section`
* :ref:`draft_design_optimization_eac_gurobi-section`


To run a workflow, open Omotes from the ESDL MapEditor and select it from the workflow selection menu.
The figures below show these steps.

.. _image_omotes_workflow_access:
.. figure:: ../images/omotes_workflow_access.png
    :figwidth: 5in
    :align: center

    Accessing Omotes.

.. _image_omotes_workflows:
.. figure:: ../images/omotes_workflows.png
    :figwidth: 3in
    :align: center

    Available workflows.


The individual workflows are described in the sections below.

.. _draft_design_quickscan_validation-section:

Draft Design - Quickscan Validation
-----------------------------------

The "Draft Design - Quickscan Validation" workflow uses the open-source `HiGHS <https://highs.dev/>`__ solver to
optimize a district heating network with the
:ref:`EndScenarioSizingNoHeatLosses <end_scenario_sizing_no_heat_loss-section>` workflow. For details
of the workflow and its assumptions, see :ref:`Generic Workflows <chp_workflows>`; cost assumptions
are described in :ref:`regular-cost-section`.


.. _draft_design_optimization-section:

Draft Design - Optimization
-----------------------------------

The "Draft Design - Optimization" workflow uses the open-source `HiGHS <https://highs.dev/>`__ solver to optimize
a district heating network with the :ref:`EndScenarioSizing <end_scenario_sizing-section>` workflow.
For details of the workflow and its assumptions, see :ref:`Generic Workflows <chp_workflows>`; cost
assumptions are described in :ref:`regular-cost-section`.


.. _draft_design_optimization_eac-section:

Draft Design - Optimization - EAC
-----------------------------------

The "Draft Design - Optimization - EAC" workflow uses the open-source `HiGHS <https://highs.dev/>`__
solver to optimize a district heating network with the
:ref:`EndScenarioSizingDiscounted <end_scenario_sizing_discounted-section>` workflow. It expresses
both operating and capital costs as Equivalent Annual Costs (EAC). For details of the workflow and
its assumptions, see :ref:`Generic Workflows <chp_workflows>`; cost assumptions are described in
:ref:`discounted-cost-section`.


.. _draft_design_quickscan_validation_gurobi-section:

Draft Design - Quickscan Validation - Gurobi
--------------------------------------------

The "Draft Design - Quickscan Validation - Gurobi" workflow uses
`Gurobi Optimizer <https://www.gurobi.com/>`_ with the same formulation as
:ref:`Draft Design - Quickscan Validation <draft_design_quickscan_validation-section>`. It is
intended for very large networks where the HiGHS option takes too long to converge, subject to
Gurobi license availability. For details of the workflow and its assumptions, see
:ref:`Generic Workflows <chp_workflows>`; cost assumptions are described in
:ref:`regular-cost-section`.


.. _draft_design_optimization_gurobi-section:

Draft Design - Optimization - Gurobi
--------------------------------------------

The "Draft Design - Optimization - Gurobi" workflow uses
`Gurobi Optimizer <https://www.gurobi.com/>`_ with the same formulation as
:ref:`Draft Design - Optimization <draft_design_optimization-section>`. It is intended for very
large networks where the HiGHS option takes too long to converge, subject to Gurobi license
availability. For details of the workflow and its assumptions, see
:ref:`Generic Workflows <chp_workflows>`; cost assumptions are described in
:ref:`regular-cost-section`.


.. _draft_design_optimization_eac_gurobi-section:

Draft Design - Optimization - EAC - Gurobi
--------------------------------------------------

The "Draft Design - Optimization - EAC - Gurobi" workflow uses
`Gurobi Optimizer <https://www.gurobi.com/>`_ with the same formulation as
:ref:`Draft Design - Optimization - EAC <draft_design_optimization_eac-section>`. It is intended for
very large networks where the HiGHS-based EAC option takes too long to converge, subject to Gurobi
license availability. For details of the workflow and its assumptions, see
:ref:`Generic Workflows <chp_workflows>`; cost assumptions are described in
:ref:`discounted-cost-section`.
