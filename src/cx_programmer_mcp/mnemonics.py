"""Omron CX-Programmer ladder mnemonic parser, validator, ASCII renderer, and generator."""

from __future__ import annotations

import re
from cx_programmer_mcp.addressing import parse_address
from cx_programmer_mcp.models import Instruction, Rung, ValidationIssue

# Instruction catalog: opcode -> (min_operands, max_operands, category, write_operand_indices)
# write_operand_indices: indices into operands list that are WRITTEN to by the instruction
INSTRUCTION_SPEC: dict[str, tuple[int, int, str, tuple[int, ...]]] = {
    # Ladder input / contact instructions
    "LD": (1, 1, "input_start", ()),
    "LD NOT": (1, 1, "input_start", ()),
    "AND": (1, 1, "input", ()),
    "AND NOT": (1, 1, "input", ()),
    "OR": (1, 1, "input", ()),
    "OR NOT": (1, 1, "input", ()),
    "LD UP": (1, 1, "input_start", ()),
    "LD DOWN": (1, 1, "input_start", ()),
    "AND UP": (1, 1, "input", ()),
    "AND DOWN": (1, 1, "input", ()),
    "OR UP": (1, 1, "input", ()),
    "OR DOWN": (1, 1, "input", ()),
    "AND LD": (0, 0, "combine", ()),
    "OR LD": (0, 0, "combine", ()),
    "LD TST": (2, 2, "input_start", ()),
    "AND TST": (2, 2, "input", ()),
    "OR TST": (2, 2, "input", ()),
    "UP": (0, 0, "edge", ()),
    "DOWN": (0, 0, "edge", ()),
    "NOT": (0, 0, "edge", ()),
    # Inline comparison contacts (standalone and LD/AND/OR-prefixed CX-P forms)
    "=": (2, 2, "compare", ()),
    "<>": (2, 2, "compare", ()),
    "<": (2, 2, "compare", ()),
    "<=": (2, 2, "compare", ()),
    ">": (2, 2, "compare", ()),
    ">=": (2, 2, "compare", ()),
    "=L": (2, 2, "compare", ()),
    "<>L": (2, 2, "compare", ()),
    "<L": (2, 2, "compare", ()),
    "<=L": (2, 2, "compare", ()),
    ">L": (2, 2, "compare", ()),
    ">=L": (2, 2, "compare", ()),
    "=F": (2, 2, "compare", ()),
    "<>F": (2, 2, "compare", ()),
    "<F": (2, 2, "compare", ()),
    ">F": (2, 2, "compare", ()),
    "<=F": (2, 2, "compare", ()),
    ">=F": (2, 2, "compare", ()),
    "=S": (2, 2, "compare", ()),
    "<>S": (2, 2, "compare", ()),
    "<S": (2, 2, "compare", ()),
    "<=S": (2, 2, "compare", ()),
    ">S": (2, 2, "compare", ()),
    ">=S": (2, 2, "compare", ()),
    # Basic outputs & coils
    "OUT": (1, 1, "coil", (0,)),
    "OUT NOT": (1, 1, "coil", (0,)),
    "SET": (1, 1, "output", (0,)),
    "RSET": (1, 1, "output", (0,)),
    "KEEP": (1, 1, "coil", (0,)),
    "DIFU": (1, 1, "output", (0,)),
    "DIFD": (1, 1, "output", (0,)),
    "OUT TR": (1, 1, "branch", ()),
    "LD TR": (1, 1, "branch", ()),
    # Timers & Counters
    "TIM": (2, 2, "timer", (0,)),
    "TIMX": (2, 2, "timer", (0,)),
    "TIMH": (2, 2, "timer", (0,)),
    "TIMHX": (2, 2, "timer", (0,)),
    "TMHH": (2, 2, "timer", (0,)),
    "TTIM": (2, 2, "timer", (0,)),
    "CNT": (2, 2, "counter", (0,)),
    "CNTX": (2, 2, "counter", (0,)),
    "CNTR": (2, 2, "counter", (0,)),
    # Data movement
    "MOV": (2, 2, "func", (1,)),
    "MOVL": (2, 2, "func", (1,)),
    "MVN": (2, 2, "func", (1,)),
    "XFER": (3, 3, "func", (2,)),
    "BSET": (3, 3, "func", (1, 2)),
    "MOVB": (3, 3, "func", (2,)),
    "MOVD": (3, 3, "func", (2,)),
    # Comparison & Math
    "CMP": (2, 2, "func", ()),
    "CMPL": (2, 2, "func", ()),
    "+": (3, 3, "func", (2,)),
    "+L": (3, 3, "func", (2,)),
    "-": (3, 3, "func", (2,)),
    "-L": (3, 3, "func", (2,)),
    "*": (3, 3, "func", (2,)),
    "/": (3, 3, "func", (2,)),
    "+F": (3, 3, "func", (2,)),
    "-F": (3, 3, "func", (2,)),
    "*F": (3, 3, "func", (2,)),
    "/F": (3, 3, "func", (2,)),
    "++": (1, 1, "func", (0,)),
    "--": (1, 1, "func", (0,)),
    "++B": (1, 1, "func", (0,)),
    "--B": (1, 1, "func", (0,)),
    # Conversion & Scaling
    "BCD": (2, 2, "func", (1,)),
    "BIN": (2, 2, "func", (1,)),
    "FLT": (2, 2, "func", (1,)),
    "FIX": (2, 2, "func", (1,)),
    "SCL": (3, 3, "func", (2,)),
    "SCL2": (3, 3, "func", (2,)),
    "SCL3": (3, 3, "func", (2,)),
    # Shift / Bit
    "SFT": (2, 2, "func", (0, 1)),
    "SFTR": (3, 3, "func", (1, 2)),
    "ASL": (1, 1, "func", (0,)),
    "ASR": (1, 1, "func", (0,)),
    "ROL": (1, 1, "func", (0,)),
    "ROR": (1, 1, "func", (0,)),
    # Program control
    "IL": (0, 0, "control", ()),
    "ILC": (0, 0, "control", ()),
    "JMP": (1, 1, "control", ()),
    "JME": (1, 1, "control", ()),
    "SBN": (1, 1, "control", ()),
    "SBS": (1, 1, "control", ()),
    "RET": (0, 0, "control", ()),
    "FOR": (1, 1, "control", ()),
    "NEXT": (0, 0, "control", ()),
    "NOP": (0, 0, "control", ()),
    "END": (0, 0, "end", ()),
}

_COMPARE_OPS = {
    "=", "<>", "<", "<=", ">", ">=",
    "=L", "<>L", "<L", "<=L", ">L", ">=L",
    "=F", "<>F", "<F", "<=F", ">F", ">=F",
    "=S", "<>S", "<S", "<=S", ">S", ">=S",
    "=SL", "<>SL", "<SL", "<=SL", ">SL", ">=SL",
}

# Register LD/AND/OR comparison contact combinations automatically
for _prefix, _cat in (("LD", "input_start"), ("AND", "compare"), ("OR", "compare")):
    for _cmp in _COMPARE_OPS:
        INSTRUCTION_SPEC[f"{_prefix} {_cmp}"] = (2, 2, _cat, ())

# Compact CX-Programmer opcodes (as exported inside real .cxp / .cxt files)
_COMPACT_OPCODE_MAP = {
    "LDNOT": "LD NOT",
    "ANDNOT": "AND NOT",
    "ORNOT": "OR NOT",
    "OUTNOT": "OUT NOT",
    "ANDLD": "AND LD",
    "ORLD": "OR LD",
}

# Two-word opcodes in CX-Programmer mnemonics
_TWO_WORD_OPCODES = {
    ("LD", "NOT"),
    ("AND", "NOT"),
    ("OR", "NOT"),
    ("OUT", "NOT"),
    ("AND", "LD"),
    ("OR", "LD"),
    ("LD", "TST"),
    ("AND", "TST"),
    ("OR", "TST"),
    ("OUT", "TR"),
    ("LD", "TR"),
    ("LD", "UP"),
    ("LD", "DOWN"),
    ("AND", "UP"),
    ("AND", "DOWN"),
    ("OR", "UP"),
    ("OR", "DOWN"),
}

# Strip function numbers like MOV(021), END(001), @MOV(021), >=(325)
_RE_FUNC_NUM = re.compile(r"^([@!%]*)(.+?)\(\d{1,3}\)$")
_RE_STEP_PREFIX = re.compile(r"^\d{4,6}\s+")
_RE_COMPACT_COMPARE = re.compile(r"^(LD|AND|OR)(=|<>|<=|>=|<|>)(SL|L|F|S)?$", re.IGNORECASE)
_RE_SYMBOL_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def normalize_opcode(raw_op: str) -> tuple[str, str]:
    """Return (base_opcode_upper, modifier_prefix) e.g. ('MOV', '@') for '@MOV(021)'."""
    op = raw_op.strip()
    m = _RE_FUNC_NUM.match(op)
    if m:
        base = m.group(2).upper()
        mod = m.group(1)
    else:
        mod = ""
        while op and op[0] in "@%!":
            mod += op[0]
            op = op[1:]
        base = op.upper()

    if base in _COMPACT_OPCODE_MAP:
        base = _COMPACT_OPCODE_MAP[base]
    else:
        m_cmp = _RE_COMPACT_COMPARE.match(base)
        if m_cmp:
            base = f"{m_cmp.group(1)} {m_cmp.group(2)}{m_cmp.group(3) or ''}"
    return base, mod


def _norm_operand_key(operand: str) -> str:
    parsed = parse_address(operand)
    return (parsed.normalized or operand).upper()


def parse_mnemonics(text: str, section: str = "Main") -> list[Rung]:
    """Parse Omron CX-Programmer mnemonic text into structured Rung objects.

    Supports:
    - Clipboard tab/space-separated format (`LD 0.00`, `OUT 100.00`, `TIM 0000 #50`)
    - Compact CX-Programmer `.cxp`/`.cxt` opcodes (`LDNOT`, `ANDNOT`, `ORNOT`, `ORLD`, `ANDLD`)
    - Comparison & differentiated contacts (`LD >= D100 &50`, `AND <= D100 &100`, `LD UP 0.00`)
    - Numbered step format (`00000 LD 0.00`)
    - Function codes (`MOV(021) #10 D0`, `END(001)`) and modifiers (`@MOV`, `!OUT`)
    - Comments starting with `;`, `//`, `'`, or `(* ... *)`
    """
    rungs: list[Rung] = []
    current_instructions: list[Instruction] = []
    pending_comment_lines: list[str] = []
    rung_comment = ""
    rung_has_output = False

    def flush_rung() -> None:
        nonlocal current_instructions, rung_comment, rung_has_output
        if current_instructions:
            rungs.append(
                Rung(
                    index=len(rungs),
                    comment=rung_comment.strip(),
                    instructions=current_instructions,
                    section=section,
                )
            )
            current_instructions = []
            rung_comment = ""
            rung_has_output = False

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue

        # Full-line comment (Note: ignore CX-P internal `'  R0` / `//  0` markers gracefully)
        if stripped.startswith((";", "//", "'", "# ", "(*")):
            comment_body = stripped.lstrip(";/ '").removeprefix("(*").removesuffix("*)").strip()
            if comment_body and not re.match(r"^(?:R\d+|\d+)$", comment_body):
                pending_comment_lines.append(comment_body)
            continue

        # Inline comment splitting (`;` or `//`)
        inline_comment = ""
        code_part = stripped
        for marker in ("//", ";"):
            if marker in code_part:
                code_part, inline_comment = code_part.split(marker, 1)
                code_part = code_part.strip()
                inline_comment = inline_comment.strip()
                break

        if not code_part:
            continue

        # Optional leading step number (e.g. "00000 LD 0.00")
        step: int | None = None
        m_step = _RE_STEP_PREFIX.match(code_part)
        if m_step:
            step = int(m_step.group(0).strip())
            code_part = code_part[m_step.end() :].strip()

        tokens = re.split(r"[\t\s]+", code_part)
        if not tokens:
            continue

        first_base, first_mod = normalize_opcode(tokens[0])
        second_base, _ = normalize_opcode(tokens[1]) if len(tokens) >= 2 else ("", "")

        if len(tokens) >= 2 and (first_base, second_base) in _TWO_WORD_OPCODES:
            opcode = f"{first_mod}{first_base} {second_base}"
            operands = tokens[2:]
        elif len(tokens) >= 2 and first_base in ("LD", "AND", "OR") and second_base in _COMPARE_OPS:
            opcode = f"{first_mod}{first_base} {second_base}"
            operands = tokens[2:]
        else:
            opcode = f"{first_mod}{first_base}"
            operands = tokens[1:]

        base_op, _ = normalize_opcode(opcode)
        spec = INSTRUCTION_SPEC.get(base_op)
        cat = spec[2] if spec else "func"

        is_rung_starter = (
            cat == "input_start"
            and rung_has_output
        ) or (base_op in ("END", "JME", "SBN", "RET", "ILC") and current_instructions)

        if is_rung_starter:
            flush_rung()

        if not current_instructions and pending_comment_lines:
            rung_comment = " ".join(pending_comment_lines)
            pending_comment_lines = []

        inst = Instruction(
            opcode=opcode,
            operands=operands,
            step=step,
            line_number=line_no,
            comment=inline_comment,
            raw=raw_line.rstrip(),
        )
        current_instructions.append(inst)

        if cat in ("coil", "output", "timer", "counter", "func", "control", "end"):
            rung_has_output = True
        if base_op in ("END", "JME", "SBN", "RET", "ILC"):
            flush_rung()

    flush_rung()
    return rungs


def validate_mnemonics(rungs: list[Rung]) -> list[ValidationIssue]:
    """Validate parsed mnemonic rungs for syntax, operand counts, addresses, and PLC logic hazards."""
    issues: list[ValidationIssue] = []
    il_depth = 0
    jmp_labels: set[str] = set()
    jme_labels: set[str] = set()
    sbn_labels: set[str] = set()
    sbs_labels: set[str] = set()
    coil_writes: dict[str, list[tuple[int, int | None]]] = {}
    set_rset_writes: dict[str, list[tuple[int, int | None]]] = {}
    has_end = False

    # Track per-rung forced-off relation: rung_idx -> list of (coil_y, killed_by_x, line_no)
    prev_rung_kills: list[tuple[str, str]] = []

    for rung in rungs:
        if not rung.instructions:
            prev_rung_kills = []
            continue

        first_base, _ = normalize_opcode(rung.instructions[0].opcode)
        standalone_ok = {"END", "ILC", "JME", "SBN", "RET", "NEXT", "NOP"}
        first_spec = INSTRUCTION_SPEC.get(first_base)
        starts_ok = (
            first_base in standalone_ok
            or first_base.startswith("LD")
            or (first_spec is not None and first_spec[2] == "input_start")
        )
        if not starts_ok:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="RUNG_START",
                    message=f"Rung {rung.index} starts with '{rung.instructions[0].opcode}' instead of LD / LD NOT.",
                    line_number=rung.instructions[0].line_number,
                    rung_index=rung.index,
                )
            )

        # Collect rung-level logic structure for static safety checks
        positive_inputs: set[str] = set()
        and_not_inputs: set[str] = set()
        rung_coils: list[tuple[str, int, int | None]] = []

        for pos_idx, inst in enumerate(rung.instructions):
            base_op, _ = normalize_opcode(inst.opcode)
            if base_op == "END":
                has_end = True
            elif base_op == "IL":
                il_depth += 1
            elif base_op == "ILC":
                if il_depth == 0:
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            code="UNMATCHED_ILC",
                            message="ILC found without a preceding IL (Interlock).",
                            line_number=inst.line_number,
                            rung_index=rung.index,
                        )
                    )
                else:
                    il_depth -= 1
            elif base_op == "JMP" and inst.operands:
                jmp_labels.add(inst.operands[0])
            elif base_op == "JME" and inst.operands:
                jme_labels.add(inst.operands[0])
            elif base_op == "SBN" and inst.operands:
                sbn_labels.add(inst.operands[0])
            elif base_op == "SBS" and inst.operands:
                sbs_labels.add(inst.operands[0])

            if base_op in ("LD", "AND") and inst.operands:
                positive_inputs.add(_norm_operand_key(inst.operands[0]))
            elif base_op == "AND NOT" and inst.operands:
                and_not_inputs.add(_norm_operand_key(inst.operands[0]))

            spec = INSTRUCTION_SPEC.get(base_op)
            if spec:
                min_ops, max_ops, cat, _ = spec
                if not (min_ops <= len(inst.operands) <= max_ops):
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            code="OPERAND_COUNT",
                            message=(
                                f"Instruction '{inst.opcode}' expects {min_ops}"
                                + (f"-{max_ops}" if max_ops != min_ops else "")
                                + f" operand(s), got {len(inst.operands)}."
                            ),
                            line_number=inst.line_number,
                            rung_index=rung.index,
                        )
                    )
                if cat == "coil" and inst.operands:
                    key = _norm_operand_key(inst.operands[0])
                    coil_writes.setdefault(key, []).append((rung.index, inst.line_number))
                    if base_op == "OUT":
                        rung_coils.append((key, pos_idx, inst.line_number))
                elif base_op in ("SET", "RSET") and inst.operands:
                    key = _norm_operand_key(inst.operands[0])
                    set_rset_writes.setdefault(key, []).append((rung.index, inst.line_number))

            # Validate each operand
            for idx, opnd in enumerate(inst.operands):
                # Timer/Counter number: integer 0-4095, optional T/C prefix (T0000/C0000), or NUMBER symbol
                if base_op in ("TIM", "TIMX", "TIMH", "TIMHX", "TMHH", "TTIM", "CNT", "CNTX", "CNTR") and idx == 0:
                    cleaned_tc = opnd.upper()
                    if base_op.startswith("T") and cleaned_tc.startswith("T") and cleaned_tc[1:].isdigit():
                        cleaned_tc = cleaned_tc[1:]
                    elif base_op.startswith("C") and cleaned_tc.startswith("C") and cleaned_tc[1:].isdigit():
                        cleaned_tc = cleaned_tc[1:]
                    if cleaned_tc.isdigit():
                        if int(cleaned_tc) > 4095:
                            issues.append(
                                ValidationIssue(
                                    severity="error",
                                    code="INVALID_TC_NUMBER",
                                    message=f"{base_op} number '{opnd}' exceeds maximum 4095.",
                                    line_number=inst.line_number,
                                    rung_index=rung.index,
                                    address=opnd,
                                )
                            )
                    elif not _RE_SYMBOL_IDENT.match(opnd):
                        issues.append(
                            ValidationIssue(
                                severity="error",
                                code="INVALID_TC_NUMBER",
                                message=f"{base_op} number '{opnd}' must be an integer 0000-4095 or NUMBER symbol.",
                                line_number=inst.line_number,
                                rung_index=rung.index,
                                address=opnd,
                            )
                        )
                    continue

                if base_op in ("TIM", "CNT") and idx == 1 and opnd.startswith("&"):
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            code="BCD_VS_BINARY_TC",
                            message=(
                                f"{base_op} expects BCD preset (#) in standard mode; "
                                f"use {base_op}X for binary (&) presets."
                            ),
                            line_number=inst.line_number,
                            rung_index=rung.index,
                            address=opnd,
                        )
                    )
                if base_op in ("TIMX", "CNTX") and idx == 1 and opnd.startswith("#"):
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            code="BINARY_VS_BCD_TC",
                            message=(
                                f"{base_op} expects binary preset (&) or word address; "
                                f"BCD constant '{opnd}' may be unintended."
                            ),
                            line_number=inst.line_number,
                            rung_index=rung.index,
                            address=opnd,
                        )
                    )
                if base_op in ("OUT TR", "LD TR"):
                    if opnd not in {str(i) for i in range(16)}:
                        issues.append(
                            ValidationIssue(
                                severity="error",
                                code="INVALID_TR",
                                message=f"Temporary Relay '{opnd}' must be 0..15.",
                                line_number=inst.line_number,
                                rung_index=rung.index,
                            )
                        )
                    continue
                if base_op in ("JMP", "JME", "SBN", "SBS"):
                    continue

                parsed = parse_address(opnd)
                if parsed.kind == "invalid":
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            code="INVALID_ADDRESS",
                            message=parsed.error or f"Invalid operand '{opnd}'.",
                            line_number=inst.line_number,
                            rung_index=rung.index,
                            address=opnd,
                        )
                    )

        # Static Check 1: Unbreakable self-latch (OR X ... OUT X with no AND/AND NOT/compare between OR X and OUT X)
        for coil_key, out_pos, out_line in rung_coils:
            seal_pos: int | None = None
            for idx_before in range(out_pos):
                b_op, _ = normalize_opcode(rung.instructions[idx_before].opcode)
                if b_op == "OR" and rung.instructions[idx_before].operands:
                    if _norm_operand_key(rung.instructions[idx_before].operands[0]) == coil_key:
                        seal_pos = idx_before
            if seal_pos is not None:
                has_break = False
                for idx_mid in range(seal_pos + 1, out_pos):
                    m_op, _ = normalize_opcode(rung.instructions[idx_mid].opcode)
                    m_spec = INSTRUCTION_SPEC.get(m_op)
                    if m_op in ("AND", "AND NOT", "AND LD", "AND UP", "AND DOWN") or (
                        m_spec and m_spec[2] == "compare"
                    ):
                        has_break = True
                        break
                if not has_break:
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            code="UNBREAKABLE_LATCH",
                            message=(
                                f"Coil '{coil_key}' seals itself in via OR with no break contact "
                                f"(AND / AND NOT) before OUT; once energized, it can never turn OFF."
                            ),
                            line_number=out_line,
                            rung_index=rung.index,
                            address=coil_key,
                        )
                    )

        # Static Check 2: Adjacent-rung deadlock (prev rung forces Y OFF when X=1, this rung requires X AND Y)
        if prev_rung_kills:
            for prev_coil_y, killed_by_x in prev_rung_kills:
                if killed_by_x in positive_inputs and prev_coil_y in positive_inputs:
                    # Confirm prev_coil_y is ANDed (not just ORed)
                    y_is_anded = any(
                        normalize_opcode(i.opcode)[0] == "AND"
                        and i.operands
                        and _norm_operand_key(i.operands[0]) == prev_coil_y
                        for i in rung.instructions
                    )
                    if y_is_anded:
                        issues.append(
                            ValidationIssue(
                                severity="warning",
                                code="ADJACENT_RUNG_DEADLOCK",
                                message=(
                                    f"Potential scan-order deadlock: previous rung forces '{prev_coil_y}' OFF "
                                    f"whenever '{killed_by_x}' is ON, but Rung {rung.index} requires BOTH "
                                    f"'{killed_by_x}' and '{prev_coil_y}' ON simultaneously."
                                ),
                                line_number=rung.instructions[0].line_number,
                                rung_index=rung.index,
                                address=prev_coil_y,
                            )
                        )

        # Record kills produced by this rung for checking against the next rung
        current_kills: list[tuple[str, str]] = []
        for coil_key, out_pos, _ in rung_coils:
            # Any AND NOT X right before OUT Y (after last OR) forces Y=0 whenever X=1
            last_or = -1
            for idx_before in range(out_pos):
                if normalize_opcode(rung.instructions[idx_before].opcode)[0] in ("OR", "OR NOT", "OR LD"):
                    last_or = idx_before
            for idx_after in range(last_or + 1, out_pos):
                b_op, _ = normalize_opcode(rung.instructions[idx_after].opcode)
                if b_op == "AND NOT" and rung.instructions[idx_after].operands:
                    current_kills.append((coil_key, _norm_operand_key(rung.instructions[idx_after].operands[0])))
        prev_rung_kills = current_kills

    if il_depth > 0:
        issues.append(
            ValidationIssue(
                severity="error",
                code="UNCLOSED_IL",
                message=f"{il_depth} IL (Interlock) block(s) missing matching ILC.",
            )
        )

    for lbl in sorted(jmp_labels - jme_labels):
        issues.append(
            ValidationIssue(
                severity="error",
                code="MISSING_JME",
                message=f"JMP {lbl} has no matching JME {lbl}.",
            )
        )

    for lbl in sorted(sbs_labels - sbn_labels):
        issues.append(
            ValidationIssue(
                severity="error",
                code="MISSING_SBN",
                message=f"SBS {lbl} calls subroutine {lbl}, which has no SBN {lbl} definition.",
            )
        )

    for addr, locs in coil_writes.items():
        if len(locs) > 1:
            rung_list = ", ".join(str(r) for r, _ in locs)
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="DUPLICATE_COIL",
                    message=f"Duplicate coil write to '{addr}' in rungs: {rung_list}. Last rung wins!",
                    rung_index=locs[-1][0],
                    line_number=locs[-1][1],
                    address=addr,
                )
            )

    for addr in sorted(set(coil_writes) & set(set_rset_writes)):
        c_rungs = ", ".join(str(r) for r, _ in coil_writes[addr])
        s_rungs = ", ".join(str(r) for r, _ in set_rset_writes[addr])
        issues.append(
            ValidationIssue(
                severity="warning",
                code="MIXED_COIL_SET_RSET",
                message=(
                    f"Address '{addr}' is written by both OUT/KEEP (rungs {c_rungs}) "
                    f"and SET/RSET (rungs {s_rungs}); OUT overwrites latched state every scan."
                ),
                rung_index=set_rset_writes[addr][0][0],
                line_number=set_rset_writes[addr][0][1],
                address=addr,
            )
        )

    if rungs and not has_end:
        issues.append(
            ValidationIssue(
                severity="info",
                code="MISSING_END",
                message="Program does not include an END(001) instruction (fine for partial sections/snippets).",
            )
        )

    return issues


def format_cxp_clipboard(rungs: list[Rung], include_comments: bool = False) -> str:
    """Format rungs into tab-separated CX-Programmer Mnemonic View clipboard text."""
    lines: list[str] = []
    for rung in rungs:
        if include_comments and rung.comment:
            lines.append(f"; Rung {rung.index}: {rung.comment}")
        for inst in rung.instructions:
            if inst.operands:
                lines.append("\t".join([inst.opcode, *inst.operands]))
            else:
                lines.append(inst.opcode)
    return "\n".join(lines)


def render_ladder_ascii(rungs: list[Rung]) -> str:
    """Render parsed mnemonic rungs as readable ASCII ladder diagrams in execution order."""
    blocks: list[str] = []
    for rung in rungs:
        header = f"Rung {rung.index}" + (f" // {rung.comment}" if rung.comment else "")
        lines = [header]
        chain: list[str] = []
        emitted_output = False
        branch_indent = 4

        def flush_output(out_str: str) -> None:
            nonlocal emitted_output, branch_indent, chain
            if not emitted_output:
                left = "|" + "".join(chain) if chain else "|----"
                lines.append(left + out_str)
                branch_indent = max(1, len(left) - 1)
                chain = []
                emitted_output = True
            else:
                mid = "".join(chain)
                lines.append("|" + (" " * branch_indent) + "+" + mid + out_str)
                chain = []

        for inst in rung.instructions:
            base_op, _ = normalize_opcode(inst.opcode)
            spec = INSTRUCTION_SPEC.get(base_op)
            cat = spec[2] if spec else "func"
            op_str = " ".join(inst.operands)

            if base_op == "LD":
                chain.append(f"--[ {op_str} ]")
            elif base_op == "LD NOT":
                chain.append(f"--[/{op_str} ]")
            elif base_op == "AND":
                chain.append(f"--[ {op_str} ]")
            elif base_op == "AND NOT":
                chain.append(f"--[/{op_str} ]")
            elif base_op in ("LD UP", "AND UP"):
                chain.append(f"--[^{op_str} ]")
            elif base_op in ("LD DOWN", "AND DOWN"):
                chain.append(f"--[v{op_str} ]")
            elif base_op == "OR":
                chain.append(f" || [ {op_str} ]")
            elif base_op == "OR NOT":
                chain.append(f" || [/{op_str} ]")
            elif base_op in ("OR UP", "OR DOWN"):
                mark = "^" if base_op.endswith("UP") else "v"
                chain.append(f" || [{mark}{op_str} ]")
            elif base_op in ("AND LD", "OR LD"):
                chain.append(f"--<{base_op}>")
            elif cat == "compare" or (cat == "input_start" and base_op.startswith("LD ") and base_op != "LD NOT"):
                chain.append(f"--[{inst.opcode} {op_str}]")
            elif base_op == "OUT TR":
                chain.append(f"--<TR {op_str}>")
            elif base_op == "LD TR":
                chain.append(f"--<TR {op_str}>")
            elif base_op == "OUT":
                flush_output(f"--( {op_str} )--|")
            elif base_op == "OUT NOT":
                flush_output(f"--(/{op_str} )--|")
            elif base_op in ("SET", "RSET", "KEEP", "DIFU", "DIFD"):
                flush_output(f"--[{inst.opcode} {op_str}]--|")
            else:
                flush_output(f"--[{inst.opcode}" + (f" {op_str}" if op_str else "") + "]--|")

        if not emitted_output:
            left = "|" + "".join(chain) if chain else "|----"
            lines.append(left + "----|")

        blocks.append("\n".join(lines))

    return "\n\n".join(blocks)


def generate_pattern(
    pattern: str,
    params: dict[str, str],
) -> tuple[str, list[dict[str, str]]]:
    """Generate ready-to-paste Omron CX-Programmer mnemonics + suggested symbols for common PLC patterns.

    Supported patterns:
    - start_stop_latch
    - motor_starter
    - on_delay_timer
    - off_delay_timer
    - counter
    - one_shot_toggle
    - analog_alarm
    - scaling
    """
    p = pattern.strip().lower()

    if p == "start_stop_latch":
        start = params.get("start", "0.00")
        stop = params.get("stop", "0.01")
        out = params.get("output", "100.00")
        code = "\n".join(
            [
                f"; Start/Stop Seal-In Latch ({out}) - Fail-safe NC Stop ({stop})",
                f"LD\t{start}",
                f"OR\t{out}",
                f"AND\t{stop}",
                f"OUT\t{out}",
            ]
        )
        syms = [
            {"name": "PB_Start", "data_type": "BOOL", "address": start, "comment": "Start Pushbutton (NO)"},
            {"name": "PB_Stop_NC", "data_type": "BOOL", "address": stop, "comment": "Stop Pushbutton (NC fail-safe: 1=OK, 0=Stop)"},
            {"name": "Latch_Out", "data_type": "BOOL", "address": out, "comment": "Latched Output"},
        ]
        return code, syms

    if p == "motor_starter":
        start = params.get("start", "0.00")
        stop = params.get("stop", "0.01")
        estop = params.get("estop", "0.02")
        overload = params.get("overload", "0.03")
        motor = params.get("motor", "100.00")
        fault = params.get("fault_lamp", "100.01")
        code = "\n".join(
            [
                f"; Motor Starter with Fail-Safe NC Stop, E-Stop, and Overload ({motor})",
                f"LD\t{start}",
                f"OR\t{motor}",
                f"AND\t{stop}",
                f"AND\t{estop}",
                f"AND NOT\t{overload}",
                f"OUT\t{motor}",
                f"; Overload Fault Indication ({fault})",
                f"LD\t{overload}",
                f"OUT\t{fault}",
            ]
        )
        syms = [
            {"name": "Motor_Start_PB", "data_type": "BOOL", "address": start, "comment": "Motor Start PB (NO)"},
            {"name": "Motor_Stop_NC", "data_type": "BOOL", "address": stop, "comment": "Motor Stop PB (NC fail-safe: 1=OK, 0=Stop)"},
            {"name": "EStop_Healthy", "data_type": "BOOL", "address": estop, "comment": "Emergency Stop OK (NC fail-safe: 1=OK)"},
            {"name": "Motor_Overload", "data_type": "BOOL", "address": overload, "comment": "Thermal Overload Trip (1=Tripped)"},
            {"name": "Motor_Run_CMD", "data_type": "BOOL", "address": motor, "comment": "Motor Contactor Command"},
            {"name": "Motor_Fault_Lamp", "data_type": "BOOL", "address": fault, "comment": "Motor Fault Indicator"},
        ]
        return code, syms

    if p == "on_delay_timer":
        trigger = params.get("trigger", "0.00")
        timer_no = params.get("timer_no", "0000")
        preset = params.get("preset", "#50")
        out = params.get("output", "100.00")
        inst_name = "TIMX" if preset.startswith("&") else "TIM"
        t_addr = f"T{int(timer_no):04d}" if timer_no.isdigit() else f"T{timer_no}"
        code = "\n".join(
            [
                f"; On-Delay Timer {t_addr} ({preset})",
                f"LD\t{trigger}",
                f"{inst_name}\t{timer_no}\t{preset}",
                f"LD\t{t_addr}",
                f"OUT\t{out}",
            ]
        )
        syms = [
            {"name": "TON_Trigger", "data_type": "BOOL", "address": trigger, "comment": "On-Delay Trigger"},
            {"name": "TON_Timer", "data_type": "TIMER", "address": t_addr, "comment": f"On-Delay Timer ({preset})"},
            {"name": "TON_Done_Out", "data_type": "BOOL", "address": out, "comment": "On-Delay Output"},
        ]
        return code, syms

    if p == "off_delay_timer":
        trigger = params.get("trigger", "0.00")
        timer_no = params.get("timer_no", "0001")
        preset = params.get("preset", "#50")
        out = params.get("output", "100.00")
        inst_name = "TIMX" if preset.startswith("&") else "TIM"
        t_addr = f"T{int(timer_no):04d}" if timer_no.isdigit() else f"T{timer_no}"
        code = "\n".join(
            [
                f"; Off-Delay Timer {t_addr} ({preset})",
                f"LD NOT\t{trigger}",
                f"AND\t{out}",
                f"{inst_name}\t{timer_no}\t{preset}",
                f"LD\t{trigger}",
                f"OR\t{out}",
                f"AND NOT\t{t_addr}",
                f"OUT\t{out}",
            ]
        )
        syms = [
            {"name": "TOF_Trigger", "data_type": "BOOL", "address": trigger, "comment": "Off-Delay Trigger"},
            {"name": "TOF_Timer", "data_type": "TIMER", "address": t_addr, "comment": f"Off-Delay Timer ({preset})"},
            {"name": "TOF_Out", "data_type": "BOOL", "address": out, "comment": "Off-Delay Output"},
        ]
        return code, syms

    if p == "counter":
        count_in = params.get("count_in", "0.00")
        reset_in = params.get("reset_in", "0.01")
        counter_no = params.get("counter_no", "0000")
        preset = params.get("preset", "#10")
        done_out = params.get("output", "100.00")
        inst_name = "CNTX" if preset.startswith("&") else "CNT"
        c_addr = f"C{int(counter_no):04d}" if counter_no.isdigit() else f"C{counter_no}"
        code = "\n".join(
            [
                f"; Counter {c_addr} (Preset {preset})",
                f"LD\t{count_in}",
                f"LD\t{reset_in}",
                f"{inst_name}\t{counter_no}\t{preset}",
                f"LD\t{c_addr}",
                f"OUT\t{done_out}",
            ]
        )
        syms = [
            {"name": "CNT_Pulse", "data_type": "BOOL", "address": count_in, "comment": "Count Pulse Input"},
            {"name": "CNT_Reset", "data_type": "BOOL", "address": reset_in, "comment": "Counter Reset Input"},
            {"name": "CNT_Counter", "data_type": "COUNTER", "address": c_addr, "comment": f"Counter ({preset})"},
            {"name": "CNT_Done", "data_type": "BOOL", "address": done_out, "comment": "Counter Complete Output"},
        ]
        return code, syms

    if p == "one_shot_toggle":
        pb = params.get("button", "0.00")
        edge_bit = params.get("edge_bit", "W0.00")
        out = params.get("output", "100.00")
        code = "\n".join(
            [
                f"; Rising-Edge Toggle Flip-Flop ({out})",
                f"LD\t{pb}",
                f"DIFU\t{edge_bit}",
                f"LD\t{edge_bit}",
                f"AND NOT\t{out}",
                f"LD NOT\t{edge_bit}",
                f"AND\t{out}",
                "OR LD",
                f"OUT\t{out}",
            ]
        )
        syms = [
            {"name": "Toggle_PB", "data_type": "BOOL", "address": pb, "comment": "Momentary Toggle Pushbutton"},
            {"name": "Toggle_OneShot", "data_type": "BOOL", "address": edge_bit, "comment": "Rising Edge One-Shot"},
            {"name": "Toggle_Out", "data_type": "BOOL", "address": out, "comment": "Toggled Output"},
        ]
        return code, syms

    if p == "analog_alarm":
        pv = params.get("pv", "D100")
        high_sp = params.get("high_sp", "D102")
        reset_sp = params.get("reset_sp", "D104")
        alarm_bit = params.get("alarm_bit", "W10.00")
        code = "\n".join(
            [
                f"; High Analog Alarm with Hysteresis ({pv} vs {high_sp}/{reset_sp})",
                f"LD >=\t{pv}\t{high_sp}",
                f"SET\t{alarm_bit}",
                f"LD <\t{pv}\t{reset_sp}",
                f"RSET\t{alarm_bit}",
            ]
        )
        syms = [
            {"name": "Analog_PV", "data_type": "INT", "address": pv, "comment": "Process Value"},
            {"name": "Alarm_High_SP", "data_type": "INT", "address": high_sp, "comment": "High Alarm Setpoint"},
            {"name": "Alarm_Reset_SP", "data_type": "INT", "address": reset_sp, "comment": "High Alarm Reset (Hysteresis)"},
            {"name": "High_Alarm", "data_type": "BOOL", "address": alarm_bit, "comment": "High Alarm Active"},
        ]
        return code, syms

    if p == "scaling":
        raw_in = params.get("raw_in", "CIO2000")
        param_start = params.get("param_start", "D200")
        scaled_out = params.get("scaled_out", "D210")
        code = "\n".join(
            [
                f"; Linear Scaling SCL2 ({raw_in} -> {scaled_out}, params {param_start}..)",
                "LD\tP_On",
                f"SCL2\t{raw_in}\t{param_start}\t{scaled_out}",
            ]
        )
        syms = [
            {"name": "Analog_Raw", "data_type": "INT", "address": raw_in, "comment": "Raw Analog Channel"},
            {"name": "Scale_Params", "data_type": "INT", "address": param_start, "comment": "SCL2 Parameter Block Start (3 words)"},
            {"name": "Analog_Scaled", "data_type": "INT", "address": scaled_out, "comment": "Scaled Engineering Value"},
        ]
        return code, syms

    supported = [
        "start_stop_latch",
        "motor_starter",
        "on_delay_timer",
        "off_delay_timer",
        "counter",
        "one_shot_toggle",
        "analog_alarm",
        "scaling",
    ]
    raise ValueError(f"Unknown pattern '{pattern}'. Supported patterns: {', '.join(supported)}")
