"""Omron PLC (CJ/CS/CP series in CX-Programmer) memory address parser and validator."""

from __future__ import annotations

import re
from cx_programmer_mcp.models import OmronAddress

# System flags built into Omron CJ/CS/CP PLCs
SYSTEM_FLAGS: dict[str, str] = {
    "P_On": "Always ON Flag (CF113 / A200.11 equivalent)",
    "P_Off": "Always OFF Flag (CF114)",
    "P_First_Cycle": "First Cycle Flag (A200.11) - ON for 1 scan at RUN",
    "P_First_Cycle_Task": "Task Started Flag (A200.15)",
    "P_0_02s": "0.02 second clock pulse (CF103)",
    "P_0_1s": "0.1 second clock pulse (CF100)",
    "P_0_2s": "0.2 second clock pulse (CF101)",
    "P_1s": "1.0 second clock pulse (CF102)",
    "P_1min": "1 minute clock pulse (CF104)",
    "P_ER": "Instruction Execution Error Flag (CF003)",
    "P_CY": "Carry Flag (CF004)",
    "P_GT": "Greater Than Flag (CF005)",
    "P_EQ": "Equals Flag (CF006)",
    "P_LT": "Less Than Flag (CF007)",
    "P_N": "Negative Flag (CF008)",
    "P_OF": "Overflow Flag (CF009)",
    "P_UF": "Underflow Flag (CF010)",
    "P_AER": "Access Error Flag (CF011)",
    "P_Step": "Step Flag (A200.12)",
    "P_IO_Verify_Err": "I/O Verification Error Flag",
    "P_Low_Battery": "Battery Error Flag (A402.04)",
}
_SYSTEM_FLAGS_LOWER = {k.lower(): (k, v) for k, v in SYSTEM_FLAGS.items()}

# Memory area metadata: (description, is_retentive, max_channel_default, bit_addressable)
MEMORY_AREAS: dict[str, tuple[str, bool, int, bool]] = {
    "CIO": ("Core I/O Area (inputs, outputs, internal relays)", False, 6143, True),
    "W": ("Work Area (internal work bits/words)", False, 511, True),
    "H": ("Holding Area (retentive across power cycles)", True, 511, True),
    "A": ("Auxiliary Area (system status & control bits/words)", True, 959, True),
    "D": ("Data Memory Area (retentive general-purpose words)", True, 32767, True),
    "E": ("Extended Data Memory (EM banks E0_0..EC_32767)", True, 32767, True),
    "T": ("Timer Completion Flag / PV (T0000..T4095)", False, 4095, False),
    "C": ("Counter Completion Flag / PV (C0000..C4095)", True, 4095, False),
    "CF": ("Condition Flag (CF000..CF114)", False, 114, False),
    "IR": ("Index Register (IR0..IR15)", False, 15, False),
    "DR": ("Data Register (DR0..DR15)", False, 15, False),
    "TK": ("Task Flag (TK0..TK31)", False, 31, False),
}

# Regex patterns for Omron addresses
_RE_BARE_CIO = re.compile(r"^(\d{1,4})(?:\.(\d{1,2}))?$")
_RE_EM = re.compile(r"^E([0-9A-Fa-f])_(\d{1,5})(?:\.(\d{1,2}))?$", re.IGNORECASE)
_RE_PREFIXED = re.compile(
    r"^(CIO|WR|HR|AR|DM|TIM|CNT|CF|IR|DR|TK|W|H|A|D|T|C)\s*(\d{1,5})(?:\.(\d{1,2}))?$",
    re.IGNORECASE,
)
_RE_INDIRECT_DM = re.compile(r"^(@|\*)?(D|E[0-9A-Fa-f]_)(\d{1,5})$", re.IGNORECASE)
# Supports: ,IR0, +1,IR0++, ,IR0+, ,IR0-, ,IR0--, --,IR0, DR0,IR0
_RE_INDEX_INDIRECT = re.compile(
    r"^(?:(DR\d{1,2})|([+-]?\d+)|(--))?,(IR\d{1,2})(\+\+|\+|--|-)?$",
    re.IGNORECASE,
)
_RE_BCD_HEX = re.compile(r"^#([0-9A-Fa-f]{1,8})$")
_RE_UINT = re.compile(r"^&(\d+)$")
_RE_INT = re.compile(r"^[+-]\d+$")
_RE_REAL = re.compile(r"^[+-]?\d+\.\d+(?:[eE][+-]?\d+)?$")
_RE_SYMBOL = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_AREA_ALIASES = {
    "WR": "W",
    "HR": "H",
    "AR": "A",
    "DM": "D",
    "TIM": "T",
    "CNT": "C",
}


def parse_address(raw: str, allow_symbols: bool = True) -> OmronAddress:
    """Parse and validate an Omron CX-Programmer address, constant, system flag, or symbol.

    Set allow_symbols=False when validating the Address column of a Symbol Table so
    unknown memory area prefixes (e.g. 'Z999') are reported as invalid instead of symbols.
    """
    token = raw.strip()
    if not token:
        return OmronAddress(
            raw=raw,
            normalized="",
            kind="invalid",
            error="Empty address",
        )

    # 1. System flags (e.g., P_On, P_1s)
    if token.lower() in _SYSTEM_FLAGS_LOWER:
        canonical, desc = _SYSTEM_FLAGS_LOWER[token.lower()]
        return OmronAddress(
            raw=raw,
            normalized=canonical,
            kind="system_flag",
            area="P",
            is_bit=True,
            description=desc,
        )

    # 2. Constants: #BCD/Hex, &Unsigned, +Signed/-Signed
    if _RE_BCD_HEX.match(token):
        return OmronAddress(
            raw=raw,
            normalized=token.upper(),
            kind="constant",
            constant_format="BCD_HEX",
            description=f"BCD/Hexadecimal constant {token.upper()}",
        )
    if _RE_UINT.match(token):
        return OmronAddress(
            raw=raw,
            normalized=token,
            kind="constant",
            constant_format="UINT",
            description=f"Unsigned decimal constant {token}",
        )
    if _RE_INT.match(token):
        return OmronAddress(
            raw=raw,
            normalized=token,
            kind="constant",
            constant_format="INT",
            description=f"Signed decimal constant {token}",
        )

    # 3. Indirect / Index register addressing (e.g., *D100, @D100, ,IR0, ,IR0+, +1,IR0++, DR0,IR0)
    m_ind = _RE_INDIRECT_DM.match(token)
    if m_ind and m_ind.group(1):
        prefix, area_part, ch_str = m_ind.groups()
        area = "E" if area_part.upper().startswith("E") else "D"
        ch = int(ch_str)
        if ch > 32767:
            return OmronAddress(
                raw=raw,
                normalized=token,
                kind="invalid",
                area=area,
                channel=ch,
                error=f"{area} indirect channel {ch} exceeds maximum 32767",
            )
        mode = "BCD indirect" if prefix == "@" else "Binary indirect"
        return OmronAddress(
            raw=raw,
            normalized=token.upper(),
            kind="memory",
            area=area,
            channel=ch,
            is_bit=False,
            is_retentive=True,
            description=f"{mode} addressing via {area_part.upper()}{ch}",
        )

    m_ir = _RE_INDEX_INDIRECT.match(token)
    if m_ir:
        dr_part, _num_off, _pre_dec, ir_part, _post_mod = m_ir.groups()
        ir_num = int(ir_part[2:])
        if ir_num > 15:
            return OmronAddress(
                raw=raw,
                normalized=token,
                kind="invalid",
                area="IR",
                channel=ir_num,
                error=f"IR index {ir_num} exceeds maximum 15",
            )
        if dr_part:
            dr_num = int(dr_part[2:])
            if dr_num > 15:
                return OmronAddress(
                    raw=raw,
                    normalized=token,
                    kind="invalid",
                    area="DR",
                    channel=dr_num,
                    error=f"DR index {dr_num} exceeds maximum 15",
                )
        return OmronAddress(
            raw=raw,
            normalized=token.upper(),
            kind="memory",
            area="IR",
            channel=ir_num,
            is_bit=False,
            description=f"Index register indirect addressing ({token.upper()})",
        )

    # 4. Extended Memory (EM): E0_100 or E0_100.05 (banks 0..C on CJ/CS)
    m_em = _RE_EM.match(token)
    if m_em:
        bank_hex, ch_str, bit_str = m_em.groups()
        bank = int(bank_hex, 16)
        ch = int(ch_str)
        bit = int(bit_str) if bit_str is not None else None
        if ch > 32767:
            return OmronAddress(
                raw=raw, normalized=token, kind="invalid", error=f"EM channel {ch} exceeds 32767"
            )
        if bit is not None and not (0 <= bit <= 15):
            return OmronAddress(
                raw=raw, normalized=token, kind="invalid", error=f"Bit {bit} out of range 00-15"
            )
        norm = f"E{bank_hex.upper()}_{ch}" + (f".{bit:02d}" if bit is not None else "")
        return OmronAddress(
            raw=raw,
            normalized=norm,
            kind="memory",
            area="E",
            bank=bank,
            channel=ch,
            bit=bit,
            is_bit=bit is not None,
            is_retentive=True,
            description=f"Extended Memory Bank {bank_hex.upper()} channel {ch}"
            + (f" bit {bit:02d}" if bit is not None else ""),
        )

    # 5. Prefixed memory areas: CIO, W, H, A, D, T, C, CF, IR, DR, TK
    m_pref = _RE_PREFIXED.match(token)
    if m_pref:
        raw_area, ch_str, bit_str = m_pref.groups()
        area = _AREA_ALIASES.get(raw_area.upper(), raw_area.upper())
        ch = int(ch_str)
        bit = int(bit_str) if bit_str is not None else None
        desc, retentive, max_ch, bit_ok = MEMORY_AREAS[area]

        if ch > max_ch:
            return OmronAddress(
                raw=raw,
                normalized=token,
                kind="invalid",
                area=area,
                channel=ch,
                error=f"{area} channel {ch} exceeds typical maximum {max_ch}",
            )
        if bit is not None:
            if not bit_ok:
                return OmronAddress(
                    raw=raw,
                    normalized=token,
                    kind="invalid",
                    area=area,
                    channel=ch,
                    bit=bit,
                    error=f"Area {area} does not support bit addressing (.{bit_str})",
                )
            if not (0 <= bit <= 15):
                return OmronAddress(
                    raw=raw,
                    normalized=token,
                    kind="invalid",
                    area=area,
                    channel=ch,
                    bit=bit,
                    error=f"Bit {bit} out of range 00-15",
                )

        if area in ("T", "C"):
            norm = f"{area}{ch:04d}"
            is_bit = True  # Timer/Counter flags behave as bit contacts in LD/AND/OR
        elif area == "CIO":
            norm = f"{ch}.{bit:02d}" if bit is not None else f"CIO{ch}"
            is_bit = bit is not None
        elif area in ("CF", "TK"):
            norm = f"{area}{ch:03d}" if area == "CF" else f"{area}{ch}"
            is_bit = True
        else:
            norm = f"{area}{ch}" + (f".{bit:02d}" if bit is not None else "")
            is_bit = bit is not None

        return OmronAddress(
            raw=raw,
            normalized=norm,
            kind="memory",
            area=area,
            channel=ch,
            bit=bit,
            is_bit=is_bit,
            is_retentive=retentive,
            description=desc,
        )

    # 6. Bare CIO address (e.g., 0.00, 100.05, 200)
    m_cio = _RE_BARE_CIO.match(token)
    if m_cio:
        ch_str, bit_str = m_cio.groups()
        ch = int(ch_str)
        bit = int(bit_str) if bit_str is not None else None
        if ch > 6143:
            return OmronAddress(
                raw=raw,
                normalized=token,
                kind="invalid",
                area="CIO",
                channel=ch,
                error=f"CIO channel {ch} exceeds maximum 6143",
            )
        if bit is not None and not (0 <= bit <= 15):
            return OmronAddress(
                raw=raw,
                normalized=token,
                kind="invalid",
                area="CIO",
                channel=ch,
                bit=bit,
                error=f"Bit {bit} out of range 00-15 (Omron uses 16-bit channels 00-15)",
            )
        norm = f"{ch}.{bit:02d}" if bit is not None else f"CIO{ch}"
        return OmronAddress(
            raw=raw,
            normalized=norm,
            kind="memory",
            area="CIO",
            channel=ch,
            bit=bit,
            is_bit=bit is not None,
            is_retentive=False,
            description=MEMORY_AREAS["CIO"][0],
        )

    # 7. Real floating-point literal (e.g., +1.5, -1.5, 3.14159)
    if _RE_REAL.match(token):
        return OmronAddress(
            raw=raw,
            normalized=token,
            kind="constant",
            constant_format="REAL",
            description=f"Floating-point constant {token}",
        )

    # 8. Symbolic identifier (only permitted when allow_symbols=True)
    if allow_symbols and _RE_SYMBOL.match(token):
        return OmronAddress(
            raw=raw,
            normalized=token,
            kind="symbol",
            description=f"Symbolic identifier '{token}'",
        )

    return OmronAddress(
        raw=raw,
        normalized=token,
        kind="invalid",
        error=f"Unrecognized Omron address or operand format: '{token}'",
    )


def word_width_for_datatype(data_type: str) -> int:
    """Return the number of 16-bit words occupied by an Omron CX-Programmer data type."""
    dt = data_type.strip().upper()
    if dt in ("DINT", "UDINT", "DWORD", "REAL", "UDINT_BCD"):
        return 2
    if dt in ("LINT", "ULINT", "LWORD", "LREAL"):
        return 4
    return 1


def detect_address_overlaps(
    entries: list[tuple[str, str, str]],
) -> list[dict[str, str]]:
    """Detect memory overlaps among (name, address, data_type) tuples.

    Flags:
    - Exact duplicate addresses
    - Bit address overlapping with a word address in the same channel (e.g. W0 vs W0.01)
    - Multi-word data types (DINT/REAL/UDINT = 2 words, LINT/LREAL = 4 words) overlapping adjacent channels
    """
    channel_map: dict[tuple[str, int | None, int], list[tuple[str, str, int | None, str]]] = {}
    overlaps: list[dict[str, str]] = []

    for name, addr_str, data_type in entries:
        if data_type.strip().upper() == "NUMBER":
            continue
        parsed = parse_address(addr_str, allow_symbols=False)
        if parsed.kind != "memory" or parsed.area is None or parsed.channel is None:
            continue
        width = 1 if parsed.is_bit else word_width_for_datatype(data_type)
        for offset in range(width):
            key = (parsed.area, parsed.bank, parsed.channel + offset)
            channel_map.setdefault(key, []).append(
                (name, parsed.normalized, parsed.bit if offset == 0 else None, data_type)
            )

    seen_pairs: set[tuple[str, str]] = set()
    for (area, bank, ch), items in channel_map.items():
        if len(items) < 2:
            continue
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                n1, a1, b1, dt1 = items[i]
                n2, a2, b2, dt2 = items[j]
                if b1 is not None and b2 is not None and b1 != b2:
                    continue
                pair = tuple(sorted((f"{n1}@{a1}", f"{n2}@{a2}")))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                ch_label = f"E{bank:X}_{ch}" if area == "E" and bank is not None else f"{area}{ch}"
                if b1 == b2 and b1 is not None:
                    reason = f"Exact bit collision at {a1}"
                elif b1 is not None or b2 is not None:
                    reason = f"Bit/Word overlap on channel {ch_label} ({a1} [{dt1}] vs {a2} [{dt2}])"
                else:
                    reason = f"Word overlap on channel {ch_label} ({a1} [{dt1}] vs {a2} [{dt2}])"
                overlaps.append(
                    {
                        "symbol_a": n1,
                        "address_a": a1,
                        "symbol_b": n2,
                        "address_b": a2,
                        "channel": ch_label,
                        "reason": reason,
                    }
                )

    return overlaps
