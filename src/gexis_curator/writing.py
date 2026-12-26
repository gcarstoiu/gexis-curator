# SPDX-License-Identifier: GPL-3.0-or-later
"""Changing a music file safely, in a worker (decision 0018; the wiki's Architecture page,
section 3).

A file is read as three parts: what comes before the audio, the audio, and what comes
after it. Tags live in the first and last parts; the audio part is never touched.

- Writing: the file is copied, the copy's tags are changed, the copy's audio is checked
  against the original's, and only then does the copy replace the original, in one step.
- Undo: the original's first and last parts are kept, so a file is put back as it was,
  byte for byte, around the audio it carries now.

Ogg files are the exception to "never touched": when a tag grows by a page, every later
page is numbered anew, so for Ogg the audio is compared page by page without the page
numbers and checksums, and undo numbers the pages back, those of a damaged file as they
were (odd_pages).
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import shutil
import stat
import struct
import unicodedata
import zlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

import mutagen
from mutagen.flac import Picture, VCFLACDict

from . import mend

CHUNK = 1 << 20
# Images at least this big are kept once in the undo store, not inside every file's record.
IMAGE_MIN = 1024

# mutagen's file types, by the way the curator finds their audio.
ID3_AT_START = ("MP3",)
APE_AT_END = ("MonkeysAudio", "Musepack", "WavPack")
OGG_HEADERS = {"OggVorbis": 3, "OggOpus": 2}  # header packets before the audio
OTHERS = ("FLAC", "MP4", "WAVE", "AIFF", "DSF", "ASF")


class Unsupported(Exception):
    """The file's layout isn't one the curator can write safely."""


class AudioChanged(Exception):
    """Writing would have changed the audio; nothing was replaced."""


class NotTheSame(Exception):
    """The file isn't the one the change was worked out for; nothing was written."""


class NotKept(Exception):
    """The tags written aren't found when the file is read again; nothing was replaced."""


class Failing(Exception):
    """A file of an album that couldn't be written, and why in words the user can use."""


class NotRemoved(OSError):
    """A file copied to another mount whose original can't be removed; the copy is gone again."""


@dataclass(frozen=True)
class Layout:
    """Where a file's audio is: bytes start to end. For Ogg, the pages from start on."""

    kind: str
    start: int
    end: int
    ogg: bool = False
    # How the file is to begin, where it doesn't as it should (mend.py): its copy does.
    mended: mend.Mended | None = None


@dataclass(frozen=True)
class Examined:
    layout: Layout
    digest: str  # the audio's SHA-256, as compared before and after a write
    sha256: str  # the whole file's
    size: int
    # When it was looked at, to know whether anything changed it since.
    stamp: tuple[int, int] = (0, 0)


def layout(path: Path) -> Layout:
    """Find a file's audio, by the type mutagen (and so mediafile) reads it as."""
    try:
        opened = mutagen.File(str(path))
    except mutagen.MutagenError as error:
        raise Unsupported(f"mutagen can't read it: {error}") from error
    if opened is None:
        raise Unsupported("not a format mutagen knows")
    kind = type(opened).__name__
    size = path.stat().st_size
    if (mended := mend.of(opened)) is not None:
        with path.open("rb") as f:
            end = _trailing(f, size, _short_id3v1(f, size))
        return Layout(mended.kind, mended.start, max(mended.start, end), mended=mended)
    with path.open("rb") as f:
        if kind in ID3_AT_START:
            start = _id3v2_size(f.read(10))
            return Layout(kind, start, max(start, _trailing(f, size, _short_id3v1(f, size))))
        if kind in APE_AT_END:
            start = _id3v2_size(f.read(10))
            return Layout(kind, start, max(start, _trailing(f, size)))
        if kind in OGG_HEADERS:
            return Layout(kind, _ogg_audio_start(f, size, OGG_HEADERS[kind]), size, ogg=True)
        if kind == "FLAC":
            return _flac(f, size)
        if kind == "MP4":
            return _mp4(f, size)
        if kind == "WAVE":
            return _chunks(f, size, kind, b"RIFF", (b"WAVE",), b"data", "<I")
        if kind == "AIFF":
            return _chunks(f, size, kind, b"FORM", (b"AIFF", b"AIFC"), b"SSND", ">I")
        if kind == "DSF":
            return _dsf(f, size)
        if kind == "ASF":
            return _asf(f, size)
    raise Unsupported(f"{kind} files aren't written")


def _id3v2_size(head: bytes) -> int:
    """An ID3v2 tag's length, as mutagen takes it when it writes over one: a footer after it,
    which it leaves where it is, counts with what follows."""
    if len(head) < 10 or head[:3] != b"ID3":
        return 0
    return 10 + ((head[6] << 21) | (head[7] << 14) | (head[8] << 7) | head[9])


def _read_at(f: BinaryIO, offset: int, count: int) -> bytes:
    f.seek(offset)
    return f.read(count)


def _trailing(f: BinaryIO, end: int, short: int = 0) -> int:
    """Where the tags at the end of a file begin: ID3v1 (and its extended block),
    Lyrics3v2 and APEv2, in any order taggers stack them. short: the length of an ID3v1 tag
    that isn't whole, at the very end."""
    end -= short
    while end > 0:
        if end >= 128 and _read_at(f, end - 128, 3) == b"TAG":
            end -= 128
            if end >= 227 and _read_at(f, end - 227, 4) == b"TAG+":
                end -= 227
            continue
        if end >= 15 and _read_at(f, end - 9, 9) == b"LYRICS200":
            digits = _read_at(f, end - 15, 6)
            if not digits.isdigit() or int(digits) + 15 > end:
                break
            end -= int(digits) + 15
            continue
        if end >= 32:
            footer = _read_at(f, end - 32, 32)
            if footer[:8] == b"APETAGEX":
                size, flags = struct.unpack("<I4xI", footer[12:24])
                total = size + (32 if flags & 0x80000000 else 0)
                # One that says it is shorter than its own footer is damaged: it stays where it
                # is, with the audio, and nothing is looked for before it.
                if size < 32 or total > end:
                    break
                end -= total
                continue
        break
    return end


def _short_id3v1(f: BinaryIO, end: int) -> int:
    """The length of an ID3v1 tag a few bytes short, 0 without one: some taggers left out what
    the year lacked, and mutagen writes a whole one over it (id3/_id3v1.py, ParseID3v1). Taken
    for audio, it seemed to change with the tags (George's log of 25 December 2026)."""
    for length in range(127, 123, -1):
        if end < length:
            continue
        tag = _read_at(f, end - length, length)
        if tag[:3] != b"TAG":
            continue
        year = tag[93 : 93 + length - 124]
        # Text and a year, not audio that happens to spell TAG.
        if all(c >= 32 or c == 0 for c in tag[3:93]) and all(c in b"0123456789 \0" for c in year):
            return length
    return 0


# FLAC's blocks whose stated length mutagen doesn't trust, reading what they hold instead: some
# programs state it wrong (mutagen issues 52 and 106).
_FLAC_READ = {4: VCFLACDict, 6: Picture}


def _flac(f: BinaryIO, size: int) -> Layout:
    first = _id3v2_size(f.read(10))
    if _read_at(f, first, 4) != b"fLaC":
        raise Unsupported("no FLAC stream marker")
    # By the lengths its blocks state, unless the audio, which begins with a frame (its first
    # 14 bits set but the last), is only where the blocks end by what they hold.
    stated, read = (_flac_blocks(f, first + 4, by) for by in (True, False))
    pos = stated
    if read is not None and _frame_at(f, read) and not (stated and _frame_at(f, stated)):
        pos = read
    if pos is None:
        raise Unsupported("the FLAC metadata ends early")
    return Layout("FLAC", pos, max(pos, _trailing(f, size)))


def _frame_at(f: BinaryIO, pos: int) -> bool:
    frame = _read_at(f, pos, 2)
    return len(frame) == 2 and frame[0] == 0xFF and frame[1] & 0xFC == 0xF8


def _flac_blocks(f: BinaryIO, pos: int, stated: bool) -> int | None:
    """Where the blocks that begin at pos end; None if they don't."""
    while True:
        header = _read_at(f, pos, 4)
        if len(header) < 4:
            return None
        read = None if stated else _FLAC_READ.get(header[0] & 0x7F)
        if read is None:
            pos += 4 + int.from_bytes(header[1:4], "big")
        else:
            try:
                read(f)
            except Exception:  # not what the block says it is
                return None
            pos = f.tell()
        if header[0] & 0x80:
            return pos


def _mp4(f: BinaryIO, size: int) -> Layout:
    pos, media = 0, []
    while pos + 8 <= size:
        length, name = struct.unpack(">I4s", _read_at(f, pos, 8))
        header = 8
        if length == 1:
            length = struct.unpack(">Q", f.read(8))[0]
            header = 16
        elif length == 0:
            length = size - pos
        if length < header:
            raise Unsupported("a broken MP4 atom")
        if name == b"mdat":
            media.append((pos + header, min(pos + length, size)))
        pos += length
    if not media:
        raise Unsupported("no audio atom in the MP4 file")
    return Layout("MP4", media[0][0], media[-1][1])


def _chunks(
    f: BinaryIO, size: int, kind: str, magic: bytes, forms: tuple[bytes, ...], data: bytes, fmt: str
) -> Layout:
    head = f.read(12)
    if head[:4] != magic or head[8:12] not in forms:
        raise Unsupported(f"not a plain {kind} file")
    pos = 12
    while pos + 8 <= size:
        name = _read_at(f, pos, 4)
        length = struct.unpack(fmt, f.read(4))[0]
        if name == data:
            if pos + 8 + length > size or (length & 1 and pos + 8 + length == size):
                # Tags written after audio of another length than its header's aren't found.
                raise Unsupported("its header gives another length than its audio has")
            return Layout(kind, pos + 8, pos + 8 + length)
        pos += 8 + length + (length & 1)
    raise Unsupported(f"no audio chunk in the {kind} file")


def _dsf(f: BinaryIO, size: int) -> Layout:
    head = f.read(28)
    if head[:4] != b"DSD ":
        raise Unsupported("not a DSF file")
    fmt_size = struct.unpack("<Q", _read_at(f, 28 + 4, 8))[0]
    pos = 28 + fmt_size
    if _read_at(f, pos, 4) != b"data":
        raise Unsupported("no audio chunk in the DSF file")
    length = struct.unpack("<Q", f.read(8))[0]
    return Layout("DSF", pos + 12, min(pos + length, size))


ASF_HEADER = bytes.fromhex("3026b2758e66cf11a6d900aa0062ce6c")


def _asf(f: BinaryIO, size: int) -> Layout:
    head = f.read(24)
    if head[:16] != ASF_HEADER:
        raise Unsupported("not an ASF file")
    start = struct.unpack("<Q", head[16:24])[0]
    return Layout("ASF", min(start, size), size)


# Ogg: pages of "OggS", version, flags, granule position, serial, sequence, checksum,
# segment count and segment table, then the segments.
def _ogg_pages(f: BinaryIO, pos: int, size: int) -> Iterator[tuple[int, bytes, bytes, int]]:
    while pos < size:
        header = _read_at(f, pos, 27)
        if len(header) < 27 or header[:4] != b"OggS":
            raise Unsupported("a broken Ogg page")
        table = f.read(header[26])
        length = sum(table)
        yield pos, header, table, length
        pos += 27 + len(table) + length


def _ogg_audio_start(f: BinaryIO, size: int, headers: int) -> int:
    serial, packets = None, 0
    for pos, header, table, length in _ogg_pages(f, 0, size):
        if serial is None:
            serial = header[14:18]
        elif header[14:18] != serial:
            raise Unsupported("an Ogg file with several streams")
        packets += sum(1 for lace in table if lace < 255)
        if packets >= headers:
            if packets > headers or (table and table[-1] == 255):
                raise Unsupported("the audio begins inside a header page")
            return pos + 27 + len(table) + length
    raise Unsupported("the Ogg headers never end")


_BITSWAP = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))


def _ogg_checksum(page: bytes) -> bytes:
    """Ogg's page checksum, as mutagen computes it (mutagen/ogg.py, OggPage.write)."""
    blank = page[:22] + b"\0\0\0\0" + page[26:]
    crc = (~zlib.crc32(blank.translate(_BITSWAP), -1)) & 0xFFFFFFFF
    return crc.to_bytes(4, "big").translate(_BITSWAP)


def examine(path: Path, found: Layout | None = None) -> Examined:
    """The file's layout, its audio's digest and its own checksum."""
    stamp = _stamp(path)
    where = found or layout(path)
    whole, audio = hashlib.sha256(), hashlib.sha256()
    size = path.stat().st_size
    with path.open("rb") as f:
        pos = 0
        while chunk := f.read(CHUNK):
            whole.update(chunk)
            if not where.ogg:
                lo, hi = max(where.start - pos, 0), min(where.end - pos, len(chunk))
                if lo < hi:
                    audio.update(chunk[lo:hi])
            pos += len(chunk)
        if where.ogg:
            for _, header, table, length in _ogg_pages(f, where.start, size):
                # Everything but the page's number and checksum.
                audio.update(header[4:18] + header[26:27] + table + f.read(length))
    return Examined(where, audio.hexdigest(), whole.hexdigest(), size, stamp)


def _stamp(path: Path) -> tuple[int, int]:
    there = path.stat()
    return there.st_size, there.st_mtime_ns


def envelope(path: Path, where: Layout) -> tuple[bytes, bytes]:
    """What comes before the audio and after it."""
    with path.open("rb") as f:
        head = f.read(where.start)
        tail = _read_at(f, where.end, path.stat().st_size - where.end) if not where.ogg else b""
    return head, tail


def cut_images(part: bytes, images: list[bytes]) -> tuple[bytes, list[tuple[int, int, str]]]:
    """Take each image out of a part, wherever it appears whole, leaving its place:
    (offset, length, SHA-256). An image found nowhere stays in the part."""
    found: list[tuple[int, int, str]] = []
    for image in sorted({i for i in images if len(i) >= IMAGE_MIN}, key=len, reverse=True):
        digest = hashlib.sha256(image).hexdigest()
        at = part.find(image)
        while at >= 0:
            if not any(o <= at < o + n or at <= o < at + len(image) for o, n, _ in found):
                found.append((at, len(image), digest))
            at = part.find(image, at + len(image))
    found.sort()
    kept, pos = [], 0
    for offset, length, _ in found:
        kept.append(part[pos:offset])
        pos = offset + length
    kept.append(part[pos:])
    return b"".join(kept), found


def put_images(kept: bytes, cuts: list[tuple[int, int, str]], images: Mapping[str, bytes]) -> bytes:
    """The part as it was, with its images back in their places."""
    out, pos, was = [], 0, 0  # pos: in what was kept; was: in the original part
    for offset, length, digest in cuts:
        take = offset - was
        out.append(kept[pos : pos + take])
        pos += take
        out.append(images[digest])
        was = offset + length
    out.append(kept[pos:])
    return b"".join(out)


@dataclass
class Packed:
    """A file's head and tail as the undo record keeps them: images out, and for Ogg
    the page headers apart from what the pages carry, since a picture there is text
    that runs across pages."""

    head: bytes
    tail: bytes
    pages: bytes  # Ogg only: each header page's own header and segment table
    cuts: list[tuple[str, int, int, str]]  # (part, offset, length, SHA-256)


def pack(
    head: bytes, tail: bytes, images: list[bytes], ogg: bool
) -> tuple[Packed, dict[str, bytes]]:
    pages = b""
    if ogg:
        pages, head = _split_pages(head)
        images = images + _ogg_pictures(head)
    head, head_cuts = cut_images(head, images)
    tail, tail_cuts = cut_images(tail, images)
    cuts = [("head", *c) for c in head_cuts] + [("tail", *c) for c in tail_cuts]
    wanted = {c[3] for c in cuts}
    pieces = {hashlib.sha256(i).hexdigest(): i for i in images if len(i) >= IMAGE_MIN}
    return Packed(head, tail, pages, cuts), {k: v for k, v in pieces.items() if k in wanted}


def unpack(packed: Packed, images: Mapping[str, bytes]) -> tuple[bytes, bytes]:
    def back(part: str, kept: bytes) -> bytes:
        cuts = [(o, n, d) for p, o, n, d in packed.cuts if p == part]
        return put_images(kept, cuts, images)

    head = back("head", packed.head)
    if packed.pages:
        head = _join_pages(packed.pages, head)
    return head, back("tail", packed.tail)


def _split_pages(head: bytes) -> tuple[bytes, bytes]:
    headers, payload, pos = [], [], 0
    while pos + 27 <= len(head):
        top = pos + 27 + head[pos + 26]
        length = sum(head[pos + 27 : top])
        headers.append(head[pos:top])
        payload.append(head[top : top + length])
        pos = top + length
    return b"".join(headers), b"".join(payload)


def _join_pages(headers: bytes, payload: bytes) -> bytes:
    out, pos, at = [], 0, 0
    while pos + 27 <= len(headers):
        top = pos + 27 + headers[pos + 26]
        length = sum(headers[pos + 27 : top])
        out.append(headers[pos:top] + payload[at : at + length])
        pos, at = top, at + length
    return b"".join(out)


def _ogg_pictures(payload: bytes) -> list[bytes]:
    """Pictures in Vorbis comments: each METADATA_BLOCK_PICTURE value, as written."""
    key = b"metadata_block_picture="
    found, lower, at = [], payload.lower(), payload.lower().find(key)
    while at >= 4:
        length = int.from_bytes(payload[at - 4 : at], "little")
        value = payload[at + len(key) : at + length]
        if len(value) == length - len(key):
            found.append(value)
        at = lower.find(key, at + len(key))
    return found


def settled(path: Path) -> None:
    """Wait until the disk has a file, or a folder's names."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


# The service may not give a file to another; the disk keeps no owners; or the container knows
# no such user ("invalid argument"), as one with users of its own: its albums weren't written.
_NOT_GIVEN = {errno.EPERM, errno.EACCES, errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP}


def own(path: Path, user: int, group: int) -> None:
    """A file's or folder's owner, where the service may set it."""
    try:
        os.chown(path, user, group)
    except OSError as error:
        if error.errno not in _NOT_GIVEN:
            raise


def same_owner(source: Path, target: Path) -> None:
    """The original's permissions and, where the service may set them, its owner."""
    stat = source.stat()
    shutil.copymode(source, target)
    own(target, stat.st_uid, stat.st_gid)


# Where a file system keeps the list of who else may use a file.
_LISTS = ("system.posix_acl_access", "system.nfs4_acl", "system.richacl")


def _same_list(source: Path, target: Path) -> None:
    """The original's access list, or none where it has none: a new file may have got one from
    its folder. A disk that has no such lists, or doesn't take this one, goes without."""
    for name in _LISTS:
        try:
            held: bytes | None = os.getxattr(source, name)
        except OSError:
            held = None
        with contextlib.suppress(OSError):
            if held is not None:
                os.setxattr(target, name, held)
            elif name in os.listxattr(target):
                os.removexattr(target, name)


def takes_its_place(source: Path, target: Path) -> None:
    """A new file that takes the place of another gets its permissions, owner and access list,
    and the notes other programs attached to it (its extended attributes), as a small change
    in the file itself keeps them. What the disk doesn't take is left out."""
    _same_list(source, target)
    same_owner(source, target)
    with contextlib.suppress(OSError):
        for name in os.listxattr(source):
            if name not in _LISTS and not name.startswith("security."):
                with contextlib.suppress(OSError):
                    os.setxattr(target, name, os.getxattr(source, name))


def make_folder(folder: Path) -> None:
    """A folder made in a library takes its parent's permissions and, where the service
    may set them, its owner and group. The service's own umask (077, for /config) never
    reaches a library: others that read it, such as players or shares, read what the
    curator makes as they read the rest (George, 16 December 2026). One that another album's
    write made at the same moment, as for a new artist, is there."""
    try:
        folder.mkdir()
    except FileExistsError:
        if folder.is_dir():
            return
        raise
    parent = folder.parent.stat()
    os.chmod(folder, stat.S_IMODE(parent.st_mode))
    own(folder, parent.st_uid, parent.st_gid)


def like_its_neighbours(path: Path, beside: Path | None = None) -> None:
    """A file made beside an album's files, such as its cover, takes their permissions and
    owner: those of the file given, else the folder's without the right to run it."""
    if beside is not None and beside.is_file():
        _same_list(beside, path)
        same_owner(beside, path)
        return
    folder = path.parent.stat()
    os.chmod(path, stat.S_IMODE(folder.st_mode) & 0o666)
    own(path, folder.st_uid, folder.st_gid)


_TEMP = ".curator-new"
# How long a disk lets a name be, in bytes; and how long the curator makes one from tags, which
# leaves room for " (2)" or "(MP3)" after it, and for a lyrics file's second ending.
NAME_MAX = 255
NAME_MADE = 240


def alike(name: str) -> str:
    """A name as a disk compares it that ignores capitals, or which of the two ways an accent is
    stored: two names that are one there are the same."""
    return unicodedata.normalize("NFC", name).casefold()


def in_bytes(name: str) -> int:
    return len(name.encode("utf-8", "surrogatepass"))


def cut(name: str, most: int) -> str:
    """A name's beginning that takes this many bytes at most, ending with a whole letter: not
    before an accent, or another part, that belongs to it."""
    size = 0
    for n, letter in enumerate(name):
        size += in_bytes(letter)
        if size > most:
            while n and (_belongs(name[n]) or name[n - 1] == "‍"):
                n -= 1
            return name[:n]
    return name


def _belongs(letter: str) -> bool:
    """Whether it is part of the letter before it: an accent, or a vowel of a Korean one."""
    return unicodedata.category(letter)[0] == "M" or "ᅠ" <= letter <= "ᇿ"


def fitting(path: str) -> str:
    """A place made from tags, each name a disk wouldn't take cut. Those it takes stay: they
    were cut as they were made (matching.path_for), and a number added since to tell two
    albums apart would go, and put both into one folder."""
    *folders, file = path.split("/")
    ending = PurePosixPath(file).suffix
    stem = file.removesuffix(ending)
    names = [cut(f, NAME_MADE).rstrip(" .") if in_bytes(f) > NAME_MAX else f for f in folders]
    if in_bytes(file) > NAME_MAX:
        file = cut(stem, NAME_MADE - in_bytes(ending)).rstrip(" .") + ending
    return "/".join([*names, file])


def beside(target: Path) -> Path:
    """The hidden name a file has while it is written, with its own ending: by another,
    mutagen took a FLAC file that begins with ID3 tags for an MP3 (George's log of 25
    December 2026). Cut where the disk wouldn't take it, with a mark that tells two long names
    apart."""
    name = f".{target.stem}{_TEMP}{target.suffix}"
    if in_bytes(name) > NAME_MAX:
        ending = target.suffix if in_bytes(target.suffix) < 16 else ""
        mark = hashlib.sha256(os.fsencode(target.name)).hexdigest()[:8]
        name = f"~{mark}{_TEMP}{ending}"
        name = f".{cut(target.name, NAME_MAX - 1 - in_bytes(name))}{name}"
    return target.with_name(name)


def is_temp(name: str) -> bool:
    """Whether a file has such a name, or one from before it kept its ending."""
    return name.startswith(".") and (name.endswith(_TEMP) or Path(name).stem.endswith(_TEMP))


def ending_of_temp(name: str) -> str:
    """The ending of the file such a name is of."""
    return Path(name.removesuffix(_TEMP)).suffix.lower()


def write_copy(
    source: Path, target: Path, edit: Callable[[Path], None], before: Examined
) -> Examined:
    """Copy source, let edit() change the copy's tags, check the copy's audio against
    the original's, and put the copy at target in one step (target may be source).
    Nothing at target is touched unless every check passes."""
    temp = beside(target)
    try:
        if before.layout.mended is not None:
            mend.write(source, temp, before.layout.mended)
        else:
            shutil.copyfile(source, temp)
        takes_its_place(source, temp)
        edit(temp)
        after = examine(temp)
        if after.digest != before.digest:
            raise AudioChanged("writing the tags would have changed the audio")
        if source == target and after.sha256 == before.sha256:
            temp.unlink()  # as it is already
            return after
        settled(temp)
        if _stamp(source) != before.stamp:
            raise NotTheSame(f"{source.name} changed while it was being written.")
        os.replace(temp, target)
    except BaseException:
        gone(temp)
        raise
    settled(target.parent)
    return after


def copy_as_it_is(source: Path, target: Path) -> str:
    """A file copied byte for byte and read back, whatever is in it; its checksum."""
    temp = beside(target)
    try:
        shutil.copyfile(source, temp)
        same_owner(source, temp)
        digest = _digest_of(source)
        if _digest_of(temp) != digest:
            raise OSError(errno.EIO, "What was read back isn’t what was copied")
        settled(temp)
        os.replace(temp, target)
    except BaseException:
        gone(temp)
        raise
    settled(target.parent)
    return digest


def gone(temp: Path) -> None:
    """A file whose writing failed, removed, so that it takes no room and is in no one's way;
    that it can't be hides nothing of why."""
    with contextlib.suppress(OSError):
        temp.unlink(missing_ok=True)


# What a disk or a share answers where a file can't have two names, or not this way.
_NO_LINKS = (
    errno.EPERM,
    errno.EOPNOTSUPP,
    errno.ENOTSUP,
    errno.ENOSYS,
    errno.EMLINK,
    errno.EXDEV,
    errno.EINVAL,
)


def named(temp: Path, target: Path) -> None:
    """Give a file another name on the same disk, never over a file there. Where a link can't
    be made, as on some disks and shares, by a rename once the name is seen to be free."""
    try:
        os.link(temp, target, follow_symlinks=False)
    except FileExistsError:
        raise
    except OSError as error:
        if error.errno not in _NO_LINKS:
            raise
        if os.path.lexists(target):
            raise FileExistsError(errno.EEXIST, "taken") from error
        os.rename(temp, target)
        return
    temp.unlink()


def rights(path: Path) -> list[int]:
    """Who may read and change a file, as an undo record keeps it."""
    there = path.stat()
    return [stat.S_IMODE(there.st_mode), there.st_uid, there.st_gid]


def with_rights(path: Path, like: Path | None, had: Sequence[int] | None = None) -> None:
    """A file made anew gets the rights of the one given (like_its_neighbours), or those the
    one it is there for had."""
    like_its_neighbours(path, like)
    if had:
        os.chmod(path, had[0])
        own(path, had[1], had[2])


def write_new(
    path: Path,
    data: bytes,
    like: Path | None,
    over: bool = False,
    had: Sequence[int] | None = None,
) -> None:
    """A small file, such as a cover, written whole under its hidden name first, with the
    rights of the file given (like_its_neighbours), or those it had: over the one there, or
    never over one."""
    temp = beside(path)
    try:
        with temp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        with_rights(temp, like, had)
        if over:
            os.replace(temp, path)
        else:
            named(temp, path)
    except BaseException:
        gone(temp)
        raise


def itself(source: Path, target: Path) -> bool:
    """Whether a name is another way to write the one a file or folder has already, on a disk
    or a share that doesn't tell capitals apart: it has the one entry, not both."""
    try:
        one, other = source.lstat(), target.lstat()
        if (one.st_dev, one.st_ino) != (other.st_dev, other.st_ino):
            return False
        if not source.parent.samefile(target.parent):
            return False
        return source.name == target.name or not (
            {source.name, target.name} <= set(os.listdir(target.parent))
        )
    except OSError:
        return False


def _respelled(source: Path, target: Path) -> None:
    """A name's capitals changed where it stays the same one to the disk, which takes a rename
    onto itself for done: by way of a hidden name, which a stop in between leaves (hidden)."""
    if source.name == target.name:
        return  # only its folder is written otherwise
    between = beside(target)
    os.rename(source, between)
    try:
        os.rename(between, target)
    except BaseException:
        os.rename(between, source)
        raise


def move(source: Path, target: Path, across: Callable[[], None] | None = None) -> list[Path]:
    """Rename a file, never over another. Returns the folders it had to make. A folder can't
    go to another mount this way (EXDEV): what it holds goes file by file. across: told before
    a file does, which a stop may leave in both places."""
    if not os.path.lexists(source):
        # Its disk may have gone: no folders are made then, as the library's own would be anew.
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), str(source))
    made = []
    for folder in reversed(target.parents):
        if not folder.exists():
            make_folder(folder)
            made.append(folder)
    respelled = os.path.lexists(target) and itself(source, target)
    if os.path.lexists(target) and not respelled:
        raise FileExistsError(f"{target.name} is already there")
    try:
        (_respelled if respelled else os.rename)(source, target)
    except OSError as error:
        if error.errno != errno.EXDEV or source.is_dir():
            raise
        if across is not None:
            across()
        _across(source, target)
    else:
        settled(target.parent)
    if source.parent != target.parent:
        settled(source.parent)
    return made


def _across(source: Path, target: Path) -> None:
    """A move between two mounts, which can't be renamed even on one disk (a watched
    folder and its library, mounted apart): copied, checked, and only once the disk has the
    copy and its name is the original removed. One that can't be removed keeps its place, and
    the copy goes again."""
    temp = beside(target)
    try:
        shutil.copyfile(source, temp)
        shutil.copystat(source, temp)
        same_owner(source, temp)
        with temp.open("rb") as f:
            os.fsync(f.fileno())
        if _digest_of(temp) != _digest_of(source):
            raise OSError(f"{target.name} didn't arrive whole")
        if os.path.lexists(target):
            raise FileExistsError(f"{target.name} is already there")
        os.replace(temp, target)
    except BaseException:
        gone(temp)
        raise
    try:
        settled(target.parent)
        try:
            source.unlink()
        except OSError as error:
            raise NotRemoved(error.errno, error.strerror) from error
    except BaseException:
        if os.path.lexists(source):
            gone(target)
        raise


def hidden(path: Path) -> Path | None:
    """What a stop left of a file under the hidden name it had on its way to this one, by the
    names this version and earlier ones gave."""
    return next((name for name in hidden_names(path) if os.path.lexists(name)), None)


def hidden_names(path: Path) -> tuple[Path, Path]:
    return beside(path), path.with_name(f".{path.name}{_TEMP}")


def _digest_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def odd_pages(path: Path, where: Layout, head: bytes) -> dict[str, Any]:
    """What is unusual about an Ogg file's audio pages, as in one that was cut off, joined or
    damaged: each page whose number doesn't follow the one before, and each whose checksum
    isn't its own. A write sets both right, so the undo record keeps them, as "odd"."""
    if not where.ogg:
        return {}
    numbers, sums, expected = [], [], _pages_in(head)
    with path.open("rb") as f:
        for n, (_, header, table, length) in enumerate(
            _ogg_pages(f, where.start, path.stat().st_size)
        ):
            (number,) = struct.unpack("<I", header[18:22])
            if number != expected:
                numbers.append([n, number])
            expected = (number + 1) & 0xFFFFFFFF
            if _ogg_checksum(header + table + f.read(length)) != header[22:26]:
                sums.append([n, header[22:26].hex()])
    return {"odd": {"numbers": numbers, "sums": sums}} if numbers or sums else {}


def rebuild(
    current: Path, head: bytes, tail: bytes, digest: str, odd: Mapping[str, Any] | None = None
) -> Examined:
    """Put a file back as it was: its old head and tail around the audio it has now.
    The audio is checked first and again after. odd: what was unusual about it (odd_pages)."""
    now = examine(current)
    if now.digest != digest:
        raise AudioChanged("its audio isn't the audio that was written")
    temp = beside(current)
    try:
        with current.open("rb") as f, temp.open("wb") as out:
            out.write(head)
            if now.layout.ogg:
                _renumber(f, now.layout.start, now.size, out, _pages_in(head), odd or {})
            else:
                f.seek(now.layout.start)
                left = now.layout.end - now.layout.start
                while left > 0:
                    chunk = f.read(min(CHUNK, left))
                    if not chunk:
                        break
                    out.write(chunk)
                    left -= len(chunk)
            out.write(tail)
        takes_its_place(current, temp)
        restored = examine(temp)
        if restored.digest != digest:
            raise AudioChanged("putting the old tags back would have changed the audio")
        settled(temp)
        os.replace(temp, current)
    except BaseException:
        gone(temp)
        raise
    settled(current.parent)
    return restored


def _pages_in(head: bytes) -> int:
    count, pos = 0, 0
    while pos + 27 <= len(head) and head[pos : pos + 4] == b"OggS":
        segments = head[pos + 26]
        pos += 27 + segments + sum(head[pos + 27 : pos + 27 + segments])
        count += 1
    return count


def _renumber(
    f: BinaryIO, start: int, size: int, out: BinaryIO, first: int, odd: Mapping[str, Any]
) -> None:
    numbers = {int(n): int(number) for n, number in odd.get("numbers", ())}
    sums = {int(n): bytes.fromhex(kept) for n, kept in odd.get("sums", ())}
    number = first
    for n, (_, header, table, length) in enumerate(_ogg_pages(f, start, size)):
        number = numbers.get(n, number)
        page = header[:18] + struct.pack("<I", number) + b"\0\0\0\0" + header[26:27] + table
        page += f.read(length)
        out.write(page[:22] + (sums.get(n) or _ogg_checksum(page)) + page[26:])
        number = (number + 1) & 0xFFFFFFFF
