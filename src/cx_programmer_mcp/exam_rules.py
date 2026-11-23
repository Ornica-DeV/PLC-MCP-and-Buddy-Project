"""Omron CP1E-N40 / CP1E-E40 lab constraint rules and pneumatic safety checks."""

from __future__ import annotations

import re
from typing import Any

from cx_programmer_mcp.addressing import parse_address
from cx_programmer_mcp.mnemonics import INSTRUCTION_SPEC, normalize_opcode
from cx_programmer_mcp.models import Rung, SymbolEntry, ValidationIssue

CP1E_BASIC_INSTRUCTIONS: set[str] = {
    "LD",
    "LD NOT",
    "AND",
    "AND NOT",
    "OR",
    "OR NOT",
    "AND LD",
    "OR LD",
    "OUT",
    "TIM",
    "CNT",
    "END",
    "OUT TR",
    "LD TR",
}

DOUBLE_ACTING_PAIRS: list[tuple[str, str, str]] = [
    ("100.03", "100.04", "SOL3/SOL4 (Cyl A)"),
    ("100.05", "100.06", "SOL5/SOL6 (Cyl B)"),
    ("101.00", "101.01", "SOL7/SOL8 (Cyl C)"),
]

SINGLE_ACTING_REEDS: list[tuple[str, str, str]] = [
    ("100.00", "0.02", "SOL1 / REED1 (Cyl C SA)"),
    ("100.01", "0.04", "SOL2 / REED3 (Cyl D SA)"),
]

DEFAULT_WORK_BITS_SPEC = "W0.00-W0.07"
_VALID_PROFILES = ("cp1e_strict", "cp1e_work_bits", "open")
_RE_WORK_RANGE = re.compile(r"^(.+?)(?:\.\.|-)([^-.\s]+(?:\.\d{1,2})?)$")


def parse_work_bit_allowlist(spec: str | list[str] | None) -> set[str]:
    """Parse a work-bit specification (e.g. 'W0.00-W0.07' or ['W0.00', 'W0.01']) into normalized addresses."""
    if spec is None:
        tokens: list[str] = [DEFAULT_WORK_BITS_SPEC]
    elif isinstance(spec, str):
        tokens = [part.strip() for part in spec.split(",") if part.strip()]
    else:
        tokens = [str(part).strip() for part in spec if str(part).strip()]

    allowed: set[str] = set()
    for token in tokens:
        m = _RE_WORK_RANGE.match(token)
        if m:
            start_addr = parse_address(m.group(1), allow_symbols=False)
            end_tok = m.group(2)
            # Support shorthand like W0.00-07 or W0.00-W0.07
            if end_tok.isdigit() and start_addr.area and start_addr.channel is not None and start_addr.is_bit:
                end_tok = f"{start_addr.area}{start_addr.channel}.{int(end_tok):02d}"
            end_addr = parse_address(end_tok, allow_symbols=False)
            if (
                start_addr.kind == "memory"
                and end_addr.kind == "memory"
                and start_addr.area == end_addr.area
                and start_addr.channel == end_addr.channel
                and start_addr.bit is not None
                and end_addr.bit is not None
                and start_addr.bit <= end_addr.bit
            ):
                for bit in range(start_addr.bit, end_addr.bit + 1):
                    allowed.add(f"{start_addr.area}{start_addr.channel}.{bit:02d}")
                continue
            raise ValueError(f"Invalid work-bit range specification: '{token}'")

        parsed = parse_address(token, allow_symbols=False)
        if parsed.kind != "memory":
            raise ValueError(f"Invalid work-bit address in allowlist: '{token}'")
        allowed.add(parsed.normalized.upper())

    return allowed


def _resolve_operand(operand: str, sym_map: dict[str, str]) -> tuple[str, str, bool]:
    """Return (normalized_addr, kind, used_symbolic_name)."""
    key = operand.strip()
    if key.lower() in sym_map:
        resolved = sym_map[key.lower()]
        parsed = parse_address(resolved)
        return (parsed.normalized or resolved).upper(), parsed.kind, True
    parsed = parse_address(key)
    norm = (parsed.normalized or key).upper()
    return norm, parsed.kind, parsed.kind == "symbol"


def _is_physical_cp1e_io(normalized: str) -> tuple[bool, bool]:
    """Return (is_valid_cp1e_io, is_input_12_to_15_warning)."""
    parsed = parse_address(normalized, allow_symbols=False)
    if parsed.kind != "memory" or parsed.area != "CIO" or not parsed.is_bit or parsed.bit is None:
        return False, False
    if parsed.channel in (0, 1):
        if 0 <= parsed.bit <= 11:
            return True, False
        if 12 <= parsed.bit <= 15:
            return True, True
        return False, False
    if parsed.channel in (100, 101):
        return (0 <= parsed.bit <= 7), False
    return False, False


def _rung_coil_writes(rung: Rung, sym_map: dict[str, str]) -> set[str]:
    """Return all normalized addresses written by OUT in a rung."""
    writes: set[str] = set()
    for inst in rung.instructions:
        base_op, _ = normalize_opcode(inst.opcode)
        if base_op == "OUT" and inst.operands:
            norm, _, _ = _resolve_operand(inst.operands[0], sym_map)
            writes.add(norm)
    return writes


def _rung_nc_contacts(rung: Rung, sym_map: dict[str, str]) -> set[str]:
    """Return normalized addresses checked with LD NOT or AND NOT in a rung."""
    nc: set[str] = set()
    for inst in rung.instructions:
        base_op, _ = normalize_opcode(inst.opcode)
        if base_op in ("LD NOT", "AND NOT") and inst.operands:
            norm, _, _ = _resolve_operand(inst.operands[0], sym_map)
            nc.add(norm)
    return nc


def check_exam_rules(
    rungs: list[Rung],
    symbols: list[SymbolEntry] | None = None,
    profile: str = "cp1e_strict",
    allowed_work_bits: str | list[str] | None = None,
) -> dict[str, Any]:
    """Validate ladder rungs against Omron CP1E-N40/E40 lab constraints and pneumatic safety rules."""
    prof = profile.strip().lower()
    if prof not in _VALID_PROFILES:
        raise ValueError(f"Unknown exam profile '{profile}'. Supported profiles: {', '.join(_VALID_PROFILES)}.")

    work_bits: set[str] = (
        parse_work_bit_allowlist(allowed_work_bits)
        if prof == "cp1e_work_bits"
        else set()
    )

    sym_map: dict[str, str] = {}
    for s in symbols or []:
        if s.name.strip() and s.address.strip():
            parsed = parse_address(s.address)
            sym_map[s.name.strip().lower()] = (parsed.normalized or s.address).upper()

    issues: list[ValidationIssue] = []
    seen_symbolic_info: set[str] = set()
    coil_rungs: dict[str, list[Rung]] = {}

    for rung in rungs:
        for inst in rung.instructions:
            base_op, _ = normalize_opcode(inst.opcode)

            if prof in ("cp1e_strict", "cp1e_work_bits") and base_op not in CP1E_BASIC_INSTRUCTIONS:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="FORBIDDEN_INSTRUCTION",
                        message=(
                            f"Instruction '{inst.opcode}' is not allowed in '{prof}' mode. "
                            "Only LD, LD NOT, AND, AND NOT, OR, OR NOT, AND LD, OR LD, OUT, TIM, CNT, and END are permitted."
                        ),
                        line_number=inst.line_number,
                        rung_index=rung.index,
                    )
                )

            if base_op == "OUT" and inst.operands:
                coil_norm, _, _ = _resolve_operand(inst.operands[0], sym_map)
                coil_rungs.setdefault(coil_norm, []).append(rung)

            for idx, opnd in enumerate(inst.operands):
                # Skip T/C index (operand 0), OUT/LD TR temporary relay index, constants
                if base_op in ("TIM", "TIMX", "TIMH", "TIMHX", "TMHH", "TTIM", "CNT", "CNTX", "CNTR") and idx == 0:
                    continue
                if base_op in ("OUT TR", "LD TR"):
                    continue

                resolved_norm, kind, used_sym = _resolve_operand(opnd, sym_map)

                if used_sym and opnd not in seen_symbolic_info:
                    seen_symbolic_info.add(opnd)
                    issues.append(
                        ValidationIssue(
                            severity="info",
                            code="SYMBOLIC_OPERAND_STYLE",
                            message=(
                                f"Operand '{opnd}' uses a symbolic name in the ladder rung; "
                                "for CP1E direct-edit style, raw addresses (e.g. 0.00, 100.03) are recommended."
                            ),
                            line_number=inst.line_number,
                            rung_index=rung.index,
                            address=resolved_norm,
                        )
                    )

                if prof not in ("cp1e_strict", "cp1e_work_bits"):
                    continue

                if kind == "constant":
                    continue

                parsed_resolved = parse_address(resolved_norm, allow_symbols=False)
                if parsed_resolved.kind == "memory":
                    area = parsed_resolved.area
                    if area in ("T", "C"):
                        continue
                    is_cp1e_io, is_12_15 = _is_physical_cp1e_io(resolved_norm)
                    if is_cp1e_io:
                        if is_12_15:
                            issues.append(
                                ValidationIssue(
                                    severity="warning",
                                    code="CP1E_INPUT_RANGE",
                                    message=(
                                        f"Address '{resolved_norm}' is above built-in CP1E-N40/E40 inputs (.00-.11); "
                                        "verify terminal block wiring or expansion unit."
                                    ),
                                    line_number=inst.line_number,
                                    rung_index=rung.index,
                                    address=resolved_norm,
                                )
                            )
                        continue
                    if prof == "cp1e_work_bits" and resolved_norm in work_bits:
                        continue

                # Anything else (W/H/D/E/A, internal CIO, unallowed W bits, system flags) is forbidden
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="FORBIDDEN_MEMORY_AREA",
                        message=(
                            f"Operand '{opnd}' ({resolved_norm}) is not permitted in '{prof}' mode. "
                            + (
                                f"Allowed areas: physical CP1E I/O (0/1, 100/101), TIM/CNT, and {', '.join(sorted(work_bits))}."
                                if prof == "cp1e_work_bits"
                                else "No internal memory bits allowed — use only physical CP1E I/O, TIM, and CNT."
                            )
                        ),
                        line_number=inst.line_number,
                        rung_index=rung.index,
                        address=resolved_norm,
                    )
                )

    # Pneumatic rig safety checks (run in ALL profiles)
    for ext_addr, ret_addr, label in DOUBLE_ACTING_PAIRS:
        ext_list = coil_rungs.get(ext_addr, [])
        ret_list = coil_rungs.get(ret_addr, [])
        if ext_list and ret_list:
            for r in ext_list:
                if ret_addr not in _rung_nc_contacts(r, sym_map):
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            code="MISSING_SOLENOID_INTERLOCK",
                            message=(
                                f"Rung {r.index} drives {label} extend ({ext_addr}) without an NC interlock "
                                f"(AND NOT {ret_addr}) against the opposing retract solenoid."
                            ),
                            rung_index=r.index,
                            address=ext_addr,
                        )
                    )
            for r in ret_list:
                if ext_addr not in _rung_nc_contacts(r, sym_map):
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            code="MISSING_SOLENOID_INTERLOCK",
                            message=(
                                f"Rung {r.index} drives {label} retract ({ret_addr}) without an NC interlock "
                                f"(AND NOT {ext_addr}) against the opposing extend solenoid."
                            ),
                            rung_index=r.index,
                            address=ret_addr,
                        )
                    )

    for sol_addr, reed_ext_addr, label in SINGLE_ACTING_REEDS:
        for r in coil_rungs.get(sol_addr, []):
            if reed_ext_addr in _rung_nc_contacts(r, sym_map):
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        code="SINGLE_ACTING_PULSE_RISK",
                        message=(
                            f"Rung {r.index} drives single-acting {label} ({sol_addr}) with NC contact on its own "
                            f"extended reed ({reed_ext_addr}). Spring-return valves drop back immediately when "
                            "de-energized, causing rapid chatter."
                        ),
                        rung_index=r.index,
                        address=sol_addr,
                    )
                )

    error_count = sum(1 for i in issues if i.severity == "error")
    warning_count = sum(1 for i in issues if i.severity == "warning")
    info_count = sum(1 for i in issues if i.severity == "info")
    return {
        "profile": prof,
        "passed": error_count == 0,
        "error_count": error_count,
        "warning_count": warning_count,
        "info_count": info_count,
        "allowed_work_bits": sorted(work_bits),
        "issues": [i.model_dump() for i in issues],
    }
