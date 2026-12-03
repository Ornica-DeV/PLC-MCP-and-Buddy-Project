# CX-Programmer MCP Server & Real-Time Study Buddy (`v0.3.6`)

[![Cross-Platform MCP & Study Buddy CI](https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project/actions/workflows/ci.yml/badge.svg)](https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project/actions)

**Language / ภาษา:** **English** | [ภาษาไทย (Thai)](README.th.md)

An offline, cross-platform **Model Context Protocol (MCP)** server and **Real-Time Socratic Study Buddy** for **Omron CX-Programmer** (CJ / CS / CP series PLCs). Built in Python with the official `mcp` SDK (`MCPServer`), it runs natively on **Windows, macOS, and Linux** and works across **Antigravity, Claude Desktop, Claude Code, Cursor, VS Code / GitHub Copilot, Windsurf, and OpenAI Codex CLI**. It lets AI assistants **natively open binary `.cxp` projects** (via pure-Python PKWARE DCL decompression) as well as `.cxt` files, parse & audit ladder mnemonics, validate symbol tables & memory overlaps, cross-reference logic, export Markdown documentation, generate paste-ready ladder & IEC 61131-3 Structured Text Function Blocks, lint CP1E lab constraints, and run a virtual pneumatic rig simulator + live Study Buddy HUD.

> **Full reference:** See **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)** (English) or **[docs/USER_GUIDE.th.md](docs/USER_GUIDE.th.md)** (ภาษาไทย) for deep walkthroughs of the Socratic Study Buddy, CP1E pinouts, and all 24 tools + 7 prompts.

---

## Platform & Client Compatibility Matrix

| Capability | Windows 10/11 | macOS (Intel/Apple Silicon) | Linux (x86_64/arm64) |
|---|---|---|---|
| **MCP `stdio` Server (`24 tools`, `3 resources`, `7 prompts`)** | Native | Native | Native |
| **Native `.cxp` PKWARE DCL Unpack & `.cxt` Audit (23 offline tools)** | Native | Native | Native |
| **CP1E Exam Linter & Virtual Pneumatic Simulator** | Native | Native | Native |
| **Real-Time Study Buddy HUD & `Ctrl+S` File Watcher** | Native | Native | Native |
| **Clipboard Mnemonic Watch (`Ctrl+C` / `Cmd+C`)** | Win32 API (`ctypes`) | `pbpaste` | `wl-paste` / `xclip` / `xsel` *(if installed)* |
| **Launch `CX-P.exe` (`open_in_cx_programmer`)** | Native *(requires CX-One)* | Returns clear Windows-only guidance *(or custom `CX_PROGRAMMER_EXE`)* | Returns clear Windows-only guidance *(or custom `CX_PROGRAMMER_EXE`)* |

Verified automatically on GitHub Actions across `windows-latest`, `macos-latest`, and `ubuntu-latest` (Python `3.10`, `3.12`, `3.13`) running both `pytest` and a live end-to-end `stdio` JSON-RPC handshake (`scripts/verify_stdio_mcp.py`).

---

## Setup Protocol (All OS & All Major MCP Clients)

### Prerequisites
- **Python 3.10+** + **`uv`**
  - **Windows (PowerShell):**
    ```powershell
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    ```
  - **macOS / Linux (`bash`/`zsh`):**
    ```bash
    curl -LsSf https://astral.sh/uv/install.sh | sh
    ```
- **Git** (`git --version`)
- **Omron CX-Programmer (`CX-P.exe`)** *(optional, Windows-only — all 23 offline inspection, validation, simulation, and Study Buddy tools work even without CX-Programmer installed)*

---

### Option 1 — Fastest: 1-Command Setup Script (Windows / macOS / Linux)

#### Windows (PowerShell)
```powershell
git clone https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project.git
cd PLC-MCP-and-Buddy-Project
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Optional `-AutoConfigure` (automatically writes the config with a `.bak` backup):
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1 -AutoConfigure antigravity
# Supported: antigravity | claude | cursor | vscode | windsurf
```

#### macOS / Linux (`bash` / `zsh`)
```bash
git clone https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project.git
cd PLC-MCP-and-Buddy-Project
chmod +x ./scripts/setup.sh
./scripts/setup.sh
```

Optional `--auto-configure` (automatically writes the config with a `.bak` backup):
```bash
./scripts/setup.sh --auto-configure cursor
# Supported: antigravity | claude | cursor | vscode | windsurf
```

Both setup scripts sync dependencies, run a real live `stdio` MCP client handshake (`scripts/verify_stdio_mcp.py`), run `pytest`, and print exact copy-paste snippets for every client below.

---

### Option 2 — Zero-Clone Quick Try via `uvx`

> **Note:** Direct `uvx --from git+https://...` works without cloning when the repository is **Public** (or when `git` is authenticated as a collaborator on a private repo).

- **MCP Client JSON (`uvx`):**
  ```json
  {
    "mcpServers": {
      "cx-programmer": {
        "command": "uvx",
        "args": [
          "--from",
          "git+https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project.git",
          "cx-programmer-mcp"
        ]
      }
    }
  }
  ```
- **Standalone Study Buddy HUD (`uvx`):**
  ```bash
  uvx --from git+https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project.git cx-programmer-buddy "/path/to/your_project.cxp" --exam freeform
  ```

> **Updating to the Latest Version (`v0.3.5+`):**
> - **Cloned installs (Option 1 / Option 3):** Run `git pull` and `uv sync` (which also updates workspace `.agents/skills/` and `AGENTS.md`), then click **Refresh** or restart your MCP client.
> - **Zero-clone `uvx` installs (Option 2):** `uvx` caches the Git build locally by default. Add `"--refresh"` right before `"--from"` in your MCP JSON `args` (`["--refresh", "--from", "git+https://...", "cx-programmer-mcp"]`) to fetch the latest GitHub commit automatically on every MCP client restart/refresh (or run `uv cache clean cx-programmer-mcp`). Note that `uvx` updates only the Python MCP server, not workspace `.agents/skills/`.

---

### Option 3 — Manual Client Setup (All 7 AI / MCP Clients)

Replace `<REPO_PATH>` with your clone directory using forward slashes (e.g. `C:/Users/you/PLC-MCP-and-Buddy-Project` on Windows or `/Users/you/PLC-MCP-and-Buddy-Project` / `/home/you/PLC-MCP-and-Buddy-Project` on macOS/Linux).

#### A. Antigravity, Claude Desktop, Cursor & Windsurf (`mcpServers` JSON)

```json
{
  "mcpServers": {
    "cx-programmer": {
      "command": "uv",
      "args": [
        "--directory",
        "<REPO_PATH>",
        "run",
        "cx-programmer-mcp"
      ]
    }
  }
}
```

> On Windows with CX-Programmer installed, optionally add `"env": { "CX_PROGRAMMER_EXE": "C:\\Program Files (x86)\\OMRON\\CX-One\\CX-Programmer\\CX-P.exe" }`.

Paste into the matching config file for your client & OS:

| Client | Windows | macOS | Linux | Reload Step |
|---|---|---|---|---|
| **Antigravity** | `%USERPROFILE%\.gemini\config\mcp_config.json` | `~/.gemini/config/mcp_config.json` | `~/.gemini/config/mcp_config.json` | **Additional Options (`...`) > MCP Servers** → Refresh |
| **Claude Desktop** | `%APPDATA%\Claude\claude_desktop_config.json` | `~/Library/Application Support/Claude/claude_desktop_config.json` | `~/.config/Claude/claude_desktop_config.json` | Quit & reopen Claude Desktop (`24 tools`) |
| **Cursor** | `%USERPROFILE%\.cursor\mcp.json` | `~/.cursor/mcp.json` | `~/.cursor/mcp.json` | **Cursor Settings > MCP** → Refresh |
| **Windsurf** | `%USERPROFILE%\.codeium\windsurf\mcp_config.json` | `~/.codeium/windsurf/mcp_config.json` | `~/.codeium/windsurf/mcp_config.json` | Open MCP toolbar → Refresh |

#### B. VS Code / GitHub Copilot (`servers` Schema)

VS Code uses `"servers"` (not `"mcpServers"`) and `"type": "stdio"`. Add to your workspace `.vscode/mcp.json` or User `mcp.json` (`%APPDATA%\Code\User\mcp.json` on Windows, `~/Library/Application Support/Code/User/mcp.json` on macOS, `~/.config/Code/User/mcp.json` on Linux):

```json
{
  "servers": {
    "cx-programmer": {
      "type": "stdio",
      "command": "uv",
      "args": [
        "--directory",
        "<REPO_PATH>",
        "run",
        "cx-programmer-mcp"
      ]
    }
  }
}
```

#### C. Claude Code CLI

```bash
claude mcp add --transport stdio cx-programmer -- uv --directory "<REPO_PATH>" run cx-programmer-mcp
```

#### D. OpenAI Codex CLI

```bash
codex mcp add cx-programmer -- uv --directory "<REPO_PATH>" run cx-programmer-mcp
```
Or add directly to `~/.codex/config.toml` (`%USERPROFILE%\.codex\config.toml` on Windows):
```toml
[mcp_servers.cx-programmer]
command = "uv"
args = ["--directory", "<REPO_PATH>", "run", "cx-programmer-mcp"]
```

---

## How to Open a Generated `.cxt` File & View Your Ladder Diagram

When the AI creates a `.cxt` file for you (`create_cxt_project` or generated CP1E solutions) and you open it in Omron **CX-Programmer**, the main window starts as a blank gray screen until you open `Section1`. Follow these 4 steps:

1. **Open the `.cxt` file in CX-Programmer**
   - Press **`Ctrl+O`** (or **`File > Open`**).
   - At the bottom-right of the Open dialog, change the file-type dropdown from **`CX-Programmer Files (*.cxp)`** to **`CX-Programmer Text Files (*.cxt)`** (otherwise `.cxt` files stay hidden), then open your `.cxt` file.
   - *(Or simply ask your AI assistant: "Open it in CX-Programmer" — `open_in_cx_programmer` opens `.cxt` files directly.)*

2. **Expand `Programs > Section1` and click `Open`**
   - CX-Programmer loads `.cxt` projects into the left **Project Workspace** panel without opening a diagram window automatically.
   - Expand the tree and open `Section1`:
     ```text
     Project Workspace (Left Panel)
     └── NewPLC1 [CP1E]            ← Click (+) to expand
         ├── Symbols               ← I/O comments & global symbols
         ├── IO Table and Unit Setup
         └── Programs              ← Click (+) to expand
             └── NewProgram1       ← Click (+) to expand
                 └── Section1      ← Right-click → "Open" (or double-click)
     ```
   - *Tip:* If the left Project Workspace panel is hidden, press **`Alt+1`** (or **`View > Windows > Workspace`**).

3. **Check your Ladder Diagram & I/O Comments**
   - Once `Section1` opens, your full Ladder Diagram appears.
   - Switch between **Ladder Diagram** and **Mnemonic View** anytime via **`View > Show Mnemonics`** (`Alt+M`).
   - If I/O comments (`PB_START`, `SOL3`, `REED5`, etc.) are not displayed above contacts/coils, enable **`View > Show Comments`**.

4. **Save as `.cxp`, Compile & Simulate**
   - Click **`File > Save As`** and save a copy as a standard **`.cxp`** project for normal editing and Study Buddy **`Ctrl+S`** watching.
   - Press **`Ctrl+F7`** (**`Program > Compile`**) to confirm `0 errors`.
   - Press **`Ctrl+Shift+W`** to launch **CX-Simulator** before downloading to hardware.

---

### Standalone Study Buddy HUD (No AI Client Required)

Run side-by-side next to CX-Programmer from any terminal inside the cloned repo:

```powershell
# Windows (with Ctrl+S and Ctrl+C mnemonic clipboard watch):
uv run cx-programmer-buddy "C:\path\to\your_project.cxp" --exam freeform --clipboard
```
```bash
# macOS / Linux:
uv run cx-programmer-buddy "/path/to/your_project.cxp" --exam freeform
```

1. Snap CX-Programmer left (`Win + Left`) and the Study Buddy HUD browser tab right (`Win + Right`).
2. Press **`Ctrl+S`** after each rung in CX-Programmer (read-only watch refreshes in ~0.35 s via SSE).
3. *(Optional)* Copy rungs in **Mnemonic View (`Ctrl+C`)** when Clipboard Watch is toggled ON to inspect snippets before saving.
4. Use **Play** on the Virtual CP1E Rig to watch cylinders `A`, `B`, `C`, lamps, timers, and counters, and expand **Hint 1 / 2 / 3** only if needed.

---

### Hardware & Exam Modes

By default, [AGENTS.md](AGENTS.md) Part 3 configures the **Omron CP1E-N40 / CP1E-E40 Pneumatic Lab Bench** (`0.00–0.11`, `1.00–1.11`, `100.00–100.07`, `101.00–101.07`) for classmates:
- **`freeform`** *(default)* / **`problem_x`**: Strict lab mode (`cp1e_strict` — zero internal memory bits; only `NO`/`NC`/`OUT`/`TIM`/`CNT`).
- **`simple`**: Simple Mode (`cp1e_simple` — minimal NO/NC contacts with `SET`/`RSET`, `OUT`, `TIM`, and `CNT` allowed; all other functions prohibited; physical I/O + `TIM`/`CNT` only by default; skips redundant `SET`/`RSET` interlock warnings and suggests simplifications on `> 4` contact rungs).
- **`problem_m1`**: Cascade mode (`cp1e_work_bits` — unlocks `W0.00–W0.07`).
- **`full_panel`**: Full 5-cylinder trainer rig (`cp1e_full_panel` — models all 17 inputs, 10 outputs, and cylinders `A–E`).
- **`open`**: General **CJ / CS / CP** mode (pneumatic safety & logic checks only; internal memory and advanced instructions unrestricted). Tell your AI assistant *"use open mode"* or select **`Open Mode`** in the HUD dropdown.

#### Full 5-Cylinder CP1E Trainer Panel Map (`cp1e_full_panel`)

- **Physical Channel Ranges:** **Inputs** `0.00–0.11`, `1.00–1.11` (24 pts) · **Outputs** `100.00–100.07`, `101.00–101.07` (16 pts)
- **Reed Convention:** **Odd = Extended**, **Even = Retracted**

| Panel Device | Type | Input Channel (`cp1e_full_panel`) | Output Channel (`cp1e_full_panel`) | Legacy Exam Presets (`problem_x` / `problem_m1`) |
|---|---|---|---|---|
| **Start / Reset (`SW4`, `SW5`)** | Green Momentary NO | `0.00` = `SW4` (`PB_START`)<br>`0.01` = `SW5` (`PB_RST`) | — | Same (`0.00`, `0.01`) |
| **Cyl 1 (4/2 Spring)** | Single-Acting | `0.02` = `REED1` (Ext)<br>`0.03` = `REED2` (Ret) | `100.00` = `SOL1` (hold ON) | `cp1e_ab_da_c_sa`: Cyl C (`100.00` / `0.02`, `0.03`) |
| **Cyl 2 (4/2 Spring)** | Single-Acting | `0.04` = `REED3` (Ext)<br>`0.05` = `REED4` (Ret) | `100.01` = `SOL2` (hold ON) | Linter checks `SOL2` (`100.01`) / `REED3` (`0.04`) |
| **Cyl 3 (5/2 Bistable)** | Double-Acting | `0.06` = `REED5` (Ext)<br>`0.07` = `REED6` (Ret) | `100.02` = `SOL3` (+)<br>`100.03` = `SOL4` (-) | Both: Cyl A (`100.03`, `100.04` / `0.05`, `0.06`) |
| **Cyl 4 (5/2 Bistable)** | Double-Acting | `0.08` = `REED7` (Ext)<br>`0.09` = `REED8` (Ret) | `100.04` = `SOL5` (+)<br>`100.05` = `SOL6` (-) | Both: Cyl B (`100.05`, `100.06` / `0.07`, `0.08`) |
| **Cyl 5 (5/2 Bistable)** | Double-Acting | `0.10` = `REED9` (Ext)<br>`0.11` = `REED10` (Ret) | `100.06` = `SOL7` (+)<br>`100.07` = `SOL8` (-) | `cp1e_abc_da`: Cyl C (`101.00`, `101.01` / `0.09`, `0.10`) |
| **Panel E-Stop & Extra Switches** | `EMG`, `SW1` (Red), `SW2`/`SW3` (Selectors), `SW6` (Green) | `1.00`=`EMG`, `1.01`=`SW1`, `1.02`=`SW2`, `1.03`=`SW3`, `1.04`=`SW6` | — | Optional / unused unless patched |
| **Indicator Lamps (`LAMP1`, `LAMP2`)** | Green / Red Lamps | — | `101.00` = `LAMP1` (`LG` Green)<br>`101.01` = `LAMP2` (`LR` Red) | Both: `LG`=`101.02`, `LR`=`101.03` |

> **Custom bench patchboard wiring (`io_map`):** Pass `io_map` (dict, inline JSON, or `bench_io.json` path) to `check_cp1e_exam_rules`, `simulate_pneumatic_ladder`, `start_study_buddy`, or `--io-map` on `cx-programmer-buddy` CLI. In AI chat, simply run `/plc-io` or say: *"Use LG = 101.01, LR = 101.02, SOL2 = 101.00, SOL3 = 100.00, SOL4 = 100.04"* — the `plc-io` skill handles saving `bench_io.json`, running simulations with your wiring, and remapping existing `.cxt` files cleanly.

---

### Verification, Live `stdio` Proof & Troubleshooting

```bash
# 1. Run all unit, cross-platform & live stdio MCP integration tests
uv run pytest -v

# 2. Run the standalone live stdio JSON-RPC handshake + tool/resource/prompt proof
uv run python scripts/verify_stdio_mcp.py

# 3. Inspect registered MCP server capabilities directly
uv run python -c "import asyncio; from cx_programmer_mcp.server import mcp; tools = asyncio.run(mcp.list_tools()); res = asyncio.run(mcp.list_resources()); prm = asyncio.run(mcp.list_prompts()); print(f'{mcp.name}: {len(tools)} tools, {len(res)} resources, {len(prm)} prompts')"
```

- **`'uv' is not recognized` / `uv: command not found`**: Run the `uv` installer from Prerequisites and open a new terminal window.
- **`failed to remove file ... cx-programmer-mcp.exe` (`os error 32` on Windows)**: Your AI client is currently holding `cx-programmer-mcp.exe` open in the background. Run tests/scripts immediately with `uv run --no-sync pytest -v` and `uv run --no-sync python scripts/verify_stdio_mcp.py`, or temporarily disable/stop `cx-programmer` in your MCP client (`Stop-Process -Name "cx-programmer-mcp" -Force`) before running `uv sync --extra dev` and refreshing.
- **`setup.ps1 cannot be loaded because running scripts is disabled`**: Run with `powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1`.
- **`Permission denied` on `./scripts/setup.sh` (macOS/Linux)**: Run `chmod +x ./scripts/setup.sh` first.
- **`wl-paste` / `xclip` not found on Linux**: Ctrl+S file watching and HUD work without them; install `wl-clipboard` (Wayland) or `xclip` (X11) only if you want `Ctrl+C` clipboard watch.
- **`CX-P.exe not found`**: Set `CX_PROGRAMMER_EXE` in your MCP JSON `env` (Windows-only; all other 23 tools work natively without CX-Programmer).
- **Safety Reminder**: Offline MCP analysis and virtual rig simulation never replace compiling in CX-Programmer (`Ctrl+F7`), verifying in **CX-Simulator**, or hardwired **E-Stop / safety relay** circuits on real machinery.

---

## Features Overview

### 1. Native `.cxp` & `.cxt` Project Tools
- **`unpack_cxp_to_cxt`**: Decompresses a binary Omron `.cxp` project (PKWARE DCL) into plain-text CX-Programmer `.cxt` format (`CXProgVer:="1.5"`) without needing CX-Programmer open.
- **`inspect_cxt_project`**: Opens **either `.cxp` or `.cxt`** files directly and extracts PLC model, CPU, network, CX-P version, programs, sections, symbols/I/O comments, multi-word overlaps, ST lint results, duplicate coils, unbreakable latches, scan-order deadlocks, unused symbols, and undocumented addresses.
- **`search_cxt_file`**: Searches symbols, I/O comments, rung comments, instructions, operands, and ST code inside `.cxp` or `.cxt` files.
- **`extract_cxt_section`**: Extracts a specific section from `.cxp` or `.cxt` as clipboard-ready mnemonics (or ST) and optional ASCII ladder.
- **`export_cxt_documentation`**: Generates full Markdown engineering documentation for a `.cxp` or `.cxt` project.
- **`create_cxt_project`**: Writes a native Omron `CXProgVer:="1.5"` `.cxt` file by default (`cxt_format="omron_cxt"`, directly openable in CX-Programmer, or `"simplified"`) alongside companion clipboard-ready `.tsv` (symbols) and `_mnemonics.txt` files (with path-traversal protection).
- **`build_verified_cxt`**: Fast **1-shot** builder that validates symbols + mnemonics + `cp1e_simple` contact/safety rules, simulates full cycle + optional mid-cycle `PB_RST` recovery, and atomically writes the verified native `.cxt` only when clean.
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

### 6. Real-Time Study Buddy, CP1E Exam Linter & Virtual Simulator (`v0.3.x`)
- **`check_cp1e_exam_rules`**: Validates `.cxp`/`.cxt` or mnemonics against CP1E-N40/E40 lab rules (`cp1e_strict`, `cp1e_simple`, `cp1e_work_bits`, or `open`) plus double-acting solenoid safety, `SET`/`RSET` reset pairing, single-acting hold checks, and `simplicity` contact counts (supports `rig_preset` and custom `io_map` overrides).
- **`simulate_pneumatic_ladder`**: Runs an offline Omron scan-cycle engine against virtual CP1E cylinders (`A–C` in legacy exam presets or all 5 cylinders `A–E` in `cp1e_full_panel`), reeds, `LR`/`LG` lamps, `TIM`/`CNT`, detecting runtime solenoid collisions, spring chatter, sequence stalls, and custom `io_map` patchboard wiring.
- **`start_study_buddy` / `get_study_buddy_status` / `stop_study_buddy`**: Watches your active `.cxp`/`.cxt` read-only on every `Ctrl+S` save (plus optional `Ctrl+C` mnemonic clipboard monitoring), diffs changed rungs, surfaces Socratic coaching nudges with 3-tier locked hints, and pushes live updates to the floating Study Buddy HUD (`http://127.0.0.1`). Supports `exam_preset="simple"`, `rig_preset`, and `io_map` overrides.

### 7. MCP Resources & Prompts
- `cxp://reference/memory-areas` — Omron memory areas & `P_*` system flags reference.
- `cxp://reference/instructions` — Ladder mnemonic instruction reference.
- `cxp://study/live-status` — Live JSON snapshot of the active Real-Time Study Buddy session.
- `review_plc_program` — Guided audit prompt for reviewing a `.cxp` or `.cxt` project.
- `plc_buddy` / `plc_solve` / `plc_simplify` / `plc_audit` / `plc_io` / `plc_practice` — Cross-client MCP prompts mirroring all 6 `/plc-*` slash workflows (for Claude Code, Cursor, Claude Desktop, and `uvx`).

---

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

## Unified `/plc-*` Slash Skills & Global Antigravity Plugin

All 6 **`/plc-*`** commands live in `.agents/skills/` and can also be installed globally as the **`cx-programmer`** Antigravity plugin so typing `/plc` works in **any** project folder:

```powershell
# Windows (standalone plugin install or alongside setup):
.\scripts\setup.ps1 -InstallPlugin
# or directly:
uv run python scripts/install_plugin.py
```
```bash
# macOS / Linux:
./scripts/setup.sh --install-plugin
```

- **`/plc-buddy`**: Launches Study Buddy HUD in Simple Mode (`exam_preset="simple"`) with auto-detected `.cxp`/`.cxt` pinout or `bench_io.json`.
- **`/plc-solve`**: Converts whiteboard photos, timing diagrams, FSMs, or sequences into validated Simple Mode native `CXProgVer:="1.5"` `.cxt` files with teaching explanations.
- **`/plc-simplify`**: Refactors over-interlocked ladders into minimal `<= 4` contacts/rung Simple Mode with Before/After metrics and simulation equivalence proof.
- **`/plc-audit`**: Runs full safety, CP1E rule, contact-simplicity, and virtual pneumatic rig simulation audits on `.cxp`/`.cxt` files.
- **`/plc-io`**: Configures custom CP1E trainer wiring (`bench_io.json` + `io_map`) and safely remaps `.cxt` files between benches via a 2-pass remapper script.
- **`/plc-practice`**: Generates CP1E timing diagrams, Mermaid FSMs, bug-hunt `.cxt` drills, 3-tier hints, and automated grading.
