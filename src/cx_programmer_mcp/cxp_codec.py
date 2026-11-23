"""Pure-Python PKWARE DCL (implode/explode) codec for Omron CX-Programmer .cxp files.

Omron .cxp files are PKWARE Data Compression Library (DCL) streams wrapping
plain-text CX-Programmer project files (CXProgVer:="1.5" ...).
Based on Mark Adler's public-domain/zlib-licensed blast algorithm.
"""

from __future__ import annotations

_MAXBITS = 13

# Fixed PKWARE DCL Huffman code bit-length tables
_LITLEN = bytes([
    11, 124, 8, 7, 28, 7, 188, 13, 76, 4, 10, 8, 12, 10, 12, 10, 8, 23, 8,
    9, 7, 6, 7, 8, 7, 6, 55, 8, 23, 24, 12, 11, 7, 9, 11, 12, 6, 7, 22, 5,
    7, 24, 6, 11, 9, 6, 7, 22, 7, 11, 38, 7, 9, 8, 25, 11, 8, 11, 9, 12,
    8, 12, 5, 38, 5, 38, 5, 11, 7, 5, 6, 21, 6, 10, 53, 8, 7, 24, 10, 27,
    44, 253, 253, 253, 252, 252, 252, 13, 12, 45, 12, 45, 12, 61, 12, 45,
    44, 173,
])
_LENLEN = bytes([2, 35, 36, 53, 38, 23])
_DISTLEN = bytes([2, 20, 53, 230, 247, 151, 248])

_BASE = (3, 2, 4, 5, 6, 7, 8, 9, 10, 12, 16, 24, 40, 72, 136, 264)
_EXTRA = (0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8)


class _Huffman:
    __slots__ = ("count", "symbol")

    def __init__(self, rep: bytes) -> None:
        lengths: list[int] = []
        for b in rep:
            count = (b >> 4) + 1
            length = b & 0x0F
            lengths.extend([length] * count)

        self.count = [0] * (_MAXBITS + 1)
        for length in lengths:
            self.count[length] += 1

        offs = [0] * (_MAXBITS + 1)
        for i in range(1, _MAXBITS):
            offs[i + 1] = offs[i] + self.count[i]

        self.symbol = [0] * len(lengths)
        for sym, length in enumerate(lengths):
            if length != 0:
                self.symbol[offs[length]] = sym
                offs[length] += 1


_LITCODE = _Huffman(_LITLEN)
_LENCODE = _Huffman(_LENLEN)
_DISTCODE = _Huffman(_DISTLEN)


class CxpDecompressionError(ValueError):
    """Raised when a .cxp PKWARE DCL stream is invalid or corrupt."""


def is_cxp_dcl(data: bytes) -> bool:
    """Heuristically check if bytes begin with a PKWARE DCL header used by Omron .cxp files."""
    if len(data) < 4:
        return False
    # Byte 0: literal coding flag (0 = uncoded binary, 1 = coded ASCII)
    # Byte 1: dictionary size bits (4 = 1KB, 5 = 2KB, 6 = 4KB; Omron uses 0x00 0x06)
    return data[0] in (0, 1) and data[1] in (4, 5, 6)


def explode_dcl(data: bytes, max_output_bytes: int = 64 * 1024 * 1024) -> bytes:
    """Decompress a PKWARE DCL (implode) byte stream into raw bytes."""
    if len(data) < 2:
        raise CxpDecompressionError("DCL stream too short.")
    lit = data[0]
    if lit > 1:
        raise CxpDecompressionError(f"Invalid PKWARE DCL literal flag: {lit}")
    dict_bits = data[1]
    if dict_bits < 4 or dict_bits > 6:
        raise CxpDecompressionError(f"Invalid PKWARE DCL dictionary size code: {dict_bits}")

    pos = 2
    n = len(data)
    bitbuf = 0
    bitcnt = 0

    def bits(need: int) -> int:
        nonlocal pos, bitbuf, bitcnt
        val = bitbuf
        while bitcnt < need:
            if pos >= n:
                raise CxpDecompressionError("Unexpected end of PKWARE DCL stream.")
            val |= data[pos] << bitcnt
            pos += 1
            bitcnt += 8
        bitbuf = val >> need
        bitcnt -= need
        return val & ((1 << need) - 1)

    def decode(h: _Huffman) -> int:
        code = 0
        first = 0
        index = 0
        for length in range(1, _MAXBITS + 1):
            code |= bits(1) ^ 1  # PKWARE DCL stores Huffman bits inverted
            cnt = h.count[length]
            if code - cnt < first:
                return h.symbol[index + (code - first)]
            index += cnt
            first = (first + cnt) << 1
            code <<= 1
        raise CxpDecompressionError("Invalid Huffman code in PKWARE DCL stream.")

    out = bytearray()
    while True:
        if bits(1):
            sym = decode(_LENCODE)
            length = _BASE[sym] + bits(_EXTRA[sym])
            if length == 519:
                break
            d_extra = 2 if length == 2 else dict_bits
            dist = (decode(_DISTCODE) << d_extra) + bits(d_extra) + 1
            if dist > len(out):
                raise CxpDecompressionError(
                    f"Back-reference distance {dist} exceeds output buffer ({len(out)})."
                )
            if len(out) + length > max_output_bytes:
                raise CxpDecompressionError("Decompressed .cxp exceeds safety size limit.")
            # Copy byte-by-byte to support overlapping runs
            for _ in range(length):
                out.append(out[-dist])
        else:
            sym = decode(_LITCODE) if lit else bits(8)
            out.append(sym)
            if len(out) > max_output_bytes:
                raise CxpDecompressionError("Decompressed .cxp exceeds safety size limit.")

    return bytes(out)


def decode_text_bytes(raw: bytes) -> str:
    """Decode plain-text bytes handling UTF-8 BOM, UTF-16 BOM, UTF-8, and Windows CP1252."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def decode_project_bytes(raw: bytes) -> tuple[str, str]:
    """Decode raw bytes of a .cxp or .cxt file into (text, detected_container).

    Returns detected_container in {'cxp_dcl', 'text', 'empty'}.
    Raises CxpDecompressionError if the file appears to be an unsupported binary.
    """
    if not raw:
        return "", "empty"

    # Attempt PKWARE DCL decompression when header matches (Omron .cxp)
    if is_cxp_dcl(raw):
        try:
            decompressed = explode_dcl(raw)
            text = decode_text_bytes(decompressed)
            if "CXProgVer" in text[:256] or "BEGIN" in text[:1024]:
                return text, "cxp_dcl"
        except CxpDecompressionError:
            # Might be a UTF-16 text file or corrupt binary; fall through to binary check
            pass

    # UTF-16 BOM text is valid plain text even though it contains NUL bytes
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16"), "text"

    # Reject non-text binary files containing NUL bytes
    if b"\x00" in raw[:4096]:
        raise CxpDecompressionError(
            "File appears to be an unrecognized or corrupt binary (not a valid PKWARE DCL .cxp or plain-text .cxt)."
        )

    return decode_text_bytes(raw), "text"
