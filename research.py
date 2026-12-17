"""Run the research agent on a question and download its report.

    python research.py "What are the health effects of intermittent fasting?"
    python research.py --watch sesn_...     # reattach to a session that is still running

To also save the report as a note in your Obsidian vault, set OBSIDIAN_VAULT
to the vault folder (or pass --vault PATH). Reports go to <vault>/Research/.

Ctrl-C stops the agent (the session stays in your workspace; nothing is deleted).
"""

import argparse
import json
import os
import re
import sys
import threading
import time
from datetime import date
from pathlib import Path

import anthropic

from researcher import config

ROOT = Path(__file__).parent
IDS_FILE = ROOT / ".agent_ids.json"
REPORTS_DIR = ROOT / "reports"
FILES_BETA = ["managed-agents-2026-04-01"]

client = anthropic.Anthropic(max_retries=5)


# ---------------------------------------------------------------- session start


def load_ids() -> dict:
    if not IDS_FILE.exists():
        sys.exit("No agent yet. Run `python setup_agent.py` first.")
    return json.loads(IDS_FILE.read_text())


def start_session(question: str) -> str:
    ids = load_ids()
    session = client.beta.sessions.create(
        agent=ids["agent_id"],  # latest version of the agent
        environment_id=ids["environment_id"],
        title=question[:120],
        async_tools={"type": "enabled"},
        budget={
            "type": "limit",
            "max_list_cost": {"amount": config.SESSION_BUDGET_CENTS, "currency": "USD"},
        },
        # The question first, then the outcome that says how the report is judged.
        initial_events=[
            {"type": "user.message", "content": [{"type": "text", "text": question}]},
            {
                "type": "user.define_outcome",
                "description": config.OUTCOME_DESCRIPTION,
                "rubric": {"type": "text", "content": config.RUBRIC},
                "max_iterations": config.MAX_ITERATIONS,
            },
        ],
    )
    print(f"Session {session.id} started.")
    print(f"Watch it in the Console: https://platform.claude.com/workspaces/default/agents/sessions/{session.id}")
    return session.id


# ---------------------------------------------------------------- event handling


class Watcher:
    """Prints the session's progress and answers tool calls that wait for approval."""

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.seen: set[str] = set()
        self.answered: set[str] = set()  # tool calls that already have a confirmation
        self.prompt_lock = threading.Lock()
        self.done = False
        self.stop_reason = None

    # A call the server judged risky waits for a yes/no. Ask in the terminal,
    # in a thread so the event stream keeps being read. Deny when nobody can answer.
    def confirm(self, event) -> None:
        with self.prompt_lock:
            allow = False
            if sys.stdin.isatty():
                print(f"\n[approval needed] {event.name}: {json.dumps(event.input)[:500]}")
                try:
                    allow = input("Allow this call? [y/N] ").strip().lower() == "y"
                except EOFError:
                    allow = False
            result = "allow" if allow else "deny"
            client.with_options(max_retries=20).beta.sessions.events.send(
                self.session_id,
                events=[{"type": "user.tool_confirmation", "tool_use_id": event.id, "result": result}],
            )
            print(f"[{result}]")

    def handle(self, event) -> None:
        if event.id in self.seen:
            return
        if getattr(event, "processed_at", None):
            self.seen.add(event.id)

        match event.type:
            case "agent.message":
                for block in event.content:
                    if block.type == "text":
                        print(block.text, end="", flush=True)
                print()
            case "agent.tool_use" | "agent.mcp_tool_use":
                print(f"  -> {event.name} {summarize(event.input)}")
                if event.evaluated_permission == "ask" and event.id not in self.answered:
                    self.answered.add(event.id)
                    threading.Thread(target=self.confirm, args=(event,), daemon=True).start()
            case "user.tool_confirmation":
                self.answered.add(event.tool_use_id)
            case "span.outcome_evaluation_start":
                print(f"\n[grader] checking draft {event.iteration + 1} against the rubric...")
            case "span.outcome_evaluation_end":
                print(f"[grader] {event.result}: {event.explanation}\n")
            case "session.error":
                print(f"[session error] {getattr(event, 'error', event)}")
            case "session.status_idle":
                if event.stop_reason.type != "requires_action":  # requires_action: waiting on us
                    self.done = True
                    self.stop_reason = event.stop_reason.type
            case "session.status_running" | "user.message" | "user.define_outcome":
                self.done = False
            case "session.status_terminated" | "session.deleted":
                self.done = True
                self.stop_reason = "terminated"

    def run(self) -> None:
        """Follow the session until its turn is over, reconnecting if the stream drops."""
        while not self.done:
            try:
                # Open the stream before reading history, so no event falls in between.
                with client.beta.sessions.events.stream(self.session_id) as stream:
                    for event in client.beta.sessions.events.list(self.session_id):
                        self.handle(event)
                    if self.done:
                        break
                    for event in stream:
                        self.handle(event)
                        if self.done:
                            break
            except anthropic.APIStatusError as error:
                if 400 <= error.status_code < 500 and error.status_code not in (408, 409, 429):
                    raise
                print(f"[stream failed, reconnecting: {error}]")
            except anthropic.APIConnectionError as error:
                print(f"[connection lost, reconnecting: {error}]")
            if not self.done:
                time.sleep(1)


def summarize(tool_input) -> str:
    if isinstance(tool_input, dict):
        for key in ("query", "url", "command", "path", "file_path"):
            if key in tool_input:
                return str(tool_input[key])[:120]
    return json.dumps(tool_input)[:120]


# ---------------------------------------------------------------- results


def download_outputs(session_id: str) -> list[Path]:
    target = REPORTS_DIR / session_id
    saved: list[Path] = []
    for _ in range(5):  # outputs can take a few seconds to show up after the session idles
        files = client.beta.files.list(scope_id=session_id, betas=FILES_BETA)
        for f in files.data:
            if not f.downloadable:
                continue  # the list also holds files that were mounted in
            target.mkdir(parents=True, exist_ok=True)
            path = target / Path(f.filename).name
            client.beta.files.download(f.id).write_to_file(path)
            saved.append(path)
        if saved:
            break
        time.sleep(2)
    return saved


def save_to_vault(report: Path, session_id: str, vault: Path) -> Path:
    """Copy the report into <vault>/Research/ as an Obsidian note with properties."""
    if not vault.is_dir():
        sys.exit(f"Obsidian vault folder not found: {vault}")
    question = client.beta.sessions.retrieve(session_id).title or "Research report"
    # Characters Obsidian doesn't allow in note names
    name = re.sub(r'[*"\\/<>:|?#^\[\]]', "", question).strip()[:80] or "Research report"
    folder = vault / "Research"
    folder.mkdir(exist_ok=True)
    note = folder / f"{date.today()} {name}.md"
    if note.exists():
        note = folder / f"{date.today()} {name} ({session_id[-6:]}).md"
    properties = (
        "---\n"
        f"question: {json.dumps(question)}\n"
        f"date: {date.today()}\n"
        f"session: {session_id}\n"
        "tags: [research]\n"
        "---\n\n"
    )
    note.write_text(properties + report.read_text(encoding="utf-8"), encoding="utf-8")
    return note


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the deep research agent.")
    parser.add_argument("question", nargs="?", help="What to research")
    parser.add_argument("--watch", metavar="SESSION_ID", help="Reattach to an existing session")
    parser.add_argument("--vault", default=os.environ.get("OBSIDIAN_VAULT"),
                        help="Obsidian vault folder to save the report in (default: $OBSIDIAN_VAULT)")
    args = parser.parse_args()
    if not args.question and not args.watch:
        parser.error("give a question, or --watch SESSION_ID")

    session_id = args.watch or start_session(args.question)
    watcher = Watcher(session_id)
    try:
        watcher.run()
    except KeyboardInterrupt:
        client.beta.sessions.events.send(session_id, events=[{"type": "user.interrupt"}])
        print("\nStopped the agent.")

    if watcher.stop_reason == "budget_reached":
        print(f"Stopped at the ${int(config.SESSION_BUDGET_CENTS) / 100:.2f} budget. "
              "Raise SESSION_BUDGET_CENTS for bigger questions.")

    saved = download_outputs(session_id)
    if saved:
        print("Saved:")
        for path in saved:
            print(f"  {path.relative_to(ROOT)}")
        report = next((p for p in saved if p.name == "report.md"), None)
        if args.vault and report:
            note = save_to_vault(report, session_id, Path(args.vault).expanduser())
            print(f"Added to Obsidian: {note}")
    else:
        print("The agent wrote no output files.")


if __name__ == "__main__":
    main()
