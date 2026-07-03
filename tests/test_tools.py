from pathlib import Path

import pytest

from hermes.agent.tools import ToolExecutionError, ToolRegistry
from hermes.memory.store import MemoryStore
from hermes.skills.manager import SkillManager


def make_registry(tmp_path: Path) -> ToolRegistry:
    memory = MemoryStore(tmp_path / "memory.sqlite3")
    skills = SkillManager(tmp_path / "skills")
    session_id = memory.create_session()
    return ToolRegistry(workspace=tmp_path, memory=memory, skills=skills, session_id=session_id)


def test_write_then_read_file(tmp_path: Path):
    registry = make_registry(tmp_path)
    registry.call("write_file", {"path": "notes/todo.md", "content": "buy milk"})
    result = registry.call("read_file", {"path": "notes/todo.md"})
    assert "buy milk" in result


def test_list_dir(tmp_path: Path):
    registry = make_registry(tmp_path)
    registry.call("write_file", {"path": "a.txt", "content": "x"})
    result = registry.call("list_dir", {"path": "."})
    assert "a.txt" in result


def test_path_traversal_outside_workspace_is_rejected(tmp_path: Path):
    registry = make_registry(tmp_path)
    with pytest.raises(ToolExecutionError):
        registry.call("read_file", {"path": "../../etc/passwd"})


def test_run_bash_executes_in_workspace(tmp_path: Path):
    registry = make_registry(tmp_path)
    (tmp_path / "marker.txt").write_text("hi")
    result = registry.call("run_bash", {"command": "ls"})
    assert "exit_code=0" in result
    assert "marker.txt" in result


def test_skill_create_list_use_roundtrip(tmp_path: Path):
    registry = make_registry(tmp_path)
    created = registry.call(
        "create_skill",
        {
            "name": "greet",
            "description": "say hi",
            "body": "just say hi",
            "triggers": ["hello"],
        },
    )
    assert "greet" in created

    listing = registry.call("list_skills", {})
    assert "greet" in listing

    used = registry.call("use_skill", {"name": "greet"})
    assert "just say hi" in used


def test_search_memory_returns_no_matches_message(tmp_path: Path):
    registry = make_registry(tmp_path)
    result = registry.call("search_memory", {"query": "anything"})
    assert result == "(no matches)"
