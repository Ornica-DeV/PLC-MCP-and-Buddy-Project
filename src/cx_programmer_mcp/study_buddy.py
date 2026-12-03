"""Real-time Ctrl+S / Ctrl+C Study Buddy watcher, rung differ, and Socratic coach."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from cx_programmer_mcp.cxt_parser import audit_project, load_cxt_file
from cx_programmer_mcp.exam_rules import check_exam_rules, resolve_cp1e_io_map
from cx_programmer_mcp.mnemonics import (
    INSTRUCTION_SPEC,
    normalize_opcode,
    parse_mnemonics,
    validate_mnemonics,
)
from cx_programmer_mcp.models import Rung, SymbolEntry, ValidationIssue
from cx_programmer_mcp.simulator import simulate_ladder

# exam_preset -> (rule_profile, allowed_work_bits, rig_preset, description)
EXAM_PRESETS: dict[str, tuple[str, str | None, str, str]] = {
    "freeform": (
        "cp1e_strict",
        None,
        "cp1e_ab_da_c_sa",
        "Freeform CP1E Lab (Zero Memory Bits: NO/NC/OUT/TIM/CNT)",
    ),
    "simple": (
        "cp1e_simple",
        None,
        "cp1e_ab_da_c_sa",
        "Simple Mode (Minimal NO/NC: SET/RSET + OUT + TIM + CNT, No Over-Interlock)",
    ),
    "problem_x": (
        "cp1e_strict",
        None,
        "cp1e_ab_da_c_sa",
        "Problem X — Combined Boss Exam (3x A/B + C Clamp, Zero Memory Bits)",
    ),
    "problem_m1": (
        "cp1e_work_bits",
        "W0.00-W0.07",
        "cp1e_abc_da",
        "Problem M1 — Memory-Bit Cascade & Double-Punch (W0.00-W0.07 Allowed)",
    ),
    "full_panel": (
        "cp1e_strict",
        None,
        "cp1e_full_panel",
        "Full 5-Cyl CP1E Trainer Panel (SOL1-8, REED1-10, LAMP1-2)",
    ),
    "open": (
        "open",
        None,
        "cp1e_ab_da_c_sa",
        "Open Mode (Pneumatic Safety & Logic Checks Only)",
    ),
}

_CF_UNICODETEXT = 13


def _read_windows_clipboard_text() -> str | None:
    """Safely read Unicode text from the Windows clipboard via ctypes; return None if unavailable."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    opened = False
    locked = False
    handle = None
    try:
        if not user32.OpenClipboard(None):
            return None
        opened = True
        if not user32.IsClipboardFormatAvailable(_CF_UNICODETEXT):
            return None
        handle = user32.GetClipboardData(_CF_UNICODETEXT)
        if not handle:
            return None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        locked = True
        text = ctypes.wstring_at(ptr)
        return text
    except Exception:
        return None
    finally:
        if locked and handle:
            try:
                kernel32.GlobalUnlock(handle)
            except Exception:
                pass
        if opened:
            try:
                user32.CloseClipboard()
            except Exception:
                pass


def read_windows_clipboard_text() -> str | None:
    """Backwards-compatible alias for reading clipboard text on Windows."""
    return _read_windows_clipboard_text()


def _run_clipboard_cmd(cmd: list[str]) -> str | None:
    """Run a clipboard helper command safely and return stdout on exit code 0."""
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=1.5, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout if res.returncode == 0 else None


def read_clipboard_text() -> str | None:
    """Read plain text from the OS clipboard across Windows, macOS, and Linux."""
    if sys.platform == "win32":
        return _read_windows_clipboard_text()
    if sys.platform == "darwin":
        if shutil.which("pbpaste"):
            return _run_clipboard_cmd(["pbpaste"])
        return None
    for cmd in (
        ["wl-paste", "--no-newline"],
        ["xclip", "-selection", "clipboard", "-o"],
        ["xsel", "--clipboard", "--output"],
    ):
        if shutil.which(cmd[0]):
            return _run_clipboard_cmd(cmd)
    return None


def looks_like_cxp_mnemonics(text: str) -> bool:
    """Return True if text appears to be copied Omron CX-Programmer ladder mnemonics."""
    if not text or not text.strip():
        return False
    code_lines: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith((";", "//", "'", "(*")):
            continue
        code_lines.append(line)
    if len(code_lines) < 2:
        return False

    valid = 0
    for line in code_lines:
        stripped = re.sub(r"^\d{4,6}\s+", "", line)
        tokens = re.split(r"[\t\s]+", stripped)
        if not tokens:
            continue
        first_base, _ = normalize_opcode(tokens[0])
        second_base, _ = normalize_opcode(tokens[1]) if len(tokens) >= 2 else ("", "")
        combined = f"{first_base} {second_base}".strip()
        if first_base in INSTRUCTION_SPEC or combined in INSTRUCTION_SPEC:
            valid += 1
    return (valid / len(code_lines)) >= 0.6


def _rung_signature(rung: Rung) -> tuple[tuple[str, tuple[str, ...]], ...]:
    return tuple((inst.opcode, tuple(inst.operands)) for inst in rung.instructions)


def _format_rung_summary(rung: Rung) -> str:
    parts = [
        f"{inst.opcode} {' '.join(inst.operands)}".strip()
        for inst in rung.instructions[:6]
    ]
    suffix = " ..." if len(rung.instructions) > 6 else ""
    return " | ".join(parts) + suffix


def diff_rungs(prev_rungs: list[Rung], curr_rungs: list[Rung]) -> dict[str, Any]:
    """Compare previous and current rung lists by index and report additions/edits/removals."""
    added: list[dict[str, Any]] = []
    modified: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []

    max_len = max(len(prev_rungs), len(curr_rungs))
    for idx in range(max_len):
        if idx >= len(prev_rungs):
            added.append({"rung_index": idx, "preview": _format_rung_summary(curr_rungs[idx])})
        elif idx >= len(curr_rungs):
            removed.append({"rung_index": idx, "preview": _format_rung_summary(prev_rungs[idx])})
        elif _rung_signature(prev_rungs[idx]) != _rung_signature(curr_rungs[idx]):
            modified.append({"rung_index": idx, "preview": _format_rung_summary(curr_rungs[idx])})

    return {
        "added_rungs": added,
        "modified_rungs": modified,
        "removed_rungs": removed,
        "changed_count": len(added) + len(modified) + len(removed),
    }


def _make_card(
    code: str,
    severity: str,
    category: str,
    rung_index: int | None,
    address: str | None,
    title: str,
    observation: str,
    socratic_nudge: str,
    tier_1: str,
    tier_2: str,
    tier_3: str,
    idx: int,
) -> dict[str, Any]:
    return {
        "id": f"{code}_{idx}",
        "code": code,
        "severity": severity,
        "category": category,
        "rung_index": rung_index,
        "address": address,
        "title": title,
        "observation": observation,
        "socratic_nudge": socratic_nudge,
        "hints": {
            "tier_1": tier_1,
            "tier_2": tier_2,
            "tier_3": tier_3,
        },
    }


def _issue_to_socratic_card(
    issue: dict[str, Any],
    category: str,
    idx: int,
    exam_preset: str,
) -> dict[str, Any]:
    code = str(issue.get("code", "ISSUE"))
    sev = str(issue.get("severity", "warning"))
    rung_idx = issue.get("rung_index")
    addr = issue.get("address")
    msg = str(issue.get("message", ""))
    rung_loc = f"Rung {rung_idx}" if rung_idx is not None else "your project"
    addr_txt = f"`{addr}`" if addr else "this address"

    if code == "DUPLICATE_COIL":
        return _make_card(
            code,
            sev,
            "logic",
            rung_idx,
            addr,
            f"Duplicate Coil on {addr_txt}",
            msg,
            f"Two rungs write to {addr_txt} via OUT — on a real PLC scan, what happens if the earlier rung turns it ON but the later rung evaluates FALSE?",
            "In cyclic PLC scans, 'last rung wins' for OUT coils. Combine parallel start conditions into one rung instead of repeating OUT.",
            f"Collect every condition that needs to drive {addr_txt} as OR branches feeding a single OUT {addr or ''} coil.",
            f"Merge the duplicate OUT {addr or ''} rungs into one rung using OR / OR LD branches before a single OUT {addr or ''}.",
            idx,
        )

    if code == "UNBREAKABLE_LATCH":
        return _make_card(
            code,
            sev,
            "logic",
            rung_idx,
            addr,
            f"Unbreakable Self-Latch in {rung_loc}",
            msg,
            f"In {rung_loc}, once {addr_txt} seals itself in via OR, what contact can ever open that latch back to OFF?",
            "Every seal-in latch needs a series break contact (NC) after the parallel OR branch so the coil can drop out cleanly.",
            f"Look between the OR {addr or ''} seal-in and the OUT {addr or ''} coil: what sensor, timer, or PB_RST should release it?",
            f"Add AND NOT <stop/limit/PB_RST> after the OR {addr or ''} branch right before OUT {addr or ''}.",
            idx,
        )

    if code == "ADJACENT_RUNG_DEADLOCK":
        return _make_card(
            code,
            sev,
            "logic",
            rung_idx,
            addr,
            f"Scan-Order Deadlock at {rung_loc}",
            msg,
            f"Check the scan order into {rung_loc}: if the previous rung already turned {addr_txt} OFF during the same scan, can {rung_loc} ever see both conditions TRUE?",
            "Rungs execute strictly top-to-bottom within a single scan; turning off a coil in Rung N clears it before Rung N+1 is evaluated.",
            f"Either trigger {rung_loc} from the sensor/reed state directly or reorder the rungs so the dependent rung runs first.",
            f"Move {rung_loc} above the rung that drops {addr_txt}, or latch the transition before clearing {addr_txt}.",
            idx,
        )

    if code == "BCD_VS_BINARY_TC":
        return _make_card(
            code,
            sev,
            "logic",
            rung_idx,
            addr,
            "Timer/Counter Constant Format Mismatch",
            msg,
            f"Standard Omron TIM/CNT expects a `#` BCD preset rather than `&` (`{addr or '&'}`) — what could go wrong if `&20` is interpreted as BCD?",
            "TIM and CNT read `#` (BCD); TIMX and CNTX read `&` (binary).",
            "Change the `&` prefix on your TIM/CNT preset to `#` (e.g. `#020` for 2.0 s, `#3` for 3 cycles).",
            f"Replace `{addr or '&...'}` with a `#` BCD constant on your TIM/CNT in {rung_loc}.",
            idx,
        )

    if code == "FORBIDDEN_INSTRUCTION":
        if exam_preset == "simple":
            return _make_card(
                code,
                sev,
                "exam_rule",
                rung_idx,
                addr,
                f"Prohibited Function in {rung_loc} (Simple Mode)",
                msg,
                "Simple Mode only permits basic NO/NC contacts, OUT, SET, RSET, TIM, CNT, and END — how can you replace this extra function with SET/RSET, TIM, or CNT?",
                "Allowed in Simple Mode: LD, LD NOT, AND, AND NOT, OR, OR NOT, AND LD, OR LD, OUT, SET, RSET, TIM, CNT, and END.",
                "Replace KEEP, DIFU/DIFD, @/% edge modifiers, MOV, CMP, or IL/ILC with plain contact + SET/RSET, TIM, or CNT rungs.",
                f"Rewrite {rung_loc} using only basic NO/NC contacts + OUT/SET/RSET/TIM/CNT (remove extra PLC functions or modifiers).",
                idx,
            )
        return _make_card(
            code,
            sev,
            "exam_rule",
            rung_idx,
            addr,
            f"Restricted Instruction in {rung_loc}",
            msg,
            "Your active CP1E lab profile only allows basic ladder contacts, OUT, TIM, and CNT — how can you express this behavior with basic contacts and seal-ins?",
            "Replace SET/RSET/KEEP/DIFU/compare instructions with basic NO/NC contacts, seal-in branches, TIM, and CNT.",
            "A SET+RSET pair can be rewritten as a classic Start/Stop seal-in latch (LD start / OR coil / AND NOT stop / OUT coil).",
            f"Check {rung_loc}: rewrite the flagged instruction using only LD, LD NOT, AND, AND NOT, OR, OR NOT, AND LD, OR LD, OUT, TIM, CNT.",
            idx,
        )

    if code == "SAME_RUNG_OPPOSING_SET":
        return _make_card(
            code,
            sev,
            "safety",
            rung_idx,
            addr,
            f"Opposing Solenoids Both SET in {rung_loc}",
            msg,
            f"In {rung_loc}, both extend and retract coils of the same 5/2 valve are SET at once — which coil should be SET and which should be RSET?",
            "Only one coil of a double-acting solenoid pair can be active at a time.",
            "Change the opposite direction coil from SET to RSET on that transition rung.",
            f"Keep `SET` on the target move and replace `SET` on the opposing coil with `RSET` in {rung_loc}.",
            idx,
        )

    if code == "UNRESET_SET_COIL":
        return _make_card(
            code,
            sev,
            "exam_rule",
            rung_idx,
            addr,
            f"Latched Coil {addr_txt} Has No RSET",
            msg,
            f"You latched {addr_txt} with SET in {rung_loc}, but nothing ever turns it back OFF — when should {addr_txt} reset (next step or PB_RST)?",
            "Every output turned ON by SET should have a matching RSET somewhere in the program (typically on the next move or PB_RST).",
            f"Check which step cancels {addr_txt} (or add `RSET` on your `PB_RST` reset rung).",
            f"Add `RSET {addr or ''}` on the opposing transition rung and/or `PB_RST` rung.",
            idx,
        )

    if code == "SIMPLIFY_RUNG":
        return _make_card(
            code,
            "info",
            "simplicity",
            rung_idx,
            addr,
            f"Rung {rung_idx} Can Be Simplified",
            msg,
            f"In Simple Mode, {rung_loc} has extra NO/NC contacts or a redundant interlock — which condition is already guaranteed by the previous SET/RSET step?",
            "SET/RSET keeps outputs latched until explicitly RSET, so you rarely need long AND NOT interlock chains on every rung.",
            f"Trim stacked guards in {rung_loc} down to the key trigger reed/timer/run lamp (aim for <= 4 contacts) and drop redundant `AND NOT` when `RSET` is on the same rung.",
            f"Simplify {rung_loc} to <= 4 essential trigger contacts and rely on clean SET + opposing RSET.",
            idx,
        )

    if code == "FORBIDDEN_MEMORY_AREA":
        return _make_card(
            code,
            sev,
            "exam_rule",
            rung_idx,
            addr,
            f"Memory Bit Restricted ({addr_txt})",
            msg,
            f"{addr_txt} is not allowed in this exam profile — can physical I/O reeds, lamps, TIM, or CNT distinguish the step without extra memory?",
            "Check which states are truly unique across physical inputs (0.xx), outputs (100.xx/101.xx), TIM done bits, and CNT done bits.",
            "In Problem X, LR (101.03), T000-T002, C000, and the four reeds uniquely separate every phase. In Problem M1, only W0.00-W0.07 are allowed.",
            f"Remove {addr_txt} in {rung_loc} and replace it with permitted physical I/O / TIM / CNT (or W0.00-W0.07 if in Problem M1).",
            idx,
        )

    if code == "MISSING_SOLENOID_INTERLOCK":
        return _make_card(
            code,
            sev,
            "safety",
            rung_idx,
            addr,
            f"Missing Valve Interlock on {addr_txt}",
            msg,
            f"What happens to a 5/2 double-solenoid cylinder if {addr_txt} and its opposite coil energize on the same scan?",
            "Opposing double-acting coils must never be energized simultaneously.",
            f"Break the rung driving {addr_txt} with an NC contact (AND NOT) from its partner solenoid.",
            f"Add `AND NOT <opposing_coil>` right before `OUT {addr or ''}` in {rung_loc}.",
            idx,
        )

    if code == "SINGLE_ACTING_PULSE_RISK":
        return _make_card(
            code,
            sev,
            "safety",
            rung_idx,
            addr,
            f"Single-Acting Hold Risk on {addr_txt}",
            msg,
            f"Remember cylinder {addr_txt} is spring-return! If its own extended reed breaks the coil via AND NOT, what happens the instant it reaches full extension?",
            "Single-acting solenoids must stay continuously energized for as long as the cylinder should remain extended.",
            "Remove the extended-reed NC break from this rung and instead hold the coil ON until PB_RST (0.01).",
            f"Latch `OUT {addr or ''}` with `OR {addr or ''}` and break it only with `AND NOT 0.01` (PB_RST).",
            idx,
        )

    if code == "SOLENOID_COLLISION":
        return _make_card(
            code,
            "error",
            "runtime",
            rung_idx,
            addr,
            f"Runtime Solenoid Collision on {addr_txt}",
            msg,
            f"During virtual simulation, both sides of cylinder {addr_txt} turned ON together! Which earlier rung failed to drop out before the opposite move started?",
            "Verify that extend latches drop on the opposing move AND each solenoid rung has an NC interlock from its partner coil.",
            "Check your extend coil's break contacts: does it release before or as the retract condition becomes TRUE?",
            f"Ensure mutually exclusive latch conditions + `AND NOT` interlocks between extend and retract coils around {addr_txt}.",
            idx,
        )

    if code == "SPRING_CHATTER":
        return _make_card(
            code,
            "warning",
            "runtime",
            rung_idx,
            addr,
            "Single-Acting Cylinder Chattering",
            msg,
            "The virtual rig observed a single-acting coil pulsing ON and OFF mid-stroke — why is its hold path dropping out right after extending?",
            "Single-acting cylinders require a sustained seal-in until reset, not a momentary trigger.",
            "Make sure the coil seals itself in via `OR 100.00` (or `C000`) and doesn't break on its own `0.02` extended reed.",
            "Hold `100.00` continuously once Done (`C000`) until `PB_RST` (`0.01`) opens the rung.",
            idx,
        )

    if code == "SEQUENCE_STALL":
        return _make_card(
            code,
            "warning",
            "runtime",
            rung_idx,
            addr,
            "Simulated Sequence Stalled",
            msg,
            f"The virtual pneumatic rig froze ({msg}). Which sensor, timer, or memory latch should trigger the very next cylinder move from that pose?",
            "Compare the stalled cylinder pose against your FSM transitions to see which precondition wasn't satisfied.",
            "Check whether an earlier coil stayed latched and blocked the next solenoid's interlock, or if a timer's input condition dropped early.",
            "Trace the active reeds at the stalled pose and check the target solenoid rung's series contacts one by one.",
            idx,
        )

    if code == "EXAM_EXPECTATION_MISMATCH":
        t1 = (
            "Re-check the timing diagram transitions (delays, cycle count, and Done/Reset behavior)."
            if exam_preset != "freeform"
            else "Review the step sequence behavior."
        )
        return _make_card(
            code,
            sev,
            "runtime",
            rung_idx,
            addr,
            f"Sequence Mismatch ({exam_preset})",
            msg,
            f"Virtual rig run missed an expected behavior: {msg}. Look at the animated cylinder trace — where did the timing or cycle count diverge?",
            t1,
            "Inspect the simulator events log for unexpected cycle counts, missing startup dwell, or unlatched lamps/clamps.",
            "Compare each step's timer preset (#020=2s, #030=3s), counter preset (#3 or #2), and Done state hold against the exam sheet.",
            idx,
        )

    return _make_card(
        code,
        sev,
        category,
        rung_idx,
        addr,
        code.replace("_", " ").title(),
        msg,
        f"Notice {code} in {rung_loc}: what change would resolve this cleanly?",
        "Review the flagged instruction or operand carefully.",
        f"Inspect {rung_loc}" + (f" around {addr_txt}" if addr else "") + " for syntax or wiring issues.",
        msg,
        idx,
    )


def build_socratic_cards(
    static_issues: list[ValidationIssue],
    rule_issues: list[dict[str, Any]],
    sim_faults: list[dict[str, Any]],
    exam_preset: str,
) -> list[dict[str, Any]]:
    """Build non-spoiling Socratic coaching cards from linter, exam-rule, and simulator findings."""
    cards: list[dict[str, Any]] = []
    idx = 0
    for issue in static_issues:
        if issue.code == "MISSING_END" and len(static_issues) > 0:
            # Keep MISSING_END info low-noise if building rung-by-rung
            continue
        cards.append(_issue_to_socratic_card(issue.model_dump(), "logic", idx, exam_preset))
        idx += 1
    for r_issue in rule_issues:
        cards.append(_issue_to_socratic_card(r_issue, "exam_rule", idx, exam_preset))
        idx += 1
    for fault in sim_faults:
        cards.append(_issue_to_socratic_card(fault, "runtime", idx, exam_preset))
        idx += 1
    return cards


def _issue_fingerprint(card: dict[str, Any]) -> str:
    return f"{card.get('code')}|{card.get('rung_index')}|{card.get('address')}|{card.get('title')}"


class StudyBuddySession:
    """Thread-safe real-time study session watching .cxp/.cxt saves and optional clipboard copies."""

    def __init__(
        self,
        file_path: str,
        exam_preset: str = "freeform",
        watch_clipboard: bool = False,
        coach_mode: str = "socratic",
        rig_preset: str | None = None,
        io_map: dict[str, str] | str | None = None,
    ) -> None:
        ep = exam_preset.strip().lower()
        if ep not in EXAM_PRESETS:
            raise ValueError(f"Unknown exam_preset '{exam_preset}'. Supported: {', '.join(EXAM_PRESETS)}.")
        cm = coach_mode.strip().lower()
        if cm not in ("socratic", "direct"):
            raise ValueError(f"Unknown coach_mode '{coach_mode}'. Use 'socratic' or 'direct'.")

        target = Path(file_path)
        if not target.exists() or target.is_dir():
            raise FileNotFoundError(f"Target project file not found: {file_path}")

        default_rig = EXAM_PRESETS[ep][2]
        effective_rig = rig_preset.strip().lower() if rig_preset and rig_preset.strip() else default_rig
        resolved_rig, resolved_io = resolve_cp1e_io_map(rig_preset=effective_rig, io_map=io_map)

        self.file_path = str(target.resolve())
        self.exam_preset = ep
        self.watch_clipboard = bool(watch_clipboard)
        self.coach_mode = cm
        self.rig_preset = rig_preset.strip().lower() if rig_preset and rig_preset.strip() else None
        self.io_map: dict[str, str] | str | None = io_map
        self.resolved_rig_preset = resolved_rig
        self.resolved_io_map = resolved_io

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._file_thread: threading.Thread | None = None
        self._clip_thread: threading.Thread | None = None
        self._subscribers: list[Callable[[dict[str, Any]], None]] = []
        self._hud_server: Any = None

        self._prev_rungs: list[Rung] = []
        self._prev_issue_keys: set[str] = set()
        self._last_sig: tuple[int, int] | None = None
        self._last_clipboard: str = ""
        self._snapshot: dict[str, Any] = {}
        self.save_count = 0

    def start(self) -> dict[str, Any]:
        """Run initial analysis and launch background Ctrl+S / optional Ctrl+C threads."""
        snap = self.analyze_file(trigger_source="initial")
        target = Path(self.file_path)
        try:
            st = target.stat()
            self._last_sig = (st.st_mtime_ns, st.st_size)
        except OSError:
            self._last_sig = None

        if self.watch_clipboard:
            clip = read_clipboard_text()
            if clip is not None:
                self._last_clipboard = clip

        self._stop_event.clear()
        self._file_thread = threading.Thread(
            target=self._file_watch_loop,
            name="cxp-study-file-watcher",
            daemon=True,
        )
        self._file_thread.start()

        self._clip_thread = threading.Thread(
            target=self._clipboard_watch_loop,
            name="cxp-study-clip-watcher",
            daemon=True,
        )
        self._clip_thread.start()
        return snap

    def stop(self) -> None:
        """Stop background watcher threads and attached HUD server cleanly."""
        self._stop_event.set()
        if self._file_thread and self._file_thread.is_alive():
            self._file_thread.join(timeout=1.5)
        if self._clip_thread and self._clip_thread.is_alive():
            self._clip_thread.join(timeout=1.5)
        if self._hud_server is not None:
            try:
                self._hud_server.stop()
            except Exception:
                pass
            self._hud_server = None

    def attach_hud(self, hud_server: Any) -> None:
        self._hud_server = hud_server

    def subscribe(self, cb: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            self._subscribers.append(cb)

    def unsubscribe(self, cb: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            self._subscribers = [s for s in self._subscribers if s is not cb]

    def _notify_subscribers(self) -> None:
        with self._lock:
            subs = list(self._subscribers)
        payload = self.get_snapshot(include_all_hints_for_hud=True)
        for cb in subs:
            try:
                cb(payload)
            except Exception:
                pass

    def update_config(
        self,
        exam_preset: str | None = None,
        watch_clipboard: bool | None = None,
        trigger_recheck: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            if exam_preset is not None:
                ep = exam_preset.strip().lower()
                if ep not in EXAM_PRESETS:
                    raise ValueError(f"Unknown exam_preset '{exam_preset}'.")
                self.exam_preset = ep
            if watch_clipboard is not None:
                self.watch_clipboard = bool(watch_clipboard)
                if self.watch_clipboard:
                    clip = read_clipboard_text()
                    if clip is not None:
                        self._last_clipboard = clip
        if exam_preset is not None or trigger_recheck:
            self.analyze_file(trigger_source="manual")
        else:
            # Push updated config toggle state to HUD immediately
            with self._lock:
                self._snapshot["watch_clipboard"] = self.watch_clipboard
            self._notify_subscribers()
        return self.get_snapshot(include_all_hints_for_hud=True)

    def analyze_file(self, trigger_source: str = "file_save") -> dict[str, Any]:
        """Read the watched .cxp/.cxt project read-only with retries, audit, simulate, and diff."""
        last_exc: Exception | None = None
        project = None
        for _ in range(5):
            try:
                project = load_cxt_file(self.file_path)
                break
            except (PermissionError, OSError, ValueError, Exception) as exc:
                last_exc = exc
                time.sleep(0.1)

        if project is None:
            with self._lock:
                self._snapshot["last_error"] = f"Could not read '{self.file_path}': {last_exc}"
                self._snapshot["last_updated_iso"] = datetime.now(timezone.utc).isoformat()
            self._notify_subscribers()
            return self.get_snapshot(include_all_hints_for_hud=True)

        audit = audit_project(project)
        rungs: list[Rung] = audit["rungs"]  # type: ignore[assignment]
        symbols: list[SymbolEntry] = audit["symbols"]  # type: ignore[assignment]
        static_issues: list[ValidationIssue] = audit["issues"]  # type: ignore[assignment]
        return self._finalize_analysis(
            rungs=rungs,
            symbols=symbols,
            static_issues=static_issues,
            trigger_source=trigger_source,
            plc_meta={
                "plc_name": project.plc_name,
                "device_type": project.device_type,
                "cpu_type": project.cpu_type,
            },
        )

    def analyze_clipboard_text(self, text: str) -> dict[str, Any]:
        """Analyze copied mnemonic lines from CX-Programmer Mnemonic View (Ctrl+C)."""
        rungs = parse_mnemonics(text, section="Clipboard")
        static_issues = validate_mnemonics(rungs)
        # Try to reuse symbols from last project load if available
        symbols: list[SymbolEntry] = []
        try:
            proj = load_cxt_file(self.file_path)
            symbols = proj.global_symbols
        except Exception:
            pass
        return self._finalize_analysis(
            rungs=rungs,
            symbols=symbols,
            static_issues=static_issues,
            trigger_source="clipboard",
            plc_meta={"plc_name": "Clipboard Snippet", "device_type": "CP1E", "cpu_type": "N40"},
        )

    def _finalize_analysis(
        self,
        rungs: list[Rung],
        symbols: list[SymbolEntry],
        static_issues: list[ValidationIssue],
        trigger_source: str,
        plc_meta: dict[str, str],
    ) -> dict[str, Any]:
        rule_profile, work_spec, default_rig, preset_desc = EXAM_PRESETS[self.exam_preset]
        effective_rig = self.rig_preset or default_rig
        rule_res = check_exam_rules(
            rungs,
            symbols=symbols,
            profile=rule_profile,
            allowed_work_bits=work_spec,
            rig_preset=effective_rig,
            io_map=self.io_map,
        )
        sim_res = simulate_ladder(
            rungs,
            symbols=symbols,
            rig_preset=effective_rig,
            exam_preset=self.exam_preset,
            io_map=self.io_map,
        )
        effective_rig = sim_res.get("rig_preset", effective_rig)
        effective_io = sim_res.get("io_map", self.resolved_io_map)
        self.resolved_rig_preset = effective_rig
        self.resolved_io_map = effective_io
        cards = build_socratic_cards(
            static_issues=static_issues,
            rule_issues=rule_res["issues"],
            sim_faults=sim_res["faults"],
            exam_preset=self.exam_preset,
        )

        with self._lock:
            diff = (
                diff_rungs(self._prev_rungs, rungs)
                if self._prev_rungs
                else {"added_rungs": [], "modified_rungs": [], "removed_rungs": [], "changed_count": 0}
            )
            curr_keys = {_issue_fingerprint(c): c["title"] for c in cards}
            fixed_titles = (
                [title for key, title in self._prev_titles.items() if key not in curr_keys]
                if hasattr(self, "_prev_titles") and self._prev_rungs
                else []
            )
            new_titles = (
                [title for key, title in curr_keys.items() if key not in self._prev_issue_keys]
                if self._prev_rungs
                else []
            )
            diff["fixed_issues"] = fixed_titles
            diff["new_issues"] = new_titles

            self._prev_rungs = rungs
            self._prev_issue_keys = set(curr_keys.keys())
            self._prev_titles = curr_keys
            if trigger_source != "initial":
                self.save_count += 1

            err_cnt = sum(1 for c in cards if c["severity"] == "error")
            warn_cnt = sum(1 for c in cards if c["severity"] == "warning")
            info_cnt = sum(1 for c in cards if c["severity"] == "info")

            simplicity = rule_res.get("simplicity", {})
            self._snapshot = {
                "active": True,
                "file_path": self.file_path,
                "exam_preset": self.exam_preset,
                "exam_description": preset_desc,
                "rule_profile": rule_profile,
                "rig_preset": effective_rig,
                "io_map": effective_io,
                "watch_clipboard": self.watch_clipboard,
                "coach_mode": self.coach_mode,
                "save_count": self.save_count,
                "trigger_source": trigger_source,
                "last_updated_iso": datetime.now(timezone.utc).isoformat(),
                "last_error": None,
                "plc": plc_meta,
                "summary": {
                    "rung_count": len(rungs),
                    "error_count": err_cnt,
                    "warning_count": warn_cnt,
                    "info_count": info_cnt,
                    "exam_rules_passed": rule_res["passed"],
                    "sim_passed": sim_res["passed"],
                    "total_contacts": simplicity.get("total_contacts", 0),
                    "max_contacts_per_rung": simplicity.get("max_contacts_per_rung", 0),
                },
                "simplicity": simplicity,
                "diff": diff,
                "coaching_cards": cards,
                "simulation": sim_res,
                "rungs_preview": [
                    {"index": r.index, "section": r.section, "comment": r.comment, "summary": _format_rung_summary(r)}
                    for r in rungs[:40]
                ],
            }

        self._notify_subscribers()
        return self.get_snapshot(include_all_hints_for_hud=True)

    def get_snapshot(
        self,
        reveal_hint_tier: int = 0,
        include_all_hints_for_hud: bool = False,
    ) -> dict[str, Any]:
        """Return current snapshot with Socratic hint tiers gated unless explicitly revealed."""
        with self._lock:
            snap = dict(self._snapshot)
            raw_cards = list(self._snapshot.get("coaching_cards", []))

        tier = max(0, min(3, int(reveal_hint_tier)))
        gated_cards: list[dict[str, Any]] = []
        for card in raw_cards:
            c_copy = dict(card)
            hints = dict(card.get("hints", {}))
            if include_all_hints_for_hud:
                c_copy["hints"] = hints
            else:
                revealed: dict[str, str] = {}
                if tier >= 1 and "tier_1" in hints:
                    revealed["tier_1"] = hints["tier_1"]
                if tier >= 2 and "tier_2" in hints:
                    revealed["tier_2"] = hints["tier_2"]
                if tier >= 3 and "tier_3" in hints:
                    revealed["tier_3"] = hints["tier_3"]
                c_copy["revealed_hints"] = revealed
                c_copy["revealed_tier"] = tier
                c_copy["available_tiers"] = 3
                c_copy.pop("hints", None)
            gated_cards.append(c_copy)

        snap["coaching_cards"] = gated_cards
        return snap

    def _file_watch_loop(self) -> None:
        target = Path(self.file_path)
        pending_sig: tuple[int, int] | None = None
        pending_since = 0.0

        while not self._stop_event.wait(0.25):
            try:
                st = target.stat()
                sig = (st.st_mtime_ns, st.st_size)
            except OSError:
                continue

            if sig != self._last_sig:
                if sig != pending_sig:
                    pending_sig = sig
                    pending_since = time.monotonic()
                elif (time.monotonic() - pending_since) >= 0.35:
                    self._last_sig = sig
                    pending_sig = None
                    self.analyze_file(trigger_source="file_save")

    def _clipboard_watch_loop(self) -> None:
        while not self._stop_event.wait(0.5):
            if not self.watch_clipboard:
                continue
            clip = read_clipboard_text()
            if clip is not None and clip != self._last_clipboard:
                self._last_clipboard = clip
                if looks_like_cxp_mnemonics(clip):
                    self.analyze_clipboard_text(clip)


_SESSION_LOCK = threading.Lock()
_ACTIVE_SESSION: StudyBuddySession | None = None


def get_active_session() -> StudyBuddySession | None:
    with _SESSION_LOCK:
        return _ACTIVE_SESSION


def start_session(
    file_path: str,
    exam_preset: str = "freeform",
    watch_clipboard: bool = False,
    coach_mode: str = "socratic",
    rig_preset: str | None = None,
    io_map: dict[str, str] | str | None = None,
) -> StudyBuddySession:
    global _ACTIVE_SESSION
    with _SESSION_LOCK:
        if _ACTIVE_SESSION is not None:
            _ACTIVE_SESSION.stop()
            _ACTIVE_SESSION = None
        session = StudyBuddySession(
            file_path=file_path,
            exam_preset=exam_preset,
            watch_clipboard=watch_clipboard,
            coach_mode=coach_mode,
            rig_preset=rig_preset,
            io_map=io_map,
        )
        session.start()
        _ACTIVE_SESSION = session
        return session


def stop_session() -> bool:
    global _ACTIVE_SESSION
    with _SESSION_LOCK:
        if _ACTIVE_SESSION is None:
            return False
        _ACTIVE_SESSION.stop()
        _ACTIVE_SESSION = None
        return True
