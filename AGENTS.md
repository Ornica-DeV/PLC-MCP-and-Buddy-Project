# AGENTS.md — CX-Programmer MCP Server Rules & Operating Guide

This file defines two rulebooks for AI agents working in this repository:
1. **Development & Verification Rules** — how to build, extend, and verify this MCP server.
2. **Usage Rules** — how to use this MCP server safely and effectively when assisting with Omron CX-Programmer PLC projects.

---

## Part 1: Rules for Developing, Checking, and Maintaining this MCP Server

### 1.1 Repository & Architecture Boundaries
Keep PLC domain logic decoupled from the MCP transport layer:
- `src/cx_programmer_mcp/models.py` — Pydantic data models only. No file I/O or MCP imports.
- `src/cx_programmer_mcp/cxp_codec.py` — Pure-Python PKWARE DCL (blast) decompressor and binary/text detection for native `.cxp` files.
- `src/cx_programmer_mcp/addressing.py` — Omron address parsing, normalization, and memory overlap detection.
- `src/cx_programmer_mcp/mnemonics.py` — Ladder mnemonic parsing, static logic/safety validation, ASCII rendering, clipboard formatting, and pattern generation.
- `src/cx_programmer_mcp/symbols.py` — Symbol table TSV/CSV parsing, formatting, validation, and ladder+ST cross-referencing.
- `src/cx_programmer_mcp/cxt_parser.py` — Native Omron `.cxp` / `CXProgVer:="1.5"` `.cxt` and simplified `.cxt` parsing, full-project auditing, searching, serialization, Markdown docs, and safe companion file export.
- `src/cx_programmer_mcp/st_tools.py` — IEC 61131-3 Structured Text Function Block templates and CX-Programmer ST linting.
- `src/cx_programmer_mcp/exam_rules.py` — CP1E-N40/E40 lab instruction/memory rules and pneumatic solenoid/reed safety checks.
- `src/cx_programmer_mcp/simulator.py` — Deterministic offline Omron ladder scan-cycle and virtual CP1E pneumatic rig simulator.
- `src/cx_programmer_mcp/study_buddy.py` — Real-time `Ctrl+S` / optional `Ctrl+C` watcher, rung differ, and Socratic coach.
- `src/cx_programmer_mcp/live_ui.py` — Zero-dependency local HTTP + SSE floating Study Buddy HUD and standalone CLI launcher.
- `src/cx_programmer_mcp/server.py` — Thin MCP tool/resource/prompt wrappers calling the domain modules with structured JSON error handling.
- `tests/test_cx_programmer_mcp.py` — Unit tests for every domain module and smoke/error-handling tests for every MCP tool.
- `examples/` — Representative sample `.cxt`, `.tsv`, and mnemonic files used by tests and docs.
- `.agents/agents/` — Workspace subagent definitions (`plc-safety-auditor`, `plc-ladder-architect`, `plc-st-engineer`, `plc-doc-writer`, `mcp-qa-tester`).
- `.agents/skills/plc-buddy/` — `/plc-buddy` slash skill for launching Study Buddy HUD in Simple Mode with auto-detected I/O.
- `.agents/skills/plc-solve/` — `/plc-solve` slash skill for converting whiteboard timing/FSM diagrams into validated, simplified native Omron `CXProgVer:="1.5"` `.cxt` projects with teaching notes.
- `.agents/skills/plc-simplify/` — `/plc-simplify` slash skill for refactoring bloated ladders into minimal Simple Mode (`<= 4` contacts/rung) with simulation equivalence proof.
- `.agents/skills/plc-audit/` — `/plc-audit` slash skill for safety, exam-rule, contact-simplicity, and virtual simulation audits of `.cxp`/`.cxt` projects.
- `.agents/skills/plc-io/` — `/plc-io` slash skill for custom CP1E trainer bench wiring (`bench_io.json`), `io_map` overrides, and safe 2-pass `.cxt` I/O remapping.
- `.agents/skills/plc-practice/` — `/plc-practice` slash skill for generating CP1E-N40/E40 timing diagrams, FSMs, bug-hunt `.cxt` drills, hints, and automated grading.
- `scripts/install_plugin.py` — Bundles the `/plc-*` skills, 4 PLC subagents, and Part 2–3 CP1E rules into a global Antigravity plugin (`cx-programmer`).

### 1.2 Omron CX-Programmer Domain Rules
When adding or modifying parsers, validators, or generators, enforce Omron CJ/CS/CP conventions strictly:
- **16-bit channels**: Bit indices are always `00` through `15` (never `16`+).
- **Memory retention**: `H`, `D`, `E` (EM banks), `A`, and `C` are retentive; `CIO`, `W`, and `T` are non-retentive.
- **Word widths for overlap checks**:
  - `BOOL`, `INT`, `UINT`, `WORD`, `CHANNEL`, `UINT_BCD`: 1 word (or 1 bit if `.xx`).
  - `DINT`, `UDINT`, `DWORD`, `REAL`, `UDINT_BCD`: 2 consecutive 16-bit words.
  - `LINT`, `ULINT`, `LWORD`, `LREAL`: 4 consecutive 16-bit words.
- **BCD vs. Binary timers/counters**: `TIM` / `CNT` expect BCD constants (`#`), while `TIMX` / `CNTX` expect binary constants (`&`) or binary words. Always warn on mismatches.
- **Structured Text (ST)**: Use IEC block comments `(* ... *)`, `:=` for assignment, `=` / `<>` for equality, and trailing semicolons `;`. Flag C-style `==`, `!=`, and `//` comments.
- **Clipboard formats**:
  - Mnemonic View paste: `OPCODE<TAB>OPERAND1<TAB>OPERAND2` (no comments mixed into paste-ready blocks).
  - Symbol Table paste: `Name<TAB>Data Type<TAB>Address/Value<TAB>Comment` (no header row for direct `Ctrl+V`).

### 1.3 MCP Server Implementation Rules
- **SDK compatibility**: Support `mcp>=2.0` (`from mcp.server.mcpserver import MCPServer`) with a graceful fallback to `FastMCP` for `mcp<2`.
- **Clean `stdio` transport**: Never `print()` to `stdout` inside server or domain modules; `stdio` owns `stdout` for JSON-RPC framing. Log to `stderr` only if debugging is needed.
- **Consistent tool contracts**:
  - Return structured JSON strings (via `_dump(...)`) for data-bearing tools, or clean plain text/Markdown for renderers (`render_ladder_diagram`, `format_mnemonics_for_cxp`, `export_cxt_documentation`).
  - Give every `@mcp.tool()` clear type annotations and a concise docstring stating inputs, supported enum values/patterns, and behavior.
  - Never crash on malformed user PLC input; return structured `issues` / `error` fields instead.
- **Offline safety boundary**: Do not add live PLC write capabilities (FINS / CX-Server writes) without explicit user approval, read-only default modes, target-address allowlists, and confirmation gates.

### 1.4 Mandatory Verification Checklist
Before finishing any change to this MCP server, run all checks below in PowerShell from the repository root:

```powershell
# 1. Sync environment & editable package
uv sync --extra dev

# 2. Run the full test suite (must be 100% passing)
uv run pytest -v

# 3. Verify MCP server boots and registers all tools, resources, and prompts
uv run python -c "import asyncio; from cx_programmer_mcp.server import mcp; tools = asyncio.run(mcp.list_tools()); res = asyncio.run(mcp.list_resources()); prm = asyncio.run(mcp.list_prompts()); print(f'{mcp.name}: {len(tools)} tools, {len(res)} resources, {len(prm)} prompts')"
```

Additional checks when changing code:
- Every new instruction, address format, pattern, ST template, or MCP tool MUST have a corresponding test in `tests/test_cx_programmer_mcp.py`.
- Update `README.md` whenever tools, resources, prompts, or config options are added or renamed.
- Do not modify or delete real user `.cxp` / `.cxt` project files in place; write generated artifacts to a dedicated output directory.

---

## Part 2: Rules for Using this MCP Server Properly

Follow these rules whenever an AI agent uses the `cx-programmer` MCP server to analyze, audit, document, or generate Omron PLC logic.

### 2.1 Grounding & Reference First
- Read `cxp://reference/memory-areas` and `cxp://reference/instructions` when unsure of Omron memory ranges, `P_*` system flags, or instruction operand counts.
- Never guess whether an Omron address is valid or retentive — verify with `parse_omron_addresses`.

### 2.2 Standard Workflows

#### A. Auditing / Inspecting an Existing `.cxp` or `.cxt` Project
1. Call `inspect_cxt_project(file_path)` directly on either a binary `.cxp` or plain-text `.cxt` file to get PLC model, CPU, CX-P version, sections, duplicate coils, unbreakable latches, scan-order deadlocks, memory overlaps, ST lint findings, unused symbols, and undocumented addresses.
2. Call `unpack_cxp_to_cxt(cxp_file_path)` when you need the raw decompressed Omron `.cxt` source text.
3. Use `search_cxt_file(file_path, query)` to locate specific signals, timers, outputs, or comments.
4. Use `extract_cxt_section(file_path, section_name, render_ascii=True)` to inspect the exact logic of critical sections.
5. Use `export_cxt_documentation(file_path, output_markdown_path=...)` when the user wants full project documentation.
6. Report findings grouped by **Safety / Critical Errors** (e.g., duplicate coils, unbreakable latches, scan-order deadlocks, unclosed `IL`, invalid addresses), **Warnings** (e.g., BCD/binary mismatch, overlaps, duplicate I/O comments), and **Maintainability** (unused symbols, undocumented addresses).

#### B. Generating New Ladder Logic & Symbols
1. Start from `generate_ladder_pattern(...)` when a standard pattern fits (`start_stop_latch`, `motor_starter`, `on_delay_timer`, `off_delay_timer`, `counter`, `one_shot_toggle`, `analog_alarm`, `scaling`), or write clean Omron mnemonics manually.
2. **Mandatory Validation Gate**: Before showing or exporting generated ladder code:
   - Run `parse_and_validate_mnemonics` — resolve all `error` issues and review every `warning` (especially `DUPLICATE_COIL`, `BCD_VS_BINARY_TC`, `UNCLOSED_IL`).
   - Run `parse_and_validate_symbols` or `check_address_overlaps` — resolve all address collisions and `DINT`/`REAL` multi-word overlaps.
   - Run `cross_reference_mnemonics` with both the mnemonics and symbol table — verify there are no unintended duplicate coils or undocumented addresses.
   - Run `render_ladder_diagram` to visually sanity-check contacts, branches, and coils.
3. Deliver paste-ready outputs using:
   - `format_mnemonics_for_cxp(..., include_comments=False)` for **CX-Programmer Mnemonic View (`Ctrl+V`)**.
   - `generate_symbol_table(..., output_format="tsv", include_header=False)` for **CX-Programmer Symbol Table (`Ctrl+V`)**.
   - Or `create_cxt_project(...)` to write a structured `.cxt` alongside companion `.tsv` and `_mnemonics.txt` files.

#### C. Writing & Checking Structured Text (ST) Function Blocks
1. Use `generate_st_function_block` for standard Function Block templates (`analog_scale`, `motor_control`, `debounce`, `alarm_hysteresis`, `moving_average`).
2. **Mandatory Lint Gate**: Always run `lint_structured_text` on any custom or modified ST code before returning it to the user, fixing all errors (`:=`, semicolons, balanced `IF`/`FOR`/`WHILE`/`CASE`) and CX-Programmer warnings (`//` comments).

### 2.3 Safe Handoff to CX-Programmer
- **Prefer clipboard import for existing `.cxp` projects**: Manually editing raw `.cxt` files exported from CX-Programmer can break internal CX-P cross-references. When modifying an existing binary `.cxp` project, give the user validated **Symbol Table TSV** and **Mnemonic View text** to paste into CX-Programmer (`Ctrl+V`).
- **Launching CX-Programmer**: Only call `open_in_cx_programmer(file_path)` when the user explicitly asks to open a file in `CX-P.exe`.
- **Industrial Safety Rules**:
  - Always model emergency stops and safety interlocks as **fail-safe** (normally-closed / energized-when-healthy input, e.g., `AND EStop_OK`) and remind the user that hardwired safety circuits / safety PLCs are required for personnel safety.
  - Never claim that offline MCP validation replaces compiling in CX-Programmer (`Ctrl+F7`), testing in **CX-Simulator**, or commissioning checks on physical machinery.
  - Always highlight **duplicate coils** (`OUT` writing the same address in multiple rungs) and **multi-word overlaps** (`REAL`/`DINT` stepping onto the next `D` register) prominently—both cause silent runtime bugs on Omron PLCs.

---

## Part 3: Target Hardware Bench Profile (Omron CP1E-N40 / CP1E-E40 Pneumatic Rig)

Unless the user specifies another PLC, custom wiring map, or `exam_preset="open"` (for general CJ/CS/CP work), assume the following default hardware setup when designing, auditing, or documenting ladder programs:

### 3.1 Supported PLC CPUs & Physical I/O Channels
- **PLCs**: **Omron CP1E-N40** and **CP1E-E40** (40-point I/O: 24 DC inputs + 16 outputs).
- **Input Channels**: Channel `0` (`0.00`–`0.11`, 12 pts) and Channel `1` (`1.00`–`1.11`, 12 pts). *(Note: user bench notes mention `0.00–0.12` / `1.00–1.12`; verify against actual CP1E-N40/E40 terminal block since built-in inputs end at `.11` per word.)*
- **Output Channels**: Channel `100` (`100.00`–`100.07`, 8 pts) and Channel `101` (`101.00`–`101.07`, 8 pts).

### 3.2 Pneumatic Actuators, Solenoids & Reed Switches (5-Cylinder Trainer Panel)
The physical trainer rig features **5 cylinders (2 x 4/2 Spring-Return + 3 x 5/2 Bistable)** with dry-contact reed switches following a strict **odd = Extended, even = Retracted** convention:

| Panel Slot | Cylinder Type | Solenoids | Reed Switches (Ext / Ret) | `cp1e_full_panel` Preset | Legacy Exam Presets (`cp1e_ab_da_c_sa` / `cp1e_abc_da`) |
|---|---|---|---|---|---|
| **Cyl 1 (4/2 Spring)** | Single-Acting (1 coil) | `SOL1` | `REED1` (Ext) / `REED2` (Ret) | `100.00` / `0.02`, `0.03` | `cp1e_ab_da_c_sa`: Cyl C (`100.00` / `0.02`, `0.03`) |
| **Cyl 2 (4/2 Spring)** | Single-Acting (1 coil) | `SOL2` | `REED3` (Ext) / `REED4` (Ret) | `100.01` / `0.04`, `0.05` | `exam_rules` checks `100.01` / `0.04` |
| **Cyl 3 (5/2 Bistable)** | Double-Acting (2 coils) | `SOL3` (Ext) / `SOL4` (Ret) | `REED5` (Ext) / `REED6` (Ret) | `100.02`, `100.03` / `0.06`, `0.07` | Both: Cyl A (`100.03`, `100.04` / `0.05`, `0.06`) |
| **Cyl 4 (5/2 Bistable)** | Double-Acting (2 coils) | `SOL5` (Ext) / `SOL6` (Ret) | `REED7` (Ext) / `REED8` (Ret) | `100.04`, `100.05` / `0.08`, `0.09` | Both: Cyl B (`100.05`, `100.06` / `0.07`, `0.08`) |
| **Cyl 5 (5/2 Bistable)** | Double-Acting (2 coils) | `SOL7` (Ext) / `SOL8` (Ret) | `REED9` (Ext) / `REED10` (Ret) | `100.06`, `100.07` / `0.10`, `0.11` | `cp1e_abc_da`: Cyl C (`101.00`, `101.01` / `0.09`, `0.10`) |

- Single-acting coils (`SOL1`, `SOL2`) **must remain energized** while extended; de-energizing retracts via spring return.
- Double-acting pairs (`SOL3/4`, `SOL5/6`, `SOL7/8`) must never stay energized together — either interlock opposing `OUT` coils (`AND NOT`) or pair opposing `SET` + `RSET` cleanly so `simulate_pneumatic_ladder` shows 0 collisions.
- Users patching custom banana leads can pass `io_map` (or `bench_io.json` via `plc-io` / `/plc-io`) to `check_cp1e_exam_rules`, `simulate_pneumatic_ladder`, and `start_study_buddy` without changing exam code.

### 3.3 Operator Controls & Indicator Lamps
- **Panel Switches (7 inputs):** `EMG` (Emergency Stop), `SW1` (Red pushbutton), `SW2` & `SW3` (2-position selector switches), `SW4`, `SW5`, `SW6` (Green pushbuttons).
  - Standard exam default: `SW4` = **`PB_START`** (`0.00`), `SW5` = **`PB_RESET`** (`0.01`); full panel maps extra controls to `EMG`=`1.00`, `SW1`=`1.01`, `SW2`=`1.02`, `SW3`=`1.03`, `SW6`=`1.04`.
- **Indicator Lamps (2 outputs):** `LAMP1` (Green / Done `LG`) and `LAMP2` (Red / Running `LR`) — `101.00`/`101.01` in `cp1e_full_panel`, or `101.02`/`101.03` in `cp1e_ab_da_c_sa` & `cp1e_abc_da`.
- When targeting a trainer rig without a physical NC E-Stop patched to an input, use `PB_RESET` (`SW5`, momentary NO -> `AND NOT PB_RESET`) for cycle reset/abort and remind the user that hardwired safety E-Stops are still required on real industrial machinery.

### 3.4 Instruction & Memory Profiles (Default Simple Mode vs Strict Exam Mode)
- **Default AI Generation Style — Simple Mode (`cp1e_simple` / `simple`):**
  - **Goal:** Solve pneumatic sequences cleanly with **minimal NO/NC contacts** (target **`<= 4` contacts per rung**, no over-interlocked `AND NOT` chains).
  - **Memory rule:** Physical CP1E inputs (`0.xx`/`1.xx`), physical outputs (`100.xx`/`101.xx`), `TIM` (`T000`...), and `CNT` (`C000`...) **ONLY** by default (no `W`/`H`/`D`/internal `CIO`; opt-in `allowed_work_bits` only if a problem has a true trapped signal).
  - **Permitted instructions ONLY:** `LD`, `LD NOT`, `AND`, `AND NOT`, `OR`, `OR NOT`, `AND LD`, `OR LD`, `OUT`, `SET`, `RSET`, `TIM`, `CNT`, and `END(001)` (plus CX-P `OUT TR` / `LD TR`). Do **not** mix `OUT` and `SET`/`RSET` on the same coil.
  - **Forbidden instructions / modifiers:** `KEEP`, `DIFU`, `DIFD`, `@`/`%`/`!` edge modifiers (`@SET`, `LD UP`, etc.), `MOV`, `CMP`, `IL`/`ILC`, math/comparison blocks, `TIMX`/`CNTX`, and Structured Text.
  - **Clean safety & validation:** Pair opposing double-acting `SET`/`RSET` cleanly + add a `PB_RST` reset rung instead of redundant `AND NOT` stacking, then verify with `check_cp1e_exam_rules(profile="cp1e_simple")` and `simulate_pneumatic_ladder(exam_preset="simple")`.
- **Strict Zero-Memory Exam Mode (`cp1e_strict` / `freeform`):**
  - Whenever the user explicitly requests strict no-`SET`/`RSET` / zero-memory lab mode, prohibit `SET`/`RSET` as well (allow ONLY `LD`/`LD NOT`/`AND`/`AND NOT`/`OR`/`OR NOT`/`AND LD`/`OR LD`/`OUT`/`TIM`/`CNT`/`END(001)` with zero internal bits).

### 3.5 CX-Programmer Direct-Edit Ladder Style
When generating `.cxt` projects (or companion files) for this CP1E-N40 / CP1E-E40 bench:
- Use **raw addresses** (`0.00`, `100.03`, `T000`, `C000`) directly in ladder rungs rather than symbolic names, so contacts and coils display their exact address without truncation and can be double-clicked and re-addressed directly on the CX-Programmer ladder diagram.
- Store human-readable I/O labels as **comment-only entries** in `GlobalVariables` (`VariableList` format `,Address,BOOL,,Comment;`, empty `Name` before the first comma, matching standard CP1E comment-only project conventions).



