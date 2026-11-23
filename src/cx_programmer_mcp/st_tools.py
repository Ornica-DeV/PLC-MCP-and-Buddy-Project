"""Omron CX-Programmer Structured Text (ST) Function Block generator and linter."""

from __future__ import annotations

import re
from cx_programmer_mcp.models import ValidationIssue

_RE_VALID_FB_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def generate_st_fb(template: str, fb_name: str | None = None) -> dict[str, str]:
    """Generate an Omron CX-Programmer Function Block (variable table + ST body).

    Supported templates:
    - analog_scale
    - motor_control
    - debounce
    - alarm_hysteresis
    - moving_average
    """
    t = template.strip().lower()
    if fb_name is not None and fb_name.strip():
        clean_name = fb_name.strip()
        if not _RE_VALID_FB_NAME.match(clean_name):
            raise ValueError(
                f"Invalid Function Block name '{fb_name}': must be a valid IEC identifier (letters, digits, '_')."
            )
    else:
        clean_name = None

    if t == "analog_scale":
        name = clean_name or "FB_AnalogScale"
        variables = "\n".join(
            [
                "VAR_INPUT",
                "    RawValue : INT;       (* Raw ADC count, e.g. 0..4000 *)",
                "    RawMin   : REAL;      (* Raw minimum, e.g. 0.0 *)",
                "    RawMax   : REAL;      (* Raw maximum, e.g. 4000.0 *)",
                "    EngMin   : REAL;      (* Engineering minimum, e.g. 0.0 *)",
                "    EngMax   : REAL;      (* Engineering maximum, e.g. 100.0 *)",
                "    Clamp    : BOOL;      (* Clamp output to EngMin..EngMax *)",
                "END_VAR",
                "VAR_OUTPUT",
                "    ScaledValue : REAL;   (* Scaled engineering value *)",
                "    Error       : BOOL;   (* True if RawMax = RawMin *)",
                "END_VAR",
                "VAR",
                "    rRaw : REAL;",
                "    rSpan : REAL;",
                "END_VAR",
            ]
        )
        body = "\n".join(
            [
                "(* Linear scaling for Omron CX-Programmer ST Function Block *)",
                "rSpan := RawMax - RawMin;",
                "IF rSpan = 0.0 THEN",
                "    Error := TRUE;",
                "    ScaledValue := 0.0;",
                "ELSE",
                "    Error := FALSE;",
                "    rRaw := INT_TO_REAL(RawValue);",
                "    ScaledValue := ((rRaw - RawMin) / rSpan) * (EngMax - EngMin) + EngMin;",
                "    IF Clamp THEN",
                "        IF ScaledValue < EngMin THEN",
                "            ScaledValue := EngMin;",
                "        ELSIF ScaledValue > EngMax THEN",
                "            ScaledValue := EngMax;",
                "        END_IF;",
                "    END_IF;",
                "END_IF;",
            ]
        )
        return {"fb_name": name, "variables": variables, "st_body": body}

    if t == "motor_control":
        name = clean_name or "FB_MotorControl"
        variables = "\n".join(
            [
                "VAR_INPUT",
                "    StartCmd    : BOOL;   (* Start command *)",
                "    StopCmd     : BOOL;   (* Stop command, TRUE = stop *)",
                "    InterlockOK : BOOL;   (* Safety/E-Stop healthy *)",
                "    Overload    : BOOL;   (* Thermal overload trip *)",
                "    ResetFault  : BOOL;   (* Fault reset pushbutton *)",
                "END_VAR",
                "VAR_OUTPUT",
                "    RunOut      : BOOL;   (* Motor contactor output *)",
                "    Faulted     : BOOL;   (* Latched fault status *)",
                "END_VAR",
            ]
        )
        body = "\n".join(
            [
                "(* Motor Starter Control FB with Fault Latching *)",
                "IF Overload THEN",
                "    Faulted := TRUE;",
                "ELSIF ResetFault AND NOT Overload THEN",
                "    Faulted := FALSE;",
                "END_IF;",
                "",
                "IF NOT InterlockOK OR StopCmd OR Faulted THEN",
                "    RunOut := FALSE;",
                "ELSIF StartCmd THEN",
                "    RunOut := TRUE;",
                "END_IF;",
            ]
        )
        return {"fb_name": name, "variables": variables, "st_body": body}

    if t == "debounce":
        name = clean_name or "FB_Debounce"
        variables = "\n".join(
            [
                "VAR_INPUT",
                "    RawInput   : BOOL;    (* Unfiltered sensor input *)",
                "    Pulse100ms : BOOL;    (* Connect P_0_1s clock pulse *)",
                "    DelayTicks : UINT;    (* Number of 100ms ticks to debounce *)",
                "END_VAR",
                "VAR_OUTPUT",
                "    FilteredOut : BOOL;   (* Debounced output *)",
                "END_VAR",
                "VAR",
                "    PrevPulse : BOOL;",
                "    TickEdge  : BOOL;",
                "    Count     : UINT;",
                "END_VAR",
            ]
        )
        body = "\n".join(
            [
                "(* Rising edge of 100ms clock pulse *)",
                "TickEdge := Pulse100ms AND NOT PrevPulse;",
                "PrevPulse := Pulse100ms;",
                "",
                "IF RawInput <> FilteredOut THEN",
                "    IF TickEdge THEN",
                "        Count := Count + 1;",
                "    END_IF;",
                "    IF Count >= DelayTicks THEN",
                "        FilteredOut := RawInput;",
                "        Count := 0;",
                "    END_IF;",
                "ELSE",
                "    Count := 0;",
                "END_IF;",
            ]
        )
        return {"fb_name": name, "variables": variables, "st_body": body}

    if t == "alarm_hysteresis":
        name = clean_name or "FB_AlarmHysteresis"
        variables = "\n".join(
            [
                "VAR_INPUT",
                "    PV         : REAL;    (* Process Value *)",
                "    HighSP     : REAL;    (* High Alarm Setpoint *)",
                "    Deadband   : REAL;    (* Hysteresis deadband >= 0.0 *)",
                "    Enable     : BOOL;    (* Enable alarm evaluation *)",
                "END_VAR",
                "VAR_OUTPUT",
                "    HighAlarm  : BOOL;    (* Alarm active *)",
                "END_VAR",
            ]
        )
        body = "\n".join(
            [
                "IF NOT Enable THEN",
                "    HighAlarm := FALSE;",
                "ELSIF PV >= HighSP THEN",
                "    HighAlarm := TRUE;",
                "ELSIF PV <= (HighSP - Deadband) THEN",
                "    HighAlarm := FALSE;",
                "END_IF;",
            ]
        )
        return {"fb_name": name, "variables": variables, "st_body": body}

    if t == "moving_average":
        name = clean_name or "FB_MovingAverage4"
        variables = "\n".join(
            [
                "VAR_INPUT",
                "    SampleIn : REAL;      (* New sample value *)",
                "    Trigger  : BOOL;      (* Sample trigger pulse *)",
                "END_VAR",
                "VAR_OUTPUT",
                "    Average  : REAL;      (* 4-sample moving average *)",
                "END_VAR",
                "VAR",
                "    PrevTrig : BOOL;",
                "    S0 : REAL;",
                "    S1 : REAL;",
                "    S2 : REAL;",
                "    S3 : REAL;",
                "END_VAR",
            ]
        )
        body = "\n".join(
            [
                "IF Trigger AND NOT PrevTrig THEN",
                "    S3 := S2;",
                "    S2 := S1;",
                "    S1 := S0;",
                "    S0 := SampleIn;",
                "    Average := (S0 + S1 + S2 + S3) / 4.0;",
                "END_IF;",
                "PrevTrig := Trigger;",
            ]
        )
        return {"fb_name": name, "variables": variables, "st_body": body}

    supported = ["analog_scale", "motor_control", "debounce", "alarm_hysteresis", "moving_average"]
    raise ValueError(f"Unknown ST template '{template}'. Supported: {', '.join(supported)}")


def _strip_comments_and_mask_strings(code: str) -> tuple[str, list[ValidationIssue]]:
    """Strip (* ... *) comments, mask string literals, and flag unclosed comments or '//' comments."""
    issues: list[ValidationIssue] = []
    out: list[str] = []
    i = 0
    n = len(code)
    line_no = 1

    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        # Block comment (* ... *)
        if ch == "(" and nxt == "*":
            start_line = line_no
            i += 2
            closed = False
            while i < n:
                if code[i] == "*" and i + 1 < n and code[i + 1] == ")":
                    i += 2
                    closed = True
                    break
                if code[i] == "\n":
                    out.append("\n")
                    line_no += 1
                i += 1
            if not closed:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="ST_UNCLOSED_COMMENT",
                        message="Unclosed block comment '(* ... *)'.",
                        line_number=start_line,
                    )
                )
            continue

        # Single-quoted or double-quoted string literal -> mask contents with placeholder
        if ch in ("'", '"'):
            quote = ch
            out.append(quote)
            i += 1
            while i < n:
                c = code[i]
                if c == "\n":
                    out.append("\n")
                    line_no += 1
                    i += 1
                    break
                if c == "$" and i + 1 < n:
                    # IEC escape sequence ($', $N, etc.)
                    i += 2
                    continue
                if c == quote:
                    out.append(quote)
                    i += 1
                    break
                out.append("x")
                i += 1
            continue

        # C-style // comment (outside strings and block comments)
        if ch == "/" and nxt == "/":
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="ST_SLASH_COMMENT",
                    message="Use IEC block comments (* ... *) in CX-Programmer ST; '//' may not be supported on older CX-P versions.",
                    line_number=line_no,
                )
            )
            while i < n and code[i] != "\n":
                i += 1
            continue

        if ch == "\n":
            line_no += 1
        out.append(ch)
        i += 1

    return "".join(out), issues


_RE_BLOCK_TOKEN = re.compile(
    r"\b(END_IF|IF|END_FOR|FOR|END_WHILE|WHILE|END_CASE|CASE)\b",
    re.IGNORECASE,
)


def lint_st_code(code: str) -> list[ValidationIssue]:
    """Lint Omron CX-Programmer IEC 61131-3 Structured Text code for syntax & compatibility issues."""
    cleaned, issues = _strip_comments_and_mask_strings(code)
    lines = cleaned.splitlines()

    block_depths = {"IF": 0, "FOR": 0, "WHILE": 0, "CASE": 0}
    paren_depth = 0
    pending_assign_line: int | None = None

    for line_no, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line:
            continue

        upper = line.upper()

        # If a previous multi-line assignment was open and this line starts a new control block
        # without terminating the previous statement, flag the previous line.
        if pending_assign_line is not None and paren_depth == 0:
            if re.match(r"^(IF|ELSIF|ELSE|END_IF|FOR|END_FOR|WHILE|END_WHILE|CASE|END_CASE)\b", upper):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="ST_MISSING_SEMICOLON",
                        message="Assignment statement appears to be missing a trailing semicolon ';'.",
                        line_number=pending_assign_line,
                    )
                )
                pending_assign_line = None

        # Detect C-style equality / inequality operators
        if "==" in line or "!=" in line:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="ST_C_STYLE_OP",
                    message="Use IEC operators '=' and '<>' instead of '==' or '!='.",
                    line_number=line_no,
                )
            )

        # Track block nesting in order on the line (handles single-line IF ... THEN ... END_IF;)
        for m_blk in _RE_BLOCK_TOKEN.finditer(line):
            kw = m_blk.group(1).upper()
            if kw.startswith("END_"):
                base = kw[4:]
                block_depths[base] -= 1
                if block_depths[base] < 0:
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            code=f"ST_UNEXPECTED_{kw}",
                            message=f"Unexpected '{kw}' without a matching opening '{base}'.",
                            line_number=line_no,
                        )
                    )
                    block_depths[base] = 0
            else:
                block_depths[kw] += 1

        # Header checks: IF / ELSIF / FOR / WHILE
        if re.match(r"^IF\b", upper):
            if "THEN" not in upper:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="ST_MISSING_THEN",
                        message="IF statement is missing THEN.",
                        line_number=line_no,
                    )
                )
            cond_part = line.split("THEN", 1)[0] if "THEN" in upper else line
            if ":=" in cond_part:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="ST_ASSIGN_IN_CONDITION",
                        message="Assignment ':=' used inside IF condition; use '=' for equality.",
                        line_number=line_no,
                    )
                )
        elif re.match(r"^ELSIF\b", upper):
            if "THEN" not in upper:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="ST_MISSING_THEN",
                        message="ELSIF statement is missing THEN.",
                        line_number=line_no,
                    )
                )
            cond_part = line.split("THEN", 1)[0] if "THEN" in upper else line
            if ":=" in cond_part:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="ST_ASSIGN_IN_CONDITION",
                        message="Assignment ':=' used inside ELSIF condition; use '=' for equality.",
                        line_number=line_no,
                    )
                )
        elif re.match(r"^FOR\b", upper):
            if not re.search(r"\bDO\b", upper):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="ST_MISSING_DO",
                        message="FOR loop header is missing DO.",
                        line_number=line_no,
                    )
                )
        elif re.match(r"^WHILE\b", upper):
            if not re.search(r"\bDO\b", upper):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="ST_MISSING_DO",
                        message="WHILE loop header is missing DO.",
                        line_number=line_no,
                    )
                )
            cond_part = re.split(r"\bDO\b", line, maxsplit=1, flags=re.IGNORECASE)[0]
            if ":=" in cond_part:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="ST_ASSIGN_IN_CONDITION",
                        message="Assignment ':=' used inside WHILE condition; use '=' for equality.",
                        line_number=line_no,
                    )
                )

        # Check standalone '=' instead of ':=' (only outside parentheses and NOT '=>' output mapping!)
        if (
            paren_depth == 0
            and not re.match(r"^(IF|ELSIF|WHILE|UNTIL|CASE|FOR|VAR|END_)", upper)
            and re.match(r"^[A-Za-z_][A-Za-z0-9_\.\[\]]*\s*=\s*[^=>]", line)
        ):
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="ST_ASSIGNMENT_OPERATOR",
                    message="Possible assignment using '=' instead of ':='.",
                    line_number=line_no,
                )
            )

        # Missing semicolon on END_IF / END_FOR / END_WHILE / END_CASE
        if re.match(r"^END_(IF|FOR|WHILE|CASE)\b", upper) and not line.endswith(";"):
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="ST_MISSING_SEMICOLON",
                    message="Block terminator appears to be missing a trailing semicolon ';'.",
                    line_number=line_no,
                )
            )

        # Track multi-line assignment semicolon termination (excluding FOR/IF/ELSIF/WHILE headers and paren calls)
        was_in_parens = paren_depth > 0
        paren_depth = max(0, paren_depth + line.count("(") - line.count(")"))

        is_control_header = bool(re.match(r"^(IF|ELSIF|FOR|WHILE|CASE|VAR|END_)", upper))
        if not is_control_header and not was_in_parens and paren_depth == 0:
            if ":=" in line:
                if line.endswith(";"):
                    pending_assign_line = None
                else:
                    # Might be a multi-line expression; defer check until next line or EOF
                    if pending_assign_line is not None:
                        issues.append(
                            ValidationIssue(
                                severity="error",
                                code="ST_MISSING_SEMICOLON",
                                message="Statement appears to be missing a trailing semicolon ';'.",
                                line_number=pending_assign_line,
                            )
                        )
                    pending_assign_line = line_no
            elif pending_assign_line is not None and line.endswith(";"):
                pending_assign_line = None
        elif pending_assign_line is not None and paren_depth == 0 and line.endswith(";"):
            pending_assign_line = None

    if pending_assign_line is not None:
        issues.append(
            ValidationIssue(
                severity="error",
                code="ST_MISSING_SEMICOLON",
                message="Statement appears to be missing a trailing semicolon ';'.",
                line_number=pending_assign_line,
            )
        )

    for kw, depth in block_depths.items():
        if depth != 0:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code=f"ST_UNBALANCED_{kw}",
                    message=f"Unbalanced {kw} / END_{kw} blocks (net depth: {depth}).",
                )
            )

    return issues
