import re

from . import prompts
from .runtime import AgentRuntime, ExecutionError, gemini_factory, redact_text, safe_error
from .schemas import Evaluation, Investigation, Question, Research
from .tools import ToolContext, citation_check, score


def data(model):
    return model.model_dump() if model is not None else None


def plain_markdown(text):
    """Keep untrusted field values as text inside the Markdown we structure."""
    return re.sub(r"([\\`*_{}\[\]<>()#+.!|~:-])", r"\\\1", " ".join(redact_text(text).split()))


def render_final(evaluation, include_journal_patterns=False):
    i = evaluation.interpretation
    sections = [("Best-supported interpretation", i.best_supported),
                ("Dream summary", i.dream_summary), ("Main themes", i.main_themes),
                ("Possible waking-life connections", i.waking_connections)]
    if include_journal_patterns:
        sections.append(("Recurring journal patterns", i.journal_patterns))
    sections.extend([("Alternative interpretations", i.alternatives), ("Uncertainty and limitations", i.uncertainty)])
    if i.reflective_question:
        sections.append(("For your own reflection", i.reflective_question))
    rendered = []
    for title, content in sections:
        text = (plain_markdown(content) if isinstance(content, str) else
                "\n".join(f"- {plain_markdown(item)}" for item in content if item.strip()))
        if text:
            rendered.append(f"### {title}\n{text}")
    if not evaluation.supporting_source_ids:
        rendered.append("### Research support\nThe investigation found no research sources that adequately supported its interpretations.")
    return "\n\n".join(rendered)


def evidence_problems(evaluation, research, sources):
    """ID and passage checks supplement, not replace, the LLM's semantic assessment."""
    hypotheses = {h.hypothesis_id: h for h in research.hypotheses}
    by_id = {}
    for s in sources:
        by_id.setdefault(s.source_id, []).append(s)
    ids = evaluation.supporting_source_ids + [s for h in research.hypotheses for s in h.source_ids]
    ids += [c.source_id for a in evaluation.hypothesis_evaluations for c in a.citation_evidence]
    issues = []
    invalid = citation_check(ids, sources)["invalid"]
    if invalid:
        issues.append("Unknown retrieved citation IDs: " + ", ".join(invalid))
    if evaluation.preferred_hypothesis_id and evaluation.preferred_hypothesis_id not in hypotheses:
        issues.append("Preferred hypothesis does not exist")
    assessments = {a.hypothesis_id: a for a in evaluation.hypothesis_evaluations}
    if len(assessments) != len(evaluation.hypothesis_evaluations) or set(assessments) != set(hypotheses):
        issues.append("Evaluator must assess each hypothesis exactly once")
    supported = set()
    for a in evaluation.hypothesis_evaluations:
        for c in a.citation_evidence:
            passages = by_id.get(c.source_id, [])
            if c.supports_claim:
                if not c.supporting_passage.strip() or not any(c.supporting_passage in s.text for s in passages):
                    issues.append("Supporting passage is absent from retrieved text: " + c.source_id)
                else:
                    supported.add(c.source_id)
        h = hypotheses.get(a.hypothesis_id)
        if h and h.evidence_type == "research-informed":
            valid = [c for c in a.citation_evidence if c.supports_claim and c.source_id in h.source_ids
                     and any(s.category == "scientific" for s in by_id.get(c.source_id, []))]
            if not valid:
                issues.append("Research-informed hypothesis lacks reviewed scientific support: " + h.hypothesis_id)
    for sid in evaluation.supporting_source_ids:
        if sid not in supported:
            issues.append("Final source lacks a supporting passage assessment: " + sid)
    return issues


class Agents:
    def __init__(self, settings, journals, kb, factory=gemini_factory):
        self.settings, self.journals, self.kb, self.factory = settings, journals, kb, factory

    def execute(self, name, state, action):
        if state.error:
            return {}
        if state.iteration_count >= self.settings.max_iterations:
            return {"error": "Configured graph iteration limit reached.", "execution_status": "error", "next_action": "FINISH"}
        runtime = AgentRuntime(name, state, self.settings, self.factory)
        try:
            update = action(runtime)
        except Exception as exc:
            update = {"error": safe_error(exc), "execution_status": "error", "next_action": "FINISH"}
        update = {**update, **runtime.updates(), "iteration_count": state.iteration_count + 1}
        update["agent_trace"].append({"event": "partial_update", "agent": name,
                                     "updated_fields": [k for k in update if k not in ("messages", "agent_trace")],
                                     "iteration": update["iteration_count"], "error": update.get("error")})
        return update

    def investigator(self, state):
        def act(runtime):
            ctx = ToolContext(state, self.journals, self.kb)
            result = runtime.run(Investigation, prompts.INVESTIGATOR,
                                 {"dream": state.dream_text, "daily_context": state.daily_life_context,
                                  "reported_mood": state.reported_mood, "dream_emotions": state.dream_emotions,
                                  "permission": state.journal_access_allowed, "previous_investigation": data(state.investigation),
                                  "feedback_to_agent1": state.feedback_to_agent1,
                                  "answers": state.clarification_answers}, tools=ctx.investigator(),
                                 tool_phase=state.journal_access_allowed)
            # Reject unsupported quote anchors; context can include journal findings and clarification.
            dream = state.dream_text.casefold()
            waking = " ".join([state.daily_life_context, state.reported_mood, *state.clarification_answers,
                               *[r["text"] for rows in ctx.matches.values() for r in rows]]).casefold()
            result.connections = [c for c in result.connections if c.dream_evidence.strip()
                                  and c.waking_evidence.strip() and c.dream_evidence.casefold() in dream
                                  and c.waking_evidence.casefold() in waking]
            return {"investigation": result, "journal_matches": ctx.matches, "recurring_patterns": ctx.patterns,
                    "execution_status": "running"}
        return self.execute("Investigator", state, act)

    def researcher(self, state):
        def act(runtime):
            ctx = ToolContext(state, self.journals, self.kb)
            result = runtime.run(Research, prompts.RESEARCHER,
                                 {"investigation": data(state.investigation), "patterns": state.recurring_patterns,
                                  "previous_research": data(state.research), "previous_sources": [s.model_dump() for s in state.retrieved_sources],
                                  "feedback_to_agent2": state.feedback_to_agent2}, ctx.researcher(), True, "retrieve_dream_research")
            if not ctx.retrieval_performed:
                raise ExecutionError("Research retrieval failed; build or repair the local Chroma index.")
            revision = state.research is not None
            automatic_revision = revision and state.next_action == "RESEARCH_AGAIN"
            if automatic_revision and [h.model_dump() for h in result.hypotheses] == [h.model_dump() for h in state.research.hypotheses]:
                raise ExecutionError("Research revision returned unchanged hypotheses; stopped instead of claiming a revision occurred.")
            return {"research": result, "retrieved_sources": list(ctx.sources.values()), "research_queries": ctx.queries,
                    "research_revision_count": state.research_revision_count + int(automatic_revision),
                    "revisions": [{"feedback": state.feedback_to_agent2, "changes": result.changes,
                                   "before": data(state.research), "after": result.model_dump()}] if revision else []}
        return self.execute("Researcher", state, act)

    def evaluator(self, state):
        def act(runtime):
            ctx = ToolContext(state, self.journals, self.kb)
            citation_result = citation_check([sid for h in state.research.hypotheses for sid in h.source_ids], state.retrieved_sources)
            result = runtime.run(Evaluation, prompts.EVALUATOR,
                                 {"dream": state.dream_text, "daily_context": state.daily_life_context,
                                  "clarification_answers": state.clarification_answers, "investigation": data(state.investigation),
                                  "research": data(state.research), "sources": [s.model_dump() for s in state.retrieved_sources],
                                  "citation_validation": citation_result, "prior_decisions": state.revisions[-3:],
                                  "clarifications_remaining": max(0, self.settings.max_clarifications - state.clarification_count),
                                  "revisions_remaining": max(0, self.settings.max_revisions - state.research_revision_count)},
                                 ctx.evaluator(), True)
            problems = evidence_problems(result, state.research, state.retrieved_sources)
            scores = {a.hypothesis_id: score(a.criteria.model_dump()) for a in result.hypothesis_evaluations}
            runtime.trace.append({"event": "deterministic_validation", "citations": citation_result,
                                  "problems": problems, "heuristic_scores_not_probabilities": scores})
            action = "RESEARCH_AGAIN" if problems else result.next_action
            feedback = "; ".join(problems) if problems else result.feedback_to_agent2
            limit = ((action == "RESEARCH_AGAIN" and state.research_revision_count >= self.settings.max_revisions)
                     or (action == "ASK_USER" and state.clarification_count >= self.settings.max_clarifications)
                     or (action != "FINISH" and state.iteration_count + 1 >= self.settings.max_iterations))
            if limit:
                final = ("The configured analysis limit was reached. No adequately reviewed interpretation is available. "
                         "Dream interpretation remains uncertain.")
                action = "FINISH"
            else:
                has_patterns = state.journal_access_allowed and any(
                    pattern["count"] > 1 for pattern in state.recurring_patterns.get("patterns", [])
                )
                final = render_final(result, include_journal_patterns=has_patterns) if action == "FINISH" else None
            runtime.trace.append({"event": "route", "agent": "Evaluator", "model_action": result.next_action,
                                  "effective_action": action, "limit_reached": limit, "reason": feedback or result.reason})
            return {"evaluation": result, "next_action": action, "final_explanation": final,
                    "feedback_to_agent1": result.feedback_to_agent1, "feedback_to_agent2": feedback,
                    "revisions": [{"decision": result.model_dump(), "effective_action": action, "scores": scores}]}
        return self.execute("Evaluator", state, act)

    def question(self, state):
        def act(runtime):
            question = runtime.run(Question, prompts.INVESTIGATOR,
                                   {"task": "Formulate one focused clarification question", "dream": state.dream_text,
                                    "requested_information": state.evaluation.requested_information,
                                    "feedback_to_agent1": state.feedback_to_agent1, "investigation": data(state.investigation)})
            return {"follow_up_question": question.question, "execution_status": "waiting"}
        return self.execute("Investigator", state, act)
