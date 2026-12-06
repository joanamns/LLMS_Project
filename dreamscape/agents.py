from . import prompts
from .presentation import build_reflection, plain_markdown
from .runtime import AgentRuntime, ExecutionError, gemini_factory, safe_error
from .schemas import Evaluation, FinalInterpretation, Investigation, Question, Research
from .reflection import (keep_core, open_reflection, personal_inputs, reflection_problems, reviewed_alternatives,
                         reviewed_citations, rewrite_guidance, salvage, sparse_reasons, sparse_reflection, sparse_request, still_sparse,
                         tidy)
from .tools import ToolContext, citation_check, score


def data(model):
    return model.model_dump() if model is not None else None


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
                hypothesis = hypotheses.get(a.hypothesis_id)
                if not hypothesis or c.source_id not in hypothesis.source_ids:
                    issues.append("Evidence does not belong to the assessed hypothesis: " + a.hypothesis_id)
                if not c.claim.strip() or not c.justification.strip():
                    issues.append("Citation needs a claim and justification: " + c.source_id)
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
                                 tool_phase=state.journal_access_allowed,
                                 operation="investigator_analysis", tool_operation="investigator_journal_tools")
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
            revision = state.research is not None
            automatic_revision = revision and state.next_action == "RESEARCH_AGAIN"
            result = runtime.run(Research, prompts.RESEARCHER,
                                 {"investigation": data(state.investigation), "patterns": state.recurring_patterns,
                                  "previous_research": data(state.research), "previous_sources": [s.model_dump() for s in state.retrieved_sources],
                                  "feedback_to_agent2": state.feedback_to_agent2}, ctx.researcher(), True, "retrieve_dream_research",
                                 operation="research_revision_hypotheses" if automatic_revision else "research_hypotheses",
                                 tool_operation="research_revision_tools" if automatic_revision else "research_tools")
            if not ctx.retrieval_performed:
                raise ExecutionError("Research retrieval failed; build or repair the local Chroma index.")
            if automatic_revision and [h.model_dump() for h in result.hypotheses] == [h.model_dump() for h in state.research.hypotheses]:
                runtime.record_check(Research, "research_revision", False)
                raise ExecutionError("Research revision returned unchanged hypotheses; stopped instead of claiming a revision occurred.")
            if automatic_revision:
                runtime.record_check(Research, "research_revision", True)
            return {"research": result, "retrieved_sources": list(ctx.sources.values()), "research_queries": ctx.queries,
                    "research_revision_count": state.research_revision_count + int(automatic_revision),
                    "revisions": [{"feedback": state.feedback_to_agent2, "changes": result.changes,
                                   "before": data(state.research), "after": result.model_dump(),
                                   "changed_hypotheses": [h.hypothesis_id for h in result.hypotheses
                                       if h.model_dump() not in [previous.model_dump() for previous in state.research.hypotheses]],
                                   "removed_hypotheses": sorted({h.hypothesis_id for h in state.research.hypotheses}
                                                                - {h.hypothesis_id for h in result.hypotheses})}] if revision else []}
        return self.execute("Researcher", state, act)

    def evaluator(self, state):
        def act(runtime):
            ctx = ToolContext(state, self.journals, self.kb)
            citation_result = citation_check([sid for h in state.research.hypotheses for sid in h.source_ids], state.retrieved_sources)
            result = runtime.run(Evaluation, prompts.EVALUATOR,
                                 {"dream": state.dream_text, "daily_context": state.daily_life_context,
                                  "dream_emotions": state.dream_emotions, "reported_mood": state.reported_mood,
                                  "clarification_answers": state.clarification_answers, "investigation": data(state.investigation),
                                  "research": data(state.research), "sources": [s.model_dump() for s in state.retrieved_sources],
                                  "citation_validation": citation_result, "prior_decisions": state.revisions[-3:],
                                  "requests_remaining": self.settings.max_requests - state.model_calls,
                                  "clarifications_remaining": max(0, self.settings.max_clarifications - state.clarification_count),
                                  "revisions_remaining": max(0, self.settings.max_revisions - state.research_revision_count)},
                                 ctx.evaluator(), True, operation="structured_evaluation", tool_operation="evaluator_tools")
            problems = evidence_problems(result, state.research, state.retrieved_sources)
            runtime.record_check(Evaluation, "evidence", not problems)
            scores = {a.hypothesis_id: score(a.criteria.model_dump()) for a in result.hypothesis_evaluations}
            runtime.trace.append({"event": "deterministic_validation", "citations": citation_result,
                                  "problems": problems, "heuristic_scores_not_probabilities": scores})
            action = "RESEARCH_AGAIN" if problems else result.next_action
            feedback = "; ".join(problems) if problems else result.feedback_to_agent2
            # Sparse-input rule: a FINISH on too little material becomes one follow-up question while a
            # clarification remains; afterwards, a still-thin report gets an honest open ending below.
            sparse = sparse_reasons(state, result, self.settings) if action == "FINISH" else []
            asked = state.clarification_count >= self.settings.max_clarifications
            unresolved = still_sparse(state, sparse) if asked else sparse
            if sparse:
                runtime.trace.append({"event": "sparse_input", "agent": "Evaluator", "reasons": sparse,
                                      "clarification_used": asked, "unresolved": unresolved,
                                      "outcome": "ask_user" if not asked else ("open_ending" if unresolved else "finish")})
            if sparse and not asked:
                action = "ASK_USER"
                result.requested_information = result.requested_information or sparse_request(state)
                result.feedback_to_agent1 = result.feedback_to_agent1 or (
                    "Too little personal material for a grounded reading: " + " ".join(sparse))
            requests_left = self.settings.max_requests - state.model_calls - runtime.calls
            required = (7 if state.journal_access_allowed else 6) if action == "ASK_USER" else 4
            request_limit = action != "FINISH" and requests_left < required
            if request_limit:
                runtime.local_failure("clarification_round" if action == "ASK_USER" else "research_revision_round",
                                      ExecutionError("Insufficient budget for another round."), "request_budget")
            limit = ((action == "RESEARCH_AGAIN" and state.research_revision_count >= self.settings.max_revisions)
                     or (action == "ASK_USER" and state.clarification_count >= self.settings.max_clarifications)
                     or (action != "FINISH" and state.iteration_count + 1 >= self.settings.max_iterations)
                     or request_limit)
            if limit:
                final = ("The configured analysis limit was reached. No adequately reviewed interpretation is available. "
                         "Dream interpretation remains uncertain.\n\n"
                         "Your dream and context remain available above. "
                         "Unresolved question: " + plain_markdown(result.requested_information or feedback or result.reason))
                action = "FINISH"
            else:
                if action == "FINISH" and asked and unresolved:
                    # No rewrite request: wording cannot fix missing information.
                    result.interpretation = sparse_reflection(state)
                elif action == "FINISH":
                    self.review_reflection(runtime, state, result)
                    requests_left = self.settings.max_requests - state.model_calls - runtime.calls
                final = build_reflection(result, state).markdown() if action == "FINISH" else None
            runtime.trace.append({"event": "route", "agent": "Evaluator", "model_action": result.next_action,
                                  "effective_action": action, "limit_reached": limit, "requests_remaining": requests_left,
                                  "request_budget_stop": request_limit, "sparse_input": sparse,
                                  "reason": ("Sparse input: " + " ".join(sparse)) if sparse and not asked
                                            else feedback or result.reason})
            return {"evaluation": result, "next_action": action, "final_explanation": final,
                    "feedback_to_agent1": result.feedback_to_agent1, "feedback_to_agent2": feedback,
                    "revisions": [{"decision": result.model_dump(), "effective_action": action, "scores": scores}]}
        return self.execute("Evaluator", state, act)

    def review_reflection(self, runtime, state, evaluation):
        """One optional wording repair by the Evaluator; never restart research for a writing issue."""
        runtime.emit_activity("reflection_review", label="Checking the interpretation's grounding and added explanation")
        draft = evaluation.interpretation = tidy(evaluation.interpretation)
        issues = reflection_problems(draft, state, evaluation)
        runtime.record_check(Evaluation, "reflection", not issues)
        report = {"event": "reflection_quality", "agent": "Evaluator", "initial_issues": issues,
                  "rewrite_attempted": False, "remaining_issues": issues, "salvaged_sections": [],
                  "fallback_used": False}
        attempts = [draft]
        if issues and state.model_calls + runtime.calls < self.settings.max_requests:
            report["rewrite_attempted"] = True
            runtime.emit_activity("reflection_rewrite", label="Rewriting the reflection to explain the connection")
            preferred = next((h for h in state.research.hypotheses
                              if h.hypothesis_id == evaluation.preferred_hypothesis_id), None)
            sources = [{"source_id": citation.source_id, "reviewed_claim": citation.claim}
                       for hypothesis_id, citation in reviewed_citations(evaluation, state.retrieved_sources)
                       if hypothesis_id == evaluation.preferred_hypothesis_id]
            revised = runtime.run(FinalInterpretation, prompts.REFLECTION_REWRITE,
                                  {"dream": state.dream_text, "dream_emotions": state.dream_emotions,
                                   "reported_mood": state.reported_mood, "daily_context": state.daily_life_context,
                                   "clarification_answers": state.clarification_answers,
                                   "supplied_personal_context": personal_inputs(state),
                                   "reviewed_hypothesis": data(preferred),
                                   "reviewed_alternatives": [data(h) for h in reviewed_alternatives(evaluation, state.research).values()],
                                   "reviewed_source_observations": sources,
                                   "draft": data(evaluation.interpretation), "quality_issues": issues,
                                   "repair_guidance": rewrite_guidance(draft, state, issues)},
                                  operation="reflection_rewrite")
            revised = tidy(keep_core(revised, draft, state))
            report["remaining_issues"] = reflection_problems(revised, state, evaluation)
            runtime.record_check(FinalInterpretation, "reflection", not report["remaining_issues"])
            if not report["remaining_issues"]:
                evaluation.interpretation = revised
            attempts.insert(0, revised)
        elif issues:
            runtime.local_failure("reflection_rewrite", ExecutionError("No requests left for a reflection rewrite."),
                                  "request_budget")
        if report["remaining_issues"]:
            # Before giving up, drop only the optional sections that failed review; keep a core reading
            # that passes every check by itself. No extra Gemini request is made.
            for attempt in attempts:
                cleaned, dropped = salvage(attempt, state, evaluation)
                if not reflection_problems(cleaned, state, evaluation):
                    evaluation.interpretation = cleaned
                    report["salvaged_sections"] = dropped
                    break
            else:
                evaluation.interpretation = open_reflection(state)
                report["fallback_used"] = True
        report["reading_status"] = evaluation.interpretation.reading_status
        report["outcome"] = ("reflection_validation_failed" if report["fallback_used"] else
                             "insufficient_evidence" if report["reading_status"] == "insufficient_support" else "validated")
        runtime.trace.append(report)

    def question(self, state):
        def act(runtime):
            question = runtime.run(Question, prompts.INVESTIGATOR,
                                   {"task": "Formulate one focused clarification question", "dream": state.dream_text,
                                    "requested_information": state.evaluation.requested_information,
                                    "feedback_to_agent1": state.feedback_to_agent1, "investigation": data(state.investigation)},
                                   operation="clarification_question")
            return {"follow_up_question": question.question, "execution_status": "waiting"}
        return self.execute("Investigator", state, act)
