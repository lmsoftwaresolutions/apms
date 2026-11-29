"""Mirror .agents/ (the shared source) into .claude/ so Claude Code can load it.

Usage:
    python scripts/sync_claude.py          # write .claude/skills and .claude/agents
    python scripts/sync_claude.py --check  # exit 1 if .claude/ is out of date (CI)

Edit files under .agents/ only. Everything under .claude/skills and
.claude/agents is generated and will be overwritten.
"""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_SKILLS = ROOT / ".agents" / "skills"
SRC_AGENTS = ROOT / ".agents" / "agents"
OUT = ROOT / ".claude"

# Generic tool names used in .agents/agents -> Claude Code tool names.
TOOL_MAP = {
    "read_file": ["Read", "Grep", "Glob"],
    "write_file": ["Write"],
    "edit_file": ["Edit"],
    "run_command": ["Bash", "PowerShell"],
}

FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def convert_agent(text: str) -> str:
    match = FRONTMATTER.match(text)
    if not match:
        raise ValueError("agent file has no frontmatter")
    meta, body = match.group(1), text[match.end():]

    name = re.search(r"^name:\s*(.+)$", meta, re.M).group(1).strip()
    desc = re.search(r"^description:\s*(.+)$", meta, re.M).group(1).strip()
    generic = re.findall(r"^\s+-\s+(\w+)\s*$", meta, re.M)
    tools: list[str] = []
    for tool in generic:
        for mapped in TOOL_MAP.get(tool, []):
            if mapped not in tools:
                tools.append(mapped)

    skills_section = re.search(r"## 4\. Assigned Skills\n(.*?)(?:\n## |\Z)", body, re.S)
    skills = re.findall(r"^- `([\w-]+)`", skills_section.group(1), re.M) if skills_section else []

    out = ["---", f"name: {name}", f"description: {desc}", f"tools: {', '.join(tools)}"]
    if skills:
        out.append("skills:")
        out.extend(f"  - {s}" for s in skills)
    out.append("---")
    header = "<!-- Generated from .agents/agents by scripts/sync_claude.py. Do not edit. -->\n"
    return "\n".join(out) + "\n" + header + body


def build(target: Path) -> None:
    skills_out = target / "skills"
    agents_out = target / "agents"
    for d in (skills_out, agents_out):
        if d.exists():
            shutil.rmtree(d)
    shutil.copytree(SRC_SKILLS, skills_out)
    agents_out.mkdir(parents=True)
    for src in sorted(SRC_AGENTS.glob("*.md")):
        text = src.read_text(encoding="utf-8").replace("\r\n", "\n")
        (agents_out / src.name).write_text(convert_agent(text), encoding="utf-8", newline="\n")


def _files(base: Path) -> dict[str, bytes]:
    # Compare with line endings normalised so Windows CRLF checkouts pass too.
    crlf, lf = bytes([13, 10]), bytes([10])
    return {
        f.relative_to(base).as_posix(): f.read_bytes().replace(crlf, lf)
        for f in base.rglob("*")
        if f.is_file()
    }


def differs(a: Path, b: Path) -> bool:
    return _files(a) != _files(b)


def main() -> int:
    if "--check" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp)
            build(fresh)
            stale = [
                part for part in ("skills", "agents")
                if not (OUT / part).exists() or differs(fresh / part, OUT / part)
            ]
        if stale:
            print(f".claude/{', .claude/'.join(stale)} out of date. Run: python scripts/sync_claude.py")
            return 1
        print(".claude/ is in sync with .agents/")
        return 0
    build(OUT)
    print("Synced .agents/skills and .agents/agents into .claude/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
