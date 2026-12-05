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


class DreamElementInsight(BaseModel):
    element: str = Field(min_length=1, max_length=80, description="A short name for a meaningful dream detail or event.")
    dream_detail: str = Field(min_length=1, max_length=240, description="A brief, verbatim excerpt from the original dream.")
    possible_meaning: str = Field(min_length=1, max_length=280, description="One tentative sentence about what this detail could express in this dream.")
    why_it_fits: str = Field(min_length=1, max_length=280, description="How this detail relates to another event, feeling or the central reading. Avoid repeating the meaning.")


class AlternativeReading(BaseModel):
    hypothesis_id: str = Field(min_length=1, max_length=64, description="ID of a distinct, assessed nonpreferred hypothesis from the current research.")
    dream_detail: str = Field(min_length=1, max_length=240, description="A brief, verbatim dream excerpt supporting this hypothesis.")
    reading: str = Field(min_length=1, max_length=320, description="State and explain this hypothesis using its dream evidence.")
    distinction: str = Field(min_length=1, max_length=280, description="Why this reading differs or is less supported, or what evidence would distinguish it.")


class ResearchConnection(BaseModel):
    source_id: str = Field(min_length=1, max_length=64, description="Reviewed source ID with affirmative citation evidence for the preferred hypothesis.")
    reviewed_claim: str = Field(min_length=1, max_length=400, description="Copy the exact claim from that existing affirmative CitationEvidence record.")
    personal_application: str = Field(min_length=1, max_length=280, description="A tentative application of the reviewed observation to this dream. Do not add a research claim.")
    limitation: str = Field(min_length=1, max_length=220, description="What this source cannot tell us about this person's dream.")


class FinalInterpretation(BaseModel):
    dream_anchor: str = Field(default="", description="A brief verbatim quote of the specific dream moment this reading explains. Never a generic symbol label.")
    personal_anchor: str | None = Field(default=None, description="A brief verbatim quote from the supplied waking context, feelings, mood or clarification that supports the connection. Null if none supports it.")
    why_this_fits: str = Field(default="", description="A public explanation, at most 35 words, of HOW the quoted dream moment and personal context support the tentative meaning. Explain the connection beyond restating facts; complement best_supported without repeating it. Not hidden reasoning or a paper summary.")
    reading_status: Literal["tentative", "insufficient_support"] = Field(default="tentative", description="Use insufficient_support when no useful personal interpretation can be supported. Do not invent a meaning to fill the schema.")
    dream_summary: str
    main_themes: list[str]
    waking_connections: list[str]
    journal_patterns: list[str]
    best_supported: str = Field(description="A personal reflection addressed to 'you': 2–3 sentences, at most 80 words. Explain a tentative meaning in your own words using concrete dream details and supplied feelings or context. Put the brief evidence connection in why_this_fits, without duplicating the reflection. No paper summaries, source IDs or theory introductions. If context is missing, do not invent it.")
    alternatives: list[str] = Field(description="Legacy list. Leave empty whenever you use alternative_readings or any other expanded section; otherwise brief explanations of other plausible readings and their limits, or an empty list if none can be supported.")
    uncertainty: str = Field(description="One short sentence about the specific uncertainty in this reading; avoid a generic disclaimer paragraph.")
    reflective_question: str | None = Field(default=None, description="One gentle, optional question tied to this person's dream and context; never ask for context already supplied or declined.")
    reflection_title: str | None = Field(default=None, max_length=80, description="Optional short title specific to the dream's central experience. Avoid definitive or mystical claims.")
    reflection_subtitle: str | None = Field(default=None, max_length=150, description="Optional one-line theme, when it adds to the title.")
    dream_element_insights: list[DreamElementInsight] = Field(default_factory=list, max_length=4, description="Select the dream elements that together explain the central reading. Omit when detail is insufficient.")
    emotional_insight: str | None = Field(default=None, max_length=480, description="Explain how actually reported dream feelings relate to specific events or complicate the reading. Null if feelings are missing.")
    alternative_readings: list[AlternativeReading] = Field(default_factory=list, max_length=2, description="Distinct, currently assessed alternatives with grounded dream details. Omit unsupported alternatives.")
    research_connections: list[ResearchConnection] = Field(default_factory=list, max_length=2, description="Personal applications of existing reviewed evidence. Source claims and metadata come from the accepted citations.")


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
