"""API contracts for faculty competence ratings by subject component."""

from typing import List, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


CompetencyComponent = Literal["L", "T", "P"]
CompetencyRating = Literal[0.0, 0.7, 1.0]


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
