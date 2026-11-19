import argparse
import json
from uuid import uuid4
from .agents import Agents
from .config import ROOT, Settings
from .database import Journals
from .rag import KnowledgeBase
from .state import DreamState
from .workflow import InvestigationSession


def main():
    parser = argparse.ArgumentParser(description="Local DreamScape preparation and live console execution")
    parser.add_argument("command", choices=["index", "seed", "analyze", "graph"])
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    settings = Settings.from_env()
    if args.command == "index":
        print(json.dumps(KnowledgeBase(settings).build(rebuild=args.rebuild), indent=2))
        return
    journals = Journals(settings.data_dir / "journals.sqlite3")
    if args.command == "seed":
        # Explicit synthetic profile; never add demo records to a personal profile.
        if not journals.list("synthetic-demo", "dream"):
            for text in ["I missed an exam and felt anxious", "I reached an exam late", "I flew over a quiet park"]:
                journals.add("synthetic-demo", "dream", text)
            journals.add("synthetic-demo", "daily", "I am preparing for an examination next week", "worried")
        print("Synthetic entries available under profile synthetic-demo")
        return
    session = InvestigationSession(Agents(settings, journals, KnowledgeBase(settings)), "console-local")
    if args.command == "graph":
        print(session.graph.get_graph().draw_mermaid()); return
    state = DreamState(session_id=str(uuid4()), user_id="console-local", dream_text=input("Dream: "),
                       daily_life_context=input("Recent daily life: "))
    snapshot = session.start(state)
    while any(t.interrupts for t in snapshot.tasks):
        print(snapshot.values["follow_up_question"])
        snapshot = session.resume(state.session_id, input("Reply: "))
    print(snapshot.values.get("final_explanation") or snapshot.values.get("error"))


if __name__ == "__main__":
    main()
