"""Unit and regression tests for Omron CX-Programmer MCP server v0.2."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import anyio
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import cx_programmer_mcp.server as server_mod
import cx_programmer_mcp.study_buddy as study_buddy_mod
from cx_programmer_mcp import __version__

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
from cx_programmer_mcp.exam_rules import check_exam_rules
from cx_programmer_mcp.live_ui import LiveHudServer
from cx_programmer_mcp.mnemonics import (
    format_cxp_clipboard,
    generate_pattern,
    parse_mnemonics,
    render_ladder_ascii,
    validate_mnemonics,
)
from cx_programmer_mcp.server import (
    build_verified_cxt,
    check_address_overlaps,
    check_cp1e_exam_rules,
    create_cxt_project,
    cross_reference_mnemonics,
    export_cxt_documentation,
    extract_cxt_section,
    generate_ladder_pattern,
    generate_st_function_block,
    generate_symbol_table,
    get_study_buddy_status,
    inspect_cxt_project,
    lint_structured_text,
    open_in_cx_programmer,
    parse_and_validate_mnemonics,
    parse_and_validate_symbols,
    parse_omron_addresses,
    search_cxt_file,
    simulate_pneumatic_ladder,
    start_study_buddy,
    stop_study_buddy,
    study_live_status_resource,
    unpack_cxp_to_cxt,
)
from cx_programmer_mcp.simulator import simulate_ladder
from cx_programmer_mcp.st_tools import generate_st_fb, lint_st_code
from cx_programmer_mcp.study_buddy import StudyBuddySession, looks_like_cxp_mnemonics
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
    for bad_plc, bad_sec in [
        ("..\\ESCAPED:bad<>?", "..\\sec"),
        ("../ESCAPED/bad", "../sec/sub"),
    ]:
        res = json.loads(
            create_cxt_project(
                output_dir=str(sub),
                plc_name=bad_plc,
                sections=[{"name": bad_sec, "kind": "ladder", "content": "LD 0.00\nOUT 100.00\nEND"}],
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


# --- v0.3.0 Exam Rules, Simulator, Study Buddy & Live HUD tests ---


def test_exam_rules_strict_and_work_bits():
    bad_strict = """
    LD 0.00
    SET W0.00
    LD W0.00
    OUT 100.03
    LD 0.05
    OUT 100.04
    LD 0.01
    AND NOT 0.02
    OUT 100.00
    END(001)
    """
    rungs_bad = parse_mnemonics(bad_strict)
    strict_res = check_exam_rules(rungs_bad, profile="cp1e_strict")
    codes = {i["code"] for i in strict_res["issues"]}
    assert not strict_res["passed"]
    assert "FORBIDDEN_INSTRUCTION" in codes
    assert "FORBIDDEN_MEMORY_AREA" in codes
    assert "MISSING_SOLENOID_INTERLOCK" in codes
    assert "SINGLE_ACTING_PULSE_RISK" in codes

    # Work-bit profile allows W0.00-W0.07 and CX-P auto OUT TR / LD TR, rejects W0.08
    tr_and_work = """
    LD 0.00
    OUT TR 0
    OUT W0.00
    LD TR 0
    OUT W0.08
    END(001)
    """
    rungs_w = parse_mnemonics(tr_and_work)
    w_res = check_exam_rules(rungs_w, profile="cp1e_work_bits", allowed_work_bits="W0.00-W0.07")
    w_errs = [i for i in w_res["issues"] if i["severity"] == "error"]
    assert len(w_errs) == 1
    assert w_errs[0]["code"] == "FORBIDDEN_MEMORY_AREA"
    assert w_errs[0]["address"] == "W0.08"


def test_simulator_problem_x_passing_and_faults():
    valid_problem_x = """
    ; CNT C000 counts 3 cycles when B- finishes retracting to 0.08
    LD 0.08
    AND 100.06
    LDNOT 101.03
    ANDNOT 101.02
    OR 0.01
    CNT 0000 #3

    ; LR Master Run Latch
    LD 0.00
    AND 0.06
    AND 0.08
    AND 0.03
    ANDNOT 101.02
    OR 101.03
    ANDNOT C000
    ANDNOT 0.01
    OUT 101.03

    ; Startup delay 2.0s
    LD 101.03
    TIM 0000 #020

    ; 2s wait after A- before B-
    LD 101.03
    AND 0.06
    AND 0.07
    TIM 0002 #020

    ; B- retract (placed before A+/B+ so 100.06 drops before next cycle starts)
    LD T002
    OR 100.06
    AND 101.03
    ANDNOT 0.08
    ANDNOT 100.05
    ANDNOT 0.01
    OUT 100.06

    ; A+ extend
    LD T000
    AND 0.06
    AND 0.08
    ANDNOT 100.04
    OR 100.03
    AND 101.03
    ANDNOT 0.05
    ANDNOT 100.04
    ANDNOT 0.01
    OUT 100.03

    ; B+ extend
    LD T000
    AND 0.06
    AND 0.08
    ANDNOT 100.06
    OR 100.05
    AND 101.03
    ANDNOT 0.07
    ANDNOT 100.06
    ANDNOT 0.01
    OUT 100.05

    ; 3s dwell once A+ and B+ extended
    LD 101.03
    AND 0.05
    AND 0.07
    TIM 0001 #030

    ; A- retract
    LD T001
    OR 100.04
    AND 101.03
    ANDNOT 0.06
    ANDNOT 100.03
    ANDNOT 0.01
    OUT 100.04

    ; Done lamp LG
    LD C000
    OR 101.02
    ANDNOT 0.01
    OUT 101.02

    ; C+ hold while Done
    LD 101.02
    OUT 100.00
    END(001)
    """
    rungs = parse_mnemonics(valid_problem_x)
    rules = check_exam_rules(rungs, profile="cp1e_strict")
    assert rules["passed"], f"Unexpected strict rule errors: {rules['issues']}"

    sim = simulate_ladder(rungs, rig_preset="cp1e_ab_da_c_sa", exam_preset="problem_x", max_seconds=35.0)
    assert sim["passed"], f"Problem X simulation failed: faults={sim['faults']}, checks={sim['exam_checks']}"
    assert all(c["passed"] for c in sim["exam_checks"])

    # Solenoid collision + single-acting chatter + sequence stall
    collision_code = """
    LD 0.00
    OUT 100.03
    LD 0.00
    OUT 100.04
    END(001)
    """
    col_sim = simulate_ladder(parse_mnemonics(collision_code), max_seconds=5.0)
    assert not col_sim["passed"]
    assert any(f["code"] == "SOLENOID_COLLISION" for f in col_sim["faults"])

    chatter_code = """
    LD 0.00
    OR 101.03
    OUT 101.03
    LD 101.03
    ANDNOT 0.02
    OUT 100.00
    END(001)
    """
    chat_sim = simulate_ladder(parse_mnemonics(chatter_code), max_seconds=5.0)
    assert any(f["code"] == "SPRING_CHATTER" for f in chat_sim["faults"])

    stall_code = """
    LD 0.00
    OR 101.03
    OUT 101.03
    END(001)
    """
    stall_sim = simulate_ladder(parse_mnemonics(stall_code), max_seconds=10.0)
    assert any(f["code"] == "SEQUENCE_STALL" for f in stall_sim["faults"])


def test_simulator_problem_m1_memory_cascade():
    valid_problem_m1 = """
    ; CNT C000 counts 2 full cycles on A- returning to 0.06
    LD 0.06
    AND 100.04
    LDNOT 101.03
    ANDNOT 101.02
    OR 0.01
    CNT 0000 #2

    ; LR Master Run Latch
    LD 0.00
    AND 0.06
    AND 0.08
    AND 0.10
    ANDNOT 101.02
    OR 101.03
    ANDNOT C000
    ANDNOT 0.01
    OUT 101.03

    ; W0.00 = 1st B+ dwell completed
    LD T000
    OR W0.00
    AND 101.03
    ANDNOT 100.04
    ANDNOT 0.01
    OUT W0.00

    ; W0.01 = C+ dwell completed
    LD T001
    OR W0.01
    AND 101.03
    ANDNOT 100.04
    ANDNOT 0.01
    OUT W0.01

    ; W0.02 = C- back home after W0.01
    LD W0.01
    AND 0.10
    OR W0.02
    AND 101.03
    ANDNOT 100.04
    ANDNOT 0.01
    OUT W0.02

    ; W0.03 = 2nd B+ reached 0.07
    LD W0.02
    AND 0.07
    OR W0.03
    AND 101.03
    ANDNOT 100.04
    ANDNOT 0.01
    OUT W0.03

    ; W0.04 = 2nd B- reached 0.08 -> unclamp A-
    LD W0.03
    AND 0.08
    OR W0.04
    AND 101.03
    ANDNOT 0.06
    ANDNOT 0.01
    OUT W0.04

    ; A+ extend at cycle start
    LD 101.03
    AND 0.06
    AND 0.08
    AND 0.10
    ANDNOT W0.00
    ANDNOT W0.04
    ANDNOT 100.04
    OR 100.03
    AND 101.03
    ANDNOT 0.05
    ANDNOT 100.04
    ANDNOT 0.01
    OUT 100.03

    ; B+ extend (1st visit after A+, 2nd visit after C-)
    LD 101.03
    AND 0.05
    AND 0.08
    AND 0.10
    ANDNOT W0.00
    ANDNOT W0.04
    LD 101.03
    AND W0.02
    ANDNOT W0.03
    ANDNOT W0.04
    OR LD
    ANDNOT 100.06
    OR 100.05
    AND 101.03
    ANDNOT 0.07
    ANDNOT 100.06
    ANDNOT 0.01
    OUT 100.05

    ; T000 = 2.0s dwell on 1st B+ only
    LD 101.03
    AND 0.07
    ANDNOT W0.00
    TIM 0000 #020

    ; B- retract (1st after T000/W0.00, 2nd immediately via W0.03)
    LD W0.00
    AND 0.07
    OR W0.03
    AND 0.07
    OR 100.06
    AND 101.03
    ANDNOT 0.08
    ANDNOT 100.05
    ANDNOT 0.01
    OUT 100.06

    ; C+ extend
    LD 101.03
    AND W0.00
    AND 0.08
    AND 0.10
    ANDNOT W0.01
    ANDNOT 100.04
    ANDNOT 101.01
    OR 101.00
    AND 101.03
    ANDNOT 0.09
    ANDNOT 101.01
    ANDNOT 0.01
    OUT 101.00

    ; T001 = 2.0s dwell on C+
    LD 101.03
    AND 0.09
    ANDNOT W0.01
    TIM 0001 #020

    ; C- retract
    LD W0.01
    AND 0.09
    OR 101.01
    AND 101.03
    ANDNOT 0.10
    ANDNOT 101.00
    ANDNOT 0.01
    OUT 101.01

    ; A- unclamp
    LD W0.04
    AND 0.05
    OR 100.04
    AND 101.03
    ANDNOT 0.06
    ANDNOT 100.03
    ANDNOT 0.01
    OUT 100.04

    ; LG Done Lamp
    LD C000
    OR 101.02
    ANDNOT 0.01
    OUT 101.02
    END(001)
    """
    rungs = parse_mnemonics(valid_problem_m1)
    rules = check_exam_rules(rungs, profile="cp1e_work_bits", allowed_work_bits="W0.00-W0.07")
    assert rules["passed"], f"Problem M1 rule errors: {rules['issues']}"

    sim = simulate_ladder(rungs, rig_preset="cp1e_abc_da", exam_preset="problem_m1", max_seconds=35.0)
    assert sim["passed"], f"Problem M1 sim failed: faults={sim['faults']}, checks={sim['exam_checks']}"
    assert all(c["passed"] for c in sim["exam_checks"])


def test_study_buddy_save_diff_socratic_and_clipboard(tmp_path: Path):
    import time

    proj_file = tmp_path / "practice.cxt"
    proj_file.write_text(
        "\n".join(
            [
                "BEGIN PLC CP1E_Study",
                "DeviceType = CP1E",
                "CPUType = N40",
                "BEGIN PROGRAM MainProg",
                "BEGIN SECTION Main",
                "RUNG 0",
                "LD\t0.00",
                "OUT\tW0.00",
                "END RUNG",
                "RUNG 1",
                "LD\tW0.00",
                "OUT\t100.03",
                "END RUNG",
                "END SECTION",
                "END PROGRAM",
                "END PLC",
            ]
        ),
        encoding="utf-8",
    )

    session = StudyBuddySession(str(proj_file), exam_preset="freeform", watch_clipboard=False)
    try:
        session.start()
        snap0 = session.get_snapshot(reveal_hint_tier=0, include_all_hints_for_hud=False)
        assert snap0["summary"]["error_count"] >= 1
        card0 = snap0["coaching_cards"][0]
        assert card0["revealed_hints"] == {}  # Socratic mode hides spoilers at tier 0

        snap_t2 = session.get_snapshot(reveal_hint_tier=2, include_all_hints_for_hud=False)
        assert set(snap_t2["coaching_cards"][0]["revealed_hints"].keys()) == {"tier_1", "tier_2"}

        # Simulate Ctrl+S save fixing W0.00 restricted bit
        time.sleep(0.05)
        proj_file.write_text(
            "\n".join(
                [
                    "BEGIN PLC CP1E_Study",
                    "DeviceType = CP1E",
                    "CPUType = N40",
                    "BEGIN PROGRAM MainProg",
                    "BEGIN SECTION Main",
                    "RUNG 0",
                    "LD\t0.00",
                    "ANDNOT\t100.04",
                    "OUT\t100.03",
                    "END RUNG",
                    "RUNG 1",
                    "LD\t0.05",
                    "ANDNOT\t100.03",
                    "OUT\t100.04",
                    "END RUNG",
                    "END SECTION",
                    "END PROGRAM",
                    "END PLC",
                ]
            ),
            encoding="utf-8",
        )

        # Wait briefly for file watcher debounce (0.35s + poll 0.25s)
        deadline = time.monotonic() + 3.0
        while session.save_count < 1 and time.monotonic() < deadline:
            time.sleep(0.1)

        snap1 = session.get_snapshot(reveal_hint_tier=0)
        assert snap1["save_count"] >= 1
        assert snap1["trigger_source"] == "file_save"
        assert snap1["diff"]["changed_count"] >= 1
        assert snap1["diff"]["fixed_issues"]  # W0.00 error fixed celebrated!
    finally:
        session.stop()

    assert looks_like_cxp_mnemonics("LD\t0.00\nOUT\t100.03")
    assert not looks_like_cxp_mnemonics("Hello world\nhttps://example.com")


def test_live_hud_server_endpoints_and_no_stdout(tmp_path: Path, capsys):
    import urllib.request

    proj_file = tmp_path / "hud.cxt"
    proj_file.write_text(
        "BEGIN PLC CP1E_HUD\nBEGIN PROGRAM P1\nBEGIN SECTION S1\nRUNG 0\nLD\t0.00\nOUT\t100.03\nEND RUNG\nEND SECTION\nEND PROGRAM\nEND PLC\n",
        encoding="utf-8",
    )
    session = StudyBuddySession(str(proj_file), exam_preset="freeform")
    session.start()
    hud = LiveHudServer(session, port=0)
    url = hud.start()
    session.attach_hud(hud)

    try:
        with urllib.request.urlopen(url, timeout=3.0) as resp:
            html = resp.read().decode("utf-8")
            assert resp.status == 200
            assert '<meta name="color-scheme" content="light dark">' in html
            assert "CP1E Study Buddy HUD" in html

        with urllib.request.urlopen(url + "api/status", timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert data["active"] is True
            assert data["exam_preset"] == "freeform"

        req = urllib.request.Request(
            url + "api/config",
            data=json.dumps({"exam_preset": "problem_x", "watch_clipboard": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            cfg = json.loads(resp.read().decode("utf-8"))
            assert cfg["exam_preset"] == "problem_x"
            assert cfg["watch_clipboard"] is True

        with urllib.request.urlopen(url + "events", timeout=3.0) as resp:
            first_line = resp.readline().decode("utf-8")
            assert first_line.startswith("data: ")
    finally:
        session.stop()

    captured = capsys.readouterr()
    assert captured.out == ""


def test_v03_mcp_tools_and_error_handling(tmp_path: Path):
    proj_file = tmp_path / "mcp_study.cxt"
    proj_file.write_text(
        "BEGIN PLC CP1E_MCP\nBEGIN PROGRAM P1\nBEGIN SECTION S1\nRUNG 0\nLD\t0.00\nOUT\t100.03\nEND RUNG\nEND SECTION\nEND PROGRAM\nEND PLC\n",
        encoding="utf-8",
    )

    r_ok = json.loads(check_cp1e_exam_rules(mnemonic_text="LD 0.00\nOUT 100.03\nEND"))
    assert r_ok["passed"] is True
    assert "error" in json.loads(check_cp1e_exam_rules())
    assert "error" in json.loads(check_cp1e_exam_rules(mnemonic_text="LD 0.00\nOUT 100.03", profile="bad_prof"))

    s_ok = json.loads(simulate_pneumatic_ladder(mnemonic_text="LD 0.00\nOUT 100.03\nEND", max_seconds=3.0))
    assert s_ok["rig_preset"] == "cp1e_ab_da_c_sa"
    assert "error" in json.loads(simulate_pneumatic_ladder())
    assert "error" in json.loads(simulate_pneumatic_ladder(mnemonic_text="LD 0.00", rig_preset="bad_rig"))

    # Idle resource check
    idle_res = json.loads(study_live_status_resource())
    assert idle_res["active"] is False

    # Missing file returns structured error cleanly
    assert "error" in json.loads(start_study_buddy(str(tmp_path / "missing.cxp")))

    started = json.loads(start_study_buddy(str(proj_file), exam_preset="freeform", launch_hud=True, open_browser=False))
    try:
        assert started["active"] is True
        assert started["hud_url"].startswith("http://127.0.0.1:")

        status = json.loads(get_study_buddy_status(reveal_hint_tier=1))
        assert status["active"] is True

        live_res = json.loads(study_live_status_resource())
        assert live_res["active"] is True
    finally:
        stopped = json.loads(stop_study_buddy())
        assert stopped["stopped"] is True


def test_cross_platform_clipboard_and_cxp_launcher(monkeypatch, tmp_path: Path):
    # macOS clipboard via pbpaste
    monkeypatch.setattr(study_buddy_mod.sys, "platform", "darwin")
    monkeypatch.setattr(study_buddy_mod.shutil, "which", lambda cmd: "/usr/bin/pbpaste" if cmd == "pbpaste" else None)
    monkeypatch.setattr(
        study_buddy_mod.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout="LD 0.00\nOUT 100.03", stderr=""),
    )
    assert study_buddy_mod.read_clipboard_text() == "LD 0.00\nOUT 100.03"

    # Linux clipboard via xclip
    monkeypatch.setattr(study_buddy_mod.sys, "platform", "linux")
    monkeypatch.setattr(study_buddy_mod.shutil, "which", lambda cmd: "/usr/bin/xclip" if cmd == "xclip" else None)
    monkeypatch.setattr(
        study_buddy_mod.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout="LD 0.01\nOUT 100.04", stderr=""),
    )
    assert study_buddy_mod.read_clipboard_text() == "LD 0.01\nOUT 100.04"

    # Linux headless / no clipboard tool -> clean None
    monkeypatch.setattr(study_buddy_mod.shutil, "which", lambda cmd: None)
    assert study_buddy_mod.read_clipboard_text() is None

    # Non-Windows open_in_cx_programmer without CX_PROGRAMMER_EXE explains Windows-only gracefully
    dummy_proj = tmp_path / "demo.cxt"
    dummy_proj.write_text("BEGIN PLC Demo\nEND PLC\n", encoding="utf-8")
    monkeypatch.setattr(server_mod.sys, "platform", "darwin")
    monkeypatch.delenv("CX_PROGRAMMER_EXE", raising=False)
    res = json.loads(open_in_cx_programmer(str(dummy_proj)))
    assert "error" in res
    assert "Windows-only" in res["error"]
    assert res["platform"] == "darwin"


def test_live_stdio_mcp_handshake():
    def _first_text(result) -> str:
        items = getattr(result, "content", None) or getattr(result, "contents", None) or []
        return getattr(items[0], "text", "") if items else ""

    async def _exercise() -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "cx_programmer_mcp.server"],
        )
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                init = await session.initialize()
                sinfo = getattr(init, "server_info", None) or getattr(init, "serverInfo", None)
                assert sinfo is not None
                assert sinfo.name == "CX-Programmer MCP"
                assert sinfo.version == __version__

                tools = await session.list_tools()
                resources = await session.list_resources()
                prompts = await session.list_prompts()
                assert len(tools.tools) == 24
                assert len(resources.resources) == 3
                assert len(prompts.prompts) == 7
                assert {p.name for p in prompts.prompts} == {
                    "review_plc_program",
                    "plc_buddy",
                    "plc_solve",
                    "plc_simplify",
                    "plc_audit",
                    "plc_io",
                    "plc_practice",
                }

                addr_call = await session.call_tool(
                    "parse_omron_addresses",
                    {"addresses": ["0.00", "100.03", "T000"]},
                )
                assert not getattr(addr_call, "is_error", getattr(addr_call, "isError", False))
                addr_data = json.loads(_first_text(addr_call))
                assert addr_data["count"] == 3

                exam_call = await session.call_tool(
                    "check_cp1e_exam_rules",
                    {"mnemonic_text": "LD 0.00\nOUT 100.03\nEND(001)", "profile": "cp1e_strict"},
                )
                assert not getattr(exam_call, "is_error", getattr(exam_call, "isError", False))
                exam_data = json.loads(_first_text(exam_call))
                assert exam_data["passed"] is True

                mem_res = await session.read_resource("cxp://reference/memory-areas")
                assert "CIO" in _first_text(mem_res)

                prompt_res = await session.get_prompt(
                    "review_plc_program",
                    arguments={"file_path": str(EXAMPLES_DIR / "sample_conveyor.cxt")},
                )
                assert len(prompt_res.messages) >= 1

    anyio.run(_exercise)


def test_cp1e_full_panel_and_custom_io_map(tmp_path: Path):
    full_panel_ladder = """
    LD 0.00
    OR 101.01
    AND 1.00
    ANDNOT 0.01
    OUT 101.01
    LD 101.01
    OUT 100.00
    OUT 100.01
    OUT 100.02
    OUT 100.04
    OUT 100.06
    OUT 101.00
    END(001)
    """
    sim = json.loads(
        simulate_pneumatic_ladder(
            mnemonic_text=full_panel_ladder,
            rig_preset="cp1e_full_panel",
            exam_preset="full_panel",
            max_seconds=3.0,
        )
    )
    assert "error" not in sim
    assert sim["rig_preset"] == "cp1e_full_panel"
    assert set(sim["final_state"]["cylinders"].keys()) == {"A", "B", "C", "D", "E"}
    assert sim["final_state"]["cylinders"]["A"]["reed_ext"] is True
    assert sim["final_state"]["cylinders"]["E"]["reed_ext"] is True
    assert sim["final_state"]["lamps"]["LG"] is True
    assert sim["final_state"]["lamps"]["LR"] is True

    # Custom io_map dict triggers dynamic MISSING_SOLENOID_INTERLOCK on user's chosen coils
    custom_uninterlocked = """
    LD 0.00
    OUT 100.00
    LD 0.05
    OUT 100.04
    END(001)
    """
    rule_res = json.loads(
        check_cp1e_exam_rules(
            mnemonic_text=custom_uninterlocked,
            io_map={"SOL3": "100.00", "SOL4": "100.04"},
        )
    )
    assert any(i["code"] == "MISSING_SOLENOID_INTERLOCK" for i in rule_res["issues"])

    # bench_io.json file override drives custom coils/lamps in simulator & Study Buddy
    bench_file = tmp_path / "bench_io.json"
    bench_file.write_text(
        json.dumps(
            {
                "rig_preset": "cp1e_ab_da_c_sa",
                "io_map": {
                    "SOL3": "100.00",
                    "SOL4": "100.04",
                    "LAMP1": "101.01",
                    "LAMP2": "101.02",
                },
            }
        ),
        encoding="utf-8",
    )
    custom_sim_ladder = """
    LD 0.00
    OR 101.02
    ANDNOT 0.01
    OUT 101.02
    LD 101.02
    ANDNOT 100.04
    OUT 100.00
    LD 0.05
    OUT 101.01
    END(001)
    """
    custom_sim = json.loads(
        simulate_pneumatic_ladder(
            mnemonic_text=custom_sim_ladder,
            io_map=str(bench_file),
            max_seconds=3.0,
        )
    )
    assert "error" not in custom_sim
    assert custom_sim["final_state"]["cylinders"]["A"]["reed_ext"] is True
    assert custom_sim["final_state"]["lamps"]["LG"] is True

    proj_file = tmp_path / "custom_panel.cxt"
    proj_file.write_text(
        "BEGIN PLC CustomPanel\nBEGIN PROGRAM P1\nBEGIN SECTION S1\nRUNG 0\nLD\t0.00\nOUT\t100.00\nEND RUNG\nEND SECTION\nEND PROGRAM\nEND PLC\n",
        encoding="utf-8",
    )
    started = json.loads(
        start_study_buddy(
            str(proj_file),
            exam_preset="full_panel",
            io_map={"SOL1": "100.00", "LAMP1": "101.00"},
            launch_hud=False,
        )
    )
    try:
        assert started["active"] is True
        assert started["rig_preset"] == "cp1e_full_panel"
        assert started["io_map"]["LAMP1"] == "101.00"
    finally:
        stop_study_buddy()

    # Invalid device, out-of-range CP1E address, and duplicate address yield clean errors
    assert "error" in json.loads(
        check_cp1e_exam_rules(mnemonic_text="LD 0.00\nOUT 100.00", io_map={"SOL99": "100.00"})
    )
    assert "error" in json.loads(
        check_cp1e_exam_rules(mnemonic_text="LD 0.00\nOUT 100.00", io_map={"SW4": "0.12"})
    )
    assert "error" in json.loads(
        check_cp1e_exam_rules(mnemonic_text="LD 0.00\nOUT 100.00", io_map={"SOL1": "100.00", "SOL2": "100.00"})
    )


def test_cp1e_io_mapper_remap_cxt_script(tmp_path: Path):
    script_path = (
        Path(__file__).resolve().parent.parent
        / ".agents"
        / "skills"
        / "plc-io"
        / "scripts"
        / "remap_cxt_io.py"
    )
    assert script_path.exists()

    native_cxt = """CXProgVer:="1.5";
WrittenByCXPVersion:="9.80";
Name:="SwapDemo";
Resource[0]:=
BEGIN
 PLC:=
 BEGIN
  Name:="CP1E_Bench";
  Config:="[DEV]DEV:CP1E;CLOCK:TRUE;CPU:N40;[NET]NET:SYNCUSB;";
 END;
 GlobalVariables:=
 BEGIN
  VariableList:=
  BEGIN_LIST_$#[1]
   ,0.00,BOOL,,PB_START;
   ,0.02,BOOL,,REED1;
   ,100.00,BOOL,,SOL1;
   ,100.03,BOOL,,SOL3;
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
       Com:="Cyclic Swap Test";
       SL:=
$?St$Bk?_#[2]
LD 0.00
AND 0.02
OUT 100.00
OUT 100.03
$?St$Bk?_#[2]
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
    src_file = tmp_path / "src_bench.cxt"
    dst_file = tmp_path / "remapped_bench.cxt"
    src_file.write_text(native_cxt, encoding="utf-8")

    swap_map = {"100.00": "100.03", "100.03": "100.00", "0.00": "0.02", "0.02": "0.00"}
    proc = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--input",
            str(src_file),
            "--output",
            str(dst_file),
            "--map",
            json.dumps(swap_map),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    summary = json.loads(proc.stdout)
    assert summary["replacements"] == 8

    # Source file untouched
    assert src_file.read_text(encoding="utf-8") == native_cxt
    remapped_text = dst_file.read_text(encoding="utf-8")
    assert 'CXProgVer:="1.5";' in remapped_text
    assert 'WrittenByCXPVersion:="9.80";' in remapped_text
    assert "LD 0.02\nAND 0.00\nOUT 100.03\nOUT 100.00" in remapped_text
    assert ",0.02,BOOL,,PB_START;" in remapped_text
    assert ",100.03,BOOL,,SOL1;" in remapped_text

    insp = json.loads(inspect_cxt_project(str(dst_file)))
    assert insp["plc_name"] == "CP1E_Bench"
    assert [i for i in insp["validation_issues"] if i["severity"] == "error"] == []


def test_omron_native_cxt_serializer_roundtrip(tmp_path: Path):
    ladder_src = "\n".join(
        [
            "LD 0.00",
            "LD NOT 0.01",
            "OR LD",
            "AND NOT 100.04",
            "OUT 100.03",
            "END",
        ]
    )
    created = json.loads(
        create_cxt_project(
            output_dir=str(tmp_path / "native_out"),
            plc_name="CP1E_Native",
            device_type="CP1E",
            cpu_type="N40",
            symbols=[
                {"name": "", "address": "0.00", "comment": "SW4 PB_START"},
                {"name": "", "address": "0.01", "comment": "SW5 PB_RST"},
                {"name": "", "address": "100.03", "comment": "SOL3 A+"},
                {"name": "", "address": "100.04", "comment": "SOL4 A-"},
                {"name": "ValA", "data_type": "INT", "address": "D100", "comment": "ST Var"},
            ],
            sections=[
                {"name": "Section1", "kind": "ladder", "content": ladder_src},
                {"name": "CalcST", "kind": "st", "content": "IF ValA > 1 THEN\n    ValA := 0;\nEND_IF;"},
            ],
        )
    )
    assert "error" not in created
    assert created["cxt_format"] == "omron_cxt"
    cxt_file = Path(created["written_files"]["cxt"])
    raw_text = cxt_file.read_text(encoding="utf-8")

    assert raw_text.startswith('CXProgVer:="1.5";')
    assert ",0.00,BOOL,,SW4 PB_START;" in raw_text
    assert ",100.03,BOOL,,SOL3 A+;" in raw_text
    assert "LDNOT 0.01" in raw_text
    assert "ORLD" in raw_text
    assert "ANDNOT 100.04" in raw_text
    assert 'SecName:="END";' in raw_text
    assert "END(001)" in raw_text
    assert "SecType:=2;" in raw_text

    insp = json.loads(inspect_cxt_project(str(cxt_file)))
    assert insp["source_format"] == "omron_cxt"
    assert insp["plc_name"] == "CP1E_Native"
    assert insp["device_type"] == "CP1E"
    assert insp["cpu_type"] == "N40"
    assert [i for i in insp["validation_issues"] if i["severity"] == "error"] == []

    # Standalone CP1E ladder .cxt round-trips through exam linter & virtual simulator
    cp1e_only = json.loads(
        create_cxt_project(
            output_dir=str(tmp_path / "cp1e_sim"),
            plc_name="CP1E_SimOnly",
            device_type="CP1E",
            cpu_type="N40",
            symbols=[
                {"address": "0.00", "comment": "SW4 PB_START"},
                {"address": "100.03", "comment": "SOL3 A+"},
            ],
            sections=[{"name": "Section1", "kind": "ladder", "content": "LD 0.00\nOUT 100.03\nEND"}],
        )
    )
    rule_chk = json.loads(check_cp1e_exam_rules(file_path=cp1e_only["written_files"]["cxt"]))
    assert rule_chk["passed"] is True
    sim_chk = json.loads(simulate_pneumatic_ladder(file_path=cp1e_only["written_files"]["cxt"], max_seconds=2.0))
    assert "error" not in sim_chk
    assert sim_chk["passed"] is True

    # Explicit simplified fallback & invalid format guard
    simp = json.loads(
        create_cxt_project(
            output_dir=str(tmp_path / "simp"),
            plc_name="SimpleDemo",
            cxt_format="simplified",
            sections=[{"name": "Main", "kind": "ladder", "content": "LD 0.00\nOUT 100.00\nEND"}],
        )
    )
    assert Path(simp["written_files"]["cxt"]).read_text(encoding="utf-8").startswith("BEGIN PLC SimpleDemo")

    bad_fmt = json.loads(
        create_cxt_project(
            output_dir=str(tmp_path / "bad"),
            plc_name="BadFmt",
            cxt_format="xml",
            sections=[{"name": "Main", "kind": "ladder", "content": "LD 0.00\nOUT 100.00\nEND"}],
        )
    )
    assert "error" in bad_fmt


def test_whiteboard_to_cxt_skill_files():
    import re

    skills_root = Path(__file__).resolve().parent.parent / ".agents" / "skills"
    expected_skills = ("plc-buddy", "plc-solve", "plc-simplify", "plc-audit", "plc-io", "plc-practice")
    for legacy_name in ("whiteboard-to-cxt", "cp1e-io-mapper", "plc-practice-generator"):
        assert not (skills_root / legacy_name).exists(), f"Legacy skill folder '{legacy_name}' should be removed"

    link_re = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
    for skill_name in expected_skills:
        skill_dir = skills_root / skill_name
        skill_md = skill_dir / "SKILL.md"
        assert skill_md.exists(), f"Missing SKILL.md for {skill_name}"
        txt = skill_md.read_text(encoding="utf-8")
        assert txt.startswith("---\n"), f"{skill_name} missing YAML frontmatter"
        assert f"name: {skill_name}\n" in txt, f"{skill_name} frontmatter name mismatch"
        for m in link_re.finditer(txt):
            target = m.group(1).strip()
            if target and not target.startswith(("http://", "https://", "file://", "#")):
                assert (skill_dir / target.split("#", 1)[0]).resolve().exists(), (
                    f"Broken link '{target}' in {skill_name}/SKILL.md"
                )

    solve_txt = (skills_root / "plc-solve" / "SKILL.md").read_text(encoding="utf-8")
    assert "build_verified_cxt" in solve_txt
    assert "CXProgVer" in solve_txt
    assert (skills_root / "plc-solve" / "references" / "design-patterns.md").exists()
    assert (skills_root / "plc-io" / "scripts" / "remap_cxt_io.py").exists()
    assert (skills_root / "plc-practice" / "scripts" / "render_timing_svg.py").exists()


def test_exam_rules_cp1e_simple_mode():
    simple_io = {
        "SW4": "0.00",
        "SW5": "0.01",
        "REED5": "0.05",
        "REED6": "0.06",
        "REED7": "0.07",
        "REED8": "0.08",
        "SOL3": "100.03",
        "SOL4": "100.04",
        "SOL5": "100.05",
        "SOL6": "100.06",
        "LAMP1": "101.00",
        "LAMP2": "101.01",
    }
    clean_simple_problem_b = """
    ; Start LR Run Lamp
    LD 0.00
    ANDNOT 101.00
    SET 101.01

    ; Count 3x cycles at B- home
    LD 100.06
    AND 0.08
    LD 0.01
    CNT 000 #3

    ; RSET B- once retracted
    LD 100.06
    AND 0.08
    RSET 100.06

    ; 3 cycles done -> LG ON, LR OFF
    LD C000
    AND 101.01
    RSET 101.01
    SET 101.00

    ; 2.0s dwell while LR ON at home
    LD 101.01
    AND 0.06
    AND 0.08
    TIM 000 #020

    ; T000 -> A+
    LD T000
    SET 100.03

    ; A+ -> B+
    LD 0.05
    AND 101.01
    SET 100.05
    RSET 100.03

    ; B+ -> A-
    LD 0.07
    AND 101.01
    SET 100.04
    RSET 100.05

    ; A- -> B-
    LD 100.04
    AND 0.06
    SET 100.06
    RSET 100.04

    ; PB_RST clears outputs
    LD 0.01
    RSET 101.01
    RSET 101.00
    RSET 100.03
    RSET 100.04
    RSET 100.05
    RSET 100.06
    END(001)
    """
    rungs = parse_mnemonics(clean_simple_problem_b)
    chk = check_exam_rules(
        rungs,
        profile="cp1e_simple",
        rig_preset="cp1e_ab_da_c_sa",
        io_map=simple_io,
    )
    assert chk["passed"] is True, f"Simple rule errors: {chk['issues']}"
    assert chk["error_count"] == 0
    assert chk["warning_count"] == 0
    assert chk["info_count"] == 0
    assert chk["simplicity"]["max_contacts_per_rung"] <= 4
    assert chk["simplicity"]["set_rset_count"] >= 10

    sim = simulate_ladder(
        rungs,
        rig_preset="cp1e_ab_da_c_sa",
        exam_preset="simple",
        io_map=simple_io,
        max_seconds=35.0,
    )
    assert sim["passed"] is True, f"Simple sim failed: {sim['faults']}"
    assert sim["faults"] == []
    assert sim["final_state"]["lamps"]["LG"] is True
    assert sim["final_state"]["lamps"]["LR"] is False
    assert sum(1 for e in sim["events"] if e["kind"] == "cylinder" and e["target"] == "A" and e["value"] == "ext_cmd") == 3
    assert sum(1 for e in sim["events"] if e["kind"] == "cylinder" and e["target"] == "B" and e["value"] == "ext_cmd") == 3

    # Forbidden instructions/modifiers & unallowed work bits fail
    bad_funcs = """
    LD 0.00
    @SET 100.03
    LD UP 0.00
    KEEP 100.04
    LD 0.01
    DIFU W0.00
    LD W0.00
    MOV #1 D0
    CMP D0 #1
    TIMX 001 &20
    IL
    ILC
    END(001)
    """
    bad_res = check_exam_rules(parse_mnemonics(bad_funcs), profile="cp1e_simple")
    assert bad_res["passed"] is False
    bad_codes = {i["code"] for i in bad_res["issues"]}
    assert "FORBIDDEN_INSTRUCTION" in bad_codes
    assert "FORBIDDEN_MEMORY_AREA" in bad_codes
    # Verify KEEP, @SET, DIFU, MOV, CMP, TIMX, IL all flagged as FORBIDDEN_INSTRUCTION
    bad_msgs = " | ".join(i["message"] for i in bad_res["issues"] if i["code"] == "FORBIDDEN_INSTRUCTION")
    for op in ("@SET", "LD UP", "KEEP", "DIFU", "MOV", "CMP", "TIMX", "IL"):
        assert op in bad_msgs, f"Expected '{op}' in forbidden instructions: {bad_msgs}"

    # Opt-in allowed_work_bits unlocks only that range
    work_chk = check_exam_rules(
        parse_mnemonics("LD 0.00\nSET W0.00\nLD W0.04\nRSET W0.00\nEND(001)"),
        profile="cp1e_simple",
        allowed_work_bits="W0.00-W0.03",
    )
    mem_errs = [i for i in work_chk["issues"] if i["code"] == "FORBIDDEN_MEMORY_AREA"]
    assert len(mem_errs) == 1
    assert mem_errs[0]["address"] == "W0.04"

    # Unreset SET coil emits UNRESET_SET_COIL warning; opposing SET in same rung emits error
    opposing_and_unreset = """
    LD 0.00
    SET 100.03
    SET 100.04
    END(001)
    """
    opp_res = check_exam_rules(parse_mnemonics(opposing_and_unreset), profile="cp1e_simple")
    assert opp_res["passed"] is False
    opp_codes = {i["code"] for i in opp_res["issues"]}
    assert "SAME_RUNG_OPPOSING_SET" in opp_codes
    assert "UNRESET_SET_COIL" in opp_codes
    assert "MISSING_SOLENOID_INTERLOCK" not in opp_codes

    # Over-interlocked rung (> 4 contacts AND redundant AND NOT 100.04 alongside RSET 100.04) emits single SIMPLIFY_RUNG info
    over_interlocked = """
    LD 0.00
    AND 0.06
    AND 0.08
    ANDNOT 100.04
    ANDNOT 100.05
    SET 100.03
    RSET 100.04
    LD 0.01
    RSET 100.03
    END(001)
    """
    simp_res = check_exam_rules(parse_mnemonics(over_interlocked), profile="cp1e_simple")
    assert simp_res["passed"] is True
    assert simp_res["warning_count"] == 0
    simp_infos = [i for i in simp_res["issues"] if i["code"] == "SIMPLIFY_RUNG"]
    assert len(simp_infos) == 1
    assert "NO/NC contacts" in simp_infos[0]["message"]
    assert "redundant AND NOT 100.04" in simp_infos[0]["message"]


def test_study_buddy_and_hud_simple_preset(tmp_path: Path):
    import urllib.request

    proj_file = tmp_path / "simple_study.cxt"
    proj_file.write_text(
        "\n".join(
            [
                "BEGIN PLC CP1E_Simple",
                "DeviceType = CP1E",
                "CPUType = N40",
                "BEGIN PROGRAM MainProg",
                "BEGIN SECTION Main",
                "RUNG 0",
                "LD\t0.00",
                "AND\t0.06",
                "AND\t0.08",
                "ANDNOT\t100.04",
                "ANDNOT\t100.05",
                "SET\t100.03",
                "RSET\t100.04",
                "END RUNG",
                "RUNG 1",
                "LD\t0.01",
                "KEEP\t100.05",
                "END RUNG",
                "END SECTION",
                "END PROGRAM",
                "END PLC",
            ]
        ),
        encoding="utf-8",
    )

    session = StudyBuddySession(str(proj_file), exam_preset="simple", watch_clipboard=False)
    session.start()
    hud = LiveHudServer(session, port=0)
    url = hud.start()
    session.attach_hud(hud)

    try:
        snap = session.get_snapshot(reveal_hint_tier=1)
        assert snap["rule_profile"] == "cp1e_simple"
        assert snap["exam_preset"] == "simple"
        assert snap["simplicity"]["max_contacts_per_rung"] == 5
        card_codes = {c["code"] for c in snap["coaching_cards"]}
        assert {"FORBIDDEN_INSTRUCTION", "UNRESET_SET_COIL", "SIMPLIFY_RUNG"} <= card_codes

        with urllib.request.urlopen(url, timeout=3.0) as resp:
            html = resp.read().decode("utf-8")
            assert '<option value="simple">Simple Mode (SET/RSET Minimal)</option>' in html
    finally:
        session.stop()


def test_mcp_prompts_all_seven():
    import asyncio

    prompts = asyncio.run(server_mod.mcp.list_prompts())
    names = {p.name for p in prompts}
    expected = {
        "review_plc_program",
        "plc_buddy",
        "plc_solve",
        "plc_simplify",
        "plc_audit",
        "plc_io",
        "plc_practice",
    }
    assert names == expected

    assert "inspect_cxt_project" in server_mod.review_plc_program("demo.cxp")
    assert "start_study_buddy" in server_mod.plc_buddy("demo.cxp")
    assert "build_verified_cxt" in server_mod.plc_solve("3x A+ B+ A- B-")
    assert "cp1e_simple" in server_mod.plc_simplify("demo.cxt")
    assert "simulate_pneumatic_ladder" in server_mod.plc_audit("demo.cxp")
    assert "parse_omron_addresses" in server_mod.plc_io("LG=101.00")
    assert "simulate_pneumatic_ladder" in server_mod.plc_practice()


def test_install_antigravity_plugin_script(tmp_path: Path):
    repo_root = Path(__file__).resolve().parent.parent
    install_script = repo_root / "scripts" / "install_plugin.py"
    assert install_script.exists()

    target_dir = tmp_path / "cx-programmer"
    proc = subprocess.run(
        [sys.executable, str(install_script), "--target-dir", str(target_dir)],
        capture_output=True,
        text=True,
        check=True,
    )
    summary = json.loads(proc.stdout)
    assert Path(summary["plugin_dir"]) == target_dir.resolve()

    manifest_path = target_dir / "plugin.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    allowed_fields = {
        "name",
        "description",
        "logo",
        "suggestedPrompts",
        "displayName",
        "version",
        "author",
        "homepage",
        "repository",
        "disabled",
    }
    assert set(manifest.keys()) <= allowed_fields
    assert manifest["name"] == "cx-programmer"
    assert manifest["version"] == __version__
    assert len(manifest["suggestedPrompts"]) == 3
    assert (target_dir / manifest["logo"]).exists()
    assert not (target_dir / "mcp_config.json").exists()

    for skill_name in ("plc-buddy", "plc-solve", "plc-simplify", "plc-audit", "plc-io", "plc-practice"):
        assert (target_dir / "skills" / skill_name / "SKILL.md").exists()
    assert (target_dir / "skills" / "plc-io" / "scripts" / "remap_cxt_io.py").exists()
    assert (target_dir / "skills" / "plc-practice" / "scripts" / "render_timing_svg.py").exists()

    for agent_name in ("plc-safety-auditor.md", "plc-ladder-architect.md", "plc-st-engineer.md", "plc-doc-writer.md"):
        assert (target_dir / "agents" / agent_name).exists()
    assert not (target_dir / "agents" / "mcp-qa-tester.md").exists()

    rules_file = target_dir / "rules" / "AGENTS.md"
    assert rules_file.exists()
    rules_txt = rules_file.read_text(encoding="utf-8")
    assert not rules_txt.startswith("---")
    assert "Part 2" in rules_txt
    assert "cp1e_simple" in rules_txt


def test_build_verified_cxt_atomic_gate_and_one_shot(tmp_path: Path):
    simple_io = {
        "SW4": "0.00",
        "SW5": "0.01",
        "REED5": "0.05",
        "REED6": "0.06",
        "REED7": "0.07",
        "REED8": "0.08",
        "SOL3": "100.03",
        "SOL4": "100.04",
        "SOL5": "100.05",
        "SOL6": "100.06",
        "LAMP1": "101.00",
        "LAMP2": "101.01",
    }
    clean_simple_problem_b = """
    LD 0.00
    ANDNOT 101.00
    SET 101.01

    LD 100.06
    AND 0.08
    LD 0.01
    CNT 000 #3

    LD 100.06
    AND 0.08
    RSET 100.06

    LD C000
    AND 101.01
    RSET 101.01
    SET 101.00

    LD 101.01
    AND 0.06
    AND 0.08
    TIM 000 #020

    LD T000
    SET 100.03

    LD 0.05
    AND 101.01
    SET 100.05
    RSET 100.03

    LD 0.07
    AND 101.01
    SET 100.04
    RSET 100.05

    LD 100.04
    AND 0.06
    SET 100.06
    RSET 100.04

    LD 0.06
    RSET 100.04

    LD 0.01
    RSET 101.01
    RSET 101.00
    RSET 100.03
    RSET 100.05

    LD 0.01
    ANDNOT 0.06
    SET 100.04

    LD 0.01
    ANDNOT 0.08
    SET 100.06
    END(001)
    """
    # Case 1: Clean 1-shot build with post-Done reset + mid-cycle reset + .cxt-only default
    out_ok = tmp_path / "case1_ok"
    res1 = json.loads(
        build_verified_cxt(
            output_dir=str(out_ok),
            plc_name="SimpleProbB",
            device_type="CP1E",
            cpu_type="E40",
            symbols=[
                {"name": "", "address": "0.00", "comment": "SW4 PB_START"},
                {"name": "", "address": "100.03", "comment": "SOL3 A+"},
            ],
            mnemonic_text=clean_simple_problem_b,
            profile="cp1e_simple",
            rig_preset="cp1e_ab_da_c_sa",
            exam_preset="simple",
            io_map=simple_io,
            press_reset_at=15.0,
            test_mid_cycle_reset_at=3.3,
        )
    )
    assert "error" not in res1
    assert res1["gate_passed"] is True
    assert res1["written"] is True
    assert list(res1["written_files"].keys()) == ["cxt"]
    cxt_path = Path(res1["written_files"]["cxt"])
    assert cxt_path.exists()
    assert cxt_path.read_text(encoding="utf-8").startswith('CXProgVer:="1.5";')
    assert "keyframes" not in res1["simulation"]
    assert res1["simulation"]["passed"] is True
    assert res1["mid_cycle_reset_simulation"] is not None
    assert "keyframes" not in res1["mid_cycle_reset_simulation"]
    assert res1["mid_cycle_reset_simulation"]["passed"] is True
    assert res1["simplicity"]["max_contacts_per_rung"] <= 4
    insp = json.loads(inspect_cxt_project(str(cxt_path)))
    assert [i for i in insp["validation_issues"] if i["severity"] == "error"] == []

    # Case 2: Atomic gate refuses to write on hard errors (KEEP + opposing SET on same rung)
    out_err = tmp_path / "blocked_err"
    res2 = json.loads(
        build_verified_cxt(
            output_dir=str(out_err),
            plc_name="BadErr",
            mnemonic_text="LD 0.00\nSET 100.03\nSET 100.04\nKEEP 100.05\nEND(001)",
        )
    )
    assert res2["gate_passed"] is False
    assert res2["written"] is False
    assert res2["written_files"] == {}
    assert res2["error_count"] >= 2
    assert not out_err.exists()

    # Case 3: Unreset SET warning blocks by default, allowed when allow_warnings=True + companions
    out_warn = tmp_path / "warn_gate"
    warn_code = "LD 0.00\nSET 100.03\nEND(001)"
    res3_block = json.loads(
        build_verified_cxt(
            output_dir=str(out_warn),
            plc_name="WarnBlocked",
            symbols=[{"name": "", "address": "0.00", "comment": "PB_START"}],
            mnemonic_text=warn_code,
        )
    )
    assert res3_block["gate_passed"] is False
    assert res3_block["written"] is False
    assert res3_block["warning_count"] >= 1
    assert not out_warn.exists()

    res3_allow = json.loads(
        build_verified_cxt(
            output_dir=str(out_warn),
            plc_name="WarnAllowed",
            symbols=[{"name": "", "address": "0.00", "comment": "PB_START"}],
            mnemonic_text=warn_code,
            write_companions=True,
            allow_warnings=True,
        )
    )
    assert res3_allow["gate_passed"] is True
    assert res3_allow["written"] is True
    assert {"cxt", "symbols_tsv", "mnemonics_Section1"} <= set(res3_allow["written_files"].keys())
    for fp in res3_allow["written_files"].values():
        assert Path(fp).exists()

    # Case 4: Info-only SIMPLIFY_RUNG never blocks writing
    out_info = tmp_path / "info_only"
    info_code = """
    LD 0.00
    AND 0.06
    AND 0.08
    ANDNOT 100.04
    ANDNOT 100.05
    SET 100.03
    RSET 100.04

    LD 0.05
    SET 100.04
    RSET 100.03

    LD 0.06
    RSET 100.04
    END(001)
    """
    res4 = json.loads(
        build_verified_cxt(
            output_dir=str(out_info),
            plc_name="InfoAllowed",
            mnemonic_text=info_code,
        )
    )
    assert res4["gate_passed"] is True
    assert res4["written"] is True
    assert res4["error_count"] == 0
    assert res4["warning_count"] == 0
    assert any(i["code"] == "SIMPLIFY_RUNG" for i in res4["exam_rule_issues"])




