"""Safe 2-pass Omron .cxt I/O address remapper (supports cyclic swaps without collisions)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_INPUT_DEVICES = {"SW4", "SW5", "EMG", "SW1", "SW2", "SW3", "SW6"} | {
    f"REED{i}" for i in range(1, 11)
}
_OUTPUT_DEVICES = {f"SOL{i}" for i in range(1, 9)} | {"LAMP1", "LAMP2"}

_ALIASES: dict[str, str] = {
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

_RE_CIO_BIT = re.compile(r"^(?:CIO)?(\d+)\.(\d{1,2})$", re.IGNORECASE)
_RE_MARKER = re.compile(r"^\$\?St\$Bk\?_#\[(\d+)\]$")
_RE_LIST_START = re.compile(r"^BEGIN_LIST_\$#\[(\d+)\]$")
_RE_LIST_END = re.compile(r"^END_LIST_\$#\[(\d+)\];?$")


def _normalize_bit_addr(raw: str) -> str:
    txt = str(raw).strip()
    m = _RE_CIO_BIT.match(txt)
    if not m:
        raise ValueError(f"Expected Omron CIO bit address like '0.00' or '100.03', got '{raw}'.")
    ch = int(m.group(1))
    bit = int(m.group(2))
    if not (0 <= bit <= 15):
        raise ValueError(f"Bit index must be 00..15 in '{raw}'.")
    return f"{ch}.{bit:02d}"


def _load_json_arg(spec: str) -> Any:
    s = spec.strip()
    if s.startswith("{"):
        return json.loads(s)
    p = Path(s)
    if not p.exists() or p.is_dir():
        raise FileNotFoundError(f"JSON file not found: {p}")
    return json.loads(p.read_text(encoding="utf-8-sig"))


def _normalize_io_profile(obj: Any) -> dict[str, str]:
    if not isinstance(obj, dict):
        raise ValueError("I/O profile must be a JSON object.")
    raw = obj["io_map"] if ("io_map" in obj and isinstance(obj["io_map"], dict)) else obj
    out: dict[str, str] = {}
    for k, v in raw.items():
        clean_k = re.sub(r"[\s\-]+", "_", str(k).strip().upper())
        canon = _ALIASES.get(clean_k, clean_k)
        out[canon] = _normalize_bit_addr(str(v))
    return out


def build_address_map(
    map_spec: str | None = None,
    from_io_spec: str | None = None,
    to_io_spec: str | None = None,
) -> dict[str, str]:
    """Build validated old_addr -> new_addr mapping from --map or --from-io/--to-io."""
    raw_pairs: dict[str, str] = {}
    if map_spec:
        obj = _load_json_arg(map_spec)
        if not isinstance(obj, dict):
            raise ValueError("--map must be a JSON object mapping old_addr -> new_addr.")
        for old_a, new_a in obj.items():
            old_n = _normalize_bit_addr(str(old_a))
            new_n = _normalize_bit_addr(str(new_a))
            if old_n != new_n:
                raw_pairs[old_n] = new_n
    elif from_io_spec and to_io_spec:
        from_map = _normalize_io_profile(_load_json_arg(from_io_spec))
        to_map = _normalize_io_profile(_load_json_arg(to_io_spec))
        for dev in sorted(set(from_map) & set(to_map)):
            old_n = from_map[dev]
            new_n = to_map[dev]
            if old_n != new_n:
                if old_n in raw_pairs and raw_pairs[old_n] != new_n:
                    raise ValueError(
                        f"Conflicting remaps for source address '{old_n}': '{raw_pairs[old_n]}' vs '{new_n}'."
                    )
                raw_pairs[old_n] = new_n
    else:
        raise ValueError("Provide either --map OR both --from-io and --to-io.")

    targets: dict[str, str] = {}
    for src, dst in raw_pairs.items():
        if dst in targets and targets[dst] != src:
            raise ValueError(
                f"Duplicate target address '{dst}' in remap from '{targets[dst]}' and '{src}'."
            )
        targets[dst] = src
    return raw_pairs


def remap_cxt_text(text: str, addr_map: dict[str, str]) -> tuple[str, int]:
    """Perform scope-safe 2-pass remapping inside ladder mnemonic and symbol list blocks only."""
    if not addr_map:
        return text, 0

    keys_sorted = sorted(addr_map.keys(), key=len, reverse=True)
    # Match optional CIO prefix (e.g. CIO0.00 or 0.00) with strict token boundaries
    alts = "|".join(rf"(?:CIO)?{re.escape(k)}" for k in keys_sorted)
    token_re = re.compile(rf"(?<![A-Za-z0-9_.])({alts})(?![A-Za-z0-9_.])", re.IGNORECASE)

    placeholder_for_old: dict[str, str] = {}
    new_for_placeholder: dict[str, str] = {}
    for idx, (old_a, new_a) in enumerate(addr_map.items()):
        ph = f"__CXP_REMAP_{idx}__"
        placeholder_for_old[old_a.upper()] = ph
        new_for_placeholder[ph] = new_a

    def _to_placeholder(line: str) -> tuple[str, int]:
        cnt = 0

        def _repl(m: re.Match[str]) -> str:
            nonlocal cnt
            matched = m.group(1).upper()
            stripped = matched[3:] if matched.startswith("CIO") else matched
            ph = placeholder_for_old.get(stripped)
            if ph is None:
                return m.group(0)
            cnt += 1
            return ph

        return token_re.sub(_repl, line), cnt

    in_omron_block: str | None = None
    in_omron_list: str | None = None
    in_simple_symbols = False
    simple_section_kind: str | None = None

    total_replacements = 0
    lines_out: list[str] = []
    # Preserve original newline convention when writing back
    ends_with_nl = text.endswith("\n")
    raw_lines = text.splitlines()

    for line in raw_lines:
        s = line.strip()

        # Track Omron native $?St$Bk?_#[N] blocks
        m_mark = _RE_MARKER.match(s)
        if m_mark:
            mid = m_mark.group(1)
            in_omron_block = None if in_omron_block == mid else mid
            lines_out.append(line)
            continue

        # Track Omron native BEGIN_LIST_$#[N] ... END_LIST_$#[N];
        m_lstart = _RE_LIST_START.match(s)
        if m_lstart:
            in_omron_list = m_lstart.group(1)
            lines_out.append(line)
            continue
        m_lend = _RE_LIST_END.match(s)
        if m_lend and in_omron_list == m_lend.group(1):
            in_omron_list = None
            lines_out.append(line)
            continue

        # Track simplified .cxt blocks
        upper_s = s.upper()
        if upper_s == "BEGIN SYMBOLS":
            in_simple_symbols = True
            lines_out.append(line)
            continue
        if upper_s == "END SYMBOLS":
            in_simple_symbols = False
            lines_out.append(line)
            continue
        if upper_s.startswith(("BEGIN SECTION ", "SECTION ")):
            simple_section_kind = "ladder"
            lines_out.append(line)
            continue
        if upper_s in ("END SECTION", "END PROGRAM", "END PLC"):
            simple_section_kind = None
            lines_out.append(line)
            continue
        if simple_section_kind is not None and re.match(r"^KIND\s*[:=]\s*ST$", s, re.IGNORECASE):
            simple_section_kind = "st"
            lines_out.append(line)
            continue

        # Only touch lines inside ladder mnemonic or symbol table scopes
        in_ladder_scope = (
            (in_omron_block is not None and not s.startswith("'"))
            or (simple_section_kind == "ladder" and not s.startswith((";", "//", "'", "(*", "RUNG ")))
        )
        in_symbol_scope = (in_omron_list is not None) or in_simple_symbols

        if in_ladder_scope or in_symbol_scope:
            p1_line, n = _to_placeholder(line)
            if n:
                p2_line = p1_line
                for ph, new_a in new_for_placeholder.items():
                    p2_line = p2_line.replace(ph, new_a)
                total_replacements += n
                lines_out.append(p2_line)
                continue

        lines_out.append(line)

    result = "\n".join(lines_out) + ("\n" if ends_with_nl else "")
    return result, total_replacements


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Safe 2-pass .cxt I/O address remapper")
    parser.add_argument("--input", required=True, help="Source .cxt file path")
    parser.add_argument("--output", required=True, help="Destination .cxt file path")
    parser.add_argument("--map", dest="map_spec", default=None, help="JSON dict or file path of {old_addr: new_addr}")
    parser.add_argument("--from-io", dest="from_io", default=None, help="Source bench_io.json file path or inline JSON")
    parser.add_argument("--to-io", dest="to_io", default=None, help="Target bench_io.json file path or inline JSON")
    parser.add_argument("--force", action="store_true", help="Allow overwriting --input in place")
    args = parser.parse_args(argv)

    src = Path(args.input).resolve()
    dst = Path(args.output).resolve()
    if not src.exists() or src.is_dir():
        print(json.dumps({"error": f"Source file does not exist: {src}"}), file=sys.stderr)
        return 1
    if src == dst and not args.force:
        print(
            json.dumps({"error": "Refusing to overwrite --input in place. Choose a new --output path or pass --force."}),
            file=sys.stderr,
        )
        return 1

    try:
        addr_map = build_address_map(
            map_spec=args.map_spec,
            from_io_spec=args.from_io,
            to_io_spec=args.to_io,
        )
        src_text = src.read_text(encoding="utf-8-sig")
        remapped_text, count = remap_cxt_text(src_text, addr_map)
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(remapped_text, encoding="utf-8")
    print(
        json.dumps(
            {
                "input": str(src),
                "output": str(dst),
                "address_map": addr_map,
                "replacements": count,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
