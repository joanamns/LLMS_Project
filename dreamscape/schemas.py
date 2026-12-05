from typing import Literal
from pydantic import BaseModel, Field, model_validator


class DreamFeatures(BaseModel):
    characters: list[str] = Field(default_factory=list)
    settings: list[str] = Field(default_factory=list)
    objects: list[str] = Field(default_factory=list)
    elements: list[str] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)
    sequence: list[str] = Field(default_factory=list)
    reported_emotions: list[str] = Field(default_factory=list)
    inferred_emotions: list[str] = Field(default_factory=list, description="Explicitly labeled inferences")
    themes: list[str] = Field(default_factory=list)


class WakingFeatures(BaseModel):
    recent_events: list[str] = Field(default_factory=list)
    concerns: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    upcoming_events: list[str] = Field(default_factory=list)
    reported_emotions: list[str] = Field(default_factory=list)
    time_references: list[str] = Field(default_factory=list)
    themes: list[str] = Field(default_factory=list)


class Connection(BaseModel):
    description: str
    dream_evidence: str
    waking_evidence: str
    kind: Literal["direct_overlap", "possible_theme"]


class Investigation(BaseModel):
    dream_features: DreamFeatures
    waking_life_features: WakingFeatures
    connections: list[Connection] = Field(default_factory=list)
    journal_observations: list[str] = Field(default_factory=list)
    missing_context: list[str] = Field(default_factory=list)


class Question(BaseModel):
    question: str = Field(min_length=5, max_length=500)


class Source(BaseModel):
    source_id: str
    title: str
    author: str
    url: str
    category: Literal["scientific", "historical", "project_guidance"]
    section: str
    chunk_id: str
    text: str
    distance: float


class Hypothesis(BaseModel):
    hypothesis_id: str
    perspective: str
    explanation: str
    dream_support: list[str]
    waking_support: list[str]
    source_ids: list[str]
    assumptions: list[str]
    limitations: list[str]
    evidence_type: Literal["research-informed", "historical/theoretical", "speculative"]


class Research(BaseModel):
    hypotheses: list[Hypothesis] = Field(default_factory=list, max_length=4)
    changes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [h.hypothesis_id for h in self.hypotheses]
        if len(ids) != len(set(ids)):
            raise ValueError("Hypothesis IDs must be unique")
        return self


class Criteria(BaseModel):
    dream_consistency: float = Field(ge=0, le=1)
    personal_consistency: float = Field(ge=0, le=1)
    source_support: float = Field(ge=0, le=1)
    assumption_avoidance: float = Field(ge=0, le=1)


class CitationEvidence(BaseModel):
    source_id: str
    claim: str
    supporting_passage: str
    supports_claim: bool
    justification: str


class Assessment(BaseModel):
    hypothesis_id: str
    criteria: Criteria
    justification: str
    citation_evidence: list[CitationEvidence] = Field(default_factory=list)


class FinalInterpretation(BaseModel):
    dream_summary: str
    main_themes: list[str]
    waking_connections: list[str]
    journal_patterns: list[str]
    best_supported: str = Field(description="Two or three plain-language sentences explaining the reading using specific dream details, or why the evidence is insufficient.")
    alternatives: list[str] = Field(description="Brief explanations of other plausible readings and their limits. Use an empty list if none can be supported.")
    uncertainty: str
    reflective_question: str | None = None


class Evaluation(BaseModel):
    next_action: Literal["ASK_USER", "RESEARCH_AGAIN", "FINISH"]
    reason: str
    preferred_hypothesis_id: str | None = None
    hypothesis_evaluations: list[Assessment] = Field(default_factory=list)
    feedback_to_agent1: str | None = None
    feedback_to_agent2: str | None = None
    requested_information: str | None = None
    supporting_source_ids: list[str] = Field(default_factory=list)
    final_explanation: str | None = None
    interpretation: FinalInterpretation | None = None

    @model_validator(mode="after")
    def coherent(self):
        if self.next_action == "ASK_USER" and not self.requested_information:
            raise ValueError("ASK_USER requires requested_information")
        if self.next_action == "RESEARCH_AGAIN" and not self.feedback_to_agent2:
            raise ValueError("RESEARCH_AGAIN requires targeted feedback")
        if self.next_action == "FINISH" and not self.interpretation:
            raise ValueError("FINISH requires a structured interpretation")
        return self
