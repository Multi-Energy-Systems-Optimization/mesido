from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class DemandProfileAlternative:
    """
    This class defines one selectable demand profile alternative. Alternatives can represent
    insulation levels or other changes to a demand profile. The optimizer can select an
    alternative for each demand. An alternative can scale the demand's existing profile or a
    separate profile, and can specify its associated investment cost and minimum demand
    temperature. The class consists of the following variables:
    - alternative_id: Identifier for the alternative (e.g. a measure ID or a configured label)
    - demand_id: ID of the demand asset this alternative applies to
    - minimum_temperature_deg: Minimum temperature required at the demand, in degrees
    - demand_scaling_factor: Factor used to scale the selected demand profile
    - investment_cost_euro: Investment cost associated with this alternative
    - profile_id: Optional ID of a separate profile to scale. If None, the demand's own profile is
    scaled.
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
