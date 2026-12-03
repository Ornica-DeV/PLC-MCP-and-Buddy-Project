"""Parser, auditor, searcher, documentation generator, and writer for Omron .cxp and .cxt files."""

from __future__ import annotations

from datetime import datetime
import re
from pathlib import Path

from cx_programmer_mcp.cxp_codec import CxpDecompressionError, decode_project_bytes
from cx_programmer_mcp.mnemonics import (
    format_cxp_clipboard,
    normalize_opcode,
    parse_mnemonics,
    render_ladder_ascii,
    validate_mnemonics,
)
from cx_programmer_mcp.models import (
    CxtProject,
    IOUnit,
    Instruction,
    Program,
    Rung,
    Section,
    SymbolEntry,
    ValidationIssue,
)
from cx_programmer_mcp.st_tools import lint_st_code
from cx_programmer_mcp.symbols import (
    build_cross_reference,
    format_symbol_table,
    validate_symbols,
)

# Simplified .cxt regexes
_RE_KV = re.compile(r"^([A-Za-z0-9_.\- ]+?)\s*[:=]\s*(.*)$")
_RE_SECTION_HEADER = re.compile(r"^(?:BEGIN\s+)?SECTION\s+(.+)$", re.IGNORECASE)
_RE_PROGRAM_HEADER = re.compile(r"^(?:BEGIN\s+)?PROGRAM\s+(.+)$", re.IGNORECASE)
_RE_PLC_HEADER = re.compile(r"^(?:BEGIN\s+)?PLC\s+(.+)$", re.IGNORECASE)
_RE_SYMBOL_LINE = re.compile(r"^SYMBOL\s+(.+)$", re.IGNORECASE)
_RE_IO_LINE = re.compile(r"^IO_UNIT\s+(.+)$", re.IGNORECASE)

# Omron native CXProgVer:="1.5" regexes
_RE_OMRON_QUOTED = re.compile(r'^([A-Za-z0-9_\[\]]+):="(.*)";$')
_RE_OMRON_MARKER = re.compile(r"^\$\?St\$Bk\?_#\[(\d+)\]$")
_RE_OMRON_LIST_START = re.compile(r"^BEGIN_LIST_\$#\[(\d+)\]$")
_RE_OMRON_LIST_END = re.compile(r"^END_LIST_\$#\[(\d+)\];?$")


def sanitize_filename(name: str, fallback: str = "PLC") -> str:
    """Sanitize a PLC/program/section name into a safe single-component filename."""
    cleaned = re.sub(r"[^A-Za-z0-9_\-]+", "_", name.strip()).strip("._-")
    return cleaned or fallback


def _parse_omron_config(config: str, project: CxtProject) -> None:
    """Extract DEV, CPU, and NET fields from an Omron PLC Config string."""
    m_dev = re.search(r"DEV:([^;\]]+)", config)
    if m_dev:
        project.device_type = m_dev.group(1).strip()
    m_cpu = re.search(r"CPU:([^;\]]+)", config)
    if m_cpu:
        project.cpu_type = m_cpu.group(1).strip()
    m_net = re.search(r"NET:([^;\]]+)", config)
    if m_net:
        project.network_type = m_net.group(1).strip()


def _parse_omron_variable_line(line: str, scope: str) -> SymbolEntry | None:
    """Parse a line from Omron's VariableList: Name,Address,DataType,Flags,Comment;"""
    raw = line.strip()
    if not raw:
        return None
    if raw.endswith(";"):
        raw = raw[:-1]
    parts = raw.split(",", 4)
    if len(parts) < 3:
        return None
    name = parts[0].strip()
    address = parts[1].strip()
    data_type = parts[2].strip().upper() or "BOOL"
    comment = parts[4].strip() if len(parts) > 4 else ""
    is_io_comment = (not name) and bool(address)
    return SymbolEntry(
        name=name,
        data_type=data_type,
        address=address,
        comment=comment,
        scope=scope,
        is_io_comment=is_io_comment,
    )


def _is_omron_native_cxt(text: str) -> bool:
    head = text[:512]
    return "CXProgVer:=" in head or "WrittenByCXPVersion:=" in head or "ResourceCount:=" in head


def _parse_omron_cxt(
    text: str,
    file_path: str | None = None,
    source_format: str = "omron_cxt",
) -> CxtProject:
    """Parse Omron's native CXProgVer:='1.5' project text format (from .cxp or real .cxt)."""
    project = CxtProject(
        file_path=file_path,
        source_format=source_format,  # type: ignore[arg-type]
    )
    lines = text.splitlines()
    n = len(lines)
    i = 0

    # Block stack tracks nesting: e.g. ["Resource", "PLC"], ["Resource", "Programs", "Program", "Sections", "Sec", "ProgramData", "R"]
    stack: list[str] = []
    pending_block_name: str | None = None
    pending_multiline_key: str | None = None

    current_program: Program | None = None
    current_section: Section | None = None
    current_rung_com = ""
    current_rung_sl = ""
    current_rung_atch: list[str] = []
    in_atch_cmts = False
    current_sec_type = 0

    def in_context(*names: str) -> bool:
        return len(stack) >= len(names) and all(
            stack[-len(names) + idx] == names[idx] for idx in range(len(names))
        )

    def read_sentinel_block(start_idx: int, sentinel: str) -> tuple[str, int]:
        """Read lines after opening sentinel until matching closing sentinel (standalone or inline)."""
        buf: list[str] = []
        idx = start_idx
        while idx < n:
            ln = lines[idx]
            if ln.strip() == sentinel:
                return "\n".join(buf), idx + 1
            if sentinel in ln:
                before = ln.split(sentinel, 1)[0]
                if before:
                    buf.append(before)
                return "\n".join(buf), idx + 1
            buf.append(ln.rstrip("\r"))
            idx += 1
        return "\n".join(buf), idx

    while i < n:
        raw_line = lines[i]
        line = raw_line.strip()
        i += 1
        if not line:
            continue

        # Multi-line sentinel block ($?St$Bk?_#[id])
        m_mark = _RE_OMRON_MARKER.match(line)
        if m_mark:
            sentinel = line
            block_content, i = read_sentinel_block(i, sentinel)
            key = pending_multiline_key or ""
            pending_multiline_key = None
            if key == "SL" and in_context("R"):
                current_rung_sl = block_content
            elif key == "Comment" and not stack:
                project.project_comment = block_content.strip()
            continue

        # Variable list block (BEGIN_LIST_$#[id] ... END_LIST_$#[id];)
        m_list = _RE_OMRON_LIST_START.match(line)
        if m_list:
            list_id = m_list.group(1)
            end_pat = f"END_LIST_$#[{list_id}]"
            is_var_list = pending_multiline_key == "VariableList"
            pending_multiline_key = None
            is_global = "GlobalVariables" in stack
            is_local = "LocalVariables" in stack
            while i < n:
                ln = lines[i].strip()
                i += 1
                if ln.startswith(end_pat):
                    break
                if is_var_list and (is_global or is_local):
                    scope = "Local" if is_local else "Global"
                    sym = _parse_omron_variable_line(ln, scope=scope)
                    if sym is not None:
                        if is_local and current_program is not None:
                            current_program.local_symbols.append(sym)
                        else:
                            project.global_symbols.append(sym)
            continue

        # Block opening: `Key:=` followed by `BEGIN` on the next line
        if line.endswith(":="):
            pending_block_name = line[:-2].strip()
            pending_multiline_key = pending_block_name
            continue

        if line == "BEGIN":
            blk = re.sub(r"\[\d+\]$", "", pending_block_name or "BLOCK")
            pending_block_name = None
            pending_multiline_key = None
            stack.append(blk)

            if blk == "Program":
                current_program = Program(name=f"Program{len(project.programs) + 1}")
                project.programs.append(current_program)
            elif blk == "Sec":
                if current_program is None:
                    current_program = Program(name="NewProgram1")
                    project.programs.append(current_program)
                current_section = Section(name=f"Section{len(current_program.sections) + 1}", kind="ladder")
                current_program.sections.append(current_section)
                current_sec_type = 0
            elif blk == "R":
                current_rung_com = ""
                current_rung_sl = ""
                current_rung_atch = []
            elif blk == "AtchCmts":
                in_atch_cmts = True
            continue

        if line in ("END;", "END"):
            if stack:
                closed = stack.pop()
                if closed == "AtchCmts":
                    in_atch_cmts = False
                elif closed == "R" and current_section is not None:
                    sl_stripped = current_rung_sl.strip()
                    if sl_stripped:
                        # Check whether section contains ST code or ladder mnemonics
                        if current_section.kind == "st":
                            if current_section.st_code:
                                current_section.st_code += "\n" + sl_stripped
                            else:
                                current_section.st_code = sl_stripped
                        else:
                            parsed_rungs = parse_mnemonics(sl_stripped, section=current_section.name)
                            for r in parsed_rungs:
                                r.index = len(current_section.rungs)
                                if current_rung_com:
                                    r.comment = current_rung_com
                                if current_rung_atch:
                                    r.attached_comments = list(current_rung_atch)
                                current_section.rungs.append(r)
                    current_rung_com = ""
                    current_rung_sl = ""
                    current_rung_atch = []
                elif closed == "Sec":
                    current_section = None
                elif closed == "Program":
                    current_program = None
            pending_block_name = None
            pending_multiline_key = None
            continue

        # Single-line key:=value; assignments
        m_q = _RE_OMRON_QUOTED.match(line)
        if m_q:
            key, val = m_q.group(1), m_q.group(2)
            pending_multiline_key = None
            if not stack:
                project.raw_headers[key] = val
                if key == "WrittenByCXPVersion":
                    project.cxp_version = val
                elif key == "Name":
                    project.project_name = val
                elif key == "Comment":
                    project.project_comment = val
            elif in_context("PLC"):
                project.raw_headers[f"PLC.{key}"] = val
                if key == "Name":
                    project.plc_name = val
                elif key == "Config":
                    _parse_omron_config(val, project)
                elif key == "Comment" and not project.project_comment:
                    project.project_comment = val
            elif in_context("Program") and current_program is not None:
                if key == "Name":
                    current_program.name = val
            elif in_context("Sec") and current_section is not None:
                if key == "SecName":
                    current_section.name = val
            elif in_context("R"):
                if key == "Com":
                    current_rung_com = val
                elif key == "SL":
                    current_rung_sl = val
            elif in_atch_cmts and key.isdigit() and val:
                current_rung_atch.append(val)
            continue

        # Numeric assignments like `SecType:=1;` or `IEC1131Type:=12;`
        if in_context("Sec") and current_section is not None and line.startswith("SecType:="):
            try:
                current_sec_type = int(line.split(":=", 1)[1].rstrip(";").strip())
                # In CX-Programmer, SecType 2 indicates Structured Text section
                if current_sec_type == 2:
                    current_section.kind = "st"
            except ValueError:
                pass

    return project


def parse_cxt_text(
    text: str,
    file_path: str | None = None,
    source_format: str | None = None,
) -> CxtProject:
    """Parse either native Omron CXProgVer:='1.5' .cxt/.cxp text or simplified structured .cxt text."""
    if not text.strip():
        return CxtProject(file_path=file_path, source_format="unknown")

    if _is_omron_native_cxt(text):
        return _parse_omron_cxt(
            text,
            file_path=file_path,
            source_format=source_format or "omron_cxt",
        )

    project = CxtProject(file_path=file_path, source_format="simple_cxt")
    current_program: Program | None = None
    current_section: Section | None = None
    in_symbol_block = False
    in_st_block = False
    in_io_block = False
    section_mnemonic_lines: list[str] = []
    st_lines: list[str] = []
    recognized_markers = 0

    def ensure_program() -> Program:
        nonlocal current_program
        if current_program is None:
            current_program = Program(name="NewProgram1")
            project.programs.append(current_program)
        return current_program

    def flush_section() -> None:
        nonlocal current_section, section_mnemonic_lines, st_lines
        if current_section is None:
            return
        if current_section.kind == "st":
            current_section.st_code = "\n".join(st_lines).strip()
        elif section_mnemonic_lines:
            parsed_rungs = parse_mnemonics("\n".join(section_mnemonic_lines), section=current_section.name)
            current_section.rungs.extend(parsed_rungs)
        section_mnemonic_lines = []
        st_lines = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            if in_st_block:
                st_lines.append("")
            continue

        upper = line.upper()

        if upper in ("END_SYMBOLS", "END SYMBOLS", "END SYMBOL", "END_SYMBOL_TABLE", "END SYMBOL_TABLE"):
            in_symbol_block = False
            recognized_markers += 1
            continue
        if upper in ("END_IO_TABLE", "END IO_TABLE"):
            in_io_block = False
            recognized_markers += 1
            continue
        if upper in ("END_ST", "END ST"):
            in_st_block = False
            recognized_markers += 1
            continue
        if upper in ("END_SECTION", "END SECTION"):
            flush_section()
            current_section = None
            in_st_block = False
            recognized_markers += 1
            continue
        if upper in ("END_PROGRAM", "END PROGRAM"):
            flush_section()
            current_section = None
            current_program = None
            recognized_markers += 1
            continue
        if upper in ("END_PLC", "END PLC"):
            flush_section()
            current_section = None
            current_program = None
            in_symbol_block = False
            in_io_block = False
            in_st_block = False
            recognized_markers += 1
            continue

        if upper in ("BEGIN_SYMBOLS", "BEGIN SYMBOLS", "BEGIN SYMBOL_TABLE", "[SYMBOLS]"):
            in_symbol_block = True
            in_io_block = False
            recognized_markers += 1
            continue
        if upper in ("BEGIN_IO_TABLE", "BEGIN IO_TABLE", "[IO_TABLE]"):
            in_io_block = True
            in_symbol_block = False
            recognized_markers += 1
            continue
        if upper in ("BEGIN_ST", "BEGIN ST"):
            if current_section is None:
                prog = ensure_program()
                current_section = Section(name="ST_Section", kind="st")
                prog.sections.append(current_section)
            else:
                current_section.kind = "st"
            in_st_block = True
            recognized_markers += 1
            continue

        if in_st_block:
            st_lines.append(raw_line.rstrip())
            continue

        m_plc = _RE_PLC_HEADER.match(line)
        if m_plc:
            project.plc_name = m_plc.group(1).strip().strip('"')
            recognized_markers += 1
            continue

        m_prog = _RE_PROGRAM_HEADER.match(line)
        if m_prog:
            flush_section()
            current_section = None
            prog_name = m_prog.group(1).strip().strip('"')
            current_program = Program(name=prog_name)
            project.programs.append(current_program)
            recognized_markers += 1
            continue

        m_sec = _RE_SECTION_HEADER.match(line)
        if m_sec:
            flush_section()
            prog = ensure_program()
            sec_raw = m_sec.group(1).strip().strip('"')
            kind = "st" if sec_raw.upper().endswith(" [ST]") else "ladder"
            sec_name = re.sub(r"\s*\[ST\]$", "", sec_raw, flags=re.IGNORECASE).strip()
            current_section = Section(name=sec_name, kind=kind)
            prog.sections.append(current_section)
            recognized_markers += 1
            continue

        m_sym = _RE_SYMBOL_LINE.match(line)
        if m_sym or in_symbol_block:
            payload = m_sym.group(1) if m_sym else line
            if payload.startswith((";", "//", "#")):
                continue
            parts = [p.strip() for p in re.split(r"\t|\|", payload)]
            if len(parts) < 2 and "," in payload:
                parts = [p.strip() for p in payload.split(",")]
            if parts and any(parts):
                name = parts[0]
                data_type = parts[1].upper() if len(parts) > 1 and parts[1] else "BOOL"
                address = parts[2] if len(parts) > 2 else ""
                comment = parts[3] if len(parts) > 3 else ""
                scope = parts[4] if len(parts) > 4 and parts[4] else "Global"
                sym = SymbolEntry(
                    name=name,
                    data_type=data_type,
                    address=address,
                    comment=comment,
                    scope=scope,
                    is_io_comment=(not name) and bool(address),
                )
                if current_program is not None and sym.scope.lower() == "local":
                    current_program.local_symbols.append(sym)
                else:
                    project.global_symbols.append(sym)
                recognized_markers += 1
            continue

        m_io = _RE_IO_LINE.match(line)
        if m_io or in_io_block:
            payload = m_io.group(1) if m_io else line
            if payload.startswith((";", "//", "#")):
                continue
            parts = [p.strip() for p in re.split(r"\t|\||,", payload)]
            if len(parts) >= 3:
                try:
                    rack = int(parts[0])
                    slot = int(parts[1])
                except ValueError:
                    rack, slot = 0, 0
                project.io_table.append(
                    IOUnit(
                        rack=rack,
                        slot=slot,
                        model=parts[2],
                        start_channel=parts[3] if len(parts) > 3 else "",
                        description=parts[4] if len(parts) > 4 else "",
                    )
                )
                recognized_markers += 1
            continue

        if current_section is not None:
            if upper.startswith("RUNG "):
                comment_part = line[5:].strip().strip('"')
                if comment_part and not comment_part.isdigit():
                    comment_clean = re.sub(r"^\d+\s*[:\-]?\s*", "", comment_part).strip()
                    if comment_clean:
                        section_mnemonic_lines.append(f"; {comment_clean}")
                continue
            if upper in ("END_RUNG", "END RUNG"):
                continue
            section_mnemonic_lines.append(raw_line.rstrip())
            continue

        m_kv = _RE_KV.match(line)
        if m_kv:
            key, val = m_kv.group(1).strip(), m_kv.group(2).strip().strip('"')
            project.raw_headers[key] = val
            # Normalize both CamelCase (CPUType -> cputype) and snake_case (cpu_type -> cputype)
            k_norm = re.sub(r"[\s_\-]+", "", key.lower())
            if k_norm in ("plcname", "name"):
                project.plc_name = val
                recognized_markers += 1
            elif k_norm in ("devicetype", "plctype", "device"):
                project.device_type = val
                recognized_markers += 1
            elif k_norm in ("cputype", "cpu"):
                project.cpu_type = val
                recognized_markers += 1
            elif k_norm in ("networktype", "network"):
                project.network_type = val
                recognized_markers += 1

    flush_section()
    if recognized_markers == 0 and not project.programs and not project.global_symbols:
        project.source_format = "unknown"
    return project


def load_cxt_file(path: str | Path) -> CxtProject:
    """Read and parse an Omron .cxp (PKWARE DCL compressed) or .cxt (plain text) project file."""
    p = Path(path)
    if not str(path).strip():
        raise ValueError("File path cannot be empty.")
    if not p.exists():
        raise FileNotFoundError(f"Project file does not exist: {path}")
    if p.is_dir():
        raise IsADirectoryError(f"Expected a .cxp or .cxt file, but got a directory: {path}")

    raw = p.read_bytes()
    text, container = decode_project_bytes(raw)
    if container == "empty":
        return CxtProject(file_path=str(p), source_format="unknown")

    fmt = "cxp_dcl" if container == "cxp_dcl" else None
    return parse_cxt_text(text, file_path=str(p), source_format=fmt)


def unpack_cxp_text(path: str | Path) -> str:
    """Decompress a .cxp file (or read an existing .cxt file) and return its raw Omron text."""
    p = Path(path)
    if not str(path).strip():
        raise ValueError("File path cannot be empty.")
    if not p.exists():
        raise FileNotFoundError(f"File does not exist: {path}")
    if p.is_dir():
        raise IsADirectoryError(f"Expected a file, but got a directory: {path}")
    raw = p.read_bytes()
    text, container = decode_project_bytes(raw)
    if container == "empty":
        raise CxpDecompressionError(f"File is empty: {path}")
    return text


def all_project_rungs(project: CxtProject) -> list[Rung]:
    """Flatten all rungs across all programs and sections in a CxtProject."""
    rungs: list[Rung] = []
    for prog in project.programs:
        for sec in prog.sections:
            rungs.extend(sec.rungs)
    return rungs


def all_project_symbols(project: CxtProject) -> list[SymbolEntry]:
    """Return global + all program/section local symbols."""
    syms = list(project.global_symbols)
    for prog in project.programs:
        syms.extend(prog.local_symbols)
        for sec in prog.sections:
            syms.extend(sec.local_symbols)
    return syms


def all_project_st_sections(project: CxtProject) -> list[tuple[str, str]]:
    """Return list of (section_name, st_code) for all ST sections in the project."""
    out: list[tuple[str, str]] = []
    for prog in project.programs:
        for sec in prog.sections:
            if sec.st_code.strip():
                out.append((sec.name, sec.st_code))
    return out


def audit_project(project: CxtProject) -> dict[str, object]:
    """Run full audit on a CxtProject: mnemonics, symbols/overlaps, ST linting, and cross-reference."""
    rungs = all_project_rungs(project)
    syms = all_project_symbols(project)
    st_secs = all_project_st_sections(project)

    issues: list[ValidationIssue] = []
    if project.source_format == "unknown":
        issues.append(
            ValidationIssue(
                severity="warning",
                code="UNRECOGNIZED_PROJECT_FORMAT",
                message=(
                    "No recognized CX-Programmer .cxp or .cxt structure was found in this file "
                    "(file may be empty or not a CX-Programmer project)."
                ),
            )
        )

    issues.extend(validate_mnemonics(rungs))
    sym_issues, overlaps = validate_symbols(syms)
    issues.extend(sym_issues)

    for sec_name, st_code in st_secs:
        for st_iss in lint_st_code(st_code):
            st_iss.message = f"[ST:{sec_name}] {st_iss.message}"
            issues.append(st_iss)

    xref = build_cross_reference(rungs, syms, st_sections=st_secs)
    return {
        "rungs": rungs,
        "symbols": syms,
        "st_sections": st_secs,
        "issues": issues,
        "overlaps": overlaps,
        "xref": xref,
    }


def search_cxt_project(project: CxtProject, query: str) -> dict[str, object]:
    """Search symbols, rung comments, instructions, operands, and ST code in a CxtProject."""
    q = query.strip().lower()
    if not q:
        return {
            "query": query,
            "symbol_matches": [],
            "rung_matches": [],
            "st_matches": [],
            "note": "Empty search query; provide a non-empty keyword, address, opcode, or symbol name.",
        }

    symbol_hits: list[dict[str, object]] = []
    rung_hits: list[dict[str, object]] = []
    st_hits: list[dict[str, object]] = []

    for sym in all_project_symbols(project):
        haystack = f"{sym.name} {sym.address} {sym.data_type} {sym.comment}".lower()
        if q in haystack:
            symbol_hits.append(sym.model_dump())

    for prog in project.programs:
        for sec in prog.sections:
            for rung in sec.rungs:
                inst_lines = [
                    f"{i.opcode} {' '.join(i.operands)} {i.comment}".strip()
                    for i in rung.instructions
                ]
                atch = " ".join(rung.attached_comments)
                haystack = f"{rung.comment} {atch} {' '.join(inst_lines)}".lower()
                if q in haystack:
                    rung_hits.append(
                        {
                            "program": prog.name,
                            "section": sec.name,
                            "rung_index": rung.index,
                            "comment": rung.comment,
                            "instructions": inst_lines,
                        }
                    )
            if sec.st_code and q in sec.st_code.lower():
                matching_lines = [
                    {"line": idx, "text": ln}
                    for idx, ln in enumerate(sec.st_code.splitlines(), start=1)
                    if q in ln.lower()
                ]
                st_hits.append(
                    {
                        "program": prog.name,
                        "section": sec.name,
                        "matches": matching_lines,
                    }
                )

    return {
        "query": query,
        "symbol_matches": symbol_hits,
        "rung_matches": rung_hits,
        "st_matches": st_hits,
    }


def serialize_cxt_project(project: CxtProject) -> str:
    """Serialize a CxtProject into structured .cxt text format."""
    lines: list[str] = [
        f"BEGIN PLC {project.plc_name}",
        f"DeviceType = {project.device_type}",
        f"CPUType = {project.cpu_type}",
        f"NetworkType = {project.network_type}",
        "",
    ]

    if project.io_table:
        lines.append("BEGIN IO_TABLE")
        for u in project.io_table:
            lines.append(f"{u.rack}\t{u.slot}\t{u.model}\t{u.start_channel}\t{u.description}")
        lines.append("END IO_TABLE")
        lines.append("")

    if project.global_symbols:
        lines.append("BEGIN SYMBOLS")
        for sym in project.global_symbols:
            lines.append(f"{sym.name}\t{sym.data_type}\t{sym.address}\t{sym.comment}\t{sym.scope}")
        lines.append("END SYMBOLS")
        lines.append("")

    for prog in project.programs:
        lines.append(f"BEGIN PROGRAM {prog.name}")
        for sec in prog.sections:
            if sec.kind == "st":
                lines.append(f"BEGIN SECTION {sec.name} [ST]")
                lines.append("BEGIN ST")
                lines.append(sec.st_code)
                lines.append("END ST")
                lines.append("END SECTION")
            else:
                lines.append(f"BEGIN SECTION {sec.name}")
                for rung in sec.rungs:
                    header = f"RUNG {rung.index}: {rung.comment}" if rung.comment else f"RUNG {rung.index}"
                    lines.append(header)
                    for inst in rung.instructions:
                        op_str = "\t".join([inst.opcode, *inst.operands]) if inst.operands else inst.opcode
                        lines.append(op_str)
                    lines.append("END RUNG")
                lines.append("END SECTION")
        lines.append("END PROGRAM")
        lines.append("")

    lines.append("END PLC")
    return "\n".join(lines) + "\n"


def export_project_markdown(project: CxtProject, include_ascii_ladder: bool = True) -> str:
    """Generate comprehensive Markdown documentation for a CX-Programmer .cxp/.cxt project."""
    audit = audit_project(project)
    rungs: list[Rung] = audit["rungs"]  # type: ignore[assignment]
    symbols: list[SymbolEntry] = audit["symbols"]  # type: ignore[assignment]
    xref: dict[str, object] = audit["xref"]  # type: ignore[assignment]
    issues: list[ValidationIssue] = audit["issues"]  # type: ignore[assignment]
    overlaps: list[dict[str, str]] = audit["overlaps"]  # type: ignore[assignment]

    md: list[str] = [
        f"# PLC Project Documentation: {project.plc_name}",
        "",
        "## Hardware & Configuration",
        f"- **PLC Name:** `{project.plc_name}`",
        f"- **Device Type:** `{project.device_type}`",
        f"- **CPU Type:** `{project.cpu_type}`",
        f"- **Network:** `{project.network_type}`",
        f"- **Source Format:** `{project.source_format}`"
        + (f" (CX-Programmer v{project.cxp_version})" if project.cxp_version else ""),
        f"- **Programs:** {len(project.programs)}",
        f"- **Total Rungs:** {len(rungs)}",
        f"- **Total Symbols / I/O Comments:** {len(symbols)}",
        "",
    ]

    if project.project_comment:
        md.extend([f"> {project.project_comment}", ""])

    if project.io_table:
        md.extend(
            [
                "## I/O Table",
                "| Rack | Slot | Model | Start Channel | Description |",
                "|------|------|-------|---------------|-------------|",
            ]
        )
        for u in project.io_table:
            md.append(f"| {u.rack} | {u.slot} | `{u.model}` | `{u.start_channel}` | {u.description} |")
        md.append("")

    if symbols:
        md.extend(
            [
                "## Symbol & I/O Comment Table",
                "| Name | Data Type | Address | Scope | Comment |",
                "|------|-----------|---------|-------|---------|",
            ]
        )
        for s in symbols:
            disp_name = f"`{s.name}`" if s.name else "*(I/O comment)*"
            md.append(f"| {disp_name} | `{s.data_type}` | `{s.address}` | {s.scope} | {s.comment} |")
        md.append("")

    md.append("## Programs & Sections")
    for prog in project.programs:
        md.append(f"### Program: `{prog.name}`")
        for sec in prog.sections:
            md.append(f"#### Section: `{sec.name}` ({sec.kind.upper()})")
            if sec.kind == "st":
                md.append("```iecst")
                md.append(sec.st_code)
                md.append("```")
            else:
                md.append(f"- Rungs: {len(sec.rungs)}")
                if include_ascii_ladder and sec.rungs:
                    md.append("```text")
                    md.append(render_ladder_ascii(sec.rungs))
                    md.append("```")
                else:
                    md.append("```text")
                    md.append(format_cxp_clipboard(sec.rungs, include_comments=True))
                    md.append("```")
            md.append("")

    md.extend(
        [
            "## Audit & Cross-Reference Summary",
            f"- **Referenced Addresses/Symbols:** {xref['total_referenced']}",
            f"- **Duplicate Coils:** {len(xref['duplicate_coils'])}",  # type: ignore[arg-type]
            f"- **Address Overlaps:** {len(overlaps)}",
            f"- **Unused Symbols:** {len(xref['unused_symbols'])}",  # type: ignore[arg-type]
            f"- **Undocumented Addresses:** {len(xref['undocumented_addresses'])}",  # type: ignore[arg-type]
            f"- **Validation Findings:** {len(issues)}",
            "",
        ]
    )

    if issues:
        md.append("### Validation Findings")
        for iss in issues:
            loc = f" (Rung {iss.rung_index})" if iss.rung_index is not None else ""
            md.append(f"- **[{iss.severity.upper()}] {iss.code}**{loc}: {iss.message}")
        md.append("")

    return "\n".join(md)


_OMRON_COMPACT_MAP = {
    "LD NOT": "LDNOT",
    "AND NOT": "ANDNOT",
    "OR NOT": "ORNOT",
    "OUT NOT": "OUTNOT",
    "AND LD": "ANDLD",
    "OR LD": "ORLD",
    "END": "END(001)",
}


def _to_omron_compact_mnemonic(inst: Instruction) -> str:
    """Convert an Instruction into native CX-Programmer .cxt SL mnemonic syntax."""
    base, mod = normalize_opcode(inst.opcode)
    if base in _OMRON_COMPACT_MAP:
        op = f"{mod}{_OMRON_COMPACT_MAP[base]}"
    else:
        op = inst.opcode.strip()
    return " ".join([op, *inst.operands]) if inst.operands else op


def _esc_omron_quoted(value: str) -> str:
    return value.replace("\r\n", " ").replace("\n", " ").replace("\r", " ").replace('"', "'")


def _format_omron_var_line(sym: SymbolEntry, comment_only: bool) -> str:
    name = "" if (comment_only or sym.is_io_comment or not sym.name.strip()) else _esc_omron_quoted(sym.name.strip())
    addr = sym.address.strip()
    dtype = (sym.data_type or "BOOL").strip().upper()
    comment = _esc_omron_quoted(sym.comment).rstrip(";").strip()
    return f"   {name},{addr},{dtype},,{comment};"


def serialize_omron_cxt_project(
    project: CxtProject,
    comment_only_symbols: bool = False,
) -> str:
    """Serialize a CxtProject into native Omron CXProgVer:='1.5' .cxt format openable in CX-Programmer."""
    now = datetime.now()
    ts = f"{now.day} {now.month} {now.year} {now.hour} {now.minute} {now.second}"
    id_counter = 0

    def next_id() -> int:
        nonlocal id_counter
        id_counter += 1
        return id_counter

    dev = _esc_omron_quoted(project.device_type or "CP1E")
    cpu = _esc_omron_quoted(project.cpu_type or "N40")
    net = _esc_omron_quoted(project.network_type or "USB")
    plc_name = _esc_omron_quoted(project.plc_name or "NewPLC1")
    proj_name = _esc_omron_quoted(project.project_name or plc_name)
    proj_comment = _esc_omron_quoted(project.project_comment or "")

    var_list_id = next_id()
    mc_list_id = next_id()
    predef_list_id = next_id()

    lines: list[str] = [
        'CXProgVer:="1.5";',
        f'WrittenByCXPVersion:="{_esc_omron_quoted(project.cxp_version or "9.80")}";',
        "FileType:=1;",
        f'Created:="{ts}";',
        f'Modified:="{ts}";',
        f'Name:="{proj_name}";',
        f'Comment:="{proj_comment}";',
        "Core:=",
        "BEGIN",
        ' CDMPath:="";',
        "END;",
        "ResourceCount:=1;",
        "Resource[0]:=",
        "BEGIN",
        ' Name:="NewResource1";',
        " FBMemory:=",
        " BEGIN",
        '  BR[0]:=",0";',
        '  BR[1]:=",0";',
        '  BR[3]:=",0";',
        '  BR[4]:=",0";',
        "  NumRegisters:=5;",
        " END;",
        " SFCMemory:=",
        " BEGIN",
        '  BR[0]:=",-1";',
        '  BR[1]:=",-1";',
        "  NumRegisters:=2;",
        " END;",
        " PLC:=",
        " BEGIN",
        f'  Name:="{plc_name}";',
        f'  Config:="[DEV]DEV:{dev};CLOCK:FALSE;CPU:{cpu};GATE:FALSE;REMOTE:FALSE;UM:UM,0,6144,WORD,RW,1,RAM;[DRVR]PORT:OMR0;[NET]FRAME:1004;NET:{net};TMO:2000;[PROJECT]HANDLE:3;KEY:!D0001;";',
        "  ProgramCheckOptions:=",
        "  BEGIN",
        "   CheckLevel:=0;",
        "   DuplicatedOutputBit:=true;",
        "   DuplicatedOutputWord:=true;",
        "   DuplicatedTIMCNT:=true;",
        "   BlockProgram:=false;",
        "   Subroutine:=true;",
        "   JMPJME:=true;",
        "   FORNEXT:=true;",
        "   STEPSNXT:=true;",
        "   ILILC:=true;",
        "   IFIEND:=true;",
        "   LOOPLEND:=true;",
        "   Stack:=true;",
        "   FALFALS:=true;",
        "   Marks:=true;",
        "   NoFuncCheck:=false;",
        "   Writetoarray:=false;",
        "   FORNEXT2:=false;",
        "  END;",
        " END;",
        " GlobalVariables:=",
        " BEGIN",
        "  VariableList:=",
        f"  BEGIN_LIST_$#[{var_list_id}]",
    ]
    for sym in project.global_symbols:
        lines.append(_format_omron_var_line(sym, comment_only_symbols))
    lines.extend(
        [
            f"  END_LIST_$#[{var_list_id}];",
            f"  VariableCount:={len(project.global_symbols)};",
            "  VariableMultiCommentList:=",
            f"  BEGIN_LIST_$#[{mc_list_id}]",
            f"  END_LIST_$#[{mc_list_id}];",
            "  VariableMultiCommentCount:=0;",
            "  VariableMultiCommentTypeCount:=16;",
            "  VariablePredefinedMultiCommentList:=",
            f"  BEGIN_LIST_$#[{predef_list_id}]",
            f"  END_LIST_$#[{predef_list_id}];",
            "  VariablePredefinedMultiCommentCount:=0;",
            "  POUInstances:=",
            "  BEGIN",
            "   NumInstances:=0;",
            "  END;",
            " END;",
            " FunctionBlocks:=",
            " BEGIN",
            " END;",
            " Programs:=",
            " BEGIN",
        ]
    )

    programs = project.programs or [Program(name="NewProgram1", sections=[])]
    for prog_idx, prog in enumerate(programs):
        lvar_id = next_id()
        lmc_id = next_id()
        lines.extend(
            [
                f"  Program[{prog_idx}]:=",
                "  BEGIN",
                "   CompileInline:=0;",
                f'   Name:="{_esc_omron_quoted(prog.name or f"Program{prog_idx + 1}")}";',
                "   FileType:=2;",
                f'   Created:="{ts}";',
                f'   Modified:="{ts}";',
                "   Protection:=",
                "   BEGIN",
                "    Enabled:=0;",
                "   END;",
                "   LocalVariables:=",
                "   BEGIN",
                "    VariableList:=",
                f"    BEGIN_LIST_$#[{lvar_id}]",
            ]
        )
        for sym in prog.local_symbols:
            lines.append(_format_omron_var_line(sym, comment_only_symbols))
        lines.extend(
            [
                f"    END_LIST_$#[{lvar_id}];",
                f"    VariableCount:={len(prog.local_symbols)};",
                "    VariableMultiCommentList:=",
                f"    BEGIN_LIST_$#[{lmc_id}]",
                f"    END_LIST_$#[{lmc_id}];",
                "    VariableMultiCommentCount:=0;",
                "    VariableMultiCommentTypeCount:=16;",
                "    POUInstances:=",
                "    BEGIN",
                "     NumInstances:=0;",
                "    END;",
                "   END;",
                "   TaskID:=256;",
                "   OpStart:=1;",
                "   Sections:=",
                "   BEGIN",
            ]
        )

        # Build output section specs without mutating input Project
        raw_sections = prog.sections or [Section(name="Section1", kind="ladder", rungs=[])]
        has_end_section = any(s.name.strip().upper() == "END" for s in raw_sections)
        has_ladder = any(s.kind == "ladder" for s in raw_sections)
        serialized_sections: list[tuple[str, str, list[tuple[str, list[str], list[str]]], str]] = []
        saw_end_inst = False

        for sec in raw_sections:
            if sec.kind == "st":
                serialized_sections.append((sec.name, "st", [], sec.st_code))
                continue

            sec_rungs: list[tuple[str, list[str], list[str]]] = []
            for rung in sec.rungs:
                kept_lines: list[str] = []
                for inst in rung.instructions:
                    base_op, _ = normalize_opcode(inst.opcode)
                    if base_op == "END" and sec.name.strip().upper() != "END" and not has_end_section:
                        saw_end_inst = True
                        continue
                    kept_lines.append(_to_omron_compact_mnemonic(inst))
                if kept_lines:
                    sec_rungs.append((rung.comment, kept_lines, rung.attached_comments))
            serialized_sections.append((sec.name, "ladder", sec_rungs, ""))

        if (has_ladder or saw_end_inst) and not has_end_section:
            serialized_sections.append(("END", "ladder", [("", ["END(001)"], [])], ""))

        lines.append(f"    SC:={len(serialized_sections)};")
        for sec_idx, (sec_name, sec_kind, sec_rungs, st_code) in enumerate(serialized_sections):
            is_st = sec_kind == "st"
            iec_type = 12 if is_st else 11
            sec_type = 2 if is_st else 0
            lines.extend(
                [
                    f"    Sec[{sec_idx}]:=",
                    "    BEGIN",
                    f"     IEC1131Type:={iec_type};",
                    "     CompileInline:=0;",
                    f"     SecType:={sec_type};",
                    f'     SecName:="{_esc_omron_quoted(sec_name)}";',
                    "     ProgramData:=",
                    "     BEGIN",
                ]
            )
            if is_st:
                st_sid = next_id()
                st_sentinel = f"$?St$Bk?_#[{st_sid}]"
                lines.extend(
                    [
                        "      RC:=1;",
                        "      R[0]:=",
                        "      BEGIN",
                        '       Com:="";',
                        '       Flags:="1,0";',
                        '       FBversion:="";',
                        "       SL:=",
                        st_sentinel,
                        st_code.rstrip("\r\n"),
                        st_sentinel,
                        "       AtchCmts:=",
                        "       BEGIN",
                        "        CC:=0;",
                        "       END;",
                        "      END;",
                    ]
                )
            else:
                rc = len(sec_rungs) + 1
                lines.append(f"      RC:={rc};")
                is_end_sec = sec_name.strip().upper() == "END"
                for r_idx, (r_com, r_lines, r_atch) in enumerate(sec_rungs):
                    r_sid = next_id()
                    r_sentinel = f"$?St$Bk?_#[{r_sid}]"
                    lines.extend(
                        [
                            f"      R[{r_idx}]:=",
                            "      BEGIN",
                            f'       Com:="{_esc_omron_quoted(r_com)}";',
                            '       Flags:="1,0";',
                            '       FBversion:="";',
                            "       SL:=",
                            r_sentinel,
                        ]
                    )
                    if not is_end_sec:
                        lines.append("'  R0")
                    lines.extend(r_lines)
                    lines.append(r_sentinel)
                    lines.extend(
                        [
                            "       AtchCmts:=",
                            "       BEGIN",
                            f"        CC:={len(r_atch)};",
                        ]
                    )
                    for ac_idx, ac_text in enumerate(r_atch):
                        lines.append(f'        {ac_idx}:="{_esc_omron_quoted(ac_text)}";')
                    lines.extend(["       END;", "      END;"])

                # Trailing empty rung required by CX-Programmer sections
                lines.extend(
                    [
                        f"      R[{len(sec_rungs)}]:=",
                        "      BEGIN",
                        '       Com:="";',
                        '       Flags:="1,0";',
                        '       FBversion:="";',
                        '       SL:="";',
                        "       AtchCmts:=",
                        "       BEGIN",
                        "        CC:=0;",
                        "       END;",
                        "      END;",
                    ]
                )
            lines.extend(["     END;", "    END;"])

        lines.extend(["   END;", "  END;"])

    lines.extend([" END;", "END;"])
    return "\n".join(lines) + "\n"


def export_companion_files(
    project: CxtProject,
    output_dir: str | Path,
    cxt_format: str = "omron_cxt",
    write_companions: bool = True,
) -> dict[str, str]:
    """Write .cxt project plus optional CX-Programmer clipboard-ready symbol TSV and section mnemonic files.

    Sanitizes all generated filenames and verifies every output path stays inside output_dir.
    """
    fmt = cxt_format.strip().lower()
    if fmt not in ("omron_cxt", "simplified"):
        raise ValueError(f"Unsupported cxt_format '{cxt_format}'. Use 'omron_cxt' or 'simplified'.")

    out = Path(output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    written: dict[str, str] = {}

    def _safe_target(filename: str) -> Path:
        target = (out / filename).resolve()
        if not target.is_relative_to(out):
            raise ValueError(f"Refusing to write outside output_dir: {filename}")
        return target

    safe_plc = sanitize_filename(project.plc_name, fallback="NewPLC1")
    cxt_path = _safe_target(f"{safe_plc}.cxt")
    cxt_body = serialize_omron_cxt_project(project) if fmt == "omron_cxt" else serialize_cxt_project(project)
    cxt_path.write_text(cxt_body, encoding="utf-8")
    written["cxt"] = str(cxt_path)

    if write_companions:
        symbols = all_project_symbols(project)
        if symbols:
            sym_path = _safe_target(f"{safe_plc}_symbols.tsv")
            sym_path.write_text(format_symbol_table(symbols, fmt="tsv", include_header=False), encoding="utf-8")
            written["symbols_tsv"] = str(sym_path)

        for prog in project.programs:
            safe_prog = sanitize_filename(prog.name, fallback="Program")
            for sec in prog.sections:
                safe_sec = sanitize_filename(sec.name, fallback="Section")
                if sec.kind == "st":
                    st_path = _safe_target(f"{safe_prog}_{safe_sec}.st")
                    st_path.write_text(sec.st_code, encoding="utf-8")
                    written[f"st_{safe_sec}"] = str(st_path)
                elif sec.rungs:
                    mn_path = _safe_target(f"{safe_prog}_{safe_sec}_mnemonics.txt")
                    mn_path.write_text(format_cxp_clipboard(sec.rungs, include_comments=False), encoding="utf-8")
                    written[f"mnemonics_{safe_sec}"] = str(mn_path)

    return written
