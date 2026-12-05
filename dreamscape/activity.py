"""Presentation of real graph events, separate from agent reasoning and routing."""
from dataclasses import dataclass, field


NAMES = {"investigator": "Investigator", "researcher": "Researcher", "evaluator": "Evaluator",
         "question": "Investigator"}
TOOLS = {"search_dream_journal": "Search dream journal", "search_daily_journal": "Search daily journal",
         "analyze_recurring_patterns": "Count recurring patterns", "retrieve_dream_research": "Search research index",
         "get_source_details": "Read source metadata", "validate_citations": "Validate citations",
         "score_interpretations": "Score interpretations"}


def as_dict(value):
    return value.model_dump() if hasattr(value, "model_dump") else value


def counted(count, singular, plural=None):
    return f'{count} {singular if count == 1 else plural or singular + "s"}'


@dataclass
class AgentActivity:
    active: str | None = None
    statuses: dict[str, str] = field(default_factory=dict)
    outputs: dict = field(default_factory=dict)
    handoffs: list[dict] = field(default_factory=list)
    tools: list[dict] = field(default_factory=list)
    current_tool: str = ""
    outcome: str = "Ready"

    def send(self, sender, recipient, summary, detail="", kind="handoff"):
        self.handoffs.append({"sender": sender, "recipient": recipient, "summary": summary,
                              "detail": detail, "kind": kind})

    def record(self, update):
        if "__node_start__" in update:
            node = update["__node_start__"]
            if node in NAMES:
                self.active = NAMES[node]
                self.statuses[self.active] = "Working"
                self.current_tool = ""
                self.outcome = "Preparing a clarification" if node == "question" else "In progress"
            return
        if "__activity__" in update:
            event = update["__activity__"]
            if event["kind"] in {"reflection_review", "reflection_rewrite"}:
                self.current_tool = event["label"]
                return
            if event["kind"] == "tool_request":
                for call in event.get("tool_calls", []):
                    self.tools.append({"agent": event["agent"], "name": call["name"], "args": call["args"],
                                       "id": call["id"], "status": "Running"})
                    self.current_tool = TOOLS.get(call["name"], call["name"])
            elif event["kind"] == "tool_result":
                for tool in reversed(self.tools):
                    if tool["id"] == event.get("tool_call_id") and tool["status"] == "Running":
                        tool["status"] = "Failed" if event.get("tool_status") == "error" else "Complete"
                        break
                self.current_tool = ""
            return
        for node, changes in update.items():
            if node == "__interrupt__":
                self.active, self.current_tool, self.outcome = None, "", "Waiting for your reply"
                continue
            if not changes:
                continue
            for key in ("investigation", "research", "evaluation", "retrieved_sources", "follow_up_question",
                        "feedback_to_agent1", "feedback_to_agent2", "next_action", "model_calls", "tool_calls"):
                if key in changes:
                    value = changes[key]
                    self.outputs[key] = [as_dict(v) for v in value] if isinstance(value, list) else as_dict(value)
            for key in ("research_queries", "revisions"):
                self.outputs.setdefault(key, []).extend(changes.get(key, []))
            quality = next((e for e in reversed(changes.get("agent_trace", [])) if e.get("event") == "reflection_quality"), None)
            if quality:
                self.outputs["reflection_quality"] = quality
            if changes.get("error"):
                if node in NAMES:
                    self.statuses[NAMES[node]] = "Stopped"
                self.active, self.current_tool, self.outcome = None, "", "Stopped"
                continue
            if node in NAMES:
                self.statuses[NAMES[node]] = "Complete"
                self.active, self.current_tool = None, ""
            if node == "investigator" and changes.get("investigation"):
                result = self.outputs["investigation"]
                themes = result["dream_features"].get("themes", [])
                self.send("Investigator", "Researcher", "Personal context extracted",
                          "; ".join(themes) or "Dream features and waking-life context")
            elif node == "researcher" and changes.get("research"):
                result = self.outputs["research"]
                sources = {s["source_id"] for s in self.outputs.get("retrieved_sources", [])}
                self.send("Researcher", "Evaluator",
                          f'{counted(len(result["hypotheses"]), "hypothesis", "hypotheses")} · {counted(len(sources), "source")}',
                          "; ".join(h["hypothesis_id"] + ": " + h["perspective"] for h in result["hypotheses"]))
            elif node == "evaluator" and changes.get("evaluation"):
                result = self.outputs["evaluation"]
                route = next((e for e in reversed(changes.get("agent_trace", [])) if e.get("event") == "route"), {})
                action = changes["next_action"]
                if action == "RESEARCH_AGAIN":
                    self.send("Evaluator", "Researcher", "Revise the hypotheses",
                              changes.get("feedback_to_agent2") or result["reason"], "feedback")
                elif action == "ASK_USER":
                    self.send("Evaluator", "Investigator", "Ask for missing context",
                              result.get("requested_information") or result["reason"], "feedback")
                else:
                    limited = route.get("limit_reached", False)
                    fallback = (quality or {}).get("fallback_used", False)
                    self.send("Evaluator", "You", "Analysis limit reached" if limited else "Meaning left open" if fallback else "Review complete",
                              "A useful personal explanation could not be produced within the reflection checks and request budget." if fallback
                              else route.get("reason") or result["reason"], "limit" if limited else "result")
            elif node == "question" and changes.get("follow_up_question"):
                self.send("Investigator", "You", "Clarification requested", changes["follow_up_question"], "question")
            elif node == "clarification" and changes.get("clarification_answers"):
                self.send("You", "Investigator", "Clarification received", changes["clarification_answers"][-1])
            elif node == "finish":
                self.active, self.current_tool = None, ""
                self.outcome = "Stopped" if changes.get("execution_status") == "error" else "Complete"
