"""CX-Programmer symbol table parser, generator, and cross-reference analyzer."""

from __future__ import annotations

import csv
import io
import re
from cx_programmer_mcp.addressing import detect_address_overlaps, parse_address
from cx_programmer_mcp.mnemonics import INSTRUCTION_SPEC, normalize_opcode
from cx_programmer_mcp.models import (
    CrossRefEntry,
    CrossRefUsage,
    Rung,
    SymbolEntry,
    ValidationIssue,
)

VALID_CXP_DATA_TYPES = {
    "BOOL",
    "CHANNEL",
    "INT",
    "UINT",
    "DINT",
    "UDINT",
    "LINT",
    "ULINT",
    "REAL",
    "LREAL",
    "WORD",
    "DWORD",
    "LWORD",
    "NUMBER",
    "STRING",
    "TIMER",
    "COUNTER",
    "UINT_BCD",
    "UDINT_BCD",
    "ULINT_BCD",
}

_RE_VALID_SYM_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_RE_NUMBER_VALUE = re.compile(r"^(?:[+-]?\d+(?:\.\d+)?|#[0-9A-Fa-f]+|&\d+)$")
_RE_ST_IDENT = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")


def parse_symbol_table(text: str, delimiter: str | None = None) -> list[SymbolEntry]:
    """Parse a CX-Programmer symbol table from TSV (clipboard paste) or CSV text.

    CX-Programmer clipboard format columns are typically:
    Name <TAB> Data Type <TAB> Address/Value <TAB> Comment [<TAB> Usage/Scope]
    """
    if delimiter is not None and len(delimiter) != 1:
        raise ValueError(f"Delimiter must be a single character (or omitted for auto-detect), got {delimiter!r}.")

    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []

    if delimiter is None:
        delimiter = "\t" if "\t" in lines[0] else ","

    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    rows = list(reader)
    if not rows:
        return []

    first_lower = [c.strip().lower() for c in rows[0]]
    has_header = any(
        h in first_lower for h in ("name", "symbol", "data type", "datatype", "address", "address/value")
    )
    start_idx = 1 if has_header else 0

    symbols: list[SymbolEntry] = []
    for row in rows[start_idx:]:
        if not row or not any(c.strip() for c in row):
            continue
        name = row[0].strip()
        data_type = row[1].strip().upper() if len(row) > 1 and row[1].strip() else "BOOL"
        address = row[2].strip() if len(row) > 2 else ""
        comment = row[3].strip() if len(row) > 3 else ""
        scope = row[4].strip() if len(row) > 4 and row[4].strip() else "Global"
        is_io_comment = (not name) and bool(address)
        symbols.append(
            SymbolEntry(
                name=name,
                data_type=data_type,
                address=address,
                comment=comment,
                scope=scope,
                is_io_comment=is_io_comment,
            )
        )
    return symbols


def format_symbol_table(
    symbols: list[SymbolEntry],
    fmt: str = "tsv",
    include_header: bool = False,
) -> str:
    """Format SymbolEntry list as CX-Programmer clipboard TSV or CSV."""
    fmt_low = fmt.strip().lower()
    if fmt_low not in ("tsv", "csv"):
        raise ValueError(f"Unsupported output_format '{fmt}'. Supported formats: 'tsv', 'csv'.")

    delimiter = "\t" if fmt_low == "tsv" else ","
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=delimiter, lineterminator="\n")
    if include_header:
        writer.writerow(["Name", "Data Type", "Address/Value", "Comment"])
    for sym in symbols:
        writer.writerow([sym.name, sym.data_type.upper(), sym.address, sym.comment])
    return buf.getvalue().rstrip("\n")


def validate_symbols(symbols: list[SymbolEntry]) -> tuple[list[ValidationIssue], list[dict[str, str]]]:
    """Validate symbol names, data types, addresses, duplicates, I/O comments, and memory overlaps."""
    issues: list[ValidationIssue] = []
    seen_names: set[str] = set()
    comment_addresses: dict[str, set[str]] = {}

    for idx, sym in enumerate(symbols, start=1):
        # Validate symbol name (skip for Omron comment-only I/O entries)
        if not sym.is_io_comment:
            if not sym.name.strip():
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="INVALID_SYMBOL_NAME",
                        message="Symbol name cannot be empty.",
                        line_number=idx,
                        address=sym.address or None,
                    )
                )
            elif not _RE_VALID_SYM_NAME.match(sym.name):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="INVALID_SYMBOL_NAME",
                        message=(
                            f"Invalid symbol name '{sym.name}': must start with a letter or '_' "
                            "and contain only letters, digits, and '_'."
                        ),
                        line_number=idx,
                        address=sym.address or None,
                    )
                )
            else:
                low_name = sym.name.lower()
                if low_name in seen_names:
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            code="DUPLICATE_SYMBOL_NAME",
                            message=f"Duplicate symbol name '{sym.name}'.",
                            line_number=idx,
                        )
                    )
                seen_names.add(low_name)

        dt_upper = sym.data_type.upper()
        if dt_upper not in VALID_CXP_DATA_TYPES:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="UNKNOWN_DATA_TYPE",
                    message=f"Symbol '{sym.name or sym.address}' has non-standard CX-Programmer data type '{sym.data_type}'.",
                    line_number=idx,
                )
            )

        if sym.address:
            if dt_upper == "NUMBER":
                if not _RE_NUMBER_VALUE.match(sym.address.strip()):
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            code="INVALID_NUMBER_VALUE",
                            message=f"NUMBER symbol '{sym.name}' has invalid numeric value '{sym.address}'.",
                            line_number=idx,
                            address=sym.address,
                        )
                    )
            else:
                parsed = parse_address(sym.address, allow_symbols=False)
                if parsed.kind == "invalid":
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            code="INVALID_SYMBOL_ADDRESS",
                            message=f"Symbol '{sym.name or sym.address}' has invalid address '{sym.address}': {parsed.error}",
                            line_number=idx,
                            address=sym.address,
                        )
                    )
                elif parsed.kind == "memory" and dt_upper == "BOOL" and not parsed.is_bit:
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            code="BOOL_ON_WORD_ADDRESS",
                            message=f"BOOL symbol '{sym.name or sym.address}' is mapped to word address '{sym.address}' (missing .bit).",
                            line_number=idx,
                            address=sym.address,
                        )
                    )

                if sym.comment.strip() and parsed.normalized:
                    comment_addresses.setdefault(sym.comment.strip(), set()).add(parsed.normalized)

    # Flag duplicate I/O comments mapped to multiple distinct addresses
    for cmt, addrs in sorted(comment_addresses.items()):
        if len(addrs) > 1:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="DUPLICATE_IO_COMMENT",
                    message=f"Comment '{cmt}' is assigned to multiple addresses: {', '.join(sorted(addrs))}.",
                )
            )

    overlaps = detect_address_overlaps(
        [(s.name or s.comment or s.address, s.address, s.data_type) for s in symbols if s.address]
    )
    for ov in overlaps:
        issues.append(
            ValidationIssue(
                severity="warning",
                code="ADDRESS_OVERLAP",
                message=ov["reason"],
                address=ov["channel"],
            )
        )

    return issues, overlaps


def build_cross_reference(
    rungs: list[Rung],
    symbols: list[SymbolEntry] | None = None,
    st_sections: list[tuple[str, str]] | None = None,
) -> dict[str, object]:
    """Build a complete cross-reference across ladder rungs, optional ST sections, and symbol table.

    Returns a dictionary containing:
    - total_referenced: count of unique referenced addresses/symbols
    - entries: list of CrossRefEntry dicts
    - duplicate_coils: list of addresses/symbols written by >1 OUT/KEEP coil
    - unused_symbols: symbols/I/O comments declared in the table that never appear in logic
    - undocumented_addresses: memory addresses used in logic without a symbol or I/O comment entry
    """
    symbols = symbols or []
    st_sections = st_sections or []
    addr_to_sym: dict[str, SymbolEntry] = {}
    name_to_sym: dict[str, SymbolEntry] = {}

    for sym in symbols:
        if sym.name:
            name_to_sym[sym.name.lower()] = sym
        if sym.address and sym.data_type.upper() != "NUMBER":
            p = parse_address(sym.address, allow_symbols=False)
            if p.normalized:
                addr_to_sym[p.normalized.upper()] = sym

    entries_map: dict[str, CrossRefEntry] = {}

    def _get_or_create_entry(norm_key: str, parsed_kind: str) -> tuple[CrossRefEntry, SymbolEntry | None]:
        sym = name_to_sym.get(norm_key.lower()) or addr_to_sym.get(norm_key.upper())
        if sym and sym.address and sym.data_type.upper() != "NUMBER":
            canon_addr = parse_address(sym.address, allow_symbols=False).normalized or sym.address
            canonical_id = canon_addr
        else:
            canonical_id = norm_key

        if canonical_id not in entries_map:
            entries_map[canonical_id] = CrossRefEntry(
                identifier=canonical_id,
                symbol_name=(sym.name or None) if sym else (norm_key if parsed_kind == "symbol" else None),
                address=(
                    parse_address(sym.address, allow_symbols=False).normalized
                    if (sym and sym.address and sym.data_type.upper() != "NUMBER")
                    else (canonical_id if parsed_kind in ("memory", "system_flag") else None)
                ),
                data_type=sym.data_type if sym else None,
                comment=sym.comment if sym else "",
            )
        return entries_map[canonical_id], sym

    for rung in rungs:
        for inst in rung.instructions:
            base_op, _ = normalize_opcode(inst.opcode)
            spec = INSTRUCTION_SPEC.get(base_op)
            cat = spec[2] if spec else "func"
            write_indices = set(spec[3]) if spec else set()

            for idx, opnd in enumerate(inst.operands):
                if base_op in ("TIM", "TIMX", "TIMH", "TIMHX", "TMHH", "TTIM") and idx == 0:
                    cleaned = opnd.upper().removeprefix("T")
                    if cleaned.isdigit():
                        norm_key = f"T{int(cleaned):04d}"
                        parsed_kind = "memory"
                    else:
                        norm_key = opnd
                        parsed_kind = "symbol"
                elif base_op in ("CNT", "CNTX", "CNTR") and idx == 0:
                    cleaned = opnd.upper().removeprefix("C")
                    if cleaned.isdigit():
                        norm_key = f"C{int(cleaned):04d}"
                        parsed_kind = "memory"
                    else:
                        norm_key = opnd
                        parsed_kind = "symbol"
                elif base_op in ("OUT TR", "LD TR", "JMP", "JME", "SBN", "SBS"):
                    continue
                else:
                    parsed = parse_address(opnd)
                    if parsed.kind in ("constant", "invalid"):
                        continue
                    norm_key = parsed.normalized
                    parsed_kind = parsed.kind

                entry, _ = _get_or_create_entry(norm_key, parsed_kind)
                is_write = idx in write_indices
                is_rw = base_op in ("++", "--", "++B", "--B", "ASL", "ASR", "ROL", "ROR") and is_write
                access = "read_write" if is_rw else ("write" if is_write else "read")

                if access in ("read", "read_write"):
                    entry.reads += 1
                if access in ("write", "read_write"):
                    entry.writes += 1
                if cat == "coil" and is_write:
                    entry.coil_writes += 1

                entry.usages.append(
                    CrossRefUsage(
                        section=rung.section,
                        rung_index=rung.index,
                        line_number=inst.line_number,
                        opcode=inst.opcode,
                        access=access,
                        raw_operand=opnd,
                    )
                )

    # Scan ST sections for declared symbol references
    for sec_name, st_code in st_sections:
        if not st_code.strip():
            continue
        cleaned_st = re.sub(r"\(\*.*?\*\)", "", st_code, flags=re.DOTALL)
        for line_no, raw_line in enumerate(cleaned_st.splitlines(), start=1):
            code_line = raw_line.split("//", 1)[0]
            lhs_var = ""
            m_assign = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:=", code_line)
            if m_assign:
                lhs_var = m_assign.group(1).lower()
            for tok in _RE_ST_IDENT.findall(code_line):
                sym = name_to_sym.get(tok.lower())
                if not sym:
                    continue
                entry, _ = _get_or_create_entry(sym.name, "symbol")
                access = "write" if tok.lower() == lhs_var else "read"
                if access == "write":
                    entry.writes += 1
                else:
                    entry.reads += 1
                entry.usages.append(
                    CrossRefUsage(
                        section=sec_name,
                        rung_index=0,
                        line_number=line_no,
                        opcode="ST",
                        access=access,
                        raw_operand=tok,
                    )
                )

    used_ids = {e.identifier.upper() for e in entries_map.values()}
    used_symbol_names = {e.symbol_name.lower() for e in entries_map.values() if e.symbol_name}

    unused_symbols = []
    for sym in symbols:
        if sym.name and sym.name.lower() in used_symbol_names:
            continue
        if sym.address and sym.data_type.upper() != "NUMBER":
            norm_a = (parse_address(sym.address, allow_symbols=False).normalized or sym.address).upper()
            if norm_a in used_ids:
                continue
        unused_symbols.append(sym.model_dump())

    duplicate_coils = [
        {
            "identifier": e.identifier,
            "symbol_name": e.symbol_name,
            "coil_writes": e.coil_writes,
            "rungs": [u.rung_index for u in e.usages if u.access == "write"],
        }
        for e in entries_map.values()
        if e.coil_writes > 1
    ]

    undocumented_addresses = [
        e.identifier
        for e in entries_map.values()
        if e.symbol_name is None
        and not e.comment
        and e.address is not None
        and not e.address.startswith("P_")
    ]

    sorted_entries = sorted(entries_map.values(), key=lambda e: e.identifier)
    return {
        "total_referenced": len(sorted_entries),
        "entries": [e.model_dump() for e in sorted_entries],
        "duplicate_coils": duplicate_coils,
        "unused_symbols": unused_symbols,
        "undocumented_addresses": undocumented_addresses,
    }
