# CX-Programmer MCP Server

An offline **Model Context Protocol (MCP)** server and **Real-Time Socratic Study Buddy** for **Omron CX-Programmer** (CJ / CS / CP series PLCs). Built in Python with the official `mcp` SDK (`MCPServer`), it enables AI assistants to **natively open binary `.cxp` projects** (via pure-Python PKWARE DCL decompression) as well as `.cxt` files, parse & audit ladder mnemonics, validate symbol tables & memory overlaps, cross-reference logic, export Markdown documentation, generate paste-ready ladder & IEC 61131-3 Structured Text Function Blocks, lint CP1E lab constraints, and run a virtual pneumatic rig simulator + live Study Buddy HUD.

> **New to this MCP?** Read the full step-by-step **[User Guide (`docs/USER_GUIDE.md`)](docs/USER_GUIDE.md)** for MCP setup, the Real-Time `Ctrl+S`/`Ctrl+C` Study Buddy workflow, CP1E pinouts, and examples.

## Features

### 1. Native `.cxp` & `.cxt` Project Tools
- **`unpack_cxp_to_cxt`**: Decompresses a binary Omron `.cxp` project (PKWARE DCL) into plain-text CX-Programmer `.cxt` format (`CXProgVer:="1.5"`) without needing CX-Programmer open.
- **`inspect_cxt_project`**: Opens **either `.cxp` or `.cxt`** files directly and extracts PLC model, CPU, network, CX-P version, programs, sections, symbols/I/O comments, multi-word overlaps, ST lint results, duplicate coils, unbreakable latches, scan-order deadlocks, unused symbols, and undocumented addresses.
- **`search_cxt_file`**: Searches symbols, I/O comments, rung comments, instructions, operands, and ST code inside `.cxp` or `.cxt` files.
- **`extract_cxt_section`**: Extracts a specific section from `.cxp` or `.cxt` as clipboard-ready mnemonics (or ST) and optional ASCII ladder.
- **`export_cxt_documentation`**: Generates full Markdown engineering documentation for a `.cxp` or `.cxt` project.
- **`create_cxt_project`**: Writes a structured `.cxt` file alongside companion clipboard-ready `.tsv` (symbols) and `_mnemonics.txt` files (with path-traversal protection).
- **`open_in_cx_programmer`**: Launches `CX-P.exe` on Windows to open a `.cxp` or `.cxt` project.

### 2. Omron Address & Memory Validation
- **`parse_omron_addresses`**: Parses and validates Omron addresses (`CIO`/`0.00`, `W`, `H`, `A`, `D`, `E0_100`, `T`/`C` 3- and 4-digit, `IR`/`DR` including `,IR0+` and `DR0,IR0`), `P_*` system flags, and constants (`#BCD`, `&UINT`, `+INT`, `REAL`).
- **`check_address_overlaps`**: Detects exact collisions, bit-vs-word overlaps (e.g., `W0` vs `W0.05`), and multi-word `DINT`/`REAL`/`LREAL` overlaps (e.g., `D100` overlapping `D101`).

### 3. Ladder Mnemonic Analysis & Generation
- **`parse_and_validate_mnemonics`**: Parses both clipboard mnemonics and native `.cxp` compact mnemonics (`LDNOT`, `ANDNOT`, `ORNOT`, `ORLD`, `ANDLD`, `LD >=`, `AND <=`, `LD UP`, `MOV(021)`, `END(001)`). Checks syntax, operand counts, address ranges, BCD vs binary timers (`TIM` vs `TIMX`), `IL`/`ILC` & `JMP`/`JME` pairing, **duplicate coils**, **mixed `OUT`+`SET`/`RSET`**, **unbreakable self-latches**, and **adjacent-rung scan-order deadlocks**.
- **`render_ladder_diagram`**: Renders mnemonic logic as readable ASCII ladder diagrams.
- **`format_mnemonics_for_cxp`**: Formats mnemonics into exact tab-separated text ready to paste into CX-Programmer's **Mnemonic View** (`Ctrl+V`).
- **`generate_ladder_pattern`**: Generates validated mnemonics, ASCII previews, and symbols for common PLC patterns (`start_stop_latch`, `motor_starter`, `on_delay_timer`, `off_delay_timer`, `counter`, `one_shot_toggle`, `analog_alarm`, `scaling`).

### 4. Symbol Tables & Cross-Referencing
- **`parse_and_validate_symbols`**: Parses TSV (direct copy-paste from CX-Programmer Symbol Table) or CSV symbol tables and checks identifier syntax, address validity, duplicate I/O comments, and memory overlaps.
- **`generate_symbol_table`**: Produces validated, clipboard-ready TSV or CSV symbol tables.
- **`cross_reference_mnemonics`**: Maps every read/write reference across ladder logic, flagging **duplicate coils**, **unused symbols**, and **undocumented addresses**.

### 5. Structured Text (ST) & Function Blocks
- **`generate_st_function_block`**: Generates Omron CX-Programmer ST Function Blocks (`analog_scale`, `motor_control`, `debounce`, `alarm_hysteresis`, `moving_average`).
- **`lint_structured_text`**: String- and comment-aware IEC 61131-3 ST linter checking missing semicolons, `=` vs `:=`, `:=` inside conditions, `==`/`!=`, `//` comments, unclosed `(*` comments, missing `THEN`/`DO`, and unbalanced `IF`/`FOR`/`WHILE`/`CASE` blocks.

### 6. Real-Time Study Buddy, CP1E Exam Linter & Virtual Simulator (`v0.3.0`)
- **`check_cp1e_exam_rules`**: Validates `.cxp`/`.cxt` or mnemonics against CP1E-N40/E40 lab rules (`cp1e_strict` zero-memory mode, `cp1e_work_bits` allowlisted `W0.00-W0.07`, or `open` mode) plus double-acting solenoid interlock and single-acting hold safety checks.
- **`simulate_pneumatic_ladder`**: Runs an offline Omron scan-cycle engine against virtual CP1E cylinders (`A`, `B`, `C`), reeds, `LR`/`LG` lamps, `TIM`/`CNT`, detecting runtime solenoid collisions, spring chatter, sequence stalls, and verifying `problem_x` / `problem_m1` exam expectations.
- **`start_study_buddy` / `get_study_buddy_status` / `stop_study_buddy`**: Watches your active `.cxp`/`.cxt` read-only on every `Ctrl+S` save (plus optional `Ctrl+C` mnemonic clipboard monitoring), diffs changed rungs, surfaces Socratic coaching nudges with 3-tier locked hints, and pushes live updates to the floating Study Buddy HUD (`http://127.0.0.1`).

### 7. MCP Resources & Prompts
- `cxp://reference/memory-areas` — Omron memory areas & `P_*` system flags reference.
- `cxp://reference/instructions` — Ladder mnemonic instruction reference.
- `cxp://study/live-status` — Live JSON snapshot of the active Real-Time Study Buddy session.
- `review_plc_program` — Guided audit prompt for reviewing a `.cxp` or `.cxt` project.

---

## Setup

Requires Python 3.10+ and [`uv`](https://docs.astral.sh/uv/).

```powershell
cd "c:\Project Kook\PLC MCP"
uv sync --extra dev
```

### Run Tests

```powershell
uv run pytest -v
```

### Run the MCP Server (stdio)

```powershell
uv run cx-programmer-mcp
```

### Run the Standalone Study Buddy HUD

```powershell
uv run cx-programmer-buddy "path\to\your_project.cxp" --exam problem_x --clipboard
```

## MCP Client Configuration

Add the following to your MCP client configuration (see [mcp_config.example.json](mcp_config.example.json)):

```json
{
  "mcpServers": {
    "cx-programmer": {
      "command": "uv",
      "args": [
        "--directory",
        "c:/Project Kook/PLC MCP",
        "run",
        "cx-programmer-mcp"
      ]
    }
  }
}
```

## Workflow Tip: Working With Existing `.cxp` Projects

1. **Inspect directly**: Point `inspect_cxt_project`, `search_cxt_file`, `extract_cxt_section`, `export_cxt_documentation`, or `unpack_cxp_to_cxt` straight at your `.cxp` file—no manual export needed.
2. **Generate & validate changes**: Build and validate new rungs, symbols, or ST Function Blocks using the MCP validation gates.
3. **Import back into CX-Programmer**: Paste generated TSV directly into the **Symbol Table** (`Ctrl+V`) and generated mnemonics directly into **Mnemonic View** (`Ctrl+V`), then compile (`Ctrl+F7`) and test in **CX-Simulator** before downloading to hardware.

## Workspace Subagents (`.agents/agents/`)

This repository ships 5 specialized Antigravity subagents in `.agents/agents/`:

| Subagent | Role | Access |
|---|---|---|
| `plc-safety-auditor` | Read-only safety & logic reviewer for `.cxp`/`.cxt` projects and mnemonics | Read-only + MCP |
| `plc-ladder-architect` | Designs validated ladder, step-sequences, and paste-ready symbol/mnemonic outputs | Read/Write + MCP |
| `plc-st-engineer` | Authors and lints IEC 61131-3 Structured Text Function Blocks for CX-Programmer | Read/Write + MCP |
| `plc-doc-writer` | Generates as-built Markdown manuals, I/O maps, and punch lists from `.cxp`/`.cxt` | Read/Write + MCP |
| `mcp-qa-tester` | Verifies the MCP server via `pytest`, live `stdio` client fuzzing, and domain tests | Read/Run *(no repo edits)* |

## Workspace Skills (`.agents/skills/`)

- **`plc-practice-generator`**: Generates Omron CP1E-N40/E40 practice problems (whiteboard-style displacement-step SVG timing diagrams, Mermaid FSMs, and bug-hunt `.cxt` drills), gives 3-tier hints, and grades `.cxp`/`.cxt` submissions via the MCP server.
