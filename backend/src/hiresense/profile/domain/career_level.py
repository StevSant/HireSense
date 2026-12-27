from enum import Enum


class CareerLevel(str, Enum):
    """The level the candidate says they are applying at.

    Values match the ingestion seniority labels, so scoring reads a declared
    level the same way it reads one inferred from CV text.
    """

    INTERN = "intern"
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
