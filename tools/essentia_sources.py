# SPDX-License-Identifier: GPL-3.0-or-later
"""Download the source of Essentia's package, and of the libraries built into it, for the
release (decision 0046), each checked against its checksum.

essentia-tensorflow 2.1b6.dev1438 names Essentia's commit (v2.1_beta5-1438-g8dbdc073). Its
Linux wheel is built in MTG's builder image with the libraries of
packaging/build_config.sh at that commit; where the binary names a version
(Lavf61.7.100, fftw-3.3.2, libsamplerate-0.1.8, zlib 1.2.12), that version is used.
"""

from __future__ import annotations

import hashlib
import sys
import time
import urllib.request
from pathlib import Path

ESSENTIA = "8dbdc0735c0dc54fc2c57e083883b4baba7bf272"
GAIA = "ed433ed3f1fa3ceea1ccbb77929fdb10ddaa8bdd"

# (file, address, SHA-256), checked on 17 December 2026.
SOURCES = (
    (
        f"essentia-{ESSENTIA}.tar.gz",
        f"https://github.com/MTG/essentia/archive/{ESSENTIA}.tar.gz",
        "ad676fc57beb1af13d5a9742ba89118856d12371598449a1bd334a91539b58d5",
    ),
    (
        f"gaia-{GAIA}.tar.gz",
        f"https://github.com/MTG/gaia/archive/{GAIA}.tar.gz",
        "d46780991aa6f007b4db8872d78d5d627062f0b8664eaca6750f6a8c2a6e17ad",
    ),
    (
        "ffmpeg-7.1.1.tar.gz",
        "https://ffmpeg.org/releases/ffmpeg-7.1.1.tar.gz",
        "9a6e57a446b671012612aaeb9df5126794d5ac8f2015ca220934f99a6a4e0601",
    ),
    (
        "lame-3.100.tar.gz",
        "https://downloads.sourceforge.net/project/lame/lame/3.100/lame-3.100.tar.gz",
        "ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e",
    ),
    (
        "taglib-1.11.1.tar.gz",
        "https://taglib.org/releases/taglib-1.11.1.tar.gz",
        "b6d1a5a610aae6ff39d93de5efd0fdc787aa9e9dc1e7026fa4c961b26563526b",
    ),
    (
        "zlib-1.2.12.tar.gz",
        "https://zlib.net/fossils/zlib-1.2.12.tar.gz",
        "91844808532e5ce316b3c010929493c0244f3d37593afd6de04f71821d5136d9",
    ),
    (
        "fftw-3.3.2.tar.gz",
        "https://www.fftw.org/fftw-3.3.2.tar.gz",
        "b1236a780ca6e66fc5f8eda6ef0665d680e8253d9f01d7bf211b714a50032d01",
    ),
    (
        "libsamplerate-0.1.8.tar.gz",
        "http://www.mega-nerd.com/SRC/libsamplerate-0.1.8.tar.gz",
        "93b54bdf46d5e6d2354b7034395fe329c222a966790de34520702bb9642f1c06",
    ),
    (
        "yaml-0.1.5.tar.gz",
        "https://pyyaml.org/download/libyaml/yaml-0.1.5.tar.gz",
        "fa87ee8fb7b936ec04457bc044cd561155e1000a4d25029867752e543c2d3bef",
    ),
    (
        "chromaprint-1.5.1.tar.gz",
        "https://github.com/acoustid/chromaprint/releases/download/v1.5.1/chromaprint-1.5.1.tar.gz",
        "a1aad8fa3b8b18b78d3755b3767faff9abb67242e01b478ec9a64e190f335e1c",
    ),
    (
        "eigen-3.3.7.tar.gz",
        "https://gitlab.com/libeigen/eigen/-/archive/3.3.7/eigen-3.3.7.tar.gz",
        "d56fbad95abf993f8af608484729e3d87ef611dd85b3380a8bad1d5cbc373a57",
    ),
    (
        "tensorflow-2.5.0.tar.gz",
        "https://github.com/tensorflow/tensorflow/archive/v2.5.0.tar.gz",
        "233875ea27fc357f6b714b2a0de5f6ff124b50c1ee9b3b41f9e726e9e677b86c",
    ),
)


# A second address for a file whose own site can't be relied on, held to the same checksum.
# zlib.net served the release's build machine a web page in its place (rc.11, rc.13, and
# three times in a row for rc.22); TensorFlow's mirror has the same file (23 December 2026).
ALSO = {
    "zlib-1.2.12.tar.gz": (
        "https://storage.googleapis.com/mirror.tensorflow.org/zlib.net/zlib-1.2.12.tar.gz"
    ),
}

# A file with the wrong checksum, or none, is asked for again, after a pause, and what came
# instead is described for the log.
TRIES = 3
PAUSE = 20.0


def _asked(url: str) -> tuple[bytes, str]:
    """What an address answers: the bytes, and their type."""
    # Fixed https and http addresses above, each file checked against its checksum.
    request = urllib.request.Request(url, headers={"User-Agent": "gexis-curator-release"})  # noqa: S310
    with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310
        return response.read(), response.headers.get("Content-Type", "?")


def fetched(name: str, url: str, sha: str, pause: float = PAUSE) -> bytes | None:
    """The file at its address, or at its second one, once its checksum is the one
    recorded; None after TRIES."""
    addresses = [url, *([ALSO[name]] if name in ALSO else [])]
    for attempt in range(1, TRIES + 1):
        for address in addresses:
            try:
                data, kind = _asked(address)
            except OSError as error:
                came = f"nothing ({error})"
            else:
                if hashlib.sha256(data).hexdigest() == sha:
                    return data
                came = f"{len(data)} bytes of {kind}, starting {data[:16]!r}"
            print(
                f"{name}: try {attempt} of {TRIES}, {address}, came as {came}: "
                "not the checksum recorded",
                file=sys.stderr,
            )
        if attempt < TRIES:
            time.sleep(pause)
    return None


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python tools/essentia_sources.py FOLDER", file=sys.stderr)
        return 2
    folder = Path(argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    wrong = []
    for name, url, sha in SOURCES:
        data = fetched(name, url, sha)
        if data is None:
            wrong.append(name)
            continue
        (folder / name).write_bytes(data)
        print(f"{name}: {len(data)} bytes")
    for name in wrong:
        print(f"{name}: not the checksum recorded", file=sys.stderr)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
