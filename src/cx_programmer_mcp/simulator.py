"""Deterministic offline Omron CP1E scan-cycle & virtual pneumatic rig simulator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from cx_programmer_mcp.addressing import parse_address
from cx_programmer_mcp.exam_rules import resolve_cp1e_io_map
from cx_programmer_mcp.mnemonics import normalize_opcode
from cx_programmer_mcp.models import Rung, SymbolEntry


@dataclass
class VirtualCylinder:
    """Virtual single-acting or double-acting pneumatic cylinder."""

    name: str
    kind: str  # "double_acting" | "single_acting"
    ext_coil: str
    ret_coil: str | None
    reed_ext: str
    reed_ret: str
    stroke_s: float = 0.4
    position: float = 0.0  # 0.0 = fully retracted, 1.0 = fully extended


def _build_rig(
    rig_preset: str,
    io_map: dict[str, str] | str | None = None,
) -> tuple[list[VirtualCylinder], dict[str, str], str, dict[str, str]]:
    resolved_preset, active_io = resolve_cp1e_io_map(rig_preset=rig_preset, io_map=io_map)
    cyls: list[VirtualCylinder] = []

    if resolved_preset == "cp1e_ab_da_c_sa":
        if all(k in active_io for k in ("SOL3", "SOL4", "REED5", "REED6")):
            cyls.append(VirtualCylinder("A", "double_acting", active_io["SOL3"], active_io["SOL4"], active_io["REED5"], active_io["REED6"]))
        if all(k in active_io for k in ("SOL5", "SOL6", "REED7", "REED8")):
            cyls.append(VirtualCylinder("B", "double_acting", active_io["SOL5"], active_io["SOL6"], active_io["REED7"], active_io["REED8"]))
        if all(k in active_io for k in ("SOL1", "REED1", "REED2")):
            cyls.append(VirtualCylinder("C", "single_acting", active_io["SOL1"], None, active_io["REED1"], active_io["REED2"]))
    elif resolved_preset == "cp1e_abc_da":
        if all(k in active_io for k in ("SOL3", "SOL4", "REED5", "REED6")):
            cyls.append(VirtualCylinder("A", "double_acting", active_io["SOL3"], active_io["SOL4"], active_io["REED5"], active_io["REED6"]))
        if all(k in active_io for k in ("SOL5", "SOL6", "REED7", "REED8")):
            cyls.append(VirtualCylinder("B", "double_acting", active_io["SOL5"], active_io["SOL6"], active_io["REED7"], active_io["REED8"]))
        if all(k in active_io for k in ("SOL7", "SOL8", "REED9", "REED10")):
            cyls.append(VirtualCylinder("C", "double_acting", active_io["SOL7"], active_io["SOL8"], active_io["REED9"], active_io["REED10"]))
    elif resolved_preset == "cp1e_full_panel":
        if all(k in active_io for k in ("SOL1", "REED1", "REED2")):
            cyls.append(VirtualCylinder("A", "single_acting", active_io["SOL1"], None, active_io["REED1"], active_io["REED2"]))
        if all(k in active_io for k in ("SOL2", "REED3", "REED4")):
            cyls.append(VirtualCylinder("B", "single_acting", active_io["SOL2"], None, active_io["REED3"], active_io["REED4"]))
        if all(k in active_io for k in ("SOL3", "SOL4", "REED5", "REED6")):
            cyls.append(VirtualCylinder("C", "double_acting", active_io["SOL3"], active_io["SOL4"], active_io["REED5"], active_io["REED6"]))
        if all(k in active_io for k in ("SOL5", "SOL6", "REED7", "REED8")):
            cyls.append(VirtualCylinder("D", "double_acting", active_io["SOL5"], active_io["SOL6"], active_io["REED7"], active_io["REED8"]))
        if all(k in active_io for k in ("SOL7", "SOL8", "REED9", "REED10")):
            cyls.append(VirtualCylinder("E", "double_acting", active_io["SOL7"], active_io["SOL8"], active_io["REED9"], active_io["REED10"]))

    rig_io = {
        "PB_START": active_io.get("SW4", "0.00"),
        "PB_RST": active_io.get("SW5", "0.01"),
        "LG": active_io.get("LAMP1", "101.02"),
        "LR": active_io.get("LAMP2", "101.03"),
    }
    if "EMG" in active_io:
        rig_io["EMG"] = active_io["EMG"]
    return cyls, rig_io, resolved_preset, active_io


def _parse_tc_key(prefix: str, operand: str, sym_map: dict[str, str]) -> str:
    tok = sym_map.get(operand.strip().lower(), operand.strip()).upper()
    if tok.startswith(prefix) and tok[1:].isdigit():
        return f"{prefix}{int(tok[1:]):04d}"
    if tok.isdigit():
        return f"{prefix}{int(tok):04d}"
    return tok


def _parse_tc_preset(operand: str, sym_map: dict[str, str]) -> int:
    tok = sym_map.get(operand.strip().lower(), operand.strip()).strip()
    if tok.startswith(("#", "&")):
        num_str = tok[1:]
        if num_str.isdigit():
            return int(num_str, 10)
    if tok.isdigit():
        return int(tok, 10)
    return 0


def _resolve_addr(operand: str, sym_map: dict[str, str]) -> str:
    tok = sym_map.get(operand.strip().lower(), operand.strip())
    parsed = parse_address(tok)
    return (parsed.normalized or tok).upper()


def _verify_exam_preset(
    exam_preset: str,
    events: list[dict[str, Any]],
    cyl_histories: dict[str, list[tuple[float, str]]],
    final_state: dict[str, Any],
    press_start_at: float,
    auto_reset_pressed_at: float | None,
) -> list[dict[str, Any]]:
    preset = exam_preset.strip().lower()
    checks: list[dict[str, Any]] = []

    def add_check(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "passed": passed, "detail": detail})

    if preset == "freeform":
        return checks

    if preset == "problem_x":
        lr_on = [e for e in events if e["kind"] == "lamp" and e["target"] == "LR" and e["value"] is True]
        add_check(
            "lr_startup_on",
            bool(lr_on and lr_on[0]["time_s"] <= press_start_at + 0.35),
            f"LR turned ON at {lr_on[0]['time_s']}s after PB_START." if lr_on else "LR (101.03) never turned ON on start.",
        )

        first_ab = [
            e for e in events
            if e["kind"] == "cylinder" and e["target"] in ("A", "B") and e["value"] == "ext_cmd"
        ]
        delay_ok = bool(first_ab and (first_ab[0]["time_s"] - press_start_at) >= 1.8)
        add_check(
            "startup_delay_2s",
            delay_ok,
            (
                f"First A+/B+ command waited {first_ab[0]['time_s'] - press_start_at:.2f}s."
                if first_ab
                else "A+ / B+ never started."
            ),
        )

        # Count complete B+ -> B- cycles while A also cycled
        a_exts = [t for t, st in cyl_histories.get("A", []) if st == "extended"]
        b_exts = [t for t, st in cyl_histories.get("B", []) if st == "extended"]
        b_rets = [t for t, st in cyl_histories.get("B", []) if st == "retracted"]
        cycles_done = min(len(a_exts), len(b_exts), len(b_rets))
        add_check(
            "three_ab_cycles",
            cycles_done == 3,
            f"Observed {cycles_done} full A/B cycles (expected 3).",
        )

        lg_on = [e for e in events if e["kind"] == "lamp" and e["target"] == "LG" and e["value"] is True]
        c_ext_after_lg = False
        if lg_on:
            t_done = lg_on[0]["time_s"]
            # Check C extended around or after Done before PB_RST
            c_states = [st for t, st in cyl_histories.get("C", []) if t >= t_done - 0.5]
            c_ext_after_lg = "extended" in c_states
        add_check(
            "done_lg_and_c_clamp",
            bool(lg_on and c_ext_after_lg),
            "LG turned ON and single-acting C+ clamped." if (lg_on and c_ext_after_lg) else "Did not reach Done (LG ON + C+ held).",
        )

        if auto_reset_pressed_at is not None:
            home_ok = (
                final_state["cylinders"]["A"]["position"] <= 0.05
                and final_state["cylinders"]["B"]["position"] <= 0.05
                and final_state["cylinders"]["C"]["position"] <= 0.05
                and not final_state["lamps"]["LG"]
                and not final_state["lamps"]["LR"]
            )
            add_check(
                "reset_returns_home",
                home_ok,
                "PB_RST cleanly returned A-, B-, C- and cleared LG/LR." if home_ok else "Failed to return cleanly to Home after PB_RST.",
            )
        return checks

    if preset == "problem_m1":
        a_exts = [t for t, st in cyl_histories.get("A", []) if st == "extended"]
        a_rets = [t for t, st in cyl_histories.get("A", []) if st == "retracted"]
        b_exts = [t for t, st in cyl_histories.get("B", []) if st == "extended"]
        b_rets = [t for t, st in cyl_histories.get("B", []) if st == "retracted"]
        c_exts = [t for t, st in cyl_histories.get("C", []) if st == "extended"]

        add_check("two_a_cycles", len(a_exts) == 2 and len(a_rets) >= 2, f"Observed {len(a_exts)} A+ strokes (expected 2).")
        add_check("four_b_punches", len(b_exts) == 4 and len(b_rets) >= 4, f"Observed {len(b_exts)} B+ strokes (expected 4: 2 per cycle).")
        add_check("two_c_stamps", len(c_exts) == 2, f"Observed {len(c_exts)} C+ stamps (expected 2).")

        # Verify alternating 1st B+ dwell (~2s) vs 2nd B+ fast tap (<=0.6s)
        b_dwells: list[float] = []
        for idx, t_ext in enumerate(b_exts):
            ret_after = next((tr for tr in b_rets if tr > t_ext), None)
            if ret_after is not None:
                # Subtract ~0.4s retract travel time for dwell estimate
                b_dwells.append(max(0.0, ret_after - t_ext - 0.4))
        dwell_pattern_ok = (
            len(b_dwells) >= 4
            and b_dwells[0] >= 1.6
            and b_dwells[1] <= 0.65
            and b_dwells[2] >= 1.6
            and b_dwells[3] <= 0.65
        )
        add_check(
            "b_dwell_vs_fast_tap",
            dwell_pattern_ok,
            f"B+ dwells (s): {[round(d, 2) for d in b_dwells]} (expected [~2.0, ~0.0, ~2.0, ~0.0]).",
        )

        lg_on = [e for e in events if e["kind"] == "lamp" and e["target"] == "LG" and e["value"] is True]
        add_check("done_lg_on", bool(lg_on), "LG turned ON after 2nd cycle." if lg_on else "LG (101.02) never turned ON.")

        if auto_reset_pressed_at is not None:
            home_ok = (
                all(v["position"] <= 0.05 for v in final_state["cylinders"].values())
                and not final_state["lamps"]["LG"]
                and not final_state["lamps"]["LR"]
            )
            add_check(
                "reset_returns_home",
                home_ok,
                "PB_RST cleanly returned A-, B-, C- and cleared LG/LR." if home_ok else "Failed to return cleanly to Home after PB_RST.",
            )
        return checks

    return checks


def simulate_ladder(
    rungs: list[Rung],
    symbols: list[SymbolEntry] | None = None,
    rig_preset: str = "cp1e_ab_da_c_sa",
    exam_preset: str = "freeform",
    press_start_at: float = 0.5,
    press_reset_at: float | None = None,
    max_seconds: float = 35.0,
    dt_s: float = 0.05,
    io_map: dict[str, str] | str | None = None,
) -> dict[str, Any]:
    """Simulate Omron ladder rungs scan-by-scan against a virtual CP1E pneumatic rig."""
    ep = exam_preset.strip().lower()
    if ep not in ("freeform", "simple", "problem_x", "problem_m1", "full_panel", "open"):
        raise ValueError(
            f"Unknown exam_preset '{exam_preset}'. Use 'freeform', 'simple', 'problem_x', 'problem_m1', 'full_panel', or 'open'."
        )

    cyls, rig_io, resolved_preset, active_io = _build_rig(rig_preset, io_map=io_map)
    sym_map: dict[str, str] = {}
    for s in symbols or []:
        if s.name.strip() and s.address.strip():
            parsed = parse_address(s.address)
            sym_map[s.name.strip().lower()] = (parsed.normalized or s.address).upper()

    bits: dict[str, bool] = {}
    timer_acc: dict[str, float] = {}
    counter_pv: dict[str, int] = {}
    counter_preset: dict[str, int] = {}
    prev_cp: dict[str, bool] = {}
    prev_edge_sig: dict[tuple[int, int, str], bool] = {}

    # Pre-load initial counter presets and Home reeds
    for rung in rungs:
        for inst in rung.instructions:
            base_op, _ = normalize_opcode(inst.opcode)
            if base_op in ("CNT", "CNTX") and len(inst.operands) >= 2:
                ckey = _parse_tc_key("C", inst.operands[0], sym_map)
                preset_val = _parse_tc_preset(inst.operands[1], sym_map)
                counter_preset[ckey] = preset_val
                counter_pv[ckey] = preset_val
            elif base_op in ("TIM", "TIMX") and len(inst.operands) >= 2:
                tkey = _parse_tc_key("T", inst.operands[0], sym_map)
                timer_acc.setdefault(tkey, 0.0)

    for c in cyls:
        bits[c.reed_ret] = True
        bits[c.reed_ext] = False
    if "EMG" in rig_io:
        bits[rig_io["EMG"]] = True

    def read_bit(operand: str, scan_idx: int) -> bool:
        norm = _resolve_addr(operand, sym_map)
        if norm == "P_ON":
            return True
        if norm == "P_OFF":
            return False
        if norm == "P_FIRST_CYCLE":
            return scan_idx == 0
        return bool(bits.get(norm, False))

    def write_bit(operand: str, value: bool) -> None:
        norm = _resolve_addr(operand, sym_map)
        bits[norm] = bool(value)

    faults: list[dict[str, Any]] = []
    seen_fault_keys: set[tuple[str, str]] = set()
    events: list[dict[str, Any]] = []
    keyframes: list[dict[str, Any]] = []

    cyl_state: dict[str, str] = {c.name: "retracted" for c in cyls}
    cyl_histories: dict[str, list[tuple[float, str]]] = {c.name: [(0.0, "retracted")] for c in cyls}
    sa_last_dir: dict[str, int] = {}
    sa_reversals: dict[str, list[float]] = {}

    prev_lg = False
    prev_lr = False
    prev_c_cmd: dict[str, str] = {c.name: "idle" for c in cyls}
    prev_q_pos: dict[str, int] = {c.name: 0 for c in cyls}
    prev_t_done: dict[str, bool] = {}
    prev_c_pv: dict[str, int] = dict(counter_pv)

    auto_reset_trigger_at: float | None = press_reset_at
    last_progress_t = 0.0
    stall_reported = False

    def add_fault(code: str, severity: str, message: str, time_s: float, address: str | None = None) -> None:
        key = (code, address or message)
        if key not in seen_fault_keys:
            seen_fault_keys.add(key)
            faults.append(
                {
                    "code": code,
                    "severity": severity,
                    "message": message,
                    "time_s": round(time_s, 2),
                    "address": address,
                }
            )

    def make_frame(t_s: float) -> dict[str, Any]:
        return {
            "time_s": round(t_s, 2),
            "cylinders": {c.name: round(c.position, 2) for c in cyls},
            "reeds": {c.name: {"ext": bits.get(c.reed_ext, False), "ret": bits.get(c.reed_ret, False)} for c in cyls},
            "lamps": {"LG": bits.get(rig_io["LG"], False), "LR": bits.get(rig_io["LR"], False)},
            "timers": {k: {"acc_s": round(v, 1), "done": bits.get(k, False)} for k, v in sorted(timer_acc.items())},
            "counters": {k: {"pv": v, "done": bits.get(k, False)} for k, v in sorted(counter_pv.items())},
        }

    keyframes.append(make_frame(0.0))

    total_scans = max(1, int(round(max_seconds / dt_s)))
    for scan_idx in range(total_scans):
        t_s = scan_idx * dt_s

        # Drive PB_START & PB_RST inputs
        bits[rig_io["PB_START"]] = press_start_at <= t_s < (press_start_at + 0.25)
        rst_active = (
            auto_reset_trigger_at is not None
            and auto_reset_trigger_at <= t_s < (auto_reset_trigger_at + 0.25)
        )
        bits[rig_io["PB_RST"]] = rst_active

        # Execute rungs top-to-bottom
        for rung in rungs:
            stack: list[bool] = []
            tr_bits: dict[str, bool] = {}

            for pos_idx, inst in enumerate(rung.instructions):
                base_op, _ = normalize_opcode(inst.opcode)
                ops = inst.operands

                if base_op == "END":
                    break
                if base_op == "LD" and ops:
                    stack.append(read_bit(ops[0], scan_idx))
                elif base_op == "LD NOT" and ops:
                    stack.append(not read_bit(ops[0], scan_idx))
                elif base_op == "AND" and ops:
                    tos = stack.pop() if stack else False
                    stack.append(tos and read_bit(ops[0], scan_idx))
                elif base_op == "AND NOT" and ops:
                    tos = stack.pop() if stack else False
                    stack.append(tos and (not read_bit(ops[0], scan_idx)))
                elif base_op == "OR" and ops:
                    tos = stack.pop() if stack else False
                    stack.append(tos or read_bit(ops[0], scan_idx))
                elif base_op == "OR NOT" and ops:
                    tos = stack.pop() if stack else False
                    stack.append(tos or (not read_bit(ops[0], scan_idx)))
                elif base_op in ("LD UP", "LD DOWN", "AND UP", "AND DOWN", "OR UP", "OR DOWN") and ops:
                    cur = read_bit(ops[0], scan_idx)
                    sig_key = (rung.index, pos_idx, _resolve_addr(ops[0], sym_map))
                    prev = prev_edge_sig.get(sig_key, False)
                    prev_edge_sig[sig_key] = cur
                    edge_val = (cur and not prev) if base_op.endswith("UP") else ((not cur) and prev)
                    if base_op.startswith("LD"):
                        stack.append(edge_val)
                    elif base_op.startswith("AND"):
                        tos = stack.pop() if stack else False
                        stack.append(tos and edge_val)
                    else:
                        tos = stack.pop() if stack else False
                        stack.append(tos or edge_val)
                elif base_op == "AND LD":
                    b = stack.pop() if stack else False
                    a = stack.pop() if stack else False
                    stack.append(a and b)
                elif base_op == "OR LD":
                    b = stack.pop() if stack else False
                    a = stack.pop() if stack else False
                    stack.append(a or b)
                elif base_op == "OUT TR" and ops:
                    tr_bits[ops[0]] = stack[-1] if stack else False
                elif base_op == "LD TR" and ops:
                    stack.append(tr_bits.get(ops[0], False))
                elif base_op == "OUT" and ops:
                    write_bit(ops[0], stack[-1] if stack else False)
                elif base_op == "OUT NOT" and ops:
                    write_bit(ops[0], not (stack[-1] if stack else False))
                elif base_op == "SET" and ops:
                    if stack and stack[-1]:
                        write_bit(ops[0], True)
                elif base_op == "RSET" and ops:
                    if stack and stack[-1]:
                        write_bit(ops[0], False)
                elif base_op == "KEEP" and ops:
                    r_cond = stack.pop() if stack else False
                    s_cond = stack.pop() if stack else False
                    if r_cond:
                        write_bit(ops[0], False)
                    elif s_cond:
                        write_bit(ops[0], True)
                elif base_op in ("DIFU", "DIFD") and ops:
                    cur = bool(stack[-1]) if stack else False
                    sig_key = (rung.index, pos_idx, _resolve_addr(ops[0], sym_map))
                    prev = prev_edge_sig.get(sig_key, False)
                    prev_edge_sig[sig_key] = cur
                    pulse = (cur and not prev) if base_op == "DIFU" else ((not cur) and prev)
                    write_bit(ops[0], pulse)
                elif base_op in ("TIM", "TIMX") and len(ops) >= 2:
                    cond = bool(stack[-1]) if stack else False
                    tkey = _parse_tc_key("T", ops[0], sym_map)
                    preset_s = _parse_tc_preset(ops[1], sym_map) * 0.1
                    if cond:
                        acc = timer_acc.get(tkey, 0.0) + dt_s
                        timer_acc[tkey] = acc
                        if acc + 1e-9 >= preset_s:
                            bits[tkey] = True
                    else:
                        timer_acc[tkey] = 0.0
                        bits[tkey] = False
                elif base_op in ("CNT", "CNTX") and len(ops) >= 2:
                    rst_cond = stack.pop() if stack else False
                    cp_cond = stack.pop() if stack else False
                    ckey = _parse_tc_key("C", ops[0], sym_map)
                    preset_val = counter_preset.get(ckey, _parse_tc_preset(ops[1], sym_map))
                    counter_preset[ckey] = preset_val
                    if rst_cond:
                        counter_pv[ckey] = preset_val
                        bits[ckey] = False
                    else:
                        was_cp = prev_cp.get(ckey, False)
                        if cp_cond and not was_cp:
                            pv = max(0, counter_pv.get(ckey, preset_val) - 1)
                            counter_pv[ckey] = pv
                            if pv == 0:
                                bits[ckey] = True
                    prev_cp[ckey] = cp_cond

        # Check end-of-scan lamp / progress events
        changed_visual = False
        progressed = False

        lg_now = bits.get(rig_io["LG"], False)
        lr_now = bits.get(rig_io["LR"], False)
        if lg_now != prev_lg:
            prev_lg = lg_now
            changed_visual = True
            progressed = True
            events.append({"time_s": round(t_s, 2), "kind": "lamp", "target": "LG", "value": lg_now})
            if lg_now and auto_reset_trigger_at is None and ep in ("problem_x", "problem_m1"):
                # Trigger PB_RST after letting user inspect Done state for 1.5s
                if t_s + 2.5 < max_seconds:
                    auto_reset_trigger_at = round(t_s + 1.5, 2)
        if lr_now != prev_lr:
            prev_lr = lr_now
            changed_visual = True
            progressed = True
            events.append({"time_s": round(t_s, 2), "kind": "lamp", "target": "LR", "value": lr_now})

        for tkey in timer_acc:
            td = bits.get(tkey, False)
            if prev_t_done.get(tkey, False) != td:
                prev_t_done[tkey] = td
                changed_visual = True
                progressed = True
                if td:
                    events.append({"time_s": round(t_s, 2), "kind": "timer_done", "target": tkey, "value": True})

        for ckey, pv in counter_pv.items():
            if prev_c_pv.get(ckey) != pv:
                prev_c_pv[ckey] = pv
                changed_visual = True
                progressed = True
                events.append({"time_s": round(t_s, 2), "kind": "counter", "target": ckey, "value": pv})

        # Update virtual cylinders
        for c in cyls:
            ext_on = bits.get(c.ext_coil, False)
            ret_on = bits.get(c.ret_coil, False) if c.ret_coil else False
            cmd = "idle"
            if c.kind == "double_acting":
                if ext_on and ret_on:
                    cmd = "collision"
                    add_fault(
                        "SOLENOID_COLLISION",
                        "error",
                        f"Cylinder {c.name}: both extend ({c.ext_coil}) and retract ({c.ret_coil}) coils energized at t={t_s:.2f}s.",
                        t_s,
                        c.ext_coil,
                    )
                elif ext_on:
                    cmd = "ext_cmd"
                    c.position = min(1.0, c.position + dt_s / c.stroke_s)
                elif ret_on:
                    cmd = "ret_cmd"
                    c.position = max(0.0, c.position - dt_s / c.stroke_s)
            else:
                direction = 1 if ext_on else -1
                if ext_on:
                    cmd = "ext_cmd"
                    c.position = min(1.0, c.position + dt_s / c.stroke_s)
                else:
                    cmd = "ret_cmd"
                    c.position = max(0.0, c.position - dt_s / c.stroke_s)

                # Detect rapid mid-stroke reversals on single-acting cylinders
                if 0.05 < c.position < 0.95 and sa_last_dir.get(c.name) not in (None, direction):
                    revs = sa_reversals.setdefault(c.name, [])
                    revs.append(t_s)
                    revs[:] = [rt for rt in revs if (t_s - rt) <= 1.0]
                    if len(revs) >= 3:
                        add_fault(
                            "SPRING_CHATTER",
                            "warning",
                            f"Single-acting Cylinder {c.name} ({c.ext_coil}) is chattering mid-stroke.",
                            t_s,
                            c.ext_coil,
                        )
                sa_last_dir[c.name] = direction

            if prev_c_cmd[c.name] != cmd:
                prev_c_cmd[c.name] = cmd
                progressed = True
                if cmd == "ext_cmd" or (c.kind == "double_acting" and cmd == "ret_cmd"):
                    events.append({"time_s": round(t_s, 2), "kind": "cylinder", "target": c.name, "value": cmd})

            bits[c.reed_ret] = c.position <= 0.05
            bits[c.reed_ext] = c.position >= 0.95
            new_state = "extended" if bits[c.reed_ext] else ("retracted" if bits[c.reed_ret] else "moving")
            if new_state != cyl_state[c.name] and new_state in ("extended", "retracted"):
                cyl_histories[c.name].append((round(t_s, 2), new_state))
                progressed = True
                changed_visual = True
            cyl_state[c.name] = new_state

            q_pos = int(round(c.position * 10))
            if q_pos != prev_q_pos[c.name]:
                prev_q_pos[c.name] = q_pos
                changed_visual = True

        if progressed:
            last_progress_t = t_s

        if changed_visual and len(keyframes) < 350:
            keyframes.append(make_frame(t_s))

        # Stall check: active run (or not all home) with LG=0 and > 6.0s without progress
        any_out = any(c.position > 0.05 for c in cyls)
        if not stall_reported and not lg_now and (lr_now or any_out) and (t_s - press_start_at) > 1.0:
            if (t_s - last_progress_t) > 6.0:
                stall_reported = True
                pose = ", ".join(
                    f"{c.name}{'+' if bits.get(c.reed_ext) else ('-' if bits.get(c.reed_ret) else '~')}"
                    for c in cyls
                )
                add_fault(
                    "SEQUENCE_STALL",
                    "warning",
                    f"Sequence stalled at ({pose}) with no progress for > 6.0s (last change at t={last_progress_t:.1f}s).",
                    t_s,
                )

    final_state = {
        "cylinders": {
            c.name: {
                "position": round(c.position, 2),
                "reed_ext": bits.get(c.reed_ext, False),
                "reed_ret": bits.get(c.reed_ret, False),
            }
            for c in cyls
        },
        "lamps": {"LG": bits.get(rig_io["LG"], False), "LR": bits.get(rig_io["LR"], False)},
        "timers": {k: {"acc_s": round(v, 1), "done": bits.get(k, False)} for k, v in sorted(timer_acc.items())},
        "counters": {k: {"pv": v, "done": bits.get(k, False)} for k, v in sorted(counter_pv.items())},
    }
    keyframes.append(make_frame(max_seconds))

    exam_checks = _verify_exam_preset(
        ep, events, cyl_histories, final_state, press_start_at, auto_reset_trigger_at
    )
    for chk in exam_checks:
        if not chk["passed"]:
            add_fault("EXAM_EXPECTATION_MISMATCH", "warning", f"{chk['check']}: {chk['detail']}", max_seconds)

    has_error = any(f["severity"] == "error" for f in faults)
    has_exam_fail = any(not c["passed"] for c in exam_checks)
    passed = (not has_error) and (not has_exam_fail) and (not stall_reported)

    return {
        "rig_preset": resolved_preset,
        "exam_preset": ep,
        "io_map": active_io,
        "duration_s": max_seconds,
        "scans": total_scans,
        "passed": passed,
        "faults": faults,
        "exam_checks": exam_checks,
        "events": events[:120],
        "keyframes": keyframes,
        "final_state": final_state,
    }
