# Copied unchanged from supplement-partner (same author, MIT license).
# Source: 2026-10_supplements-info/src/supplement_checker/engine/profile.py
# Commit: f2c8a5d8a5981bea3280004e9f15dca264f54a65
"""What the engine needs to know about a person. It stays on the phone; only these fields are sent (#17)."""
from dataclasses import dataclass, field


@dataclass
class Profile:
    age: int
    sex: str                                   # "M" or "F"
    pregnant: bool = False
    lactating: bool = False
    planning_pregnancy: bool = False           # trying within six months; warned like pregnancy, limits as for anyone else
    smoker: bool = False
    conditions: set[str] = field(default_factory=set)         # options of the onboarding screen (user_conditions)
    medicines: list[str] = field(default_factory=list)        # exact drugs: item_seq codes
    medicine_classes: list[str] = field(default_factory=list) # classes picked on the screen (user_medicine_classes)
    allergies: set[str] = field(default_factory=set)          # options of the screen (user_allergy_options) or allergen names
    concerns: list[str] = field(default_factory=list)         # names used in knowledge/concerns.csv

    @property
    def stages(self) -> set[str]:
        """Life stages for upper limits: "pregnant" and/or "lactating"; empty for everyone else."""
        return {s for s, on in (("pregnant", self.pregnant), ("lactating", self.lactating)) if on}

    def describe(self) -> dict:
        return {"age": self.age, "sex": self.sex, "stages": sorted(self.stages)}
