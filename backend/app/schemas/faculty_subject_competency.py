"""API contracts for faculty competence ratings by subject component."""

from typing import Annotated, List, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


CompetencyComponent = Literal["L", "T", "P"]


def _validate_competency_rating(value: float) -> float:
    if value not in (0.0, 0.7, 1.0):
        raise ValueError("Rating must be 0.0, 0.7, or 1.0")
    return value


CompetencyRating = Annotated[
    float,
    AfterValidator(_validate_competency_rating),
    Field(json_schema_extra={"enum": [0.0, 0.7, 1.0]}),
]


class FacultySubjectCompetencyInput(BaseModel):
    subject_id: int = Field(gt=0)
    component: CompetencyComponent
    rating: CompetencyRating


class FacultySubjectCompetencyPatch(BaseModel):
    """Upsert the listed keys; omitted keys retain their existing ratings."""

    items: List[FacultySubjectCompetencyInput] = Field(min_length=1, max_length=300)

    @model_validator(mode="after")
    def unique_keys(self):
        keys = [(item.subject_id, item.component) for item in self.items]
        if len(keys) != len(set(keys)):
            raise ValueError("Each subject and component pair may appear only once per request")
        return self


class FacultySubjectCompetencyResponse(BaseModel):
    subject_id: int
    component: CompetencyComponent
    rating: CompetencyRating

    model_config = ConfigDict(from_attributes=True)


class FacultySubjectCompetencyCollection(BaseModel):
    faculty_id: int
    items: List[FacultySubjectCompetencyResponse]
