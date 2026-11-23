"""Pydantic data models for Omron CX-Programmer projects, rungs, symbols, and analysis."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class OmronAddress(BaseModel):
    """Parsed representation of an Omron PLC memory address or constant."""

    raw: str
    normalized: str
    kind: Literal["memory", "system_flag", "constant", "symbol", "invalid"]
    area: str | None = None
    bank: int | None = None
    channel: int | None = None
    bit: int | None = None
    is_bit: bool = False
    is_retentive: bool = False
    constant_format: str | None = None  # BCD_HEX (#), UINT (&), INT (+/-), REAL
    description: str = ""
    error: str | None = None


class SymbolEntry(BaseModel):
    """A single Global or Local symbol (or I/O comment entry) in a CX-Programmer symbol table."""

    name: str
    data_type: str = "BOOL"
    address: str = ""
    comment: str = ""
    scope: str = "Global"
    section: str | None = None
    is_io_comment: bool = False  # True for Omron comment-only entries (empty Name in VariableList)


class Instruction(BaseModel):
    """A single Omron ladder mnemonic instruction."""

    opcode: str
    operands: list[str] = Field(default_factory=list)
    step: int | None = None
    line_number: int | None = None
    comment: str = ""
    raw: str = ""


class Rung(BaseModel):
    """A ladder logic rung composed of mnemonic instructions."""

    index: int
    comment: str = ""
    instructions: list[Instruction] = Field(default_factory=list)
    section: str = "Main"
    attached_comments: list[str] = Field(default_factory=list)


class Section(BaseModel):
    """A program section containing ladder rungs or Structured Text."""

    name: str
    kind: Literal["ladder", "st", "fb"] = "ladder"
    rungs: list[Rung] = Field(default_factory=list)
    st_code: str = ""
    local_symbols: list[SymbolEntry] = Field(default_factory=list)


class Program(BaseModel):
    """A PLC program containing sections and local symbols."""

    name: str = "NewProgram1"
    task_type: str = "Cyclic Task 00"
    sections: list[Section] = Field(default_factory=list)
    local_symbols: list[SymbolEntry] = Field(default_factory=list)


class IOUnit(BaseModel):
    """An I/O table rack/slot/unit entry."""

    rack: int = 0
    slot: int = 0
    model: str = ""
    start_channel: str = ""
    description: str = ""


class CxtProject(BaseModel):
    """Structured representation of a CX-Programmer .cxp / .cxt project."""

    file_path: str | None = None
    source_format: Literal["cxp_dcl", "omron_cxt", "simple_cxt", "unknown"] = "simple_cxt"
    cxp_version: str | None = None
    project_name: str | None = None
    project_comment: str = ""
    plc_name: str = "NewPLC1"
    device_type: str = "CJ2M"
    cpu_type: str = "CPU31"
    network_type: str = "USB"
    global_symbols: list[SymbolEntry] = Field(default_factory=list)
    programs: list[Program] = Field(default_factory=list)
    io_table: list[IOUnit] = Field(default_factory=list)
    raw_headers: dict[str, str] = Field(default_factory=dict)


class ValidationIssue(BaseModel):
    """A lint or validation finding on mnemonics, symbols, or ST code."""

    severity: Literal["error", "warning", "info"]
    code: str
    message: str
    line_number: int | None = None
    rung_index: int | None = None
    address: str | None = None


class CrossRefUsage(BaseModel):
    """A single read or write reference to an address or symbol."""

    section: str
    rung_index: int
    line_number: int | None = None
    opcode: str
    access: Literal["read", "write", "read_write"]
    raw_operand: str


class CrossRefEntry(BaseModel):
    """Aggregated cross-reference entry for a normalized address or symbol."""

    identifier: str
    symbol_name: str | None = None
    address: str | None = None
    data_type: str | None = None
    comment: str = ""
    reads: int = 0
    writes: int = 0
    coil_writes: int = 0
    usages: list[CrossRefUsage] = Field(default_factory=list)
