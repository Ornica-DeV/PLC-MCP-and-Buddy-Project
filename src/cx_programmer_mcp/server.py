"""MCP server for Omron CX-Programmer offline PLC engineering (.cxp, .cxt, mnemonics, symbols, ST)."""

from __future__ import annotations

import atexit
import json
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, ValidationError

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as _MCPServer

from cx_programmer_mcp import __version__
from cx_programmer_mcp.addressing import (
    MEMORY_AREAS,
    SYSTEM_FLAGS,
    detect_address_overlaps,
    parse_address,
)
from cx_programmer_mcp.cxp_codec import CxpDecompressionError
from cx_programmer_mcp.cxt_parser import (
    audit_project,
    export_companion_files,
    export_project_markdown,
    load_cxt_file,
    search_cxt_project,
    unpack_cxp_text,
)
from cx_programmer_mcp.exam_rules import check_exam_rules
from cx_programmer_mcp.live_ui import LiveHudServer
from cx_programmer_mcp.mnemonics import (
    INSTRUCTION_SPEC,
    format_cxp_clipboard,
    generate_pattern,
    parse_mnemonics,
    render_ladder_ascii,
    validate_mnemonics,
)
from cx_programmer_mcp.models import CxtProject, IOUnit, Program, Rung, Section, SymbolEntry
from cx_programmer_mcp.simulator import simulate_ladder
from cx_programmer_mcp.st_tools import generate_st_fb, lint_st_code
from cx_programmer_mcp.study_buddy import (
    get_active_session,
    start_session,
    stop_session,
)
from cx_programmer_mcp.symbols import (
    build_cross_reference,
    format_symbol_table,
    parse_symbol_table,
    validate_symbols,
)

_SERVER_INSTRUCTIONS = (
    "Engineering and Real-Time Study Buddy tools for Omron CX-Programmer (CJ/CS/CP series): "
    "natively inspect, unpack, search, audit, cross-reference, document, and generate "
    ".cxp and .cxt projects, ladder mnemonics, symbol tables, Structured Text Function Blocks, "
    "CP1E exam-rule linting, virtual pneumatic rig simulation, and a live Socratic Study Buddy HUD."
)

atexit.register(stop_session)

try:
    mcp = _MCPServer(
        "CX-Programmer MCP",
        version=__version__,
        instructions=_SERVER_INSTRUCTIONS,
    )
except TypeError:
    mcp = _MCPServer(
        "CX-Programmer MCP",
        instructions=_SERVER_INSTRUCTIONS,
    )

DEFAULT_CXP_PATHS = [
    r"C:\Program Files (x86)\OMRON\CX-One\CX-Programmer\CX-P.exe",
    r"C:\Program Files\OMRON\CX-One\CX-Programmer\CX-P.exe",
]


def _dump(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


def _err(message: str, **extra: Any) -> str:
    payload: dict[str, Any] = {"error": message}
    payload.update(extra)
    return _dump(payload)


def _safe_load_project(file_path: str) -> tuple[CxtProject | None, str | None]:
    try:
        return load_cxt_file(file_path), None
    except (FileNotFoundError, IsADirectoryError, PermissionError, ValueError, CxpDecompressionError, OSError) as exc:
        return None, str(exc)


def _load_rungs_and_symbols(
    file_path: str | None,
    mnemonic_text: str | None,
) -> tuple[list[Rung], list[SymbolEntry], str | None]:
    """Load ladder rungs + symbols from either a .cxp/.cxt file or raw mnemonic text."""
    if file_path and file_path.strip():
        project, err = _safe_load_project(file_path)
        if err or project is None:
            return [], [], err or "Failed to load project file."
        rungs: list[Rung] = []
        symbols: list[SymbolEntry] = list(project.global_symbols)
        for prog in project.programs:
            symbols.extend(prog.local_symbols)
            for sec in prog.sections:
                symbols.extend(sec.local_symbols)
                if sec.kind == "ladder":
                    rungs.extend(sec.rungs)
        return rungs, symbols, None
    if mnemonic_text is not None and mnemonic_text.strip():
        return parse_mnemonics(mnemonic_text), [], None
    return [], [], "Provide either 'file_path' (.cxp/.cxt) or 'mnemonic_text'."


# ---------------------------------------------------------------------------
# 1. Address & Memory Area Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def parse_omron_addresses(
    addresses: Annotated[
        list[str],
        Field(description="List of Omron addresses, system flags (P_*), or constants (#BCD, &UINT, +INT, REAL) to parse."),
    ],
) -> str:
    """Parse and validate one or more Omron PLC addresses, constants, or system flags.

    Supports CIO (0.00, CIO100), W, H, A, D, EM (E0_100), T/C, IR/DR (,IR0+, DR0,IR0),
    P_* system flags, and constants (#BCD, &UINT, +INT, REAL).
    """
    results = [parse_address(addr).model_dump() for addr in addresses]
    return _dump({"count": len(results), "results": results})


@mcp.tool()
def check_address_overlaps(
    entries: Annotated[
        list[dict[str, str]],
        Field(description="List of dicts with keys 'name', 'address', and optional 'data_type' (e.g. BOOL, INT, REAL, DINT)."),
    ],
) -> str:
    """Check a list of {name, address, data_type} entries for memory collisions and bit/word overlaps.

    Catches exact duplicates, bit-vs-word collisions (e.g. W0 vs W0.01), and multi-word
    overlaps (e.g. DINT/REAL at D100 overlapping D101).
    """
    tuples = [
        (e.get("name", f"Entry_{i}"), e.get("address", ""), e.get("data_type", "BOOL"))
        for i, e in enumerate(entries)
    ]
    overlaps = detect_address_overlaps(tuples)
    return _dump({"overlap_count": len(overlaps), "overlaps": overlaps})


# ---------------------------------------------------------------------------
# 2. Ladder Mnemonic Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def parse_and_validate_mnemonics(
    mnemonic_text: Annotated[str, Field(description="Omron ladder mnemonic text (spaced or compact CX-P format).")],
    section: Annotated[str, Field(description="Logical section name attached to parsed rungs.")] = "Main",
) -> str:
    """Parse Omron CX-Programmer ladder mnemonics into rungs and run full validation.

    Checks syntax, operand counts, address ranges, BCD vs binary timers (TIM vs TIMX),
    IL/ILC & JMP/JME pairing, duplicate coils, mixed OUT+SET/RSET, unbreakable latches,
    and adjacent-rung scan-order deadlocks.
    """
    rungs = parse_mnemonics(mnemonic_text, section=section)
    issues = validate_mnemonics(rungs)
    return _dump(
        {
            "section": section,
            "rung_count": len(rungs),
            "instruction_count": sum(len(r.instructions) for r in rungs),
            "error_count": sum(1 for i in issues if i.severity == "error"),
            "warning_count": sum(1 for i in issues if i.severity == "warning"),
            "issues": [i.model_dump() for i in issues],
            "rungs": [r.model_dump() for r in rungs],
        }
    )


@mcp.tool()
def render_ladder_diagram(
    mnemonic_text: Annotated[str, Field(description="Omron ladder mnemonic text to render as ASCII.")],
    section: Annotated[str, Field(description="Section label for the parsed rungs.")] = "Main",
) -> str:
    """Render Omron ladder mnemonic code as a readable ASCII ladder diagram."""
    rungs = parse_mnemonics(mnemonic_text, section=section)
    return render_ladder_ascii(rungs)


@mcp.tool()
def format_mnemonics_for_cxp(
    mnemonic_text: Annotated[str, Field(description="Omron ladder mnemonic text to format.")],
    include_comments: Annotated[
        bool,
        Field(description="Set False (default) for direct Ctrl+V paste into CX-Programmer Mnemonic View."),
    ] = False,
) -> str:
    """Format mnemonic code into tab-separated text ready to paste into CX-Programmer's Mnemonic View."""
    rungs = parse_mnemonics(mnemonic_text)
    return format_cxp_clipboard(rungs, include_comments=include_comments)


@mcp.tool()
def generate_ladder_pattern(
    pattern: Annotated[
        str,
        Field(
            description=(
                "Pattern name: start_stop_latch, motor_starter, on_delay_timer, off_delay_timer, "
                "counter, one_shot_toggle, analog_alarm, or scaling."
            )
        ),
    ],
    params: Annotated[
        dict[str, str] | None,
        Field(description="Optional address/preset overrides for the chosen pattern."),
    ] = None,
) -> str:
    """Generate CX-Programmer mnemonic code, validated issues, ASCII preview, and suggested symbols for a PLC pattern."""
    try:
        code, syms = generate_pattern(pattern, params or {})
    except ValueError as exc:
        return _err(str(exc))

    rungs = parse_mnemonics(code)
    mnemonic_issues = [i.model_dump() for i in validate_mnemonics(rungs) if i.code != "MISSING_END"]
    sym_objs = [SymbolEntry(**s) for s in syms]
    sym_issues, overlaps = validate_symbols(sym_objs)
    return _dump(
        {
            "pattern": pattern,
            "mnemonics_clipboard": format_cxp_clipboard(rungs, include_comments=False),
            "mnemonics_commented": code,
            "ascii_ladder": render_ladder_ascii(rungs),
            "symbols_tsv": format_symbol_table(sym_objs, fmt="tsv", include_header=False),
            "symbols": syms,
            "validation_issues": mnemonic_issues + [i.model_dump() for i in sym_issues],
            "overlaps": overlaps,
        }
    )


# ---------------------------------------------------------------------------
# 3. Symbol Table & Cross-Reference Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def parse_and_validate_symbols(
    symbol_text: Annotated[str, Field(description="Symbol table text in TSV (CX-P clipboard) or CSV format.")],
    delimiter: Annotated[
        str | None,
        Field(description="Optional single-character column delimiter; omit to auto-detect tab vs comma."),
    ] = None,
) -> str:
    """Parse a CX-Programmer symbol table (TSV clipboard or CSV) and validate names, types, addresses, and overlaps."""
    try:
        syms = parse_symbol_table(symbol_text, delimiter=delimiter)
    except ValueError as exc:
        return _err(str(exc))

    issues, overlaps = validate_symbols(syms)
    return _dump(
        {
            "symbol_count": len(syms),
            "error_count": sum(1 for i in issues if i.severity == "error"),
            "warning_count": sum(1 for i in issues if i.severity == "warning"),
            "overlaps": overlaps,
            "issues": [i.model_dump() for i in issues],
            "symbols": [s.model_dump() for s in syms],
        }
    )


@mcp.tool()
def generate_symbol_table(
    symbols: Annotated[
        list[dict[str, str]],
        Field(description="List of symbol dicts containing 'name', 'data_type', 'address', and optional 'comment'/'scope'."),
    ],
    output_format: Annotated[str, Field(description="Output format: 'tsv' (default for CX-P Ctrl+V) or 'csv'.")] = "tsv",
    include_header: Annotated[
        bool,
        Field(description="Include column header row (use False for direct paste into CX-Programmer Symbol Table)."),
    ] = False,
) -> str:
    """Validate and format a list of {name, data_type, address, comment} dicts into CX-Programmer TSV or CSV."""
    sym_objs: list[SymbolEntry] = []
    for idx, s in enumerate(symbols):
        if "name" not in s:
            return _err(f"Symbol entry at index {idx} is missing required key 'name'.")
        sym_objs.append(
            SymbolEntry(
                name=s["name"],
                data_type=s.get("data_type", "BOOL"),
                address=s.get("address", ""),
                comment=s.get("comment", ""),
                scope=s.get("scope", "Global"),
            )
        )

    try:
        formatted = format_symbol_table(sym_objs, fmt=output_format, include_header=include_header)
    except ValueError as exc:
        return _err(str(exc))

    issues, overlaps = validate_symbols(sym_objs)
    return _dump(
        {
            "format": output_format.strip().lower(),
            "symbol_count": len(sym_objs),
            "issues": [i.model_dump() for i in issues],
            "overlaps": overlaps,
            "table_text": formatted,
        }
    )


@mcp.tool()
def cross_reference_mnemonics(
    mnemonic_text: Annotated[str, Field(description="Omron ladder mnemonic text.")],
    symbol_table_text: Annotated[str, Field(description="Optional TSV/CSV symbol table text.")] = "",
) -> str:
    """Cross-reference addresses and symbols in mnemonic logic.

    Reports every read/write location, duplicate coils, unused symbols, and undocumented addresses.
    """
    rungs = parse_mnemonics(mnemonic_text)
    syms = parse_symbol_table(symbol_table_text) if symbol_table_text.strip() else []
    return _dump(build_cross_reference(rungs, syms))


# ---------------------------------------------------------------------------
# 4. CXP / CXT Project File Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def unpack_cxp_to_cxt(
    cxp_file_path: Annotated[str, Field(description="Path to an Omron CX-Programmer .cxp binary project file.")],
    output_cxt_path: Annotated[
        str | None,
        Field(description="Optional destination path to save the unpacked .cxt text; omit to return text directly."),
    ] = None,
) -> str:
    """Decompress a native Omron .cxp binary project (PKWARE DCL) into plain-text CX-Programmer .cxt format."""
    try:
        text = unpack_cxp_text(cxp_file_path)
    except (FileNotFoundError, IsADirectoryError, PermissionError, ValueError, CxpDecompressionError, OSError) as exc:
        return _err(str(exc))

    if output_cxt_path:
        try:
            out = Path(output_cxt_path)
            if out.exists() and out.is_dir():
                return _err(f"output_cxt_path is a directory, expected a file path: {output_cxt_path}")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
            return _dump(
                {
                    "source": str(cxp_file_path),
                    "saved_to": str(out),
                    "length_chars": len(text),
                    "line_count": len(text.splitlines()),
                }
            )
        except OSError as exc:
            return _err(f"Failed to write output_cxt_path '{output_cxt_path}': {exc}")

    return text


@mcp.tool()
def inspect_cxt_project(
    file_path: Annotated[str, Field(description="Path to an Omron CX-Programmer .cxp or .cxt project file.")],
) -> str:
    """Inspect a CX-Programmer .cxp or .cxt file and return PLC metadata, sections, symbols, overlaps, and full audit."""
    project, err = _safe_load_project(file_path)
    if err or project is None:
        return _err(err or "Failed to load project file.")

    audit = audit_project(project)
    rungs = audit["rungs"]
    syms = audit["symbols"]
    issues = audit["issues"]
    overlaps = audit["overlaps"]
    xref = audit["xref"]

    return _dump(
        {
            "file_path": project.file_path,
            "source_format": project.source_format,
            "cxp_version": project.cxp_version,
            "plc_name": project.plc_name,
            "device_type": project.device_type,
            "cpu_type": project.cpu_type,
            "network_type": project.network_type,
            "io_unit_count": len(project.io_table),
            "global_symbol_count": len(project.global_symbols),
            "total_symbol_count": len(syms),  # type: ignore[arg-type]
            "total_rung_count": len(rungs),  # type: ignore[arg-type]
            "programs": [
                {
                    "name": p.name,
                    "sections": [
                        {
                            "name": s.name,
                            "kind": s.kind,
                            "rung_count": len(s.rungs),
                            "st_lines": len(s.st_code.splitlines()) if s.st_code else 0,
                        }
                        for s in p.sections
                    ],
                }
                for p in project.programs
            ],
            "duplicate_coils": xref["duplicate_coils"],  # type: ignore[index]
            "overlaps": overlaps,
            "unused_symbol_count": len(xref["unused_symbols"]),  # type: ignore[index,arg-type]
            "unused_symbols": xref["unused_symbols"],  # type: ignore[index]
            "undocumented_addresses": xref["undocumented_addresses"],  # type: ignore[index]
            "validation_issues": [i.model_dump() for i in issues],  # type: ignore[union-attr]
        }
    )


@mcp.tool()
def search_cxt_file(
    file_path: Annotated[str, Field(description="Path to an Omron .cxp or .cxt project file.")],
    query: Annotated[str, Field(description="Case-insensitive substring to search across symbols, comments, rungs, and ST.")],
) -> str:
    """Search symbols, addresses, rung comments, instructions, and ST code inside a .cxp or .cxt project file."""
    project, err = _safe_load_project(file_path)
    if err or project is None:
        return _err(err or "Failed to load project file.")
    return _dump(search_cxt_project(project, query))


@mcp.tool()
def extract_cxt_section(
    file_path: Annotated[str, Field(description="Path to an Omron .cxp or .cxt project file.")],
    section_name: Annotated[str, Field(description="Case-insensitive name of the section to extract.")],
    render_ascii: Annotated[bool, Field(description="Include ASCII ladder diagram preview.")] = True,
) -> str:
    """Extract a specific section from a .cxp or .cxt project as clipboard-ready mnemonics (or ST) and optional ASCII ladder."""
    project, err = _safe_load_project(file_path)
    if err or project is None:
        return _err(err or "Failed to load project file.")

    for prog in project.programs:
        for sec in prog.sections:
            if sec.name.lower() == section_name.lower():
                if sec.kind == "st":
                    return _dump(
                        {
                            "program": prog.name,
                            "section": sec.name,
                            "kind": "st",
                            "st_code": sec.st_code,
                        }
                    )
                return _dump(
                    {
                        "program": prog.name,
                        "section": sec.name,
                        "kind": "ladder",
                        "rung_count": len(sec.rungs),
                        "mnemonics_clipboard": format_cxp_clipboard(sec.rungs, include_comments=False),
                        "mnemonics_commented": format_cxp_clipboard(sec.rungs, include_comments=True),
                        "ascii_ladder": render_ladder_ascii(sec.rungs) if render_ascii else "",
                    }
                )
    available = [s.name for p in project.programs for s in p.sections]
    return _err(f"Section '{section_name}' not found.", available_sections=available)


@mcp.tool()
def export_cxt_documentation(
    file_path: Annotated[str, Field(description="Path to an Omron .cxp or .cxt project file.")],
    output_markdown_path: Annotated[
        str | None,
        Field(description="Optional file path to save Markdown documentation; omit to return Markdown directly."),
    ] = None,
    include_ascii_ladder: Annotated[bool, Field(description="Render ladder sections as ASCII diagrams.")] = True,
) -> str:
    """Generate Markdown documentation for a .cxp or .cxt project (optionally saving to disk)."""
    project, err = _safe_load_project(file_path)
    if err or project is None:
        return _err(err or "Failed to load project file.")

    md = export_project_markdown(project, include_ascii_ladder=include_ascii_ladder)
    if output_markdown_path:
        try:
            out = Path(output_markdown_path)
            if out.exists() and out.is_dir():
                return _err(f"output_markdown_path is a directory, expected a file path: {output_markdown_path}")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(md, encoding="utf-8")
            return _dump({"saved_to": str(out), "length_chars": len(md)})
        except OSError as exc:
            return _err(f"Failed to write Markdown to '{output_markdown_path}': {exc}")
    return md


def _parse_symbol_dicts(symbols: list[dict[str, str]] | None) -> tuple[list[SymbolEntry], str | None]:
    """Convert raw MCP symbol dicts (including comment-only entries) into SymbolEntry objects."""
    sym_objs: list[SymbolEntry] = []
    for idx, s in enumerate(symbols or []):
        raw_name = str(s.get("name", ""))
        raw_addr = str(s.get("address", "")).strip()
        raw_comment = str(s.get("comment", "")).strip()
        if "name" not in s and not (raw_addr and raw_comment):
            return (
                [],
                f"Symbol entry at index {idx} is missing required key 'name' "
                "(or both 'address' and 'comment' for comment-only I/O entries).",
            )
        is_comment_only = (not raw_name.strip()) and bool(raw_addr)
        sym_objs.append(
            SymbolEntry(
                name=raw_name.strip(),
                data_type=s.get("data_type", "BOOL"),
                address=raw_addr,
                comment=raw_comment,
                scope=s.get("scope", "Global"),
                is_io_comment=is_comment_only,
            )
        )
    return sym_objs, None


def _compact_sim(sim: dict[str, Any]) -> dict[str, Any]:
    """Strip large animation keyframes from simulator output while keeping full diagnostics."""
    return {k: v for k, v in sim.items() if k != "keyframes"}


@mcp.tool()
def create_cxt_project(
    output_dir: Annotated[str, Field(description="Target directory where generated .cxt and companion files will be saved.")],
    plc_name: Annotated[str, Field(description="PLC name (sanitized for filenames).")] = "NewPLC1",
    device_type: Annotated[str, Field(description="Omron PLC series (e.g. CJ2M, CP1E, CP1L, CS1H).")] = "CJ2M",
    cpu_type: Annotated[str, Field(description="Omron CPU model (e.g. CPU31, N40, CPU67).")] = "CPU31",
    symbols: Annotated[
        list[dict[str, str]] | None,
        Field(description="Optional list of symbol dicts ({name, data_type, address, comment, scope}; name may be '' for comment-only I/O entries if address & comment are provided)."),
    ] = None,
    sections: Annotated[
        list[dict[str, str]] | None,
        Field(description="Optional list of section dicts ({name, kind: 'ladder'|'st', content})."),
    ] = None,
    io_units: Annotated[
        list[dict[str, Any]] | None,
        Field(description="Optional list of I/O unit dicts ({rack, slot, model, start_channel, description})."),
    ] = None,
    cxt_format: Annotated[
        str,
        Field(description="Output .cxt serialization format: 'omron_cxt' (default native CXProgVer 1.5 openable in CX-Programmer) or 'simplified'."),
    ] = "omron_cxt",
) -> str:
    """Create a structured .cxt project file plus CX-Programmer clipboard-ready symbol TSV and section mnemonic files."""
    if not output_dir.strip():
        return _err("output_dir cannot be empty.")

    sym_objs, sym_err = _parse_symbol_dicts(symbols)
    if sym_err:
        return _err(sym_err)

    io_objs: list[IOUnit] = []
    for idx, u in enumerate(io_units or []):
        try:
            io_objs.append(IOUnit(**u))
        except ValidationError as exc:
            return _err(f"Invalid io_units entry at index {idx}: {exc.errors()[0]['msg']}")

    sec_objs: list[Section] = []
    for sec in sections or []:
        kind = sec.get("kind", "ladder").strip().lower()
        if kind not in ("ladder", "st"):
            return _err(f"Unsupported section kind '{kind}' for section '{sec.get('name', 'Main')}'. Use 'ladder' or 'st'.")
        name = sec.get("name", "Main")
        content = sec.get("content", "")
        if kind == "st":
            sec_objs.append(Section(name=name, kind="st", st_code=content))
        else:
            sec_objs.append(Section(name=name, kind="ladder", rungs=parse_mnemonics(content, section=name)))

    project = CxtProject(
        plc_name=plc_name,
        device_type=device_type,
        cpu_type=cpu_type,
        global_symbols=sym_objs,
        io_table=io_objs,
        programs=[Program(name="NewProgram1", sections=sec_objs)],
    )
    try:
        written = export_companion_files(project, output_dir, cxt_format=cxt_format)
    except (ValueError, OSError) as exc:
        return _err(f"Failed to write project files: {exc}")

    audit = audit_project(project)
    return _dump(
        {
            "plc_name": plc_name,
            "cxt_format": cxt_format.strip().lower(),
            "written_files": written,
            "overlaps": audit["overlaps"],
            "validation_issues": [i.model_dump() for i in audit["issues"]],  # type: ignore[union-attr]
        }
    )


@mcp.tool()
def build_verified_cxt(
    output_dir: Annotated[str, Field(description="Target directory where verified .cxt file will be saved.")],
    mnemonic_text: Annotated[str, Field(description="Omron ladder mnemonic text for Section1.")],
    plc_name: Annotated[str, Field(description="PLC name (sanitized into output filename <plc_name>.cxt).")] = "NewPLC1",
    device_type: Annotated[str, Field(description="Omron PLC series (default CP1E).")] = "CP1E",
    cpu_type: Annotated[str, Field(description="Omron CPU model (e.g. N40 or E40).")] = "N40",
    symbols: Annotated[
        list[dict[str, str]] | None,
        Field(description="Optional list of symbol dicts ({name, data_type, address, comment}; use '' name for CP1E comment-only entries)."),
    ] = None,
    profile: Annotated[
        str,
        Field(description="CP1E constraint profile: 'cp1e_simple' (default), 'cp1e_strict', 'cp1e_work_bits', or 'open'."),
    ] = "cp1e_simple",
    allowed_work_bits: Annotated[
        str | list[str] | None,
        Field(description="Optional work-bit allowlist for 'cp1e_work_bits' or opt-in trapped-signal 'cp1e_simple' mode."),
    ] = None,
    rig_preset: Annotated[
        str,
        Field(description="Virtual CP1E panel pinout preset: 'cp1e_ab_da_c_sa', 'cp1e_abc_da', or 'cp1e_full_panel'."),
    ] = "cp1e_ab_da_c_sa",
    exam_preset: Annotated[
        str,
        Field(description="Simulation verification preset: 'simple' (default), 'freeform', 'problem_x', 'problem_m1', 'full_panel', or 'open'."),
    ] = "simple",
    io_map: Annotated[
        dict[str, str] | str | None,
        Field(description="Optional custom bench I/O overrides as dict, inline JSON, or path to bench_io.json."),
    ] = None,
    press_start_at: Annotated[
        float,
        Field(description="Simulated time in seconds when PB_START (SW4) is pressed."),
    ] = 0.5,
    press_reset_at: Annotated[
        float | None,
        Field(description="Optional simulated time in seconds when PB_RST (SW5) is pressed in the main simulation."),
    ] = None,
    test_mid_cycle_reset_at: Annotated[
        float | None,
        Field(description="Optional timestamp (s) for a second simulation checking mid-cycle PB_RST home recovery."),
    ] = None,
    max_seconds: Annotated[
        float,
        Field(description="Total simulated duration in seconds (1.0 to 120.0)."),
    ] = 35.0,
    cxt_format: Annotated[
        str,
        Field(description="Output .cxt format: 'omron_cxt' (default native CXProgVer 1.5) or 'simplified'."),
    ] = "omron_cxt",
    write_companions: Annotated[
        bool,
        Field(description="If True, also write _symbols.tsv and _mnemonics.txt alongside the .cxt (default False)."),
    ] = False,
    allow_warnings: Annotated[
        bool,
        Field(description="Atomic Safety Gate: False (default) blocks writing on ANY error or warning; True blocks only hard errors/failed exam checks."),
    ] = False,
) -> str:
    """1-shot validate, check CP1E rules, simulate (plus optional mid-cycle reset), and atomically export a verified .cxt."""
    if not output_dir.strip():
        return _err("output_dir cannot be empty.")
    if not mnemonic_text.strip():
        return _err("mnemonic_text cannot be empty.")

    fmt = cxt_format.strip().lower()
    if fmt not in ("omron_cxt", "simplified"):
        return _err(f"Unsupported cxt_format '{cxt_format}'. Use 'omron_cxt' or 'simplified'.")

    sym_objs, sym_err = _parse_symbol_dicts(symbols)
    if sym_err:
        return _err(sym_err)

    sym_issues, overlaps = validate_symbols(sym_objs) if sym_objs else ([], [])
    rungs = parse_mnemonics(mnemonic_text, section="Section1")
    if not rungs:
        return _err("No ladder rungs parsed from mnemonic_text.")

    mnemonic_issues = validate_mnemonics(rungs)
    try:
        rule_res = check_exam_rules(
            rungs,
            symbols=sym_objs,
            profile=profile,
            allowed_work_bits=allowed_work_bits,
            rig_preset=rig_preset,
            io_map=io_map,
        )
        clamped_seconds = max(1.0, min(120.0, float(max_seconds)))
        sim_res = simulate_ladder(
            rungs,
            symbols=sym_objs,
            rig_preset=rig_preset,
            exam_preset=exam_preset,
            press_start_at=float(press_start_at),
            press_reset_at=float(press_reset_at) if press_reset_at is not None else None,
            max_seconds=clamped_seconds,
            io_map=io_map,
        )
        mid_sim_res: dict[str, Any] | None = None
        if test_mid_cycle_reset_at is not None:
            mid_seconds = min(clamped_seconds, max(float(test_mid_cycle_reset_at) + 6.0, 10.0))
            mid_sim_res = simulate_ladder(
                rungs,
                symbols=sym_objs,
                rig_preset=rig_preset,
                exam_preset=exam_preset,
                press_start_at=float(press_start_at),
                press_reset_at=float(test_mid_cycle_reset_at),
                max_seconds=mid_seconds,
                io_map=io_map,
            )
    except ValueError as exc:
        return _err(str(exc))

    error_issues: list[dict[str, Any]] = []
    warning_issues: list[dict[str, Any]] = []

    def _bucket(src: str, issue: dict[str, Any]) -> None:
        sev = issue.get("severity", "warning")
        entry = {"source": src, **issue}
        if sev == "error":
            error_issues.append(entry)
        elif sev == "warning":
            warning_issues.append(entry)

    for mi in mnemonic_issues:
        _bucket("mnemonics", mi.model_dump())
    for si in sym_issues:
        _bucket("symbols", si.model_dump())
    for ov in overlaps:
        error_issues.append({"source": "overlaps", "severity": "error", "code": "MEMORY_OVERLAP", **ov})
    for ri in rule_res["issues"]:
        _bucket("exam_rules", ri)
    for fi in sim_res["faults"]:
        _bucket("simulation", fi)
    for chk in sim_res.get("exam_checks", []):
        if not chk.get("passed"):
            error_issues.append({"source": "exam_check", "severity": "error", "code": "EXAM_CHECK_FAILED", **chk})
    if mid_sim_res is not None:
        for fi in mid_sim_res["faults"]:
            _bucket("mid_cycle_reset_simulation", fi)
        for chk in mid_sim_res.get("exam_checks", []):
            if not chk.get("passed"):
                error_issues.append({"source": "mid_cycle_exam_check", "severity": "error", "code": "EXAM_CHECK_FAILED", **chk})

    blocking_issues = list(error_issues) if allow_warnings else (list(error_issues) + list(warning_issues))
    gate_passed = len(blocking_issues) == 0

    written: dict[str, str] = {}
    if gate_passed:
        project = CxtProject(
            plc_name=plc_name,
            device_type=device_type,
            cpu_type=cpu_type,
            global_symbols=sym_objs,
            programs=[Program(name="NewProgram1", sections=[Section(name="Section1", kind="ladder", rungs=rungs)])],
        )
        try:
            written = export_companion_files(
                project,
                output_dir,
                cxt_format=fmt,
                write_companions=write_companions,
            )
        except (ValueError, OSError) as exc:
            return _err(f"Failed to write verified .cxt project: {exc}")

    return _dump(
        {
            "plc_name": plc_name,
            "cxt_format": fmt,
            "gate_passed": gate_passed,
            "written": gate_passed,
            "written_files": written,
            "profile": rule_res["profile"],
            "rig_preset": rule_res["rig_preset"],
            "simplicity": rule_res["simplicity"],
            "rung_count": len(rungs),
            "error_count": len(error_issues),
            "warning_count": len(warning_issues),
            "blocking_issues": blocking_issues,
            "mnemonic_issues": [i.model_dump() for i in mnemonic_issues],
            "symbol_issues": [i.model_dump() for i in sym_issues],
            "overlaps": overlaps,
            "exam_rule_issues": rule_res["issues"],
            "simulation": _compact_sim(sim_res),
            "mid_cycle_reset_simulation": _compact_sim(mid_sim_res) if mid_sim_res is not None else None,
        }
    )


@mcp.tool()
def open_in_cx_programmer(
    file_path: Annotated[str, Field(description="Path to an existing .cxp or .cxt project file to open in CX-P.exe.")],
) -> str:
    """Launch Omron CX-Programmer (CX-P.exe) on Windows to open a .cxp or .cxt project file."""
    if not file_path.strip():
        return _err("file_path cannot be empty.")
    target = Path(file_path)
    if not target.exists() or target.is_dir():
        return _err(f"Project file does not exist: {file_path}")

    cxp_exe = os.environ.get("CX_PROGRAMMER_EXE")
    if not cxp_exe:
        if sys.platform != "win32":
            return _err(
                "Omron CX-Programmer (CX-P.exe) is Windows-only. All offline MCP inspection, simulation, exam-rule, and Study Buddy tools work natively on macOS and Linux; set CX_PROGRAMMER_EXE only if launching via a custom wrapper/VM.",
                platform=sys.platform,
            )
        for candidate in DEFAULT_CXP_PATHS:
            if Path(candidate).exists():
                cxp_exe = candidate
                break

    if not cxp_exe or not Path(cxp_exe).exists():
        return _err(
            "CX-P.exe not found. Set CX_PROGRAMMER_EXE environment variable to its path.",
            checked_paths=DEFAULT_CXP_PATHS,
        )

    subprocess.Popen([cxp_exe, str(target)], close_fds=True)
    return _dump({"status": "launched", "executable": cxp_exe, "file": str(target)})


# ---------------------------------------------------------------------------
# 5. Structured Text (ST) & Function Block Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def generate_st_function_block(
    template: Annotated[
        str,
        Field(description="Template name: analog_scale, motor_control, debounce, alarm_hysteresis, or moving_average."),
    ],
    fb_name: Annotated[str | None, Field(description="Optional custom IEC identifier for the Function Block.")] = None,
) -> str:
    """Generate an Omron CX-Programmer Structured Text Function Block (variable declarations + ST body)."""
    try:
        result = generate_st_fb(template, fb_name=fb_name)
    except ValueError as exc:
        return _err(str(exc))
    issues = lint_st_code(result["st_body"])
    result["lint_issues"] = [i.model_dump() for i in issues]
    return _dump(result)


@mcp.tool()
def lint_structured_text(
    st_code: Annotated[str, Field(description="IEC 61131-3 Structured Text code to check for CX-Programmer compatibility.")],
) -> str:
    """Lint Omron CX-Programmer IEC 61131-3 Structured Text code for syntax and compatibility issues."""
    issues = lint_st_code(st_code)
    return _dump(
        {
            "error_count": sum(1 for i in issues if i.severity == "error"),
            "warning_count": sum(1 for i in issues if i.severity == "warning"),
            "issues": [i.model_dump() for i in issues],
        }
    )


# ---------------------------------------------------------------------------
# 6. Real-Time Study Buddy, CP1E Exam Linter & Virtual Simulator Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def check_cp1e_exam_rules(
    file_path: Annotated[
        str | None,
        Field(description="Optional path to an Omron .cxp or .cxt project file."),
    ] = None,
    mnemonic_text: Annotated[
        str | None,
        Field(description="Optional raw Omron ladder mnemonic text (used when file_path is omitted)."),
    ] = None,
    profile: Annotated[
        str,
        Field(description="Constraint profile: 'cp1e_strict' (no internal bits), 'cp1e_simple' (minimal NO/NC with SET/RSET/OUT/TIM/CNT), 'cp1e_work_bits' (allows W bits), or 'open' (safety only)."),
    ] = "cp1e_strict",
    allowed_work_bits: Annotated[
        str | list[str] | None,
        Field(description="Optional work-bit allowlist for 'cp1e_work_bits' or opt-in trapped-signal 'cp1e_simple' mode (e.g. 'W0.00-W0.07')."),
    ] = None,
    rig_preset: Annotated[
        str,
        Field(description="Panel pinout preset for safety interlock checks: 'cp1e_ab_da_c_sa', 'cp1e_abc_da', or 'cp1e_full_panel'."),
    ] = "cp1e_ab_da_c_sa",
    io_map: Annotated[
        dict[str, str] | str | None,
        Field(description="Optional custom bench I/O overrides as dict (e.g. {'SOL3': '100.00', 'SOL4': '100.04'}), inline JSON, or path to bench_io.json."),
    ] = None,
) -> str:
    """Validate ladder logic against CP1E-N40/E40 lab constraints and pneumatic rig safety interlocks."""
    rungs, symbols, err = _load_rungs_and_symbols(file_path, mnemonic_text)
    if err:
        return _err(err)
    try:
        res = check_exam_rules(
            rungs,
            symbols=symbols,
            profile=profile,
            allowed_work_bits=allowed_work_bits,
            rig_preset=rig_preset,
            io_map=io_map,
        )
    except ValueError as exc:
        return _err(str(exc))
    return _dump(res)


@mcp.tool()
def simulate_pneumatic_ladder(
    file_path: Annotated[
        str | None,
        Field(description="Optional path to an Omron .cxp or .cxt project file."),
    ] = None,
    mnemonic_text: Annotated[
        str | None,
        Field(description="Optional raw Omron ladder mnemonic text (used when file_path is omitted)."),
    ] = None,
    rig_preset: Annotated[
        str,
        Field(description="Virtual bench preset: 'cp1e_ab_da_c_sa' (A/B DA, C SA), 'cp1e_abc_da' (3 DA), or 'cp1e_full_panel' (5 cyl: 2 spring + 3 bistable)."),
    ] = "cp1e_ab_da_c_sa",
    exam_preset: Annotated[
        str,
        Field(description="Verification expectation: 'freeform', 'simple', 'problem_x', 'problem_m1', 'full_panel', or 'open'."),
    ] = "freeform",
    press_start_at: Annotated[
        float,
        Field(description="Simulated time in seconds when PB_START (SW4) is pressed."),
    ] = 0.5,
    press_reset_at: Annotated[
        float | None,
        Field(description="Optional simulated time in seconds when PB_RST (SW5) is pressed (auto-tested after LG ON in exam presets)."),
    ] = None,
    max_seconds: Annotated[
        float,
        Field(description="Total simulated duration in seconds (1.0 to 120.0)."),
    ] = 35.0,
    io_map: Annotated[
        dict[str, str] | str | None,
        Field(description="Optional custom bench I/O overrides as dict (e.g. {'SOL3': '100.00', 'LAMP1': '101.01'}), inline JSON, or path to bench_io.json."),
    ] = None,
) -> str:
    """Run deterministic Omron scan-cycle simulation against a virtual CP1E pneumatic cylinder rig."""
    rungs, symbols, err = _load_rungs_and_symbols(file_path, mnemonic_text)
    if err:
        return _err(err)
    clamped_seconds = max(1.0, min(120.0, float(max_seconds)))
    try:
        res = simulate_ladder(
            rungs,
            symbols=symbols,
            rig_preset=rig_preset,
            exam_preset=exam_preset,
            press_start_at=float(press_start_at),
            press_reset_at=float(press_reset_at) if press_reset_at is not None else None,
            max_seconds=clamped_seconds,
            io_map=io_map,
        )
    except ValueError as exc:
        return _err(str(exc))
    return _dump(res)


@mcp.tool()
def start_study_buddy(
    file_path: Annotated[str, Field(description="Path to an active .cxp or .cxt project file to watch on Ctrl+S.")],
    exam_preset: Annotated[
        str,
        Field(description="Exam mode preset: 'freeform', 'simple', 'problem_x', 'problem_m1', 'full_panel', or 'open'."),
    ] = "freeform",
    watch_clipboard: Annotated[
        bool,
        Field(description="Enable optional Ctrl+C mnemonic clipboard monitoring alongside Ctrl+S file watching."),
    ] = False,
    coach_mode: Annotated[
        str,
        Field(description="Coaching style: 'socratic' (default, progressive hints) or 'direct'."),
    ] = "socratic",
    launch_hud: Annotated[
        bool,
        Field(description="Start the floating Study Buddy HTTP/SSE live HUD side panel."),
    ] = True,
    hud_port: Annotated[
        int,
        Field(description="Local HTTP port for the HUD (0 selects an available port automatically)."),
    ] = 0,
    open_browser: Annotated[
        bool,
        Field(description="Automatically open the Study Buddy HUD URL in the default browser."),
    ] = False,
    rig_preset: Annotated[
        str | None,
        Field(description="Optional panel pinout override: 'cp1e_ab_da_c_sa', 'cp1e_abc_da', or 'cp1e_full_panel'."),
    ] = None,
    io_map: Annotated[
        dict[str, str] | str | None,
        Field(description="Optional custom bench I/O overrides as dict, inline JSON, or path to bench_io.json."),
    ] = None,
) -> str:
    """Start real-time Ctrl+S (and optional Ctrl+C) Study Buddy watching with Socratic coaching and live HUD."""
    try:
        session = start_session(
            file_path=file_path,
            exam_preset=exam_preset,
            watch_clipboard=watch_clipboard,
            coach_mode=coach_mode,
            rig_preset=rig_preset,
            io_map=io_map,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        return _err(str(exc))

    hud_url: str | None = None
    if launch_hud:
        hud = LiveHudServer(session, port=int(hud_port))
        hud_url = hud.start()
        session.attach_hud(hud)
        if open_browser:
            try:
                webbrowser.open(hud_url)
            except Exception:
                pass

    snap = session.get_snapshot(reveal_hint_tier=0, include_all_hints_for_hud=False)
    snap["hud_url"] = hud_url
    return _dump(snap)


@mcp.tool()
def get_study_buddy_status(
    reveal_hint_tier: Annotated[
        int,
        Field(description="Socratic hint tier to unlock (0 = nudges only, 1 = concept, 2 = signal focus, 3 = pattern)."),
    ] = 0,
) -> str:
    """Fetch the latest live Study Buddy snapshot, save diff, simulation status, and Socratic nudges."""
    session = get_active_session()
    if session is None:
        return _dump(
            {
                "active": False,
                "message": "No Study Buddy session is active. Call start_study_buddy(file_path) to begin.",
            }
        )
    snap = session.get_snapshot(reveal_hint_tier=reveal_hint_tier, include_all_hints_for_hud=False)
    if getattr(session, "_hud_server", None) is not None:
        snap["hud_url"] = session._hud_server.url
    return _dump(snap)


@mcp.tool()
def stop_study_buddy() -> str:
    """Stop the active Study Buddy file/clipboard watcher and shut down the Live HUD server."""
    stopped = stop_session()
    return _dump(
        {
            "stopped": stopped,
            "message": "Study Buddy session stopped." if stopped else "No Study Buddy session was running.",
        }
    )


# ---------------------------------------------------------------------------
# 7. MCP Resources & Prompts
# ---------------------------------------------------------------------------


@mcp.resource("cxp://reference/memory-areas")
def memory_areas_reference() -> str:
    """Reference table of Omron CJ/CS/CP memory areas and built-in system flags."""
    lines = ["# Omron CX-Programmer Memory Areas", ""]
    for area, (desc, retentive, max_ch, bit_ok) in MEMORY_AREAS.items():
        lines.append(
            f"- **{area}**: {desc} | Retentive: {'Yes' if retentive else 'No'} | "
            f"Max Ch: {max_ch} | Bit-addressable: {'Yes' if bit_ok else 'No'}"
        )
    lines.extend(["", "## Built-in System Flags (`P_*`)", ""])
    for flag, desc in SYSTEM_FLAGS.items():
        lines.append(f"- `{flag}`: {desc}")
    return "\n".join(lines)


@mcp.resource("cxp://reference/instructions")
def instructions_reference() -> str:
    """Reference list of supported Omron CX-Programmer ladder mnemonic instructions."""
    lines = ["# Omron CX-Programmer Ladder Instructions", ""]
    for op, (min_o, max_o, cat, write_idx) in sorted(INSTRUCTION_SPEC.items()):
        op_cnt = f"{min_o}" if min_o == max_o else f"{min_o}-{max_o}"
        lines.append(f"- `{op}` ({cat}) — Operands: {op_cnt}, Write indices: {list(write_idx)}")
    return "\n".join(lines)


@mcp.resource("cxp://study/live-status")
def study_live_status_resource() -> str:
    """Live JSON snapshot of the active Real-Time Study Buddy session (or idle status)."""
    session = get_active_session()
    if session is None:
        return _dump({"active": False, "message": "No active Study Buddy session."})
    snap = session.get_snapshot(reveal_hint_tier=0, include_all_hints_for_hud=False)
    if getattr(session, "_hud_server", None) is not None:
        snap["hud_url"] = session._hud_server.url
    return _dump(snap)


@mcp.prompt()
def review_plc_program(file_path: str) -> str:
    """Guided safety and quality review prompt for an Omron CX-Programmer .cxp or .cxt project."""
    return (
        f"Please audit the Omron CX-Programmer project at `{file_path}`:\n"
        "1. Call `inspect_cxt_project` (supports both .cxp and .cxt directly) to inspect hardware, sections, symbols, overlaps, and validation issues.\n"
        "2. Check for duplicate coils, unbreakable latches, scan-order deadlocks, memory overlaps, BCD vs binary timer/counter mismatches, and missing safety interlocks.\n"
        "3. Identify unused symbols, duplicate I/O comments, and undocumented memory addresses.\n"
        "4. Summarize findings grouped by Safety/Critical, Bugs/Warnings, and Documentation Improvements."
    )


@mcp.prompt()
def plc_buddy(file_path: str, exam_preset: str = "simple") -> str:
    """Launch the Real-Time Study Buddy Live HUD in Simple Mode with auto-detected CP1E pinout."""
    return (
        f"Start the Real-Time CP1E Study Buddy Live HUD for `{file_path}`:\n"
        "1. Call `inspect_cxt_project` on the target file to read its `GlobalVariables` pinout (`SW4/5`, `REED1-10`, `SOL1-8`, `LAMP1/2`), and check for a nearby `bench_io.json`.\n"
        f"2. Call `start_study_buddy(file_path=\"{file_path}\", exam_preset=\"{exam_preset}\", rig_preset=..., io_map=..., watch_clipboard=True, launch_hud=True, open_browser=True)`.\n"
        "3. Return the clickable `hud_url`, detected pinout, current snapshot summary (rungs, contacts, errors/warnings, simulation state, top Socratic nudge), and `Ctrl+S` workflow tip."
    )


@mcp.prompt()
def plc_solve(sequence_spec: str, style: str = "simple") -> str:
    """Convert a whiteboard timing diagram, FSM, or text pneumatic sequence into a native CXProgVer 1.5 .cxt."""
    return (
        f"Solve this Omron CP1E pneumatic sequence in `{style}` mode: {sequence_spec}\n"
        "1. Extract cylinders (double-acting vs single-acting), timer delays (`#BCD` 0.1s units), loop counts (`CNT`), Done hold behavior, and `PB_RST` reset requirements.\n"
        "2. Resolve CP1E I/O addresses via `parse_omron_addresses` (or custom `io_map` if provided).\n"
        "3. Design minimal-contact ladder rungs (`<= 4` contacts/rung, clean `SET`/`RSET` + `TIM`/`CNT`, zero internal bits by default unless trapped signal).\n"
        "4. Call `build_verified_cxt` ONCE to atomically validate mnemonics + `cp1e_simple` rules, simulate full cycle (`press_reset_at`) + mid-cycle reset (`test_mid_cycle_reset_at`), and export native `CXProgVer:=\"1.5\"` `.cxt` when clean.\n"
        "5. Explain the verified ladder logic rung-by-rung and share CX-Programmer opening steps."
    )


@mcp.prompt()
def plc_simplify(file_path: str) -> str:
    """Refactor an over-interlocked .cxp or .cxt ladder program into minimal Simple Mode with equivalence proof."""
    return (
        f"Simplify the Omron ladder program at `{file_path}` into clean Simple Mode (`cp1e_simple`):\n"
        "1. Run `inspect_cxt_project`, `check_cp1e_exam_rules(profile=\"cp1e_simple\")`, and `simulate_pneumatic_ladder(exam_preset=\"simple\")` to capture baseline `simplicity` metrics and exact `events` timeline.\n"
        "2. Remove stacked `AND NOT` interlock clutter and redundant `AND NOT <opposing_coil>` contacts on `SET`+`RSET` rungs, targeting `<= 4` NO/NC contacts per rung using clean scan order.\n"
        "3. Call `build_verified_cxt` to validate (`0` errors, `0` warnings, `0` `SIMPLIFY_RUNG` info hints), prove post-Done + mid-cycle `PB_RST` equivalence, and atomically export native `CXProgVer:=\"1.5\"` `.cxt` (never modifying `.cxp` in place), then show Before vs After contact metrics."
    )


@mcp.prompt()
def plc_audit(file_path: str, profile: str = "cp1e_simple") -> str:
    """Run a full safety, exam-rule, contact-simplicity, and virtual pneumatic simulation audit."""
    return (
        f"Audit `{file_path}` thoroughly using profile `{profile}`:\n"
        "1. Call `inspect_cxt_project` (and `extract_cxt_section` if needed) to inspect metadata, overlaps, duplicate coils, unbreakable latches, scan-order deadlocks, and ST lint.\n"
        f"2. Auto-detect custom `io_map` from `GlobalVariables` / `bench_io.json` and call `check_cp1e_exam_rules(file_path=\"{file_path}\", profile=\"{profile}\", ...)`.\n"
        "3. Run `simulate_pneumatic_ladder` to detect runtime `SOLENOID_COLLISION`, `SPRING_CHATTER`, and `SEQUENCE_STALL`.\n"
        "4. Report findings grouped by Fatal/Safety Flaws, Rule & Simplicity Findings (including contact metrics), and Maintainability."
    )


@mcp.prompt()
def plc_io(request: str) -> str:
    """Configure custom CP1E trainer bench wiring (bench_io.json / io_map) or remap a .cxt file."""
    return (
        f"Handle custom Omron CP1E bench I/O mapping for: {request}\n"
        "1. Map panel aliases (`SW4`->`PB_START`, `SW5`->`PB_RST`, `REED1-10`, `SOL1-8`, `LAMP1`->`LG`, `LAMP2`->`LR`) and validate every bit with `parse_omron_addresses` (`0.00-0.11`/`1.00-1.11` inputs, `100.00-100.07`/`101.00-101.07` outputs).\n"
        "2. Either save/use a `bench_io.json` `io_map` override in `check_cp1e_exam_rules`, `simulate_pneumatic_ladder`, and `start_study_buddy`, or safely remap an existing `.cxt` via the 2-pass remapper script (never overwriting the original `.cxt` in place) and re-audit with `inspect_cxt_project`."
    )


@mcp.prompt()
def plc_practice(level: str = "2", mode: str = "timing_diagram") -> str:
    """Generate a CP1E pneumatic practice exercise (timing chart, FSM, or bug-hunt drill) or grade a solution."""
    return (
        f"Generate or grade an Omron CP1E-N40/E40 practice exercise (level={level}, mode={mode}):\n"
        "1. Verify any generated problem is solvable under `cp1e_simple` (or `cp1e_strict` when requested) using `simulate_pneumatic_ladder`.\n"
        "2. Present a clear diagram (timing spec / Mermaid `stateDiagram-v2` / bug-hunt `.cxt`), I/O pinout table, behavioral specs, and instruction rules without spoiling the ladder solution.\n"
        "3. If grading a student's `.cxp`/`.cxt`, inspect with `inspect_cxt_project`, `check_cp1e_exam_rules`, and `simulate_pneumatic_ladder` and offer progressive 3-tier hints on request."
    )


def main() -> None:
    """Entry point for the CX-Programmer MCP server (stdio transport)."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
