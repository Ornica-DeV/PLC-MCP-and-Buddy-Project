"""Omron CP1E-N40 / CP1E-E40 lab constraint rules and pneumatic safety checks."""

from __future__ import annotations

import json
import re
from pathlib import Path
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

CP1E_SIMPLE_INSTRUCTIONS: set[str] = CP1E_BASIC_INSTRUCTIONS | {"SET", "RSET"}
_NO_CONTACT_OPCODES: set[str] = {"LD", "AND", "OR"}
_NC_CONTACT_OPCODES: set[str] = {"LD NOT", "AND NOT", "OR NOT"}
_CONTACT_OPCODES: set[str] = _NO_CONTACT_OPCODES | _NC_CONTACT_OPCODES

DOUBLE_ACTING_PAIRS: list[tuple[str, str, str]] = [
    ("100.03", "100.04", "SOL3/SOL4 (Cyl A)"),
    ("100.05", "100.06", "SOL5/SOL6 (Cyl B)"),
    ("101.00", "101.01", "SOL7/SOL8 (Cyl C)"),
]

SINGLE_ACTING_REEDS: list[tuple[str, str, str]] = [
    ("100.00", "0.02", "SOL1 / REED1 (Cyl C SA)"),
    ("100.01", "0.04", "SOL2 / REED3 (Cyl D SA)"),
]

_INPUT_DEVICES: frozenset[str] = frozenset(
    {"SW4", "SW5", "EMG", "SW1", "SW2", "SW3", "SW6"}
    | {f"REED{i}" for i in range(1, 11)}
)
_OUTPUT_DEVICES: frozenset[str] = frozenset(
    {f"SOL{i}" for i in range(1, 9)} | {"LAMP1", "LAMP2"}
)

DEVICE_ALIASES: dict[str, str] = {
    **{k: k for k in (_INPUT_DEVICES | _OUTPUT_DEVICES)},
    "PB_START": "SW4",
    "START": "SW4",
    "PB_RST": "SW5",
    "PB_RESET": "SW5",
    "RESET": "SW5",
    "ESTOP": "EMG",
    "E_STOP": "EMG",
    "EMERGENCY_STOP": "EMG",
    "EMERGENCYSTOP": "EMG",
    **{f"R{i}": f"REED{i}" for i in range(1, 11)},
    **{f"Z{i}": f"SOL{i}" for i in range(1, 9)},
    "LG": "LAMP1",
    "LIGHT_GREEN": "LAMP1",
    "GREEN_LAMP": "LAMP1",
    "LAMP_GREEN": "LAMP1",
    "LR": "LAMP2",
    "LIGHT_RED": "LAMP2",
    "RED_LAMP": "LAMP2",
    "LAMP_RED": "LAMP2",
}

CP1E_PANEL_PRESETS: dict[str, dict[str, str]] = {
    "cp1e_ab_da_c_sa": {
        "SW4": "0.00",
        "SW5": "0.01",
        "REED1": "0.02",
        "REED2": "0.03",
        "REED3": "0.04",
        "REED5": "0.05",
        "REED6": "0.06",
        "REED7": "0.07",
        "REED8": "0.08",
        "SOL1": "100.00",
        "SOL2": "100.01",
        "SOL3": "100.03",
        "SOL4": "100.04",
        "SOL5": "100.05",
        "SOL6": "100.06",
        "SOL7": "101.00",
        "SOL8": "101.01",
        "LAMP1": "101.02",
        "LAMP2": "101.03",
    },
    "cp1e_abc_da": {
        "SW4": "0.00",
        "SW5": "0.01",
        "REED5": "0.05",
        "REED6": "0.06",
        "REED7": "0.07",
        "REED8": "0.08",
        "REED9": "0.09",
        "REED10": "0.10",
        "SOL3": "100.03",
        "SOL4": "100.04",
        "SOL5": "100.05",
        "SOL6": "100.06",
        "SOL7": "101.00",
        "SOL8": "101.01",
        "LAMP1": "101.02",
        "LAMP2": "101.03",
    },
    "cp1e_full_panel": {
        "SW4": "0.00",
        "SW5": "0.01",
        "REED1": "0.02",
        "REED2": "0.03",
        "REED3": "0.04",
        "REED4": "0.05",
        "REED5": "0.06",
        "REED6": "0.07",
        "REED7": "0.08",
        "REED8": "0.09",
        "REED9": "0.10",
        "REED10": "0.11",
        "EMG": "1.00",
        "SW1": "1.01",
        "SW2": "1.02",
        "SW3": "1.03",
        "SW6": "1.04",
        "SOL1": "100.00",
        "SOL2": "100.01",
        "SOL3": "100.02",
        "SOL4": "100.03",
        "SOL5": "100.04",
        "SOL6": "100.05",
        "SOL7": "100.06",
        "SOL8": "100.07",
        "LAMP1": "101.00",
        "LAMP2": "101.01",
    },
}


def resolve_cp1e_io_map(
    rig_preset: str = "cp1e_ab_da_c_sa",
    io_map: dict[str, str] | str | Path | None = None,
) -> tuple[str, dict[str, str]]:
    """Resolve a CP1E trainer I/O map by preset name plus optional custom device overrides."""
    preset = rig_preset.strip().lower()
    if preset not in CP1E_PANEL_PRESETS:
        raise ValueError(
            f"Unknown rig_preset '{rig_preset}'. Use {', '.join(CP1E_PANEL_PRESETS)}."
        )

    raw_overrides: dict[str, Any] = {}
    if io_map is not None:
        loaded: Any = io_map
        if isinstance(io_map, Path) or (isinstance(io_map, str) and io_map.strip()):
            if isinstance(io_map, str) and io_map.strip().startswith("{"):
                try:
                    loaded = json.loads(io_map)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON in io_map: {exc}") from exc
            else:
                p = Path(io_map) if isinstance(io_map, str) else io_map
                if not p.exists() or p.is_dir():
                    raise ValueError(f"io_map JSON file not found: {p}")
                try:
                    loaded = json.loads(p.read_text(encoding="utf-8-sig"))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON in io_map file '{p}': {exc}") from exc
        elif isinstance(io_map, str):
            loaded = {}

        if isinstance(loaded, dict):
            if "io_map" in loaded and isinstance(loaded["io_map"], dict):
                if (
                    isinstance(loaded.get("rig_preset"), str)
                    and loaded["rig_preset"].strip()
                    and preset == "cp1e_ab_da_c_sa"
                ):
                    candidate_preset = loaded["rig_preset"].strip().lower()
                    if candidate_preset not in CP1E_PANEL_PRESETS:
                        raise ValueError(
                            f"Unknown rig_preset '{loaded['rig_preset']}' in io_map. "
                            f"Use {', '.join(CP1E_PANEL_PRESETS)}."
                        )
                    preset = candidate_preset
                raw_overrides = dict(loaded["io_map"])
            else:
                raw_overrides = dict(loaded)
        elif loaded not in (None, {}):
            raise ValueError("io_map must be a dict, JSON string, or path to a JSON file.")

    normalized_overrides: dict[str, str] = {}
    seen_override_addrs: dict[str, str] = {}
    for raw_key, raw_addr in raw_overrides.items():
        key_clean = re.sub(r"[\s\-]+", "_", str(raw_key).strip().upper())
        canon_key = DEVICE_ALIASES.get(key_clean)
        if not canon_key:
            raise ValueError(
                f"Unknown CP1E panel device '{raw_key}' in io_map. "
                f"Expected one of: {', '.join(sorted(_INPUT_DEVICES | _OUTPUT_DEVICES))} (or aliases like PB_START, PB_RST, LG, LR, EMG)."
            )

        parsed = parse_address(str(raw_addr).strip(), allow_symbols=False)
        if parsed.kind != "memory" or parsed.area != "CIO" or not parsed.is_bit or parsed.bit is None:
            raise ValueError(
                f"Invalid CP1E I/O bit address '{raw_addr}' for device '{raw_key}'."
            )

        norm_addr = parsed.normalized.upper()
        if canon_key in _INPUT_DEVICES:
            if parsed.channel not in (0, 1) or not (0 <= parsed.bit <= 11):
                raise ValueError(
                    f"Input device '{canon_key}' requires a built-in CP1E input bit (0.00-0.11 or 1.00-1.11), got '{raw_addr}'."
                )
        else:
            if parsed.channel not in (100, 101) or not (0 <= parsed.bit <= 7):
                raise ValueError(
                    f"Output device '{canon_key}' requires a built-in CP1E output bit (100.00-100.07 or 101.00-101.07), got '{raw_addr}'."
                )

        if norm_addr in seen_override_addrs and seen_override_addrs[norm_addr] != canon_key:
            raise ValueError(
                f"Address collision in io_map: '{norm_addr}' is assigned to both "
                f"'{seen_override_addrs[norm_addr]}' and '{canon_key}'."
            )
        seen_override_addrs[norm_addr] = canon_key
        normalized_overrides[canon_key] = norm_addr

    active_io = dict(CP1E_PANEL_PRESETS[preset])
    # Vacate any unmentioned default device whose address was explicitly claimed by an override
    for dev in list(active_io.keys()):
        if dev not in normalized_overrides and active_io[dev] in seen_override_addrs:
            del active_io[dev]
    active_io.update(normalized_overrides)

    # Sanity check remaining intra-pair collisions after merge
    if active_io.get("SW4") and active_io.get("SW4") == active_io.get("SW5"):
        raise ValueError("SW4 (PB_START) and SW5 (PB_RST) cannot share the same address.")
    if active_io.get("LAMP1") and active_io.get("LAMP1") == active_io.get("LAMP2"):
        raise ValueError("LAMP1 (LG) and LAMP2 (LR) cannot share the same address.")

    return preset, active_io


def _build_safety_pairs(
    active_io: dict[str, str],
) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    da_pairs: list[tuple[str, str, str]] = []
    for ext_k, ret_k, lbl in (
        ("SOL3", "SOL4", "SOL3/SOL4 (5/2 Bistable #1)"),
        ("SOL5", "SOL6", "SOL5/SOL6 (5/2 Bistable #2)"),
        ("SOL7", "SOL8", "SOL7/SOL8 (5/2 Bistable #3)"),
    ):
        if ext_k in active_io and ret_k in active_io:
            da_pairs.append((active_io[ext_k], active_io[ret_k], lbl))

    sa_reeds: list[tuple[str, str, str]] = []
    for sol_k, reed_k, lbl in (
        ("SOL1", "REED1", "SOL1 / REED1 (4/2 Spring #1)"),
        ("SOL2", "REED3", "SOL2 / REED3 (4/2 Spring #2)"),
    ):
        if sol_k in active_io and reed_k in active_io:
            sa_reeds.append((active_io[sol_k], active_io[reed_k], lbl))

    return da_pairs, sa_reeds

DEFAULT_WORK_BITS_SPEC = "W0.00-W0.07"
_VALID_PROFILES = ("cp1e_strict", "cp1e_simple", "cp1e_work_bits", "open")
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
    rig_preset: str = "cp1e_ab_da_c_sa",
    io_map: dict[str, str] | str | Path | None = None,
) -> dict[str, Any]:
    """Validate ladder rungs against Omron CP1E-N40/E40 lab constraints and pneumatic safety rules."""
    prof = profile.strip().lower()
    if prof not in _VALID_PROFILES:
        raise ValueError(f"Unknown exam profile '{profile}'. Supported profiles: {', '.join(_VALID_PROFILES)}.")

    resolved_preset, active_io = resolve_cp1e_io_map(rig_preset=rig_preset, io_map=io_map)
    double_acting_pairs, single_acting_reeds = _build_safety_pairs(active_io)

    if prof == "cp1e_work_bits" or (prof == "cp1e_simple" and allowed_work_bits is not None):
        work_bits: set[str] = parse_work_bit_allowlist(allowed_work_bits)
    else:
        work_bits = set()

    sym_map: dict[str, str] = {}
    for s in symbols or []:
        if s.name.strip() and s.address.strip():
            parsed = parse_address(s.address)
            sym_map[s.name.strip().lower()] = (parsed.normalized or s.address).upper()

    issues: list[ValidationIssue] = []
    seen_symbolic_info: set[str] = set()
    coil_rungs: dict[str, list[Rung]] = {}
    set_rungs: dict[str, list[Rung]] = {}
    rset_addrs: set[str] = set()
    rung_records: list[tuple[Rung, set[str], set[str], set[str], int, int]] = []

    logic_rung_count = 0
    total_contacts = 0
    no_contacts = 0
    nc_contacts = 0
    max_contacts_per_rung = 0
    set_rset_count = 0
    out_count = 0
    timer_count = 0
    counter_count = 0

    for rung in rungs:
        rung_sets: set[str] = set()
        rung_rsets: set[str] = set()
        rung_and_not: set[str] = set()
        rung_no_cnt = 0
        rung_nc_cnt = 0
        is_end_only = (
            len(rung.instructions) == 1
            and normalize_opcode(rung.instructions[0].opcode)[0] == "END"
        )

        for inst in rung.instructions:
            base_op, mod = normalize_opcode(inst.opcode)

            if not is_end_only:
                if base_op in _NO_CONTACT_OPCODES:
                    rung_no_cnt += 1
                elif base_op in _NC_CONTACT_OPCODES:
                    rung_nc_cnt += 1

                if base_op == "OUT":
                    out_count += 1
                elif base_op in ("SET", "RSET"):
                    set_rset_count += 1
                elif base_op == "TIM":
                    timer_count += 1
                elif base_op == "CNT":
                    counter_count += 1

            if base_op == "AND NOT" and inst.operands:
                nc_norm, _, _ = _resolve_operand(inst.operands[0], sym_map)
                rung_and_not.add(nc_norm)

            if prof in ("cp1e_strict", "cp1e_work_bits") and (base_op not in CP1E_BASIC_INSTRUCTIONS or mod):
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
            elif prof == "cp1e_simple" and (base_op not in CP1E_SIMPLE_INSTRUCTIONS or mod):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="FORBIDDEN_INSTRUCTION",
                        message=(
                            f"Instruction '{inst.opcode}' is not allowed in 'cp1e_simple' mode. "
                            "Only LD, LD NOT, AND, AND NOT, OR, OR NOT, AND LD, OR LD, OUT, SET, RSET, TIM, CNT, and END "
                            "are permitted (edge modifiers @/%/!, KEEP, DIFU/DIFD, MOV, CMP, IL/ILC, etc. are prohibited)."
                        ),
                        line_number=inst.line_number,
                        rung_index=rung.index,
                    )
                )

            if base_op == "OUT" and inst.operands:
                coil_norm, _, _ = _resolve_operand(inst.operands[0], sym_map)
                coil_rungs.setdefault(coil_norm, []).append(rung)
            elif base_op == "SET" and inst.operands:
                set_norm, _, _ = _resolve_operand(inst.operands[0], sym_map)
                set_rungs.setdefault(set_norm, []).append(rung)
                rung_sets.add(set_norm)
            elif base_op == "RSET" and inst.operands:
                rset_norm, _, _ = _resolve_operand(inst.operands[0], sym_map)
                rset_addrs.add(rset_norm)
                rung_rsets.add(rset_norm)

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

                if prof not in ("cp1e_strict", "cp1e_simple", "cp1e_work_bits"):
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
                    if prof in ("cp1e_work_bits", "cp1e_simple") and resolved_norm in work_bits:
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
                                if (prof == "cp1e_work_bits" or (prof == "cp1e_simple" and work_bits))
                                else "No internal memory bits allowed — use only physical CP1E I/O, TIM, and CNT."
                            )
                        ),
                        line_number=inst.line_number,
                        rung_index=rung.index,
                        address=resolved_norm,
                    )
                )

        if rung.instructions and not is_end_only:
            logic_rung_count += 1
            contact_cnt = rung_no_cnt + rung_nc_cnt
            no_contacts += rung_no_cnt
            nc_contacts += rung_nc_cnt
            total_contacts += contact_cnt
            if contact_cnt > max_contacts_per_rung:
                max_contacts_per_rung = contact_cnt
            rung_records.append((rung, rung_sets, rung_rsets, rung_and_not, rung_no_cnt, rung_nc_cnt))

    # Pneumatic rig safety checks (run in ALL profiles)
    for rung, rung_sets, _, _, _, _ in rung_records:
        for ext_addr, ret_addr, label in double_acting_pairs:
            if ext_addr in rung_sets and ret_addr in rung_sets:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="SAME_RUNG_OPPOSING_SET",
                        message=(
                            f"Rung {rung.index} executes SET on both opposing coils of {label} "
                            f"({ext_addr} and {ret_addr}) simultaneously."
                        ),
                        rung_index=rung.index,
                        address=ext_addr,
                    )
                )

    for ext_addr, ret_addr, label in double_acting_pairs:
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

    for sol_addr, reed_ext_addr, label in single_acting_reeds:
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

    if prof == "cp1e_simple":
        for addr, rlist in set_rungs.items():
            if addr not in rset_addrs:
                first_r = rlist[0]
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        code="UNRESET_SET_COIL",
                        message=(
                            f"Rung {first_r.index} uses SET {addr}, but no matching RSET {addr} "
                            "was found anywhere in the program."
                        ),
                        rung_index=first_r.index,
                        address=addr,
                    )
                )

        for rung, rung_sets, rung_rsets, rung_and_not, rung_no_cnt, rung_nc_cnt in rung_records:
            reasons: list[str] = []
            contact_cnt = rung_no_cnt + rung_nc_cnt
            if contact_cnt > 4:
                reasons.append(
                    f"uses {contact_cnt} NO/NC contacts ({rung_no_cnt} NO, {rung_nc_cnt} NC); "
                    "aim for <= 4 contacts per rung using SET/RSET state rather than stacked interlock guards"
                )
            for ext_addr, ret_addr, _ in double_acting_pairs:
                if ext_addr in rung_sets and ret_addr in rung_rsets and ret_addr in rung_and_not:
                    reasons.append(
                        f"has a redundant AND NOT {ret_addr} interlock while already executing RSET {ret_addr} alongside SET {ext_addr}"
                    )
                if ret_addr in rung_sets and ext_addr in rung_rsets and ext_addr in rung_and_not:
                    reasons.append(
                        f"has a redundant AND NOT {ext_addr} interlock while already executing RSET {ext_addr} alongside SET {ret_addr}"
                    )
            if reasons:
                issues.append(
                    ValidationIssue(
                        severity="info",
                        code="SIMPLIFY_RUNG",
                        message=f"Rung {rung.index} can be simplified: " + "; ".join(reasons) + ".",
                        rung_index=rung.index,
                    )
                )

    avg_contacts = round(total_contacts / logic_rung_count, 2) if logic_rung_count else 0.0
    simplicity = {
        "logic_rung_count": logic_rung_count,
        "total_contacts": total_contacts,
        "no_contacts": no_contacts,
        "nc_contacts": nc_contacts,
        "max_contacts_per_rung": max_contacts_per_rung,
        "avg_contacts_per_rung": avg_contacts,
        "set_rset_count": set_rset_count,
        "out_count": out_count,
        "timer_count": timer_count,
        "counter_count": counter_count,
    }

    error_count = sum(1 for i in issues if i.severity == "error")
    warning_count = sum(1 for i in issues if i.severity == "warning")
    info_count = sum(1 for i in issues if i.severity == "info")
    return {
        "profile": prof,
        "rig_preset": resolved_preset,
        "io_map": active_io,
        "passed": error_count == 0,
        "error_count": error_count,
        "warning_count": warning_count,
        "info_count": info_count,
        "allowed_work_bits": sorted(work_bits),
        "simplicity": simplicity,
        "issues": [i.model_dump() for i in issues],
    }
