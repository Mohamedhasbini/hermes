"""Process-wide state the Flask app shares across requests/threads: one
provider, one memory store, one skill manager, and a pool of live
AgentLoops keyed by browser session id.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field

from hermes.agent.loop import AgentLoop
from hermes.agent.tools import ToolRegistry
from hermes.config import Config
from hermes.memory.store import MemoryStore
from hermes.providers.base import LLMProvider
from hermes.skills.manager import SkillManager


@dataclass
class AppState:
    config: Config
    provider: LLMProvider
    memory: MemoryStore
    skills: SkillManager
    enable_shell: bool
    enable_write: bool
    loops: dict[str, AgentLoop] = field(default_factory=dict)
    loop_locks: dict[str, threading.Lock] = field(default_factory=dict)
    _pool_lock: threading.Lock = field(default_factory=threading.Lock)

    def new_loop(self) -> tuple[str, AgentLoop]:
        session_id = self.memory.create_session()
        tools = ToolRegistry(
            workspace=self.config.workspace,
            memory=self.memory,
            skills=self.skills,
            session_id=session_id,
            enable_shell=self.enable_shell,
            enable_write=self.enable_write,
        )
        loop = AgentLoop(self.provider, tools, self.memory, self.skills, session_id)
        loop_id = str(uuid.uuid4())
        with self._pool_lock:
            self.loops[loop_id] = loop
            self.loop_locks[loop_id] = threading.Lock()
        return loop_id, loop

    def get_loop(self, loop_id: str | None) -> tuple[str, AgentLoop]:
        with self._pool_lock:
            if loop_id and loop_id in self.loops:
                return loop_id, self.loops[loop_id]
        return self.new_loop()

    def lock_for(self, loop_id: str) -> threading.Lock:
        with self._pool_lock:
            return self.loop_locks[loop_id]

    def discard_loop(self, loop_id: str) -> None:
        with self._pool_lock:
            self.loops.pop(loop_id, None)
            self.loop_locks.pop(loop_id, None)
