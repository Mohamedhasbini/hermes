"""Interactive REPL: the terminal entry point into the agent loop."""

from __future__ import annotations

import sys

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from rich.console import Console

from hermes.agent.loop import AgentLoop
from hermes.agent.tools import ToolRegistry
from hermes.config import load_config
from hermes.learning import curator
from hermes.memory.store import MemoryStore
from hermes.providers.registry import get_provider
from hermes.skills.manager import SkillManager

SLASH_COMMANDS = ["/help", "/model", "/skills", "/memory", "/new", "/learn", "/exit"]

HELP_TEXT = """\
Slash commands:
  /help            show this message
  /skills          list every skill in your library
  /memory <query>  full-text search past sessions
  /new             start a fresh session (memory and skills carry over)
  /learn           force a skill-authoring pass on the current session now
  /model           show the active provider/model
  /exit            quit
"""


class HermesCLI:
    def __init__(self) -> None:
        self.config = load_config()
        self.console = Console()
        self.provider = get_provider(self.config)
        self.memory = MemoryStore(self.config.memory_db_path)
        self.skills = SkillManager(self.config.skills_dir)
        self.prompt_session: PromptSession = PromptSession(
            completer=WordCompleter(SLASH_COMMANDS, sentence=True)
        )
        self.loop = self._new_agent_loop()

    def _new_agent_loop(self) -> AgentLoop:
        session_id = self.memory.create_session()
        tools = ToolRegistry(self.config.workspace, self.memory, self.skills, session_id)
        return AgentLoop(self.provider, tools, self.memory, self.skills, session_id)

    def run(self) -> None:
        self.console.print(
            f"[bold cyan]hermes[/] -- {self.config.provider}:{self.config.model} "
            f"-- workspace {self.config.workspace}"
        )
        self.console.print("Type /help for commands, /exit to quit.\n")
        try:
            while True:
                try:
                    user_input = self.prompt_session.prompt("hermes> ")
                except (EOFError, KeyboardInterrupt):
                    break
                if not user_input.strip():
                    continue
                if user_input.startswith("/"):
                    if self._handle_command(user_input):
                        break
                    continue
                self._run_turn(user_input)
        finally:
            self.loop.close_session()
            self.memory.close()
            self.console.print("\n[dim]session saved.[/]")

    def _handle_command(self, raw: str) -> bool:
        parts = raw.strip().split(maxsplit=1)
        cmd = parts[0]
        rest = parts[1] if len(parts) > 1 else ""

        if cmd == "/exit":
            return True
        if cmd == "/help":
            self.console.print(HELP_TEXT)
        elif cmd == "/model":
            self.console.print(f"{self.config.provider}:{self.config.model}")
        elif cmd == "/skills":
            self._print_skills()
        elif cmd == "/memory":
            self._print_memory_search(rest)
        elif cmd == "/new":
            self.loop.close_session()
            self.loop = self._new_agent_loop()
            self.console.print("[dim]started a new session.[/]")
        elif cmd == "/learn":
            self._force_learn()
        else:
            self.console.print(f"[red]unknown command:[/] {cmd}")
        return False

    def _print_skills(self) -> None:
        skills = self.skills.list_skills()
        if not skills:
            self.console.print("(no skills yet)")
            return
        for s in skills:
            self.console.print(f"[bold]{s.name}[/] (used {s.use_count}x) -- {s.description}")

    def _print_memory_search(self, query: str) -> None:
        if not query:
            self.console.print("usage: /memory <query>")
            return
        hits = self.memory.search(query)
        if not hits:
            self.console.print("(no matches)")
            return
        for h in hits:
            self.console.print(f"[dim]session {h.session_id} [{h.role}][/] {h.snippet}")

    def _force_learn(self) -> None:
        if not self.loop.turn_log:
            self.console.print("(nothing to learn from yet)")
            return
        name = curator.propose_skill(
            self.provider, self.skills, self.loop.turn_log, self.loop.session_id
        )
        if name:
            self.console.print(f"[green]saved skill:[/] {name}")
        else:
            self.console.print("(model judged nothing here was worth saving)")

    def _run_turn(self, user_input: str) -> None:
        for event in self.loop.run_turn(user_input):
            if event.kind == "text" and event.text:
                self.console.print(event.text, end="")
            elif event.kind == "tool_call":
                self.console.print(f"\n[yellow]-> {event.tool_name}[/]({event.tool_args})")
            elif event.kind == "tool_result":
                preview = (event.text or "")[:400]
                self.console.print(f"[dim]{preview}[/]")
            elif event.kind == "skill_created":
                self.console.print(f"\n[green]learned a new skill:[/] {event.tool_name}")
            elif event.kind == "error":
                self.console.print(f"\n[red]{event.text}[/]")
            elif event.kind == "done":
                self.console.print()


def main() -> None:
    try:
        HermesCLI().run()
    except ValueError as exc:
        print(f"hermes: {exc}", file=sys.stderr)
        sys.exit(1)
