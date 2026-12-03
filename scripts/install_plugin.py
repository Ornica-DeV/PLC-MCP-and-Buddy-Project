"""Install or update the CX-Programmer PLC Toolkit as a global Antigravity plugin."""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path
from typing import Any

USER_AGENT_FILES = (
    "plc-safety-auditor.md",
    "plc-ladder-architect.md",
    "plc-st-engineer.md",
    "plc-doc-writer.md",
)

_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" fill="none">
  <rect x="30" y="30" width="196" height="196" rx="34" fill="#0f172a" stroke="#38bdf8" stroke-width="10"/>
  <!-- Left & Right Ladder Rails -->
  <line x1="60" y1="68" x2="60" y2="188" stroke="#38bdf8" stroke-width="10" stroke-linecap="round"/>
  <line x1="196" y1="68" x2="196" y2="188" stroke="#38bdf8" stroke-width="10" stroke-linecap="round"/>
  <!-- Top Rung: NO Contact -> Output Coil -->
  <line x1="60" y1="98" x2="90" y2="98" stroke="#e2e8f0" stroke-width="8" stroke-linecap="round"/>
  <line x1="90" y1="80" x2="90" y2="116" stroke="#38bdf8" stroke-width="8" stroke-linecap="round"/>
  <line x1="110" y1="80" x2="110" y2="116" stroke="#38bdf8" stroke-width="8" stroke-linecap="round"/>
  <line x1="110" y1="98" x2="152" y2="98" stroke="#e2e8f0" stroke-width="8" stroke-linecap="round"/>
  <path d="M160 80 C150 90 150 106 160 116" stroke="#f59e0b" stroke-width="8" stroke-linecap="round"/>
  <path d="M174 80 C184 90 184 106 174 116" stroke="#f59e0b" stroke-width="8" stroke-linecap="round"/>
  <line x1="179" y1="98" x2="196" y2="98" stroke="#e2e8f0" stroke-width="8" stroke-linecap="round"/>
  <!-- Bottom Rung: NC Contact + SET -->
  <line x1="60" y1="158" x2="90" y2="158" stroke="#e2e8f0" stroke-width="8" stroke-linecap="round"/>
  <line x1="90" y1="140" x2="90" y2="176" stroke="#38bdf8" stroke-width="8" stroke-linecap="round"/>
  <line x1="110" y1="140" x2="110" y2="176" stroke="#38bdf8" stroke-width="8" stroke-linecap="round"/>
  <line x1="88" y1="172" x2="112" y2="144" stroke="#f59e0b" stroke-width="7" stroke-linecap="round"/>
  <line x1="110" y1="158" x2="196" y2="158" stroke="#e2e8f0" stroke-width="8" stroke-linecap="round"/>
</svg>
"""


def _read_version(repo_root: Path) -> str:
    init_file = repo_root / "src" / "cx_programmer_mcp" / "__init__.py"
    if init_file.exists():
        m = re.search(r'__version__\s*=\s*"([^"]+)"', init_file.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    return "0.3.6"


def _extract_usage_rules(repo_root: Path) -> str:
    agents_file = repo_root / "AGENTS.md"
    raw = agents_file.read_text(encoding="utf-8")
    marker = "## Part 2:"
    idx = raw.find(marker)
    body = raw[idx:].strip() if idx != -1 else raw.strip()
    header = "# CX-Programmer PLC Toolkit — CP1E Lab & Safety Rules\n\n"
    return header + body + "\n"


def install_plugin(
    repo_root: Path | None = None,
    target_dir: Path | None = None,
) -> dict[str, Any]:
    """Build and sync the Antigravity cx-programmer plugin bundle without writing mcp_config.json."""
    root = (repo_root or Path(__file__).resolve().parent.parent).resolve()
    dest = (target_dir or (Path.home() / ".gemini" / "config" / "plugins" / "cx-programmer")).resolve()

    src_skills_dir = root / ".agents" / "skills"
    src_agents_dir = root / ".agents" / "agents"
    if not src_skills_dir.is_dir():
        raise FileNotFoundError(f"Source skills directory not found: {src_skills_dir}")

    version = _read_version(root)
    dest.mkdir(parents=True, exist_ok=True)

    # 1. Manifest (allowed plugin.json top-level fields only; no mcp_config.json!)
    manifest: dict[str, Any] = {
        "name": "cx-programmer",
        "displayName": "CX-Programmer PLC Toolkit",
        "version": version,
        "description": (
            "Omron CX-Programmer / CP1E-N40 & E40 pneumatic PLC slash commands "
            "(/plc-buddy, /plc-solve, /plc-simplify, /plc-audit, /plc-io, /plc-practice), "
            "PLC engineering subagents, and Simple Mode safety rules."
        ),
        "logo": "assets/logo.svg",
        "author": {
            "name": "Ornica-DeV",
            "url": "https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project",
        },
        "homepage": "https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project",
        "repository": {
            "type": "git",
            "url": "https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project.git",
        },
        "suggestedPrompts": [
            "/plc-buddy Start live Study Buddy HUD in Simple Mode for my .cxp file",
            "/plc-solve Convert this whiteboard timing diagram into a Simple Mode .cxt",
            "/plc-simplify Refactor my over-interlocked ladder to <= 4 contacts per rung",
        ],
    }
    (dest / "plugin.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    # Ensure plugin never embeds mcp_config.json so user's global mcp_config.json stays authoritative
    stale_mcp = dest / "mcp_config.json"
    if stale_mcp.exists():
        stale_mcp.unlink()

    # 2. Assets
    assets_dir = dest / "assets"
    assets_dir.mkdir(exist_ok=True)
    (assets_dir / "logo.svg").write_text(_LOGO_SVG, encoding="utf-8")

    # 3. Skills (sync .agents/skills/plc-* cleanly)
    dst_skills = dest / "skills"
    if dst_skills.exists():
        shutil.rmtree(dst_skills)
    dst_skills.mkdir(parents=True, exist_ok=True)

    installed_skills: list[str] = []
    for skill_dir in sorted(p for p in src_skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()):
        shutil.copytree(skill_dir, dst_skills / skill_dir.name)
        installed_skills.append(skill_dir.name)

    # 4. User-facing PLC subagents (exclude repo-dev mcp-qa-tester)
    dst_agents = dest / "agents"
    if dst_agents.exists():
        shutil.rmtree(dst_agents)
    dst_agents.mkdir(parents=True, exist_ok=True)

    installed_agents: list[str] = []
    for fname in USER_AGENT_FILES:
        src_agent = src_agents_dir / fname
        if src_agent.is_file():
            shutil.copy2(src_agent, dst_agents / fname)
            installed_agents.append(fname)

    # 5. Rules (Part 2 & Part 3 usage/CP1E hardware rules, plain Markdown without frontmatter)
    dst_rules = dest / "rules"
    dst_rules.mkdir(parents=True, exist_ok=True)
    (dst_rules / "AGENTS.md").write_text(_extract_usage_rules(root), encoding="utf-8")

    return {
        "plugin_dir": str(dest),
        "version": version,
        "skills": installed_skills,
        "agents": installed_agents,
        "rules": [str(dst_rules / "AGENTS.md")],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install the CX-Programmer PLC Toolkit Antigravity plugin globally.")
    parser.add_argument(
        "--target-dir",
        default=None,
        help="Optional destination plugin directory (default: ~/.gemini/config/plugins/cx-programmer).",
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress human-readable summary output.")
    args = parser.parse_args(argv)

    summary = install_plugin(
        target_dir=Path(args.target_dir) if args.target_dir else None,
    )
    if not args.quiet:
        print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
