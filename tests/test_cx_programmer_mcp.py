"""Unit and regression tests for Omron CX-Programmer MCP server v0.2."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cx_programmer_mcp.addressing import detect_address_overlaps, parse_address
from cx_programmer_mcp.cxp_codec import CxpDecompressionError, decode_project_bytes, is_cxp_dcl
from cx_programmer_mcp.cxt_parser import (
    export_companion_files,
    export_project_markdown,
    load_cxt_file,
    parse_cxt_text,
    search_cxt_project,
    serialize_cxt_project,
)
from cx_programmer_mcp.mnemonics import (
    format_cxp_clipboard,
    generate_pattern,
    parse_mnemonics,
    render_ladder_ascii,
    validate_mnemonics,
)
from cx_programmer_mcp.server import (
    check_address_overlaps,
    create_cxt_project,
    cross_reference_mnemonics,
    export_cxt_documentation,
    extract_cxt_section,
    generate_ladder_pattern,
    generate_st_function_block,
    generate_symbol_table,
    inspect_cxt_project,
    lint_structured_text,
    open_in_cx_programmer,
    parse_and_validate_mnemonics,
    parse_and_validate_symbols,
    parse_omron_addresses,
    search_cxt_file,
    unpack_cxp_to_cxt,
)
from cx_programmer_mcp.st_tools import generate_st_fb, lint_st_code
from cx_programmer_mcp.symbols import (
    build_cross_reference,
    format_symbol_table,
    parse_symbol_table,
    validate_symbols,
)

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"
OMRON_TUTORIAL_CXP = Path(r"C:\Program Files (x86)\OMRON\CX-One\CX-Programmer\Examples\tutorial.cxp")


# --- Addressing tests ---


def test_parse_omron_addresses():
    a1 = parse_address("0.00")
    assert a1.kind == "memory" and a1.area == "CIO" and a1.normalized == "0.00" and a1.is_bit

    a2 = parse_address("W10.15")
    assert a2.kind == "memory" and a2.area == "W" and a2.normalized == "W10.15" and not a2.is_retentive

    a3 = parse_address("H0.05")
    assert a3.kind == "memory" and a3.area == "H" and a3.is_retentive

    a4 = parse_address("D100")
    assert a4.kind == "memory" and a4.area == "D" and not a4.is_bit and a4.is_retentive

    a5 = parse_address("E0_1024.03")
    assert a5.kind == "memory" and a5.area == "E" and a5.bank == 0 and a5.channel == 1024 and a5.bit == 3

    a6 = parse_address("P_1s")
    assert a6.kind == "system_flag" and a6.normalized == "P_1s"

    a7 = parse_address("#50")
    assert a7.kind == "constant" and a7.constant_format == "BCD_HEX"

    a8 = parse_address("&100")
    assert a8.kind == "constant" and a8.constant_format == "UINT"

    # CP1E 3-digit timer/counter normalization
    assert parse_address("T000").normalized == "T0000"
    assert parse_address("C000").normalized == "C0000"

    # Index register modes (,IR0+, DR0,IR0)
    assert parse_address(",IR0+").kind == "memory"
    assert parse_address(",IR0++").kind == "memory"
    assert parse_address("DR0,IR0").kind == "memory"
    assert parse_address("DR16,IR0").kind == "invalid"

    # Strict mode rejects bogus area prefixes like Z999
    assert parse_address("Z999", allow_symbols=True).kind == "symbol"
    assert parse_address("Z999", allow_symbols=False).kind == "invalid"

    assert parse_address("0.16").kind == "invalid"


def test_detect_address_overlaps():
    overlaps = detect_address_overlaps(
        [
            ("Temp_PV", "D100", "REAL"),   # D100 + D101
            ("Pressure", "D101", "INT"),   # Overlaps D101!
            ("WorkWord", "W0", "UINT"),    # W0 word
            ("WorkBit", "W0.05", "BOOL"),  # Overlaps W0!
            ("BitA", "W1.00", "BOOL"),
            ("BitB", "W1.01", "BOOL"),     # Distinct bits -> no overlap
            ("TimerNum", "1", "NUMBER"),   # NUMBER constants never overlap memory
        ]
    )
    assert len(overlaps) == 2
    channels = {o["channel"] for o in overlaps}
    assert channels == {"D101", "W0"}


# --- Mnemonic & static safety tests ---


def test_parse_validate_and_render_mnemonics():
    code = """
    ; Motor latch
    LD 0.00
    OR 100.00
    AND 0.01
    OUT 100.00
    LD 100.00
    TIM 0000 #50
    LD T0000
    OUT 100.01
    END
    """
    rungs = parse_mnemonics(code)
    assert len(rungs) == 4
    assert rungs[0].comment == "Motor latch"
    issues = validate_mnemonics(rungs)
    assert [i for i in issues if i.severity in ("error", "warning")] == []

    ascii_out = render_ladder_ascii(rungs)
    assert "--[ 0.00 ]" in ascii_out
    assert "--( 100.00 )--|" in ascii_out

    clip = format_cxp_clipboard(rungs)
    assert "LD\t0.00" in clip
    assert "TIM\t0000\t#50" in clip


def test_real_cxp_compact_and_comparison_mnemonics():
    code = """
    LDNOT 0.00
    ANDNOT 0.01
    LD 0.02
    ORLD
    ANDLD
    OUT 100.00
    LD >= D100 &50
    AND <= D100 &100
    LD >=(325) D102 +10
    OR LD
    OUT 100.01
    LD UP 0.03
    AND DOWN 0.04
    OUT 100.02
    LD 0.05
    TIM T000 #020
    LD 0.06
    TIM RedLightTimer TimeInterval
    END(001)
    """
    rungs = parse_mnemonics(code)
    issues = validate_mnemonics(rungs)
    assert [i for i in issues if i.severity == "error"] == []

    ascii_out = render_ladder_ascii(rungs)
    assert "--[LD >= D100 &50]--[AND <= D100 &100]" in ascii_out
    assert "--[^0.03 ]--[v0.04 ]" in ascii_out


def test_static_safety_validators():
    # Catches duplicate coil, unclosed IL, BCD mismatch, mixed OUT+SET, unbreakable latch, and scan deadlock
    bad_code = """
    LD 0.00
    OR 100.03
    OUT 100.03
    LD T001
    OR 100.06
    ANDNOT 0.08
    OUT 100.06
    LD 0.08
    AND 0.10
    OR 100.04
    AND 100.06
    ANDNOT 0.06
    OUT 100.04
    LD 0.01
    OUT 100.00
    LD 0.02
    OUT 100.00
    LD 0.03
    SET 100.00
    LD 0.04
    IL
    TIM 0000 &50
    """
    rungs = parse_mnemonics(bad_code)
    issues = validate_mnemonics(rungs)
    codes = {i.code for i in issues}
    assert "UNBREAKABLE_LATCH" in codes
    assert "ADJACENT_RUNG_DEADLOCK" in codes
    assert "DUPLICATE_COIL" in codes
    assert "MIXED_COIL_SET_RSET" in codes
    assert "UNCLOSED_IL" in codes
    assert "BCD_VS_BINARY_TC" in codes


def test_generate_patterns_pass_full_workflow_b():
    patterns = (
        "start_stop_latch",
        "motor_starter",
        "on_delay_timer",
        "off_delay_timer",
        "counter",
        "one_shot_toggle",
        "analog_alarm",
        "scaling",
    )
    for pat in patterns:
        res = json.loads(generate_ladder_pattern(pat))
        assert res["validation_issues"] == [], f"Pattern {pat} had issues: {res['validation_issues']}"
        assert res["overlaps"] == []
        xref = json.loads(cross_reference_mnemonics(res["mnemonics_clipboard"], res["symbols_tsv"]))
        assert xref["duplicate_coils"] == []
        assert xref["undocumented_addresses"] == [], f"Pattern {pat} left undocumented: {xref['undocumented_addresses']}"


# --- Symbol & Cross-Reference tests ---


def test_symbol_validation_catches_bad_names_addresses_and_comments():
    bad_tsv = "1Bad Name\tFOO\tZ999\tDupLabel\nValidSym\tBOOL\t100.00\tDupLabel\nOtherSym\tBOOL\t100.01\tDupLabel"
    res = json.loads(parse_and_validate_symbols(bad_tsv))
    codes = {i["code"] for i in res["issues"]}
    assert "INVALID_SYMBOL_NAME" in codes
    assert "INVALID_SYMBOL_ADDRESS" in codes
    assert "UNKNOWN_DATA_TYPE" in codes
    assert "DUPLICATE_IO_COMMENT" in codes


def test_symbol_parsing_and_cross_reference():
    tsv = (EXAMPLES_DIR / "sample_symbols.tsv").read_text(encoding="utf-8")
    syms = parse_symbol_table(tsv)
    assert len(syms) == 5
    issues, overlaps = validate_symbols(syms)
    assert overlaps == []
    assert [i for i in issues if i.severity == "error"] == []

    formatted = format_symbol_table(syms, fmt="tsv")
    assert "PB_Start\tBOOL\t0.00\tStart Pushbutton" in formatted

    mnemonics = (EXAMPLES_DIR / "sample_ladder.txt").read_text(encoding="utf-8")
    rungs = parse_mnemonics(mnemonics)
    xref = build_cross_reference(rungs, syms)
    assert xref["duplicate_coils"] == []
    assert "100.01" in xref["undocumented_addresses"]
    unused_names = {u["name"] for u in xref["unused_symbols"]}
    assert "Temp_PV" in unused_names


# --- CXT / CXP Parser, Round-trip & Security tests ---


def test_cxt_load_search_and_camelcase_roundtrip(tmp_path: Path):
    sample_cxt = EXAMPLES_DIR / "sample_conveyor.cxt"
    proj = load_cxt_file(sample_cxt)
    assert proj.plc_name == "ConveyorLine1"
    assert proj.device_type == "CJ2M"
    assert proj.cpu_type == "CPU31"
    assert len(proj.io_table) == 3
    assert len(proj.global_symbols) == 12
    assert len(proj.programs) == 1
    assert len(proj.programs[0].sections) == 2

    # Verify CamelCase round-trip preserves non-default device/cpu types AND checks overlaps & ST symbols!
    created = json.loads(
        create_cxt_project(
            output_dir=str(tmp_path / "rt"),
            plc_name="CustomPLC",
            device_type="CP1L",
            cpu_type="L20",
            symbols=[
                {"name": "Start_PB", "data_type": "BOOL", "address": "0.00", "comment": "Start"},
                {"name": "Temp_PV", "data_type": "REAL", "address": "D100", "comment": "PV"},
                {"name": "BadOverlap", "data_type": "INT", "address": "D101", "comment": "Overlaps REAL"},
            ],
            sections=[
                {"name": "Main", "kind": "ladder", "content": "LD Start_PB\nOUT 100.00\nEND"},
                {"name": "Calc", "kind": "st", "content": "IF Temp_PV > 10.0 THEN\n    BadOverlap := 1;\nEND_IF;"},
            ],
        )
    )
    insp = json.loads(inspect_cxt_project(created["written_files"]["cxt"]))
    assert insp["plc_name"] == "CustomPLC"
    assert insp["device_type"] == "CP1L"
    assert insp["cpu_type"] == "L20"
    assert len(insp["overlaps"]) == 1
    assert insp["unused_symbol_count"] == 0  # Temp_PV & BadOverlap used in ST section!


def test_path_traversal_blocked_in_create_cxt_project(tmp_path: Path):
    sub = tmp_path / "sandbox" / "sub"
    res = json.loads(
        create_cxt_project(
            output_dir=str(sub),
            plc_name="..\\ESCAPED:bad<>?",
            sections=[{"name": "..\\sec", "kind": "ladder", "content": "LD 0.00\nOUT 100.00\nEND"}],
        )
    )
    assert "error" not in res
    for fpath in res["written_files"].values():
        p = Path(fpath).resolve()
        assert p.is_relative_to(sub.resolve())
        assert p.exists()


def test_omron_native_cxt_format_parsing():
    omron_cxt = """CXProgVer:="1.5";
WrittenByCXPVersion:="9.80";
Name:="DemoProj";
Resource[0]:=
BEGIN
 PLC:=
 BEGIN
  Name:="CP1E_Line";
  Config:="[DEV]DEV:CP1E;CLOCK:TRUE;CPU:N40;[NET]NET:SYNCUSB;";
 END;
 GlobalVariables:=
 BEGIN
  VariableList:=
  BEGIN_LIST_$#[1]
   ,0.00,BOOL,,PB_START;
   ,100.03,BOOL,,SOL3;
   ,T000,BOOL,,Timer1;
  END_LIST_$#[1];
 END;
 Programs:=
 BEGIN
  Program[0]:=
  BEGIN
   Name:="MainProg";
   Sections:=
   BEGIN
    Sec[0]:=
    BEGIN
     SecName:="Section1";
     ProgramData:=
     BEGIN
      R[0]:=
      BEGIN
       Com:="Start Seal-In Bug";
       SL:=
$?St$Bk?_#[2]
'  R0
LD 0.00
OR 100.03
OUT 100.03
$?St$Bk?_#[2]
       AtchCmts:=
       BEGIN
        CC:=0;
       END;
      END;
      R[1]:=
      BEGIN
       Com:="";
       SL:="";
      END;
     END;
    END;
    Sec[1]:=
    BEGIN
     SecName:="END";
     ProgramData:=
     BEGIN
      R[0]:=
      BEGIN
       Com:="";
       SL:=
$?St$Bk?_#[3]
END(001)
$?St$Bk?_#[3]
      END;
     END;
    END;
   END;
  END;
 END;
END;
"""
    proj = parse_cxt_text(omron_cxt)
    assert proj.source_format == "omron_cxt"
    assert proj.cxp_version == "9.80"
    assert proj.plc_name == "CP1E_Line"
    assert proj.device_type == "CP1E"
    assert proj.cpu_type == "N40"
    assert proj.network_type == "SYNCUSB"
    assert len(proj.global_symbols) == 3
    assert proj.global_symbols[0].is_io_comment is True
    assert proj.global_symbols[0].comment == "PB_START"
    assert len(proj.programs[0].sections[0].rungs) == 1
    assert proj.programs[0].sections[0].rungs[0].comment == "Start Seal-In Bug"


@pytest.mark.skipif(not OMRON_TUTORIAL_CXP.exists(), reason="Omron CX-Programmer tutorial.cxp not installed")
def test_real_omron_tutorial_cxp_decompression_and_inspection():
    unpacked = unpack_cxp_to_cxt(str(OMRON_TUTORIAL_CXP))
    assert 'CXProgVer:="1.5";' in unpacked
    assert 'Name:="TrafficController";' in unpacked

    insp = json.loads(inspect_cxt_project(str(OMRON_TUTORIAL_CXP)))
    assert insp["source_format"] == "cxp_dcl"
    assert insp["plc_name"] == "TrafficController"
    assert insp["device_type"] == "CS1H"
    assert insp["cpu_type"] == "CPU67"
    assert insp["total_symbol_count"] == 12
    assert insp["total_rung_count"] == 8
    assert [i for i in insp["validation_issues"] if i["severity"] == "error"] == []


def test_unrecognized_and_binary_files_report_clean_errors(tmp_path: Path):
    bin_file = tmp_path / "garbage.bin"
    bin_file.write_bytes(b"\x00\x01\x02\x03\x00\xff\xfe\x80randombinary")
    res_bin = json.loads(inspect_cxt_project(str(bin_file)))
    assert "error" in res_bin

    empty_file = tmp_path / "empty.cxt"
    empty_file.write_text("", encoding="utf-8")
    res_empty = json.loads(inspect_cxt_project(str(empty_file)))
    assert res_empty["source_format"] == "unknown"
    assert any(i["code"] == "UNRECOGNIZED_PROJECT_FORMAT" for i in res_empty["validation_issues"])


# --- Structured Text linter tests ---


def test_st_generation_and_overhauled_linter():
    for tpl in ("analog_scale", "motor_control", "debounce", "alarm_hysteresis", "moving_average"):
        fb = generate_st_fb(tpl)
        issues = lint_st_code(fb["st_body"])
        assert issues == [], f"Template {tpl} had lint issues: {issues}"

    # Valid tricky IEC 61131-3 ST constructs must have ZERO false positives
    valid_tricky = """
    (* Complex valid ST *)
    FOR i := 0 TO 9 DO
        Sum := Sum + Arr[i];
    END_FOR;
    Result :=
        (A + B) *
        (C - D);
    MyScale(
        RawValue := D100,
        RawMin := 0.0,
        ScaledValue => D200
    );
    Msg := 'http://example.com == ok';
    IF a = 1 THEN b := 2; END_IF;
    CASE State OF
        0: Motor := FALSE;
        1, 2: Motor := TRUE;
        ELSE Motor := FALSE;
    END_CASE;
    """
    assert lint_st_code(valid_tricky) == []

    # Invalid ST constructs must be caught
    bad_st = """
    // bad comment
    END_IF;
    IF A == B
        X = 1
    ELSIF A := 2
        Y := 3;
    END_IF;
    FOR i := 0 TO 5
        Z := i;
    END_FOR;
    (* unclosed comment
    """
    codes = {i.code for i in lint_st_code(bad_st)}
    assert "ST_SLASH_COMMENT" in codes
    assert "ST_UNEXPECTED_END_IF" in codes
    assert "ST_C_STYLE_OP" in codes
    assert "ST_MISSING_THEN" in codes
    assert "ST_ASSIGNMENT_OPERATOR" in codes
    assert "ST_ASSIGN_IN_CONDITION" in codes
    assert "ST_MISSING_DO" in codes
    assert "ST_UNCLOSED_COMMENT" in codes


# --- MCP Tool structured error-handling tests (no uncaught crashes) ---


def test_mcp_tools_never_crash_on_malformed_inputs(tmp_path: Path):
    missing = str(tmp_path / "does_not_exist.cxt")
    assert "error" in json.loads(inspect_cxt_project(missing))
    assert "error" in json.loads(inspect_cxt_project(""))
    assert "error" in json.loads(inspect_cxt_project(str(tmp_path)))
    assert "error" in json.loads(search_cxt_file(missing, "x"))
    assert "error" in json.loads(extract_cxt_section(missing, "Main"))
    assert "error" in json.loads(export_cxt_documentation(missing))
    assert "error" in json.loads(export_cxt_documentation(str(EXAMPLES_DIR / "sample_conveyor.cxt"), str(tmp_path)))
    assert "error" in json.loads(unpack_cxp_to_cxt(missing))
    assert "error" in json.loads(generate_ladder_pattern("unknown_pattern"))
    assert "error" in json.loads(generate_st_function_block("unknown_tpl"))
    assert "error" in json.loads(generate_st_function_block("debounce", fb_name="Bad Name;"))
    assert "error" in json.loads(parse_and_validate_symbols("a,b", delimiter=""))
    assert "error" in json.loads(parse_and_validate_symbols("a,b", delimiter="::"))
    assert "error" in json.loads(generate_symbol_table([{"address": "0.00"}]))
    assert "error" in json.loads(generate_symbol_table([{"name": "A", "address": "0.00"}], output_format="xml"))
    assert "error" in json.loads(create_cxt_project(str(tmp_path / "o1"), symbols=[{"address": "0.00"}]))
    assert "error" in json.loads(create_cxt_project(str(tmp_path / "o2"), io_units=[{"rack": "abc"}]))
    assert "error" in json.loads(create_cxt_project(str(tmp_path / "o3"), sections=[{"name": "S", "kind": "bad", "content": ""}]))
    assert "error" in json.loads(open_in_cx_programmer(missing))
    assert "error" in json.loads(open_in_cx_programmer(""))

    # Empty search query returns empty hits cleanly instead of dumping entire project
    empty_srch = json.loads(search_cxt_file(str(EXAMPLES_DIR / "sample_conveyor.cxt"), ""))
    assert empty_srch["symbol_matches"] == [] and empty_srch["rung_matches"] == []
