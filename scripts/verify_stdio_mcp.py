"""Cross-platform live stdio MCP client proof verifier for CX-Programmer MCP."""

from __future__ import annotations

import json
import platform
import sys
from pathlib import Path
from typing import Any

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from cx_programmer_mcp import __version__


def _extract_text(result: Any) -> str:
    content = getattr(result, "content", None) or getattr(result, "contents", None) or []
    if not content:
        return ""
    first = content[0]
    text = getattr(first, "text", None)
    if text is None and hasattr(first, "content"):
        text = getattr(first.content, "text", None)
    return str(text or "")


async def run_live_stdio_verification() -> dict[str, Any]:
    """Spawn cx_programmer_mcp.server over stdio JSON-RPC and exercise tools, resources, and prompts."""
    repo_root = Path(__file__).resolve().parent.parent
    sample_cxt = repo_root / "examples" / "sample_conveyor.cxt"
    if not sample_cxt.exists():
        raise FileNotFoundError(f"Missing sample project: {sample_cxt}")

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "cx_programmer_mcp.server"],
        cwd=str(repo_root),
    )

    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            init = await session.initialize()
            server_info = getattr(init, "server_info", None) or getattr(init, "serverInfo", None)
            protocol_ver = getattr(init, "protocol_version", None) or getattr(init, "protocolVersion", None)
            assert server_info is not None, "Missing server_info in initialize response"
            assert server_info.name == "CX-Programmer MCP", f"Unexpected server name: {server_info.name}"
            assert server_info.version == __version__, (
                f"Version mismatch: expected {__version__}, got {server_info.version}"
            )

            tools_res = await session.list_tools()
            res_res = await session.list_resources()
            prm_res = await session.list_prompts()
            tool_names = [t.name for t in tools_res.tools]
            resource_uris = [str(r.uri) for r in res_res.resources]
            prompt_names = [p.name for p in prm_res.prompts]

            assert len(tool_names) == 24, f"Expected 24 tools, got {len(tool_names)}: {tool_names}"
            assert "build_verified_cxt" in tool_names, f"Missing build_verified_cxt in tools: {tool_names}"
            assert len(resource_uris) == 3, f"Expected 3 resources, got {len(resource_uris)}: {resource_uris}"
            expected_prompts = {
                "review_plc_program",
                "plc_buddy",
                "plc_solve",
                "plc_simplify",
                "plc_audit",
                "plc_io",
                "plc_practice",
            }
            assert len(prompt_names) == 7, f"Expected 7 prompts, got {len(prompt_names)}: {prompt_names}"
            assert set(prompt_names) == expected_prompts, f"Unexpected prompts: {prompt_names}"

            # 1. Tool: parse_omron_addresses
            addr_call = await session.call_tool(
                "parse_omron_addresses",
                {"addresses": ["0.00", "100.03", "T000", "D100"]},
            )
            assert not getattr(addr_call, "is_error", getattr(addr_call, "isError", False))
            addr_data = json.loads(_extract_text(addr_call))
            assert addr_data["count"] == 4
            assert all(r["kind"] != "invalid" for r in addr_data["results"])

            # 2. Tool: check_cp1e_exam_rules (strict + simple)
            exam_call = await session.call_tool(
                "check_cp1e_exam_rules",
                {"mnemonic_text": "LD 0.00\nOUT 100.03\nEND(001)", "profile": "cp1e_strict"},
            )
            assert not getattr(exam_call, "is_error", getattr(exam_call, "isError", False))
            exam_data = json.loads(_extract_text(exam_call))
            assert exam_data["passed"] is True

            simple_call = await session.call_tool(
                "check_cp1e_exam_rules",
                {"mnemonic_text": "LD 0.00\nSET 100.03\nLD 0.01\nRSET 100.03\nEND(001)", "profile": "cp1e_simple"},
            )
            assert not getattr(simple_call, "is_error", getattr(simple_call, "isError", False))
            simple_data = json.loads(_extract_text(simple_call))
            assert simple_data["passed"] is True
            assert "simplicity" in simple_data

            # 3. Tool: simulate_pneumatic_ladder
            sim_call = await session.call_tool(
                "simulate_pneumatic_ladder",
                {"mnemonic_text": "LD 0.00\nOUT 100.03\nEND(001)", "max_seconds": 2.0},
            )
            assert not getattr(sim_call, "is_error", getattr(sim_call, "isError", False))
            sim_data = json.loads(_extract_text(sim_call))
            assert sim_data["rig_preset"] == "cp1e_ab_da_c_sa"

            # 4. Tool: inspect_cxt_project
            insp_call = await session.call_tool(
                "inspect_cxt_project",
                {"file_path": str(sample_cxt)},
            )
            assert not getattr(insp_call, "is_error", getattr(insp_call, "isError", False))
            insp_data = json.loads(_extract_text(insp_call))
            assert insp_data["plc_name"] == "ConveyorLine1"
            assert insp_data["total_rung_count"] >= 1

            # 5. Resource: cxp://reference/memory-areas
            mem_res = await session.read_resource("cxp://reference/memory-areas")
            mem_text = _extract_text(mem_res)
            assert "CIO" in mem_text

            # 6. Prompts: review_plc_program + plc_buddy
            rev_prm = await session.get_prompt(
                "review_plc_program",
                arguments={"file_path": "examples/sample_conveyor.cxt"},
            )
            assert len(rev_prm.messages) >= 1
            buddy_prm = await session.get_prompt(
                "plc_buddy",
                arguments={"file_path": "examples/sample_conveyor.cxt"},
            )
            assert len(buddy_prm.messages) >= 1

            return {
                "platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
                "python": platform.python_version(),
                "server_name": server_info.name,
                "server_version": server_info.version,
                "protocol_version": protocol_ver,
                "tool_count": len(tool_names),
                "resource_count": len(resource_uris),
                "prompt_count": len(prompt_names),
                "parse_omron_addresses_count": addr_data["count"],
                "check_cp1e_exam_rules_passed": exam_data["passed"],
                "check_cp1e_simple_passed": simple_data["passed"],
                "simulate_rig_preset": sim_data["rig_preset"],
                "inspect_plc_name": insp_data["plc_name"],
                "inspect_rung_count": insp_data["total_rung_count"],
                "memory_resource_chars": len(mem_text),
                "prompt_messages": len(rev_prm.messages),
            }


def main() -> int:
    report = anyio.run(run_live_stdio_verification)
    print(f"Platform         : {report['platform']} | Python {report['python']}")
    print(
        f"MCP Handshake    : {report['server_name']} v{report['server_version']} "
        f"(protocol {report['protocol_version']})"
    )
    print(
        f"Registered       : {report['tool_count']} tools, "
        f"{report['resource_count']} resources, {report['prompt_count']} prompts"
    )
    print(
        f"Live Tool Checks : parse_omron_addresses={report['parse_omron_addresses_count']}/4, "
        f"check_cp1e_exam_rules passed={report['check_cp1e_exam_rules_passed']} (simple={report['check_cp1e_simple_passed']}), "
        f"simulate rig={report['simulate_rig_preset']}, "
        f"inspect={report['inspect_plc_name']} ({report['inspect_rung_count']} rungs)"
    )
    print(
        f"Resource/Prompt  : memory-areas ({report['memory_resource_chars']} chars), "
        f"review_plc_program+plc_buddy ({report['prompt_messages']} msg)"
    )
    print("ALL LIVE STDIO MCP CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
