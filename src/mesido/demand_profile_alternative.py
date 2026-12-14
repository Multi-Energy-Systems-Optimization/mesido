from dataclasses import dataclass
from typing import Optional

from rtctools.optimization.timeseries import Timeseries


@dataclass(frozen=True)
class DemandProfileAlternative:
    """
    This class defines the properties for an insulation level/standard. The optimizer can
    select out of a list of insulation levels for each demand. There is a cost associated to
    changing a demand from its existing insulation level to another insulation level. Once the
    insulation is installed it will affect the demand profile and thus the amount of energy that is
    consumed. It will also affect the required temperature at the demand which can have an impact
    on the feasible network temperature selected. For these reasons this class consists out of the
    following variables:
    - alternative_id: Identifier for the alternative (e.g. a measure ID or a configured label)
    - demand_id: Id of the demand asset to which the insulation level can apply
    - minimum_temperature_deg: Is the minimum temperature needed at the demand in unit deg.
    - demand_scaling_factor: A scalar that is used to re-scale the demand profile to represent the
    demand at that insulation level
    - investment_cost_euro: Is the amount of cost associated with reaching this insulation level.
    - profile_id: Optional id (e.g. measure asset id) of the profile to be scaled. If None, the
    demand profile of demand_id is scaled.
    """

    alternative_id: str
    demand_id: str
    minimum_temperature_deg: float
    demand_scaling_factor: float = 1.0
    investment_cost_euro: float = 0.0
    profile_id: Optional[str] = None

    def __post_init__(self):
        if isinstance(self.demand_scaling_factor, str):
            raise TypeError(
                "demand_scaling_factor must be a number, pass a profile id via profile_id."
            )
