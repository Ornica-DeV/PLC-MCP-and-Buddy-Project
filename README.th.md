# CX-Programmer MCP Server & Real-Time Study Buddy (`v0.3.6`) — คู่มือภาษาไทย

[![Cross-Platform MCP & Study Buddy CI](https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project/actions/workflows/ci.yml/badge.svg)](https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project/actions)

**ภาษา / Language:** [English](README.md) | **ภาษาไทย (Thai)**

**MCP Server แบบออฟไลน์** และ **Real-Time Socratic Study Buddy** สำหรับ **Omron CX-Programmer** (ตระกูล CJ / CS / CP) พัฒนาด้วย Python และ Official `mcp` SDK (`MCPServer`) รันได้แบบ Native บน **Windows, macOS และ Linux** และใช้งานได้กับ AI Client ยอดนิยมครบทั้ง **Antigravity, Claude Desktop, Claude Code, Cursor, VS Code / GitHub Copilot, Windsurf และ OpenAI Codex CLI** ช่วยให้ AI **เปิดอ่านไฟล์ `.cxp` แบบไบนารีได้โดยตรง** (ผ่าน PKWARE DCL decompressor ใน Python) รวมถึงไฟล์ `.cxt`, วิเคราะห์และตรวจสอบ Ladder Mnemonics, ตรวจ Symbol Table และหน่วยความจำซ้ำซ้อน (Memory Overlaps), สร้างเอกสาร Markdown, เจนโค้ดพร้อมวาง (Copy-Paste) ทั้ง Ladder และ IEC 61131-3 Structured Text Function Block, ตรวจกฎห้องแล็บ CP1E, และจำลองชุดกระบอกลมเสมือน (Virtual Pneumatic Rig Simulator) พร้อมหน้าต่าง Live Study Buddy HUD

> **คู่มือฉบับเต็ม:** ดูได้ที่ **[docs/USER_GUIDE.th.md](docs/USER_GUIDE.th.md)** (ภาษาไทย) หรือ **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)** (English) สำหรับรายละเอียด Study Buddy, ขา Pinout ของ CP1E และคำอธิบายครบทั้ง 24 Tools + 7 Prompts

---

## ตารางรองรับระบบปฏิบัติการและ AI Client

| ความสามารถ | Windows 10/11 | macOS (Intel/Apple Silicon) | Linux (x86_64/arm64) |
|---|---|---|---|
| **MCP `stdio` Server (`24 tools`, `3 resources`, `7 prompts`)** | รองรับเต็มรูปแบบ | รองรับเต็มรูปแบบ | รองรับเต็มรูปแบบ |
| **เปิดไฟล์ `.cxp` (PKWARE DCL) และตรวจ `.cxt` (23 Offline Tools)** | รองรับเต็มรูปแบบ | รองรับเต็มรูปแบบ | รองรับเต็มรูปแบบ |
| **CP1E Exam Linter & Virtual Pneumatic Simulator** | รองรับเต็มรูปแบบ | รองรับเต็มรูปแบบ | รองรับเต็มรูปแบบ |
| **Real-Time Study Buddy HUD & ตัวจับเซฟ `Ctrl+S`** | รองรับเต็มรูปแบบ | รองรับเต็มรูปแบบ | รองรับเต็มรูปแบบ |
| **ตัวจับ Clipboard (`Ctrl+C` / `Cmd+C`)** | Win32 API (`ctypes`) | `pbpaste` | `wl-paste` / `xclip` / `xsel` *(ถ้าติดตั้งไว้)* |
| **เปิดโปรแกรม `CX-P.exe` (`open_in_cx_programmer`)** | รองรับ *(ต้องมี CX-One)* | แจ้งเตือนว่าใช้ได้เฉพาะ Windows *(หรือตั้งค่า `CX_PROGRAMMER_EXE`)* | แจ้งเตือนว่าใช้ได้เฉพาะ Windows *(หรือตั้งค่า `CX_PROGRAMMER_EXE`)* |

ทดสอบอัตโนมัติบน GitHub Actions ครบทั้ง `windows-latest`, `macos-latest` และ `ubuntu-latest` (Python `3.10`, `3.12`, `3.13`) ทั้งชุดเทสต์ `pytest` และ `stdio` JSON-RPC handshake จริง (`scripts/verify_stdio_mcp.py`)

---

## ขั้นตอนการติดตั้ง (รองรับทุก OS และ AI Client หลัก)

### สิ่งที่ต้องมีก่อนติดตั้ง
- **Python 3.10+** และ **`uv`**
  - **Windows (PowerShell):**
    ```powershell
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    ```
  - **macOS / Linux (`bash`/`zsh`):**
    ```bash
    curl -LsSf https://astral.sh/uv/install.sh | sh
    ```
- **Git** (`git --version`)
- **Omron CX-Programmer (`CX-P.exe`)** *(ไม่บังคับ — Tool ออฟไลน์ทั้ง 23 ตัว, Simulator และ Study Buddy HUD ทำงานได้แม้เครื่องไม่ได้ลง CX-Programmer)*

---

### วิธีที่ 1 — เร็วที่สุด: สคริปต์ติดตั้งคำสั่งเดียว (Windows / macOS / Linux)

#### สำหรับ Windows (PowerShell)
```powershell
git clone https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project.git
cd PLC-MCP-and-Buddy-Project
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

ถ้าอยากให้สคริปต์เขียน Config เข้า AI Client ให้อัตโนมัติ (มีสำรองไฟล์เดิมเป็น `.bak` ให้ก่อน) ใส่ `-AutoConfigure`:
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1 -AutoConfigure antigravity
# ตัวเลือกที่รองรับ: antigravity | claude | cursor | vscode | windsurf
```

#### สำหรับ macOS / Linux (`bash` / `zsh`)
```bash
git clone https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project.git
cd PLC-MCP-and-Buddy-Project
chmod +x ./scripts/setup.sh
./scripts/setup.sh
```

แบบเขียน Config อัตโนมัติ (สำรองไฟล์ `.bak` ให้ก่อนเช่นกัน):
```bash
./scripts/setup.sh --auto-configure cursor
# ตัวเลือกที่รองรับ: antigravity | claude | cursor | vscode | windsurf
```

สคริปต์ทั้งสองฝั่งจะลง Dependencies, ทดสอบ `stdio` MCP จริง (`scripts/verify_stdio_mcp.py`), รัน `pytest` และพิมพ์ JSON/CLI สำหรับนำไปวางให้ตรงโฟลเดอร์เครื่องเราเลย

---

### วิธีที่ 2 — ลองใช้ทันทีแบบไม่ต้อง Clone ผ่าน `uvx`

> **หมายเหตุ:** การรัน `uvx --from git+https://...` โดยตรงใช้งานได้ทันทีเมื่อ Repository เป็น **Public** (หรือเมื่อเครื่องตั้งค่า Git Credentials ของ Collaborator ไว้แล้วสำหรับ Private Repo)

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
- **เปิด Study Buddy HUD แบบแยกเดี่ยว (`uvx`):**
  ```bash
  uvx --from git+https://github.com/Ornica-DeV/PLC-MCP-and-Buddy-Project.git cx-programmer-buddy "/path/to/your_project.cxp" --exam freeform
  ```

> **การอัปเดตเวอร์ชันใหม่ (`v0.3.5+`):**
> - **แบบ Clone โฟลเดอร์ (วิธีที่ 1 / วิธีที่ 3):** รัน `git pull` และ `uv sync` (จะได้ทั้ง MCP เวอร์ชันล่าสุดและ `.agents/skills/` / `AGENTS.md` ใหม่ครบชุด) จากนั้นกด **Refresh** หรือรีสตาร์ตโปรแกรม AI Client
> - **แบบ `uvx` ไม่ต้อง Clone (วิธีที่ 2):** ปกติ `uvx` จะแคชโค้ดไว้ในเครื่อง ทำให้ไม่อัปเดตอัตโนมัติ หากต้องการให้ดึงโค้ดล่าสุดจาก GitHub ทุกครั้งที่รีสตาร์ต/Refresh MCP Server ให้เติม `"--refresh"` หน้า `"--from"` ใน `args` ของ JSON (`["--refresh", "--from", "git+https://...", "cx-programmer-mcp"]`) หรือสั่งล้างแคชด้วย `uv cache clean cx-programmer-mcp` *(หมายเหตุ: `uvx` อัปเดตเฉพาะตัว Python MCP Server ไม่รวมไฟล์ `.agents/skills/` ใน Workspace)*

---

### วิธีที่ 3 — ตั้งค่าแบบ Manual (ครบทั้ง 7 AI / MCP Clients)

เปลี่ยน `<REPO_PATH>` เป็น Path โฟลเดอร์ที่ Clone ไว้โดยใช้เครื่องหมาย `/` (เช่น `C:/Users/you/PLC-MCP-and-Buddy-Project` บน Windows หรือ `/Users/you/PLC-MCP-and-Buddy-Project` / `/home/you/PLC-MCP-and-Buddy-Project` บน macOS/Linux)

#### A. Antigravity, Claude Desktop, Cursor และ Windsurf (`mcpServers` JSON)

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

> บน Windows ที่มี CX-Programmer สามารถเพิ่ม `"env": { "CX_PROGRAMMER_EXE": "C:\\Program Files (x86)\\OMRON\\CX-One\\CX-Programmer\\CX-P.exe" }` ได้

นำบล็อกด้านบนไปวางในไฟล์ Config ตามโปรแกรมที่ใช้:

| โปรแกรม (Client) | Windows | macOS | Linux | วิธีรีโหลด |
|---|---|---|---|---|
| **Antigravity** | `%USERPROFILE%\.gemini\config\mcp_config.json` | `~/.gemini/config/mcp_config.json` | `~/.gemini/config/mcp_config.json` | เปิด **Additional Options (`...`) > MCP Servers** → Refresh |
| **Claude Desktop** | `%APPDATA%\Claude\claude_desktop_config.json` | `~/Library/Application Support/Claude/claude_desktop_config.json` | `~/.config/Claude/claude_desktop_config.json` | ปิดแล้วเปิด Claude Desktop ใหม่ (ขึ้น `24 tools`) |
| **Cursor** | `%USERPROFILE%\.cursor\mcp.json` | `~/.cursor/mcp.json` | `~/.cursor/mcp.json` | เปิด **Cursor Settings > MCP** → Refresh |
| **Windsurf** | `%USERPROFILE%\.codeium\windsurf\mcp_config.json` | `~/.codeium/windsurf/mcp_config.json` | `~/.codeium/windsurf/mcp_config.json` | เปิดแถบ MCP → Refresh |

#### B. VS Code / GitHub Copilot (`servers` Schema)

VS Code ใช้คีย์ `"servers"` (ไม่ใช่ `"mcpServers"`) และต้องระบุ `"type": "stdio"` นำไปวางใน `.vscode/mcp.json` ของโปรเจกต์ หรือ User `mcp.json` (`%APPDATA%\Code\User\mcp.json` บน Windows, `~/Library/Application Support/Code/User/mcp.json` บน macOS, `~/.config/Code/User/mcp.json` บน Linux):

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
หรือเพิ่มลงใน `~/.codex/config.toml` (`%USERPROFILE%\.codex\config.toml` บน Windows):
```toml
[mcp_servers.cx-programmer]
command = "uv"
args = ["--directory", "<REPO_PATH>", "run", "cx-programmer-mcp"]
```

---

## วิธีเปิดไฟล์ `.cxt` ที่ AI สร้างให้ เพื่อดู Ladder Diagram ใน CX-Programmer

เวลา AI สร้างไฟล์ `.cxt` ให้ (`create_cxt_project` หรือไฟล์เฉลยโจทย์ CP1E) พอเปิดใน Omron **CX-Programmer** ครั้งแรก หน้าจอตรงกลางจะยังเป็นสีเทาว่างๆ — **ไม่เสียและไฟล์ไม่ได้ว่าง** แค่ต้องเข้าไปกดเปิด `Section1` ทางฝั่งซ้ายตาม 4 ขั้นตอนนี้:

1. **เปิดไฟล์ `.cxt` ใน CX-Programmer**
   - กด **`Ctrl+O`** (หรือ **`File > Open`**)
   - มุมขวาล่างของหน้าต่างเลือกไฟล์ **สำคัญมาก:** เปลี่ยนตัวกรองนามสกุลไฟล์จาก **`CX-Programmer Files (*.cxp)`** เป็น **`CX-Programmer Text Files (*.cxt)`** (ไม่งั้นจะมองไม่เห็นไฟล์ `.cxt`) แล้วเลือกเปิดไฟล์ของเรา
   - *(หรือพิมพ์บอก AI ว่า "เปิดใน CX-Programmer ให้หน่อย" AI จะเรียก `open_in_cx_programmer` เปิดขึ้นมาให้เลย)*

2. **ขยายเมนู `Programs > Section1` ทางซ้าย แล้วกด `Open`**
   - เวลาเปิด `.cxt` ตัว CX-Programmer จะโหลดโครงสร้างเข้าหน้าต่าง **Project Workspace** ด้านซ้ายก่อน แต่ยังไม่กางหน้า Ladder Diagram ขึ้นมาอัตโนมัติ
   - ให้คลิกเครื่องหมาย `+` ขยายตามลำดับนี้:
     ```text
     Project Workspace (แถบด้านซ้าย)
     └── NewPLC1 [CP1E]            ← กด (+) เพื่อขยาย
         ├── Symbols               ← I/O comments และ Global Symbols
         ├── IO Table and Unit Setup
         └── Programs              ← กด (+) เพื่อขยาย
             └── NewProgram1       ← กด (+) เพื่อขยาย
                 └── Section1      ← คลิกขวา → เลือก "Open" (หรือดับเบิลคลิก)
     ```
   - *ทริค:* ถ้าไม่เห็นแถบ Project Workspace ด้านซ้าย ให้กด **`Alt+1`** (หรือเมนู **`View > Windows > Workspace`**)

3. **เช็กหน้า Ladder Diagram และ I/O Comments**
   - พอเปิด `Section1` แล้ว จะเห็นวงจร Ladder Diagram เต็มรูปแบบทันที
   - สลับดูระหว่าง **Ladder Diagram** กับ **Mnemonic View** ได้ตลอดด้วยเมนู **`View > Show Mnemonics`** (`Alt+M`)
   - ถ้ายังไม่เห็นป้ายชื่อขา (`PB_START`, `SOL3`, `REED5` ฯลฯ) บน Contact/Coil ให้เปิด **`View > Show Comments`**

4. **เซฟเป็น `.cxp`, Compile และลองรันใน CX-Simulator**
   - แนะนำกด **`File > Save As`** แล้วบันทึกเป็นไฟล์ **`.cxp`** ปกติ เพื่อความสะดวกในการแก้ไขต่อและให้ Study Buddy จับการกด **`Ctrl+S`** ได้ทันที
   - กด **`Ctrl+F7`** (**`Program > Compile`**) เพื่อตรวจว่า `0 errors`
   - กด **`Ctrl+Shift+W`** เพื่อเปิด **CX-Simulator** ทดสอบลำดับการทำงานก่อนลงเครื่องจริง

---

### เปิด Study Buddy HUD แบบเดี่ยว (ไม่ต้องผ่าน AI Chat ก็ใช้ได้)

รันคู่กับหน้าต่าง CX-Programmer จาก Terminal ในโฟลเดอร์โปรเจกต์:

```powershell
# Windows (เปิดจับทั้ง Ctrl+S และ Ctrl+C ใน Mnemonic View):
uv run cx-programmer-buddy "C:\path\to\your_project.cxp" --exam freeform --clipboard
```
```bash
# macOS / Linux:
uv run cx-programmer-buddy "/path/to/your_project.cxp" --exam freeform
```

1. จัดหน้าต่าง **CX-Programmer** ไว้ซ้าย (`Win + Left`) และหน้าต่างเบราว์เซอร์ **Study Buddy HUD** ไว้ขวา (`Win + Right`)
2. เขียนหรือแก้ Rung เสร็จแล้วกด **`Ctrl+S`** (ระบบอ่านไฟล์แบบ Read-Only และอัปเดตหน้า HUD ภายใน ~0.35 วินาทีผ่าน SSE)
3. *(ตัวเลือกเสริม)* กด **`Ctrl+C`** ก๊อปปี้ Rung จาก **Mnemonic View** ตอนเปิด Clipboard Watch เพื่อเช็กโค้ดก่อนเซฟ
4. กด **Play** บน **Virtual CP1E Rig** เพื่อดูการทำงานของกระบอกลม `A`, `B`, `C`, หลอดไฟ, Timer, Counter และกดดู **`Hint 1 / 2 / 3`** ทีละขั้นเฉพาะตอนติดจริง

---

### โหมดการฝึกและชุดฮาร์ดแวร์ CP1E-N40 / CP1E-E40

ค่าเริ่มต้นใน [AGENTS.md](AGENTS.md) ส่วนที่ 3 ตั้งค่าให้ตรงกับ **ชุดฝึกนิวแมติกส์ Omron CP1E-N40 / CP1E-E40** (`0.00–0.11`, `1.00–1.11`, `100.00–100.07`, `101.00–101.07`) เพื่อใช้ฝึกหรือสอบ:
- **`freeform`** *(ค่าเริ่มต้น)* / **`problem_x`**: โหมดเข้มงวด (`cp1e_strict` — ห้ามใช้ Internal Memory Bit; ใช้ได้เฉพาะ `NO`/`NC`/`OUT`/`TIM`/`CNT`)
- **`simple`**: โหมดเรียบง่าย (`cp1e_simple` — เน้นใช้น้อย Contact `NO`/`NC` โดยอนุญาต `SET`/`RSET`, `OUT`, `TIM` และ `CNT` ส่วนคำสั่ง/ฟังก์ชันอื่นห้ามใช้; ใช้เฉพาะขา Physical I/O + `TIM`/`CNT` เป็นค่าเริ่มต้น และลดแจ้งเตือน Interlock ที่ซ้ำซ้อนพร้อมแนะนำวิธีลด Contact เมื่อ Rung มีเกิน 4 จุด)
- **`problem_m1`**: โหมดต่อ Cascade (`cp1e_work_bits` — อนุญาตใช้เฉพาะ `W0.00–W0.07`)
- **`full_panel`**: โหมดแผงฝึก 5 กระบอกลมเต็มรูปแบบ (`cp1e_full_panel` — จำลองครบทั้ง 17 Input, 10 Output และกระบอก `A–E`)
- **`open`**: โหมดทั่วไปสำหรับ **CJ / CS / CP** (เช็กความปลอดภัยนิวแมติกส์และ Logic หลัก; ไม่จำกัดการใช้ Internal Memory หรือคำสั่งขั้นสูง) แค่บอก AI ว่า *"ใช้ open mode"* หรือเลือก **`Open Mode`** ใน HUD

#### ตารางขา I/O แผงฝึก 5 กระบอกลม CP1E (`cp1e_full_panel`)

- **ช่วง Channel บนบอร์ด:** **Input** `0.00–0.11`, `1.00–1.11` (24 จุด) · **Output** `100.00–100.07`, `101.00–101.07` (16 จุด)
- **หลักการเลข Reed Switch:** **เลขคี่ = ยืดสุด (Ext)**, **เลขคู่ = หดสุด (Ret)**

| อุปกรณ์บนแผง | ชนิด | Input Channel (`cp1e_full_panel`) | Output Channel (`cp1e_full_panel`) | โหมดโจทย์เดิม (`problem_x` / `problem_m1`) |
|---|---|---|---|---|
| **Start / Reset (`SW4`, `SW5`)** | ปุ่มเขียว NO กดติดปล่อยดับ | `0.00` = `SW4` (`PB_START`)<br>`0.01` = `SW5` (`PB_RST`) | — | เหมือนเดิม (`0.00`, `0.01`) |
| **Cyl 1 (4/2 Spring)** | Single-Acting | `0.02` = `REED1` (Ext)<br>`0.03` = `REED2` (Ret) | `100.00` = `SOL1` (ต้องเลี้ยงค้างไว้ให้ยืด) | `cp1e_ab_da_c_sa`: Cyl C (`100.00` / `0.02`, `0.03`) |
| **Cyl 2 (4/2 Spring)** | Single-Acting | `0.04` = `REED3` (Ext)<br>`0.05` = `REED4` (Ret) | `100.01` = `SOL2` (ต้องเลี้ยงค้างไว้ให้ยืด) | Linter ตรวจ `SOL2` (`100.01`) / `REED3` (`0.04`) |
| **Cyl 3 (5/2 Bistable)** | Double-Acting | `0.06` = `REED5` (Ext)<br>`0.07` = `REED6` (Ret) | `100.02` = `SOL3` (+)<br>`100.03` = `SOL4` (-) | ทั้ง 2 โหมด: Cyl A (`100.03`, `100.04` / `0.05`, `0.06`) |
| **Cyl 4 (5/2 Bistable)** | Double-Acting | `0.08` = `REED7` (Ext)<br>`0.09` = `REED8` (Ret) | `100.04` = `SOL5` (+)<br>`100.05` = `SOL6` (-) | ทั้ง 2 โหมด: Cyl B (`100.05`, `100.06` / `0.07`, `0.08`) |
| **Cyl 5 (5/2 Bistable)** | Double-Acting | `0.10` = `REED9` (Ext)<br>`0.11` = `REED10` (Ret) | `100.06` = `SOL7` (+)<br>`100.07` = `SOL8` (-) | `cp1e_abc_da`: Cyl C (`101.00`, `101.01` / `0.09`, `0.10`) |
| **E-Stop และสวิตช์เสริม** | `EMG`, `SW1` (แดง), `SW2`/`SW3` (บิด), `SW6` (เขียว) | `1.00`=`EMG`, `1.01`=`SW1`, `1.02`=`SW2`, `1.03`=`SW3`, `1.04`=`SW6` | — | ใช้เสริมตามต้องการ |
| **หลอดไฟ (`LAMP1`, `LAMP2`)** | เขียว / แดง | — | `101.00` = `LAMP1` (`LG` เขียว)<br>`101.01` = `LAMP2` (`LR` แดง) | ทั้ง 2 โหมด: `LG`=`101.02`, `LR`=`101.03` |

> **ต่อสายจัมเปอร์บนแผงฝึกไม่ตรงค่าเริ่มต้น (`io_map`)?** ส่ง `io_map` (dict, JSON string หรือไฟล์ `bench_io.json`) ให้ `check_cp1e_exam_rules`, `simulate_pneumatic_ladder`, `start_study_buddy` หรือ `--io-map` ใน `cx-programmer-buddy` CLI ได้เลย หรือในแชต AI แค่เรียก `/plc-io` หรือพิมพ์บอก: *"ใช้ LG = 101.01, LR = 101.02, SOL2 = 101.00, SOL3 = 100.00, SOL4 = 100.04"* — Skill **`plc-io`** จะช่วยจำค่าใน `bench_io.json`, จำลองตามสายจริง และแปลงไฟล์ `.cxt` ข้ามเครื่องให้โดยอัตโนมัติครับ

---

### การตรวจสอบระบบ (Live `stdio` Proof) และแก้ปัญหาเบื้องต้น

```bash
# 1. รันชุดเทสต์ทั้งหมด (Unit + Cross-Platform + Live stdio MCP)
uv run pytest -v

# 2. รันสคริปต์พิสูจน์การเชื่อมต่อ MCP ผ่าน stdio JSON-RPC จริง
uv run python scripts/verify_stdio_mcp.py

# 3. เช็กจำนวน Tool / Resource / Prompt ที่ลงทะเบียนใน Server
uv run python -c "import asyncio; from cx_programmer_mcp.server import mcp; tools = asyncio.run(mcp.list_tools()); res = asyncio.run(mcp.list_resources()); prm = asyncio.run(mcp.list_prompts()); print(f'{mcp.name}: {len(tools)} tools, {len(res)} resources, {len(prm)} prompts')"
```

- **`'uv' is not recognized` / `uv: command not found`**: รันคำสั่งติดตั้ง `uv` จากหัวข้อ Prerequisites แล้วปิด-เปิด Terminal ใหม่
- **`failed to remove file ... cx-programmer-mcp.exe` (`os error 32` บน Windows)**: โปรแกรม AI (เช่น Antigravity / Claude Desktop / Cursor) กำลังรัน `cx-programmer-mcp.exe` ค้างอยู่ในเบื้องหลัง ให้ใส่ `--no-sync` ตอนเทสต์ (`uv run --no-sync pytest -v` และ `uv run --no-sync python scripts/verify_stdio_mcp.py`) หรือปิด/Refresh ตัว MCP Server ชั่วคราว (`Stop-Process -Name "cx-programmer-mcp" -Force`) ก่อนรัน `uv sync --extra dev` แล้วค่อยเปิดใหม่
- **`setup.ps1 cannot be loaded because running scripts is disabled`**: รันด้วย `powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1`
- **`Permission denied` ตอนรัน `./scripts/setup.sh` (macOS/Linux)**: รัน `chmod +x ./scripts/setup.sh` ก่อน
- **ไม่มี `wl-paste` / `xclip` บน Linux**: การจับ `Ctrl+S` และ Study Buddy HUD ยังใช้ได้ปกติ ถ้าอยากใช้จับ `Ctrl+C` ด้วยให้ลงแพ็กเกจ `wl-clipboard` (Wayland) หรือ `xclip` (X11)
- **`CX-P.exe not found`**: ตั้งค่า `CX_PROGRAMMER_EXE` ในบล็อก `env` ของ MCP JSON (เฉพาะ Windows; Tool ออฟไลน์อื่นอีก 23 ตัวใช้ได้ทุก OS)
- **ย้ำเรื่องความปลอดภัย:** การตรวจแบบออฟไลน์และ Simulator จำลอง ไม่สามารถใช้แทนการ Compile (`Ctrl+F7`), การทดสอบใน **CX-Simulator** หรือวงจร **E-Stop / Safety Relay แบบฮาร์ดแวร์** บนเครื่องจักรจริงได้

---

## สรุปความสามารถทั้งหมด (Features Overview)

### 1. เครื่องมือจัดการไฟล์โปรเจกต์ `.cxp` และ `.cxt`
- **`unpack_cxp_to_cxt`**: แตกไฟล์ `.cxp` ไบนารีของ Omron (PKWARE DCL) ออกเป็นโค้ด `.cxt` (`CXProgVer:="1.5"`) โดยไม่ต้องเปิด CX-Programmer
- **`inspect_cxt_project`**: เปิดตรวจได้ทั้ง **`.cxp` และ `.cxt`** โดยตรง — ดึงรุ่น PLC, CPU, Network, เวอร์ชัน CX-P, Program/Section, Symbols & I/O Comments, Multi-word Overlaps, ST Lint, Duplicate Coils, Unbreakable Latches, Scan-Order Deadlocks, Symbol ที่ไม่ถูกใช้ และ Address ที่ยังไม่มี Comment
- **`search_cxt_file`**: ค้นหาชื่อ Symbol, I/O Comment, Rung Comment, คำสั่ง, Operand และโค้ด ST ในไฟล์ `.cxp`/`.cxt`
- **`extract_cxt_section`**: ดึงเฉพาะ Section จาก `.cxp`/`.cxt` ออกมาเป็น Mnemonics พร้อมวาง (หรือ ST) และ ASCII Ladder Diagram
- **`export_cxt_documentation`**: สร้างเอกสารสรุปโปรเจกต์แบบ Markdown (พร้อมตาราง I/O และผล Audit)
- **`create_cxt_project`**: สร้างไฟล์ `.cxt` แบบ Omron แท้ (`CXProgVer:="1.5"` เป็นค่าเริ่มต้นผ่าน `cxt_format="omron_cxt"` เพื่อเปิดใน CX-Programmer ได้ตรงๆ หรือเลือก `"simplified"`) พร้อมไฟล์เสริม `.tsv` (Symbol Table) และ `_mnemonics.txt` (มีระบบป้องกัน Path Traversal)
- **`build_verified_cxt`**: คำสั่ง **1-Shot** แบบครบวงจร — ตรวจ Symbol + Mnemonics + กฎ `cp1e_simple`, จำลองการทำงานครบวงรอบ + ทดสอบ Mid-cycle `PB_RST` แล้วเขียนไฟล์ `.cxt` แท้แบบ Atomic เฉพาะตอนผ่านทุกเกณฑ์
- **`open_in_cx_programmer`**: เปิดไฟล์ `.cxp` หรือ `.cxt` ด้วย `CX-P.exe` บน Windows

### 2. ตรวจสอบ Omron Address และหน่วยความจำซ้ำซ้อน
- **`parse_omron_addresses`**: ตรวจและจัดรูป Omron Address (`CIO`/`0.00`, `W`, `H`, `A`, `D`, `E0_100`, `T`/`C` ทั้งแบบ 3 และ 4 หลัก, `IR`/`DR` เช่น `,IR0+`, `DR0,IR0`), System Flags `P_*` และค่าคงที่ (`#BCD`, `&UINT`, `+INT`, `REAL`)
- **`check_address_overlaps`**: จับ Address ชนกัน, Bit ชน Word (เช่น `W0` กับ `W0.05`) และ Word กว้างของ `DINT`/`REAL`/`LREAL` (เช่น `D100` ทับ `D101`)

### 3. วิเคราะห์และสร้าง Ladder Mnemonic
- **`parse_and_validate_mnemonics`**: รองรับทั้ง Mnemonics จาก Clipboard และ Format ภายในของ `.cxp` (`LDNOT`, `ANDNOT`, `ORNOT`, `ORLD`, `ANDLD`, `LD >=`, `AND <=`, `LD UP`, `MOV(021)`, `END(001)`) พร้อมเช็ก Syntax, จำนวน Operand, ช่วง Address, `TIM` vs `TIMX` (BCD/Binary), คู่ `IL`/`ILC` และ `JMP`/`JME`, **Duplicate Coils**, **ใช้ `OUT` ปนกับ `SET`/`RSET`**, **Self-latch ที่ตัดวงจรไม่ได้**, และ **Scan-order Deadlock**
- **`render_ladder_diagram`**: แปลงโค้ด Mnemonics เป็นภาพ ASCII Ladder Diagram อ่านง่าย
- **`format_mnemonics_for_cxp`**: จัดรูปแบบคั่นด้วย Tab พร้อม **`Ctrl+V`** วางใส่ **Mnemonic View** ของ CX-Programmer ได้เลย
- **`generate_ladder_pattern`**: เจนรูปแบบวงจรมาตรฐาน (`start_stop_latch`, `motor_starter`, `on_delay_timer`, `off_delay_timer`, `counter`, `one_shot_toggle`, `analog_alarm`, `scaling`)

### 4. Symbol Table & Cross-Reference
- **`parse_and_validate_symbols`**: ตรวจตาราง TSV (ก๊อปตรงจาก Symbol Table ของ CX-P) หรือ CSV หา Error ชื่อตัวแปร, Address ผิด, I/O Comment ซ้ำ และ Memory Overlap
- **`generate_symbol_table`**: ส่งออก TSV/CSV พร้อมวางเข้า **Symbol Table (`Ctrl+V`)**
- **`cross_reference_mnemonics`**: ทำ Cross-Reference อ่าน/เขียนทุกตัวแปร ฟ้อง **Duplicate Coils**, **Unused Symbols** และ **Undocumented Addresses**

### 5. Structured Text (ST) & Function Blocks
- **`generate_st_function_block`**: สร้าง Function Block มาตรฐาน (`analog_scale`, `motor_control`, `debounce`, `alarm_hysteresis`, `moving_average`)
- **`lint_structured_text`**: ตรวจ Syntax IEC 61131-3 ST สำหรับ CX-Programmer (เช็ก `;`, `=` vs `:=`, `==`/`!=`, คอมเมนต์ `//`, คอมเมนต์ `(*` ไม่ปิด, `THEN`/`DO`, และการจับคู่ `IF`/`FOR`/`WHILE`/`CASE`)

### 6. Real-Time Study Buddy, CP1E Exam Linter & Virtual Simulator (`v0.3.x`)
- **`check_cp1e_exam_rules`**: ตรวจกฎห้องแล็บ CP1E-N40/E40 (`cp1e_strict`, `cp1e_simple`, `cp1e_work_bits` หรือ `open`) พร้อมตรวจความปลอดภัย Double-Acting, การจับคู่ `SET`/`RSET`, การค้างสัญญาณ Single-Acting และสถิติความกระชับของ Contact `simplicity` (รองรับ `rig_preset` และ `io_map` กำหนดขาเอง)
- **`simulate_pneumatic_ladder`**: รันสแกนไซเคิลจำลองกับกระบอกลม (`A–C` ในโหมดสอบ หรือครบ `A–E` ใน `cp1e_full_panel`), Reed Switch, หลอด `LR`/`LG`, `TIM`/`CNT` จับอาการ **Solenoid Collision**, **Spring Chatter**, **Sequence Stall** และรองรับการต่อสายแบบ `io_map`
- **`start_study_buddy` / `get_study_buddy_status` / `stop_study_buddy`**: เฝ้าดูไฟล์ `.cxp`/`.cxt` แบบ Read-Only ทุกครั้งที่กด `Ctrl+S` (และ optional `Ctrl+C`), เทียบความเปลี่ยนแปลงราย Rung, ให้คำแนะนำแบบ Socratic (ล็อก Hint 3 ระดับ) และส่งผลเข้า Live Study Buddy HUD (รองรับ `exam_preset="simple"`, `rig_preset` และ `io_map`)

### 7. MCP Resources & Prompts
- `cxp://reference/memory-areas` — ตารางอ้างอิงหน่วยความจำ Omron และ `P_*` Flags
- `cxp://reference/instructions` — รายการคำสั่ง Ladder Mnemonic ที่รองรับ
- `cxp://study/live-status` — JSON สถานะสดของ Study Buddy Session ปัจจุบัน
- `review_plc_program` — Prompt แนะนำการตรวจสอบโปรเจกต์ `.cxp` / `.cxt` อย่างเป็นระบบ
- `plc_buddy` / `plc_solve` / `plc_simplify` / `plc_audit` / `plc_io` / `plc_practice` — MCP Prompts ครบทั้ง 6 เวิร์กโฟลว์ `/plc-*` สำหรับใช้ข้าม AI Client (Claude Code, Cursor, Claude Desktop และ `uvx`)

---

## ทริคการทำงานร่วมกับไฟล์ `.cxp` เดิม

1. **ตรวจไฟล์ `.cxp` ได้โดยตรง**: ชี้ `inspect_cxt_project`, `search_cxt_file`, `extract_cxt_section`, `export_cxt_documentation` หรือ `unpack_cxp_to_cxt` ไปที่ไฟล์ `.cxp` ได้เลย ไม่ต้อง Export เอง
2. **สร้างและตรวจก่อนนำเข้า**: ผ่าน Gate ตรวจสอบ Mnemonics / Symbols / Exam Rules ใน MCP ให้เรียบร้อย
3. **นำกลับเข้า CX-Programmer**: วาง TSV ลงใน **Symbol Table (`Ctrl+V`)** และวาง Mnemonics ลงใน **Mnemonic View (`Ctrl+V`)** แล้ว Compile (`Ctrl+F7`) + ลองใน **CX-Simulator** (`Ctrl+Shift+W`) ก่อนดาวน์โหลดลง PLC จริง

## Workspace Subagents (`.agents/agents/`)

| Subagent | บทบาทหน้าที่ | สิทธิ์การใช้งาน |
|---|---|---|
| `plc-safety-auditor` | ตรวจความปลอดภัยและ Logic ของ `.cxp`/`.cxt` และ Mnemonics แบบ Read-Only | Read-only + MCP |
| `plc-ladder-architect` | ออกแบบวงจร Ladder, Step-Sequence และไฟล์ TSV/Mnemonics พร้อมวาง | Read/Write + MCP |
| `plc-st-engineer` | เขียนและ Lint Function Block ภาษา IEC 61131-3 ST สำหรับ CX-Programmer | Read/Write + MCP |
| `plc-doc-writer` | แปลงโปรเจกต์ `.cxp`/`.cxt` เป็นคู่มือ Markdown, ตาราง I/O และ Punch List | Read/Write + MCP |
| `mcp-qa-tester` | ทดสอบ MCP Server ผ่าน `pytest`, `stdio` Client จริง และเคสเฉพาะทาง | Read/Run *(ไม่แก้ไฟล์โค้ด)* |

## คำสั่ง Slash `/plc-*` และ Global Antigravity Plugin

คำสั่ง **`/plc-*`** ทั้ง 6 ตัวอยู่ใน `.agents/skills/` และสามารถติดตั้งเป็น Global Antigravity Plugin (`cx-programmer`) เพื่อให้พิมพ์ `/plc` ใช้งานได้จาก **ทุกโฟลเดอร์**:

```powershell
# Windows (ติดตั้ง Plugin อย่างเดียวหรือคู่กับ setup):
.\scripts\setup.ps1 -InstallPlugin
# หรือรันตรงๆ:
uv run python scripts/install_plugin.py
```
```bash
# macOS / Linux:
./scripts/setup.sh --install-plugin
```

- **`/plc-buddy`**: เปิด Live Study Buddy HUD ใน Simple Mode (`exam_preset="simple"`) พร้อมตรวจจับขา I/O จากไฟล์ `.cxp`/`.cxt` หรือ `bench_io.json` อัตโนมัติ
- **`/plc-solve`**: แปลงภาพ Timing Diagram, แผนภาพ FSM หรือโจทย์ลำดับงาน ให้เป็นไฟล์ `.cxt` แท้ (`CXProgVer:="1.5"`) แบบ Simple Mode พร้อมคำอธิบายสอนทีละ Rung
- **`/plc-simplify`**: ย่อวงจรที่ซ้อน Interlock เกินจำเป็นให้เหลือ `<= 4` Contact/Rung ใน Simple Mode พร้อมเทียบ Before/After และพิสูจน์ผล Simulation
- **`/plc-audit`**: ตรวจความปลอดภัย, กฎ CP1E, ความกระชับของ Contact และจำลองการทำงานกับไฟล์ `.cxp`/`.cxt` เต็มรูปแบบ
- **`/plc-io`**: ตั้งค่าและเปลี่ยนขา I/O บนแผงฝึก 5 กระบอกลม (`bench_io.json` + `io_map`) และแปลง Address ในไฟล์ `.cxt` ข้ามโต๊ะแล็บอย่างปลอดภัยด้วยสคริปต์ Remap แบบ 2 รอบ
- **`/plc-practice`**: สร้างโจทย์ฝึกหัด Omron CP1E-N40/E40 (กราฟ SVG Timing Diagram, Mermaid FSM และโจทย์ไล่จับบั๊ก `.cxt`), ปล่อย Hint 3 ระดับ และตรวจให้คะแนนอัตโนมัติ
