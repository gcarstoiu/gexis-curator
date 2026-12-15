# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimal Monkey's Audio, Musepack (SV7) and DSF files, which ffmpeg can't write:
valid headers as mutagen 1.48.1 reads them, and a little silence. Run from this folder."""

import struct
from pathlib import Path

# Monkey's Audio 3.99: "MAC ", the version, and at 56..76 the stream fields mutagen reads.
ape = bytearray(76)
ape[0:4] = b"MAC "
ape[4:6] = struct.pack("<H", 3990)
ape[56:76] = struct.pack("<IIIHHI", 73728, 4410, 1, 16, 1, 44100)
Path("silence.ape").write_bytes(bytes(ape) + bytes(256))

# Musepack SV7: "MP+" and version 7, frames, flags (sample rate index 0: 44.1 kHz).
mpc = bytearray(32)
mpc[0:4] = b"MP+\x07"
mpc[4:8] = struct.pack("<I", 38)
Path("silence.mpc").write_bytes(bytes(mpc) + bytes(256))

# DSF: the DSD chunk, the fmt chunk (version 1, DSD raw, mono, 2.8224 MHz, 1 bit) and a data chunk.
block = 4096
data = bytes(block)
fmt = b"fmt " + struct.pack("<QIIIIIIQII", 52, 1, 0, 1, 1, 2822400, 1, block * 8, block, 0)
data_chunk = b"data" + struct.pack("<Q", 12 + len(data)) + data
total = 28 + len(fmt) + len(data_chunk)
dsd = b"DSD " + struct.pack("<QQQ", 28, total, 0)
Path("silence.dsf").write_bytes(dsd + fmt + data_chunk)
